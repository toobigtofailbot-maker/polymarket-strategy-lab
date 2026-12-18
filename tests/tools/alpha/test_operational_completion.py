"""S10-CAP-INTEGRATED-LIVE-OPS-01: capture, settlement, study, cycle and the end-to-end authority proofs.

Every transport here is injected, so every receipt is a CONTROLLED_FIXTURE by the product's own code path. Nothing in
this file is market evidence, a result or a reason to trade.
"""
from __future__ import annotations

from contextlib import contextmanager, redirect_stderr
import copy
from decimal import Decimal
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import sys

import pytest

from src.data_layer.analytical_research import prospective_study as PS
from src.data_layer.analytical_research import source_grounding as SG
from src.data_layer.polymarket import market_truth as MT
from src.research_runtime import executable_edge as EE
from tools.alpha import run_execution_economics_spine as B3
from tools.alpha import run_operational_completion as OPS

RELEASE = "a" * 40
METHOD, PIPELINE = "1" * 64, "3" * 64
DECISION_RULE = {"schema_id": PS.RULE_SCHEMA, "rule": PS.DECISION, "min_edge": "0.02", "tick": "0.01"}
ENROL, GAMMA_AT, DECIDED = "2026-12-10T11:59:40Z", "2026-12-10T11:59:50.000000Z", "2026-12-10T12:00:00Z"
BOOK_AT, DELTA_AT, WINDOW_END = "2026-12-10T12:00:00.000000Z", "2026-12-10T12:00:01.000000Z", "2026-12-10T12:00:02Z"
COMMIT, RESOLVED, SETTLED_AT, DUE = ("2026-12-10T12:00:30Z", "2026-12-12T00:00:00Z", "2026-12-12T01:00:00.000000Z", "2027-02-10T00:00:00Z")
FROZEN_AT, ENROL_SEEN, HORIZON = "2026-12-01T00:00:00Z", "2026-12-10T11:59:30.000000Z", "2026-12-20T00:00:00Z"
COST_MODEL = dict(model_version="s10/1", execution_mode="AGGRESSIVE_TAKER", fee_schedule_reference="gamma:feeSchedule", fee_rate_bps="150",
                  latency_ns=10, order_ttl_ns=None, size_grid=["10"], queue_ahead_multiplier="1", markout_horizon_ns=20,
                  net_edge_threshold="0.01", minimum_fill_ratio="0.8", minimum_capacity_quantity="10", max_data_age_ns=2_000_000_000)


def cost_model_id() -> str:
    return EE.build_execution_cost_model(**dict(COST_MODEL, size_grid=("10",))).cost_model_id


def market(index: int = 1) -> dict:
    return {"market_id": str(5000 + index), "condition_id": f"0x{index:064x}", "token_ids": [str(700000 + 2 * index), str(700001 + 2 * index)]}


def gamma(found: dict, winner: int | None = None, **over) -> dict:
    page = {"id": found["market_id"], "conditionId": found["condition_id"], "clobTokenIds": json.dumps(found["token_ids"]),
            "outcomes": json.dumps(["Yes", "No"]), "question": "Will the fixture event happen?", "active": True, "closed": False,
            "events": [{"id": "9" + found["market_id"]}], "endDate": HORIZON, "description": "Resolves Yes if the fixture event happens.",
            "acceptingOrders": True, "enableOrderBook": True, "feesEnabled": True, "orderPriceMinTickSize": 0.01, "orderMinSize": 5,
            "feeSchedule": {"exponent": 1, "rate": 0.03, "takerOnly": True, "rebateRate": 0}}
    if winner is not None:
        page.update(closed=True, umaResolutionStatus="resolved", closedTime="2026-12-12 00:00:00+00",
                    outcomePrices=json.dumps(["1", "0"] if winner == 0 else ["0", "1"]))
    page.update(over)
    return page


def seams(found: dict, page: object, at: str = GAMMA_AT, frames: tuple = ()) -> dict:
    """Native injection points only. ``frames`` are (received_at, message) websocket bodies of the first token."""
    def data(url, headers, timeout):
        return 200, {}, json.dumps(page if "gamma-api" in url else {} if "clob." in url else []).encode()

    def rpc(url, body, timeout):
        call = json.loads(body)
        method = call["method"]
        block = {"number": (call.get("params") or [None])[0], "hash": "0x" + "a" * 64, "timestamp": hex(1720000000)}
        value = {"eth_chainId": "0x89", "eth_blockNumber": "0x3e8", "eth_getLogs": []}.get(method, block)
        return 200, {}, json.dumps({"result": value}).encode()

    async def socket(asset_ids, store, stop, *, limits=None, **_):
        session = "00000000-0000-4000-8000-000000000001"
        if frames:
            store.mark_session(session, "STREAMING", min(at, frames[0][0]))  # a stream opens before its first message
        ready: dict = {}
        for number, (received, body) in enumerate(frames):
            raw = MT.make_raw_envelope("WS", "polymarket:market-ws", f"ws:{session}:frame:{number}", received,
                                       json.dumps(body, separators=(",", ":")).encode(), occurrence_sequence=number)
            store.append(raw, MT.normalize_websocket_message(raw, book_readiness=ready))
            ready = {asset_ids[0]: True}
        return store.receipt("STOPPED", (), "CALLER_STOP")

    async def wait(seconds, stop):
        stop.set()
        return True
    return {"data_transport": data, "rpc_transport": rpc, "websocket_runner": socket, "clock": lambda: at, "wait_fn": wait}


def book(found: dict, ask: str = "0.6", size: str = "40", bids: bool = True) -> tuple:
    stamp = int(PS.when(BOOK_AT).timestamp()) * 1000
    token = found["token_ids"][0]
    return ((BOOK_AT, {"event_type": "book", "asset_id": token, "market": found["condition_id"], "timestamp": str(stamp),
                       "bids": [{"price": "0.58", "size": "40"}] if bids else [], "asks": [{"price": ask, "size": size}]}),
            (DELTA_AT, {"event_type": "price_change", "market": found["condition_id"], "timestamp": str(stamp + 1000),
                        "price_changes": [{"asset_id": token, "price": "0.57", "size": "5", "side": "BUY"}]}))


def resolved_frame(found: dict, winner: int, **over) -> tuple:
    body = {"event_type": "market_resolved", "market": found["condition_id"], "assets_ids": found["token_ids"],
            "winning_asset_id": found["token_ids"][winner], "timestamp": str(int(PS.when(RESOLVED).timestamp()) * 1000)}
    body.update(over)
    return (SETTLED_AT, body)


@contextmanager
def terminal(text: str):
    """A real pseudo-terminal: the product has no test switch for the typed digest."""
    if sys.platform != "linux":
        pytest.skip("the approved capture runs only on Linux: its digest is typed at a terminal")
    import pty
    master, slave = pty.openpty()
    os.write(master, text.encode() + b"\n")
    saved, sys.stdin = sys.stdin, os.fdopen(slave, "r")
    try:
        with redirect_stderr(io.StringIO()):
            yield
    finally:
        sys.stdin.close()
        sys.stdin = saved
        os.close(master)


class World:
    """Plans, records and budget of one fictional operator, in separate folders."""

    def __init__(self, root: Path, monkeypatch):
        self.root, self.patch, self.runs = root, monkeypatch, 0
        for name in ("plans", "approvals", "state"):
            (root / name).mkdir()
        self.at(ENROL)
        monkeypatch.setattr(OPS, "_release", lambda: RELEASE)

    def at(self, moment: str) -> None:
        self.patch.setattr(OPS, "_now", lambda: moment)

    def files(self, found: dict, plan_over: dict | None = None, record_over: dict | None = None) -> tuple[Path, Path]:
        self.runs += 1
        plan = {"schema_id": PS.PLAN_SCHEMA, "release": RELEASE, "markets": [found],
                "rights": {"statement": "Fixture text only.", "source": f"fixture run {self.runs}"}, "hosts": list(PS.HOSTS),
                "starts_at": "2026-12-01T00:00:00Z", "ends_at": "2027-12-31T00:00:00Z",
                "ceilings": {"requests": 60, "bytes": 1 << 24, "rows": 1000, "reconnects": 2, "retries": 1, "runtime_seconds": 30}}
        plan.update(plan_over or {})
        plan_file = self.root / "plans" / f"{self.runs}.json"
        plan_file.write_text(json.dumps(plan), encoding="utf-8")
        record = {"schema_id": PS.APPROVAL_SCHEMA, "record_id": f"fixture-{self.runs}", "approver": "Fixture Operator",
                  "operation": "PUBLIC_CAPTURE", "plan_sha256": hashlib.sha256(plan_file.read_bytes()).hexdigest(),
                  "rights_sha256": PS.digest(plan["rights"]), **{k: copy.deepcopy(plan[k]) for k in PS.SHARED},
                  "state_root": str(self.root / "state"), "valid_from": "2026-12-01T00:00:00Z", "valid_until": "2027-12-31T00:00:00Z",
                  "attempts": 1, "cost_ceiling_usd": 0,
                  "budget": {"budget_id": "fixture", "total_requests": 10**6, "total_bytes": 1 << 40, "total_seconds": 10**6}}
        record.update(record_over or {})
        record_file = self.root / "approvals" / f"{self.runs}.json"
        record_file.write_text(json.dumps(record), encoding="utf-8")
        return plan_file, record_file

    def capture(self, found: dict, transports: dict, files: tuple | None = None, typed: str | None = None, allow: bool = True) -> Path:
        plan, record = files or self.files(found)
        out = self.root / f"capture-{self.runs}"
        with terminal(typed or hashlib.sha256(record.read_bytes()).hexdigest()):
            OPS.capture(plan, record, out, allow, transports)
        return out

    def case(self, found: dict, capture: Path, **over) -> Path:
        case = {"schema_id": "s10-cap-b3-real-economics-case-v1", "capture_receipt_id": OPS.open_capture(capture)[1], "market": found,
                "token_id": found["token_ids"][0], "outcome_label": "Yes", "yes_label": "Yes",
                "window": {"start": BOOK_AT, "end": WINDOW_END},
                "forecast": {"source_receipt_id": "fixture:forecast", "method_sha256": METHOD, "p_yes": "0.9", "market_p_yes": "0.59",
                             "cutoff": GAMMA_AT},
                "decision": {"decided_at": DECIDED, "shares": "10", "limit_price": "0.6"}, "cost_model": COST_MODEL,
                "costs": {"operating_usd": "0.01", "provider_usd": "0"}, "experiment_id": None}
        for key, value in over.items():
            case[key] = {**case[key], **value} if type(value) is dict else value
        path = capture.with_suffix(f".{len(list(self.root.glob('capture-*.json')))}.json")
        path.write_text(json.dumps(case), encoding="utf-8")
        return path

    def economics(self, found: dict, capture: Path, registry: Path | None = None, **over) -> tuple[Path, dict]:
        case = self.case(found, capture, **over)
        out = case.with_suffix(".b3")
        return out, B3.run_real(capture, case, registry, out)


