"""WP171/WP173/WP175/S10-CC-RESEARCH-01/02/S10-CC-OPS-01/S10-CC-STREAM-01 local cockpit.

Read only by default. S10-CC-CMD-01 adds a default-off, locally authenticated command
boundary for exactly five canonical StrategyLifecycle governance commands; it has no paper,
execution, Gate-C, LIVE-ORCH, account, order, product-network or live authority.
S10-CAP-FINAL-CONTROL-CENTER-01 adds the verified paper course, a default-off owner sign-in and a
default-off conversation with the pinned native Hermes; none of them starts, approves or orders anything.
"""

from __future__ import annotations

import argparse
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from src.data_layer.analytical_research import (
    LifecycleReceipt,
    PreregisteredExperiment,
    RunEvidenceReceipt,
    load_and_verify_experiment_registry,
)
from src.paper_trading.accounting import mark_account
from src.paper_trading.engine import valid_marks
from src.paper_trading.models import limits_mapping
from src.execution_gateway.store import GatewayStoreError, read_gateway_projection
from src.execution_gateway.gateway import GatewayError, read_gate_b_evidence
from src import operator_cockpit_access as access
from src import operator_cockpit_agent_ops as agent_ops
from src import operator_cockpit_chat as chat
from src import operator_cockpit_commands as commands
from src import operator_cockpit_ops as ops
from src import operator_cockpit_paper as paper
from src import operator_cockpit_research as research
from src import operator_cockpit_stream as stream


MARKET_APPLICATION_ID = 1_347_242_297
MARKET_USER_VERSION = 1
DEFAULT_LIMIT = 50
MAX_LIMIT = 100
ERROR_STATUS = {
    "INVALID_INPUT": 400,
    "NOT_FOUND": 404,
    "SOURCE_UNAVAILABLE": 503,
    "INTERNAL_ERROR": 500,
    "STREAM_DISABLED": 503,
}
NEEDS_HEADER = "X-Control-Center-Needs"  # beside the unchanged 503 answer of a source that no start option gave
EXPERIMENT_ID_RE = re.compile(r"^experiment:sha256:[0-9a-f]{64}$")
_ASCII_INTEGER_RE = re.compile(r"^[0-9]+$")

_MARKET_COLUMNS = {
    "normalized_occurrences": (
        "archive_sequence",
        "observation_id",
        "occurrence_id",
        "raw_id",
        "source_kind",
        "event_kind",
        "event_id",
        "market_id",
        "asset_id",
        "event_time",
        "received_at",
        "canonical_payload_json",
        "canonical_payload_sha256",
        "status",
        "error_codes_json",
        "book_ready",
        "provenance_json",
    ),
    "gap_events": ("sequence", "asset_id", "state", "reason", "received_at"),
}

_RECENT_MARKET_SQL = """SELECT observation_id,source_kind,event_kind,event_id,
market_id,asset_id,event_time,received_at,status,error_codes_json,book_ready
FROM normalized_occurrences ORDER BY archive_sequence DESC LIMIT ?"""
_MARKET_SUMMARY_SQL = """SELECT COUNT(*),
COALESCE(SUM(CASE WHEN status='ACCEPTED' THEN 1 ELSE 0 END),0),
COALESCE(SUM(CASE WHEN status='QUARANTINED' THEN 1 ELSE 0 END),0),
MAX(received_at) FROM normalized_occurrences"""
_GAP_COUNTS_SQL = """SELECT
COALESCE(SUM(CASE WHEN state='OPEN' THEN 1 ELSE 0 END),0),
COALESCE(SUM(CASE WHEN state='HEALED' THEN 1 ELSE 0 END),0)
FROM gap_events"""
_RECENT_GAPS_SQL = """SELECT sequence,asset_id,state,reason,received_at
FROM gap_events ORDER BY received_at DESC, sequence DESC LIMIT ?"""


@dataclass(frozen=True)
class CockpitConfig:
    market_truth_path: Path | None
    experiment_registry_path: Path | None
    paper_store_path: Path | None = None
    gateway_store_path: Path | None = None
    strategy_lifecycle_path: Path | None = None
    hermes_strategy_manager_path: Path | None = None
    alpha_factory_registry_path: Path | None = None
    alpha_discovery_registry_path: Path | None = None
    # S10-CC-STREAM-01: default-off kill switch for the request-scoped refresh-signal stream.
    streaming_enabled: bool = False
    # S10-CC-CMD-01: default-off in-memory operator command auth (digest-only; safe repr).
    command_auth: commands.CommandAuth | None = None
    # S10-CC-PROD-01: optional trusted external Vite build; legacy API-only by default.
    frontend_dist: Path | None = None
    # S10-CAP-BOT-IMPROVEMENT-01: optional digest-pinned A9 operations projection (both or neither).
    agent_improvement_projection_path: Path | None = None
    agent_improvement_projection_sha256: str | None = None
    # S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: optional status file that the local research cycle rewrites after each tick.
    research_status_path: Path | None = None
    # S10-CAP-FINAL-CONTROL-CENTER-01: optional report of the paper runner, owner sign-in and conversation; all off by default.
    paper_report_path: Path | None = None
    owner_access_path: Path | None = None
    owner_public_origin: str | None = None
    chat_directory: Path | None = None
    chat_hermes_root: Path | None = None
    chat_offline_test: bool = False
    chat_provider_directory: Path | None = None  # hand-over to the attended chat command; alone it permits nothing
    local_notes_path: Path | None = None  # S10-XL-OPERATIONAL-CLOSURE-02: words of the small local model about counted figures

    def __post_init__(self) -> None:
        agent_ops.check_config(
            self.agent_improvement_projection_path, self.agent_improvement_projection_sha256
        )
        if type(self.streaming_enabled) is not bool or type(self.chat_offline_test) is not bool:
            raise TypeError("streaming_enabled and chat_offline_test must be bool")
        if self.chat_offline_test and self.chat_provider_directory is not None:
            raise ValueError("CHAT_CONFIG_INVALID")
        if self.command_auth is not None and not isinstance(
            self.command_auth, commands.CommandAuth
        ):
            raise TypeError("command_auth must be CommandAuth or None")
        for value in (
            self.market_truth_path,
            self.experiment_registry_path,
            self.paper_store_path,
            self.gateway_store_path,
            self.strategy_lifecycle_path,
            self.hermes_strategy_manager_path,
            self.alpha_factory_registry_path,
            self.alpha_discovery_registry_path,
            self.frontend_dist,
            self.paper_report_path,
            self.owner_access_path,
            self.chat_directory,
            self.chat_hermes_root,
            self.chat_provider_directory,
        ):
            if value is not None and not isinstance(value, Path):
                raise TypeError("cockpit paths must be pathlib.Path or None")


class CockpitError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _error_response(code: str, needs: str | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=ERROR_STATUS[code], content={"error": {"code": code}}, headers=None if needs is None else {NEEDS_HEADER: needs}
    )


def _needs(config: CockpitConfig, path: str) -> str | None:
    """The start option without which this path has no source. A source that was given and fails has none."""
    for start, given, flag in (
            ("/api/market-truth/", config.market_truth_path, "--market-truth-store"),
            ("/api/experiments", config.experiment_registry_path, "--experiment-registry"),
            ("/api/paper/", config.paper_store_path if _paper_source(config)["kind"] == "NONE" else True, "--paper-store"),
            ("/api/gateway/", config.gateway_store_path, "--gateway-store"),
            ("/api/strategies", config.strategy_lifecycle_path, "--strategy-lifecycle-store"),
            ("/api/ops/portfolio", config.strategy_lifecycle_path, "--strategy-lifecycle-store"),
            ("/api/hermes/", config.hermes_strategy_manager_path, "--hermes-strategy-manager-store"),
            ("/api/hermes/", config.strategy_lifecycle_path, "--strategy-lifecycle-store"),
            ("/api/alpha/discovery/", config.alpha_discovery_registry_path, "--alpha-discovery-registry"),
            ("/api/alpha/memory", config.alpha_factory_registry_path, "--alpha-factory-registry"),
            ("/api/alpha/candidates", config.alpha_factory_registry_path, "--alpha-factory-registry"),
            ("/api/alpha/episodes/", config.alpha_factory_registry_path, "--alpha-factory-registry")):
        if path.startswith(start) and given is None:
            return flag
    return None


