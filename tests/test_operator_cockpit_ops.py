"""S10-CC-OPS-01 focused tests: read-only Control Center portfolio-operations projection.

Every lifecycle fixture is a real verified StrategyLifecycle store built through the public
lifecycle API (shared with the S10-CC-RESEARCH-01 fixtures); capacity rejections, health,
restrictions, windows and the no-active-policy state come only from valid canonical appends.
Paper and gateway fixtures are the existing cockpit helpers; their backend DTOs are unchanged.
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
from decimal import Decimal
import hashlib
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

import src.operator_cockpit as cockpit
import src.operator_cockpit_agent_ops as agent_ops
import src.operator_cockpit_chat as chat
import src.operator_cockpit_ops as ops
import src.operator_cockpit_paper as cockpit_paper
from src.strategy_lifecycle import (
    RISK_BANDS,
    StrategyLifecycleSnapshot,
    append_strategy_lifecycle_record,
    build_portfolio_authority_policy,
    build_portfolio_policy_receipt,
    build_strategy_risk_allocation,
    build_strategy_restriction_receipt,
    evaluate_portfolio_capacity,
    initialize_strategy_lifecycle_store,
    load_strategy_lifecycle_store,
)
from tests.test_operator_cockpit import _asgi_call, _experiment_store, _gateway_store, _get, _market_store, _paper_store, page_source, run_page_code
from tests.test_operator_cockpit_research import LIMITS, World, _health, _restriction, make_world
from tests.tools.alpha import test_run_nine_role_coordination as B4T
from tools.alpha import run_bot_improvement as A9CLI


ROOT = Path(__file__).resolve().parents[1]
PIN = os.environ.get("POLYMARKET_HERMES_PIN_ROOT")
MODULE = ROOT / "src" / "operator_cockpit_ops.py"
COCKPIT = ROOT / "src" / "operator_cockpit.py"
FRONTEND = ROOT / "src" / "operator_cockpit_frontend" / "src"
ROUTE = "/api/ops/portfolio"
EVALUATED_AT = 1_000
UNAVAILABLE = (503, {"error": {"code": "SOURCE_UNAVAILABLE"}})
INVALID = (400, {"error": {"code": "INVALID_INPUT"}})
TOP_LEVEL_KEYS = {
    "read_only", "evaluated_at_ns", "lifecycle_store_head_entry_hash", "active_policy",
    "policies", "capacity", "strategy_reservations", "non_authority",
}
POLICY_KEYS = {
    "policy_id", "predecessor_policy_id", "policy_label", "venue_scope", "account_scope_ref",
    "effective_from_ns", "expires_at_ns", "limits", "allowed_order_styles", "created_time_ns",
}
CAPACITY_KEYS = {
    "status", "reason_codes", "evaluated_at_ns", "policy_id", "reserved_budget_usd",
    "active_real_risk_strategy_count",
}
RESERVATION_KEYS = {
    "allocation_id", "strategy_version_id", "strategy_label", "policy_id", "risk_band",
    "active_budget_usd", "allocation_basis", "valid_from_ns", "valid_until_ns",
    "active_at_evaluation", "health_state", "capacity_status", "capacity_reason_codes",
    "active_restrictions",
}
RESTRICTION_KEYS = {
    "restriction_receipt_id", "restriction_key", "restriction_kind", "max_active_budget_usd",
    "created_time_ns",
}
NON_AUTHORITY = {
    "budget_reservation_only": True,
    "actual_account_exposure_not_measured": True,
    "orders_not_measured": True,
    "fills_not_measured": True,
    "pnl_not_measured": True,
    "gate_c_not_implied": True,
    "execution_not_implied": True,
    "live_not_implied": True,
}
OPS_KEYS = (
    '["cc", "ops", "portfolio"]',
    '["cc", "ops", "gateway", "status"]',
    '["cc", "ops", "gateway", "audit"]',
    '["cc", "ops", "paper", "summary"]',
    '["cc", "ops", "paper", "risk"]',
)
PROMOTION_PATTERNS = (
    r"trade[-_ ]ready", r"execution[-_ ]ready", r"live[-_ ]ready", r"network[-_ ]eligible",
    r"host[-_ ]current", r"actual[-_ ]live[-_ ]exposure", r"EXECUTION_HOST_CURRENT",
    r"EXECUTION_NETWORK_ELIGIBLE", r"gate[-_ ]?c[-_ ](pass|eligible)", r"live[-_ ]eligible",
    r"incident", r"real[-_ ]?time",
)


def _app(world: World | None = None, *, lifecycle: Path | None = None, paper=None, gateway=None):
    path = lifecycle if lifecycle is not None else (world.lifecycle if world else None)
    return cockpit.create_app(cockpit.CockpitConfig(None, None, paper, gateway, path))


@pytest.fixture
def world(tmp_path: Path) -> World:
    return make_world(tmp_path)


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """One deterministic backend time per request; records every read of the clock."""
    reads: list[int] = []

    def time_ns() -> int:
        reads.append(EVALUATED_AT)
        return EVALUATED_AT

    monkeypatch.setattr(cockpit.time, "time_ns", time_ns)
    return reads


def _portfolio(app) -> dict:
    status, body = _get(app, ROUTE)
    assert status == 200, body
    return body


def _snapshot(path: Path) -> StrategyLifecycleSnapshot:
    result = load_strategy_lifecycle_store(path)
    assert result.is_valid
    return result.snapshot


def _append(world: World, record) -> None:
    result = append_strategy_lifecycle_record(world.lifecycle, record)
    assert result.is_valid, result.error_codes


def _allocation(world: World, version, *, band="EXPLORATORY_LIVE", budget="40", start=100,
                until=None, created=110, ref="decision:unit-2"):
    return build_strategy_risk_allocation(
        strategy_version_id=version.strategy_version_id, policy_id=world.policy.policy_id,
        risk_band=band, active_budget_usd=budget, allocation_basis="DIRECT_DECISION",
        decision_ref=ref, valid_from_ns=start, valid_until_ns=until, created_time_ns=created,
    )


def _windowed_world(world: World) -> World:
    """Root active now, child starts in the future, other expired before evaluation."""
    _append(world, _allocation(world, world.child, start=10_000, created=110))
    _append(world, _allocation(world, world.other, band="VALIDATED_LIVE", budget="30",
                               start=100, until=500, created=120, ref="decision:unit-3"))
    return world


def _revoked_world(world: World) -> World:
    _append(world, build_portfolio_policy_receipt(
        action="REVOKE", policy_id=world.policy.policy_id,
        previous_active_policy_id=world.policy.policy_id,
        human_authorization_ref="human:karl-revoke-1", created_time_ns=200,
    ))
    return world


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _method(app, target: str, method: str) -> int:
    return asyncio.run(_asgi_call(app, target, method=method))[0]


def _imports(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names |= {alias.name for alias in node.names}
    return names


def _module_code() -> str:
    """The projection module source without its module docstring (code + comments only)."""
    source = MODULE.read_text(encoding="utf-8")
    return source.split('"""', 2)[2]


def _ops_frontend_section() -> str:
    source = page_source()
    start = source.index("S10-CC-OPS-01 operations view")
    end = source.index("// Shell and routes")
    return source[start:end]


def _ops_stories_section() -> str:
    source = (FRONTEND / "foundation.stories.tsx").read_text(encoding="utf-8")
    return source[source.index("S10-CC-OPS-01 operations states"):]


# ---------------------------------------------------------------------------
# O01-O13 backend projection
# ---------------------------------------------------------------------------


def test_o01_verified_lifecycle_loader_only(world, fixed_clock, monkeypatch) -> None:
    calls: list[Path] = []
    real = ops.load_strategy_lifecycle_store

    def spy(path):
        calls.append(path)
        return real(path)

    monkeypatch.setattr(ops, "load_strategy_lifecycle_store", spy)
    assert _portfolio(_app(world))["read_only"] is True
    assert calls == [world.lifecycle]
    source = _module_code()
    for forbidden in ("sqlite3", ".connect(", "open(", "StrategyLifecycleSnapshot(",
                      "record_from_mapping", "from_mapping", "_replay", "store_head_entry_hash ="):
        assert forbidden not in source, forbidden


def test_o02_canonical_capacity_evaluator_once(world, fixed_clock, monkeypatch) -> None:
    calls: list[tuple[object, int]] = []
    real = ops.evaluate_portfolio_capacity

    def spy(snapshot, at_time_ns):
        calls.append((snapshot, at_time_ns))
        return real(snapshot, at_time_ns)

    monkeypatch.setattr(ops, "evaluate_portfolio_capacity", spy)
    body = _portfolio(_app(world))
    assert len(calls) == 1
    snapshot, at_time_ns = calls[0]
    assert isinstance(snapshot, StrategyLifecycleSnapshot)
    assert snapshot.store_head_entry_hash == body["lifecycle_store_head_entry_hash"]
    assert at_time_ns == EVALUATED_AT
    canonical = real(_snapshot(world.lifecycle), EVALUATED_AT)
    assert body["capacity"]["reserved_budget_usd"] == {
        "exploratory": canonical.exploratory_active_usd,
        "validated": canonical.validated_active_usd,
        "mature": canonical.mature_active_usd,
        "total": canonical.total_active_usd,
    }
    source = MODULE.read_text(encoding="utf-8")
    called = [
        node for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "evaluate_portfolio_capacity"
    ]
    assert len(called) == 1
    code = _module_code()
    for arithmetic in ("Decimal", "money(", "sum(", ".pool_max(", ".per_strategy_max(", " + ", " - "):
        assert arithmetic not in code, arithmetic


def test_o03_one_request_time(world, fixed_clock, monkeypatch) -> None:
    _windowed_world(world)
    seen: list[int] = []
    real = ops.evaluate_portfolio_capacity
    monkeypatch.setattr(
        ops, "evaluate_portfolio_capacity",
        lambda snapshot, at: (seen.append(at), real(snapshot, at))[1],
    )
    body = _portfolio(_app(world))
    assert fixed_clock == [EVALUATED_AT]
    assert seen == [EVALUATED_AT]
    assert body["evaluated_at_ns"] == body["capacity"]["evaluated_at_ns"] == EVALUATED_AT
    snapshot = _snapshot(world.lifecycle)
    for item in body["strategy_reservations"]:
        allocation = snapshot.allocation_of(item["strategy_version_id"])
        assert item["active_at_evaluation"] is allocation.is_active_at(EVALUATED_AT)
    cockpit_source = COCKPIT.read_text(encoding="utf-8")
    route = cockpit_source[cockpit_source.index('@app.get("/api/ops/portfolio")'):]
    route = route[: route.index("return app")]
    assert route.count("time.time_ns()") == 1
    assert route.index("INVALID_INPUT") < route.index("time.time_ns()")
    assert "ops.portfolio_projection(config.strategy_lifecycle_path, evaluated_at_ns)" in route
    # The browser clock never drives capacity semantics.
    section = _ops_frontend_section()
    for browser_clock in ("Date.now", "new Date(", "performance.now"):
        assert browser_clock not in section, browser_clock


def test_o04_active_policy_field_coverage(world, fixed_clock) -> None:
    body = _portfolio(_app(world))
    assert set(body) == TOP_LEVEL_KEYS
    policy = body["active_policy"]
    assert set(policy) == POLICY_KEYS
    assert set(policy["limits"]) == set(LIMITS) == set(ops.POLICY_LIMIT_FIELDS)
    assert len(policy["limits"]) == 17
    assert policy["limits"] == LIMITS
    expected = world.policy
    assert policy["policy_id"] == expected.policy_id
    assert policy["predecessor_policy_id"] is None
    assert policy["policy_label"] == expected.policy_label
    assert policy["venue_scope"] == list(expected.venue_scope)
    assert policy["account_scope_ref"] == expected.account_scope_ref
    assert policy["effective_from_ns"] == expected.effective_from_ns
    assert policy["expires_at_ns"] is None
    assert policy["allowed_order_styles"] == list(expected.allowed_order_styles)
    assert policy["created_time_ns"] == expected.created_time_ns
    for name in ops.POLICY_LIMIT_FIELDS:
        assert policy["limits"][name] == getattr(expected, name)
    assert set(body["capacity"]) == CAPACITY_KEYS
    assert body["capacity"]["policy_id"] == expected.policy_id
    assert body["non_authority"] == NON_AUTHORITY
    for name in policy["limits"]:
        assert not re.search(r"(?i)exposure_usd$|balance|utiliz", name.replace("gross_exposure_max", ""))


def test_o05_no_active_policy_valid_state(world, fixed_clock, tmp_path) -> None:
    body = _portfolio(_app(_revoked_world(world)))
    assert body["active_policy"] is None
    canonical = evaluate_portfolio_capacity(_snapshot(world.lifecycle), EVALUATED_AT)
    assert body["capacity"] == {
        "status": "PORTFOLIO_CAPACITY_REJECTED",
        "reason_codes": ["POLICY_NOT_ACTIVE"],
        "evaluated_at_ns": EVALUATED_AT,
        "policy_id": None,
        "reserved_budget_usd": {"exploratory": "0", "validated": "0", "mature": "0", "total": "0"},
        "active_real_risk_strategy_count": 0,
    }
    assert canonical.reason_codes == ("POLICY_NOT_ACTIVE",) and canonical.strategy_results == ()
    (reservation,) = body["strategy_reservations"]
    assert reservation["capacity_status"] is None and reservation["capacity_reason_codes"] == []
    # An empty valid store is also a 200 domain state, never SOURCE_UNAVAILABLE.
    empty = tmp_path / "empty" / "lifecycle.sqlite3"
    empty.parent.mkdir()
    assert initialize_strategy_lifecycle_store(empty).is_valid
    empty_body = _portfolio(_app(lifecycle=empty))
    assert empty_body["active_policy"] is None
    assert empty_body["capacity"]["reason_codes"] == ["POLICY_NOT_ACTIVE"]
    assert empty_body["strategy_reservations"] == []
    assert empty_body["lifecycle_store_head_entry_hash"] is None


def test_o19_policies_catalogue_is_complete_verified_and_append_ordered(world, fixed_clock) -> None:
    """S10-CC-CMD-01: ``policies`` is every verified policy in append order, read only."""
    successor = build_portfolio_authority_policy(
        predecessor_policy_id=world.policy.policy_id, policy_label="Successor envelope",
        account_scope_ref="account:public-scope-1", effective_from_ns=500, expires_at_ns=9_000,
        allowed_order_styles=("PASSIVE_MAKER",), created_time_ns=400, **LIMITS,
    )
    _append(world, successor)
    before = _digest(world.lifecycle)
    body = _portfolio(_app(world))
    snapshot = _snapshot(world.lifecycle)
    assert [item["policy_id"] for item in body["policies"]] == [
        policy.policy_id for policy in snapshot.policies
    ] == [world.policy.policy_id, successor.policy_id]
    for item, policy in zip(body["policies"], snapshot.policies):
        assert set(item) == POLICY_KEYS and item["limits"] == {
            name: getattr(policy, name) for name in ops.POLICY_LIMIT_FIELDS
        }
        assert item["policy_label"] == policy.policy_label
        assert item["effective_from_ns"] == policy.effective_from_ns
        assert item["expires_at_ns"] == policy.expires_at_ns
    # The active policy and capacity semantics are unchanged by the catalogue.
    assert body["active_policy"] == body["policies"][0]
    assert body["capacity"]["policy_id"] == world.policy.policy_id
    assert _digest(world.lifecycle) == before
    # A revoked policy stays in the catalogue while nothing is active.
    revoked = _portfolio(_app(_revoked_world(world)))
    assert revoked["active_policy"] is None
    assert [item["policy_id"] for item in revoked["policies"]] == [
        world.policy.policy_id, successor.policy_id,
    ]
    assert "policies" in _module_code() and "_policy(policy) for policy in snapshot.policies" in _module_code()