@pytest.fixture
def world(tmp_path, monkeypatch) -> World:
    return World(tmp_path.resolve(), monkeypatch)


def stopped(call, *args, **kwargs) -> str:
    with pytest.raises(OPS.STOPS) as caught:
        call(*args, **kwargs)
    return str(caught.value)


# ------------------------------------------------------------------ R001 capture and point-in-time


def test_operational_real_capture_and_pit(world):
    found = market()
    folder = world.capture(found, seams(found, gamma(found), frames=book(found)))
    core, receipt_id = OPS.open_capture(folder)
    assert (core["evidence_origin"], core["evidence_ceiling"], core["corpus_class"]) == ("CONTROLLED_FIXTURE", "TECHNICAL_ONLY", "LOCAL_REAL_PIT")
    assert core["counts"]["raw"] >= 3 and core["counts"]["accepted"] >= 2 and core["native"]["status"] == "STOPPED", core
    assert OPS.verify(folder)["receipt_id"] == receipt_id
    window = OPS.native_window(folder, found["token_ids"][0], BOOK_AT, WINDOW_END)
    assert window.continuity_complete and window.events[0].asks == (("0.6", "40"),)
    out, result = world.economics(found, folder)
    assert result["reasons"] == ["WP170_FIRST_LOOK_NOT_SUPPLIED"] and B3.verify_real(out)["status"] == "VERIFIED"
    assert B3.study_execution(out)["fee"] == "0.072"  # 10 * 0.03 * 0.6 * 0.4, the native venue formula
    before = (folder / OPS.STORE).read_bytes()
    (folder / OPS.STORE).write_bytes(before[:-1] + bytes([before[-1] ^ 1]))
    assert stopped(OPS.open_capture, folder) == "RECEIPT_INVALID"


# ------------------------------------------------------------------ R005 one prospective study


def policy(ids: list) -> dict:
    """A frozen finite discovery policy: the candidate markets and the one implemented selection rule."""
    return {"schema_id": PS.POLICY_SCHEMA, "selection": PS.SELECTION, "universe": sorted(set(ids), key=int)}


def protocol(universe: list | None = None, **over) -> dict:
    """``universe`` defaults to every fixture market id this module uses."""
    found = policy(universe or [market(i)["market_id"] for i in range(1, 300)])
    development = [{"event_group": f"dev-{i}", "market_id": str(100 + i), "decided_at": f"2026-0{1 + 2 * i}-10T00:00:00Z",
                    "known_at": f"2026-0{1 + 2 * i}-20T00:00:00Z", "net_usdc_per_intended_share": "0.1"} for i in range(2)]
    value = {"schema_id": PS.PROTOCOL_SCHEMA, "study_label": "fixture-study", "release": RELEASE, "corpus_class": "LOCAL_REAL_PIT",
             "evidence_origin": "CONTROLLED_FIXTURE", "method": {"method_id": "fixture-method", "method_sha256": METHOD},
             "pipeline_sha256": PIPELINE, "decision_rule": DECISION_RULE, "decision_rule_sha256": PS.digest(DECISION_RULE),
             "discovery_policy": found, "discovery_policy_sha256": PS.digest(found), "event_group_key": "event_id",
             "measure": PS.MEASURE, "window": {"starts_at": "2026-12-10T00:00:00Z", "ends_at": "2027-01-10T00:00:00Z",
                                               "longest_horizon_seconds": 30 * 86400, "grace_seconds": 86400},
             "split": {"development_start": "2026-01-01T00:00:00Z", "selection_start": "2026-02-01T00:00:00Z",
                       "development_end": "2026-04-01T00:00:00Z", "embargo_seconds": 30 * 86400},
             "development": development, "size": {"shares": 10, "min_price": "0.05", "max_price": "0.95"}, "target_mean": "0.15",
             "enrolment_target": 223, "expected_events": 300, "cadence_seconds": 300, "max_capture_failures": 5,
             "fixed_study_cost_usd": "2.23", "cost_model_id": cost_model_id()}
    value.update(over)
    return value


class Study:
    """One journal driven through the product's own steps."""

    def __init__(self, world: World, found: list, **over):
        self.world, self.found, self.dir = world, found, world.root / f"study-{len(list(world.root.glob('study-*')))}"
        world.at(FROZEN_AT)
        self.step("freeze", protocol(**{"universe": [m["market_id"] for m in found], **over}))
        world.at(ENROL)
        self.enrol(found)

    def step(self, name: str, body: object = None, **kwargs) -> dict:
        if body is not None:
            path = self.world.root / "step.json"
            path.write_text(json.dumps(body), encoding="utf-8")
            kwargs["input_path"] = path
        return OPS.study(name, self.dir, **kwargs)

    def enrol(self, found: list, at: str | None = None, **page) -> dict:
        """The selection comes from captured Gamma rows only: one capture per market, taken before the enrolment."""
        captures = [self.world.capture(m, seams(m, gamma(m, **page), at=at or ENROL_SEEN)) for m in found]
        return self.step("enrol", captures=captures)

    def forecast(self, found: dict, **over) -> dict:
        self.world.at(COMMIT)
        return self.step("forecast", {
            "event_group": f"event:9{found['market_id']}", "decision": "TRADE", "reason": None, "p_yes": "0.9", "market_p_yes": "0.59",
            "cutoff": GAMMA_AT, "decided_at": DECIDED, "token_id": found["token_ids"][0], "limit_price": "0.6", "method_sha256": METHOD,
            "source_receipt_id": "fixture:forecast", "cost_usd": "0.01", **over})


def settle_capture(world: World, found: dict, winner: int) -> Path:
    world.at(SETTLED_AT.replace(".000000", ""))
    return world.capture(found, seams(found, gamma(found, winner), at=SETTLED_AT))


def small_study(world: World, count: int = 2, trades: int | None = None, **over) -> Study:
    """A real closed study that is far too small to conclude anything."""
    found = [market(i) for i in range(1, count + 1)]
    study = Study(world, found, **over)
    for one in found[:trades]:
        study.forecast(one)
        study.step("execution", economics=world.economics(one, world.capture(one, seams(one, gamma(one), frames=book(one))))[0])
    world.at("2027-01-10T00:00:00Z")
    study.step("close")
    return study


def test_small_study_is_inconclusive_and_never_proposes(world):
    study = small_study(world, 3)
    settled = [settle_capture(world, m, int(i == 0)) for i, m in enumerate(study.found)]
    world.at("2027-02-09T23:59:59Z")
    assert stopped(study.step, "release", captures=settled) == "STUDY_EVALUATION_NOT_DUE"
    world.at(DUE)
    study.step("release", captures=settled)
    assert stopped(study.step, "evaluate", captures=settled[:2]) == "STUDY_SETTLEMENT_INPUT_CHANGED"
    result = study.step("evaluate", captures=settled)
    assert result["result"] == "INCONCLUSIVE" and not result["proposal"], result
    assert "SCORED_EVENTS_BELOW_REQUIRED" in result["blockers"] and not (study.dir / "proposal.json").exists()
    assert OPS.verify_study(study.dir)["phase"] == "COMPLETE"
    assert stopped(study.step, "evaluate", captures=settled) == "STUDY_ORDER_INVALID"


@pytest.fixture(scope="module")
def passed(tmp_path_factory):
    """One complete 223-event study on the real native path: capture, WP169 window, economics, WP170, settlement, verdict."""
    return completed_study(tmp_path_factory)


_COMPLETED: list = []


def completed_study(tmp_path_factory) -> Study:
    """Built once per test process; every requirement node that needs a finished study reads the same one."""
    if not _COMPLETED:
        with pytest.MonkeyPatch.context() as patch:  # undone also when the study skips half way
            _COMPLETED.append(_complete_study(tmp_path_factory, patch))
    return _COMPLETED[0]


def _complete_study(tmp_path_factory, patch) -> Study:
    world = World(tmp_path_factory.mktemp("passed").resolve(), patch)
    found = [market(i) for i in range(1, 224)]
    study, settled = Study(world, found), []
    for one in found:
        study.forecast(one)
        study.step("execution", economics=world.economics(one, world.capture(one, seams(one, gamma(one), frames=book(one))))[0])
    world.at("2026-12-11T00:00:00Z")
    study.step("close")
    for index, one in enumerate(found):
        settled.append(settle_capture(world, one, int(index % 20 == 0)))
    world.at(DUE)
    study.step("release", captures=settled)
    study.result = study.step("evaluate", captures=settled)
    study.settled = settled
    return study


def test_operational_prospective_qualification(passed, world, tmp_path):
    assert passed.result["result"] == "PASS" and passed.result["blockers"] == [] and not passed.result["proposal"]
    # a measured technical pass: typed forecasts on fixture captures can never become evidence for an edge
    assert passed.result["qualification_blockers"] == ["CONTROLLED_FIXTURE_ORIGIN", "FORECAST_PRODUCER_DECLARED"]
    verified = OPS.verify_study(passed.dir)
    assert (verified["phase"], verified["result"], verified["entries"]) == ("COMPLETE", "PASS", 2 + 223 * 2 + 3)
    receipt = json.loads((passed.dir / "study_receipt.json").read_text())
    found = receipt["evaluation"]
    assert found["counts"] == {"enrolled": 223, "forecast": 223, "traded": 223, "refused": 0, "missing": 0, "unresolved": 0, "scored": 223,
                               "required": 200, "unfilled": 0, "partly_filled": 0, "filled": 223, "fill_unknown": 0}
    assert receipt["enrolment"] == {"universe": 223, "observed": 223, "enrolled": 223, "refused": {}, "not_reached": 0, "undisposed": 0}
    # the same statistic from plain arithmetic: ask 0.60, fee 0.0072 a share, adverse 0.03, cost (0.01 + 0.01) / 10
    wins = 223 - sum(i % 20 == 0 for i in range(223))
    values = [1 - 0.6392] * wins + [-0.6392] * (223 - wins)
    mean = sum(values) / 223
    deviation = math.sqrt(sum((v - mean) ** 2 for v in values) / 222)
    assert float(found["statistic"]) == pytest.approx(mean - 1.6448536269514722 * deviation / math.sqrt(223), abs=1e-9)
    assert found["statistic"] == found["statistic_by_adverse"]["0.03"] and not found["profitability_claim"] and not found["self_accepted"]
    assert not (passed.dir / "proposal.json").exists()
    state, _ = OPS._load_study(passed.dir)
    planned = PS.proposal(state["protocol"], found, "0" * 64, [])  # what nothing blocked would leave for review: still PENDING
    assert planned["status"] == "PENDING" and planned["evidence_ceiling"] == "TECHNICAL_ONLY" and planned["acceptance_sha256"] is None
    from src.live_pilot import edge_qualifier
    assert edge_qualifier.PRODUCTION_METHODS == {}  # a PASS changes nothing by itself
    _enrolment_comes_from_captured_bytes(world)
    _policy_rule_and_terms_are_frozen(world)
    _selection_follows_the_frozen_order(world, tmp_path)
    _decisions_bind_to_their_producer(world)
    _settlements_are_fixed_as_of_due_and_verified_cold(world, tmp_path)