def _parse_limit(value: str | None) -> int:
    if value is None:
        return DEFAULT_LIMIT
    if len(value) > 3 or not _ASCII_INTEGER_RE.fullmatch(value):
        raise CockpitError("INVALID_INPUT")
    parsed = int(value)
    if parsed < 1 or parsed > MAX_LIMIT:
        raise CockpitError("INVALID_INPUT")
    return parsed


def _request_limit(request: Request) -> int:
    pairs = list(request.query_params.multi_items())
    if any(key != "limit" for key, _value in pairs):
        raise CockpitError("INVALID_INPUT")
    values = request.query_params.getlist("limit")
    if len(values) > 1:
        raise CockpitError("INVALID_INPUT")
    return _parse_limit(values[0] if values else None)


def _validated_path(value: Path | None) -> Path:
    if value is None:
        raise CockpitError("SOURCE_UNAVAILABLE")
    try:
        absolute = value.absolute()
        if (
            value.suffix != ".sqlite3"
            or value.is_symlink()
            or not value.is_file()
            or value.stat().st_nlink != 1
            or any(parent.is_symlink() for parent in absolute.parents)
        ):
            raise CockpitError("SOURCE_UNAVAILABLE")
        return value.resolve(strict=True)
    except CockpitError:
        raise
    except (OSError, RuntimeError, ValueError):
        raise CockpitError("SOURCE_UNAVAILABLE") from None


def _open_market(path: Path | None) -> sqlite3.Connection:
    validated = _validated_path(path)
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(validated.as_uri() + "?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        if (
            connection.execute("PRAGMA application_id").fetchone()[0]
            != MARKET_APPLICATION_ID
        ):
            raise CockpitError("SOURCE_UNAVAILABLE")
        if (
            connection.execute("PRAGMA user_version").fetchone()[0]
            != MARKET_USER_VERSION
        ):
            raise CockpitError("SOURCE_UNAVAILABLE")
        for table, expected in _MARKET_COLUMNS.items():
            actual = tuple(
                row[1]
                for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
            )
            if actual != expected:
                raise CockpitError("SOURCE_UNAVAILABLE")
        return connection
    except CockpitError:
        if connection is not None:
            connection.close()
        raise
    except (OSError, sqlite3.Error, ValueError):
        if connection is not None:
            connection.close()
        raise CockpitError("SOURCE_UNAVAILABLE") from None


def _paper_source(config: CockpitConfig) -> dict[str, Any]:
    """Which simulated account the page shows, in one word each for the system and for its account. ``store`` is for this server only."""
    none = {"kind": "NONE", "system": "NOT_CONFIGURED", "account": "NOT_CONFIGURED", "reason": None, "source_label": None, "as_of": None,
            "cycle": None, "closed_at_ns": None, "active_cycle": None, "cycles_closed": None, "store": None}
    if config.paper_store_path is not None:  # the fixed store of a release without the autonomous system stays as it was
        readable = _readable(_paper_summary, config.paper_store_path)
        return {**none, "kind": "FIXED_STORE", "system": "CONFIGURED", "account": "FIXED_STORE" if readable else "FAILED", "store": config.paper_store_path}
    if config.research_status_path is None:
        return none
    path = config.research_status_path
    try:
        if path.parent.is_dir() and not path.exists() and not path.is_symlink() and not (path.parent / "step" / "journal.jsonl").exists():
            return {**none, "kind": "CYCLES", "system": "WAITING_FOR_RECORD", "account": "EMPTY"}  # nothing has started yet; that is no failure
        found = _research_loop(path)
        if found["status"]["schema_id"] != agent_ops.PAPER_STATUS_SCHEMA:
            return none  # the research cycle has no simulated account of its own
        status = found["status"]
        system, reason = paper.system_state(found)
        value = {**none, "kind": "CYCLES", "system": system, "reason": reason, "source_label": status["source_label"], "as_of": status["at"], "cycles_closed": status["cycles"]["finished"],
                 "active_cycle": status["cycles"]["frozen"] if status["cycles"]["frozen"] > status["cycles"]["finished"] else None}
    except (CockpitError, OSError):
        return {**none, "kind": "CYCLES", "system": "FAILED", "account": "FAILED", "reason": "STATUS_NOT_READABLE"}
    try:
        closed = paper.closed_cycle(config.research_status_path, status)
    except paper.PaperUnavailable:
        return {**value, "account": "FAILED", "reason": "CLOSED_CYCLE_NOT_VERIFIED"}
    if closed is None:
        return {**value, "account": "EMPTY"}
    store, row = closed
    if value["active_cycle"] is not None and value["active_cycle"] <= row["cycle"]:  # the journal is written before the status: this cycle has just closed
        value.update(active_cycle=None, cycles_closed=row["cycle"], system="IDLE" if system == "RUNNING" else system)
    return {**value, "account": "HISTORICAL" if system in paper.OLD_STATES else "CLOSED_CYCLE", "cycle": row["cycle"], "closed_at_ns": row["at_ns"], "store": store}


def _loop_view(config: CockpitConfig) -> dict[str, Any]:
    """The checked status file and, for the paper system, one row for each closed cycle of the account that ``/api/health`` names."""
    found = _research_loop(config.research_status_path)
    if found["status"]["schema_id"] != agent_ops.PAPER_STATUS_SCHEMA:
        return found
    account = _paper_source(config)
    try:
        history = paper.cycle_history(config.research_status_path) if account["kind"] == "CYCLES" and account["cycle"] is not None else []
    except paper.PaperUnavailable:
        history = []  # changed since the look above; the next answer names it
    return {**found, "history": history}


def _paper_read(config: CockpitConfig, read: Any) -> dict[str, Any]:
    """The answer of ``read`` for the store to show now. The account of a closed cycle carries its number and its state,
    so that no reader can take it for another cycle or for the present."""
    if config.paper_store_path is not None:
        return read(config.paper_store_path)
    found = _paper_source(config)
    return {**read(found["store"]), "cycle": found["cycle"], "account": found["account"]}