def test_o06_to_o08_reservations_and_canonical_reasons(world, fixed_clock) -> None:
    _append(world, _health(world.root, "NEW", "WATCH", t=140))
    _append(world, build_strategy_restriction_receipt(
        strategy_version_id=world.root.strategy_version_id, restriction_key="cap.1",
        action="APPLY", restriction_kind="ACTIVE_BUDGET_CAP", max_active_budget_usd="75",
        decision_ref="decision:cap-1", created_time_ns=150,
    ))
    body = _portfolio(_app(world))
    (item,) = body["strategy_reservations"]
    assert set(item) == RESERVATION_KEYS
    allocation = world.allocation
    assert item == {
        "allocation_id": allocation.allocation_id,
        "strategy_version_id": world.root.strategy_version_id,
        "strategy_label": world.root.strategy_label,
        "policy_id": world.policy.policy_id,
        "risk_band": "EXPLORATORY_LIVE",
        "active_budget_usd": "50",
        "allocation_basis": "DIRECT_DECISION",
        "valid_from_ns": 100,
        "valid_until_ns": None,
        "active_at_evaluation": True,
        "health_state": "WATCH",
        "capacity_status": "PORTFOLIO_CAPACITY_VALID",
        "capacity_reason_codes": [],
        "active_restrictions": [item["active_restrictions"][0]],
    }
    (restriction,) = item["active_restrictions"]
    assert set(restriction) == RESTRICTION_KEYS
    assert restriction["restriction_key"] == "cap.1"
    assert restriction["restriction_kind"] == "ACTIVE_BUDGET_CAP"
    assert restriction["max_active_budget_usd"] == "75"
    assert restriction["created_time_ns"] == 150


def test_o07_windows_truthful_and_ordered(world, fixed_clock) -> None:
    body = _portfolio(_app(_windowed_world(world)))
    items = body["strategy_reservations"]
    labels = [(item["strategy_label"], item["active_at_evaluation"]) for item in items]
    # Active before inactive; then canonical risk-band order, label, version id.
    assert labels == [("root", True), ("child", False), ("other", False)]
    assert RISK_BANDS.index("EXPLORATORY_LIVE") < RISK_BANDS.index("VALIDATED_LIVE")
    future, expired = items[1], items[2]
    assert future["valid_from_ns"] == 10_000 and future["valid_until_ns"] is None
    assert expired["valid_until_ns"] == 500
    canonical = evaluate_portfolio_capacity(_snapshot(world.lifecycle), EVALUATED_AT)
    for item in items:
        result = canonical.strategy_result(item["strategy_version_id"])
        assert item["capacity_status"] == result.status
        assert item["capacity_reason_codes"] == list(result.reason_codes)
    assert body["capacity"]["reserved_budget_usd"]["total"] == "50"
    serialized = json.dumps(body)
    for promoted in ("eligible", "eligibility", "ready", "approved", "permit"):
        assert promoted not in serialized.lower(), promoted


def test_o08_o09_canonical_rejection_reasons_are_http_200(world, fixed_clock) -> None:
    _append(world, _health(world.root, "NEW", "QUARANTINED", t=140))
    _append(world, _restriction(world.root, key="pause.1", t=150))
    status, body = _get(_app(world), ROUTE)
    assert status == 200
    canonical = evaluate_portfolio_capacity(_snapshot(world.lifecycle), EVALUATED_AT)
    assert body["capacity"]["status"] == canonical.status == "PORTFOLIO_CAPACITY_REJECTED"
    assert body["capacity"]["reason_codes"] == list(canonical.reason_codes) == [
        "HEALTH_BLOCKS_ACTIVE_RISK", "RESTRICTION_BLOCKS_ACTIVE_RISK",
    ]
    (item,) = body["strategy_reservations"]
    assert item["health_state"] == "QUARANTINED"
    assert item["capacity_status"] == "PORTFOLIO_CAPACITY_REJECTED"
    assert item["capacity_reason_codes"] == ["HEALTH_BLOCKS_ACTIVE_RISK", "RESTRICTION_BLOCKS_ACTIVE_RISK"]
    assert [r["restriction_kind"] for r in item["active_restrictions"]] == ["PAUSE_NEW_EXPOSURE"]


def test_o09_to_o11_closed_errors_and_unchanged_bytes(world, fixed_clock, tmp_path, monkeypatch) -> None:
    assert _get(_app(None), ROUTE) == UNAVAILABLE
    missing = tmp_path / "missing" / "lifecycle.sqlite3"
    garbage = tmp_path / "garbage.sqlite3"
    garbage.write_bytes(b"not a sqlite database " + str(tmp_path).encode("utf-8"))
    tampered = tmp_path / "tampered.sqlite3"
    raw = world.lifecycle.read_bytes()
    label = world.policy.policy_label.encode("utf-8")
    assert label in raw
    tampered.write_bytes(raw.replace(label, b"Tampered label!"[: len(label)].ljust(len(label), b"!")))
    wrong_schema = world.hermes  # a different verified store family
    for path in (missing, garbage, tampered, wrong_schema, tmp_path):
        status, body = _get(_app(lifecycle=path), ROUTE)
        assert (status, body) == UNAVAILABLE, path
        assert str(tmp_path) not in json.dumps(body)

    def exploding_loader(_path):
        raise RuntimeError(f"secret detail {tmp_path}")

    monkeypatch.setattr(ops, "load_strategy_lifecycle_store", exploding_loader)
    assert _get(_app(world), ROUTE) == UNAVAILABLE
    monkeypatch.undo()
    monkeypatch.setattr(cockpit.time, "time_ns", lambda: EVALUATED_AT)

    def exploding_evaluator(_snapshot, _at):
        raise ValueError("raw store value")

    monkeypatch.setattr(ops, "evaluate_portfolio_capacity", exploding_evaluator)
    assert _get(_app(world), ROUTE) == UNAVAILABLE
    with pytest.raises(ops.OpsProjectionError) as caught:
        ops.portfolio_projection(world.lifecycle, True)
    assert caught.value.code == "SOURCE_UNAVAILABLE" and str(caught.value) == "SOURCE_UNAVAILABLE"
    with pytest.raises(ops.OpsProjectionError):
        ops.portfolio_projection(world.lifecycle, -1)


def test_o11_store_bytes_unchanged(world, fixed_clock) -> None:
    _windowed_world(world)
    before = _digest(world.lifecycle)
    app = _app(world)
    for _ in range(3):
        _portfolio(app)
    assert _get(app, ROUTE + "?limit=1") == INVALID
    assert _digest(world.lifecycle) == before


def test_o12_exact_route_method_query_and_total(world, fixed_clock) -> None:
    app = _app(world)
    domain = {route.path: set(route.methods or ()) for route in app.routes if route.path.startswith("/api/")}
    assert len(domain) == 38  # S10-CC-CMD-01 adds four command routes, S10-CAP-FINAL-CONTROL-CENTER-01 one paper and six chat paths
    assert domain[ROUTE] == {"GET"}
    assert [path for path in domain if path.startswith("/api/ops")] == [ROUTE]
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert _method(app, ROUTE, method) == 405, method
    for query in ("?limit=1", "?x", "?x=", "?a=1&a=2", "?evaluated_at_ns=1", "?at_time_ns=5"):
        assert _get(app, ROUTE + query) == INVALID, query
    assert fixed_clock == []  # query validation precedes the single clock read
    assert _get(app, ROUTE)[0] == 200