def _enrolment_comes_from_captured_bytes(world) -> None:
    """F1: the event group, Yes token, question, rule and horizon are read from archived Gamma rows; nothing is typed."""
    one, twin, bare, other, shut, far, flipped = (market(i) for i in range(11, 18))
    world.at(FROZEN_AT)
    study = Study.__new__(Study)
    study.world, study.found, study.dir = world, [], world.root / "study-enrol"
    study.step("freeze", protocol(universe=[market(i)["market_id"] for i in range(11, 300)]))
    world.at(ENROL)
    pages = [(one, {}), (twin, {"events": [{"id": "9" + one["market_id"]}]}), (bare, {"events": []}),
             (other, {"outcomes": json.dumps(["Up", "Down"])}), (shut, {"closed": True}), (far, {"endDate": "2027-03-01T00:00:00Z"}),
             (flipped, {"outcomes": json.dumps(["No", "Yes"])})]
    captures = [world.capture(m, seams(m, gamma(m, **page), at=ENROL_SEEN)) for m, page in pages]
    typed = world.root / "typed.json"
    typed.write_text("{}", encoding="utf-8")
    assert stopped(OPS.study, "enrol", study.dir, typed) == "STUDY_INPUT_INVALID"  # an enrolment cannot be typed any more
    later = world.capture(one, seams(one, gamma(one), at=GAMMA_AT))
    assert stopped(study.step, "enrol", captures=[later]) == "STUDY_ENROLMENT_CAPTURE_NOT_COMPLETE"
    study.step("enrol", captures=captures)
    state, entries = OPS._load_study(study.dir)
    assert PS.enrolment(state) == {"universe": 289, "observed": 7, "enrolled": 2, "refused": {
        "EVENT_GROUP_REPEATED": 1, "EVENT_ID_MISSING": 1, "HORIZON_OUTSIDE_PROTOCOL": 1, "MARKET_NOT_OPEN": 1, "NOT_A_YES_NO_MARKET": 1},
        "not_reached": 0, "undisposed": 282}  # the target is not full: every other named market still needs a disposition
    events = {e["market"]["market_id"]: e for e in state["events"].values()}
    assert events[one["market_id"]]["event_group"] == "event:9" + one["market_id"] and events[one["market_id"]]["yes_token_id"] == one["token_ids"][0]
    assert events[flipped["market_id"]]["yes_token_id"] == flipped["token_ids"][1]  # orientation from the archived labels
    body = entries[1]["body"]
    opened = PS.apply(PS.new_state(), "FREEZE", entries[0]["body"], entries[0]["at"])
    swapped = copy.deepcopy(body)
    swapped["events"][0]["yes_token_id"] = swapped["events"][0]["market"]["token_ids"][1]
    assert stopped(PS.apply, opened, "ENROL", swapped, entries[1]["at"]) == "STUDY_SELECTION_MISMATCH"
    dropped = dict(copy.deepcopy(body), refused=body["refused"][1:])
    assert stopped(PS.apply, opened, "ENROL", dropped, entries[1]["at"]) == "STUDY_SELECTION_INCOMPLETE"
    assert OPS.verify_study(study.dir)["status"] == "VERIFIED"


def _research_body(state: dict, producer: dict | None = None, **over) -> dict:
    """A RESEARCH forecast as the cold-verified P2 hand-off commits it: 0.62 against a 0.59 book."""
    p = state["protocol"]
    group, event = next(iter(state["events"].items()))
    found = {"kind": "RESEARCH", "receipt_id": "integratedresearch:sha256:" + "a" * 64, "economics_receipt_id": "b3real:sha256:" + "b" * 64,
             "source_receipt_id": "integratedreview:sha256:" + "c" * 64, "acceptance": PS.INDEPENDENT, "evidence_origin": p["evidence_origin"],
             "pipeline_sha256": p["pipeline_sha256"], "question_sha256": event["question_sha256"], "rule_sha256": event["rule_text_sha256"],
             "terms_sha256": event["rule_sha256"], "decision_rule_sha256": p["decision_rule_sha256"], **(producer or {})}
    return {"event_group": group, "decision": "TRADE", "reason": None, "p_yes": "0.62", "market_p_yes": "0.59", "cutoff": GAMMA_AT,
            "decided_at": DECIDED, "token_id": event["yes_token_id"], "limit_price": "0.6", "method_sha256": METHOD, "cost_usd": "0.01",
            "producer": found, **over}


def _policy_rule_and_terms_are_frozen(world) -> None:
    """F02: the frozen policy names the candidates, the frozen rule makes each decision, and the enrolled terms bind it."""
    # the policy and the rule are frozen bytes: their digests are computed, never copied
    frozen = protocol()
    assert stopped(PS.validate_protocol, dict(frozen, discovery_policy_sha256="9" * 64)) == "PROTOCOL_POLICY_DIGEST_MISMATCH"
    assert stopped(PS.validate_protocol, dict(frozen, decision_rule_sha256="9" * 64)) == "PROTOCOL_DECISION_RULE_DIGEST_MISMATCH"
    for bad in ({"selection": "ANY"}, {"universe": ["5002", "5001"]}, {"universe": ["5001", "5001"]}, {"universe": []}, {"universe": ["x"]}):
        changed = dict(frozen["discovery_policy"], **bad)
        assert stopped(PS.validate_protocol, protocol(discovery_policy=changed, discovery_policy_sha256=PS.digest(changed))) == "PROTOCOL_POLICY_INVALID"
    for bad in ({"rule": "ANY"}, {"min_edge": "0"}, {"tick": "1"}, {"extra": 1}):
        changed = dict(DECISION_RULE, **bad)
        assert stopped(PS.validate_protocol, protocol(decision_rule=changed, decision_rule_sha256=PS.digest(changed))) == "PROTOCOL_DECISION_RULE_INVALID"
    # the rule: Yes, No, too small an edge, no book, or a limit the size rule forbids
    assert PS.decide(frozen, "0.62", "0.59") == {"decision": "TRADE", "reason": None, "side": "YES", "limit_price": "0.6"}
    assert PS.decide(frozen, "0.3", "0.59") == {"decision": "TRADE", "reason": None, "side": "NO", "limit_price": "0.68"}
    assert PS.decide(frozen, "0.6", "0.59")["reason"] == "EDGE_BELOW_RULE" and PS.decide(frozen, "0.61", "0.59")["side"] == "YES"
    assert PS.decide(frozen, "0.629", "0.59")["limit_price"] == "0.6"  # 0.609 rounds down to the tick, never up
    assert PS.decide(frozen, "0.62", None)["reason"] == "BOOK_PRICE_UNKNOWN"
    assert PS.decide(frozen, "0.99", "0.5")["reason"] == "LIMIT_OUTSIDE_PROTOCOL"
    # a capture of a market the policy never named stops the enrolment; an unnamed refusal cannot be typed in either
    one, other = market(41), market(42)
    outside = Study.__new__(Study)
    outside.world, outside.found, outside.dir = world, [one], world.root / "study-outside"
    world.at(FROZEN_AT)
    outside.step("freeze", protocol(universe=[one["market_id"]]))
    world.at(ENROL)
    assert stopped(outside.enrol, [one, other]) == "STUDY_CAPTURE_OUTSIDE_POLICY"
    # a page that states no rule text cannot be matched to research or settlement: refused, and kept in the denominator
    bare = Study.__new__(Study)
    bare.world, bare.found, bare.dir = world, [market(43)], world.root / "study-no-rule"
    world.at(FROZEN_AT)
    bare.step("freeze", protocol(universe=[market(43)["market_id"]]))
    world.at(ENROL)
    bare.enrol([market(43)], description="")
    assert PS.enrolment(OPS._load_study(bare.dir)[0])["refused"] == {"RULE_TEXT_MISSING": 1}
    # a named market nobody disposed of blocks qualification until the target is full
    study = Study(world, [one], universe=[one["market_id"], other["market_id"]])
    state, entries = OPS._load_study(study.dir)
    assert PS.enrolment(state)["undisposed"] == 1 and "SELECTION_UNIVERSE_NOT_DISPOSED" in PS.qualification(state)
    opened = PS.apply(PS.new_state(), "FREEZE", entries[0]["body"], entries[0]["at"])
    stranger = copy.deepcopy(entries[1]["body"])
    stranger["refused"] = [{"capture_receipt_id": "f" * 64, "market_id": "4999", "reason": "MARKET_NOT_OPEN"}]
    assert stopped(PS.apply, opened, "ENROL", stranger, entries[1]["at"]) == "STUDY_CAPTURE_OUTSIDE_POLICY"
    narrow = dict(entries[0]["body"]["protocol"], discovery_policy=policy([other["market_id"]]))
    narrow["discovery_policy_sha256"] = PS.digest(narrow["discovery_policy"])
    narrowed = PS.apply(PS.new_state(), "FREEZE", {"protocol": narrow}, entries[0]["at"])
    claimed = dict(entries[1]["body"], discovery_policy_sha256=narrow["discovery_policy_sha256"])
    assert stopped(PS.apply, narrowed, "ENROL", claimed, entries[1]["at"]) == "STUDY_CAPTURE_OUTSIDE_POLICY"  # an enrolled market
    full = dict(state, protocol=dict(state["protocol"], enrolment_target=1))
    assert (PS.enrolment(full)["not_reached"], PS.enrolment(full)["undisposed"]) == (1, 0) and "SELECTION_UNIVERSE_NOT_DISPOSED" not in PS.qualification(full)
    # a research decision is the rule's, about the enrolled terms
    event = next(iter(state["events"].values()))
    assert event["rule_text_sha256"] == hashlib.sha256(gamma(one)["description"].encode()).hexdigest()
    assert PS.apply(state, "FORECAST", _research_body(state), COMMIT)["events"]
    no_token = one["token_ids"][1]
    for producer, over, code in (({"rule_sha256": "e" * 64}, {}, "STUDY_RULE_MISMATCH"), ({"terms_sha256": "e" * 64}, {}, "STUDY_RULE_MISMATCH"),
                                 ({"decision_rule_sha256": "9" * 64}, {}, "STUDY_DECISION_RULE_MISMATCH"),
                                 ({}, {"token_id": no_token}, "STUDY_DECISION_RULE_MISMATCH"),
                                 ({}, {"limit_price": "0.59"}, "STUDY_DECISION_RULE_MISMATCH"),
                                 ({}, {"p_yes": "0.6"}, "STUDY_DECISION_RULE_MISMATCH"),  # the rule refuses this edge
                                 ({}, {"decision": "REFUSED", "reason": "NO_EDGE", "token_id": None, "limit_price": None}, "STUDY_DECISION_RULE_MISMATCH")):
        assert stopped(PS.apply, state, "FORECAST", _research_body(state, producer, **over), COMMIT) == code, (producer, over)
    refused = _research_body(state, p_yes="0.6", decision="REFUSED", reason="EDGE_BELOW_RULE", token_id=None, limit_price=None)
    assert next(iter(PS.apply(state, "FORECAST", refused, COMMIT)["events"].values()))["forecast"]["decision"] == "REFUSED"
    sold = PS.apply(state, "FORECAST", _research_body(state, p_yes="0.3", token_id=no_token, limit_price="0.68"), COMMIT)  # the No side
    assert next(iter(sold["events"].values()))["forecast"]["token_id"] == no_token
    # settlement under other terms, or under terms nobody stated, leaves the market unresolved
    world.at(SETTLED_AT.replace(".000000", ""))
    for page, reason in (({"description": "Resolves Yes under amended terms."}, "SETTLEMENT_RULE_CHANGED"),
                         ({"question": "Will another event happen?"}, "SETTLEMENT_RULE_CHANGED"), ({"description": ""}, "SETTLEMENT_RULE_UNPROVEN")):
        folder = world.capture(one, seams(one, gamma(one, 0, **page), at=SETTLED_AT))
        core, receipt_id = OPS.open_capture(folder)
        outcome = next(iter(OPS._settlements(state, {receipt_id: (folder, core)}).values()))
        assert (outcome["status"], outcome["reason"]) == ("UNRESOLVED", reason), page
    folder = world.capture(one, seams(one, gamma(one, 0), at=SETTLED_AT))
    core, receipt_id = OPS.open_capture(folder)
    assert next(iter(OPS._settlements(state, {receipt_id: (folder, core)}).values()))["status"] == "SETTLED"