def _items(items: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    return {"items": items, "count": len(items), "limit": limit}


def _paper_store(store: Path | paper.ClosedStore | None) -> Path | paper.ClosedStore:
    if isinstance(store, paper.ClosedStore):
        _validated_path(store.path)
        return store
    return _validated_path(store)


def _paper_checked(path: Path | paper.ClosedStore | None) -> paper.PaperSnapshot:
    try:
        return paper.checked(_paper_store(path))
    except paper.PaperUnavailable:
        raise CockpitError("SOURCE_UNAVAILABLE") from None


def _paper_state(path: Path | None):
    return _paper_checked(path).state


def _paper_performance(path: Path | paper.ClosedStore | None, report: Path | None) -> dict[str, Any]:
    try:
        return paper.performance(_paper_store(path), report)
    except paper.PaperUnavailable:
        raise CockpitError("SOURCE_UNAVAILABLE") from None


def _paper_summary(path: Path | None) -> dict[str, Any]:
    state = _paper_state(path)
    marked = mark_account(state.account, valid_marks(state))
    return {
        "session_id": state.session_id,
        "control_state": state.control_state,
        "reconciliation_state": "OK",
        "cash": state.account.cash,
        "free_cash": str(
            Decimal(state.account.cash) - Decimal(state.account.reserved_cash)
        ),
        "reserved_cash": state.account.reserved_cash,
        "equity": marked["equity"],
        "realized_pnl": state.account.realized_pnl,
        "unrealized_pnl": marked["unrealized_pnl"],
        "open_order_count": sum(
            order.status in {"OPEN", "PARTIALLY_FILLED"} for order in state.orders
        ),
        "fill_count": len(state.fills),
        "markout_count": len(state.markouts),
        "last_market_receive_ns": state.last_market_receive_ns,
        "simulated_paper_only": True,
    }


def _paper_orders(path: Path | None, limit: int) -> list[dict[str, Any]]:
    state = _paper_state(path)
    orders = sorted(
        state.orders,
        key=lambda item: (item.created_time_ns, item.order_id),
        reverse=True,
    )[:limit]
    return [
        {
            "order_id": item.order_id,
            "intent_id": item.intent_id,
            "market_id": item.market_id,
            "asset_id": item.asset_id,
            "side": item.side,
            "order_style": item.order_style,
            "quantity": item.quantity,
            "filled_quantity": item.filled_quantity,
            "average_fill_price": (
                str(Decimal(item.fill_notional) / Decimal(item.filled_quantity))
                if Decimal(item.filled_quantity)
                else None
            ),
            "fee_paid": item.fee_paid,
            "status": item.status,
            "created_time_ns": item.created_time_ns,
        }
        for item in orders
    ]


def _paper_fills(path: Path | None, limit: int) -> list[dict[str, Any]]:
    state = _paper_state(path)
    markouts = {item.fill_id: item for item in state.markouts}
    fills = sorted(
        state.fills, key=lambda item: (item.receive_time_ns, item.fill_id), reverse=True
    )[:limit]
    return [
        {
            "fill_id": item.fill_id,
            "order_id": item.order_id,
            "market_id": item.market_id,
            "asset_id": item.asset_id,
            "side": item.side,
            "quantity": item.quantity,
            "price": item.price,
            "fee": item.fee,
            "spread_cost": item.spread_cost,
            "depth_slippage_cost": item.depth_slippage_cost,
            "latency_cost": item.latency_cost,
            "adverse_selection_cost": (
                markouts[item.fill_id].adverse_selection_cost
                if item.fill_id in markouts
                else None
            ),
            "markout_status": (
                markouts[item.fill_id].status if item.fill_id in markouts else "PENDING"
            ),
            "receive_time_ns": item.receive_time_ns,
            "fill_kind": item.fill_kind,
        }
        for item in fills
    ]


def _paper_positions(path: Path | None, limit: int) -> list[dict[str, Any]]:
    state = _paper_state(path)
    marks = valid_marks(state)
    return [
        {
            "market_id": item.market_id,
            "asset_id": item.asset_id,
            "quantity": item.quantity,
            "cost_basis": item.cost_basis,
            "realized_pnl": item.realized_pnl,
            "mark": marks.get(item.asset_id),
            "marked_value": (
                str(Decimal(item.quantity) * Decimal(marks[item.asset_id]))
                if item.asset_id in marks
                else None
            ),
        }
        for item in state.account.positions[:limit]
    ]


def _paper_risk(path: Path | None) -> dict[str, Any]:
    state = _paper_state(path)
    active = [
        item for item in state.orders if item.status in {"OPEN", "PARTIALLY_FILLED"}
    ]
    denied = [item for item in state.risk_decisions if item.result == "DENY"]
    return {
        "limits": limits_mapping(state.limits),
        "utilization": {
            "open_orders": len(active),
            "max_open_orders": state.limits.max_open_orders,
            "reserved_cash": state.account.reserved_cash,
            "reserved_positions": [
                list(item) for item in state.account.reserved_positions
            ],
            "daily_realized_pnl": [
                list(item) for item in state.account.daily_realized_pnl
            ],
        },
        "latest_decision": asdict(state.risk_decisions[-1])
        if state.risk_decisions
        else None,
        "deny_count": len(denied),
        "resolution_pending": list(state.resolution_pending),
    }


def _paper_audit(path: Path | None, limit: int) -> list[dict[str, Any]]:
    return [
        {
            "source": "WP173",
            "record_id": event.event_id,
            "kind": event.event_type,
            "sequence": event.sequence,
            "status": "RECORDED",
            "occurred_time_ns": event.event_time_ns,
        }
        for event in reversed(_paper_checked(path).events[-limit:])
    ]


def _market_summary(path: Path | None) -> dict[str, Any]:
    connection = _open_market(path)
    try:
        total, accepted, quarantined, latest = connection.execute(
            _MARKET_SUMMARY_SQL
        ).fetchone()
        opened, healed = connection.execute(_GAP_COUNTS_SQL).fetchone()
        open_gaps = max(0, opened - healed)
        return {
            "normalized_count": total,
            "accepted_count": accepted,
            "quarantined_count": quarantined,
            "open_gap_count": open_gaps,
            "latest_received_at": latest,
        }
    except sqlite3.Error:
        raise CockpitError("SOURCE_UNAVAILABLE") from None
    finally:
        connection.close()


def _recent_market(path: Path | None, limit: int) -> list[dict[str, Any]]:
    connection = _open_market(path)
    try:
        rows = connection.execute(_RECENT_MARKET_SQL, (limit,)).fetchall()
        items = []
        for row in rows:
            try:
                error_codes = json.loads(row["error_codes_json"])
            except (json.JSONDecodeError, TypeError):
                raise CockpitError("SOURCE_UNAVAILABLE") from None
            if not isinstance(error_codes, list) or not all(
                isinstance(code, str) for code in error_codes
            ):
                raise CockpitError("SOURCE_UNAVAILABLE")
            items.append(
                {
                    "observation_id": row["observation_id"],
                    "source_kind": row["source_kind"],
                    "event_kind": row["event_kind"],
                    "event_id": row["event_id"],
                    "market_id": row["market_id"],
                    "asset_id": row["asset_id"],
                    "event_time": row["event_time"],
                    "received_at": row["received_at"],
                    "status": row["status"],
                    "error_codes": error_codes,
                    "book_ready": bool(row["book_ready"]),
                }
            )
        return items
    except CockpitError:
        raise
    except sqlite3.Error:
        raise CockpitError("SOURCE_UNAVAILABLE") from None
    finally:
        connection.close()


def _recent_gaps(path: Path | None, limit: int) -> list[dict[str, Any]]:
    connection = _open_market(path)
    try:
        return [
            {
                "source": "WP169",
                "record_id": None,
                "experiment_id": None,
                "kind": "GAP",
                "sequence": row["sequence"],
                "status": row["state"],
                "occurred_at": row["received_at"],
            }
            for row in connection.execute(_RECENT_GAPS_SQL, (limit,)).fetchall()
        ]
    except sqlite3.Error:
        raise CockpitError("SOURCE_UNAVAILABLE") from None
    finally:
        connection.close()


def _registry_entries(path: Path | None) -> tuple[Any, ...]:
    validated = _validated_path(path)
    try:
        result = load_and_verify_experiment_registry(validated)
    except Exception:
        raise CockpitError("SOURCE_UNAVAILABLE") from None
    if not result.is_valid or result.snapshot is None:
        raise CockpitError("SOURCE_UNAVAILABLE")
    return result.snapshot.entries


def _experiment_views(entries: tuple[Any, ...]) -> list[dict[str, Any]]:
    latest_lifecycle: dict[str, LifecycleReceipt] = {}
    latest_evidence: dict[str, RunEvidenceReceipt] = {}
    experiments: list[tuple[int, PreregisteredExperiment]] = []
    for entry in entries:
        record = entry.record
        if isinstance(record, PreregisteredExperiment):
            experiments.append((entry.sequence_number, record))
        elif isinstance(record, LifecycleReceipt):
            latest_lifecycle[record.experiment_id] = record
        elif isinstance(record, RunEvidenceReceipt):
            latest_evidence[record.experiment_id] = record

    views = []
    for sequence, record in sorted(experiments, key=lambda item: item[0], reverse=True):
        lifecycle = latest_lifecycle.get(record.experiment_id)
        evidence = latest_evidence.get(record.experiment_id)
        views.append(
            {
                "experiment_id": record.experiment_id,
                "experiment_family_id": record.experiment_family_id,
                "trial_number": record.trial_number,
                "hypothesis_id": record.hypothesis_id,
                "dataset_binding_id": record.dataset_binding_id,
                "split_assignment_id": record.split_assignment_id,
                "baseline_id": record.baseline_id,
                "preregistered_at": record.preregistered_at,
                "lifecycle_state": lifecycle.to_state if lifecycle else None,
                "result_status": (
                    evidence.result_status
                    if evidence
                    else lifecycle.terminal_result_status
                    if lifecycle
                    else None
                ),
                "oos_exposure_ordinal": evidence.oos_exposure_ordinal
                if evidence
                else None,
            }
        )
    return views


def _experiment_detail(entries: tuple[Any, ...], experiment_id: str) -> dict[str, Any]:
    experiment = next(
        (
            entry.record
            for entry in entries
            if isinstance(entry.record, PreregisteredExperiment)
            and entry.record.experiment_id == experiment_id
        ),
        None,
    )
    if experiment is None:
        raise CockpitError("NOT_FOUND")
    lifecycle = [
        entry.record
        for entry in entries
        if isinstance(entry.record, LifecycleReceipt)
        and entry.record.experiment_id == experiment_id
    ]
    evidence = [
        entry.record
        for entry in entries
        if isinstance(entry.record, RunEvidenceReceipt)
        and entry.record.experiment_id == experiment_id
    ]
    latest_lifecycle = lifecycle[-1] if lifecycle else None
    latest_evidence = evidence[-1] if evidence else None
    return {
        "experiment_id": experiment.experiment_id,
        "experiment_family_id": experiment.experiment_family_id,
        "trial_number": experiment.trial_number,
        "hypothesis_id": experiment.hypothesis_id,
        "dataset_binding_id": experiment.dataset_binding_id,
        "research_dataset_manifest_id": experiment.research_dataset_manifest_id,
        "feature_definition_ids": list(experiment.feature_definition_ids),
        "feature_set_id": experiment.feature_set_id,
        "label_definition_id": experiment.label_definition_id,
        "split_assignment_id": experiment.split_assignment_id,
        "primary_metric_id": experiment.primary_metric_id,
        "secondary_metric_ids": list(experiment.secondary_metric_ids),
        "baseline_id": experiment.baseline_id,
        "cost_model_reference": experiment.cost_model_reference,
        "preregistered_at": experiment.preregistered_at,
        "lifecycle_state": latest_lifecycle.to_state if latest_lifecycle else None,
        "result_status": (
            latest_evidence.result_status
            if latest_evidence
            else latest_lifecycle.terminal_result_status
            if latest_lifecycle
            else None
        ),
        "oos_exposure_ordinal": (
            latest_evidence.oos_exposure_ordinal if latest_evidence else None
        ),
        "lifecycle_receipt_ids": [item.lifecycle_receipt_id for item in lifecycle],
        "evidence_receipt_ids": [item.run_evidence_receipt_id for item in evidence],
    }


def _registry_summary(entries: tuple[Any, ...]) -> dict[str, int]:
    return {
        "experiment_count": sum(
            isinstance(entry.record, PreregisteredExperiment) for entry in entries
        ),
        "lifecycle_count": sum(
            isinstance(entry.record, LifecycleReceipt) for entry in entries
        ),
        "evidence_count": sum(
            isinstance(entry.record, RunEvidenceReceipt) for entry in entries
        ),
    }


def _registry_audit(entries: tuple[Any, ...]) -> list[dict[str, Any]]:
    items = []
    for entry in entries:
        record = entry.record
        if isinstance(record, LifecycleReceipt):
            items.append(
                {
                    "source": "WP170",
                    "record_id": record.lifecycle_receipt_id,
                    "experiment_id": record.experiment_id,
                    "kind": record.action,
                    "sequence": record.sequence_number,
                    "status": record.to_state,
                    "occurred_at": record.occurred_at,
                }
            )
        elif isinstance(record, RunEvidenceReceipt):
            items.append(
                {
                    "source": "WP170",
                    "record_id": record.run_evidence_receipt_id,
                    "experiment_id": record.experiment_id,
                    "kind": "RUN_EVIDENCE",
                    "sequence": entry.sequence_number,
                    "status": record.result_status,
                    "occurred_at": record.created_at,
                }
            )
    return items


def _audit(config: CockpitConfig, limit: int) -> list[dict[str, Any]]:
    entries = _registry_entries(config.experiment_registry_path)
    combined = _registry_audit(entries) + _recent_gaps(config.market_truth_path, limit)
    combined.sort(
        key=lambda item: (
            item["occurred_at"],
            item["source"],
            item["record_id"] or "",
            item["sequence"],
        ),
        reverse=True,
    )
    return combined[:limit]


def _readable(reader: Any, path: Path | None) -> bool:
    if path is None:
        return False
    try:
        reader(path)
        return True
    except Exception:
        return False


def _gateway_projection(
    path: Path | None, limit: int = DEFAULT_LIMIT
) -> dict[str, Any]:
    if path is None:
        raise CockpitError("SOURCE_UNAVAILABLE")
    try:
        return read_gateway_projection(path, limit=limit)
    except GatewayStoreError:
        raise CockpitError("SOURCE_UNAVAILABLE") from None


def _gateway_status(path: Path | None) -> dict[str, Any]:
    state = _gateway_projection(path, 1)["state"]
    try:
        gate_b_evidence = read_gate_b_evidence(path) if path is not None else {}
    except (GatewayError, GatewayStoreError):
        raise CockpitError("SOURCE_UNAVAILABLE") from None
    return {
        "read_only": True,
        "authority_state": state["authority_state"],
        "disabled": state["authority_state"] == "A0_DISABLED",
        "disable_reason": state["disable_reason"],
        "credential_configured": state["credential_configured"],
        "public_signer": state["public_signer"],
        "public_funder": state["public_funder"],
        "reconciliation_state": state["reconciliation_state"],
        "heartbeat_state": state["heartbeat_state"],
        "user_stream_state": state["user_stream_state"],
        "access_state": state["access_state"],
        "rate_limit_until_ns": state["rate_limit_until_ns"],
        "prepared_order_count": state["prepared_order_count"],
        "mutation_attempt_count": state["mutation_attempt_count"],
        "open_order_count": state["open_order_count"],
        "gate_b_authorized": False,
        "restricted_live_available": state.get("restricted_live_available", False),
        "restricted_live": state.get("restricted_live", {
            "armed": False,
            "halted": False,
            "create_attempt_count": 0,
            "capital_at_risk_pusd": "0",
            "capital_committed_pusd": "0",
            "reconciliation_state": state["reconciliation_state"],
        }),
        # WP174B/WP175: Gate-B remains locked in the persisted projection;
        # Gate-C evidence is separately sanitized below. No credential input or
        # mutation control is exposed by this GET-only cockpit.
        "gate_b": {
            "gate_b_capability_available": True,
            "gate_b_state": "B0_LOCKED",
            "credential_session_active": False,
            "public_signer": gate_b_evidence.get("public_signer"),
            "public_wallet": gate_b_evidence.get("public_wallet"),
            "wallet_type": gate_b_evidence.get("wallet_type", "DEPOSIT_WALLET"),
            "signature_type": gate_b_evidence.get("signature_type", "3"),
            "last_verification_receipt_id": gate_b_evidence.get(
                "last_verification_receipt_id"
            ),
            "last_verification_time_ns": gate_b_evidence.get(
                "last_verification_time_ns"
            ),
            "gate_b_reconciliation_state": gate_b_evidence.get(
                "gate_b_reconciliation_state", "REQUIRED"
            ),
            "create_transport_status": "GATE_C_REQUIRED",
            "cancel_capability_status": gate_b_evidence.get(
                "cancel_capability_status", "AVAILABLE"
            ),
        },
    }


def _gateway_audit(path: Path | None, limit: int) -> list[dict[str, Any]]:
    return _gateway_projection(path, limit)["audit"]


_SPA_PATHS = (
    "/", "/overview", "/markets", "/experiments", "/strategies",
    "/hermes", "/alpha", "/ops", "/paper", "/audit",
)
_STATIC_MEDIA = {
    ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif", ".ico": "image/vnd.microsoft.icon",
    ".avif": "image/avif", ".woff": "font/woff", ".woff2": "font/woff2",
    ".ttf": "font/ttf",
}
_STATIC_HEADERS = {
    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    # Own files only: no inline script, no frame, no other connection.
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'; "
                               "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}
_NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _safe_asset_part(part: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", part)) and part.lower() not in {
        "node_modules", "src", "storybook", "mockserviceworker.js",
    }


def _improvement(path: Path, digest: str) -> dict[str, Any]:
    try:
        return agent_ops.load_projection(path, digest)
    except agent_ops.AgentOpsUnavailable:
        raise CockpitError("SOURCE_UNAVAILABLE") from None


def _research_loop(path: Path) -> dict[str, Any]:
    now = time.time()
    times = (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - age)) for age in (0, agent_ops.STATUS_STALE_SECONDS, agent_ops.PAPER_STALE_SECONDS))
    try:
        return agent_ops.load_research_status(path, *times)
    except agent_ops.AgentOpsUnavailable:
        raise CockpitError("SOURCE_UNAVAILABLE") from None