def test_o13_module_boundary() -> None:
    source = MODULE.read_text(encoding="utf-8")
    imported = _imports(source)
    assert {name for name in imported if name.startswith("src.")} == {"src.strategy_lifecycle"}
    modules = {
        node.module if isinstance(node, ast.ImportFrom) else alias.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert modules == {"__future__", "pathlib", "typing", "src.strategy_lifecycle"}
    for forbidden in (
        "sqlite3", "paper_trading", "execution_gateway", "exploratory_gate_c",
        "execution_feasibility", "live_orchestration", "deploy", "subprocess", "socket",
        "urllib", "requests", "httpx", "websocket", "threading", "asyncio", "os.environ",
        "append_strategy_lifecycle_record", "initialize_strategy_lifecycle_store",
        "write_text", "write_bytes", "operator_cockpit_research", "time.time_ns", "import time", "datetime",
    ):
        assert forbidden not in _module_code(), forbidden
    calls = {
        node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
    }
    assert not calls & {"open", "connect", "run", "Popen", "urlopen", "append", "initialize"}
    cockpit_source = COCKPIT.read_text(encoding="utf-8")
    assert "from src import operator_cockpit_ops as ops" in cockpit_source
    # S10-CC-CMD-01: the only non-GET decorators are the three exact command POST routes.
    assert re.findall(r"@app\.(post|put|patch|delete|websocket|api_route)\(([^)]*)\)", cockpit_source) == [
        ("post", '"/api/commands/session"'),
        ("post", '"/api/commands/session/revoke"'),
        ("post", '"/api/commands/execute"'),
        # S10-CAP-FINAL-CONTROL-CENTER-01: exactly four conversation POST routes.
        ("post", '"/api/chat/session"'), ("post", '"/api/chat/session/revoke"'),
        ("post", '"/api/chat/requests"'), ("post", '"/api/chat/requests/{request_id}/cancel"'),
    ]


# ---------------------------------------------------------------------------
# O13-O18 composition, frontend and Storybook
# ---------------------------------------------------------------------------


GATEWAY_STATUS_KEYS = {
    "read_only", "authority_state", "disabled", "disable_reason", "credential_configured",
    "public_signer", "public_funder", "reconciliation_state", "heartbeat_state",
    "user_stream_state", "access_state", "rate_limit_until_ns", "prepared_order_count",
    "mutation_attempt_count", "open_order_count", "gate_b_authorized",
    "restricted_live_available", "restricted_live", "gate_b",
}
GATEWAY_AUDIT_KEYS = {"sequence", "event_id", "event_type", "event_time_ns", "event_hash"}


def test_o13_gateway_composition_boundary(tmp_path) -> None:
    """OPS reads gateway state only through the existing sanitized HTTP projections."""
    app = _app(None, gateway=_gateway_store(tmp_path))
    status_code, status = _get(app, "/api/gateway/status")
    assert status_code == 200 and set(status) == GATEWAY_STATUS_KEYS
    audit_code, audit = _get(app, "/api/gateway/audit")
    assert audit_code == 200 and audit["items"]
    assert all(set(item) == GATEWAY_AUDIT_KEYS for item in audit["items"])
    assert "execution_gateway" not in _module_code()
    api_source = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    # S10-CAP-FINAL-CONTROL-CENTER-01: once for /ops and once for the read-only live tab of /paper.
    assert api_source.count('"/gateway/status"') == 2 and api_source.count('"/gateway/audit"') == 2
    section = _ops_frontend_section()
    for field in ("authority_state", "access_state", "reconciliation_state", "heartbeat_state",
                  "restricted_live", "event_hash"):
        assert field in section, field
    # Recorded gateway values are labelled recorded and never fed into portfolio state.
    assert "Recorded gateway access state" in section
    assert not re.search(r"capacity[^\n]*access_state|access_state[^\n]*capacity", section)


def test_o13_paper_composition_boundary(tmp_path) -> None:
    """OPS reads simulated paper state only through the existing summary/risk projections."""
    app = _app(None, paper=_paper_store(tmp_path))
    summary_code, summary = _get(app, "/api/paper/summary")
    assert summary_code == 200 and summary["simulated_paper_only"] is True
    risk_code, risk = _get(app, "/api/paper/risk")
    assert risk_code == 200 and set(risk) == {
        "limits", "utilization", "latest_decision", "deny_count", "resolution_pending",
    }
    assert "paper_trading" not in _module_code()
    section = _ops_frontend_section()
    assert "SIMULATED PAPER ONLY." in section
    for detail in ("paperOrdersQuery", "paperFillsQuery", "paperPositionsQuery", "/paper/orders",
                   "/paper/fills", "/paper/positions"):
        assert detail not in section, detail


def test_o14_frontend_ops_route_family_and_keys() -> None:
    app_source = page_source()
    api_source = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    paths = re.findall(r'\{ path: "(/[a-z]+)"', app_source)
    assert paths == ["/overview", "/markets", "/experiments", "/strategies", "/hermes", "/alpha",
                     "/ops", "/paper", "/audit"]
    assert '{ path: "/ops", label: "Operations", family: "ops", element: <OpsView /> }' in app_source
    assert re.search(r'export type QueryFamily =[^;]*"ops"', api_source)
    for key in OPS_KEYS:
        assert key in api_source, key
    # S10-CAP-BOT-IMPROVEMENT-01 adds exactly one OPS-owned key: ["cc", "ops", "agent-improvement"].
    # S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01 adds one more: ["cc", "ops", "research-loop"].
    assert len(re.findall(r'\["cc", "ops"', api_source)) == 7 and '["cc", "ops", "research-loop"]' in api_source
    ops_queries = api_source[api_source.index("export const opsPortfolioQuery"):
                             api_source.index("export const paperSummaryQuery")]
    for url in ('"/ops/portfolio"', '"/gateway/status"', '"/gateway/audit"', '"/paper/summary"',
                '"/paper/risk"'):
        assert ops_queries.count(url) == 1, url
    assert 'familyKey("paper")' not in ops_queries
    # Conservative Foundation defaults are unchanged.
    for default in ("retry: false", "refetchOnWindowFocus: false", "refetchOnReconnect: false",
                    "staleTime: Infinity"):
        assert default in api_source, default


def test_o15_source_independence(world, fixed_clock, tmp_path) -> None:
    paper = _paper_store(tmp_path)
    gateway = _gateway_store(tmp_path)
    without_lifecycle = _app(None, paper=paper, gateway=gateway)
    assert _get(without_lifecycle, ROUTE) == UNAVAILABLE
    for target in ("/api/paper/summary", "/api/paper/risk", "/api/gateway/status", "/api/gateway/audit"):
        assert _get(without_lifecycle, target)[0] == 200, target
    lifecycle_only = _app(world)
    assert _get(lifecycle_only, ROUTE)[0] == 200
    for target in ("/api/paper/summary", "/api/gateway/status"):
        assert _get(lifecycle_only, target) == UNAVAILABLE, target
    section = _ops_frontend_section()
    for query in ("opsPortfolioQuery", "opsGatewayStatusQuery", "opsGatewayAuditQuery",
                  "opsPaperSummaryQuery", "opsPaperRiskQuery"):
        assert section.count(f"useQuery({query})") == 1, query
    # Each panel renders its own QueryState; no panel waits on another source.
    for panel in ("PortfolioAuthorityPanel", "RecordedGatewayPanel", "SimulatedPaperPanel",
                  "StrategyReservationsPanel", "RecordedGatewayEventsPanel"):
        body = section[section.index(f"function {panel}"):]
        body = body[: body.index("\n}\n")]
        assert "<QueryState" in body, panel
    assert "isLoading" not in section and "isError &&" not in section


def test_o15_to_o18_no_authority_promotion_or_realtime(world, fixed_clock) -> None:
    body = _portfolio(_app(world))
    serialized = json.dumps(body)
    section = _ops_frontend_section()
    for pattern in PROMOTION_PATTERNS:
        assert not re.search(pattern, serialized, re.IGNORECASE), pattern
        assert not re.search(pattern, section, re.IGNORECASE), pattern
    for wording in (
        "Budget reservations — not actual account exposure.",
        "SIMULATED PAPER ONLY.",
        "Recorded gateway state — not a fresh account, host or network check.",
        "Persisted gateway evidence;",
        "not a fresh account, host or network eligibility check.",
        "Recorded gateway access state",
        "Recorded gateway state",
        "Recent Recorded Gateway Events",
        "Recent recorded gateway events",
        "The paper system uses no gateway, so a disabled or missing gateway is its normal state and no failure.",
        "HISTORICAL",
    ):
        assert wording in section, wording
    # Paper and reservation economics are never combined in one expression.
    assert not re.search(r"reserved_budget_usd[^\n]*(cash|pnl|equity)", section)
    assert not re.search(r"(cash|pnl|equity)[^\n]*reserved_budget_usd", section)
    for alert in ("alert", "Alert", "Incident"):
        assert f">{alert}" not in section


def test_o17_no_mutation_or_realtime_primitives() -> None:
    app_source = page_source()
    api_source = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    combined = app_source + api_source + _ops_stories_section()
    for banned in ("useMutation", "WebSocket", "refetchInterval", "setInterval",
                   "setTimeout", "localStorage", "sendBeacon"):
        assert banned not in combined, banned
    # S10-CC-STREAM-01: OpsView owns no realtime loop; only the centralized shell
    # StreamRefreshController may construct the single browser stream.
    assert "EventSource" not in api_source + _ops_stories_section() + _ops_frontend_section()
    assert app_source.count("new EventSource(") == 1
    controller = app_source[app_source.index("function StreamRefreshController("):]
    controller = controller[: controller.index("\n}\n")]
    assert app_source.count("EventSource") == controller.count("EventSource")
    # S10-CC-CMD-01: the one POST is the central command transport in api.ts; app.tsx has none.
    assert not re.search(r"\b(POST|PUT|PATCH|DELETE)\b", app_source)
    assert re.findall(r"\b(POST|PUT|PATCH|DELETE)\b", api_source) == ["POST"]
    assert api_source.count('method: "GET"') == 1 and api_source.count('method: "POST"') == 1
    # The OPS view only mounts the approved policy-command control; it owns no command logic.
    section = _ops_frontend_section()
    assert section.count("Command") == section.count("<PolicyCommands portfolio={data} />") == 1
    for owned in ("executeCommand", "newCommandRequest", "useCommandController", "fetch("):
        assert owned not in section, owned
    for label in (">Run<", ">Approve<", ">Apply<", ">Allocate<", ">Pause<", ">Arm<", ">Halt<",
                  ">Cancel<", ">Trade<", ">Reconcile<", ">Revoke<"):
        assert label not in app_source, label


def test_o18_storybook_closes_every_ops_request() -> None:
    stories = _ops_stories_section()
    for intercepted in ('"/api/ops/portfolio"', '"/api/ops/*"', '"/api/gateway/status"',
                        '"/api/gateway/audit"', '"/api/gateway/*"', '"/api/paper/summary"',
                        '"/api/paper/risk"', '"/api/paper/*"'):
        assert intercepted in stories, intercepted
    for story in ("OpsAllSourcesAvailable", "OpsEndedPolicy", "OpsNoActivePolicy", "OpsCapacityRejectedRestriction",
                  "OpsGatewayUnavailable", "OpsPaperUnavailable", "OpsRecordedRestrictedLive",
                  "OpsAgentImprovementVerified", "OpsAgentImprovementUnavailable", "OpsResearchLoopStopped", "OpsLocalModelNote"):
        assert f"export const {story} = meta.story(" in stories, story
    # S10-CAP-BOT-IMPROVEMENT-01: +2 stories; research cycle: +1; S10-CAP-FINAL-CONTROL-CENTER-01: +1 and the tabs in the address.
    assert re.findall(r'args: \{ path: "(/ops[^"]*)" \}', stories) == ["/ops"] * 7 + ["/ops?tab=improvement"] * 2 + ["/ops?tab=operations"] * 3  # the last one: S10-XL-OPERATIONAL-CLOSURE-02
    assert stories.count("opsHandlers.fallback") == 12
    assert not re.search(r"https?://", stories)
    preview = (ROOT / "src" / "operator_cockpit_frontend" / ".storybook" / "preview.ts").read_text(
        encoding="utf-8"
    )
    assert 'http.all("/api/*"' in preview and "print.error()" in preview


# ---------------------------------------------------------------------------
# S10-CAP-BOT-IMPROVEMENT-01 (W11) opt-in agent improvement / recovery projection
# ---------------------------------------------------------------------------

AGENT_ROUTE = "/api/ops/agent-improvement"
AGENT_RELEASE = "689031553437337729fcc6ebcc3299a3d3d3e9be"  # merged PR #288 main, this WP's base
_AGENT: dict = {}


def _agent_export(base: Path, b4_scratches: list, **extra) -> tuple[Path, str, bytes]:
    base.mkdir(parents=True, exist_ok=True)
    out = (base / "proj.json").resolve()
    ids = [B4T._receipt(s)["receipt_id"] for s in b4_scratches]
    args = type("Args", (), dict(dict(command="export", b4_scratch=b4_scratches, expected_b4_receipt=ids,
                                      a9_scratch=None, expected_a9_receipt=None, intake=None, expected_intake=None,
                                      inspection=[], expected_inspection=[], inspection_target=[],
                                      release_head=AGENT_RELEASE, out=out), **extra))()
    got = A9CLI.run_safe(args)
    assert got["status"] == "EXPORTED", got
    data = out.read_bytes()
    assert hashlib.sha256(data).hexdigest() == got["projection_sha256"]
    return out, got["projection_sha256"], data


def _agent_world() -> dict:
    """Two real sealed native B4 v1 campaigns over refused (unverifiable) cases: no pin needed; then one real
    export through the A9 runner (cached; the files live outside the repository)."""
    if not _AGENT:
        import tempfile

        base = Path(tempfile.mkdtemp(prefix="a9-cockpit-")).resolve()
        scratches = []
        for name, route in (("one", "FULL_SHARED_CASE"), ("two", "SOURCE_REVIEW")):
            manifest, root, scratch = B4T._campaign(base / name, [(None, "B2", B4T.FAKE_B2, route)])
            assert B4T._run(manifest, root, scratch)["status"] == "RUN_COMPLETE"
            scratches.append(scratch)
        path, digest, data = _agent_export(base / "export", scratches)
        _AGENT.update(base=base, scratches=scratches, path=path, digest=digest, data=data,
                      trees=[B4T._tree(s) for s in scratches])
    return _AGENT


def _agent_app(path: Path | None, digest: str | None):
    return cockpit.create_app(cockpit.CockpitConfig(
        None, None, agent_improvement_projection_path=path, agent_improvement_projection_sha256=digest))


def _agent_file(tmp_path: Path, name: str, data: bytes) -> tuple[Path, str]:
    path = (tmp_path / name).resolve()
    path.write_bytes(data)
    return path, hashlib.sha256(data).hexdigest()


def _rehash(value: dict) -> bytes:
    """A forger's projection: edited, projection id recomputed, canonical bytes (the pin is the only defence)."""
    body = {k: v for k, v in value.items() if k != "projection_id"}
    return agent_ops.canonical_bytes(dict(body, projection_id=agent_ops.projection_id(body)))


def malformed(data: bytes) -> list:
    """Every leaf and container of a valid projection replaced by every wrong JSON shape a byte pin can still carry."""
    out = []

    def paths(value, path=()):
        yield path
        for key, item in value.items() if type(value) is dict else enumerate(value) if type(value) is list else ():
            yield from paths(item, path + (key,))
    base = json.loads(data)
    for path in list(paths(base))[1:]:
        for token in (b"{}", b"[]", b"[{}]", b'{"a":[1]}', b"1e999", b"-1e999", b"1.5", b"-1", b'"\\ud800"', b'"x y"',
                      b"123456789012345678901234567890"):
            value = json.loads(data)
            node = value
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = "@@F02@@"
            body = {k: v for k, v in value.items() if k != "projection_id"}
            if token in (b"1e999", b"-1e999", b'"\\ud800"') or path[0] == "projection_id":
                raw = agent_ops.canonical_bytes(value).replace(b'"@@F02@@"', token)
            else:  # well-formed JSON: the forger also recomputes the projection id
                node[path[-1]] = json.loads(token)
                raw = _rehash(dict(body))
            out.append(raw)
    return out + [b'{"a":' + b"[" * 100000 + b"]" * 100000 + b"}", b"[" * 900 + b"]" * 900, b'"\\ud800"', b"1e999"]


def _domain(app) -> dict:
    return {route.path: set(route.methods or ()) for route in app.routes if route.path.startswith("/api/")}


def test_verified_operations_projection_and_readonly_route(tmp_path, monkeypatch) -> None:
    """R007: export only after native cold verification; the opt-in GET serves exactly the pinned bytes."""
    import shutil

    from tests.tools.alpha import test_run_bot_improvement as A9T

    world = _agent_world()
    projection = json.loads(world["data"])
    assert world["data"] == agent_ops.canonical_bytes(projection)
    assert projection["lineage"]["b4_receipt_ids"] == [B4T._receipt(s)["receipt_id"] for s in world["scratches"]]
    assert projection["verification_basis"] == "OFFLINE_NATIVE_COLD_VERIFY_BEFORE_EXPORT"
    assert projection["currentness"] == "RECORDED_OFFLINE_NOT_A_FRESH_HOST_PROVIDER_OR_ACCOUNT_CHECK"
    assert projection["authorship"] == "NOT_AUTHENTICATED_PIN_BINDS_BYTES_ONLY"
    assert projection["authority"]["read_only"] is True and projection["economics"]["authority"] == "NONE"
    text = world["data"].decode("utf-8")
    assert str(world["base"]) not in text and "\\" not in text and "/tmp" not in text.lower()  # no paths
    # export never changes the native evidence it verified
    assert [B4T._tree(s) for s in world["scratches"]] == world["trees"]
    # default cockpit: exactly the 38 fixed paths, no agent route
    default = _agent_app(None, None)
    assert len(_domain(default)) == 38 and AGENT_ROUTE not in _domain(default)
    assert _get(default, AGENT_ROUTE)[0] == 404
    configured = _agent_app(world["path"], world["digest"])
    domain = _domain(configured)
    assert len(domain) == 39 and domain[AGENT_ROUTE] == {"GET"}
    assert set(domain) - set(_domain(default)) == {AGENT_ROUTE}
    status, body = _get(configured, AGENT_ROUTE)
    assert status == 200
    assert body == {"projection": projection, "projection_sha256": world["digest"], "label": agent_ops.LABEL}
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert _method(configured, AGENT_ROUTE, method) == 405, method
    for query in ("?path=/etc/passwd", "?sha256=" + "0" * 64, "?x", "?a=1&a=2"):
        assert _get(configured, AGENT_ROUTE + query) == INVALID, query
    # read on every request: a later byte change is refused, never served from a cache
    swapped, _ = _agent_file(tmp_path, "swap.json", world["data"])
    app = _agent_app(swapped, world["digest"])
    assert _get(app, AGENT_ROUTE)[0] == 200
    swapped.write_bytes(world["data"].replace(b'"case-01"', b'"case-02"', 1))
    assert _get(app, AGENT_ROUTE) == UNAVAILABLE
    # F1: the real native verify accepts, then the root receipt, lock or layout changes before it is consumed, or the
    # bytes change while the projection is built: one closed stop, no projection, nothing else touched
    def exported(name, scratch, **extra):
        ids = [B4T._receipt(world["scratches"][0])["receipt_id"]]
        out = (tmp_path / (name + ".json")).resolve()
        got = A9CLI.run_safe(type("Args", (), dict(dict(
            command="export", b4_scratch=[scratch], expected_b4_receipt=ids, a9_scratch=None, expected_a9_receipt=None,
            intake=None, expected_intake=None, inspection=[], expected_inspection=[], inspection_target=[],
            release_head=AGENT_RELEASE, out=out), **extra))())
        assert (got["status"] == "EXPORTED") == out.exists(), name
        return got

    def claim(core):
        core["totals"]["cases"] = 99
    for name, owner, seam, effect in (
            ("same-id", A9CLI.B4, "verify", lambda s: A9T._forged(s, A9CLI.NR.finalize, rehash=False, change=claim)),
            ("rehashed", A9CLI.B4, "verify", lambda s: A9T._forged(s, A9CLI.NR.finalize, rehash=True, change=claim)),
            ("empty-dir", A9CLI.B4, "verify", lambda s: (s / "inputs" / "case-01" / "inputs" / "late").mkdir()),
            ("lock", A9CLI.B4, "verify", lambda s: (s / "active.lock").write_bytes(b"{}")),
            ("during", A9CLI.BI, "build_projection", lambda s: A9T._forged(s, A9CLI.NR.finalize, rehash=True, change=claim)),
            ("during-lock", A9CLI.BI, "build_projection", lambda s: (s / "active.lock").write_bytes(b"{}"))):
        target = (tmp_path / ("f1-" + name)).resolve()
        shutil.copytree(world["scratches"][0], target)
        before = B4T._tree(target)
        monkeypatch.setattr(owner, seam, A9T._after(getattr(owner, seam), lambda: effect(target)))  # noqa: B023
        got = exported("f1-" + name, target)
        monkeypatch.undo()
        want = "ACTIVE_WRITER_PRESENT" if name.endswith("lock") else "EVIDENCE_CHANGED_AFTER_CAPTURE"
        assert got == {"status": "STOPPED", "reason_code": want}, (name, got)
        now = B4T._tree(target)
        assert {k for k in set(before) | set(now) if before.get(k) != now.get(k)} <= {"receipt.json", "active.lock"}, name
    # the consume checkpoint on its own: a swap that is undone before the final checkpoint still stops
    target = (tmp_path / "f1-transient").resolve()
    shutil.copytree(world["scratches"][0], target)
    kept = (target / "receipt.json").read_bytes()
    monkeypatch.setattr(A9CLI.B4, "verify", A9T._after(A9CLI.B4.verify, lambda: A9T._forged(
        target, A9CLI.NR.finalize, rehash=True, change=claim)))
    monkeypatch.setattr(A9CLI.BI, "build_projection", A9T._after(
        A9CLI.BI.build_projection, lambda: (target / "receipt.json").write_bytes(kept)))
    assert exported("f1-transient", target) == {"status": "STOPPED", "reason_code": "EVIDENCE_CHANGED_AFTER_CAPTURE"}
    monkeypatch.undo()
    # content-addressed consumption: captured bytes that only claim the verified id are refused even if nothing moves
    raw = json.loads((world["scratches"][0] / "receipt.json").read_bytes())
    claim(raw["core"])
    with pytest.raises(A9CLI.STOPS):
        A9CLI._consumed(A9CLI._receipt_bytes(raw), A9CLI.NR.finalize, raw["receipt_id"], raw["receipt_id"], "B4_RECEIPT")
    got = exported("wrong-id", world["scratches"][0], expected_b4_receipt=[B4T._receipt(world["scratches"][1])["receipt_id"]])
    assert got == {"status": "STOPPED", "reason_code": "B4_RECEIPT_ID_MISMATCH"}
    for extra in ({"expected_b4_receipt": []}, {"inspection": [tmp_path / "i.json"]}, {"expected_a9_receipt": "x"}):
        assert exported("pairs", world["scratches"][0], **extra)["reason_code"] == "EXPORT_EXPECTATION_MISSING"
    inside = exported("inside", world["scratches"][0], out=(world["scratches"][0] / "journal" / "p.json"))
    assert inside == {"status": "STOPPED", "reason_code": "OUTPUT_PATH_UNUSABLE"}
    assert [B4T._tree(s) for s in world["scratches"]] == world["trees"]
    # F3: two actual hard-killed native B4 scratches (torn journal; lock left behind) through inspect -> export -> GET
    out = (tmp_path / "rec").resolve()
    out.mkdir()
    records, targets = [], []
    for name, mode, k in (("torn", "torn", 2), ("locked", "after", 1)):
        manifest, root, scratch = B4T._campaign(tmp_path / name, [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
        assert A9T._kill(mode, k, manifest, root, scratch) == 9
        if name == "torn":
            os.unlink(scratch / "active.lock")
        records.append(A9T._inspect(scratch, "B4", out / (name + ".json"))[1])
        targets.append(scratch)
    assert [r["classification"] for r in records] == ["TORN_UNCERTAIN", "WRITER_MAY_BE_ACTIVE"]
    kept = [B4T._tree(s) for s in targets]
    rec = dict(inspection=[out / "torn.json", out / "locked.json"], inspection_target=targets,
               expected_inspection=[r["inspection_id"] for r in records])
    path, digest, data = _agent_export(tmp_path / "recovery-export", world["scratches"], **rec)
    status, body = _get(_agent_app(path, digest), AGENT_ROUTE)
    assert status == 200 and body["projection"]["recovery"] == [
        {"inspection_id": r["inspection_id"], "kind": "B4", "classification": r["classification"],
         "allowed_next": r["allowed_next"], "lock_present": r["lock_present"]} for r in records]
    assert body["projection"]["cases"] == projection["cases"] and body["projection"]["roles"] == projection["roles"]
    assert set(body["projection"]["authority"].values()) == {True, "NONE"}  # a recovery record stays non-actionable
    assert _method(_agent_app(path, digest), AGENT_ROUTE, "POST") == 405 and [B4T._tree(s) for s in targets] == kept
    # a self-consistent claim is not native truth: forged, foreign, swapped, stale or tainted records refuse unwritten
    BI = A9CLI.BI

    def bad(name, value, target, code, expected=None):
        file = (out / (name + ".json")).resolve()
        file.write_bytes(A9CLI.SG.canonical_bytes(value) if type(value) is dict else value)
        got = exported("f3-" + name, world["scratches"][0], inspection=[file], inspection_target=[target],
                       expected_inspection=[expected or (value["inspection_id"] if type(value) is dict else "x")])
        assert got == {"status": "STOPPED", "reason_code": code}, (name, got)

    def rehashed(value, **over):
        fields = {k: v for k, v in dict(value, **over).items() if k != "inspection_id"}
        return dict(fields, inspection_id=BI.ident("inspection", fields))
    torn, locked = records
    moved = "TARGET_CHANGED_SINCE_INSPECTION"
    sha = torn["target_inventory_sha256"]
    bad("fabricated", BI.inspection_record("B4", "TORN_UNCERTAIN", "0" * 64, 1, False, torn["detail"]), targets[0], moved)
    bad("false-class", BI.inspection_record("B4", "UNLOCKED_INCOMPLETE", sha, torn["target_files"], False, {
        "basis": "NATIVE_B4_REPLAY_OK", "campaign_id": "b4campaign:sha256:" + "1" * 64, "events": 1}), targets[0], moved)
    bad("unknown-writer", BI.inspection_record("B4", "TORN_UNCERTAIN", locked["target_inventory_sha256"],
                                               locked["target_files"], False, torn["detail"]), targets[1], moved)
    bad("other-target", torn, targets[1], moved)
    bad("other-scratch", torn, world["scratches"][0], moved)
    bad("wrong-id", torn, targets[0], "INSPECTION_MISMATCH", expected=locked["inspection_id"])
    bad("authority", rehashed(torn, authorizes="NATIVE_RESUME"), targets[0], "INSPECTION_INVALID")
    bad("witness", rehashed(torn, death_witness="LOCK_OLD"), targets[0], "INSPECTION_INVALID")
    bad("next", rehashed(locked, allowed_next="NATIVE_RESUME"), targets[1], "INSPECTION_INVALID")
    bad("noncanonical", json.dumps(torn).encode(), targets[0], "INSPECTION_MISMATCH", expected=torn["inspection_id"])
    for index, token in enumerate((b"[]", b"{}", b"[{}]", b"1e999", b'"\\ud800"', b"null")):
        for key in ("inspection_id", "classification", "target_files", "detail", "kind"):
            value = A9CLI.SG.canonical_bytes(dict(torn, **{key: "@@"})).replace(b'"@@"', token)
            bad("type-%d-%s" % (index, key), value, targets[0], "INSPECTION_INVALID", expected=torn["inspection_id"])
    for name, path_, make, undo in (
            ("bytes", targets[0] / "journal" / "000009.json", lambda p: p.write_bytes(b"x"), os.unlink),
            ("empty-dir", targets[0] / "inputs" / "case-01" / "inputs" / "late", lambda p: p.mkdir(), os.rmdir),
            ("writer", targets[0] / "active.lock", lambda p: p.write_bytes(b"{}"), os.unlink)):
        make(path_)
        bad("changed-" + name, torn, targets[0], moved)
        undo(path_)
        monkeypatch.setattr(BI, "build_projection", A9T._after(BI.build_projection, lambda: make(path_)))  # noqa: B023
        bad("late-" + name, torn, targets[0], moved)  # the final checkpoint, directly before the write
        monkeypatch.undo()
        undo(path_)
    assert [B4T._tree(s) for s in targets] == kept and [B4T._tree(s) for s in world["scratches"]] == world["trees"]
    # the serving module never imports a native verifier or runner, nor touches the socket guard
    served = (ROOT / "src" / "operator_cockpit_agent_ops.py").read_text(encoding="utf-8")
    assert "no_network" not in served.split('"""', 2)[2] and "tools" not in _imports(served)


def test_nine_role_denominators_and_readside_truth(tmp_path) -> None:
    """R008: every original B4 case keeps its exact A1-A9 denominator; unknown stays unknown; impossible
    denominators or identities refuse; existing ops projections are untouched."""
    world = _agent_world()
    projection = json.loads(world["data"])
    assert len(projection["cases"]) == 2
    for case, scratch in zip(projection["cases"], world["scratches"]):
        native = B4T._receipt(scratch)["core"]["cases"][0]
        assert [r["role"] for r in case["roles"]] == list(agent_ops.ROLES)
        assert case["denominator"]["slots"] == 9 and sum(
            case["denominator"][s.lower()] for s in agent_ops.STATES) == 9
        assert [r["reason"] for r in case["roles"]] == [t["reason"] for t in native["tasks"]]
        assert case["verify_status"] == native["verify"]["status"] != "VERIFIED"
        for cell in case["roles"]:
            assert cell["latency_status"] == "UNKNOWN_NOT_OBSERVED" and cell["api_calls"] is None
            assert cell["overlay"] == {"kind": "NONE", "receipt_id": None, "status": None}
    assert projection["roles"]["A9"]["slots"] == 2 and projection["roles"]["A9"]["usage_unknown"] == 2
    assert projection["roles"]["A9"]["latency_unknown"] == 2  # unknown, never zero
    assert projection["proposal"] is None and projection["lineage"]["a9_receipt_id"] is None
    assert projection["evidence_classes"]["engineered_vs_operational"] == "ENGINEERED_OFFLINE_NOT_OPERATIONAL"
    # impossible denominators / identities refuse even when the forger recomputes the id and repins
    forged = []
    bad = json.loads(world["data"])
    bad["cases"][0]["denominator"]["consumed"] += 1
    forged.append(bad)
    bad = json.loads(world["data"])
    bad["roles"]["A1"]["consumed"] = 7
    forged.append(bad)
    bad = json.loads(world["data"])
    bad["cases"][1]["case_id"] = bad["cases"][0]["case_id"]
    forged.append(bad)
    bad = json.loads(world["data"])
    bad["cases"][0]["roles"][8]["overlay"] = {"kind": "A9_SUCCESSOR_W10", "receipt_id": "a9receipt:sha256:" + "1" * 64,
                                              "status": "PENDING_SIDE27_REVIEW"}
    forged.append(bad)  # an overlay with no lineage
    bad = json.loads(world["data"])
    bad["cases"][0]["roles"][0]["state"] = "SKIPPED"
    bad["cases"][0]["roles"][0]["attempted"] = True
    forged.append(bad)  # a skipped slot that claims an attempt
    for index, value in enumerate(forged):
        path, digest = _agent_file(tmp_path, "forged-%d.json" % index, _rehash(value))
        assert _get(_agent_app(path, digest), AGENT_ROUTE) == UNAVAILABLE, index
    # the existing portfolio projection and default route set are unchanged by the opt-in route
    assert _agent_app(world["path"], world["digest"]).routes is not None
    assert [p for p in _domain(_agent_app(world["path"], world["digest"])) if p.startswith("/api/ops")] == [
        ROUTE, AGENT_ROUTE]
    if not PIN:
        pytest.skip("POLYMARKET_HERMES_PIN_ROOT not set: pinned full B3 shared-case part only (D001)")
    ev = B4T.pinned_evidence()
    base = (tmp_path / "pinned").resolve()
    manifest, root, scratch = B4T._campaign(base, [
        (ev["base"] / "inputs" / "b2-refused", "B2", ev["b2-refused"], "FULL_SHARED_CASE"),
        (ev["base"] / "inputs" / "b3", "B3", ev["b3"], "FULL_SHARED_CASE")])
    assert B4T._run(manifest, root, scratch)["status"] == "RUN_COMPLETE"
    _, digest, data = _agent_export(base / "export", [scratch])
    real = json.loads(data)
    native = B4T._receipt(scratch)["core"]["cases"]
    for case, item in zip(real["cases"], native):
        assert case["source_kind"] == item["source_kind"] and case["case_id"] == item["case_id"]
        states = {r["role"]: r["state"] for r in case["roles"]}
        mapped = {"COMPLETED_CONSUMED": "CONSUMED", "SKIPPED": "SKIPPED"}
        assert states == {t["role"]: mapped[t["status"]] for t in item["tasks"]}
        assert states["A8"] == states["A9"] == "SKIPPED"
    assert {r["role"]: r["native_status"] for r in real["cases"][0]["roles"]}["A6"] == "REFUSED"  # native refusal kept
    b3 = real["cases"][1]
    assert b3["source_kind"] == "B3" and {r["role"]: r["state"] for r in b3["roles"]}["A7"] == "CONSUMED"
    assert real["roles"]["A3"]["usage_observed"] >= 1  # recorded W01 usage only where native recorded it
    status, body = _get(_agent_app(base / "export" / "proj.json", digest), AGENT_ROUTE)
    assert status == 200 and body["projection"] == real


def test_ops_ui_evidence_contract() -> None:
    """R011: one read-only panel inside the existing /ops view, distinct states, current components only."""
    app_source = page_source()
    api_source = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    section = _ops_frontend_section()
    assert re.findall(r'\{ path: "(/[a-z]+)"', app_source) == [
        "/overview", "/markets", "/experiments", "/strategies", "/hermes", "/alpha", "/ops", "/paper", "/audit"]
    assert section.count("useQuery(opsAgentImprovementQuery)") == 1
    assert section.count("<AgentImprovementPanel projection={agentImprovement} />") == 1
    panel = section[section.index("function AgentImprovementPanel"):]
    panel = panel[: panel.index("\n}\n")]
    assert "<QueryState" in panel and '"NOT_FOUND"' in panel and "not configured" in panel
    assert "Recorded offline verified projection — not a fresh host, provider or account check." in panel
    assert "does not authenticate who produced them" in panel and "no\n        economic" in panel
    body = section[section.index("function AgentImprovementBody"):section.index("function AgentImprovementPanel")]
    for shown in ("Nine-role denominators", "Usage recorded / unknown", "Latency unknown", "never counted as zero",
                  "Recovery inspections", "pending independent review", "Evidence as of (recorded)",
                  "data.evidence_as_of ?? \"Unknown\"", "economics.status", "B5-A receipt (A8 successor)",
                  "A9 receipt (W10 successor)"):
        assert shown in body, shown
    for control in ("<button", "onClick", "<form", "<input", "useMutation", "fetch(", "Command"):
        assert control not in panel + body, control
    query = api_source[api_source.index("export const opsAgentImprovementQuery"):]
    query = query[: query.index("});") + 3]
    assert '["cc", "ops", "agent-improvement"]' in query and '"/ops/agent-improvement"' in query
    assert "getJson<AgentImprovementResponse>" in query
    # the frontend DTO names exactly the backend's closed projection fields it renders
    typed = api_source[api_source.index("export type AgentProjection = {"):]
    typed = typed[: typed.index("\n};")]
    names = set(re.findall(r"^  ([a-z_0-9]+)\??:", typed, re.M))
    assert names - {"economic_review", "operations"} <= agent_ops.TOP_KEYS and {"lineage", "cases", "roles", "proposal", "recovery"} <= names
    cell = api_source[api_source.index("export type AgentRoleCell = {"):]
    assert set(re.findall(r"^  ([a-z_0-9]+):", cell[: cell.index("};")], re.M)) == agent_ops.ROLE_KEYS
    stories = _ops_stories_section()
    for story in ("OpsAgentImprovementVerified", "OpsAgentImprovementUnavailable"):
        assert f"export const {story} = meta.story(" in stories, story
    assert stories.count('"/api/ops/agent-improvement"') == 3
    assert "SOURCE_UNAVAILABLE\", 503" in stories


def test_projection_tamper_and_authority_refusal(tmp_path) -> None:
    """R012: unconditional closed negatives; nothing raw is ever echoed."""
    world = _agent_world()
    data, digest = world["data"], world["digest"]
    good, _ = _agent_file(tmp_path, "good.json", data)
    assert _get(_agent_app(good, digest), AGENT_ROUTE)[0] == 200
    # missing / partial / malformed configuration
    for path, sha in ((good, None), (None, digest), (Path("relative.json"), digest), (good, digest.upper()),
                      (good, "0" * 63), (good, 5)):
        with pytest.raises((ValueError, TypeError)):
            _agent_app(path, sha)
    for argv in (["--agent-improvement-projection", str(good)], ["--agent-improvement-projection-sha256", digest],
                 ["--agent-improvement-projection", "rel.json", "--agent-improvement-projection-sha256", digest]):
        with pytest.raises(SystemExit):
            cockpit.main(["--market-truth-store", "m", "--experiment-registry", "e", *argv])
    # wrong expected digest; missing file
    assert _get(_agent_app(good, "0" * 64), AGENT_ROUTE) == UNAVAILABLE
    assert _get(_agent_app((tmp_path / "absent.json").resolve(), digest), AGENT_ROUTE) == UNAVAILABLE
    # forged rehashed projection against the trusted pin
    value = json.loads(data)
    value["economics"] = {"status": "PROFITABLE", "authority": "NONE"}
    forged, _ = _agent_file(tmp_path, "forged.json", _rehash(value))
    assert _get(_agent_app(forged, digest), AGENT_ROUTE) == UNAVAILABLE
    # repinned but invalid: inconsistent ids, bad status/type, unexpected field, path, secret, authority claim
    variants = []
    for mutate in (
        lambda v: v.__setitem__("projection_id", "a9projection:sha256:" + "0" * 64),
        lambda v: v["cases"][0].__setitem__("verify_status", "verified"),
        lambda v: v["cases"][0]["roles"][0].__setitem__("requested", 1),
        lambda v: v["cases"][0]["roles"][0].__setitem__("api_calls", -1),
        lambda v: v.__setitem__("extra", True),
        lambda v: v["cases"][0].__setitem__("route", "C:/Users/x/evidence"),
        lambda v: v["cases"][0]["roles"][0].__setitem__("native_status", "ghp_abcdefghijklmnopqrstuvwxyz0123"),
        lambda v: v["authority"].__setitem__("approval", "GRANTED"),
        lambda v: v.__setitem__("currentness", "LIVE_CURRENT"),
        lambda v: v["lineage"].__setitem__("b4_receipt_ids", []),
        lambda v: v.__setitem__("release_head_sha", "HEAD"),
        lambda v: v.__setitem__("evidence_as_of", "yesterday"),
        lambda v: v.__setitem__("recovery", [{"inspection_id": "a9inspection:sha256:" + "2" * 64, "kind": "B4",
                                              "classification": "WRITER_MAY_BE_ACTIVE", "allowed_next": "NATIVE_RESUME",
                                              "lock_present": True}]),
    ):
        value = json.loads(data)
        mutate(value)
        forged_id = value["projection_id"] == "a9projection:sha256:" + "0" * 64
        variants.append(agent_ops.canonical_bytes(value) if forged_id else _rehash(value))
    variants += [
        json.dumps(json.loads(data), indent=1).encode("utf-8"),  # noncanonical bytes
        data[:-1] + b',"a":1,"a":2}',  # duplicate keys
        data.replace(b'"slots":9', b'"slots":NaN', 1),
        b"\xff" + data,
        b"",
        b"[]",
    ]
    # F3: every malformed leaf or container, with the exact digest of exactly those bytes, is one closed refusal in the
    # loader, and through the real route the same 503 (one GET per distinct field and shape)
    value = json.loads(data)
    value["recovery"] = [{"inspection_id": "a9inspection:sha256:" + "2" * 64, "kind": "B4",
                          "classification": "TORN_UNCERTAIN", "allowed_next": "DISTINCT_NEXT_CYCLE_ONLY",
                          "lock_present": False}]
    value["cases"] = value["cases"][:1]
    value["lineage"]["b4_receipt_ids"] = value["lineage"]["b4_receipt_ids"][:1]
    value["roles"] = agent_ops._summaries(value["cases"])
    based = _rehash(value)
    agent_ops.validate_projection(based)
    broken = malformed(based)
    assert len(broken) > 1500
    for raw in broken:
        with pytest.raises(agent_ops.AgentOpsUnavailable):
            agent_ops.validate_projection(raw)
    variants += broken[::40] + broken[-4:]
    for change in (lambda v: v["lineage"].__setitem__("b4_receipt_ids", [{}]),
                   lambda v: v["cases"][0]["roles"][0].__setitem__("state", {}),
                   lambda v: v["cases"][0]["roles"][0]["overlay"].__setitem__("kind", []),
                   lambda v: v["cases"][0].__setitem__("b4_receipt_id", {}),
                   lambda v: v["recovery"][0].__setitem__("classification", {}),
                   lambda v: v.__setitem__("schema_id", [])):
        value = json.loads(based)
        change(value)
        variants.append(_rehash(value))
    variants += [based.replace(b'"slots":9', b'"slots":1e999', 1), based.replace(b'"route":"', b'"route":"\\ud800', 1)]
    for index, raw in enumerate(variants):
        path = (tmp_path / ("bad-%02d.json" % index)).resolve()
        path.write_bytes(raw)
        status, body = _get(_agent_app(path, hashlib.sha256(raw).hexdigest()), AGENT_ROUTE)
        assert (status, body) == UNAVAILABLE, index
    # oversized, hardlinked and symlinked files refuse before parsing
    big = (tmp_path / "big.json").resolve()
    big.write_bytes(b" " * (agent_ops.MAX_PROJECTION_BYTES + 1))
    assert _get(_agent_app(big, hashlib.sha256(big.read_bytes()).hexdigest()), AGENT_ROUTE) == UNAVAILABLE
    linked = (tmp_path / "hard.json").resolve()
    os.link(good, linked)
    assert _get(_agent_app(linked, digest), AGENT_ROUTE) == UNAVAILABLE
    os.unlink(linked)
    try:
        (tmp_path / "sym.json").symlink_to(good)
    except OSError:
        pass  # symlink creation needs privilege on some Windows hosts; the lstat check is shared with hardlinks
    else:
        assert _get(_agent_app((tmp_path / "sym.json"), digest), AGENT_ROUTE) == UNAVAILABLE
    # the good pin still serves; no browser-supplied path or digest; no mutation surface
    app = _agent_app(good, digest)
    assert _get(app, AGENT_ROUTE + "?path=" + str(forged)) == INVALID
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert _method(app, AGENT_ROUTE, method) == 405
    source = COCKPIT.read_text(encoding="utf-8")
    assert re.findall(r"@app\.(post|put|patch|delete|websocket|api_route)\(([^)]*)\)", source) == [
        ("post", '"/api/commands/session"'), ("post", '"/api/commands/session/revoke"'),
        ("post", '"/api/commands/execute"'),
        ("post", '"/api/chat/session"'), ("post", '"/api/chat/session/revoke"'),
        ("post", '"/api/chat/requests"'), ("post", '"/api/chat/requests/{request_id}/cancel"')]
    route = source[source.index("def ops_agent_improvement"):]
    route = route[: route.index("\n\n")]
    assert "return _improvement(projection_path, projection_sha256)" in route and "request.query_params" in route
    reader = source[source.index("def _improvement("):source.index("def _research_loop(")]
    assert "return agent_ops.load_projection(path, digest)" in reader and "SOURCE_UNAVAILABLE" in reader
    block = source[source.index("# S10-CAP-BOT-IMPROVEMENT-01: opt-in recorded offline A9"):source.index(
        "# S10-CC-STREAM-01: default-off same-origin")]
    for forbidden in ("environ", "getenv", "qualification", "af1", "tools.", "run_bot_improvement", "no_network",
                      "write", "open("):
        assert forbidden not in block, forbidden
        assert forbidden not in source.split('"""', 2)[2] or forbidden in ("qualification", "write", "open("), forbidden


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01: the optional operations section


def operations_body(paper: bool = True, kill: str = "CLEAR", made: str = "2026-12-14T00:00:00Z") -> dict:
    from src.data_layer.analytical_research import bot_improvement as BI
    receipts = [{"kind": kind, "receipt_id": agent_ops.RECEIPT_KINDS[kind] + ":sha256:" + str(n) * 64, "recorded_at": at}
                for n, (kind, at) in enumerate((("IMPROVEMENT", None), ("LEARNING", None), ("STUDY", "2026-12-13T00:00:00Z"), ("PAPER", None)))
                if paper or kind != "PAPER"]
    improvement = {"learning": {"reasons": ["COST_UNKNOWN"], "cost_per_event_usd": {"challenger": None}}, "evidence_origin": "CONTROLLED_FIXTURE",
                   "evidence_ceiling": "TECHNICAL_ONLY", "proposal": {"blockers": ["NO_GROUNDED_CANDIDATE"]}}
    return BI.operations_section(generated_at=made, receipts=receipts, improvement=improvement, kill_state=kill,
                                 paper={"live_preflight": {"reason_codes": ["REAL_ORIGIN_UNVERIFIED"]}} if paper else None)


def test_operations_section_shows_time_mode_cost_blockers_and_kill_state(tmp_path) -> None:
    base = json.loads(_agent_world()["data"])
    path, digest = _agent_file(tmp_path, "ops.json", _rehash(dict(base, operations=operations_body(kill="ENGAGED"))))
    status, body = _get(_agent_app(path, digest), AGENT_ROUTE)
    assert status == 200 and body["projection"]["currentness"] == "RECORDED_OFFLINE_NOT_A_FRESH_HOST_PROVIDER_OR_ACCOUNT_CHECK"
    section = body["projection"]["operations"]
    assert section["generated_at"] == "2026-12-14T00:00:00Z" and section["receipts"][-1]["recorded_at"] == "2026-12-13T00:00:00Z"
    assert (section["mode"], section["kill_state"], section["cost_per_event_usd"]) == ("PAPER", "ENGAGED", None)
    assert section["blockers"] == ["COST_UNKNOWN", "INTEGRATION_INCOMPLETE", "KILL_SWITCH_ENGAGED", "NO_GROUNDED_CANDIDATE", "REAL_ORIGIN_UNVERIFIED"]
    assert section["live_orders"] == section["capital_usd"] == 0
    offline = _rehash(dict(base, operations=operations_body(paper=False)))
    assert agent_ops.validate_projection(offline)["operations"]["mode"] == "OFFLINE"

    good = operations_body()
    broken = [dict(good, mode="LIVE"), dict(good, live_orders=1), dict(good, live_orders=False), dict(good, capital_usd=1), dict(good, note="x"),
              dict(good, kill_state="ENGAGED"), dict(good, evidence_ceiling="CONSISTENT_AS_RECORDED"), dict(good, cost_per_event_usd="cheap"),
              dict(good, blockers=[]), dict(good, blockers=["INTEGRATION_INCOMPLETE", "free text"]), dict(good, generated_at="2026-99-14T00:00:00Z"),
              dict(good, generated_at="2026-12-12T00:00:00Z"), dict(good, receipts=good["receipts"][:3]), dict(good, receipts=good["receipts"][::-1]),
              dict(good, receipts=[dict(good["receipts"][0], raw="payload"), *good["receipts"][1:]]), {}, [], None]
    for value in broken:
        with pytest.raises(agent_ops.AgentOpsUnavailable):
            agent_ops.validate_projection(_rehash(dict(base, operations=value)))


# ------------------------------------------------------------------ S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01 R005: the owner review


def economic_review(account: object = None, cost: str | None = "31") -> dict:
    from tests.data_layer.analytical_research import test_economic_review as ERT
    costs = None if cost is None else ERT.costs(cost)
    return ERT.ER.build_review(ERT.state(ERT.study("1" * 64, 0)), entries=4, as_of=ERT.NOW, open_paths=3, account=account,
                               records=ERT.bound(ERT.policy(), costs))


def test_economic_review_projection(tmp_path) -> None:
    from src.data_layer.analytical_research import economic_review as ER
    from tests.data_layer.analytical_research import test_economic_review as ERT
    world = _agent_world()
    review = economic_review()
    source = tmp_path / "economic_review.json"
    source.write_bytes(ERT.raw(review))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    path, pinned, data = _agent_export(tmp_path / "with", world["scratches"], economic_review=source, expected_economic_review=digest)
    status, body = _get(_agent_app(path, pinned), AGENT_ROUTE)
    assert status == 200
    shown = body["projection"]["economic_review"]
    assert shown["mission"] == {"version": "s10-research-mission-v1", "sha256": agent_ops.MISSION_SHA256, "text": ER.MISSION_TEXT}
    assert agent_ops.MISSION_SHA256 == ER.MISSION_SHA256 and shown["review_sha256"] == digest
    assert [w["net"] for w in shown["windows"]] == [{"status": "NOT_YET_MEASURABLE", "amount": None, "code": "LIVE_ACCOUNTING_INGRESS_ABSENT"}] * 3
    assert shown["windows"][0]["costs"] == {"status": "KNOWN", "amount": "30.300000", "code": None}
    assert (shown["stage"], shown["evidence_class"], shown["recommendation"], shown["incumbent"]) == (
        "RESEARCH_ONLY", "DEVELOPMENT_STUDY", "CONTINUE_RESEARCH", "NO_TRADE")
    assert shown["challenger"] == {"trial_id": "1" * 64, "family": "f1", "gap_cents": "2.0800", "evidence_label": "DEVELOPMENT_ONLY"}
    assert shown["rejections"] == [{"code": "EXECUTION_UNECONOMIC", "count": 1}] and shown["as_of"] == ERT.NOW
    assert str(tmp_path) not in data.decode("utf-8")
    # Without a review the export is byte for byte the earlier projection, and the section never changes the rest.
    assert _agent_export(tmp_path / "without", world["scratches"])[2] == world["data"]
    base = json.loads(world["data"])
    assert {k: v for k, v in body["projection"].items() if k not in ("economic_review", "projection_id")} == {
        k: v for k, v in base.items() if k != "projection_id"}
    # An unknown cost is shown as unknown; a fixture keeps its label and its section has no net either.
    unknown = ER.section(economic_review(cost=None))
    assert [w["costs"] for w in unknown["windows"]] == [{"status": "UNKNOWN", "amount": None, "code": "COST_RECORD_MISSING"}] * 3
    fixture = ER.section(economic_review(ERT.account(*ERT.traded("200"), *ERT.traded("200", 2))))
    assert fixture["evidence_class"] == "CONTROLLED_FIXTURE" and fixture["recommendation"] == "REVIEW_CANDIDATE"
    for section in (unknown, fixture):
        served = agent_ops.validate_projection(_rehash(dict(base, economic_review=section)))
        assert all(w["net"]["amount"] is None for w in served["economic_review"]["windows"])

    good = ER.section(review)
    window = good["windows"][0]

    def first(**change):
        return dict(good, windows=[dict(window, **change), *good["windows"][1:]])
    real = {"status": "KNOWN", "amount": "68.700000", "code": None}
    broken = [first(net=real), first(net=dict(window["net"], amount="0")), first(net=dict(window["net"], status="UNKNOWN")),
              first(costs=dict(unknown["windows"][0]["costs"], amount="0.000000")), first(costs=dict(real, code="X")), first(costs=dict(real, amount="1")),
              first(currency=None), first(independent_events=5), first(decision="REVIEW_CANDIDATE"), first(reasons=[]), first(days=31), first(note="x"),
              dict(good, recommendation="REVIEW_CANDIDATE"), dict(fixture, evidence_class="DEVELOPMENT_STUDY"), dict(good, evidence_class="VERIFIED_LIVE"),
              dict(good, stage="LIVE"), dict(good, advice_only=False), dict(good, incumbent="MODEL"), dict(good, as_of="2026-12-20T00:00:00Z"),
              dict(good, mission=dict(good["mission"], text="Trade more.")), dict(good, windows=good["windows"][:2]), dict(good, codes=["free text"]),
              dict(good, mission=dict(good["mission"], text="Trade more.", sha256=hashlib.sha256(b"Trade more.").hexdigest())),
              dict(good, challenger=dict(good["challenger"], family="C:\\Users\\x")), dict(good, challenger=dict(good["challenger"], gap_cents=2.08)),
              dict(good, challenger=dict(good["challenger"], evidence_label="INDEPENDENT")), dict(good, path="/var/lib/x"),
              dict(good, attempts=dict(good["attempts"], exploratory=1)), dict(good, attempts=dict(good["attempts"], cumulative_nominal="0.000000")),
              dict(good, owner_records=dict(good["owner_records"], policy={"sha256": None, "code": None})),
              dict(good, owner_records=dict(good["owner_records"], policy={"sha256": None, "code": "POLICY_RECORD_MISSING"})),
              dict(good, rejections=[{"code": "EXECUTION_UNECONOMIC", "count": 0}]), dict(good, owner_decisions_required=["api_key"]), {}, [], None]
    agent_ops.validate_projection(_rehash(dict(base, economic_review=good)))
    for value in broken:
        with pytest.raises(agent_ops.AgentOpsUnavailable):
            agent_ops.validate_projection(_rehash(dict(base, economic_review=value)))
    small = {k: v for k, v in json.loads(data).items()}
    for raw in malformed(agent_ops.canonical_bytes({"economic_review": small["economic_review"], "projection_id": "x"})):
        try:
            value = json.loads(raw)["economic_review"]
        except (ValueError, RecursionError, KeyError, TypeError):
            continue
        if value != good and value != dict(good, rejections=[]):  # no rejection yet is a valid state
            with pytest.raises(agent_ops.AgentOpsUnavailable):
                agent_ops._economic_review(value)
    # The export itself: one exact digest, a closed review, no partial expectation.
    for change, code in ((dict(expected_economic_review="0" * 64), "ECONOMIC_REVIEW_DIGEST_MISMATCH"), (dict(expected_economic_review=None), "EXPORT_EXPECTATION_MISSING"),
                         (dict(economic_review=None), "EXPORT_EXPECTATION_MISSING")):
        assert _agent_refusal(tmp_path / "refused", world["scratches"], **dict(dict(economic_review=source, expected_economic_review=digest), **change)) == code
    for value, code in ((dict(review, schema_id="x"), "ECONOMIC_REVIEW_INVALID"), (dict(review, mission={"sha256": "0" * 64}), "ECONOMIC_REVIEW_INVALID"),
                        ({k: v for k, v in review.items() if k != "windows"}, "NATIVE_FIELD_SHAPE_INVALID")):
        source.write_bytes(ERT.raw(value))
        assert _agent_refusal(tmp_path / "refused", world["scratches"], economic_review=source,
                              expected_economic_review=hashlib.sha256(source.read_bytes()).hexdigest()) == code

    # The page: the optional field, the fixture label and an unknown figure that is never a zero.
    app, api = page_source(), (FRONTEND / "api.ts").read_text(encoding="utf-8")
    part = app[app.index("function Figure("):app.index("function AgentImprovementBody")]
    assert "economic_review?: EconomicReview;" in api and "data.economic_review !== undefined && <EconomicReviewSection" in app
    for text in ("review.mission.text", "test or simulated evidence", "never a real", "figure.amount !== null", "review.recommendation", "window.net", "window.costs"):
        assert text in part, text
    for control in ("<button", "onClick", "<form", "<input", "useMutation", "fetch(", "?? 0", "|| 0"):
        assert control not in part, control
    typed = api[api.index("export type EconomicReview = {"):]
    assert set(re.findall(r"^  ([a-z_0-9]+)\??:", typed[:typed.index("\n};")], re.M)) <= agent_ops.ECONOMIC_KEYS


def _agent_refusal(base: Path, b4_scratches: list, **extra) -> str:
    """The closed reason of one refused export; nothing is written."""
    with pytest.raises(AssertionError) as refused:
        _agent_export(base, b4_scratches, **extra)
    assert not (base / "proj.json").exists()
    return next(code for code in re.findall(r"[A-Z][A-Z_]{8,}", str(refused.value)) if code not in ("REFUSED", "EXPORTED", "STOPPED"))


# ------------------------------------------------------------------ S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: the recorded research cycle

LOOP_ROUTE = "/api/ops/research-loop"


def _loop(**changes) -> dict:
    return {"schema_id": "s10-research-status-v1", "as_of": "2020-01-01T00:00:00Z", "pilot_id": "pilot-6", "rules": "s10-optimization-rules-v6", "tick": {"status": "TRIAL_COMPLETE", "code": None},
            "ledger_head": {"ordinal": 5, "sha256": "a" * 64}, "starts_used": 1, "max_starts": 24, "valid_until": "2020-01-03T00:00:00Z", "next_tick_utc": "2020-01-01T03:00:00Z",
            "versions": [{"target": "SOURCE_ORDER", "role": None, "version": "CATALOG_ORDER", "last_decision": None, "waits_because": "TOO_FEW_LATER_RESULTS"}], "sources": [{"source_id": "github-releases", "reads": 3, "gave_a_row": 2}],
            "gaps": 1, "tool_candidates": 0, "paper": {"at": "2020-01-01T00:00:00Z", "entries": 10, "explore_entries": 1, "shortfall": 0, "net": {"STANDARD": "-1.5", "EXPLORE": "0"}}, "ideas": {"seen": 3, "ended": 1},
            "roles": [{"role": "SCOUT", "known": 0, "themes": 0, "state": "NOTHING_SAID"}], "open_gates": ["NO_ROLE_MEASURED"], "authorizes": "NOTHING", **changes}


def test_research_loop_shows_what_was_recorded_and_never_calls_old_or_stopped_running(tmp_path, monkeypatch) -> None:
    from src import operator_cockpit_agent_ops as agent_ops
    path = (tmp_path / "status.json").resolve()
    app = cockpit.create_app(cockpit.CockpitConfig(None, None, research_status_path=path))
    assert _get(app, LOOP_ROUTE) == UNAVAILABLE and _get(cockpit.create_app(cockpit.CockpitConfig(None, None)), LOOP_ROUTE)[0] == 404
    path.write_bytes(agent_ops.canonical_bytes(_loop()))
    code, body = _get(app, LOOP_ROUTE)
    assert code == 200 and body["condition"] == "STALE" and body["status"] == _loop() and "NOT_VERIFIED" in body["label"]
    assert _get(app, LOOP_ROUTE + "?path=x") == INVALID and all(_method(app, LOOP_ROUTE, m) == 405 for m in ("POST", "PUT", "DELETE"))
    seen = lambda now="2020-01-01T01:00:00Z", stale="2019-12-31T19:00:00Z", **c: (path.write_bytes(agent_ops.canonical_bytes(_loop(**c))), agent_ops.load_research_status(path, now, stale)["condition"])[1]  # noqa: E731
    assert seen() == "RUNNING" and seen(stale="2020-01-01T03:00:00Z") == "RUNNING" and seen(stale="2020-01-01T03:00:01Z") == "STALE" and seen(valid_until="2020-01-01T00:30:00Z") == "ENDED" and seen(paper=None, sources=[], roles=[], versions=[]) == "RUNNING"
    assert [seen(tick={"status": s, "code": "X"}) for s in ("STOPPED", "BLOCKED", "PAUSED")] == ["STOPPED", "BLOCKED", "PAUSED"]
    for bad in (dict(open_gates=5), dict(open_gates=[1, "A"]), dict(open_gates=None), dict(as_of="2021-01-01T00:00:00Z"), dict(next_tick_utc="2020-01-01T00:00:00Z"), dict(authorizes="ORDERS"), dict(schema_id="x"), dict(starts_used=-1), dict(starts_used=True), dict(tick={"status": "ok", "code": None}), dict(tick={"status": "OK"}), dict(extra=1), dict(open_gates=["<b>"]),
                dict(versions=[{"target": "<script>", "role": None, "version": None, "last_decision": None, "waits_because": None}]), dict(sources=[{"source_id": "x", "reads": "3", "gave_a_row": 1}]), dict(ideas={"seen": 1, "ended": 2}), dict(ledger_head={"ordinal": 1, "sha256": "x"}),
                dict(paper=dict(_loop()["paper"], explore_entries=11)), dict(paper=dict(_loop()["paper"], net={"STANDARD": "NaN", "EXPLORE": "0"})), dict(paper={}), dict(sources=None), dict(pilot_id="sk-" + "a" * 20)):
        with pytest.raises(agent_ops.AgentOpsUnavailable):
            seen(**bad)
    # Over the route: a tick that was due an hour ago may still be working, one that was due two hours ago was missed.
    at = lambda s: cockpit.time.strftime("%Y-%m-%dT%H:%M:%SZ", cockpit.time.gmtime(cockpit.time.time() + s))  # noqa: E731
    for due, condition in ((-3600, "RUNNING"), (-7200, "STALE")):
        path.write_bytes(agent_ops.canonical_bytes(_loop(as_of=at(due - 9000), next_tick_utc=at(due), valid_until=at(86400))))
        assert _get(app, LOOP_ROUTE)[1]["condition"] == condition
    path.write_bytes(json.dumps(_loop()).encode())  # the same content in another byte form
    assert _get(app, LOOP_ROUTE) == UNAVAILABLE


# ------------------------------------------------------------------ S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01: the status of the paper system

HOUR = 3600 * 10**9


def _paper_system(*changes) -> dict:
    """One whole status of a running system; ``changes`` are pairs of a dotted place and a value, or no value to take it away."""
    ns = 1_798_783_200 * 10**9  # 2027-01-01T06:00:00Z
    part = {"state": "RUNNING", "label": "REAL_PUBLIC_DATA", "reason": None, "last_ns": ns, "next_ns": None}
    knobs = {"min_edge": "0.030", "exploration_min_edge": "0.020", "exploration_percent": "10", "shrinkage": "0.25", "holding_hours": "72", "ranking_weight": "0.50", "size_multiplier": "1.00"}
    role = {"asked": 0, "accepted": 0, "refused": 0, "failed": 0, "waiting": 0, "last_ns": None, "skipped": "PAUSED_USAGE_LIMIT"}
    value = {
        "schema_id": "s10-autonomous-paper-status-v2", "at": "2027-01-01T06:00:00Z", "source_label": "REAL_PUBLIC_DATA", "result_label": "SIMULATED_EXECUTION", "evidence_label": "NON_CONFIRMATORY_RESEARCH_PAPER",
        "record": {"authorization_id": "paper-1", "sha256": "a" * 64, "allows": "ACTIVE", "entries_until": "2027-01-08T00:00:00Z", "valid_until": "2027-01-11T00:00:00Z", "release": "b" * 40},
        "parts": {"collect": dict(part), "step": dict(part, label="SIMULATED_EXECUTION", refused={}),
                  "models": dict(part, state="WAITING", reason="PAUSED_USAGE_LIMIT", next_ns=ns + HOUR, for_ever=False, chat="PAUSED_USAGE_LIMIT",
                                 usage={"charged_bp": [100, 50], "allowance_bp": [5000, 2500], "campaigns_today": 1, "campaigns_per_day": 12, "turns_today": 0, "turns_per_day": 20, "account_remaining": "UNKNOWN"})},
        "feed": {"segments_sealed": 6, "open_segment": 7, "last_reason": "SEGMENT_ENDED", "rows": 900, "last_event_ns": ns, "passed": 0, "markets_known": 9, "markets_ended": 1,
                 "scan": {"pages": 2, "markets_read": 9, "reasons": {"SELECTED": 3}, "stopped": None}},
        "cycles": {"frozen": 6, "finished": 5, "orders": 4, "fills": 3, "settled": 1, "risk_denied": 0, "exits_refused": 0,
                   "last": {"cycle": 5, "segment": 5, "decision_ns": ns, "rows": 2, "reasons": {"NO_SIGNAL": 2}, "idea_map": "PRICE_IS_RIGHT", "finished_ns": ns, "outcomes": {"row-1": "FILLED"}}},
        "paper": {"initial_cash": "1000", "cash": "987.4", "realized": "-1.25", "unrealized": "2.5", "fees": "0.31", "equity": "1001.25", "entries": 3, "explore_entries": 1, "closed_entries": 2,
                  "positions": [{"market_id": "4", "asset_id": "1004", "programme": "EXPLORE", "theme": "event-4", "topic": "fed", "quantity": "20", "holding_until_ns": ns + HOUR, "cost": "11.35", "state": "HELD", "question": "Will it rain?"}]},
        "roles": {name: dict(role) for name in agent_ops.PAIRED_ROLES},
        "signals": [{"market_id": "4", "question": "Will it rain?", "p_low": "0.55", "p_yes": "0.60", "p_high": "0.65", "valid_until_ns": ns + HOUR, "state": "USABLE"}],
        "sources": {"asked": 3, "delivered": 1, "refused": 2},
        "learning": {"idea_map": "PRICE_IS_RIGHT", "forecasts": 4, "labels": 2, "censored": 1, "jobs_used": 1, "max_jobs": 8, "waits_because": None, "groups": None, "groups_needed": None, "joined_themes": 0,
                     "topics": {"fed": {"state": "QUARANTINED", "changes_ns": ns + HOUR, "ended_entries": 2}},
                     "families": {"WEATHER": {"events": 21, "model_error": "0.1210", "market_error": "0.1430", "net_per_share": "-0.0120", "evidence": {"forecaster": "0.41", "falsifier": "1.10", "both": "0.72"}, "state": "WORSE_THAN_THE_MARKET"}}, "proposed_lessons": [{"role": "FALSIFIER", "trigger": "OUTPUT_INVALID", "text": "Keep the form."}]},
        "policy": {"adaptation": "BOUNDED", "knobs": dict(knobs, min_edge="0.035"), "signed": knobs, "judged": 7, "second_looks_open": 1,
                   "bootstrap": {"known": True, "attempts": 2, "max_attempts": 10, "fills": 1, "max_fills": 5, "ends_ns": ns + HOUR, "closed": None},
                   "tried": [{"at_ns": ns, "action": "PROMOTED", "knob": "min_edge", "value": "0.035", "before": "0.030", "reason": None}]},
        "checked": {"status": "VERIFIED", "reason": None, "scope": "SINCE_THE_LAST", "at_ns": ns, "full_at_ns": ns - HOUR, "rows": 90, "segments": 6, "cycles": 5},
        "store": {"used_bytes": 5 << 30, "max_bytes": 20 << 30, "free_bytes": 80 << 30, "packed": 2}}
    for place, *new in changes:
        at, keys = value, place.split(".")
        for key in keys[:-1]:
            at = at[int(key) if type(at) is list else key]
        key = int(keys[-1]) if type(at) is list else keys[-1]
        if new:
            at[key] = new[0]
        else:
            del at[key]
    return value


def test_the_autonomous_paper_view_tells_real_simulated_old_and_unknown_apart(tmp_path, monkeypatch) -> None:
    """R022: the page and the conversation read the same closed file; nothing old, cut, foreign, stopped or unknown looks healthy."""
    path, now = (tmp_path / "status.json").resolve(), {"s": 1_798_783_260}
    app = cockpit.create_app(cockpit.CockpitConfig(None, None, research_status_path=path))
    real = cockpit.time
    monkeypatch.setattr(cockpit, "time", SimpleNamespace(**{k: getattr(real, k) for k in ("strftime", "gmtime", "time_ns", "monotonic", "sleep")}, time=lambda: now["s"]))

    def shown(*changes, raw=None) -> tuple:
        path.write_bytes(agent_ops.canonical_bytes(_paper_system(*changes)) if raw is None else raw)
        code, body = _get(app, LOOP_ROUTE)
        return code, body.get("condition"), body

    def told() -> dict:
        reads = cockpit._chat_reads(cockpit.CockpitConfig(None, None, research_status_path=path))
        assert set(reads) == {"research_loop", "paper", "paper_performance", "paper_positions", "paper_risk"}  # the account of the page is the account of the conversation
        return {f["id"].removeprefix("research_loop."): f for f in chat.collect_facts(reads, None) if f["source"] == "research_loop"}

    assert _get(app, LOOP_ROUTE) == UNAVAILABLE and told()["source"]["reason"] == "SOURCE_UNAVAILABLE"
    code, condition, body = shown()
    assert (code, condition) == (200, "ACTIVE") and body["status"] == _paper_system() and "NOT_VERIFIED" in body["label"] and "SIMULATED" in body["label"]
    assert _get(app, LOOP_ROUTE + "?path=x") == INVALID and all(_method(app, LOOP_ROUTE, m) == 405 for m in ("POST", "PUT", "DELETE"))
    facts = told()
    assert (facts["condition"]["value"], facts["data"]["value"], facts["results"]["value"], facts["equity"]["value"], facts["models.reason"]["value"]) == ("ACTIVE", "REAL_PUBLIC_DATA", "SIMULATED_EXECUTION", "1001.25", "PAUSED_USAGE_LIMIT")
    assert all(f["kind"] == "RECORDED" and f["as_of"] == "2027-01-01T06:00:00Z" for f in facts.values()) and facts["signals"]["value"] == "1" and "tick" not in facts

    # A look under a record of version 3 tells what each category offers; an earlier one has no such part.
    survey = {"weather": {"ABLE": 2, "RULE_NOT_SUPPLIABLE_TO_P2": 1}, "sports": {"NO_TOPIC_RULE": 40}}
    assert shown(("feed.scan.survey", survey))[:2] == (200, "ACTIVE")
    for bad in (("feed.scan.survey", None), ("feed.scan.survey", {"a b": {}}), ("feed.scan.survey", {"weather": {"ABLE": -1}}), ("feed.scan.survey", {f"c{n}": {} for n in range(33)}), ("learning.families.WEATHER.state", "GOOD"),
                ("learning.families.WEATHER.events", -1), ("learning.families.WEATHER.net_per_share", "much"), ("learning.families.WEATHER.more", 1), ("learning.families.WEATHER.evidence.both", "much"), ("learning.families.WEATHER.evidence.more", "1"), ("learning.families", []), ("learning.families",)):
        assert shown(bad)[0] == 503, bad

    # Only a whole, current and allowed system is ACTIVE.
    refused = dict.fromkeys(_paper_system()["checked"]) | {"status": "REFUSED", "reason": "SEGMENT_CHANGED", "at_ns": 5}
    for changes, word in (
            ((("record.allows", "EXITS_ONLY"),), "EXITS_ONLY"), ((("record.allows", "STOPPED"),), "STOPPED"), ((("record.allows", "NOT_YET_VALID"),), "NOT_YET_VALID"), ((("record.allows", "REVOKED"), ("parts.step.state", "ENDED")), "ENDED"), ((("record.allows", "EXPIRED"),), "ENDED"),
            ((("record.allows", "UNKNOWN"),), "ENDED"), ((("parts.collect.state", "STALE"), ("parts.collect.label", "STALE")), "DEGRADED"), ((("parts.collect.state", "REFUSED"), ("parts.collect.reason", "SOURCE_REFUSED")), "DEGRADED"),
            ((("parts.step.state", "REFUSED"), ("parts.step.refused", {"segments": "SEGMENT_CHANGED"})), "DEGRADED"), ((("checked", refused),), "DEGRADED"), ((("checked", None), ("policy", None)), "ACTIVE"), ((("parts.models.state", "OFF"), ("parts.models.usage", None)), "ACTIVE"),
            ((("record", None), ("source_label", "UNKNOWN"), ("learning", None), ("policy", None), ("store.max_bytes", None), *((f"parts.{p}.{k}", "UNKNOWN") for p in ("collect", "step", "models") for k in ("state", "label"))), "NO_RECORD")):
        assert shown(*changes)[:2] == (200, word), changes
        assert told()["condition"]["value"] == word
    # Written at least every minute: after three minutes it is old, whatever it says, and the conversation gives no state of a part from it.
    shown()
    for later, word in ((180, "ACTIVE"), (181, "STALE"), (86_400, "STALE")):
        now["s"] = 1_798_783_200 + later
        assert _get(app, LOOP_ROUTE)[1]["condition"] == word
    assert told()["collect.state"] == dict(told()["collect.state"], value=None, reason="STATUS_IS_OLD") and told()["condition"]["value"] == "STALE"
    now["s"] = 1_798_783_199
    assert _get(app, LOOP_ROUTE) == UNAVAILABLE  # a time that has not come yet
    now["s"] = 1_798_783_260

    # What is not known has its reason and is no zero, in the file, on the page and in the conversation.
    blind = (("paper.unrealized", "UNKNOWN"), ("paper.equity", "UNKNOWN"), ("paper.entries", None), ("paper.explore_entries", None), ("parts.models.usage", None), ("feed.rows", None))
    assert shown(("policy.bootstrap.max_fills", 1), ("policy.bootstrap.max_attempts", 1))[0] == 200  # a new record may allow less than was used
    assert shown(*blind)[2]["status"]["paper"]["equity"] == "UNKNOWN"
    assert [told()[k] | {"as_of": None} for k in ("equity", "campaigns")] == [
        {"id": "research_loop.equity", "label": "Virtual equity of the autonomous paper system", "value": None, "reason": "NOT_KNOWN", "source": "research_loop", "as_of": None, "kind": "RECORDED"},
        {"id": "research_loop.campaigns", "label": "Model campaigns today", "value": None, "reason": "NOT_KNOWN", "source": "research_loop", "as_of": None, "kind": "RECORDED"}]
    # A made source is never real, in no part of the file.
    fixture = (("source_label", "FIXTURE"), *((f"parts.{p}.label", "FIXTURE") for p in ("collect", "step", "models")))
    assert shown(*fixture)[:2] == (200, "ACTIVE") and told()["data"]["value"] == "FIXTURE"
    bad = [(("source_label", "FIXTURE"),), fixture[:2], (("parts.collect.label", "FIXTURE"),), (("result_label", "REAL"),), (("evidence_label", "PROOF"),), (("schema_id", "s10-autonomous-paper-status-v1"),), (("schema_id", "s10-research-status-v1"),),
           (("more", 1),), (("record", None),), (("source_label", "UNKNOWN"),), (("learning", None),), (("at", "2027-01-01T06:00:00.5Z"),), (("record.release", "main"),), (("parts.collect.state", "HEALTHY"),), (("parts.collect.state", "STALE"),),
           (("parts.collect.reason", "it broke"),), (("parts.step.refused", {"a/b": "X"}),), (("parts.models.usage.account_remaining", 50),), (("parts.models.usage.charged_bp", [1]),), (("feed.segments_sealed", None),), (("feed.markets_ended", 10),),
           (("cycles.finished", 7),), (("cycles.last", None),), (("cycles.fills", "3"),), (("cycles.orders", -1),), (("cycles.orders", True),), (("paper.equity", None),), (("paper.equity", 1001.25),), (("paper.equity", "1e3"),), (("paper.cash", "NaN"),),
           (("paper.unrealized", "UNKNOWN"),), (("paper.entries", None),), (("paper.explore_entries", 4),), (("paper.positions.0.state", "SOLD"),), (("paper.positions.0.question", "a\nb"),), (("paper.positions.0.cost", None),),
           (("roles.SCOUT.asked", 1),), (("roles.SCOUT", dict(_paper_system()["roles"]["SCOUT"], last_ns=5)),), (("roles.SCOUT", dict(_paper_system()["roles"]["SCOUT"], asked=1, last_ns=5)),), (("roles.TRADER", {}),), (("signals.0.p_yes", "1.5.0"),), (("signals.0.p_yes", "60"),), (("sources.refused", 3),),
           (("checked", dict(refused, reason=None)),), (("checked", dict(refused, rows=5)),), (("checked.reason", "X"),), (("checked.full_at_ns", None),), (("store.max_bytes", None),), (("store.used_bytes", "5"),), (("store.free_bytes", -1),),
           (("policy.knobs.min_edge", 0.03),), (("policy.knobs", {}),), (("policy.bootstrap.known", None),), (("policy.adaptation", "FREE"),), (("policy.tried.0.knob", "cash"),), (("policy.tried", [_paper_system()["policy"]["tried"][0]] * 6),),
           (("learning.labels", 5),), (("learning.censored", 3),), (("learning.topics.fed.state", "GOOD"),), (("learning.proposed_lessons.0.text", ""),), (("paper.positions.0.question", "password"),)]
    top = _paper_system()
    bad += [((f"{name}",),) for name in top] + [((f"{name}.{key}",),) for name, inner in top.items() if type(inner) is dict for key in inner]
    for changes in bad:
        assert shown(*changes)[0] == 503, changes
        assert told()["source"]["value"] is None and set(told()) == {"source"}
    whole = agent_ops.canonical_bytes(_paper_system())
    for raw in (b"", b"{}", b"[]", whole[:-1], whole[: len(whole) // 2], whole + b"\n", json.dumps(_paper_system()).encode(), whole.replace(b'"fills":3', b'"fills":3,"fills":3'), whole.replace(b'"fills":3', b'"fills":NaN')):
        assert shown(raw=raw)[0] == 503, raw[:40]

    # One option and one route for both files, and no way to write or to start anything.
    path.write_bytes(agent_ops.canonical_bytes(_loop()))
    assert _get(app, LOOP_ROUTE)[1]["status"]["schema_id"] == "s10-research-status-v1" and told()["tick"]["value"] == "TRIAL_COMPLETE" and "data" not in told()
    api, page = (FRONTEND / "api.ts").read_text(encoding="utf-8"), (FRONTEND / "views/ops.tsx").read_text(encoding="utf-8")
    assert api.count("/ops/research-loop") == 3 and "overviewLoop(await getJson<RecordedLoop>(" in api
    part = page[page.index("const CONDITION_WORDS"):page.index("function ResearchLoopPanel(")]
    assert set(re.findall(r"^  ([A-Z_]+): \[", part, re.M)) == {"ACTIVE", "EXITS_ONLY", "DEGRADED", "STALE", "STOPPED", "NOT_YET_VALID", "ENDED", "NO_RECORD"} and part.count('["success"') == 1 and 'ACTIVE: ["success"' in part
    assert {*re.findall(r"^  ([A-Z_]+): \"", part, re.M)} == set(agent_ops.PAPER_LABELS)
    for needed in ('const state = old ? "STALE" : part.state;', 'DATA_WORDS[old ? "STALE" : part.label]', "Every order, fill and amount is simulated", "no evidence of profit", '"Not by itself"', "Not followed any more", "part.reason", "part.last_ns"):
        assert needed in part, needed
    for control in ("<button", "<Button", "onClick", "<form", "<input", "useMutation", "fetch(", "?? 0", "|| 0"):
        assert control not in part, control
    assert "HISTORICAL</StatusPill>" in page and '"HISTORICAL, window is over"' in page and "store.packed ?? \"an unknown number of\"" in part
    assert 'store.free_bytes < DEPLOY_FLOOR ? <StatusPill tone="warning">' in page  # too little room for a new version is said


def test_the_overview_takes_its_few_facts_from_either_file(tmp_path) -> None:
    api = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    out = run_page_code(tmp_path, api[api.index("export type PaperPart = {"):api.index("// Closed error vocabulary")].replace('ResearchTickResponse["condition"]', "string"), """
const tick = { status: { as_of: "x", tick: { status: "OK", code: null } }, condition: "RUNNING" };
const none = { ...GIVEN, learning: null, cycles: { ...GIVEN.cycles, last: null }, paper: { ...GIVEN.paper, entries: null, explore_entries: null } };
const out = [overviewLoop(tick) === tick, overviewLoop({ status: GIVEN, condition: "ACTIVE" }), overviewLoop({ status: none, condition: "NO_RECORD" }).status];
""".replace("GIVEN", "(" + json.dumps(_paper_system()) + ")"))
    assert out[0] is True and out[1] == {"condition": "ACTIVE", "history": [], "status": {"as_of": "2027-01-01T06:00:00Z", "tick": {"status": "PAPER_CYCLE_5_FINISHED", "code": None}, "next_tick_utc": "", "ideas": {"seen": 4, "ended": 1},
                                                                             "paper": {"entries": 3, "explore_entries": 1}}}
    assert (out[2]["ideas"], out[2]["paper"], out[2]["tick"]["status"]) == ({"seen": "UNKNOWN", "ended": "UNKNOWN"}, None, "NO_PAPER_CYCLE_FINISHED_YET")


@pytest.mark.skipif(os.name != "posix", reason="the services run on Linux alone")
def test_the_view_follows_a_real_fixture_run_over_a_restart_a_stop_and_the_end(tmp_path, monkeypatch) -> None:
    """R022: the real services write the file, the real page and the real conversation read it."""
    from tests.deployment import test_autonomous_paper as PAPER
    PAPER.layout(tmp_path, monkeypatch)
    record_sha256 = PAPER.install(PAPER.record(provider=PAPER.route()))
    clock = PAPER.Clock()
    chain = PAPER.Chain(PAPER.Venue(clock, [PAPER.row(m) for m in (1, 2, 3)]))
    path, real = PAPER.W.STATE_ROOT / "status.json", cockpit.time
    app = cockpit.create_app(cockpit.CockpitConfig(None, None, research_status_path=path))
    monkeypatch.setattr(cockpit, "time", SimpleNamespace(**{k: getattr(real, k) for k in ("strftime", "gmtime", "time_ns", "monotonic", "sleep")}, time=lambda: clock.at / 10**9))
    seen = lambda: _get(app, LOOP_ROUTE)[1]  # noqa: E731

    def agree(account: str = "CLOSED_CYCLE") -> None:  # the account, the status and the history name the same cycle and the same money
        told, held, money = seen(), _get(app, "/api/health")[1]["paper_system"], _get(app, "/api/paper/summary")[1]
        assert held["account"] == money["account"] == account and held["cycle"] == money["cycle"] == told["status"]["cycles"]["finished"] == told["history"][-1]["cycle"]
        assert Decimal(money["cash"]) == Decimal(told["status"]["paper"]["cash"]) == Decimal(told["history"][-1]["cash"]) and Decimal(money["realized_pnl"]) == Decimal(told["status"]["paper"]["realized"])
    assert _get(app, LOOP_ROUTE) == UNAVAILABLE
    chain.turns()
    assert seen()["condition"] == "ACTIVE" and seen()["status"]["source_label"] == "FIXTURE" and {p["label"] for p in seen()["status"]["parts"].values()} <= {"FIXTURE", "UNKNOWN"}
    assert seen()["status"]["parts"]["models"]["state"] == "UNKNOWN"  # this service has not begun: not off, not healthy
    chain.says(1)
    while not chain.held():
        chain.turns()
        assert len(PAPER.W.seals()) < 9, json.dumps(chain.cycle()["finished"])
    before = seen()["status"]
    agree()
    assert before["cycles"]["fills"] >= 1 and [p["state"] for p in before["paper"]["positions"]] == ["HELD"] and before["learning"]["forecasts"] == 1 and before["signals"][0]["state"] == "USABLE"
    chain.step = PAPER.W.Stepper(chain.gate, chain.w)  # another process on the same files
    chain.step.last = None
    clock.at += 31 * PAPER.S
    chain.tick()
    after = seen()["status"]
    agree()
    assert all(after[k] == before[k] for k in ("cycles", "paper", "signals", "learning", "roles", "sources")) and after["at"] > before["at"]
    clock.at += 181 * PAPER.S
    assert seen()["condition"] == "STALE"  # nobody has written
    agree("HISTORICAL")
    chain.tick()
    clock.at += 2 * PAPER.H
    chain.tick()
    assert seen()["condition"] == "DEGRADED" and seen()["status"]["parts"]["collect"]["state"] == "STALE" and seen()["status"]["parts"]["step"]["state"] == "RUNNING"  # only the collector is missing
    (PAPER.W.STATE_ROOT / PAPER.W.STOP_MARK).write_bytes(b"")
    chain.step.idle("STOPPED")
    assert seen()["condition"] == "STOPPED"
    agree("HISTORICAL")
    (PAPER.W.STATE_ROOT / PAPER.W.STOP_MARK).unlink()
    chain.step.close("REVOKED")
    end = seen()
    assert end["condition"] == "ENDED" and [p["state"] for p in end["status"]["paper"]["positions"]] == ["HELD_UNMANAGED"] and end["status"]["record"]["sha256"] == record_sha256
    agree("HISTORICAL")


# ------------------------------------------------------------------ S10-XL-OPERATIONAL-CLOSURE-02: the account of the last closed cycle

def test_one_word_for_the_system_and_no_failure_before_the_first_record(tmp_path, monkeypatch) -> None:
    """X03: configured, waiting, idle, running, paused, refused, stopped, ended, stale and failed are told apart."""
    say = lambda condition, *changes: cockpit_paper.system_state({"status": _paper_system(*changes), "condition": condition})  # noqa: E731
    assert say("ACTIVE") == ("RUNNING", None) and say("ACTIVE", ("cycles.frozen", 5))[0] == "IDLE"
    assert [say(c)[0] for c in ("NOT_YET_VALID", "EXITS_ONLY", "STOPPED", "ENDED", "STALE", "NO_RECORD")] == ["CONFIGURED", "PAUSED", "STOPPED", "ENDED", "STALE", "WAITING_FOR_RECORD"]
    assert say("NEW_WORD")[0] == "NEW_WORD"  # the page has no words for it and never calls it good
    assert say("DEGRADED", ("parts.step.refused", {"segments": "SEGMENT_CHANGED"})) == ("REFUSED", "SEGMENT_CHANGED")
    assert say("DEGRADED", ("parts.collect.state", "STALE"), ("parts.collect.reason", "NO_SIGN_OF_LIFE")) == ("FAILED", "NO_SIGN_OF_LIFE")
    root = tmp_path.resolve() / "paper"
    config = cockpit.CockpitConfig(None, None, research_status_path=root / "status.json")
    app = cockpit.create_app(config)
    health = lambda: _get(app, "/api/health")[1]  # noqa: E731
    said = lambda: tuple(health()["paper_system"][k] for k in ("system", "account", "reason"))  # noqa: E731
    assert said() == ("FAILED", "FAILED", "STATUS_NOT_READABLE")  # not even the folder
    root.mkdir()
    assert said() == ("WAITING_FOR_RECORD", "EMPTY", None)
    assert _get(app, "/api/paper/summary") == UNAVAILABLE  # no invented zero
    (root / "status.json").write_bytes(b"{}")
    assert health()["paper_system"]["system"] == "FAILED" and health()["status"] == "DEGRADED"
    assert "paper_system" not in _get(cockpit.create_app(cockpit.CockpitConfig(None, None)), "/api/health")[1]
    # A closed account of a system that is old, stopped or ended is history; of a working one it is the last closed cycle.
    with monkeypatch.context() as made:
        made.setattr(cockpit_paper, "closed_cycle", lambda _path, _status: ("store", {"cycle": 3, "at_ns": 1}))
        made.setattr(cockpit, "_readable", lambda *_args: True)  # the other sources are fine
        for condition, account in (("ACTIVE", "CLOSED_CYCLE"), ("EXITS_ONLY", "CLOSED_CYCLE"), ("STALE", "HISTORICAL"), ("STOPPED", "HISTORICAL"), ("ENDED", "HISTORICAL")):
            made.setattr(cockpit, "_research_loop", lambda _path, condition=condition: {"status": _paper_system(), "condition": condition})
            assert cockpit._paper_source(config)["account"] == account, condition
            assert health()["status"] == ("DEGRADED" if condition == "STALE" else "OK"), condition
        made.setattr(cockpit, "_research_loop", lambda _path: {"status": _paper_system(("parts.step.refused", {"segments": "SEGMENT_CHANGED"})), "condition": "DEGRADED"})
        assert (health()["paper_system"]["system"], health()["status"]) == ("REFUSED", "DEGRADED")
        # The status of the research cycle has no account: the page names the option that is missing, as before.
        made.setattr(cockpit, "_research_loop", lambda _path: {"status": {"schema_id": "another"}, "condition": "ACTIVE"})
        assert cockpit._needs(config, "/api/paper/summary") == "--paper-store"
    assert cockpit._needs(config, "/api/paper/summary") is None


def account_of(status) -> dict:
    """What the page shows of the last closed cycle of one status file."""
    found = json.loads(status.read_bytes())
    closed = cockpit_paper.closed_cycle(status, found)
    return cockpit_paper.performance(closed[0], closed[0].report)


@pytest.mark.skipif(os.name != "posix", reason="the services run on Linux alone")
def test_the_page_shows_the_last_closed_cycle_of_a_verified_chain_and_nothing_else(tmp_path, monkeypatch) -> None:
    """X03 and X04: chosen by the journal, never by the time of a file; every changed, linked or foreign file closes the account."""
    from tests.deployment import test_autonomous_paper as PAPER
    PAPER.layout(tmp_path, monkeypatch)
    PAPER.install(PAPER.signed(provider=PAPER.route()))  # the form in use; its run report is version 4
    clock = PAPER.Clock()
    chain = PAPER.Chain(PAPER.Venue(clock, [PAPER.row(m, "Will the Fed r\u00e4ise \u2013 or hold?" if m == 3 else None, orderMinSize=5) for m in (1, 2, 3)]))  # the journal hashes escaped text
    PAPER.offers(chain.venue, 1, 2, 3, yes=("0.48", "0.50"))
    root, real = PAPER.W.STATE_ROOT, cockpit.time
    config = cockpit.CockpitConfig(_market_store(tmp_path), _experiment_store(tmp_path), research_status_path=root / "status.json")
    app = cockpit.create_app(config)
    monkeypatch.setattr(cockpit, "time", SimpleNamespace(**{k: getattr(real, k) for k in ("strftime", "gmtime", "time_ns", "monotonic", "sleep")}, time=lambda: clock.at / 10**9))
    source = lambda: _get(app, "/api/health")[1]["paper_system"]  # noqa: E731
    seen_running = []

    def during() -> None:  # the collector has an event loop of its own, so the page is asked from another thread
        with ThreadPoolExecutor(1) as pool:
            pool.submit(ask).result()

    def ask() -> None:
        if (root / "status.json").exists():
            now = source()
            if now["active_cycle"] is not None:
                seen_running.append((now["system"], now["cycle"], now["active_cycle"], _get(app, "/api/paper/summary")[0]))
    chain.each = during
    chain.turns()
    chain.says(1)
    while not chain.held():
        chain.turns()
        assert len(PAPER.W.seals()) < 9
    chain.turns()  # one more cycle after the fill: its own fees are not those of the account
    # The page closes and opens on the numbers of the journal, and a running cycle is only named.
    last = chain.cycle()
    account, body = source(), _get(app, LOOP_ROUTE)[1]
    assert (account["account"], account["cycle"], account["cycles_closed"]) == ("CLOSED_CYCLE", last["cycle"], last["cycle"]) and account["source_label"] == "FIXTURE"
    assert not {"store", "report"} & set(account) and str(root) not in json.dumps([body, _get(app, "/api/health")[1]])
    assert seen_running and all(system == "RUNNING" and (closed or 0) == active - 1 and code == (200 if closed else 503) for system, closed, active, code in seen_running)
    summary, performance = _get(app, "/api/paper/summary")[1], _get(app, "/api/paper/performance")[1]
    assert summary["cash"] == last["finished"]["cash"] == body["history"][-1]["cash"] and body["status"]["cycles"]["fills"] >= 1 and len(_get(app, "/api/paper/positions")[1]["items"]) == 1
    assert performance["run_report"]["state"] == "MATCHES_STORE" and [r["cycle"] for r in body["history"]] == list(range(1, last["cycle"] + 1))
    assert _get(app, "/api/overview")[1]["paper"]["cash"] == summary["cash"] and _get(app, "/api/health")[1]["paper_system"]["account"] == "CLOSED_CYCLE"
    fees = [Decimal(r["fees"]) for r in body["history"]]
    assert Decimal(body["status"]["paper"]["fees"]) == sum(fees) != fees[-1]
    assert all(_get(app, f"/api/paper/{name}")[1]["cycle"] == last["cycle"] for name in ("summary", "performance", "orders", "fills", "positions", "risk", "audit")) and summary["account"] == "CLOSED_CYCLE"
    reads = cockpit._chat_reads(config)
    moved = {f["id"]: f for f in chat.collect_facts({**reads, "paper_performance": lambda: {**reads["paper_performance"](), "cycle": last["cycle"] + 1}}, {"view": "paper", "id": None})}
    assert moved["paper_performance.source"]["reason"] == "ANOTHER_CYCLE_CLOSED" and "paper_performance.drawdown" not in moved and moved["paper.cycle"]["value"] == str(last["cycle"])  # one question, one cycle
    facts = {f["id"]: f for f in chat.collect_facts(reads, {"view": "paper", "id": None})}
    assert facts["paper.cycle"]["value"] == str(last["cycle"]) and facts["paper.account"]["value"] == "CLOSED_CYCLE" and "within this cycle" in facts["paper_performance.drawdown"]["label"]

    # An older cycle with a newer file time changes nothing.
    first, folder = root / "cycles" / "000001", root / "cycles" / f"{last['cycle']:06d}"
    os.utime(first / "run" / "paper_store.sqlite3")
    assert source()["cycle"] == last["cycle"]

    def closed(path, change, undo) -> None:
        monkeypatch.setattr(cockpit_paper, "_chain", None)
        monkeypatch.setattr(cockpit_paper, "_kept", None)
        change()
        try:
            assert source()["account"] == "FAILED" and source()["cycle"] is None and _get(app, "/api/paper/summary") == UNAVAILABLE and _get(app, LOOP_ROUTE)[1]["history"] == [], path
            assert _get(app, "/api/health")[1]["status"] == "DEGRADED"
        finally:
            undo()
        monkeypatch.setattr(cockpit_paper, "_chain", None)
        assert source()["account"] == "CLOSED_CYCLE", path

    # The status file must name the same cycle, moment and record as the journal.
    told = json.loads((root / "status.json").read_bytes())
    # The journal is one step ahead of the status: the cycle has just closed and does not run any more.
    ahead = json.loads(json.dumps(told))
    earlier = body["history"][-2]
    ahead["cycles"].update(finished=last["cycle"] - 1, frozen=last["cycle"], last={**told["cycles"]["last"], "cycle": earlier["cycle"], "finished_ns": earlier["at_ns"]})
    (root / "status.json").write_bytes(agent_ops.canonical_bytes(ahead))
    now = source()
    assert (now["system"], now["cycle"], now["active_cycle"], now["cycles_closed"]) == ("IDLE", last["cycle"], None, last["cycle"])
    for change in (("cycles", "last", "cycle", 99), ("cycles", "last", "cycle", last["cycle"] - 1), ("cycles", "last", "finished_ns", 7), ("cycles", "finished", last["cycle"] + 1), ("record", "sha256", "b" * 64)):
        wrong = json.loads(json.dumps(told))
        part = wrong
        for name in change[:-2]:
            part = part[name]
        part[change[-2]] = change[-1]
        (root / "status.json").write_bytes(agent_ops.canonical_bytes(wrong))
        assert _get(app, "/api/health")[0] == 200 and source()["account"] == "FAILED" and _get(app, "/api/paper/summary") == UNAVAILABLE, change
    (root / "status.json").write_bytes(agent_ops.canonical_bytes(told))
    assert source()["account"] == "CLOSED_CYCLE"

    # Rows that hash rightly and still do not belong together, and a journal that is shorter or changed in place, without a cleared memory.
    journal_file = root / "step" / "journal.jsonl"
    whole = journal_file.read_bytes()

    def chained(change) -> bytes:
        rows, before = [json.loads(line) for line in whole.splitlines()], None
        change(rows)
        for row in rows:
            core = {**{k: row[k] for k in ("seq", "kind", "at_ns", "body")}, "before": before}
            before = hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
            row.update(before=core["before"], hash=before)
        return b"".join(json.dumps(row, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n" for row in rows)

    def done(rows) -> dict:
        return next(row for row in reversed(rows) if row["kind"] == "FINISHED")
    assert chained(lambda rows: None) == whole
    for name, raw in {
        "one digit in an old row": whole.replace(b'"at_ns":1', b'"at_ns":2', 1), "cut in the middle": whole[:len(whole) // 2],
        "other cash": chained(lambda rows: done(rows)["body"].update(cash="1.5")), "other result": chained(lambda rows: done(rows)["body"].update(realized="500")), "other fees": chained(lambda rows: done(rows)["body"].update(fees="77")),
        "files without names": chained(lambda rows: [r for r in rows if r["kind"] == "FROZEN"][-1]["body"].update(sha256={})), "files as a text": chained(lambda rows: [r for r in rows if r["kind"] == "FROZEN"][-1]["body"].update(sha256="x")),
        "no number as money": chained(lambda rows: done(rows)["body"].update(realized="x")),
        "a moment before its predecessor": chained(lambda rows: rows[-1].update(at_ns=1)), "other text of the record": chained(lambda rows: next(r for r in rows if r["kind"] == "RECORD")["body"].update(sha256="c" * 64)),
        "a missing cycle": chained(lambda rows: done(rows)["body"].update(cycle=last["cycle"] + 1)),
    }.items():
        journal_file.write_bytes(raw)
        state = source()
        assert state["account"] == "FAILED" and _get(app, LOOP_ROUTE)[1]["history"] == [], name
        journal_file.write_bytes(whole)
        assert source()["account"] == "CLOSED_CYCLE", name

    # Each rule of the chain by itself, where no later check can hide that it is missing.
    other_kind = next(json.loads(line) for line in whole.splitlines()[1:] if json.loads(line)["kind"] not in ("RECORD", "FROZEN", "FINISHED"))["seq"]
    line = whole.splitlines(keepends=True)[other_kind]
    for name, raw in {
        "a changed row with its old hash": whole.replace(line, line.replace(b'"body":{', b'"body":{"added":1,', 1)),
        "earlier than its predecessor": chained(lambda rows: rows[other_kind].update(at_ns=1)),
        "text of the record": chained(lambda rows: next(r for r in rows if r["kind"] == "RECORD")["body"].update(sha256="c" * 64)),
        "a number of a cycle left out": chained(lambda rows: done(rows)["body"].update(cycle=last["cycle"] + 1)),
        "two beginnings of one cycle": chained(lambda rows: [r for r in rows if r["kind"] == "FROZEN"][-1]["body"].update(cycle=1)),
    }.items():
        journal_file.write_bytes(raw)
        with pytest.raises(cockpit_paper.PaperUnavailable):
            pytest.fail(name) if cockpit_paper._journal(root) else None
    journal_file.write_bytes(whole)
    assert len(cockpit_paper._journal(root).finished) == last["cycle"]

    # A report that hashes rightly and names another end of the store; and a store that is exchanged between the look and the read.
    named = json.loads((folder / "report.json").read_bytes())
    kept_report, other_report = (folder / "report.json").read_bytes(), agent_ops.canonical_bytes({**named, "paper_head": {**named["paper_head"], "event_hash": "d" * 64}})
    other_report = other_report if other_report.endswith(b"\n") else other_report + b"\n"
    (folder / "report.json").write_bytes(other_report)
    journal_file.write_bytes(chained(lambda rows: done(rows)["body"].update(report_sha256=hashlib.sha256(other_report[:-1]).hexdigest())))
    assert source()["account"] == "FAILED"
    (folder / "report.json").write_bytes(kept_report), journal_file.write_bytes(whole)
    seen = cockpit._paper_source(config)["store"]
    kept_store = seen.path.read_bytes()
    seen.path.write_bytes((first / "run" / "paper_store.sqlite3").read_bytes())
    with pytest.raises(cockpit.CockpitError):
        cockpit._paper_summary(seen)
    seen.path.write_bytes(kept_store)
    assert cockpit._paper_performance(dataclasses.replace(seen, report_sha256="e" * 64), seen.report)["run_report"] == {"state": "UNREADABLE"}

    # A fixed store beside the system wins, and its answers name no cycle.
    fixed = cockpit.create_app(dataclasses.replace(config, paper_store_path=seen.path))
    assert _get(fixed, "/api/health")[1]["paper_system"]["kind"] == "FIXED_STORE" and "cycle" not in _get(fixed, "/api/paper/summary")[1]

    def shut(*_args, **_kwargs):
        raise PermissionError
    with monkeypatch.context() as patch:
        patch.setattr(cockpit.Path, "is_dir", shut)
        assert _get(app, "/api/health")[1]["paper_system"]["reason"] == "STATUS_NOT_READABLE"

    store, report, journal = folder / "run" / "paper_store.sqlite3", folder / "report.json", root / "step" / "journal.jsonl"
    for path in (store, report, journal, folder / "plan.json", folder / "opening.json"):
        aside = path.with_name(path.name + ".aside")
        closed(path, lambda: path.rename(aside), lambda: aside.rename(path))  # missing
        closed(path, lambda: (path.rename(aside), path.symlink_to(aside)), lambda: (path.unlink(), aside.rename(path)))  # a link, also to the right bytes
        closed(path, lambda: os.link(path, aside), aside.unlink)  # a second name
        raw = path.read_bytes()
        closed(path, lambda: path.write_bytes(raw.replace(b"0", b"1", 40)), lambda: path.write_bytes(raw))  # other bytes
    raw = report.read_bytes()
    closed("a readable report with one more field", lambda: report.write_bytes(raw.replace(b"{", b'{"more":1,', 1)), lambda: report.write_bytes(raw))  # its digest alone tells
    other = (first / "run" / "paper_store.sqlite3").read_bytes()
    raw = store.read_bytes()
    closed("the store of another cycle", lambda: store.write_bytes(other), lambda: store.write_bytes(raw))
    moved = folder.with_name("moved")
    closed("a folder that is a link", lambda: (folder.rename(moved), folder.symlink_to(moved)), lambda: (folder.unlink(), moved.rename(folder)))

    # A line that is still being written is not read; the account stays.
    with open(journal, "ab") as handle:
        handle.write(b'{"seq":')
    assert source()["account"] == "CLOSED_CYCLE"
    journal.write_bytes(journal.read_bytes()[:-7])
    clock.at += 181 * PAPER.S
    assert (source()["system"], source()["account"]) == ("STALE", "HISTORICAL") and _get(app, "/api/paper/summary")[1]["cash"] == summary["cash"]


# ------------------------------------------------------------------ S10-CAP-FINAL-CONTROL-CENTER-01: the recorded operations section on the page


def test_the_page_shows_the_recorded_operations_section(tmp_path) -> None:
    """R008: exactly the fields of the section, unknown as unknown, and each state of the source in its own words."""
    world = _agent_world()
    kinds = sorted(kind for kind in agent_ops.RECEIPT_KINDS if kind != "PAPER")
    section = {"schema_id": "s10-operations-section-v1", "generated_at": "2026-06-01T12:00:00Z", "mode": "OFFLINE", "evidence_origin": "CONTROLLED_FIXTURE",
               "evidence_ceiling": "TECHNICAL_ONLY", "cost_per_event_usd": None, "blockers": ["INTEGRATION_INCOMPLETE", "KILL_SWITCH_UNKNOWN"],
               "receipts": [{"kind": kind, "receipt_id": f"{agent_ops.RECEIPT_KINDS[kind]}:sha256:{'a' * 64}", "recorded_at": None} for kind in kinds],
               "kill_state": "UNKNOWN", "live_orders": 0, "capital_usd": 0}

    def answer(value: object, name: str) -> tuple:
        path, digest = _agent_file(tmp_path, name, _rehash({**json.loads(world["data"]), "operations": value}))
        return _get(_agent_app(path, digest), AGENT_ROUTE)

    status, body = answer(section, "good.json")
    assert status == 200 and body["projection"]["operations"] == section
    for number, wrong in enumerate((None, [], "text", {**section, "kill_state": None}, {**section, "live_orders": 1}, {**section, "extra": 1},
                                    {**section, "kill_state": "ENGAGED"}, {key: value for key, value in section.items() if key != "mode"})):
        assert answer(wrong, f"wrong{number}.json") == UNAVAILABLE, wrong
    assert _get(_agent_app(None, None), AGENT_ROUTE)[0] == 404  # not configured: a state of its own on the page

    api = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    typed = api[api.index("export type OperationsSection = {"):]
    names = set(re.findall(r"^  ([a-z_]+)\??:", typed[:typed.index("\n};")], re.M))
    assert names == agent_ops.OPERATIONS_KEYS - {"schema_id"} and "operations?: OperationsSection;" in api
    page = _ops_frontend_section()
    panel = page[page.index("function RecordedOperationsPanel("):page.index("function AuthorityTab(")]
    for name in names - {"receipts", "blockers"}:
        assert f"operations.{name}" in panel, name
    for part in ("operations.blockers.length", "<ReasonCodes codes={operations.blockers} />", "operations.receipts.map(", "notConfigured(projection) ?",
                 'flag="--agent-improvement-projection"', "<QueryState query={projection}", "operations === undefined ?", '"the cost is not known"',
                 'operations.kill_state === "UNKNOWN" ?', '"the file does not know it"'):
        assert part in panel, part
    for control in ("<button", "<Button", "onClick", "<form", "<input", "?? 0", "|| 0"):
        assert control not in panel, control
    # Roles come from the record as a list. The record names no link between two of them, so the page draws none.
    roles = page_source()
    roles = roles[roles.index("function Roles("):roles.index("const HERMES_TABS")]
    assert "Object.entries(roles).map(" in roles and "They name no link between two roles, so none is drawn here." in roles and "<svg" not in roles