def _selection_follows_the_frozen_order(world, tmp_path) -> None:
    """F03: lowest market id first holds across the whole journal: each batch disposes of the next undisposed markets."""
    order = "STUDY_SELECTION_OUT_OF_ORDER"
    first, twin, last = (market(i) for i in (61, 62, 63))

    def opened() -> Study:
        study = Study.__new__(Study)
        study.world, study.found, study.dir = world, [], world.root / f"study-{len(list(world.root.glob('study-*')))}"
        world.at(FROZEN_AT)
        study.step("freeze", protocol(universe=[first["market_id"], twin["market_id"], last["market_id"]]))
        world.at(ENROL)
        return study
    for batches, failure in (([[twin, last]], False), ([[twin]], False), ([[first], [last]], False), ([[first], [first]], False),
                             ([[first, first]], False),
                             ([[first], [last]], True)):
        study = opened()
        for batch in batches[:-1]:
            study.enrol(batch)
        if failure:  # a reason code names no market: it cannot stand in for the skipped one
            study.step("capture-failure", {"reason_code": "NETWORK_TIMEOUT"})
        assert stopped(study.enrol, batches[-1]) == order, (batches, failure)
    # in order, batch by batch: the later market of the same event group is refused, the denominator stays unique
    study = opened()
    study.enrol([first], events=[{"id": "7"}])
    after_first, _ = OPS._load_study(study.dir)
    full = dict(after_first, protocol=dict(after_first["protocol"], enrolment_target=1))
    assert (PS.enrolment(full)["not_reached"], PS.enrolment(full)["undisposed"]) == (2, 0)  # only the unvisited suffix
    study.enrol([twin], events=[{"id": "7"}])
    study.enrol([last])
    state, entries = OPS._load_study(study.dir)
    assert PS.enrolment(state) == {"universe": 3, "observed": 3, "enrolled": 2, "refused": {"EVENT_GROUP_REPEATED": 1},
                                   "not_reached": 0, "undisposed": 0}
    assert {e["market"]["market_id"] for e in state["events"].values()} == {first["market_id"], last["market_id"]}
    assert OPS.verify_study(study.dir)["status"] == "VERIFIED"
    # cold: the same batches resealed in another order are refused on replay
    moved = tmp_path / "reordered"
    shutil.copytree(study.dir, moved)
    files = [moved / "journal" / f"{n:05d}.json" for n in range(len(entries))]
    swapped = [entries[0], entries[2], entries[1], *entries[3:]]
    previous = None
    for index, entry in enumerate(swapped):
        entry = dict(entry, sequence=index, previous=previous)
        files[index].write_bytes(SG.canonical_bytes(entry))
        previous = PS.digest(entry)
    assert stopped(OPS.verify_study, moved) == order


def _decisions_bind_to_their_producer(world) -> None:
    """F1: a typed forecast is DECLARED; an execution must be the producer's own receipt with the book's own baseline."""
    found = market(21)
    study = Study(world, [found])
    group = f"event:9{found['market_id']}"
    folder = world.capture(found, seams(found, gamma(found), frames=book(found)))
    priced, _ = world.economics(found, folder)
    stranger, _ = world.economics(found, folder, forecast={"source_receipt_id": "other:forecast"})
    swapped = world.root / "swapped"
    shutil.copytree(priced, swapped)
    shutil.rmtree(swapped / "inputs" / "capture")
    shutil.copytree(world.capture(found, seams(found, gamma(found), frames=book(found, ask="0.61"))), swapped / "inputs" / "capture")
    assert stopped(study.step, "execution", economics=swapped) in ("CAPTURE_NOT_THE_NAMED_ONE", "REAL_RECEIPT_INVALID")
    assert stopped(study.forecast, found, producer={"kind": "RESEARCH"}) == "STUDY_INPUT_INVALID"
    assert stopped(study.step, "forecast", research=priced) == "STUDY_PRODUCER_UNVERIFIED"  # not a research receipt
    study.forecast(found, source_receipt_id="b" * 64, p_yes="0.99")  # Side27: any source and any probability are only DECLARED
    state, entries = OPS._load_study(study.dir)
    assert state["events"][group]["forecast"]["producer"] == {"kind": "DECLARED", "source_receipt_id": "b" * 64}
    assert PS.qualification(state) == ["CONTROLLED_FIXTURE_ORIGIN", "FORECAST_PRODUCER_DECLARED"]
    assert stopped(study.step, "execution", economics=priced) == "STUDY_EXECUTION_MISMATCH"  # 0.99 was never priced
    other = Study(world, [market(22)])
    other.forecast(market(22))
    receipt, _ = world.economics(market(22), world.capture(market(22), seams(market(22), gamma(market(22)), frames=book(market(22)))),
                                 forecast={"source_receipt_id": "other:forecast"})
    assert stopped(other.step, "execution", economics=receipt) == "STUDY_EXECUTION_NOT_THE_PRODUCERS"  # equal numbers, other producer
    assert stopped(study.step, "execution", economics=stranger) == "STUDY_EXECUTION_MISMATCH"
    third = Study(world, [market(23)])
    third.forecast(market(23), market_p_yes="0.70")  # a baseline the decision-time book (0.58 / 0.60) never showed
    book_priced, result = world.economics(market(23), world.capture(market(23), seams(market(23), gamma(market(23)), frames=book(market(23)))),
                                          forecast={"market_p_yes": "0.70"})
    assert "MARKET_BASELINE_NOT_THE_BOOK" in result["reasons"] and B3.study_execution(book_priced)["market_p_yes"] == "0.59"
    assert stopped(third.step, "execution", economics=book_priced) == "STUDY_EXECUTION_MISMATCH"
    forecast = dict(state["events"][group]["forecast"])
    waiting = {**state["events"][group], "forecast": dict(forecast, p_yes="0.9", producer={"kind": "DECLARED", "source_receipt_id": "fixture:forecast"})}
    executed = B3.study_execution(priced)
    assert stopped(PS._execution, state["protocol"], waiting, dict(executed, outcome_label="No"), None) == "STUDY_ORIENTATION_MISMATCH"
    fresh = Study(world, [market(24)])
    body = dict(entries[-1]["body"], event_group=f"event:9{market(24)['market_id']}", producer={"kind": "HUNTER", "receipt_id": "x"})
    assert stopped(PS.apply, OPS._load_study(fresh.dir)[0], "FORECAST", body, COMMIT) == "STUDY_PRODUCER_INVALID"  # HUNTER has its own closed keys


def _settlements_are_fixed_as_of_due_and_verified_cold(world, tmp_path) -> None:
    """F2: only labels received by the due time count, and verify derives every entry again from the study's own copies."""
    early, late = market(31), market(32)
    study = Study(world, [early, late])
    for one in (early, late):
        study.forecast(one)
        study.step("execution", economics=world.economics(one, world.capture(one, seams(one, gamma(one), frames=book(one))))[0])
    world.at("2027-01-10T00:00:00Z")
    study.step("close")
    in_time = settle_capture(world, early, 0)
    world.at("2027-02-12T00:00:00Z")  # resolved on 12 December, but this host first received it after the due time
    after_due = world.capture(late, seams(late, gamma(late, 0), at="2027-02-12T00:00:00.000000Z"))
    world.at("2027-02-13T00:00:00Z")
    study.step("release", captures=[in_time, after_due])
    result = study.step("evaluate")  # no capture argument: the released copies are the only input
    state, entries = OPS._load_study(study.dir)
    outcomes = state["result"]["settlements"]
    assert outcomes[f"event:9{early['market_id']}"]["status"] == "SETTLED" and outcomes[f"event:9{early['market_id']}"]["raw_occurrence_ids"]
    assert (outcomes[f"event:9{late['market_id']}"]["status"], outcomes[f"event:9{late['market_id']}"]["reason"]) == (
        "UNRESOLVED", "SETTLEMENT_RECEIVED_AFTER_DUE")
    assert state["result"]["evaluation"]["counts"]["unresolved"] == 1 and result["result"] == "INCONCLUSIVE"
    assert stopped(study.step, "evaluate") == "STUDY_ORDER_INVALID"  # one evaluation
    moved = tmp_path / "moved" / "study"
    shutil.copytree(study.dir, moved)
    shutil.rmtree(in_time)
    shutil.rmtree(after_due)
    assert OPS.verify_study(moved)["status"] == "VERIFIED"  # portable: only the study's own relative copies are read

    def broken(change) -> str:
        target = tmp_path / f"case-{len(list(tmp_path.glob('case-*')))}"
        shutil.copytree(moved, target)
        change(target)
        return stopped(OPS.verify_study, target)
    held = sorted((moved / "evidence" / "settlement").iterdir())
    assert broken(lambda t: shutil.rmtree(t / "evidence" / "enrolment" / sorted(p.name for p in (moved / "evidence" / "enrolment").iterdir())[0])) \
        == "STUDY_EVIDENCE_EXTRA_OR_MISSING"
    assert broken(lambda t: shutil.copytree(t / "evidence" / "settlement" / held[0].name, t / "evidence" / "settlement" / ("f" * 64))) \
        == "STUDY_EVIDENCE_EXTRA_OR_MISSING"

    def flip(target: Path) -> None:
        store = target / "evidence" / "settlement" / held[0].name / OPS.STORE
        raw = store.read_bytes()
        store.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    assert broken(flip) in ("RECEIPT_CORE_MISMATCH", "CAPTURE_STORE_INVALID", "RECEIPT_INVALID")

    def reseal(target: Path) -> None:
        """Everything a forger can rewrite: the outcome, the evaluation, the journal entry and the receipt."""
        entry = json.loads((target / "journal" / f"{len(entries) - 1:05d}.json").read_text())
        changed = copy.deepcopy(entry["body"]["settlements"])
        changed[f"event:9{late['market_id']}"] = dict(changed[f"event:9{early['market_id']}"], winning_token_id=late["token_ids"][0],
                                                       captures=changed[f"event:9{late['market_id']}"]["captures"])
        rows = PS.study_events(OPS._load_study(target)[0], changed)
        entry["body"] = dict(entry["body"], settlements=changed, evaluation=PS.evaluate(state["protocol"], rows, state["failures"]))
        (target / "journal" / f"{len(entries) - 1:05d}.json").write_bytes(SG.canonical_bytes(entry))
        again, _ = OPS._load_study(target)
        final, _ = OPS._study_receipt(again, PS.digest(entry))
        (target / "study_receipt.json").write_bytes(SG.canonical_bytes(final))
    assert broken(reseal) == "STUDY_EVIDENCE_MISMATCH"