def _chat_reads(config: CockpitConfig) -> dict[str, Any]:
    """The configured read projections of the page, by the names that the facts of a question carry."""
    market, registry, store = config.market_truth_path, config.experiment_registry_path, config.paper_store_path or config.research_status_path
    lifecycle, hermes = config.strategy_lifecycle_path, config.hermes_strategy_manager_path
    improvement, status = config.agent_improvement_projection_path, config.research_status_path
    reads = {
        "market": (market, lambda: _market_summary(market)),
        "market_recent": (market, lambda: _recent_market(market, MAX_LIMIT)),
        "experiments": (registry, lambda: _registry_summary(_registry_entries(registry))),
        "experiment_rows": (registry, lambda: _experiment_views(_registry_entries(registry))),
        "paper": (store, lambda: _paper_read(config, _paper_summary)),
        "paper_performance": (store, lambda: _paper_read(config, lambda path: _paper_performance(path, None))),
        "paper_positions": (store, lambda: _paper_read(config, lambda path: _items(_paper_positions(path, 5), 5))),
        "paper_risk": (store, lambda: _paper_read(config, _paper_risk)),
        "gateway": (config.gateway_store_path, lambda: _gateway_status(config.gateway_store_path)),
        "strategies": (lifecycle, lambda: research.strategy_list(lifecycle, hermes, MAX_LIMIT)),
        "assessments": (hermes, lambda: research.assessment_list(lifecycle, hermes, MAX_LIMIT)),
        "portfolio": (lifecycle, lambda: ops.portfolio_projection(lifecycle, time.time_ns())),
        "research_loop": (status, lambda: _research_loop(status)),
        "improvement": (improvement, lambda: _improvement(improvement, config.agent_improvement_projection_sha256)),
    }
    return {name: read for name, (path, read) in reads.items() if path is not None}