# ------------------------------------------------------------------ capture approval: each refusal before any transport call


def forbidden(calls: list) -> dict:
    def called(*args, **kwargs):
        calls.append(1)
        raise AssertionError("transport used")
    return dict.fromkeys(("data_transport", "rpc_transport", "websocket_runner"), called)


OTHER_HOSTS = [*PS.HOSTS[:-1], "example.org"]
APPROVAL_CASES = {
    "early record": ({}, {"valid_from": "2027-01-01T00:00:00Z"}, "CAPTURE_WINDOW_NOT_OPEN"),
    "expired record": ({}, {"valid_until": "2026-12-05T00:00:00Z"}, "CAPTURE_WINDOW_CLOSED"),
    "plan not started": ({"starts_at": "2027-01-01T00:00:00Z"}, {}, "CAPTURE_WINDOW_NOT_OPEN"),
    "plan ended": ({"ends_at": "2026-12-05T00:00:00Z"}, {}, "CAPTURE_WINDOW_CLOSED"),
    "foreign plan": ({}, {"plan_sha256": "9" * 64}, "CAPTURE_APPROVAL_MISMATCH"),
    "foreign rights": ({}, {"rights_sha256": "9" * 64}, "CAPTURE_APPROVAL_MISMATCH"),
    "foreign market": ({}, {"markets": [market(9)]}, "CAPTURE_APPROVAL_MISMATCH"),
    "foreign release in record": ({}, {"release": "b" * 40}, "CAPTURE_APPROVAL_MISMATCH"),
    "release not checked out": ({"release": "b" * 40}, {}, "CAPTURE_RELEASE_MISMATCH"),
    "host not contacted": ({"hosts": OTHER_HOSTS}, {}, "CAPTURE_HOSTS_MISMATCH"),
    "host missing": ({"hosts": list(PS.HOSTS[:-1])}, {}, "CAPTURE_HOSTS_MISMATCH"),
    "two markets": ({"markets": [market(1), market(2)]}, {}, "CAPTURE_PLAN_INVALID"),
    "wrong operation": ({}, {"operation": "LIVE"}, "CAPTURE_APPROVAL_INVALID"),
    "two attempts": ({}, {"attempts": 2}, "CAPTURE_APPROVAL_INVALID"),
    "true attempt": ({}, {"attempts": True}, "CAPTURE_APPROVAL_INVALID"),
    "paid source": ({}, {"cost_ceiling_usd": 1}, "CAPTURE_PAID_SOURCE_REFUSED"),
    "extra key": ({}, {"note": "x"}, "CAPTURE_APPROVAL_INVALID"),
    "no approver": ({}, {"approver": " "}, "CAPTURE_APPROVAL_INVALID"),
    "relative state root": ({}, {"state_root": "state"}, "CAPTURE_STATE_ROOT_INVALID"),
    "small budget": ({}, {"budget": {"budget_id": "fixture", "total_requests": 59, "total_bytes": 1 << 40, "total_seconds": 10**6}},
                     "CAPTURE_BUDGET_EXHAUSTED"),
    "no rights": ({"rights": {"statement": "", "source": "x"}}, {}, "CAPTURE_RIGHTS_MISSING"),
}


@pytest.mark.parametrize("name", APPROVAL_CASES)
def test_capture_refuses_before_any_transport_call(world, name):
    plan_over, record_over, code = APPROVAL_CASES[name]
    calls: list = []
    files = world.files(market(), plan_over, record_over)
    assert stopped(world.capture, market(), forbidden(calls), files) == code
    assert not calls and not (world.root / f"capture-{world.runs}").exists() and not list((world.root / "state").glob("attempt-*"))


@pytest.mark.parametrize("key", list(PS.CEILINGS))
@pytest.mark.parametrize("value", [0, -1, True, "5", None, 1.5, 10**12])
def test_every_ceiling_is_a_positive_bounded_integer(world, key, value):
    calls: list = []
    ceilings = {"requests": 60, "bytes": 1 << 24, "rows": 1000, "reconnects": 2, "retries": 1, "runtime_seconds": 30, key: value}
    budget = {"budget_id": "fixture", "total_requests": 10**13, "total_bytes": 1 << 60, "total_seconds": 10**13}
    files = world.files(market(), {"ceilings": ceilings}, {"budget": budget})
    expected = "CAPTURE_CEILING_ABOVE_NATIVE" if value == 10**12 else "CAPTURE_CEILING_INVALID"
    assert stopped(world.capture, market(), forbidden(calls), files) == expected and not calls


def test_capture_needs_a_terminal_the_flag_and_the_exact_digest(world, monkeypatch):
    calls: list = []
    files = world.files(market())
    for typed in ("0" * 64, "yes", hashlib.sha256(files[0].read_bytes()).hexdigest()):
        assert stopped(world.capture, market(), forbidden(calls), files, typed=typed) == "CAPTURE_DIGEST_MISMATCH"
    assert stopped(world.capture, market(), forbidden(calls), files, allow=False) == "NETWORK_NOT_ALLOWED"
    digest = hashlib.sha256(files[1].read_bytes()).hexdigest()
    monkeypatch.setattr(sys, "stdin", io.StringIO(digest + "\n"))  # piped input is not a person at a terminal
    assert stopped(OPS.capture, *files, world.root / "piped", True, forbidden(calls)) == "OPERATOR_TERMINAL_REQUIRED"
    assert not calls and not list((world.root / "state").glob("attempt-*"))


def test_approval_record_and_state_must_be_kept_apart(world):
    calls: list = []
    plan, record = world.files(market())
    beside = plan.parent / "record.json"
    beside.write_bytes(record.read_bytes())
    assert stopped(world.capture, market(), forbidden(calls), (plan, beside)) == "CAPTURE_APPROVAL_NOT_SEPARATE"
    for root in (world.root / "plans", world.root / "approvals", OPS.REPO_ROOT, world.root / "missing"):
        files = world.files(market(), None, {"state_root": str(root)})
        assert stopped(world.capture, market(), forbidden(calls), files) == "CAPTURE_STATE_ROOT_INVALID"
    link = world.root / "approvals" / "link.json"
    link.symlink_to(record)
    assert stopped(world.capture, market(), forbidden(calls), (plan, link)) == "CAPTURE_INPUT_INVALID"
    assert not calls


def test_one_attempt_survives_crash_and_cannot_be_repeated(world):
    def crash(*_):
        raise KeyboardInterrupt
    files = world.files(market())
    with pytest.raises(KeyboardInterrupt):
        world.capture(market(), {**seams(market(), gamma(market())), "data_transport": crash}, files)
    assert len(list((world.root / "state").glob("attempt-*"))) == 1  # reserved in full although nothing was received
    assert stopped(OPS.verify, world.root / f"capture-{world.runs}") == "RUN_NOT_SEALED"
    calls: list = []
    renewed = json.loads(files[1].read_text())
    renewed["record_id"] = "second-record-same-plan"
    files[1].write_text(json.dumps(renewed))
    world.runs += 1
    assert stopped(world.capture, market(), forbidden(calls), files) == "CAPTURE_ATTEMPT_CONSUMED" and not calls


def test_budget_is_cumulative_exclusive_and_never_reset(world):
    budget = {"budget_id": "small", "total_requests": 120, "total_bytes": 1 << 30, "total_seconds": 600}
    for _ in range(2):
        world.capture(market(), seams(market(), gamma(market())), world.files(market(), None, {"budget": budget}))
    calls: list = []
    assert stopped(world.capture, market(), forbidden(calls), world.files(market(), None, {"budget": budget})) == "CAPTURE_BUDGET_EXHAUSTED"
    larger = world.files(market(), None, {"budget": {**budget, "total_requests": 10**6}})
    assert stopped(world.capture, market(), forbidden(calls), larger) == "CAPTURE_BUDGET_MISMATCH"
    import fcntl
    with open(world.root / "state" / "attempts.lock", "ab") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert stopped(world.capture, market(), forbidden(calls), world.files(market())) == "CAPTURE_LEDGER_BUSY"
    next((world.root / "state").glob("attempt-*")).write_text("{}")
    assert stopped(world.capture, market(), forbidden(calls), world.files(market())) == "CAPTURE_LEDGER_INVALID" and not calls


def test_injected_transport_is_always_a_fixture_and_a_forged_origin_refuses(world):
    folder = world.capture(market(), seams(market(), gamma(market()), frames=book(market())))
    receipt = json.loads((folder / "receipt.json").read_text())
    assert receipt["core"]["evidence_origin"] == "CONTROLLED_FIXTURE"
    receipt["core"]["evidence_origin"] = "RECORDED_CAPTURE"
    (folder / "receipt.json").write_bytes(OPS.SG.canonical_bytes(receipt))
    assert stopped(OPS.open_capture, folder) == "RECEIPT_INVALID"


def test_changed_tree_is_not_the_named_release(world, monkeypatch, tmp_path):
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=repo, check=True,
                              capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    (repo / "a").write_text("1")
    git("add", "a")
    git("commit", "-qm", "one")
    monkeypatch.undo()
    monkeypatch.setattr(OPS, "REPO_ROOT", repo)
    assert OPS._release() == git("rev-parse", "HEAD")
    (repo / "a").write_text("2")
    assert stopped(OPS._release) == "RELEASE_TREE_CHANGED"


# ------------------------------------------------------------------ settlement from archived raw bytes


def rows(*pages, at: str = SETTLED_AT, kind: str = "GAMMA") -> list:
    return [{"occurrence_id": f"o{i}", "source_kind": kind, "received_at": at, "body": page if type(page) is bytes else json.dumps(page).encode()}
            for i, page in enumerate(pages)]


def test_settlement_reads_both_archived_sources(world):
    found = market()
    world.at("2026-12-12T01:00:00Z")
    folder = world.capture(found, seams(found, gamma(found, 1), at=SETTLED_AT, frames=(resolved_frame(found, 1),)))
    label = OPS.settlement({"capture": folder}, found, COMMIT)
    assert label["status"] == "SETTLED" and label["winning_token_id"] == found["token_ids"][1] and len(label["raw_occurrence_ids"]) == 2
    assert label["resolved_at"] == "2026-12-12T00:00:00.000000Z" and label["received_at"] == SETTLED_AT
    assert OPS.settlement({"capture": folder}, market(2), COMMIT)["reason"] == "SETTLEMENT_NOT_OBSERVED"
    assert label["captures"] == ["capture"]
    late = OPS.settlement({"capture": folder}, found, COMMIT, PS.when("2026-12-12T00:30:00Z"))  # due before it arrived
    assert (late["status"], late["reason"]) == ("UNRESOLVED", "SETTLEMENT_RECEIVED_AFTER_DUE")


FOUND = market()
SETTLEMENT_CASES = {
    "conflict": (rows(gamma(FOUND, 0), gamma(FOUND, 1)), COMMIT, "SETTLEMENT_CONFLICT"),
    "still open": (rows(gamma(FOUND)), COMMIT, "SETTLEMENT_NOT_OBSERVED"),
    "closed not resolved": (rows(gamma(FOUND, 0, umaResolutionStatus="proposed")), COMMIT, "SETTLEMENT_NOT_OBSERVED"),
    "half payout": (rows(gamma(FOUND, 0, outcomePrices=json.dumps(["0.5", "0.5"]))), COMMIT, "SETTLEMENT_PAYOUT_NOT_FULL"),
    "missing payout": (rows(gamma(FOUND, 0, outcomePrices=None)), COMMIT, "SETTLEMENT_BYTES_INVALID"),
    "two winners": (rows(gamma(FOUND, 0, outcomePrices=json.dumps(["1", "1"]))), COMMIT, "SETTLEMENT_PAYOUT_NOT_FULL"),
    "foreign tokens": (rows(gamma(FOUND, 0, clobTokenIds=json.dumps(["1", "2"]))), COMMIT, "SETTLEMENT_ASSET_UNKNOWN"),
    "foreign condition": (rows(gamma(market(2), 0)), COMMIT, "SETTLEMENT_NOT_OBSERVED"),
    "outcome before commitment": (rows(gamma(FOUND, 0)), "2026-12-12T00:00:00Z", "SETTLEMENT_NOT_AFTER_COMMITMENT"),
    "resolved after it was received": (rows(gamma(FOUND, 0), at="2026-12-11T00:00:00.000000Z"), COMMIT, "SETTLEMENT_CLOCK_INCONSISTENT"),
    "no time": (rows(gamma(FOUND, 0, closedTime=None)), COMMIT, "SETTLEMENT_TIME_MISSING"),
    "duplicate key": (rows(b'{"id": 1, "id": 2}'), COMMIT, "SETTLEMENT_BYTES_INVALID"),
    "unknown winner": (rows(resolved_frame(FOUND, 0, winning_asset_id="5")[1], kind="WS"), COMMIT, "SETTLEMENT_ASSET_UNKNOWN"),
    "unknown assets": (rows(resolved_frame(FOUND, 0, assets_ids=["5", "6"])[1], kind="WS"), COMMIT, "SETTLEMENT_ASSET_UNKNOWN"),
    "sources disagree": (rows(gamma(FOUND, 0)) + rows(resolved_frame(FOUND, 1)[1], kind="WS"), COMMIT, "SETTLEMENT_CONFLICT"),
}


@pytest.mark.parametrize("name", SETTLEMENT_CASES)
def test_doubtful_settlement_stays_unresolved(name):
    found, committed, reason = SETTLEMENT_CASES[name]
    label = PS.settle(FOUND, found, committed)
    assert (label["status"], label["reason"], label["winning_token_id"]) == ("UNRESOLVED", reason, None)


# ------------------------------------------------------------------ study arithmetic


def event(index: int = 0, **over) -> dict:
    """The contract's worked example: Q 10, limit 0.60, fee 0.12, win."""
    row = {"event_group": f"e{index}", "decision": "TRADE", "p_yes": "0.9", "market_p_yes": "0.5", "yes": 1, "payout_per_share": 1,
           "cost_usd": "0.05", "filled": "10", "principal": "6", "fee": "0.12", "depth_for_size": True}
    row.update(over)
    return row


LOST = {"yes": 0, "payout_per_share": 0}
REFUSED = {"decision": "REFUSED", "payout_per_share": None, "filled": None, "principal": None, "fee": None, "depth_for_size": None}


@pytest.mark.parametrize("over, expected", [
    ({}, "0.373"),
    ({**LOST, "filled": "4", "principal": "2.4", "fee": "0.048"}, "-0.2538"),
    (REFUSED, "-0.005"),
    ({"filled": "0", "principal": "0", "fee": "0"}, "-0.005"),
    ({"yes": None, "payout_per_share": None}, "-0.627"),
])
def test_contract_worked_examples(over, expected):
    assert PS.event_return(event(**over), 10, Decimal("0.01"), Decimal("0.05")) == Decimal(expected)


def test_sample_size_rule():
    assert PS.required_events(Decimal("0.089"), Decimal("0.45")) == 201 and PS.required_events(Decimal("0.5"), Decimal("0.45")) == 200
    assert 3125 <= PS.required_events(Decimal("0.03"), Decimal("0.45")) <= 3135
    few = protocol()
    assert PS.development_deviation(few) == PS.DEFAULT_SD
    many = [dict(few["development"][0], net_usdc_per_intended_share=v) for v in ["0", "0.2"] * 15]
    assert PS.development_deviation({"development": many[:29]}) == PS.DEFAULT_SD
    assert PS.development_deviation({"development": many}) == pytest.approx(Decimal("0.1017"), abs=Decimal("0.0001"))


def cohort(total: int = 223, lost: int = 11, **over) -> list:
    return [event(i, **{**(LOST if i < lost else {}), **over}) for i in range(total)]


def verdict(found: list, failures: int = 0, **over) -> dict:
    return PS.evaluate(protocol(fixed_study_cost_usd="0", **over), found, failures)


def test_verdicts_list_every_blocker():
    assert verdict(cohort())["status"] == "PASS"
    short = verdict(cohort(199))
    assert short["status"] == "INCONCLUSIVE" and short["blockers"] == ["SCORED_EVENTS_BELOW_REQUIRED"] and verdict(cohort(200))["status"] == "PASS"
    assert verdict(cohort(29))["counts"]["scored"] == 29 and verdict(cohort(29))["status"] == "INCONCLUSIVE"
    found = cohort(230)
    for row in found[-24:]:
        row.update(yes=None, payout_per_share=None)  # 206 of 230 scored is 89.6 percent
    assert verdict(found)["blockers"] == ["SCORED_COVERAGE_BELOW_90_PERCENT"]
    assert verdict(cohort(cost_usd=None))["blockers"] == ["COST_UNKNOWN"]
    assert PS.evaluate(protocol(fixed_study_cost_usd=None), cohort())["blockers"] == ["COST_UNKNOWN"]
    assert verdict(cohort(fee=None))["blockers"] == ["FILL_OR_FEE_UNKNOWN"]
    assert verdict(cohort(lost=0))["blockers"] == ["ZERO_VARIANCE"]
    assert verdict(cohort(), 5)["blockers"] == ["CAPTURE_FAILURES"]
    assert verdict(cohort(lost=100))["blockers"] == ["STATISTIC_BELOW_HURDLE", "MODEL_BRIER_WORSE_THAN_MARKET"]
    assert verdict(cohort(market_p_yes="0.95"))["blockers"] == ["MODEL_BRIER_WORSE_THAN_MARKET"]
    thin = cohort()
    for row in thin[:23]:
        row["depth_for_size"] = False
    assert verdict(thin)["blockers"] == ["DEPTH_FOR_SIZE_BELOW_90_PERCENT"]
    missing = cohort()
    missing[0].update(REFUSED, decision="MISSING")
    assert verdict(missing)["blockers"] == ["DECISION_MISSING"]
    assert stopped(verdict, [event(1), event(1)]) == "STUDY_EVENT_REPEATED"


def test_lower_bound_just_under_the_hurdle_does_not_pass():
    """Move one known cost until the rounded statistic is one unit under 0.01."""
    base = Decimal(verdict(cohort())["statistic"])
    extra = (base - PS.HURDLE) * 10  # usdc per event for ten shares
    assert verdict(cohort(cost_usd=format(Decimal("0.05") + extra, "f")))["status"] == "PASS"
    under = verdict(cohort(cost_usd=format(Decimal("0.05") + extra + Decimal("1e-11"), "f")))
    assert under["status"] == "NOT_QUALIFIED" and Decimal(under["statistic"]) < PS.HURDLE


def test_refusals_unresolved_fills_and_the_worse_adverse_case_count():
    full = verdict(cohort())
    assert full["statistic"] == full["statistic_by_adverse"]["0.03"] < full["statistic_by_adverse"]["0.01"]
    diluted = cohort()
    for row in diluted[100:]:
        row.update(REFUSED)
    assert Decimal(verdict(diluted)["statistic"]) < Decimal(full["statistic"])
    unresolved = cohort()
    for row in unresolved[200:210]:
        row.update(yes=None, payout_per_share=None)
    assert Decimal(verdict(unresolved)["statistic"]) < Decimal(full["statistic"]) and verdict(unresolved)["counts"]["unresolved"] == 10


def test_smallest_size_still_passes_and_the_next_one_does_not():
    found = verdict(cohort(cost_usd="1"))
    size = int(found["smallest_passing_shares"])
    assert 1 < size <= 10

    def at(shares):
        shift = [Decimal(1) / shares - Decimal(1) / 10] * 223
        values = [PS.event_return(r, 10, Decimal("0.03"), Decimal(1)) - x for r, x in zip(cohort(cost_usd="1"), shift)]
        return PS._statistic(values)
    assert at(size) >= PS.HURDLE > at(size - 1)


def test_money_figures_are_reported_but_cannot_pass():
    figures = verdict(cohort(lost=0)[:200])["reported_only"]
    assert figures["fill_rate"] == "1.000000000000" and Decimal(figures["total_net_usdc"]) == 200 * Decimal("3.73")
    assert figures["return_on_principal"] == PS.text(Decimal("3.73") / 6)


# ------------------------------------------------------------------ protocol and journal refusals


@pytest.mark.parametrize("over, code", [
    ({"target_mean": "0.01"}, "PROTOCOL_POWER_INVALID"), ({"enrolment_target": 222}, "PROTOCOL_POWER_INVALID"),
    ({"expected_events": 222}, "PROTOCOL_POWER_INVALID"), ({"target_mean": "0.03"}, "PROTOCOL_POWER_INVALID"),
    ({"size": {"shares": 9, "min_price": "0.05", "max_price": "0.95"}}, "PROTOCOL_SIZE_INVALID"),
    ({"size": {"shares": 200, "min_price": "0.05", "max_price": "0.95"}}, "PROTOCOL_SIZE_INVALID"),
    ({"cadence_seconds": 301}, "PROTOCOL_STOP_INVALID"), ({"max_capture_failures": 6}, "PROTOCOL_STOP_INVALID"),
    ({"corpus_class": "SYNTHETIC"}, "PROTOCOL_FIELDS_INVALID"), ({"evidence_origin": "REAL"}, "PROTOCOL_FIELDS_INVALID"),
    ({"measure": "roi"}, "PROTOCOL_FIELDS_INVALID"), ({"cost_model_id": None}, "PROTOCOL_FIELDS_INVALID"),
    ({"development": protocol()["development"][:1]}, "PROTOCOL_DEVELOPMENT_INVALID"),
    ({"split": {**protocol()["split"], "embargo_seconds": 6 * 86400}}, "PROTOCOL_EMBARGO_INVALID"),
    ({"split": {**protocol()["split"], "development_end": "2026-12-01T00:00:00Z"}}, "PROTOCOL_EMBARGO_INVALID"),
])
def test_weaker_protocols_are_not_frozen(over, code):
    assert stopped(PS.validate_protocol, protocol(**over)) == code