def _frontend_root(path: Path) -> Path:
    """Validate the trusted build without resolving away a symlink before checking it."""
    try:
        if not path.is_absolute() or ".." in path.parts:
            raise ValueError
        if any(part.is_symlink() for part in (path, *path.parents)):
            raise ValueError
        root = path.resolve(strict=True)
        index, assets = root / "index.html", root / "assets"
        if not root.is_dir() or index.is_symlink() or not index.is_file():
            raise ValueError
        if assets.is_symlink() or not assets.is_dir():
            raise ValueError
        for item in assets.rglob("*"):
            if item.is_symlink() or not (item.is_dir() or item.is_file()):
                raise ValueError
            if any(not _safe_asset_part(p)
                   for p in item.relative_to(assets).parts):
                raise ValueError
            if item.is_file() and item.suffix.lower() not in _STATIC_MEDIA:
                raise ValueError
        return root
    except (OSError, ValueError, RuntimeError):
        raise ValueError("FRONTEND_DIST_INVALID") from None


def _frontend_response(root: Path, relative: str) -> FileResponse:
    """Serve only a regular index or approved asset; never a source or SPA fallback."""
    try:
        if relative != "index.html":
            parts = relative.split("/")
            if parts[0] != "assets" or any(
                not _safe_asset_part(p) for p in parts
            ) or Path(relative).suffix.lower() not in _STATIC_MEDIA:
                raise ValueError
        # Recheck root/index/tree safety if an operator replaces the external build.
        _frontend_root(root)
        file = root / relative
        if not file.is_file() or file.is_symlink() or not file.resolve(strict=True).is_relative_to(root):
            raise ValueError
        media = "text/html" if relative == "index.html" else _STATIC_MEDIA[file.suffix.lower()]
        return FileResponse(file, media_type=media, headers=_STATIC_HEADERS)
    except (OSError, ValueError, RuntimeError):
        raise CockpitError("NOT_FOUND") from None