def test_missing_null_and_extra_protocol_fields_refuse():
    for key in protocol():
        broken = protocol()
        del broken[key]
        assert stopped(PS.validate_protocol, broken) == "PROTOCOL_FIELDS_INVALID"
        if key != "fixed_study_cost_usd":
            assert stopped(PS.validate_protocol, protocol(**{key: None})).startswith("PROTOCOL_")
    assert stopped(PS.validate_protocol, {**protocol(), "extra": 1}) == "PROTOCOL_FIELDS_INVALID"


def test_journal_order_and_identity_refusals(world):
    found = [market(1), market(2)]
    study = Study(world, found)
    # captured again: a market is disposed of once, so a second capture neither adds an event nor a refusal
    assert stopped(study.enrol, [market(1)]) == "STUDY_SELECTION_OUT_OF_ORDER"
    state, _ = OPS._load_study(study.dir)
    assert state["refused"] == [] and len(state["events"]) == 2
    assert stopped(study.forecast, market(3)) == "STUDY_EVENT_NOT_ENROLLED"
    for over, code in (({"method_sha256": "0" * 64}, "STUDY_METHOD_MISMATCH"), ({"p_yes": "1"}, "STUDY_FORECAST_INVALID"),
                       ({"p_yes": "0"}, "STUDY_FORECAST_INVALID"), ({"limit_price": "0.96"}, "STUDY_PRICE_OUTSIDE_PROTOCOL"),
                       ({"decided_at": "2026-12-10T11:55:00Z"}, "STUDY_CUTOFF_INVALID"), ({"cutoff": "2026-12-10T12:00:01Z"}, "STUDY_CUTOFF_INVALID"),
                       ({"token_id": "5"}, "STUDY_FORECAST_INVALID"), ({"extra": 1}, "STUDY_ENTRY_INVALID")):
        assert stopped(study.forecast, found[0], **over) == code, over
    folder = world.capture(found[0], seams(found[0], gamma(found[0]), frames=book(found[0])))
    out, _ = world.economics(found[0], folder)
    assert stopped(study.step, "execution", economics=out) == "STUDY_EXECUTION_WITHOUT_DECISION"
    study.forecast(found[0])
    assert stopped(study.forecast, found[0]) == "STUDY_FORECAST_REPEATED"
    bigger, _ = world.economics(found[0], folder, decision={"shares": "20"})
    assert stopped(study.step, "execution", economics=bigger) == "STUDY_SIZE_CHANGED"
    later, _ = world.economics(found[0], folder, decision={"limit_price": "0.7"})
    assert stopped(study.step, "execution", economics=later) == "STUDY_EXECUTION_MISMATCH"
    other, _ = world.economics(found[0], folder, cost_model={"fee_rate_bps": "200"})
    assert stopped(study.step, "execution", economics=other) == "STUDY_COST_MODEL_MISMATCH"
    study.step("execution", economics=out)
    assert stopped(study.step, "execution", economics=out) == "STUDY_EXECUTION_REPEATED"
    assert stopped(study.step, "close") == "STUDY_WINDOW_OPEN" and stopped(study.step, "release") == "STUDY_ORDER_INVALID"
    world.at("2026-12-10T12:06:00Z")
    late = {"event_group": "event:95002", "decision": "REFUSED", "reason": "NO_EDGE", "p_yes": None, "market_p_yes": None, "cutoff": GAMMA_AT,
            "decided_at": DECIDED, "token_id": None, "limit_price": None, "method_sha256": METHOD, "source_receipt_id": "fixture:forecast",
            "cost_usd": None}
    assert stopped(study.step, "forecast", late) == "STUDY_COMMITMENT_LATE"
    entry = study.dir / "journal" / "00002.json"
    raw = entry.read_bytes()
    entry.write_bytes(raw.replace(b'"0.9"', b'"0.8"'))
    assert raw != entry.read_bytes()  # the forecast entry, with a later entry chained to it
    assert stopped(OPS.verify_study, study.dir) == "STUDY_JOURNAL_INVALID"
    entry.unlink()
    assert stopped(OPS.verify_study, study.dir) == "STUDY_JOURNAL_INVALID"


def test_a_study_never_mixes_fixture_and_recorded_evidence(world):
    folder = settle_capture(world, market(), 0)
    assert stopped(OPS._captures, [folder], "RECORDED_CAPTURE") == "MIXED_EVIDENCE_ORIGIN"
    waiting = {"forecast": {"decision": "TRADE"}, "execution": None}
    assert stopped(PS._execution, {"evidence_origin": "RECORDED_CAPTURE"}, waiting, {"evidence_origin": "CONTROLLED_FIXTURE"},
                   None) == "MIXED_EVIDENCE_ORIGIN"


def test_stop_after_repeated_capture_failures(world):
    study = Study(world, [market()], max_capture_failures=2, universe=[market(i)["market_id"] for i in (1, 2)])
    for _ in range(2):
        study.step("capture-failure", {"reason_code": "NETWORK_TIMEOUT"})
    assert stopped(study.enrol, [market(2)]) == "STUDY_STOPPED_CAPTURE_FAILURES"
    study.step("close")  # it may end early, and the result can then only be inconclusive
    world.at(DUE)
    study.step("release")
    assert "CAPTURE_FAILURES" in study.step("evaluate")["blockers"]


def test_crash_around_release_and_evaluation_never_gives_a_second_look(world, monkeypatch):
    study = small_study(world)
    settled = [settle_capture(world, m, 0) for m in study.found]
    world.at(DUE)
    real = OPS._append

    def lost(*_):
        raise OSError("disk")
    for step in ("release", "evaluate"):  # the native store is written, then the process dies before the journal entry
        monkeypatch.setattr(OPS, "_append", lost)
        with pytest.raises(OSError):
            study.step(step, captures=settled)
        monkeypatch.setattr(OPS, "_append", real)
        assert study.step(step, captures=settled)["status"] == "STEP_RECORDED"
    state, _ = OPS._load_study(study.dir)
    found = OPS._registered(study.dir, state)
    assert len(found["evidence"]) == 1 and found["evidence"][0].oos_exposure_ordinal == 1 and len(found["lifecycle"]) == 5
    from src.data_layer import analytical_research as AR
    assert found["evidence"][0].uncertainty_state == "INCONCLUSIVE"
    sealed = (study.dir / "study_receipt.json").read_bytes()
    (study.dir / "study_receipt.json").unlink()  # the process died after the last journal entry
    assert stopped(OPS.verify_study, study.dir) == "STUDY_RECEIPT_INVALID"
    again = study.step("evaluate", captures=settled)
    assert again["phase"] == "COMPLETE" and (study.dir / "study_receipt.json").read_bytes() == sealed
    assert OPS.verify_study(study.dir)["entries"] == again["entries"] == len(list((study.dir / "journal").iterdir()))
    assert stopped(study.step, "evaluate", captures=settled) == "STUDY_ORDER_INVALID"
    changed = dict(state["result"]["evaluation"], statistic="0.5")  # any other number is a second look
    assert stopped(OPS._record_evidence, study.dir, state, changed) in ("WP170_EVIDENCE_REFUSED", "STUDY_HOLDOUT_ALREADY_USED")
    assert AR.load_and_verify_experiment_registry(study.dir / "registry.sqlite3").is_valid


# ------------------------------------------------------------------ R008 and R010


LIMITS = {"initial_cash": "100", "max_single_order_notional": "20", "max_per_market_gross_exposure": "20", "max_total_gross_exposure": "20",
          "max_open_orders": 1, "max_session_drawdown": "20", "max_utc_day_loss": "20", "minimum_free_cash_reserve": "10",
          "max_market_data_age_ns": 2_000_000_000, "max_position_quantity": "20"}


def bound(passed, monkeypatch, index: int = 900) -> tuple[Path, Path]:
    """One later market, judged with the completed study's native first look -> a real WP173 binding on fixture data."""
    world, found = passed.world, market(index)
    world.patch = monkeypatch
    monkeypatch.setattr(OPS, "_release", lambda: RELEASE)
    world.at(ENROL)
    folder = world.capture(found, seams(found, gamma(found), frames=book(found)))
    registry = passed.dir / "registry.sqlite3"
    state, _ = OPS._load_study(passed.dir)
    out, result = world.economics(found, folder, registry=registry, experiment_id=state["closed"]["experiment_id"])
    assert (result["verdict"], result["reasons"]) == ("BOUND_FOR_PAPER", []), result
    limits = world.root / "limits.json"
    limits.write_text(json.dumps(LIMITS))
    return out, limits


def test_operational_risk_oms_and_recovery(passed, tmp_path, monkeypatch):
    """Paper risk allow and deny, then the unmodified gateway through the existing synthetic venue: partial fill,
    lost response, restart and kill, each with at most one create."""
    from tests.live_pilot import test_autonomous_cycle as auto
    economics, limits = bound(passed, monkeypatch)
    done = OPS.cycle(economics, limits, tmp_path / "cycle")
    core = json.loads((tmp_path / "cycle" / "receipt.json").read_text())["core"]
    assert core["paper_orders"] == [{"status": "FILLED", "filled_quantity": "10", "fee_paid": "0.09"}] and done["live_orders"] == 0
    assert core["live_preflight"]["status"] == "BLOCKED" and core["live_preflight"]["reason_codes"] == ["REAL_ORIGIN_UNVERIFIED"]
    assert not any(core["live_preflight"]["calls"].values())
    assert OPS.verify(tmp_path / "cycle")["status"] == "VERIFIED"
    assert stopped(OPS.cycle, economics, limits, tmp_path / "cycle") == "SCRATCH_NOT_EMPTY"
    limits.write_text(json.dumps({**LIMITS, "max_single_order_notional": "5"}))
    denied = OPS.cycle(economics, limits, tmp_path / "denied")
    assert denied["status"] == "RUN_COMPLETE"
    assert [o["status"] for o in json.loads((tmp_path / "denied" / "receipt.json").read_text())["core"]["paper_orders"]] == ["REJECTED"]
    limits.write_text(json.dumps({**LIMITS, "max_open_orders": 0}))
    assert stopped(OPS.cycle, economics, limits, tmp_path / "broken") == "PAPER_ENGINE_REFUSED"

    def unattended(name):
        folder = tmp_path / name
        folder.mkdir()
        found = auto.live(folder, monkeypatch)
        auto.accept(monkeypatch, found)
        return found
    partial = unattended("partial")
    partial.native.harness.venue.on_post = auto.L._accept_fill(shares="3", price="0.52")
    assert auto.A.run(**partial.args)["code"] == "NATIVE_RESULT" and len(partial.posts) == 1
    auto.A.run(**partial.args)  # restart after a partial fill
    assert len(partial.posts) == 1

    lost = unattended("lost")

    def no_answer(*_, **__):
        raise TimeoutError
    lost.native.harness.venue.on_post = no_answer
    first = auto.A.run(**lost.args)
    assert first["code"] in ("ORDER_OUTCOME_UNKNOWN", "NATIVE_RESULT") and len(lost.posts) == 1
    auto.A.run(**lost.args)
    assert len(lost.posts) == 1  # an unknown create is reconciled, never sent again

    killed = unattended("killed")
    Path(killed.policy["state_root"]).mkdir(mode=0o700)
    (Path(killed.policy["state_root"]) / "PILOT_KILL").touch()
    assert auto.A.run(**killed.args)["code"] == "KILLED" and not killed.posts


def test_operational_end_to_end_authority(passed, tmp_path, monkeypatch):
    """Fixture capture -> window -> forecast -> cost -> study -> first look -> binding -> paper, and nothing past that."""
    from src.live_pilot import edge_qualifier
    from tests.live_pilot import test_autonomous_cycle as auto
    economics, limits = bound(passed, monkeypatch, 901)
    core, receipt_id, native = B3.admitted_binding(economics)
    assert native is not None and core["wp172"]["status"] == "EXECUTABLE_EDGE_PASS" and core["evidence_ceiling"] == "TECHNICAL_ONLY"
    OPS.cycle(economics, limits, tmp_path / "cycle")
    assert json.loads((tmp_path / "cycle" / "receipt.json").read_text())["core"]["economics_receipt_id"] == receipt_id

    unbound = tmp_path / "unbound"
    case = json.loads((economics / "inputs" / "case.json").read_text())
    case["experiment_id"] = None
    (tmp_path / "case.json").write_text(json.dumps(case))
    assert B3.run_real(economics / "inputs" / "capture", tmp_path / "case.json", None, unbound)["verdict"] == "NOT_QUALIFIED"
    assert stopped(OPS.cycle, unbound, limits, tmp_path / "none") == "NO_ADMITTED_BINDING"

    receipt = economics / "receipt.json"
    raw = receipt.read_bytes()
    receipt.write_bytes(raw.replace(b'"tradable":false', b'"tradable":true'))
    assert stopped(OPS.cycle, economics, limits, tmp_path / "forged") == "REAL_RECEIPT_INVALID"
    receipt.write_bytes(raw)
    with monkeypatch.context() as patch:  # another release cannot vouch for this receipt; its own verifier must
        patch.setattr(B3, "code_identity", lambda: "code:sha256:" + "0" * 64)
        assert stopped(B3.admitted_binding, economics) == "REAL_RECEIPT_INVALID"

    # A fixture study passes only technically: declared forecasts on fixture captures leave no proposal, and with this
    # binding the unattended path stays closed.
    sealed = json.loads((passed.dir / "study_receipt.json").read_text())
    assert sealed["evaluation"]["status"] == "PASS" and sealed["qualification_blockers"] and not (passed.dir / "proposal.json").exists()
    assert edge_qualifier.PRODUCTION_METHODS == {}
    # F02: a proposal can only name the rule the study froze as bytes and applied; an undisposed universe withholds it
    frozen = OPS._load_study(passed.dir)[0]["protocol"]
    assert PS.proposal(frozen, sealed["evaluation"], "0" * 64, [])["decision_rule_sha256"] == PS.digest(frozen["decision_rule"])
    assert PS.proposal(frozen, sealed["evaluation"], "0" * 64, ["SELECTION_UNIVERSE_NOT_DISPOSED"]) is None
    (tmp_path / "forged-protocol.json").write_text(json.dumps(dict(protocol(), decision_rule=dict(DECISION_RULE, min_edge="0.001"))))
    assert stopped(OPS.study, "freeze", tmp_path / "never", tmp_path / "forged-protocol.json") == "PROTOCOL_DECISION_RULE_DIGEST_MISMATCH"
    assert not (tmp_path / "never" / "journal").exists()
    (tmp_path / "shipped").mkdir()
    shipped = auto.live(tmp_path / "shipped", monkeypatch)
    assert auto.A.run(**shipped.args)["code"] == "CALIBRATION_NOT_VERIFIED" and not shipped.posts


def test_operator_module_has_no_client_or_order_authority():
    import ast
    tree = ast.parse(Path(OPS.__file__).read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not names & {"create_order", "post_order", "submit", "sign", "cancel", "environ", "getenv", "run_hunter_cycle_once"}
    assert not [m for m in modules if m and ("execution_gateway" in m or "clob_client" in m)]
    # S10-CAP-OPERATIONAL-SCALING-01: the Hunter study producer reuses two pure live-pilot modules, and only these names
    pilot = {(n.module, a.name) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and "live_pilot" in (n.module or "")
             for a in n.names}
    assert pilot <= {("src.live_pilot", "hunter_cycle"), ("src.live_pilot", "edge_qualifier")}, pilot
    assert not [m for m in modules if m and "live_pilot" in m and m != "src.live_pilot"]
    used = {(n.value.id, n.attr) for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
            and n.value.id in ("H", "EQ")}
    assert used <= {("H", "hunter_candidates"), ("H", "entry_choice"), ("H", "_require"), ("H", "NS"), ("H", "POLICY_KEYS"),
                    ("H", "EDGE_FIELDS"), ("H", "_canonical"), ("EQ", "pipeline_sha256"), ("EQ", "decision_rule_sha256"),
                    ("EQ", "PIPELINE_VALUES")}, used


# ------------------------------------------------------------------ real economics lane refusals


ECONOMICS_CASES = {
    "gap": (dict(frames="gap"), {}, "BOOK_GAPPED_STALE_OR_ONE_SIDED"),
    "one sided": (dict(frames=book(FOUND, bids=False)), {}, "BOOK_GAPPED_STALE_OR_ONE_SIDED"),
    "thin depth": (dict(frames=book(FOUND, size="4")), {}, "DEPTH_BELOW_SIZE"),
    "ask above the limit": (dict(frames=book(FOUND, ask="0.61")), {}, "DEPTH_BELOW_SIZE"),
    "no fee schedule": (dict(page=gamma(FOUND, feeSchedule=None)), {}, "FEE_UNKNOWN"),
    "fee flag unknown": (dict(page=gamma(FOUND, feesEnabled=None)), {}, "FEE_UNKNOWN"),
    "cost unknown": ({}, {"costs": {"provider_usd": None}}, "OPERATING_OR_PROVIDER_COST_UNKNOWN"),
    "no edge": ({}, {"forecast": {"p_yes": "0.62"}}, "ADVERSE_NET_EDGE_BELOW_THRESHOLD"),
    "foreign orientation": ({}, {"outcome_label": "No"}, "OUTCOME_ORIENTATION_MISMATCH"),
    "orientation unknown": (dict(page=gamma(FOUND, outcomes=None)), {}, "MARKET_FACTS_INVALID"),
    "old fee page": (dict(at="2026-12-10T10:59:59.000000Z"), {}, "FEE_EVIDENCE_STALE"),
    "fee page after the decision": (dict(at="2026-12-10T12:00:01.000000Z"), {"forecast": {"cutoff": DECIDED}}, "MARKET_FACTS_NOT_CAPTURED"),
    "maker": ({}, {"cost_model": {"execution_mode": "PASSIVE_MAKER"}}, "MAKER_LANE_B_CALIBRATION_ABSENT"),
    "foreign token": ({}, {"token_id": "5"}, "REAL_CASE_FIELDS_INVALID"),
    "foreign market": ({}, {"market": market(2), "token_id": market(2)["token_ids"][0]}, "CAPTURE_NOT_THE_NAMED_ONE"),
    "decision before the window": ({}, {"decision": {"decided_at": "2026-12-10T11:59:59Z"}}, "REAL_CASE_CLOCK_INVALID"),
    "cutoff after the decision": ({}, {"forecast": {"cutoff": "2026-12-10T12:00:01Z"}}, "REAL_CASE_CLOCK_INVALID"),
    "certain forecast": ({}, {"forecast": {"p_yes": "1"}}, "REAL_CASE_FIELDS_INVALID"),
    "study without registry": ({}, {"experiment_id": "experiment:x"}, "REGISTRY_CASE_MISMATCH"),
    "credential text": ({}, {"outcome_label": "Authorization: Bearer abcdefghijklmnop123456"}, "SECRET_MATERIAL_REJECTED"),
}


@pytest.mark.parametrize("name", ECONOMICS_CASES)
def test_real_economics_refuses_or_stays_unqualified(world, name):
    given, over, expected = ECONOMICS_CASES[name]
    frames = given.get("frames", book(FOUND))
    if frames == "gap":
        frames = (book(FOUND)[1],)  # a delta without its snapshot
    folder = world.capture(FOUND, seams(FOUND, given.get("page", gamma(FOUND)), at=given.get("at", GAMMA_AT), frames=frames))
    try:
        _, result = world.economics(FOUND, folder, **over)
    except OPS.STOPS as stop:
        assert str(stop) == expected or (name == "gap" and str(stop) == "CAPTURE_WINDOW_INVALID")
    else:
        assert result["verdict"] == "NOT_QUALIFIED" and expected in result["reasons"], result


def test_no_side_uses_the_complement_and_ordinary_text_is_accepted(world):
    """A NO token is judged with 1 - p_yes; words like token or key in an ordinary label are not a credential."""
    page = gamma(FOUND, outcomes=json.dumps(["Secret Service token key", "Yes"]))
    folder = world.capture(FOUND, seams(FOUND, page, frames=book(FOUND)))
    out, result = world.economics(FOUND, folder, outcome_label="Secret Service token key", forecast={"p_yes": "0.1", "market_p_yes": "0.41"})  # 1 - mid 0.59
    assert result["reasons"] == ["WP170_FIRST_LOOK_NOT_SUPPLIED"]
    assert json.loads((out / "receipt.json").read_text())["core"]["chance_of_token"] == "0.9"


def test_commands_return_closed_codes_and_never_echo(world, capsys):
    assert OPS.main(["verify", "--scratch-dir", str(world.root / "private-name")]) == 1
    assert "private-name" not in capsys.readouterr().out
    with pytest.raises(SystemExit) as usage:
        OPS.main(["study", "--step", "private-name", "--study-dir", "x"])
    assert usage.value.code == 2 and "private-name" not in capsys.readouterr().out
    (world.root / "step.json").write_text("{\"a\": 1, \"a\": 2}")
    assert OPS.main(["study", "--step", "freeze", "--study-dir", str(world.root / "s"), "--input", str(world.root / "step.json")]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "STOPPED" and not (world.root / "s").exists()