class _NoStore:
    """ASGI layer: no answer below /api is kept by a browser or a proxy."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        async def fresh(message: Any) -> None:
            if message["type"] == "http.response.start" and all(name.lower() != b"cache-control" for name, _ in message["headers"]):
                message = {**message, "headers": [*message["headers"], (b"cache-control", b"no-store")]}
            await send(message)

        below = scope["type"] == "http" and scope["path"].startswith("/api/")
        await self.app(scope, receive, fresh if below else send)


def create_app(config: CockpitConfig) -> FastAPI:
    """Create the import-safe, manually launched read-only cockpit application."""
    frontend = _frontend_root(config.frontend_dist) if config.frontend_dist is not None else None
    owner = access.OwnerAccess(config.owner_access_path, config.owner_public_origin)
    talk = chat.Chat(owner, config.chat_directory, config.chat_hermes_root, config.chat_offline_test, _chat_reads(config),
                     config.chat_provider_directory)

    documents = {"docs_url": None, "redoc_url": None, "openapi_url": None} if owner.on else {}  # the list of routes is for no stranger

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        await run_in_threadpool(talk.close)

    app = FastAPI(title="WP171 Operator Cockpit", version="1.0.0", lifespan=lifespan, **documents)
    if config.owner_public_origin is None:  # the development page is a foreign origin for a server with a private public name
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "Authorization"],
        )
    app.add_middleware(_NoStore)
    app.add_middleware(access.OwnerBoundary, access=owner)  # added last, so its rules run before everything else

    @app.exception_handler(CockpitError)
    async def cockpit_error_handler(
        request: Request, exc: CockpitError
    ) -> JSONResponse:
        return _error_response(exc.code, _needs(config, request.url.path) if exc.code == "SOURCE_UNAVAILABLE" else None)

    @app.exception_handler(research.ResearchProjectionError)
    async def research_error_handler(
        request: Request, exc: research.ResearchProjectionError
    ) -> JSONResponse:
        return _error_response(exc.code, _needs(config, request.url.path) if exc.code == "SOURCE_UNAVAILABLE" else None)

    @app.exception_handler(ops.OpsProjectionError)
    async def ops_error_handler(
        request: Request, exc: ops.OpsProjectionError
    ) -> JSONResponse:
        return _error_response(exc.code, _needs(config, request.url.path) if exc.code == "SOURCE_UNAVAILABLE" else None)

    @app.exception_handler(commands.CommandError)
    async def command_error_handler(
        _request: Request, exc: commands.CommandError
    ) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content=exc.body())

    @app.exception_handler(access.AccessError)
    @app.exception_handler(chat.ChatError)
    async def owner_error_handler(
        _request: Request, exc: access.AccessError | chat.ChatError
    ) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content={"error": {"code": exc.code}}, headers=_NO_STORE)

    @app.exception_handler(Exception)
    async def internal_error_handler(
        _request: Request, _exc: Exception
    ) -> JSONResponse:
        return _error_response("INTERNAL_ERROR")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        wp169_readable = _readable(_market_summary, config.market_truth_path)
        wp170_readable = _readable(_registry_entries, config.experiment_registry_path)
        paper_readable = _readable(_paper_summary, config.paper_store_path)
        gateway_readable = _readable(_gateway_status, config.gateway_store_path)
        system = _paper_source(config)
        paper_ok = config.paper_store_path is None or paper_readable
        gateway_ok = config.gateway_store_path is None or gateway_readable
        return {
            "status": "OK"
            if wp169_readable and wp170_readable and paper_ok and gateway_ok
            and system["system"] not in ("FAILED", "REFUSED", "STALE") and system["account"] != "FAILED"
            else "DEGRADED",
            "read_only": True,
            "wp169": {
                "configured": config.market_truth_path is not None,
                "readable": wp169_readable,
            },
            "wp170": {
                "configured": config.experiment_registry_path is not None,
                "readable": wp170_readable,
            },
            "paper": {
                "configured": config.paper_store_path is not None,
                "readable": paper_readable,
            },
            "gateway": {
                "configured": config.gateway_store_path is not None,
                "readable": gateway_readable,
            },
            **({} if config.research_status_path is None else {"paper_system": {k: v for k, v in system.items() if k != "store"}}),
            **({} if config.local_notes_path is None else {"local_notes": agent_ops.load_local_notes(config.local_notes_path)}),
        }

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        market = _market_summary(config.market_truth_path)
        entries = _registry_entries(config.experiment_registry_path)
        experiments = _registry_summary(entries)
        return {
            "read_only": True,
            "market_truth": market,
            "experiments": experiments,
            "paper": (
                _paper_read(config, _paper_summary)
                if _paper_source(config)["store"] is not None
                else None
            ),
            "gateway": (
                _gateway_status(config.gateway_store_path)
                if config.gateway_store_path is not None
                else None
            ),
            "recent_activity": {
                "market_truth_count": len(
                    _recent_market(config.market_truth_path, DEFAULT_LIMIT)
                ),
                "audit_count": len(_audit(config, DEFAULT_LIMIT)),
            },
        }

    @app.get("/api/market-truth/recent")
    def market_truth_recent(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        items = _recent_market(config.market_truth_path, limit)
        return {"items": items, "count": len(items), "limit": limit}

    @app.get("/api/experiments")
    def experiments(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        items = _experiment_views(_registry_entries(config.experiment_registry_path))[
            :limit
        ]
        return {"items": items, "count": len(items), "limit": limit}

    @app.get("/api/experiments/{experiment_id}")
    def experiment_detail(experiment_id: str) -> dict[str, Any]:
        if not EXPERIMENT_ID_RE.fullmatch(experiment_id):
            raise CockpitError("INVALID_INPUT")
        item = _experiment_detail(
            _registry_entries(config.experiment_registry_path), experiment_id
        )
        return {"item": item}

    @app.get("/api/audit/recent")
    def audit_recent(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        items = _audit(config, limit)
        return {"items": items, "count": len(items), "limit": limit}

    @app.get("/api/paper/summary")
    def paper_summary() -> dict[str, Any]:
        return _paper_read(config, _paper_summary)

    @app.get("/api/paper/performance")
    def paper_performance(request: Request) -> dict[str, Any]:
        if list(request.query_params.multi_items()):
            raise CockpitError("INVALID_INPUT")
        return _paper_read(config, lambda store: _paper_performance(store, store.report if isinstance(store, paper.ClosedStore) else config.paper_report_path))

    @app.get("/api/paper/orders")
    def paper_orders(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        return _paper_read(config, lambda store: _items(_paper_orders(store, limit), limit))

    @app.get("/api/paper/fills")
    def paper_fills(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        return _paper_read(config, lambda store: _items(_paper_fills(store, limit), limit))

    @app.get("/api/paper/positions")
    def paper_positions(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        return _paper_read(config, lambda store: _items(_paper_positions(store, limit), limit))

    @app.get("/api/paper/risk")
    def paper_risk() -> dict[str, Any]:
        return _paper_read(config, _paper_risk)

    @app.get("/api/paper/audit")
    def paper_audit(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        return _paper_read(config, lambda store: _items(_paper_audit(store, limit), limit))

    @app.get("/api/gateway/status")
    def gateway_status() -> dict[str, Any]:
        return _gateway_status(config.gateway_store_path)

    @app.get("/api/gateway/audit")
    def gateway_audit(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        items = _gateway_audit(config.gateway_store_path, limit)
        return {"items": items, "count": len(items), "limit": limit}

    # S10-CC-RESEARCH-01: verified StrategyLifecycle + Hermes soft-assessment
    # projections. GET only; no Hermes invocation and no lifecycle mutation.
    @app.get("/api/strategies")
    def strategies(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        items = research.strategy_list(
            config.strategy_lifecycle_path, config.hermes_strategy_manager_path, limit
        )
        return {"items": items, "count": len(items), "limit": limit}

    @app.get("/api/strategies/{strategy_version_id}")
    def strategy_detail(strategy_version_id: str) -> dict[str, Any]:
        if not research.STRATEGY_VERSION_ID_RE.fullmatch(strategy_version_id):
            raise CockpitError("INVALID_INPUT")
        item = research.strategy_detail(
            config.strategy_lifecycle_path,
            config.hermes_strategy_manager_path,
            strategy_version_id,
        )
        return {"item": item}

    @app.get("/api/hermes/assessments")
    def hermes_assessments(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        items = research.assessment_list(
            config.strategy_lifecycle_path, config.hermes_strategy_manager_path, limit
        )
        return {"items": items, "count": len(items), "limit": limit}

    @app.get("/api/hermes/assessments/{assessment_id}")
    def hermes_assessment_detail(assessment_id: str) -> dict[str, Any]:
        if not research.ASSESSMENT_ID_RE.fullmatch(assessment_id):
            raise CockpitError("INVALID_INPUT")
        item = research.assessment_detail(
            config.strategy_lifecycle_path,
            config.hermes_strategy_manager_path,
            assessment_id,
        )
        return {"item": item}

    # S10-CC-RESEARCH-02: verified Alpha Factory research memory + Alpha Discovery
    # evidence projections. GET only; no Alpha append/init, qualification or network.
    @app.get("/api/alpha/memory")
    def alpha_memory() -> dict[str, Any]:
        return research.alpha_memory_summary(config.alpha_factory_registry_path)

    @app.get("/api/alpha/candidates")
    def alpha_candidates(request: Request) -> dict[str, Any]:
        limit = _request_limit(request)
        items = research.alpha_candidate_list(config.alpha_factory_registry_path, limit)
        return {"items": items, "count": len(items), "limit": limit}

    @app.get("/api/alpha/candidates/{candidate_id}")
    def alpha_candidate_detail(candidate_id: str) -> dict[str, Any]:
        if not research.ALPHA_CANDIDATE_ID_RE.fullmatch(candidate_id):
            raise CockpitError("INVALID_INPUT")
        return research.alpha_candidate_detail(config.alpha_factory_registry_path, candidate_id)

    @app.get("/api/alpha/episodes/{research_episode_id}")
    def alpha_episode_detail(research_episode_id: str) -> dict[str, Any]:
        if not research.ALPHA_EPISODE_ID_RE.fullmatch(research_episode_id):
            raise CockpitError("INVALID_INPUT")
        item = research.alpha_episode_detail(
            config.alpha_factory_registry_path, research_episode_id
        )
        return {"item": item}

    @app.get("/api/alpha/discovery/queue")
    def alpha_discovery_queue() -> dict[str, Any]:
        return research.alpha_discovery_queue(config.alpha_discovery_registry_path)

    @app.get("/api/alpha/discovery/triage/{market_triage_decision_id}")
    def alpha_discovery_triage(market_triage_decision_id: str) -> dict[str, Any]:
        if not research.ALPHA_TRIAGE_ID_RE.fullmatch(market_triage_decision_id):
            raise CockpitError("INVALID_INPUT")
        return research.alpha_triage_detail(
            config.alpha_discovery_registry_path,
            config.alpha_factory_registry_path,
            market_triage_decision_id,
        )

    # S10-CC-OPS-01: verified StrategyLifecycle portfolio authority, budget reservations
    # and the canonical capacity evaluator at one backend request time. GET only; budget
    # reservations are not account exposure and imply no Gate-C, execution or live authority.
    @app.get("/api/ops/portfolio")
    def ops_portfolio(request: Request) -> dict[str, Any]:
        if list(request.query_params.multi_items()):
            raise CockpitError("INVALID_INPUT")
        evaluated_at_ns = time.time_ns()
        return ops.portfolio_projection(config.strategy_lifecycle_path, evaluated_at_ns)

    # S10-CAP-BOT-IMPROVEMENT-01: opt-in recorded offline A9 operations projection. Registered
    # only when the operator configured the file and its exact SHA-256; read and checked on every
    # request. GET only; not a fresh host/provider/account check and no economic authority.
    if config.agent_improvement_projection_path is not None:
        projection_path = config.agent_improvement_projection_path
        projection_sha256 = config.agent_improvement_projection_sha256

        @app.get("/api/ops/agent-improvement")
        def ops_agent_improvement(request: Request) -> dict[str, Any]:
            if list(request.query_params.multi_items()):
                raise CockpitError("INVALID_INPUT")
            return _improvement(projection_path, projection_sha256)

    # S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: opt-in recorded state of the research cycle. GET only.
    if config.research_status_path is not None:

        @app.get("/api/ops/research-loop")
        def ops_research_loop(request: Request) -> dict[str, Any]:
            if list(request.query_params.multi_items()):
                raise CockpitError("INVALID_INPUT")
            return _loop_view(config)

    # S10-CC-STREAM-01: default-off same-origin refresh/resync signal transport. GET only; the
    # events carry transport metadata only and never canonical domain payloads. Existing GET
    # projections stay the sole authoritative data surfaces.
    @app.get("/api/stream/status")
    async def stream_status(request: Request) -> dict[str, Any]:
        if list(request.query_params.multi_items()):
            raise CockpitError("INVALID_INPUT")
        return stream.stream_status(config.streaming_enabled)

    @app.get("/api/stream/events")
    async def stream_events(request: Request) -> StreamingResponse:
        pairs = list(request.query_params.multi_items())
        if (
            len(pairs) != 1
            or pairs[0][0] != "family"
            or pairs[0][1] not in stream.STREAM_FAMILIES
        ):
            raise CockpitError("INVALID_INPUT")
        if not config.streaming_enabled:
            raise CockpitError("STREAM_DISABLED")
        headers = access.text_headers(request.scope["headers"])
        signed_in = owner.session(headers, use=False) is not None

        async def ended() -> bool:
            """Also a stream that began under an owner session ends with that session."""
            return await request.is_disconnected() or signed_in and owner.session(headers, use=False) is None

        return StreamingResponse(
            stream.event_stream(pairs[0][1], ended),
            media_type="text/event-stream",
            headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"},
        )

    # S10-CC-CMD-01: default-off protected lifecycle-governance commands. The bearer token is
    # an explicit Authorization header (no cookie, no ambient browser auth); the canonical
    # StrategyLifecycle record is the durable receipt. No server-side retry of any step.
    @app.get("/api/commands/status")
    async def commands_status(request: Request) -> dict[str, Any]:
        if list(request.query_params.multi_items()):
            raise commands.CommandError("INVALID_COMMAND")
        return commands.command_status(config.command_auth)

    @app.post("/api/commands/session")
    async def commands_session(request: Request) -> dict[str, Any]:
        auth = commands.require_enabled(config.command_auth)
        raw = await _command_body(request, json_body=True)
        return commands.login(auth, raw)

    @app.post("/api/commands/session/revoke")
    async def commands_session_revoke(request: Request) -> dict[str, Any]:
        auth = commands.require_enabled(config.command_auth)
        authorization = request.headers.getlist("authorization")
        auth.authenticate(authorization)
        await _command_body(request, json_body=False)
        return auth.revoke(authorization)

    @app.post("/api/commands/execute")
    async def commands_execute(request: Request) -> dict[str, Any]:
        auth = commands.require_enabled(config.command_auth)
        authorization = request.headers.getlist("authorization")
        auth.authenticate(authorization)
        raw = await _command_body(request, json_body=True)
        # Re-authenticate after the body await: a revoke, new login or lock that landed while
        # the body was read must win. Nothing below awaits, so the session cannot change again.
        session = auth.authenticate(authorization)
        return commands.execute_command(auth, session, config.strategy_lifecycle_path, raw)

    # S10-CAP-FINAL-CONTROL-CENTER-01: owner sign-in and conversation. The boundary has already checked host, proxy,
    # origin, session and CSRF value; a session is looked up again here because it may have ended since.
    def signed_in_owner(request: Request) -> access.OwnerSession:
        session = owner.session(access.text_headers(request.scope["headers"]))
        if session is None:
            raise access.AccessError("OWNER_SESSION_REQUIRED")
        return session

    @app.get("/api/chat/status")
    async def chat_status(request: Request) -> JSONResponse:
        _no_query(request)
        session = owner.session(access.text_headers(request.scope["headers"]))
        return JSONResponse(await run_in_threadpool(talk.status, session), headers=_NO_STORE)

    @app.post("/api/chat/session")
    async def chat_session(request: Request) -> JSONResponse:
        raw = await _chat_body(request, access.MAX_SIGN_IN_BYTES)
        session, token = owner.sign_in(raw)
        cookie = owner.cookie(token, access.text_headers(request.scope["headers"]))
        return JSONResponse(chat.session_view(session), headers={**_NO_STORE, "Set-Cookie": cookie})

    @app.post("/api/chat/session/revoke")
    async def chat_session_revoke(request: Request) -> JSONResponse:
        await _chat_body(request, 0)
        session = signed_in_owner(request)
        owner.revoke(session)
        await run_in_threadpool(talk.sign_out, session.owner_id)
        cookie = owner.cookie(None, access.text_headers(request.scope["headers"]))
        return JSONResponse({"revoked": True}, headers={**_NO_STORE, "Set-Cookie": cookie})

    @app.get("/api/chat/requests")
    async def chat_requests(request: Request) -> JSONResponse:
        _no_query(request)
        return JSONResponse(await run_in_threadpool(talk.history, signed_in_owner(request).owner_id), headers=_NO_STORE)

    @app.post("/api/chat/requests")
    async def chat_ask(request: Request) -> JSONResponse:
        raw = await _chat_body(request, chat.MAX_BODY_BYTES)
        status, record = await run_in_threadpool(talk.ask, signed_in_owner(request), raw)
        return JSONResponse(record, status_code=status, headers=_NO_STORE)

    @app.get("/api/chat/requests/{request_id}")
    async def chat_request(request: Request, request_id: str) -> JSONResponse:
        _no_query(request)
        return JSONResponse(await run_in_threadpool(talk.one, signed_in_owner(request).owner_id, request_id), headers=_NO_STORE)

    @app.post("/api/chat/requests/{request_id}/cancel")
    async def chat_cancel(request: Request, request_id: str) -> JSONResponse:
        await _chat_body(request, 0)
        return JSONResponse(await run_in_threadpool(talk.cancel, signed_in_owner(request).owner_id, request_id), headers=_NO_STORE)

    if frontend is not None:
        async def frontend_index() -> FileResponse:
            return _frontend_response(frontend, "index.html")

        async def frontend_asset(asset_path: str) -> FileResponse:
            return _frontend_response(frontend, "assets/" + asset_path)

        for path in _SPA_PATHS:
            app.add_api_route(path, frontend_index, methods=["GET", "HEAD"], include_in_schema=False)
        app.add_api_route("/assets/{asset_path:path}", frontend_asset,
                          methods=["GET", "HEAD"], include_in_schema=False)

    return app


def _no_query(request: Request) -> None:
    if list(request.query_params.multi_items()):
        raise chat.ChatError("INVALID_INPUT")


async def _chat_body(request: Request, most: int) -> bytes:
    """At most ``most`` bytes of JSON, or with 0 no body at all; never a query."""
    _no_query(request)
    media = request.headers.getlist("content-type")
    if most and (len(media) != 1 or media[0].split(";", 1)[0].strip().lower() != "application/json"):
        raise chat.ChatError("INVALID_INPUT")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > most:
            raise chat.ChatError("INVALID_INPUT")
    return bytes(body)


async def _command_body(request: Request, *, json_body: bool) -> bytes:
    """Bounded command body: no query, exact JSON media type (or an empty revoke body)."""
    if list(request.query_params.multi_items()):
        raise commands.CommandError("INVALID_COMMAND")
    if json_body:
        media = request.headers.getlist("content-type")
        if len(media) != 1 or media[0].split(";", 1)[0].strip().lower() != "application/json":
            raise commands.CommandError("INVALID_COMMAND")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > commands.MAX_COMMAND_BODY_BYTES:
            raise commands.CommandError("INVALID_COMMAND")
    if not json_body and body:
        raise commands.CommandError("INVALID_COMMAND")
    return bytes(body)


class _CockpitArgumentParser(argparse.ArgumentParser):
    """S10-CC-CMD-01: never echo argv values in CLI errors (a mistyped command secret stays private)."""

    def error(self, message: str):  # type: ignore[override]
        # argparse diagnostics can contain arbitrary repr-quoted argv (including both quote styles).
        # A closed message avoids echoing mistyped credentials under every parser failure.
        safe_messages = {
            "--port must be between 1 and 65535",
            "OWNER_ACCESS_CONFIG_INVALID",
            "CHAT_CONFIG_INVALID",
            "AGENT_IMPROVEMENT_PROJECTION_CONFIG_INVALID",
            "--operator-id requires --enable-commands",
            "--enable-commands bootstrap failed: OPERATOR_ID_INVALID",
            "--enable-commands bootstrap failed: TTY_REQUIRED",
            "--enable-commands bootstrap failed: SECRET_INVALID",
        }
        super().error(message if message in safe_messages else "INVALID_COCKPIT_ARGUMENTS")


def main(argv: list[str] | None = None) -> int:
    parser = _CockpitArgumentParser(
        description="Run the local WP171 read-only cockpit"
    )
    parser.add_argument("--market-truth-store", required=True, type=Path)
    parser.add_argument("--experiment-registry", required=True, type=Path)
    parser.add_argument("--paper-store", type=Path)
    parser.add_argument("--gateway-store", type=Path)
    parser.add_argument("--strategy-lifecycle-store", type=Path)
    parser.add_argument("--hermes-strategy-manager-store", type=Path)
    parser.add_argument("--alpha-factory-registry", type=Path)
    parser.add_argument("--alpha-discovery-registry", type=Path)
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--enable-streaming", action="store_true", default=False)
    parser.add_argument("--enable-commands", action="store_true", default=False)
    parser.add_argument("--operator-id")
    parser.add_argument("--frontend-dist", type=Path)
    parser.add_argument("--agent-improvement-projection", type=Path)
    parser.add_argument("--agent-improvement-projection-sha256")
    parser.add_argument("--research-status", type=Path)
    parser.add_argument("--paper-report", type=Path)
    parser.add_argument("--local-notes", type=Path)
    parser.add_argument("--owner-access-file", type=Path)
    parser.add_argument("--owner-public-origin")
    parser.add_argument("--chat-directory", type=Path)
    parser.add_argument("--chat-hermes-root", type=Path)
    parser.add_argument("--chat-offline-test", action="store_true", default=False)
    parser.add_argument("--chat-provider-directory", type=Path)
    args = parser.parse_args(argv)
    try:
        agent_ops.check_config(
            args.agent_improvement_projection, args.agent_improvement_projection_sha256
        )
    except ValueError:
        parser.error("AGENT_IMPROVEMENT_PROJECTION_CONFIG_INVALID")
    try:
        access.OwnerAccess(args.owner_access_file, args.owner_public_origin)
    except ValueError:
        parser.error("OWNER_ACCESS_CONFIG_INVALID")
    if args.chat_offline_test and args.chat_provider_directory is not None:
        parser.error("CHAT_CONFIG_INVALID")
    if args.frontend_dist is not None:
        try:
            _frontend_root(args.frontend_dist)
        except ValueError:
            parser.error("FRONTEND_DIST_INVALID")
    if args.port < 1 or args.port > 65_535:
        parser.error("--port must be between 1 and 65535")
    command_auth = None
    if args.enable_commands:
        # The command secret is read once from the TTY via getpass; never argv/file/config.
        try:
            command_auth = commands.bootstrap_command_auth(args.operator_id)
        except commands.CommandBootstrapError as failure:
            parser.error(f"--enable-commands bootstrap failed: {failure.code}")
    elif args.operator_id is not None:
        parser.error("--operator-id requires --enable-commands")
    import uvicorn

    uvicorn.run(
        create_app(
            CockpitConfig(
                args.market_truth_store,
                args.experiment_registry,
                args.paper_store,
                args.gateway_store,
                args.strategy_lifecycle_store,
                args.hermes_strategy_manager_store,
                args.alpha_factory_registry,
                args.alpha_discovery_registry,
                streaming_enabled=args.enable_streaming,
                command_auth=command_auth,
                frontend_dist=args.frontend_dist,
                agent_improvement_projection_path=args.agent_improvement_projection,
                agent_improvement_projection_sha256=args.agent_improvement_projection_sha256,
                research_status_path=args.research_status,
                local_notes_path=args.local_notes,
                paper_report_path=args.paper_report,
                owner_access_path=args.owner_access_file,
                owner_public_origin=args.owner_public_origin,
                chat_directory=args.chat_directory,
                chat_hermes_root=args.chat_hermes_root,
                chat_offline_test=args.chat_offline_test,
                chat_provider_directory=args.chat_provider_directory,
            )
        ),
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,  # no forwarded address or scheme is ever believed
        timeout_graceful_shutdown=5,  # an open refresh stream never ends by itself and would hold back the end of a question
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
