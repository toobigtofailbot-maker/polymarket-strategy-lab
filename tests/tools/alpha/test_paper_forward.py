"""S10-PAPER-FORWARD-01 R001-R010: finite offline research-paper forward loop over native WP173.

Every market, price, resolution, candidate and lifecycle record here is invented
(SYNTHETIC_TEST_ONLY); nothing touches a network, provider, account or live path.
"""
from __future__ import annotations

import ast
from contextlib import closing
from datetime import datetime, timezone
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import random
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys

import pytest

import tools.alpha.run_paper_forward as forward
from src.data_layer.polymarket import market_truth as mt
from src.data_layer.polymarket.market_truth_store import MarketTruthStore
from src.paper_trading import PaperEngine, PaperMarketEvent, PaperStore
from src.strategy_lifecycle import (
    append_strategy_lifecycle_record, build_strategy_family, build_strategy_version,
    initialize_strategy_lifecycle_store,
)
from tests.data_layer.polymarket.test_market_truth_models_store import CONDITION, _book_raw
from tests.exploratory_gate_c import test_exploratory_gate_c as gate_c

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools" / "alpha" / "run_paper_forward.py"
S = 1_000_000_000
T0 = 1_788_220_800 * S  # 2026-09-01T00:00:00Z synthetic origin
MAX_AGE = 3 * S
A, B, C, D, E = (f"market:fwd-{x}" for x in "abcde")
FORBIDDEN_TERMS = ("buy/sell recommendation", "trade-ready", "execution-ready", "position sizing",
                   "expected return", "profit target", "stop loss", "take profit", "copy signal",
                   "strategy signal", "paper trading candidate")


def yes(market: str) -> str:
    return market.replace("market:", "asset:") + "-yes"


def h(tag: str) -> str:
    return hashlib.sha256(f"SYNTHETIC_TEST_ONLY:{tag}".encode()).hexdigest()


def at(seconds) -> int:
    return T0 + int(Decimal(str(seconds)) * S)


def binding_args(**changes) -> dict:
    args = dict(
        candidate_id="alphacandidate:sha256:" + h("candidate"), hypothesis_family_id="family:sha256:" + h("family"),
        research_episode_id="episode:sha256:" + h("episode"), strategy_spec_id="strategyspec:sha256:" + h("spec"),
        strategy_version="paper-forward-test-v1", strategy_code_identity="code:sha256:" + h("code"),
        subject_refs=[A, B, C, D], scope_id="scope:sha256:" + h("scope"), allowed_market_ids=[A, B, C, D],
        market_data_lineage_id="lineage:sha256:" + h("lineage"), decision_time_start_ns=T0,
        decision_time_end_ns=T0 + 3600 * S, execution_mode="AGGRESSIVE_TAKER", fee_rate_bps="200",
        maker_rebate_bps="0", latency_ns=50_000_000, order_ttl_ns=None, queue_ahead_multiplier="1",
        markout_horizon_ns=0, max_data_age_ns=MAX_AGE, reserved_evidence_policy="NON_CONFIRMATORY_RESEARCH_PAPER",
        reserved_evidence_refs=[], admitted_scope_refs=[], created_time_ns=T0 - S)
    args.update(changes)
    return args


def plan(binding=None, **changes) -> dict:
    value = dict(
        schema=forward.PLAN_SCHEMA, frozen_at_ns=T0 - S, session_label="paper-forward-test",
        binding=binding or binding_args(),
        risk_limits=dict(initial_cash="100", max_single_order_notional="50", max_per_market_gross_exposure="60",
                         max_total_gross_exposure="90", max_open_orders=10, max_session_drawdown="50",
                         max_utc_day_loss="50", minimum_free_cash_reserve="0", max_market_data_age_ns=MAX_AGE,
                         max_position_quantity="100"),
        rule=dict(name=forward.RULE, min_edge="0.02", max_quantity="10"),
        fee=dict(basis="CONSERVATIVE_UPPER_BOUND_ESTIMATE", fee_rate="0.02", fee_exponent=1, maker_rebate_bps="0"),
        outcome_handling="NATIVE_SETTLEMENT_ONLY", strategy_version_id=None)
    value.update(changes)
    return value


def book(market, seconds, bid, ask, size="50", bid_size=None, asset=None) -> dict:
    receive = at(seconds)
    return dict(kind="BOOK", market_id=market, asset_id=asset or yes(market), event_time_ns=receive - 1_000_000,
                receive_time_ns=receive, lineage=f"synthetic:book:{market}:{receive}",
                bids=[[bid, bid_size or size]], asks=[[ask, size]])


def trade(market, seconds, side, price, size) -> dict:
    receive = at(seconds)
    return dict(kind="TRADE", market_id=market, asset_id=yes(market), event_time_ns=receive - 1_000_000,
                receive_time_ns=receive, lineage=f"synthetic:trade:{market}:{receive}", side=side, price=price,
                size=size)


def gap(market, seconds) -> dict:
    receive = at(seconds)
    return dict(kind="GAP_OPEN", market_id=market, asset_id=yes(market), event_time_ns=receive - 1_000_000,
                receive_time_ns=receive, lineage=f"synthetic:gap:{market}:{receive}")


def resolution(market, seconds, winner) -> dict:
    receive = at(seconds)
    return dict(kind="RESOLUTION", market_id=market, asset_id=None, event_time_ns=receive - 1_000_000,
                receive_time_ns=receive, lineage=f"synthetic:resolution:{market}:{receive}", winner_asset_id=winner)


def cand(oid, market, seconds, fair, *, lag="0.5", asset=None) -> dict:
    return dict(occurrence_id=f"occurrence:{oid}", market_id=market, asset_id=asset or yes(market),
                fair_value=fair, source_time_ns=at(seconds) - int(Decimal(lag) * S), decision_time_ns=at(seconds))


class Case:
    """One operator run directory with its explicit input files (all outside the repository)."""

    def __init__(self, tmp_path: Path, name: str, plan_value: dict):
        self.root = tmp_path / name
        self.root.mkdir()
        self.run_dir = self.root / "run"
        self.plan = self._write("plan.json", plan_value)
        self.counter = 0

    def _write(self, name: str, value: dict) -> Path:
        path = self.root / name
        path.write_bytes(json.dumps(value, indent=1).encode())
        return path

    def files(self, candidates: list, events: list, label="SYNTHETIC_TEST_ONLY") -> tuple[Path, Path]:
        self.counter += 1
        return (self._write(f"candidates-{self.counter}.json", dict(schema=forward.CANDIDATES_SCHEMA,
                                                                    candidates=candidates)),
                self._write(f"replay-{self.counter}.json", dict(schema=forward.REPLAY_SCHEMA, label=label,
                                                                events=events)))

    def argv(self, candidates, events, *extra, label="SYNTHETIC_TEST_ONLY", max_decisions="50") -> list[str]:
        cpath, rpath = self.files(candidates, events, label)
        return ["run", "--plan", str(self.plan), "--candidates", str(cpath), "--run-dir", str(self.run_dir),
                "--max-decisions", max_decisions, "--replay-events", str(rpath), *extra]

    def run(self, capsys, candidates, events, *extra, **kwargs) -> tuple[int, dict]:
        return cli(capsys, *self.argv(candidates, events, *extra, **kwargs))

    def ledger(self) -> list[dict]:
        return forward.read_ledger(self.run_dir / forward.LEDGER)

    def verify(self, capsys) -> tuple[int, dict]:
        return cli(capsys, "verify", "--plan", str(self.plan), "--run-dir", str(self.run_dir))


def cli(capsys, *argv) -> tuple[int, dict]:
    code = forward.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def terminals(ledger: list[dict]) -> dict:
    return {e["body"]["occurrence_id"]: e["body"] for e in ledger if e["kind"] == "TERMINAL"}


def kinds(ledger: list[dict]) -> list[str]:
    return [e["kind"] for e in ledger]


def assert_reconciled(report: dict) -> None:
    funnel, orders = report["funnel"], report["orders_as_of"]
    assert funnel["raw_candidate_rows"] == funnel["unique_occurrences"] + funnel["suppressed_duplicate_rows"]
    assert funnel["unique_occurrences"] == funnel["terminals"] == sum(funnel["by_class"].values())
    assert funnel["by_class"]["ATTEMPTED_INTENT"] + funnel["by_class"]["RECOVERED"] == funnel["native_intent_count"]
    assert sum(orders["by_status"].values()) == funnel["native_intent_count"]


def sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- R001

def test_frozen_plan_precedes_decisions_and_stays_research_only(tmp_path, capsys) -> None:
    case = Case(tmp_path, "r001", plan())
    events = [book(A, 9, "0.40", "0.42"), book(A, 10.1, "0.40", "0.42")]
    code, out = case.run(capsys, [cand("a1", A, 10, "0.60")], events)
    assert code == 0 and out["status"] == "COMPLETED"
    ledger = case.ledger()
    assert kinds(ledger)[:3] == ["PLAN_FROZEN", "RUN_INVOKED", "STARTED"]
    frozen = ledger[0]["body"]
    assert frozen["plan_sha256"] == sha_file(case.plan)
    assert frozen["plan_evidence_class"] == "LOCAL_RUN_ORDER"
    assert out["report"]["labels"]["plan_evidence_class"] == "LOCAL_RUN_ORDER"
    with PaperStore(case.run_dir / forward.PAPER) as store:
        binding = PaperEngine.open(store).state.binding
    assert binding.research_paper_only and not binding.live_promotion_eligible and not binding.gate_c_eligible
    assert Decimal(binding.real_capital_usd) == 0
    assert binding.reserved_evidence_policy == "NON_CONFIRMATORY_RESEARCH_PAPER"

    # A changed plan on rerun fails closed without touching the ledger.
    before = sha_file(case.run_dir / forward.LEDGER)
    case.plan.write_bytes(json.dumps(plan(session_label="other")).encode())
    code, out = case.run(capsys, [cand("a1", A, 10, "0.60")], events)
    assert (code, out["reason_code"]) == (1, "PLAN_CHANGED")
    assert sha_file(case.run_dir / forward.LEDGER) == before

    # A plan frozen at/after a candidate time, or with reserved/OOS refs, never starts a run.
    for name, value, reason in (
            ("late", plan(frozen_at_ns=at(10)), "PLAN_NOT_FROZEN_BEFORE_CANDIDATES"),
            ("reserved", plan(binding_args(reserved_evidence_refs=["oos:sha256:" + h("oos")])),
             "PLAN_NOT_RESEARCH_ONLY"),
            ("policy", plan(binding_args(reserved_evidence_policy="CONFIRMATORY")), "PLAN_NOT_RESEARCH_ONLY")):
        other = Case(tmp_path, f"r001-{name}", value)
        code, out = other.run(capsys, [cand("a1", A, 10, "0.60")], events)
        assert (code, out["reason_code"]) == (1, reason)
        assert not other.run_dir.exists()


# ---------------------------------------------------------------- R002

def test_decision_uses_only_prior_fresh_book_for_exact_asset(tmp_path, capsys) -> None:
    case = Case(tmp_path, "r002", plan())
    events = [book(B, 1, "0.40", "0.42"), book(C, 11, "0.40", "0.42"), gap(C, 12),
              book(A, 18, "0.40", "0.60"), book(A, 20, "0.40", "0.42"),  # second A book is equal-time
              book(A, 24, "0.40", "0.42"), book(A, 26, "0.40", "0.42"), book(B, 59, "0.40", "0.42")]
    rows = [cand("future", A, 15, "0.90", lag="0"),
            cand("equal-time", A, 20, "0.55"),
            cand("stale", B, 20.5, "0.90"),
            cand("gapped", C, 21, "0.90"),
            cand("no-book", D, 21, "0.90"),
            cand("wrong-token", A, 22, "0.90", asset=yes(B)),
            cand("wrong-cohort", E, 22, "0.90"),
            cand("buy", A, 25, "0.60"),
            cand("stale-held", A, 60, "0.10")]
    code, out = case.run(capsys, rows, events)
    assert code == 0
    got = terminals(case.ledger())
    classes = {k.split(":")[1]: v["terminal_class"] for k, v in got.items()}
    assert classes == {"future": "SOURCE_FUTURE", "equal-time": "ABSTAINED_NO_TRADE", "stale": "SOURCE_STALE",
                       "gapped": "SOURCE_GAP", "no-book": "SOURCE_GAP", "wrong-token": "WRONG_SCOPE",
                       "wrong-cohort": "WRONG_SCOPE", "buy": "ATTEMPTED_INTENT", "stale-held": "SOURCE_STALE"}
    # The equal-time book (receive == decision) is processed only after the decision.
    assert got["occurrence:equal-time"]["book_lineage"] == f"synthetic:book:{A}:{at(18)}"
    assert got["occurrence:gapped"]["reason"] == "GAPPED_BOOK"
    assert got["occurrence:no-book"]["reason"] == "NO_BOOK"
    assert got["occurrence:wrong-token"]["reason"] == "ASSET_NOT_IN_MARKET"
    # Held asset A is stale (34 s) although the feed is fresh (B at 59 s): no SELL is attempted.
    assert got["occurrence:stale-held"]["book_age_ns"] == at(60) - at(26)
    report = out["report"]
    assert report["funnel"]["native_intent_count"] == 1
    assert report["orders_as_of"]["by_status"]["FILLED"] == 1
    assert_reconciled(report)


# ---------------------------------------------------------------- R003

def test_fee_bound_and_unknown_cost(tmp_path, capsys) -> None:
    _plan, _sha, binding, _limits = forward.load_plan(Case(tmp_path, "r003-load", plan()).plan)
    good = dict(basis="CONSERVATIVE_UPPER_BOUND_ESTIMATE", fee_rate="0.02", fee_exponent=1, maker_rebate_bps="0")
    assert forward.fee_scenario(dict(fee=good), binding) == "ESTIMATE"
    assert forward.fee_scenario(dict(fee=dict(basis="SYNTHETIC_TEST_ONLY")), binding) == "SYNTHETIC_TEST_ONLY"
    for bad in (dict(good, fee_exponent=0), dict(good, fee_exponent="1"), dict(good, fee_exponent=True),
                dict(good, fee_rate="0.021"), dict(good, maker_rebate_bps="1"), dict(good, basis="EXACT_VENUE"),
                {k: v for k, v in good.items() if k != "fee_rate"}, dict(good, fee_rate="NaN"), {}):
        assert forward.fee_scenario(dict(fee=bad), binding) == "COST_UNKNOWN", bad
    # The bound: rate*(p(1-p))^e <= p*rate for integer e >= 1 on the whole price grid; e = 0 breaks it.
    rate = Decimal("0.02")
    grid = [Decimal(i) / 100 for i in range(101)]
    assert all(rate * (p * (1 - p)) ** e <= p * rate for p in grid for e in (1, 2, 3))
    assert rate * (Decimal("0.01") * Decimal("0.99")) ** 0 > Decimal("0.01") * rate

    events = [book(A, 9, "0.40", "0.50"), book(B, 9, "0.40", "0.50"),
              book(A, 10.1, "0.40", "0.50"), book(B, 10.1, "0.40", "0.50")]
    rows = [cand("edge-at-min", A, 10, "0.53"), cand("edge-below-min", B, 10, "0.5299")]
    case = Case(tmp_path, "r003", plan())
    code, out = case.run(capsys, rows, events)
    got = terminals(case.ledger())
    # 0.53 - 0.50 - 0.50*200/1e4 = 0.02 == min_edge; one ten-thousandth less abstains.
    assert got["occurrence:edge-at-min"]["terminal_class"] == "ATTEMPTED_INTENT"
    assert got["occurrence:edge-below-min"]["reason"] == "EDGE_BELOW_MIN"
    assert out["report"]["labels"]["fee"] == "ESTIMATE"

    unknown = Case(tmp_path, "r003-unknown", plan(fee=dict(good, fee_exponent=0)))
    code, out = unknown.run(capsys, rows, events)
    assert code == 0
    assert {t["terminal_class"] for t in terminals(unknown.ledger()).values()} == {"COST_UNKNOWN"}
    assert out["report"]["funnel"]["native_intent_count"] == 0
    assert out["report"]["labels"]["fee"] == "COST_UNKNOWN"


# ---------------------------------------------------------------- R004

def test_full_funnel_counts_reconcile_with_native_snapshot(tmp_path, capsys) -> None:
    case = Case(tmp_path, "r004", plan())
    events = [book(A, 9, "0.40", "0.42"), book(B, 9, "0.40", "0.42"), resolution(C, 9.5, None),
              book(C, 9.6, "0.40", "0.42"), book(A, 10.1, "0.40", "0.42")]
    rows = [cand("a1", A, 10, "0.60"), cand("b1", B, 10, "0.60"), cand("c1", C, 10, "0.60"),
            cand("a1", A, 10, "0.60"), dict(cand("b1", B, 10, "0.60"), fair_value="0.70"),
            cand("n1", A, 10.5, "0.45")]
    code, out = case.run(capsys, rows, events)
    assert code == 0
    report = out["report"]
    assert report["funnel"] == dict(raw_candidate_rows=6, unique_occurrences=4, suppressed_duplicate_rows=2,
                                    terminals=4, native_intent_count=3, risk_denied=1,
                                    by_class=dict({k: 0 for k in forward.TERMINAL_CLASSES},
                                                  ATTEMPTED_INTENT=3, ABSTAINED_NO_TRADE=1))
    suppressed = [e["body"] for e in case.ledger() if e["kind"] == "DUPLICATE_SUPPRESSED"]
    assert [s["content_matches"] for s in suppressed] == [True, False]
    got = terminals(case.ledger())
    assert {k: (v["initial_status"], v["risk_permitted"]) for k, v in got.items() if "intent_id" in v} == {
        "occurrence:a1": ("OPEN", True), "occurrence:b1": ("OPEN", True), "occurrence:c1": ("REJECTED", False)}
    # Accepted B order is still OPEN as of the cutoff: a nonterminal observation, never NOT_FILLED terminal.
    orders = report["orders_as_of"]
    assert {k: v for k, v in orders["by_status"].items() if v} == {"FILLED": 1, "OPEN": 1, "REJECTED": 1}
    assert orders["not_filled_count"] == 1 and "NOT_FILLED" not in json.dumps(case.ledger())
    assert_reconciled(report)

    # Same file again: no new STARTED or suppression; a later B book fills B without rewriting terminals.
    lines = (case.run_dir / forward.LEDGER).read_bytes().splitlines()
    code, out = case.run(capsys, rows, events + [book(B, 12, "0.40", "0.42")])
    assert code == 0
    after = case.ledger()
    assert (case.run_dir / forward.LEDGER).read_bytes().splitlines()[:len(lines)] == lines
    assert kinds(after).count("STARTED") == 4 and kinds(after).count("DUPLICATE_SUPPRESSED") == 2
    assert {k: v for k, v in out["report"]["orders_as_of"]["by_status"].items() if v} == {"FILLED": 2, "REJECTED": 1}
    assert_reconciled(out["report"])

    # PASSIVE_MAKER: PARTIALLY_FILLED as of the cutoff, later FILLED (one run) or EXPIRED (another).
    passive = plan(binding_args(execution_mode="PASSIVE_MAKER", order_ttl_ns=10 * S, fee_rate_bps="0"),
                   fee=dict(basis="SYNTHETIC_TEST_ONLY"))
    # Native maker fills use the last book at/before arrival, so no book is posted after arrival here.
    base = [book(A, 9, "0.49", "0.51", bid_size="2"), trade(A, 10.2, "SELL", "0.49", "5")]
    for name, tail, extra, final in (("fill", [trade(A, 11, "SELL", "0.49", "7")], (), "FILLED"),
                                     ("expire", [], ("--finish-time-ns", str(at(30))), "EXPIRED")):
        pcase = Case(tmp_path, f"r004-{name}", passive)
        code, out = pcase.run(capsys, [cand("p1", A, 10, "0.60")], base)
        assert code == 0
        first = pcase.ledger()
        assert out["report"]["orders_as_of"]["by_status"]["PARTIALLY_FILLED"] == 1
        assert out["report"]["orders_as_of"]["not_filled_quantity"] == "7"
        assert terminals(first)["occurrence:p1"]["initial_status"] == "OPEN"
        code, out = pcase.run(capsys, [cand("p1", A, 10, "0.60")], base + tail, *extra)
        assert code == 0
        assert out["report"]["orders_as_of"]["by_status"][final] == 1
        assert [e for e in pcase.ledger() if e["kind"] == "TERMINAL"] == [e for e in first if e["kind"] == "TERMINAL"]
        assert_reconciled(out["report"])


# ---------------------------------------------------------------- R005

def _three(case):
    events = [book(m, 9, "0.40", "0.42") for m in (A, B, C)] + [book(m, 10.1, "0.40", "0.42") for m in (A, B, C)]
    return [cand("a1", A, 10, "0.60"), cand("b1", B, 10, "0.60"), cand("c1", C, 10, "0.60")], events


def test_started_first_restart_duplicate_and_interrupted(tmp_path, capsys, monkeypatch) -> None:
    case = Case(tmp_path, "r005", plan())
    rows, events = _three(case)
    original_submit, original_decide = PaperEngine.submit, forward.decide
    seen = []

    def checked_submit(self, intent):  # STARTED for this exact occurrence is durable before any submit
        last = forward.read_ledger(case.run_dir / forward.LEDGER)[-1]
        assert last["kind"] == "STARTED" and last["body"]["candidate"]["asset_id"] == intent.asset_id
        seen.append(intent.asset_id)
        return original_submit(self, intent)

    def crash_before_b(engine, plan_value, fee_label, row):
        if row["occurrence_id"] == "occurrence:b1":
            raise RuntimeError("SIMULATED_CRASH_BEFORE_SUBMIT")
        return original_decide(engine, plan_value, fee_label, row)

    monkeypatch.setattr(PaperEngine, "submit", checked_submit)
    monkeypatch.setattr(forward, "decide", crash_before_b)
    with pytest.raises(RuntimeError):
        forward.run(forward._parser().parse_args(case.argv(rows, events)))
    assert seen == [yes(A)] and kinds(case.ledger())[-1] == "STARTED"

    def crash_after_c(self, intent):
        order = original_submit(self, intent)
        if intent.asset_id == yes(C):
            raise RuntimeError("SIMULATED_CRASH_AFTER_SUBMIT")
        return order

    monkeypatch.setattr(forward, "decide", original_decide)
    monkeypatch.setattr(PaperEngine, "submit", crash_after_c)
    with pytest.raises(RuntimeError):
        forward.run(forward._parser().parse_args(case.argv(rows, events)))
    monkeypatch.setattr(PaperEngine, "submit", original_submit)

    code, out = case.run(capsys, rows, events)
    assert code == 0
    got = terminals(case.ledger())
    assert got["occurrence:b1"]["terminal_class"] == "INTERRUPTED_OR_UNKNOWN"
    assert got["occurrence:c1"]["terminal_class"] == "RECOVERED"
    with PaperStore(case.run_dir / forward.PAPER) as store:
        orders = PaperEngine.open(store).state.orders
    assert got["occurrence:c1"]["intent_id"] == next(o.intent_id for o in orders if o.asset_id == yes(C))
    assert {o.asset_id for o in orders} == {yes(A), yes(C)}  # b1 never retried, c1 never resubmitted
    assert kinds(case.ledger()).count("STARTED") == 3
    assert out["report"]["funnel"]["native_intent_count"] == 2
    assert_reconciled(out["report"])

    # Duplicate rows after restart (a new file repeating old rows) are suppressed, never rebooked.
    code, out = case.run(capsys, rows + [cand("a1", A, 10, "0.60"), cand("d1", D, 13, "0.60")],
                         events + [book(D, 12, "0.40", "0.42"), book(D, 13.1, "0.40", "0.42")])
    assert code == 0
    funnel = out["report"]["funnel"]
    assert (funnel["raw_candidate_rows"], funnel["unique_occurrences"], funnel["suppressed_duplicate_rows"]) == (8, 4, 4)
    assert_reconciled(out["report"])

    # A new occurrence reusing a claimed (asset, decision time) fails closed before any ledger write.
    before = sha_file(case.run_dir / forward.LEDGER)
    code, out = case.run(capsys, [cand("other", A, 10, "0.60")], events)
    assert (code, out["reason_code"]) == (1, "CANDIDATES_OCCURRENCE_COLLISION")
    assert sha_file(case.run_dir / forward.LEDGER) == before

    # A foreign writer between runs fails the resume closed.
    with PaperStore(case.run_dir / forward.PAPER) as store:
        PaperEngine.open(store).process_market_event(PaperMarketEvent(
            "BOOK", D, yes(D), at(20), at(20), "foreign:book", (("0.40", "1"),), (("0.42", "1"),)))
    code, out = case.run(capsys, rows, events)
    assert (code, out["reason_code"]) == (1, "PAPER_STORE_FOREIGN")

    # A foreign market event written after a crash, before resume, fails the resume closed.
    crashed = Case(tmp_path, "r005-crash-foreign", plan())
    monkeypatch.setattr(forward, "decide", crash_before_b)
    with pytest.raises(RuntimeError):
        forward.run(forward._parser().parse_args(crashed.argv(rows, events)))
    monkeypatch.setattr(forward, "decide", original_decide)
    with PaperStore(crashed.run_dir / forward.PAPER) as store:
        PaperEngine.open(store).process_market_event(PaperMarketEvent(
            "BOOK", B, yes(B), at(9.5), at(9.5), "foreign:after-crash", (("0.40", "1"),), (("0.42", "1"),)))
    code, out = crashed.run(capsys, rows, events)
    assert (code, out["reason_code"]) == (1, "PAPER_STORE_FOREIGN")

    # A foreign writer during a run trips the native stale-writer guard.
    stale = Case(tmp_path, "r005-stale", plan())

    def foreign_write(engine, plan_value, fee_label, row):
        with PaperStore(stale.run_dir / forward.PAPER) as store:
            PaperEngine.open(store).process_market_event(PaperMarketEvent(
                "BOOK", A, yes(A), at(9.5), at(9.5), "foreign:during", (("0.40", "1"),), (("0.42", "1"),)))
        return original_decide(engine, plan_value, fee_label, row)

    monkeypatch.setattr(forward, "decide", foreign_write)
    code, out = stale.run(capsys, rows[:1], events)
    assert (code, out["reason_code"]) == (1, "STALE_PAPER_STATE")


# ---------------------------------------------------------------- R006

def test_sell_settlement_and_unknown_outcome_truth(tmp_path, capsys) -> None:
    case = Case(tmp_path, "r006", plan())
    prices = {A: ("0.40", "0.42"), C: ("0.43", "0.45"), D: ("0.50", "0.52")}
    up = dict(prices, **{A: ("0.50", "0.52")})
    events = ([book(m, 9, *p) for m, p in prices.items()] + [book(m, 10.1, *p) for m, p in prices.items()]
              + [book(m, 29, *p) for m, p in up.items()] + [book(m, 30.1, *p) for m, p in up.items()]
              + [resolution(C, 40, yes(C)), resolution(D, 41, None), book(A, 100, "0.50", "0.52")])
    rows = [cand("a-buy", A, 10, "0.60"), cand("c-buy", C, 10, "0.60"), cand("d-buy", D, 10, "0.60"),
            cand("a-sell", A, 30, "0.40")]
    code, out = case.run(capsys, rows, events)
    assert code == 0
    got = terminals(case.ledger())
    assert got["occurrence:a-sell"]["side"] == "SELL" and got["occurrence:a-sell"]["quantity"] == "10"
    report, outcomes = out["report"], out["report"]["outcomes"]
    fee = lambda q, p: Decimal(q) * Decimal(p) * Decimal("200") / 10_000  # noqa: E731
    a_round_trip = 10 * (Decimal("0.50") - Decimal("0.42")) - fee(10, "0.42") - fee(10, "0.50")
    c_settlement = 10 * (1 - Decimal("0.45")) - fee(10, "0.45")
    assert Decimal(outcomes["realized"]) == a_round_trip + c_settlement == Decimal("6.026")
    # D's null winner stays pending and unsettled; its mark is stale, so unrealized is UNKNOWN, never 0.
    assert outcomes["unrealized"] == "UNKNOWN"
    assert outcomes["resolution_pending_count"] == 1
    assert outcomes["unsettled_positions"] == [dict(market_id=D, asset_id=yes(D), quantity="10",
                                                    status="UNSETTLED_RESOLUTION_PENDING")]
    assert outcomes["all_positions_closed"] is False
    assert (outcomes["resolutions_with_winner"], outcomes["resolutions_without_winner"]) == (1, 1)
    assert report["labels"]["resolution"] == "IMPORTED_UNVERIFIED_RESOLUTION"
    assert_reconciled(report)


# ---------------------------------------------------------------- R007

def _lifecycle(path: Path, candidate_id: str):
    assert initialize_strategy_lifecycle_store(path).is_valid
    family = build_strategy_family(family_key="synthetic.forward", family_label="SYNTHETIC forward",
                                   created_time_ns=1, creation_provenance="synthetic:fixture")
    versions = [build_strategy_version(
        strategy_family_id=family.strategy_family_id, parent=None, strategy_label=label,
        evidence_posture="NOVEL_EXPLORATORY", strategy_code_identity=f"synthetic:{label}",
        strategy_spec=gate_c.STRATEGY_SPEC, adaptive_bounds=gate_c.BOUNDS, evidence_refs=refs,
        created_time_ns=2, creation_provenance="synthetic:fixture")
        for label, refs in (("matching", (candidate_id,)), ("unmatched", ()))]
    for record in (family, *versions):
        assert append_strategy_lifecycle_record(path, record).is_valid
    return versions


def test_feedback_requires_matching_lifecycle_and_fake_backend(tmp_path, capsys) -> None:
    life = tmp_path / "lifecycle.sqlite3"
    matching, unmatched = _lifecycle(life, binding_args()["candidate_id"])
    draft = gate_c._draft("placeholder", gate_c.judgment())
    draft.pop("request_id")
    inputs = tmp_path / "feedback.json"
    inputs.write_bytes(json.dumps(dict(
        schema=forward.FEEDBACK_SCHEMA, information_cutoff="2026-09-01T01:00:00Z", decision_time_ns=at(600),
        provider_label="example-provider", model_label="example-model", manager_clock_utc="2026-10-01T12:00:00Z",
        manager_draft=draft, manager_usage=json.loads(gate_c._usage()))).encode())
    events = [book(A, 9, "0.40", "0.42"), book(A, 10.1, "0.40", "0.42")]

    def feedback(case, *extra):
        return cli(capsys, "feedback", "--plan", str(case.plan), "--run-dir", str(case.run_dir),
                   "--feedback-input", str(inputs), "--manager-store", str(case.root / "manager.sqlite3"), *extra)

    results = {}
    for name, version_id in (("none", None), ("unmatched", unmatched.strategy_version_id),
                             ("matching", matching.strategy_version_id)):
        case = Case(tmp_path, f"r007-{name}", plan(strategy_version_id=version_id))
        assert case.run(capsys, [cand("a1", A, 10, "0.60")], events)[0] == 0
        results[name] = case
    for name in ("none", "unmatched"):
        code, out = feedback(results[name], "--lifecycle-store", str(life))
        assert (code, out["status"], out["backend_calls"]) == (0, "FEEDBACK_PENDING_NO_MATCHING_LIFECYCLE", 0)
    case = results["matching"]
    code, out = feedback(case)  # absent lifecycle store
    assert (out["status"], out["backend_calls"]) == ("FEEDBACK_PENDING_NO_MATCHING_LIFECYCLE", 0)

    paper_before, life_before = sha_file(case.run_dir / forward.PAPER), sha_file(life)
    args = forward._parser().parse_args(["feedback", "--plan", str(case.plan), "--run-dir", str(case.run_dir),
                                         "--feedback-input", str(inputs), "--manager-store",
                                         str(case.root / "manager.sqlite3"), "--lifecycle-store", str(life)])
    bad_clock = tmp_path / "feedback-bad-clock.json"
    bad_clock.write_bytes(json.dumps(dict(json.loads(inputs.read_bytes()), manager_clock_utc="not-a-time")).encode())
    code, out = cli(capsys, "feedback", "--plan", str(case.plan), "--run-dir", str(case.run_dir), "--feedback-input",
                    str(bad_clock), "--manager-store", str(case.root / "manager.sqlite3"), "--lifecycle-store", str(life))
    assert (code, out["reason_code"]) == (1, "FEEDBACK_INPUT_INVALID")
    rejected = forward.feedback(args, backend=object())
    assert (rejected["status"], rejected["reason_code"], rejected["backend_calls"]) == (
        "REJECTED", "BACKEND_NOT_OFFLINE", 0)
    code, out = feedback(case, "--lifecycle-store", str(life))
    assert (code, out["status"], out["backend_calls"]) == (0, "ASSESSED", 1)
    assert out["receipt"]["live_pnl_claim"] is False and out["receipt"]["no_order"] is True
    assert (case.root / "manager.sqlite3").is_file()
    code, out = feedback(case, "--lifecycle-store", str(life))
    assert (out["status"], out["reason_code"], out["backend_calls"]) == ("REJECTED", "CUTOFF_NOT_ADVANCED", 0)
    assert sha_file(case.run_dir / forward.PAPER) == paper_before and sha_file(life) == life_before


# ---------------------------------------------------------------- R008

def test_cold_verify_hash_chain_and_tamper(tmp_path, capsys) -> None:
    case = Case(tmp_path, "r008", plan())
    rows, events = _three(case)
    code, run_out = case.run(capsys, rows, events)
    assert code == 0
    names = (forward.LEDGER, forward.PAPER, forward.REPORT)
    before = {n: sha_file(case.run_dir / n) for n in names}
    code, out = case.verify(capsys)
    assert (code, out["status"]) == (0, "VERIFIED") and out["report"] == run_out["report"]
    cold = subprocess.run([sys.executable, "-B", str(TOOL), "verify", "--plan", str(case.plan), "--run-dir",
                           str(case.run_dir)], cwd=ROOT, capture_output=True, check=False)
    assert cold.returncode == 0 and json.loads(cold.stdout)["report"] == run_out["report"]
    assert {n: sha_file(case.run_dir / n) for n in names} == before

    ledger_path = case.run_dir / forward.LEDGER
    good = ledger_path.read_bytes()
    lines = good.splitlines(keepends=True)
    index = next(i for i, line in enumerate(lines) if b'"TERMINAL"' in line)
    for name, data, reason in (
            ("edited", b"".join(lines[:index] + [lines[index].replace(b"ATTEMPTED_INTENT", b"ABSTAINED_NO_TRADE")]
                                + lines[index + 1:]), "LEDGER_TAMPERED"),
            ("truncated", good[:-5], "LEDGER_TAMPERED"),
            ("unfinished", b"".join(lines[:-1]), "RUN_INCOMPLETE_RESUME_REQUIRED")):
        ledger_path.write_bytes(data)
        assert case.verify(capsys)[1]["reason_code"] == reason, name
    ledger_path.write_bytes(good)

    original_plan = case.plan.read_bytes()
    case.plan.write_bytes(original_plan + b" ")
    assert case.verify(capsys)[1]["reason_code"] == "PLAN_CHANGED"
    case.plan.write_bytes(original_plan)

    paper = case.run_dir / forward.PAPER
    original_paper = paper.read_bytes()
    foreign = Case(tmp_path, "r008-foreign", plan(session_label="foreign"))
    assert foreign.run(capsys, rows, events)[0] == 0
    paper.write_bytes((foreign.run_dir / forward.PAPER).read_bytes())
    assert case.verify(capsys)[1]["reason_code"] == "PAPER_STORE_FOREIGN"
    paper.write_bytes(original_paper)
    with PaperStore(paper) as store:
        PaperEngine.open(store).process_market_event(PaperMarketEvent(
            "BOOK", A, yes(A), at(50), at(50), "foreign:after", (("0.40", "1"),), (("0.42", "1"),)))
    assert case.verify(capsys)[1]["reason_code"] == "PAPER_STORE_ALTERED_AFTER_RUN"


# ---------------------------------------------------------------- R009

def test_finite_offline_cli_no_network_no_daemon(tmp_path, capsys, monkeypatch) -> None:
    tree = ast.parse(TOOL.read_text(encoding="utf-8"))
    imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names} | {node.module.split(".")[0] for node in ast.walk(tree)
                                            if isinstance(node, ast.ImportFrom) and node.module}
    assert not imported & {"socket", "subprocess", "threading", "multiprocessing", "asyncio", "sched", "time",
                           "urllib", "http", "requests", "signal"}
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.While) and isinstance(n.test, ast.Constant)]
    assert "sleep" not in TOOL.read_text(encoding="utf-8")

    case = Case(tmp_path, "r009", plan())
    rows, events = _three(case)
    original = forward.decide

    def socket_attempt(*args):
        try:
            socket.create_connection(("example.invalid", 443))
        except Exception:  # noqa: BLE001 - the guard must still count a swallowed attempt
            pass
        return original(*args)

    monkeypatch.setattr(forward, "decide", socket_attempt)
    code, out = case.run(capsys, rows, events)
    assert (code, out["reason_code"]) == (1, "NETWORK_ATTEMPTED")
    monkeypatch.setattr(forward, "decide", original)

    bounded = Case(tmp_path, "r009-bound", plan())
    code, out = bounded.run(capsys, rows, events, max_decisions="1")
    assert code == 0 and kinds(bounded.ledger()).count("STARTED") == 1
    assert bounded.ledger()[-1]["body"]["bound_reached"] is True
    assert bounded.ledger()[-1]["body"]["input_rows_not_reached"] == 2
    code, out = bounded.run(capsys, rows, events, max_decisions="5")
    assert code == 0 and kinds(bounded.ledger()).count("STARTED") == 3
    assert out["report"]["funnel"]["native_intent_count"] == 3
    with pytest.raises(SystemExit):
        forward._parser().parse_args(["run", "--plan", "p", "--candidates", "c", "--run-dir", "r",
                                      "--replay-events", "e"])
    inside = forward._parser().parse_args(case.argv(rows, events)[:6] + [str(ROOT / "local_data" / "x"),
                                                                         "--max-decisions", "1",
                                                                         "--replay-events", "e"])
    with pytest.raises(forward.ForwardStop, match="PATH_INSIDE_REPOSITORY"):
        forward.run(inside)

    # WP169 accepted observation through native Wp169ReadOnlyTail, in a separate finite interpreter.
    market = tmp_path / "market_truth.sqlite3"
    with MarketTruthStore(market) as source:
        raw = _book_raw()
        source.append(raw, mt.normalize_websocket_message(raw, book_readiness={}))
    received = int(datetime(2024, 7, 3, 9, 46, 40, tzinfo=timezone.utc).timestamp()) * S
    start = received - 60 * S
    wp169 = Case(tmp_path, "r009-wp169", plan(
        binding_args(subject_refs=[CONDITION], allowed_market_ids=[CONDITION], decision_time_start_ns=start,
                     decision_time_end_ns=start + 3600 * S, created_time_ns=start - S),
        frozen_at_ns=start - S))
    candidates, _replay = wp169.files([dict(occurrence_id="occurrence:wp169", market_id=CONDITION, asset_id="7",
                                            fair_value="0.90", source_time_ns=received + S // 2,
                                            decision_time_ns=received + S)], [])
    market_before = sha_file(market)
    # A WP169 read truncated by --max-market-events fails closed before any decision or STARTED.
    many = tmp_path / "market_truth_many.sqlite3"
    with MarketTruthStore(many) as source:
        for seq in (0, 1):
            raw = _book_raw(seq, str(1720000000000 + seq))
            source.append(raw, mt.normalize_websocket_message(raw, book_readiness={}))
    truncated = Case(tmp_path, "r009-truncated", json.loads(wp169.plan.read_bytes()))
    code, out = cli(capsys, "run", "--plan", str(truncated.plan), "--candidates", str(candidates), "--run-dir",
                    str(truncated.run_dir), "--max-decisions", "5", "--market-truth-store", str(many),
                    "--max-market-events", "1")
    assert (code, out["reason_code"]) == (1, "WP169_READ_INCOMPLETE")
    assert kinds(truncated.ledger()) == ["PLAN_FROZEN"]
    # One pass reads at most 10000 rows. The store is read in passes, and the limit counts only what was not applied before.
    read, sizes = forward.Wp169ReadOnlyTail.read_new, []
    monkeypatch.setattr(forward.Wp169ReadOnlyTail, "read_new", lambda self, *, limit: (sizes.append(limit), read(self, limit=1))[1])
    args = forward._parser().parse_args(["run", "--plan", "p", "--candidates", "c", "--run-dir", "r", "--max-decisions", "1", "--market-truth-store", str(many), "--max-market-events", "20000"])
    stream, _source, lineages = forward.market_events(args, [], None)
    events = list(stream)
    assert sizes == [10000, 10000] and {e.lineage for e in events} == lineages and len(events) == len(lineages) == 2
    args.max_market_events = 1
    left, _source, seen = forward.market_events(args, events[:1], "WP169")
    assert [e.lineage for e in left] == [events[1].lineage] and seen == lineages and sizes[2:] == [2, 1]
    assert forward._in_order(many)
    back = tmp_path / "back.sqlite3"
    back.write_bytes(many.read_bytes())
    with closing(sqlite3.connect(back)) as db:  # the second row was received before the first one
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            db.execute(f"DROP TRIGGER {name}")
        db.execute("UPDATE normalized_occurrences SET received_at='2024-07-03T09:46:39.000000Z' WHERE archive_sequence=(SELECT MAX(archive_sequence) FROM normalized_occurrences)")
        db.commit()
    assert not forward._in_order(back)
    args.market_truth_store = back
    for limit in (1, 2, 1000):  # also a store that fits in one pass, because the native reader may give its last rows twice
        args.max_market_events = limit
        with pytest.raises(forward.ForwardStop, match="WP169_TIMES_GO_BACK"):
            forward.market_events(args, [], None)
    for wrong in (0, forward.MAX_NEW_EVENTS + 1):
        args.max_market_events = wrong
        with pytest.raises(forward.ForwardStop, match="WP169_INPUT_INVALID"):
            forward.market_events(args, [], None)
    monkeypatch.undo()
    argv = [sys.executable, "-B", str(TOOL), "run", "--plan", str(wp169.plan), "--candidates", str(candidates),
            "--run-dir", str(wp169.run_dir), "--max-decisions", "5", "--market-truth-store", str(market)]
    for _attempt in range(2):
        done = subprocess.run(argv, cwd=ROOT, capture_output=True, check=False, timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads(done.stdout)["report"]
    assert report["labels"]["market_source"] == "WP169_ACCEPTED_OBSERVATION"
    assert report["funnel"]["unique_occurrences"] == 1 and report["funnel"]["native_intent_count"] == 1
    assert report["orders_as_of"]["by_status"]["OPEN"] == 1
    assert kinds(wp169.ledger()).count("STARTED") == 1
    assert sha_file(market) == market_before


# ---------------------------------------------------------------- R010

def test_report_labels_and_no_overclaim(tmp_path, capsys) -> None:
    reports = {}
    for label in ("SYNTHETIC_TEST_ONLY", "IMPORTED_UNVERIFIED"):
        case = Case(tmp_path, f"r010-{label}", plan())
        rows, events = _three(case)
        code, out = case.run(capsys, rows, events, label=label)
        assert code == 0
        reports[label] = out["report"]
        for blob in ((case.run_dir / forward.REPORT).read_bytes(), (case.run_dir / forward.LEDGER).read_bytes()):
            assert not [t for t in FORBIDDEN_TERMS if t in blob.decode().lower()]
    synthetic, imported = reports["SYNTHETIC_TEST_ONLY"], reports["IMPORTED_UNVERIFIED"]
    assert synthetic["labels"]["market_source"] == "SYNTHETIC_TEST_ONLY"
    assert imported["labels"]["market_source"] == "IMPORTED_UNVERIFIED_MARKET_EVENTS"
    for report in reports.values():
        assert report["labels"]["signal"] == "IMPORTED_UNVERIFIED_SIGNAL"
        assert report["labels"]["fills"] == "SIMULATED_PAPER_FILL"
        assert report["labels"]["resolution"] == "IMPORTED_UNVERIFIED_RESOLUTION"
        assert report["labels"]["plan_evidence_class"] == "LOCAL_RUN_ORDER"
        assert report["labels"]["fee"] == "ESTIMATE"
        assert set(report["outcomes"]) >= {"realized", "unrealized", "resolution_pending_count"}
        assert report["claims"] == dict(venue_return=False, edge=False, qualification=False, oos=False,
                                        exact_venue_fee=False)
        assert report["authority"] == dict(research_paper_only=True, real_capital_usd="0", simulated_paper_only=True,
                                           live=False, execution_authority=False, hermes_authority=False)


# ------------------------------------------------ version 2: one bounded programme of uncertain ideas

LIMITS = dict(schema_id=forward.EXPLORATION_SCHEMA, target_percent=20, upper_percent=20, window=100, standard_first=4, thesis_percent="1", aggregate_percent="5",
              daily_loss_percent="2", comparator_percent=20, min_edge="0.02", seed="SYNTHETIC-SEED")


def plan_2(binding=None, limits=None, **changes) -> dict:
    risk = dict(plan()["risk_limits"], initial_cash="1000", max_single_order_notional="100", max_per_market_gross_exposure="100", max_total_gross_exposure="600", max_open_orders=20)
    return plan(binding, schema=forward.PLAN_SCHEMA_V2, risk_limits=risk, exploration={**LIMITS, **(limits or {})}, **changes)


def idea(menu="menu:1", theme="rates", low="0.30", high="0.90", known=None, **changes) -> dict:
    return dict(programme="EXPLORE", menu_id=menu, hypothesis={**dict(claim="Synthetic claim.", rationale="Synthetic reason.", theme=theme, p_low=low, p_high=high, supports=["one fact"], contradicts=["another fact"],
                sources=[dict(receipt_id="source-receipt:sha256:" + h("r"), known_since_ns=T0 if known is None else known)], exit_rule="Hold until the resolution.", holding_until_ns=T0 + 7200 * S, alternative="NO_TRADE",
                said=[dict(role="FORECASTER", prediction="0.6"), dict(role="SCOUT", prediction=1), dict(role="FALSIFIER", prediction=True)]), **changes})


def second(row: dict, tag: dict | None = None) -> dict:
    return dict(row, **(tag or dict(programme="STANDARD", menu_id=None, hypothesis=None)))


class Case2(Case):
    def files(self, candidates, events, label="SYNTHETIC_TEST_ONLY"):
        cpath, rpath = super().files(candidates, events, label)
        cpath.write_bytes(json.dumps(dict(schema=forward.CANDIDATES_SCHEMA_V2, candidates=candidates)).encode())
        return cpath, rpath


MARKETS = [f"market:synthetic-{n:02d}" for n in range(40)]


def wide(limits=None, **changes) -> dict:
    return plan_2(binding_args(subject_refs=MARKETS, allowed_market_ids=MARKETS), limits, **changes)


def tape(tags: str, *, themes=None, known=None, over=None) -> tuple[list, list]:
    """One filled entry in a market of its own for each letter: S standard, E uncertain (its own menu and theme). The native risk
    check wants a fresh book of every held position, so each earlier market that is not over yet is quoted again."""
    rows, events = [], []
    for n, tag in enumerate(tags):
        market, t = MARKETS[n], 10 + 10 * n
        events += [*(book(m, t - 1, "0.40", "0.42") for i, m in enumerate(MARKETS[:n + 1]) if t < (over or {}).get(i, 10 ** 6)), book(market, t + 0.1, "0.40", "0.42")]
        rows.append(second(cand(f"o{n}", market, t, "0.60"), idea(f"menu:{n}", (themes or {}).get(n, f"theme-{n}"), known=known) if tag == "E" else None))
    return rows, events


def test_exploration_is_a_share_of_filled_entries_and_never_a_duty(tmp_path, capsys, monkeypatch) -> None:
    case = Case2(tmp_path, "share", wide())
    rows, events = tape("EESSSSEESSSSEE")
    events.append(resolution(MARKETS[6], 400, yes(MARKETS[6])))
    code, out = case.run(capsys, rows, events, "--finish-time-ns", str(at(500)))
    assert code == 0, out
    got, ends = out["report"]["programmes"], terminals(case.ledger())
    state = [ends[r["occurrence_id"]].get("reason") or ends[r["occurrence_id"]]["terminal_class"] for r in rows]
    # Nothing before four standard fills; then never more than one in five, in every order of the fills.
    assert [s for s, r in zip(state, rows) if r["programme"] == "EXPLORE"] == ["EXPLORATION_SHARE_USED"] * 2 + ["ATTEMPTED_INTENT", "EXPLORATION_SHARE_USED", "ATTEMPTED_INTENT", "EXPLORATION_SHARE_USED"]
    assert (got["entries"], got["explore_entries"], got["explore_share"], got["shortfall"]) == (10, 2, 0.2, 0) and got["left_out"] == {"EXPLORATION_SHARE_USED": 4}
    assert out["report"]["schema"] == forward.REPORT_SCHEMA_V2 and got["no_trade_result"] == "0" and got["results"] == "SIMULATED_NOT_EVIDENCE_OF_PROFIT"
    ended = {i["case"]: i for i in got["ideas"]}
    won = ended["occurrence:o6"]
    assert won["label"] is True and won["selected"] and Decimal(won["net"]) > 0 and won["cost"] == 0.0084 and got["closed"] == dict(STANDARD=0, EXPLORE=1) and Decimal(got["net"]["EXPLORE"]) == Decimal(won["net"])
    assert ended["occurrence:o0"]["label"] is None and ended["occurrence:o0"]["selected"] is False and ended["occurrence:o0"]["cost"] is None  # an idea that was left out keeps its row
    assert won["said"][0] == dict(role="FORECASTER", prediction=0.6)
    assert_reconciled(out["report"])
    # The report checks the share and the money again from the journal, whatever the decision said before.
    with monkeypatch.context() as m:
        m.setattr(forward, "share_held", lambda tags, limits: False)
        assert case.verify(capsys)[1]["reason_code"] == "EXPLORATION_SHARE_BROKEN"
    with monkeypatch.context() as m:
        real = forward.episodes
        m.setattr(forward, "episodes", lambda *a: [dict(e, net=e["net"] + 1) for e in real(*a)])
        assert case.verify(capsys)[1]["reason_code"] == "PROGRAMME_RECONCILIATION_BLOCKED"
    # The same report from the files alone; the same rows again change nothing.
    code, cold = case.verify(capsys)
    assert code == 0 and cold["report"] == out["report"]
    code, again = case.run(capsys, rows, events, "--finish-time-ns", str(at(500)))
    assert code == 0 and again["report"]["programmes"] == got


def test_the_share_counts_every_order_that_may_still_fill() -> None:
    allows = lambda tags, waiting=0, **k: forward.share_allows([{"S": "STANDARD", "E": "EXPLORE"}[t] for t in tags], waiting, dict(LIMITS, **k))  # noqa: E731
    assert not allows("SSS") and not allows("SSS", standard_first=4, target_percent=100) and allows("SSSS") and not allows("SSSS", 1) and not allows("SSSSE") and allows("SSSSESSSS") and not allows("SSSSESSSS", 1)
    assert not allows("SSSS", target_percent=10) and allows("S" * 9, target_percent=10) and not allows("S" * 9 + "E", target_percent=10)
    # The window alone refuses when the whole run would allow, and the other way round.
    assert not allows("S" * 60 + "SSSSESSSSESSSSE" + "SSSE", window=20) and allows("S" * 60 + "E" + "S" * 19, window=20) and not allows("E" * 5 + "S" * 19, window=20)
    held = lambda tags, **k: forward.share_held([{"S": "STANDARD", "E": "EXPLORE"}[t] for t in tags], dict(LIMITS, **k))  # noqa: E731
    assert held("SSSSE") and not held("SSSE") and not held("SSSSEE") and held("") and held("S" * 60 + "SSE" * 4, window=20) and not held("S" * 60 + "SSE" * 5, window=20)
    # Whatever fills later in whatever order, an entry that was allowed keeps the hard limit.
    import random
    chance = random.Random(7)
    for _ in range(300):
        tags, waiting = [], 0
        for _step in range(60):
            if chance.random() < 0.5 and forward.share_allows(tags, waiting, dict(LIMITS, window=20)):
                waiting += 1
            elif chance.random() < 0.4 and waiting:
                tags, waiting = [*tags, "EXPLORE"], waiting - (chance.random() < 2)
            elif chance.random() < 0.5:
                tags = [*tags, "STANDARD"]
            assert forward.share_held(tags, dict(LIMITS, window=20)), tags


def test_the_loss_limits_of_the_uncertain_programme(tmp_path, capsys) -> None:
    """One theme risks at most 1% and all ideas together at most 5% of the smaller of start capital and book value."""
    rows, events = tape("SSSSE" + "SSSSE" * 2, themes={4: "same", 9: "same", 14: "other"})
    case = Case2(tmp_path, "thesis", wide())
    code, out = case.run(capsys, rows, events)
    ends = terminals(case.ledger())
    assert code == 0 and ends["occurrence:o4"]["quantity"] == "9"  # 9 pieces cost at most 9.18 of the 10 that one theme may lose
    assert ends["occurrence:o14"]["terminal_class"] == "ATTEMPTED_INTENT"
    # A book in which nobody sells was the end of every run before (D009). Now it is a gap of its asset and the ideas end as they do without it.
    bare = Case2(tmp_path, "no-seller", wide())
    for _attempt in range(2):
        code, out = bare.run(capsys, rows, [*events, dict(book(MARKETS[20], 899, "0.40", "0.42"), asks=[])])
        assert code == 0 and out["report"]["market_gaps"]["gapped_assets"] == [yes(MARKETS[20])] and terminals(bare.ledger()) == ends
    assert bare.verify(capsys)[0] == 0 and kinds(bare.ledger()).count("RUN_FINISHED") == 2
    small = Case2(tmp_path, "thesis-used", wide(dict(thesis_percent="0.12")))
    code, _out = small.run(capsys, rows, events)
    ends = terminals(small.ledger())
    assert code == 0 and ends["occurrence:o4"]["quantity"] == "1" and ends["occurrence:o9"]["reason"] == "EXPLORATION_LOSS_LIMIT" and ends["occurrence:o14"]["quantity"] == "1"
    total = Case2(tmp_path, "aggregate", wide(dict(aggregate_percent="0.15")))
    code, _out = total.run(capsys, rows, events)
    assert code == 0 and terminals(total.ledger())["occurrence:o9"]["quantity"] == "1" and terminals(total.ledger())["occurrence:o14"]["reason"] == "EXPLORATION_LOSS_LIMIT"
    # A lost idea stops the programme for the rest of that day and never the standard one.
    lost, (rows, events) = Case2(tmp_path, "day", wide(dict(daily_loss_percent="0.3"))), tape("SSSSE" * 3, over={4: 55})
    code, out = lost.run(capsys, rows, sorted([*events, resolution(MARKETS[4], 55, MARKETS[4] + "-no")], key=lambda e: e["receive_time_ns"]))
    ends = terminals(lost.ledger())
    assert code == 0, out
    assert ends["occurrence:o9"]["reason"] == ends["occurrence:o14"]["reason"] == "EXPLORATION_DAILY_LOSS_REACHED" and ends["occurrence:o13"]["terminal_class"] == "ATTEMPTED_INTENT"
    assert Decimal(out["report"]["programmes"]["worst_result"]["EXPLORE"]) < 0 and {i["case"]: i["label"] for i in out["report"]["programmes"]["ideas"]}["occurrence:o4"] is False


def test_one_idea_of_a_menu_and_its_logged_chance(tmp_path, capsys) -> None:
    rows, events = tape("SSSS")
    menu = [second(cand(f"m{n}", MARKETS[10 + n], 60, "0.60"), idea("menu:x", f"t{n}", low, high)) for n, (low, high) in enumerate((("0.5", "0.7"), ("0.1", "0.9"), ("0.4", "0.8")))]
    events += [book(m, 59, "0.40", "0.42") for m in MARKETS[:4]]
    for n in range(3):
        events += [book(MARKETS[10 + n], 59, "0.40", "0.42"), book(MARKETS[10 + n], 60.1, "0.40", "0.42")]
    events.sort(key=lambda e: e["receive_time_ns"])
    picked = forward.choose(menu, LIMITS)
    chances = {k: Fraction(v) for k, v in picked["propensity"].items()}
    assert sum(chances.values()) == 1 and chances["occurrence:m1"] == Fraction(13, 15) and chances["occurrence:m0"] == Fraction(1, 15)
    arms = [forward.choose([dict(r, menu_id=f"menu:{n}") for r in menu], LIMITS) for n in range(1000)]
    draws = [int(forward._sha_bytes(forward.canonical([LIMITS["seed"], f"menu:{n}"])), 16) % 100 for n in range(1000)]
    assert [a["arm"] == "SEEDED_COMPARATOR" for a in arms] == [d < 20 for d in draws] and 20 in draws  # exactly the logged share
    assert 150 < sum(a["arm"] == "SEEDED_COMPARATOR" for a in arms) < 250 and {a["occurrence_id"] for a in arms} == {r["occurrence_id"] for r in menu}
    assert all(a["occurrence_id"] == "occurrence:m1" for a in arms if a["arm"] == "WIDEST_RANGE") and forward.choose(menu[::-1], LIMITS) == picked
    case = Case2(tmp_path, "menu", wide())
    code, out = case.run(capsys, [*rows, *menu], events)
    ends = {k: v for k, v in terminals(case.ledger()).items() if k.startswith("occurrence:m")}
    assert code == 0, out
    assert [k for k, v in ends.items() if v["terminal_class"] == "ATTEMPTED_INTENT"] == [picked["occurrence_id"]] and {v["arm"] for v in ends.values()} == {picked["arm"]}
    assert out["report"]["programmes"]["left_out"] == {"ANOTHER_IDEA_OF_THE_MENU_WAS_CHOSEN": 2}
    # Sixteen ideas are the most that one menu may hold.
    for n, code in ((16, 0), (17, 1)):
        many = Case2(tmp_path, f"menu-{n}", wide())
        got, out = many.run(capsys, [second(cand(f"w{i:02d}", MARKETS[i], 60, "0.60"), idea("menu:w", f"t{i}")) for i in range(n)], [])
        assert got == code and (n == 16 or out["reason_code"] == "CANDIDATES_INVALID"), out
    # The same menu in another file is not a second draw.
    late = second(cand("m9", MARKETS[20], 70, "0.60"), idea("menu:x", "t9", "0.0", "1.0"))
    code, out = case.run(capsys, [*rows, *menu, late], [*events, book(MARKETS[20], 69, "0.40", "0.42")])
    assert code == 0 and terminals(case.ledger())["occurrence:m9"]["reason"] == "MENU_ALREADY_DECIDED"
    twin = second(cand("m8", MARKETS[21], 60, "0.60"), idea("menu:x", "t8", "0.0", "1.0"))  # also with the very same moment
    code, out = case.run(capsys, [*rows, *menu, twin, late], [*events, book(MARKETS[20], 69, "0.40", "0.42")])
    assert code == 0 and terminals(case.ledger())["occurrence:m8"]["reason"] == "MENU_ALREADY_DECIDED", out


def test_an_idea_is_whole_and_known_before_it_is_decided(tmp_path, capsys) -> None:
    good = second(cand("i1", MARKETS[0], 10, "0.60"), idea())
    case = Case2(tmp_path, "whole", wide())

    def refused(row) -> str:
        return case.run(capsys, [row], [])[1].get("reason_code")
    whole = good["hypothesis"]
    for bad in ({k: v for k, v in good.items() if k != "menu_id"}, dict(good, menu_id=None), dict(good, programme="FREE"), dict(good, hypothesis=None), dict(good, programme="STANDARD"),
                *(dict(good, hypothesis=dict(whole, **c)) for c in (dict(contradicts=[]), dict(supports=[]), dict(sources=[]), dict(alternative="BUY"), dict(p_low="0.7"), dict(p_high="0.5"), dict(p_low="0.6", p_high="0.6"),
                  dict(theme=""), dict(claim="a\nb"), dict(holding_until_ns=at(1)), dict(said=[dict(role="OWNER", prediction=True)]), dict(said=[dict(role="SCOUT", prediction=0)]), dict(said=[dict(role="FORECASTER", prediction="1.2")]), dict(extra=1),
                  dict(sources=[dict(receipt_id="x")])))):
        assert refused(bad) == "CANDIDATES_INVALID", bad
    rows, events = tape("SSSSE", known=at(50))  # known exactly when it is decided is too late
    late = Case2(tmp_path, "late", wide())
    code, _out = late.run(capsys, rows, events)
    end = terminals(late.ledger())["occurrence:o4"]
    assert code == 0 and (end["terminal_class"], end["reason"]) == ("SOURCE_FUTURE", "SOURCE_NOT_KNOWN_BEFORE_DECISION")
    unknown = Case2(tmp_path, "unknown-fee", wide(fee=dict(basis="UNKNOWN", fee_rate=None, fee_exponent=None, maker_rebate_bps=None)))
    rows, events = tape("SSSSE")
    code, _out = unknown.run(capsys, rows, events)
    assert code == 0 and "ATTEMPTED_INTENT" not in {t["terminal_class"] for t in terminals(unknown.ledger()).values()}


def test_the_limits_of_a_plan_can_only_be_tighter(tmp_path, capsys) -> None:
    for n, bad in enumerate((dict(target_percent=21), dict(target_percent=4), dict(upper_percent=21), dict(target_percent=15, upper_percent=10), dict(standard_first=3), dict(thesis_percent="1.1"), dict(aggregate_percent="5.1"),
                             dict(daily_loss_percent="2.1"), dict(thesis_percent="0"), dict(thesis_percent=1), dict(comparator_percent=9), dict(window=19), dict(window=True), dict(seed="x"), dict(min_edge="-0.1"), dict(extra=1))):
        code, out = Case2(tmp_path, f"bad-{n}", wide(bad)).run(capsys, [], [])
        assert (code, out["reason_code"]) == (1, "PLAN_INVALID"), bad
    first = plan(exploration=LIMITS)
    assert Case(tmp_path, "first", first).run(capsys, [], [])[1]["reason_code"] == "PLAN_INVALID"  # version 1 knows no programme
    assert Case(tmp_path, "mixed", wide()).run(capsys, [cand("a1", MARKETS[0], 10, "0.60")], [])[1]["reason_code"] == "CANDIDATES_INVALID"


def test_every_part_of_a_plan_and_of_a_file_of_ideas_is_checked(tmp_path) -> None:
    """One wrong part at a time, against files that are right without it."""
    path = tmp_path / "x.json"

    def loads(call, value) -> str | None:
        path.write_text(json.dumps(value))
        try:
            call(path)
        except forward.ForwardStop as stop:
            return str(stop)
        return None
    assert loads(forward.load_plan, wide()) is None and loads(forward.load_plan, wide(dict(min_edge="0", comparator_percent=50, seed="s" * 128), session_label="x", strategy_version_id="v")) is None
    for bad in (dict(frozen_at_ns="1"), dict(frozen_at_ns=True), dict(session_label=""), dict(session_label=["x"]), dict(outcome_handling="MINE"), dict(strategy_version_id=5),
                dict(exploration=None), dict(exploration=[]), dict(exploration=dict(LIMITS, schema_id="x")), dict(exploration=dict(LIMITS, target_percent=10.0)), dict(exploration=dict(LIMITS, seed=["a"] * 9)), dict(exploration=dict(LIMITS, seed="s" * 129))):
        assert loads(forward.load_plan, {**wide(), **bad}) == "PLAN_INVALID", bad
    assert loads(forward.load_plan, plan(schema="x")) == "PLAN_INVALID"
    maker = wide()
    maker["binding"].update(execution_mode="PASSIVE_MAKER", order_ttl_ns=60 * S)
    assert loads(forward.load_plan, maker) == "PLAN_INVALID" and loads(forward.load_plan, {k: v for k, v in dict(maker, schema=forward.PLAN_SCHEMA).items() if k != "exploration"}) is None
    good = second(cand("i1", MARKETS[0], 10, "0.60"), idea())
    whole, file = good["hypothesis"], lambda *rows, **k: {**dict(schema=forward.CANDIDATES_SCHEMA_V2, candidates=list(rows)), **k}
    load = lambda p: forward.load_candidates(p, T0 - S, True)  # noqa: E731
    roles = [dict(role=r, prediction={"RANK": 1, "PROBABILITY": "0.5", "COST": "0.5"}.get(k, True)) for r, k in forward.learned.ROLE_KINDS.items()]
    assert loads(load, file(good, dict(good, hypothesis=dict(whole, said=roles)), dict(good, hypothesis=dict(whole, said=[])))) is None
    for bad in (file(good, schema="x"), file(good, more=1), file(good, candidates={}), file(good, candidates=None), file([]), file(None), *(file(dict(good, **c)) for c in (
            dict(occurrence_id=""), dict(market_id=1), dict(asset_id=None), dict(source_time_ns="1"), dict(decision_time_ns="1"), dict(source_time_ns=1.5), dict(extra=1),
            dict(programme="STANDARD", hypothesis=None), dict(programme="STANDARD", menu_id=None), *(dict(hypothesis=dict(whole, **c)) for c in (
                dict(supports="ab"), dict(contradicts=[""]), dict(supports=["a", 5]), dict(said={}), dict(said=[1]), dict(said=[dict(role="SCOUT", prediction=1, more=1)]), dict(said=[*roles, roles[0]]), dict(sources=[1]),
                dict(sources=[dict(receipt_id="", known_since_ns=T0)]), dict(sources=[dict(receipt_id="x" * 129, known_since_ns=T0)]), dict(sources=[dict(receipt_id="x", known_since_ns="1")]),
                dict(holding_until_ns=at(10)), dict(holding_until_ns="9"), dict(holding_until_ns=float(at(99)))))))):
        assert loads(load, bad) == "CANDIDATES_INVALID", bad


def test_a_file_that_is_too_deep_is_refused_with_a_code(tmp_path) -> None:
    assert forward._exploration_ok(LIMITS) and not forward._exploration_ok(dict(LIMITS, window="20"))  # nor does a number as text end in a crash
    path = tmp_path / "deep.json"
    path.write_bytes(b"[" * 100000)
    with pytest.raises(forward.ForwardStop, match="CANDIDATES_INVALID"):
        forward._load_json(path, "CANDIDATES_INVALID")


def test_a_position_is_left_by_the_standard_rule_and_entered_again_only_within_the_limits(tmp_path, capsys) -> None:
    """An uncertain row only enters. A standard row ends an uncertain position, and then the same asset is a new entry with every limit."""
    rows, events = tape("SSSSE")
    m = MARKETS[4]
    quotes = lambda t, bid="0.40", ask="0.42": [book(x, t, *((bid, ask) if x == m else ("0.40", "0.42"))) for x in MARKETS[:5]]  # noqa: E731
    rows += [second(cand("held", m, 59.5, "0.10"), idea("menu:held", "theme-4", "0.05", "0.9")), second(cand("other", MARKETS[0], 59.7, "0.10"), idea("menu:other", "x", "0.05", "0.9")), second(cand("out", m, 60, "0.10")), second(cand("again", m, 70, "0.60"), idea("menu:again", "theme-4")), second(cand("plain", m, 80, "0.43"))]
    events += [*quotes(59), *quotes(60.1), *quotes(69), *quotes(70.1), *quotes(79)]
    case = Case2(tmp_path, "out", wide())
    code, out = case.run(capsys, rows, events)
    ends = terminals(case.ledger())
    assert code == 0, out
    assert [(ends[f"occurrence:{n}"]["reason"], ends[f"occurrence:{n}"]["arm"], ends[f"occurrence:{n}"]["propensity"]) for n in ("held", "other")] == [("ASSET_ALREADY_HELD", "WIDEST_RANGE", "1")] * 2  # neither its own nor a standard position is sold by an idea
    assert ends["occurrence:out"]["terminal_class"] == "ATTEMPTED_INTENT" and "menu_id" not in ends["occurrence:out"] and ends["occurrence:again"]["reason"] == "EXPLORATION_SHARE_USED"
    told = out["report"]["programmes"]
    assert ends["occurrence:plain"]["reason"] == "EDGE_BELOW_MIN" and told["left_out"] == {"ASSET_ALREADY_HELD": 2, "EXPLORATION_SHARE_USED": 1}  # what a standard row did is not counted here
    assert {i["case"]: i["net"] is None for i in told["ideas"]} == {"occurrence:o4": False, "occurrence:held": True, "occurrence:other": True, "occurrence:again": True}


def test_partial_exits_reconcile_although_both_sides_round(tmp_path, capsys) -> None:
    """A basis over two ask levels and sales in thirds never end as decimals; the native sum rounds in another order than the programme."""
    m = MARKETS[0]

    def quote(t, bid, ask, bid_size="1") -> dict:
        made = book(m, t, bid, ask, size="50", bid_size=bid_size)
        return dict(made, asks=[[ask, "3"], [format(Decimal(ask) + Decimal("0.01"), "f"), "50"]])
    events, rows = [quote(9, "0.40", "0.42", "50"), quote(10.1, "0.40", "0.42", "50")], [second(cand("b", m, 10, "0.60"))]
    for n, bid in enumerate(("0.71", "0.73", "0.70")):
        t = 20 + 10 * n
        events += [quote(t - 1, bid, "0.80"), quote(t + 0.1, bid, "0.80")]
        rows.append(second(cand(f"s{n}", m, t, "0.10")))
    events.append(resolution(m, 90, yes(m)))
    case = Case2(tmp_path, "thirds", wide(rule=dict(name=forward.RULE, min_edge="0.02", max_quantity="7")))
    code, out = case.run(capsys, rows, events, "--finish-time-ns", str(at(100)))
    assert code == 0, out
    assert cli(capsys, "verify", "--plan", str(case.plan), "--run-dir", str(case.run_dir))[1]["status"] == "VERIFIED"
    net = out["report"]["programmes"]["net"]["STANDARD"]
    assert len(net.partition(".")[2]) > 20  # the case that ended the programme for good before


def test_a_later_idea_takes_nothing_from_an_earlier_one_of_its_menu(tmp_path, capsys) -> None:
    """A wider idea that is decided later was unknown before. The menu of the earlier moment stands, and there is no second draw."""
    rows, events = tape("SSSSEE")
    for row in rows[4:]:
        row["menu_id"] = "menu:same"
    rows[5]["hypothesis"].update(p_low="0.01", p_high="0.99")
    case = Case2(tmp_path, "two-moments", wide())
    code, out = case.run(capsys, rows, events)
    ends = terminals(case.ledger())
    assert code == 0, out
    assert (ends["occurrence:o4"]["terminal_class"], ends["occurrence:o4"]["propensity"]) == ("ATTEMPTED_INTENT", "1") and ends["occurrence:o5"]["reason"] == "MENU_ALREADY_DECIDED"


def test_an_order_that_waits_and_the_quote_of_its_own_asset(tmp_path, capsys) -> None:
    rows, events = tape("S" * 9)
    m = MARKETS[9]
    rows += [second(cand(f"w{n}", m, t, "0.60"), idea(f"menu:w{n}", f"w{n}")) for n, t in enumerate((100, "100.05"))]
    events += [*(book(x, 99, "0.40", "0.42") for x in MARKETS[:9]), book(m, 99, "0.39", "0.41"), book(m, 100.1, "0.39", "0.41")]
    case = Case2(tmp_path, "waits", wide())
    code, out = case.run(capsys, rows, events)
    ends = terminals(case.ledger())
    assert code == 0, out
    assert (ends["occurrence:w0"]["terminal_class"], ends["occurrence:w0"]["quoted_ask"], ends["occurrence:w1"]["reason"]) == ("ATTEMPTED_INTENT", "0.41", "ENTRY_ALREADY_OPEN")
    assert {i["case"]: i["net"] for i in out["report"]["programmes"]["ideas"]} == {"occurrence:w0": None, "occurrence:w1": None}  # an open position has no result yet
    # Nor may a standard order join the open uncertain one: its fill would be booked to the wrong programme.
    rows[-1] = second(cand("w1", m, "100.05", "0.60"))
    joined = Case2(tmp_path, "joined", wide())
    code, out = joined.run(capsys, rows, events)
    assert code == 0 and terminals(joined.ledger())["occurrence:w1"]["reason"] == "ENTRY_ALREADY_OPEN" and out["report"]["programmes"]["explore_entries"] == 1 and out["report"]["programmes"]["left_out"] == {}, out
    # The same reason of a standard row is not counted among the ideas left out.
    rows += [second(cand("w2", m, "100.07", "0.60"), idea("menu:w2", "w2"))]
    both = Case2(tmp_path, "both", wide())
    code, out = both.run(capsys, rows, events)
    assert code == 0 and terminals(both.ledger())["occurrence:w2"]["reason"] == "ENTRY_ALREADY_OPEN" and out["report"]["programmes"]["left_out"] == {"ENTRY_ALREADY_OPEN": 1}, out
    # An exit that waits is no entry: the next exit has nothing left to sell.
    rows, events = tape("SSSS")
    rows += [second(cand(n, MARKETS[3], t, "0.10")) for n, t in (("sell", "60.2"), ("sold", "60.3"))]
    events += [*(book(x, 59, "0.40", "0.42") for x in MARKETS[:4]), book(MARKETS[3], 61, "0.40", "0.42")]
    exits = Case2(tmp_path, "exits", wide())
    code, out = exits.run(capsys, rows, events)
    ends = terminals(exits.ledger())
    assert code == 0 and ends["occurrence:sell"]["terminal_class"] == "ATTEMPTED_INTENT" and ends["occurrence:sold"]["reason"] == "NO_FREE_POSITION", (ends, out)
    # The size of a menu limits ideas and never the standard rows.
    many = Case2(tmp_path, "many", wide())
    assert many.run(capsys, [second(cand(f"s{i:02d}", MARKETS[i], 60, "0.60")) for i in range(17)], [])[0] == 0


def test_a_crash_loses_no_choice(tmp_path, capsys, monkeypatch) -> None:
    """The arm and the chance stand in the ledger before anything is sent, so a recovered entry can still be weighed."""
    rows, events = tape("SSSSE")
    submit = PaperEngine.submit
    for name, after in (("RECOVERED", True), ("INTERRUPTED_OR_UNKNOWN", False)):
        case = Case2(tmp_path, name, wide())

        def dies(self, intent):
            if intent.asset_id != yes(MARKETS[4]):
                return submit(self, intent)
            if after:
                submit(self, intent)
            raise RuntimeError("SIMULATED_CRASH")
        with monkeypatch.context() as m:
            m.setattr(PaperEngine, "submit", dies)
            with pytest.raises(RuntimeError):
                forward.run(forward._parser().parse_args(case.argv(rows, events)))
        code, out = case.run(capsys, rows, events)
        end = terminals(case.ledger())["occurrence:o4"]
        assert code == 0 and end["terminal_class"] == name and {k: end[k] for k in ("programme", "menu_id", "arm", "propensity", "probability_used")} == dict(
            programme="EXPLORE", menu_id="menu:4", arm=forward.choose([rows[4]], LIMITS)["arm"], propensity="1", probability_used="0.6"), out
        assert out["report"]["programmes"]["explore_entries"] == after and case.verify(capsys)[0] == 0


def test_an_end_without_a_winner_is_still_open(tmp_path, capsys) -> None:
    """The engine waits for a winner after such an event, so the idea waits too. The first winner is the end."""
    rows, events = tape("SSSSE")
    m = MARKETS[4]
    case, labels = Case2(tmp_path, "pending", wide()), []
    for more in ([], [resolution(m, 200, yes(m))]):
        events = [*events, *([resolution(m, 100, None)] if not more else more)]
        code, out = case.run(capsys, rows, events)
        assert code == 0, out
        labels.append(out["report"]["programmes"]["ideas"][0]["label"])
    assert labels == [None, True]


def test_two_runs_never_write_one_ledger(tmp_path, capsys) -> None:
    """A run by hand and one of the tick may meet. One is refused at once and changes nothing; afterwards everything goes on."""
    rows, events = tape("SS")
    case = Case2(tmp_path, "busy", wide())
    with forward._alone(case.run_dir):
        assert case.run(capsys, rows, events)[1]["reason_code"] == "RUN_DIRECTORY_BUSY" and not (case.run_dir / forward.LEDGER).exists()
    argv = [sys.executable, "-B", str(TOOL), *case.argv(rows, events)]
    said = [json.loads(p.communicate(timeout=120)[0].splitlines()[-1]) for p in [subprocess.Popen(argv, cwd=ROOT, stdout=subprocess.PIPE) for _ in range(3)]]
    assert "COMPLETED" in [s["status"] for s in said] and all(s["status"] == "COMPLETED" or s["reason_code"] == "RUN_DIRECTORY_BUSY" for s in said), said
    assert case.run(capsys, rows, events)[0] == 0 and [e["seq"] for e in case.ledger()] == list(range(len(case.ledger())))


def test_the_learned_map_reaches_the_next_idea(tmp_path, capsys) -> None:
    """The version that the research ledger has in use changes the probability of an idea and nothing of a standard row."""
    rows, events = tape("SSSSE")
    path = tmp_path / "choices.json"
    used = {}
    for name, labels in (("AS_ESTIMATED", [0, 0]), ("HALF_WAY_TO_EVEN", [0, 0]), (forward.learned.MAPS[2], [1, 18])):
        path.write_text(json.dumps(dict(schema_id=forward.CHOICES_SCHEMA, idea_map=name, idea_labels=labels)))
        case = Case2(tmp_path, f"map-{name}", wide())
        code, _out = case.run(capsys, rows, events, "--choices", str(path))
        assert code == 0 and [e for e in case.ledger() if e["kind"] == "RUN_INVOKED"][0]["body"]["choices"]["map"] == name
        ends = terminals(case.ledger())
        used[name] = (Decimal(ends["occurrence:o4"]["probability_used"]), ends["occurrence:o4"]["terminal_class"], ends["occurrence:o3"]["terminal_class"])
    assert used["AS_ESTIMATED"] == (Decimal("0.6"), "ATTEMPTED_INTENT", "ATTEMPTED_INTENT") and used["HALF_WAY_TO_EVEN"][0] == Decimal("0.55")
    assert used[forward.learned.MAPS[2]] == (Decimal("0.1"), "ABSTAINED_NO_TRADE", "ATTEMPTED_INTENT")
    assert Case2(tmp_path, "no-file", wide()).run(capsys, rows, events, "--choices", str(tmp_path / "missing.json"))[0] == 0  # before the first tick wrote one
    for bad in (dict(idea_map="MINE", idea_labels=[0, 0]), dict(idea_map="AS_ESTIMATED", idea_labels=[2, 1]), dict(idea_map="AS_ESTIMATED", idea_labels=[0]), dict(idea_map="AS_ESTIMATED", idea_labels=[True, 1]), dict(idea_map="AS_ESTIMATED", idea_labels=None), dict(idea_map="AS_ESTIMATED", idea_labels=[0, 0], schema_id="x")):
        path.write_text(json.dumps({"schema_id": forward.CHOICES_SCHEMA, **bad}))
        assert Case2(tmp_path, f"bad-{h(str(bad))[:8]}", wide()).run(capsys, rows, events, "--choices", str(path))[1]["reason_code"] == "CHOICES_INVALID"


# ---------------------------------------------------------------- books that nobody can trade on (S10-CAP-PAPER-BOOK-GAP-CLOSURE-01)

BID, ASK = [["0.40", "50"]], [["0.42", "50"]]
CASES = dict(EMPTY_ASK=(BID, []), EMPTY_BID=([], ASK), EMPTY_BOOK=([], []), CROSSED=([["0.43", "5"], *BID], ASK), LOCKED=([["0.42", "5"], *BID], ASK))


def quote(seconds, bids=BID, asks=ASK, market=A, tag="") -> dict:
    return dict(book(market, seconds, "0.40", "0.42"), bids=bids, asks=asks, lineage=f"synthetic:quote:{market}:{seconds}:{tag}")


def new_book() -> tuple[list, list]:
    return [["0.50", "50"]], [["0.55", "50"]]


def heal(market, seconds) -> dict:
    return dict(gap(market, seconds), kind="GAP_HEALED", lineage=f"synthetic:heal:{market}:{seconds}")


def native(item: dict) -> PaperMarketEvent:
    levels = {k: tuple(tuple(x) for x in item[k]) for k in ("bids", "asks") if k in item}
    return PaperMarketEvent(**{**item, **levels})


def told(events) -> list[str]:
    """Kind of each native event, with the name and flag that the rule wrote."""
    return [e.kind if not e.lineage.startswith("book-gap-v1:") else ":".join([e.kind, *e.lineage.split(":")[1:3]]) for e in events]


def mapped(*rows) -> list[PaperMarketEvent]:
    return list(forward.with_gaps([(native(r), True) if type(r) is dict else (native(r[0]), r[1]) for r in rows]))


def journal(case) -> list[PaperMarketEvent]:
    with PaperStore(case.run_dir / forward.PAPER) as store:
        return forward._journal(store)


def paper_state(case):
    with PaperStore(case.run_dir / forward.PAPER) as store:
        return PaperEngine.open(store).state, [(e.event_type, e.event_time_ns, e.data) for e in store.events()]


class Recorded(Case):
    """A run over a WP169 store that the native record types wrote."""
    START = int(datetime(2024, 7, 3, 9, 46, 40, tzinfo=timezone.utc).timestamp()) * S

    def __init__(self, tmp_path, name, **changes):
        first = self.START - 60 * S
        super().__init__(tmp_path, name, plan(binding_args(subject_refs=[CONDITION], allowed_market_ids=[CONDITION], decision_time_start_ns=first, decision_time_end_ns=first + 3600 * S,
                                                           created_time_ns=first - S, **changes), frozen_at_ns=first - S))
        self.market, self.frames = self.root / "market_truth.sqlite3", 0
        with MarketTruthStore(self.market):
            pass

    @staticmethod
    def clock(seconds) -> str:
        return f"2024-07-03T09:46:{Decimal(40) + Decimal(str(seconds)):09.6f}Z"

    def frame(self, seconds, *messages, stamp=None) -> None:
        self.frames += 1
        body = [dict(m, timestamp=str(1720000000000 + int(Decimal(str(seconds if stamp is None else stamp)) * 1000))) for m in messages]
        raw = mt.make_raw_envelope("WS", "polymarket:market-ws", f"ws:00000000-0000-4000-8000-000000000000:frame:{self.frames}", self.clock(seconds),
                                   json.dumps(body).encode(), occurrence_sequence=self.frames)
        rows = mt.normalize_websocket_message(raw, book_readiness={"7": True})
        assert all(r.status == "ACCEPTED" for r in rows), rows
        with MarketTruthStore(self.market) as store:
            store.append(raw, rows)

    def book(self, seconds, bids=BID, asks=ASK, market=CONDITION, stamp=None) -> None:
        side = lambda levels: [dict(price=p, size=q) for p, q in levels]  # noqa: E731
        self.frame(seconds, dict(event_type="book", asset_id="7", market=market, bids=side(bids), asks=side(asks)), stamp=stamp)

    def change(self, seconds, *changes) -> None:
        self.frame(seconds, dict(event_type="price_change", market=CONDITION, price_changes=[dict(asset_id="7", side=s, price=p, size=q) for s, p, q in changes]))

    def native_gap(self, seconds, state, asset="7") -> None:
        with MarketTruthStore(self.market) as store:
            store.mark_gap(asset, state, "DISCONNECT", self.clock(seconds))

    def rows(self, *times, fair="0.90") -> list[dict]:
        ns = lambda t: self.START + int(Decimal(str(t)) * S)  # noqa: E731
        return [dict(occurrence_id=f"occurrence:r{t}", market_id=CONDITION, asset_id="7", fair_value=fair, source_time_ns=ns(t) - S // 2, decision_time_ns=ns(t)) for t in times]

    def go(self, capsys, rows, *extra) -> tuple[int, dict]:
        candidates, _replay = self.files(rows, [])
        return cli(capsys, "run", "--plan", str(self.plan), "--candidates", str(candidates), "--run-dir", str(self.run_dir), "--max-decisions", "50", "--market-truth-store", str(self.market), *extra)

    def verify_source(self, capsys) -> tuple[int, dict]:
        return cli(capsys, "verify", "--plan", str(self.plan), "--run-dir", str(self.run_dir), "--market-truth-store", str(self.market))


def ends(case) -> dict:
    return {k.split(":")[1]: v.get("reason") or v["terminal_class"] for k, v in terminals(case.ledger()).items()}


def refused(code_and_out) -> str:
    code, out = code_and_out
    assert code == 1 and out["status"] == "REJECTED", out
    return out["reason_code"]


def test_a_book_nobody_can_trade_on_is_a_named_gap_and_corrupt_data_refuses(tmp_path, capsys) -> None:
    from src.paper_trading.models import PaperTradingError, validate_market_event
    good = quote(1)
    for reason, (bids, asks) in CASES.items():
        for whole, flag in ((True, "SNAPSHOT"), (False, "CHANGE")):
            bad = native(quote(2, bids, asks))
            (first, one) = mapped(good, (quote(2, bids, asks), whole))
            assert first == native(good) and (one.kind, one.lineage) == ("GAP_OPEN", f"book-gap-v1:{reason}:{flag}:{bad.lineage}")
            assert (one.market_id, one.asset_id, one.event_time_ns, one.receive_time_ns, one.bids, one.asks) == (bad.market_id, bad.asset_id, bad.event_time_ns, bad.receive_time_ns, bad.bids, bad.asks)
        case = Case(tmp_path, reason, plan())  # the four cases of D009 and the two one-sided ones, each run three times with waiting decisions
        for _attempt in range(3):
            code, out = case.run(capsys, [cand(f"w{t}", A, t, "0.90") for t in (3, 4, 6)], [good, quote(2, bids, asks), quote(5)])
            assert code == 0 and ends(case) == dict(w3="GAPPED_BOOK", w4="GAPPED_BOOK", w6="ATTEMPTED_INTENT"), out
        assert case.verify(capsys)[0] == 0 and kinds(case.ledger()).count("STARTED") == 3
    # One frame that ends well is a gap for a moment, and it ends in the same moment.
    frame = [quote(2, *CASES["CROSSED"], tag="a"), quote(2, CASES["CROSSED"][0], [], tag="b"), quote(2, CASES["CROSSED"][0], [["0.45", "5"]], tag="c")]
    assert told(mapped(good, *frame)) == ["BOOK", "GAP_OPEN:CROSSED:SNAPSHOT", "GAP_OPEN:EMPTY_ASK:SNAPSHOT", "BOOK", "GAP_HEALED:HEALED:SNAPSHOT", "BOOK:MARK:SNAPSHOT"]
    # Nothing is left out or made up: healthy rows, also other kinds, pass as they are.
    healthy = [good, quote(2, tag="b"), trade(A, 3, "SELL", "0.40", "5"), quote(3, market=B), resolution(A, 4, A), dict(gap(A, 5), asset_id=None)]
    assert mapped(*healthy) == [native(x) for x in healthy]
    # What native validation takes is usable, and the other way round; only a winner on a book is refused here and not there.
    texts = ("0", "0.40", "0.400", "1", "1.01", "-0.1", "NaN", "x", "", 0.4, None)
    sides = [[[p, q]] for p in texts for q in ("5", "0", "-1", "NaN")] + [[["0.40", "1"], ["0.40", "2"]], [["0.40", "2"], ["0.40", "1"]], [["0.40", "2"], ["0.30", "1"]], [["0.30", "1"], ["0.40", "2"]], [["0.40"]], [["0.40", "1", "1"]], ["0.40"], [5]]
    seen = set()
    for side in sides:
        for item in (quote(1, side, [["0.99", "1"]]), quote(1, [["0.01", "1"]], side)):
            event = PaperMarketEvent(**{**item, "bids": tuple(item["bids"]), "asks": tuple(item["asks"])})
            try:
                validate_market_event(event)
                valid = True
            except PaperTradingError:
                valid = False
            try:
                mine = forward.untradeable(event)
            except forward.ForwardStop as stop:
                mine = str(stop)
            seen.add(mine)
            assert valid == (mine is None), (side, mine)
    assert seen == {None, "MARKET_EVENT_INVALID", "CROSSED"}
    other = dict(quote(2, tag="x"), market_id=B)
    corrupt = [quote(2, [["1.2", "5"]], []), quote(2, [], [["0.42", "0"]]), quote(2, [["0.30", "5"], ["0.40", "5"]], []), quote(2, [["0.40", "5"]], [["0.50", "1"], ["0.45", "1"]]), dict(quote(2), asset_id=None),
               dict(quote(2), winner_asset_id=yes(A)), dict(quote(2), side="BUY"), dict(quote(2), price="0.4"), dict(quote(2), size="1"), other, dict(gap(A, 2), market_id=B), dict(heal(A, 2), market_id=B), dict(quote(2), kind="QUOTE"),
               dict(quote(2), kind=["BOOK"]), dict(quote(2), kind={}), dict(quote(2), lineage="\ud800"), dict(trade("\ud800", 2, "SELL", "0.4", "5")), dict(resolution(A, 2, "\ud800")), dict(gap(A, 2), side="\ud800"),
               dict(resolution(A, 2, A), winner_asset_id=json.loads("[" * 900 + "]" * 900)), dict(resolution(A, 2, A), winner_asset_id=5),
               dict(quote(2), receive_time_ns=2 ** 63), dict(quote(2), lineage="book-gap-v1:EMPTY_ASK:SNAPSHOT:x"), dict(quote(2), lineage=""), dict(trade(A, 2, "SELL", "1.5", "5")), dict(quote(2), market_id="")]
    for n, item in enumerate(corrupt):
        for whole in (True, False):
            with pytest.raises(forward.ForwardStop, match="^MARKET_EVENT_INVALID$"):
                mapped(good, (item, whole))
        case = Case(tmp_path, f"corrupt{n}", plan())
        assert refused(case.run(capsys, [cand("x", A, 3, "0.90")], [good, item])) == "MARKET_EVENT_INVALID" and kinds(case.ledger()) == ["PLAN_FROZEN"]
    with pytest.raises(forward.ForwardStop, match="^MARKET_EVENT_INVALID$"):  # the paper store would leave the second one out
        mapped(good, good)
    assert told(mapped(good, dict(good, receive_time_ns=at(2)))) == ["BOOK", "BOOK"]
    assert mapped(quote(1, market=B), dict(gap(A, 2), market_id="market:unknown"), quote(3))[1].market_id == "market:unknown"  # the reader names no market before the first row of an asset


def test_a_gap_ends_only_with_a_new_trusted_book(tmp_path, capsys) -> None:
    from itertools import product
    empty, crossed, fine = lambda t: quote(t, BID, []), lambda t: quote(t, *CASES["CROSSED"]), quote
    change = lambda row: (row, False)  # noqa: E731
    opened, healed, mark = "GAP_OPEN", "GAP_HEALED:HEALED:", "BOOK:MARK:"
    table = [  # rows -> native events, written by hand from the table of the rule
        ([fine(1), empty(2), change(fine(3))], ["BOOK", "GAP_OPEN:EMPTY_ASK:SNAPSHOT", "BOOK", healed + "CHANGE", mark + "CHANGE"]),
        ([fine(1), change(crossed(2)), change(fine(3)), change(empty(4)), fine(5)], ["BOOK", "GAP_OPEN:CROSSED:CHANGE", "GAP_OPEN:AWAITING_SNAPSHOT:CHANGE", "GAP_OPEN:EMPTY_ASK:CHANGE", "BOOK", healed + "SNAPSHOT", mark + "SNAPSHOT"]),
        ([fine(1), change(crossed(2)), empty(3), change(fine(4))], ["BOOK", "GAP_OPEN:CROSSED:CHANGE", "GAP_OPEN:EMPTY_ASK:SNAPSHOT", "BOOK", healed + "CHANGE", mark + "CHANGE"]),
        ([fine(1), change(empty(2)), change(empty(3)), change(fine(4))], ["BOOK", "GAP_OPEN:EMPTY_ASK:CHANGE", "GAP_OPEN:EMPTY_ASK:CHANGE", "BOOK", healed + "CHANGE", mark + "CHANGE"]),
        ([fine(1), gap(A, 2), fine(3), heal(A, 3)], ["BOOK", opened, "BOOK", "GAP_HEALED", mark + "SNAPSHOT"]),
        ([fine(1), gap(A, 2), fine(3), fine(4)], ["BOOK", opened, "BOOK", "BOOK"]),  # a book that looks good ends no gap of the source
        ([fine(1), gap(A, 2), heal(A, 3), change(fine(4)), fine(5)], ["BOOK", opened, "GAP_OPEN:HEAL_HELD:SNAPSHOT", "GAP_OPEN:AWAITING_SNAPSHOT:CHANGE", "BOOK", healed + "SNAPSHOT", mark + "SNAPSHOT"]),
        ([fine(1), gap(A, 2), fine(3), heal(A, 4), change(fine(5))], ["BOOK", opened, "BOOK", "GAP_OPEN:HEAL_HELD:SNAPSHOT", "BOOK", healed + "CHANGE", mark + "CHANGE"]),
        ([fine(1), gap(A, 2), change(fine(3)), heal(A, 3)], ["BOOK", opened, "GAP_OPEN:AWAITING_SNAPSHOT:CHANGE", "GAP_OPEN:HEAL_HELD:SNAPSHOT"]),
        ([fine(1), gap(A, 1), heal(A, 1)], ["BOOK", opened, "GAP_OPEN:HEAL_HELD:SNAPSHOT"]),  # that book is from before the gap
        ([fine(1), gap(A, 2), empty(3), heal(A, 3), fine(4)], ["BOOK", opened, "GAP_OPEN:EMPTY_ASK:SNAPSHOT", "GAP_OPEN:HEAL_HELD:SNAPSHOT", "BOOK", healed + "SNAPSHOT", mark + "SNAPSHOT"]),
        ([fine(1), empty(2), gap(A, 3), fine(4), heal(A, 4)], ["BOOK", "GAP_OPEN:EMPTY_ASK:SNAPSHOT", opened, "BOOK", "GAP_HEALED", mark + "SNAPSHOT"]),
        ([fine(1), empty(2), heal(A, 3), fine(4)], ["BOOK", "GAP_OPEN:EMPTY_ASK:SNAPSHOT", "GAP_OPEN:HEAL_HELD:SNAPSHOT", "BOOK", healed + "SNAPSHOT", mark + "SNAPSHOT"]),
        ([fine(1), heal(A, 2), gap(A, 3), gap(A, 4), heal(A, 5), heal(A, 6)], ["BOOK", "GAP_HEALED", opened, opened, "GAP_OPEN:HEAL_HELD:SNAPSHOT", "GAP_OPEN:HEAL_HELD:SNAPSHOT"]),
        ([empty(2), trade(A, 3, "SELL", "0.40", "5"), quote(4, market=B), resolution(A, 5, A), fine(6)], ["GAP_OPEN:EMPTY_ASK:SNAPSHOT", "TRADE", "BOOK", "RESOLUTION", "BOOK", healed + "SNAPSHOT", mark + "SNAPSHOT"]),
        ([dict(gap(A, 1), asset_id=None), dict(heal(A, 2), asset_id=None)], [opened, "GAP_HEALED"]),  # a gap of no asset is given on
        ([dict(quote(1), asset_id=A + "-no"), empty(2), dict(quote(3), asset_id=A + "-no")], ["BOOK", "GAP_OPEN:EMPTY_ASK:SNAPSHOT", "BOOK"]),  # the other side of one market goes on
    ]
    for rows, wanted in table:
        assert told(mapped(*rows)) == wanted
        case = Case(tmp_path, f"table{len(list(tmp_path.iterdir()))}", plan())  # and the real engine is gapped exactly after an unfinished gap
        events, folded = mapped(*rows), {}
        for event in events:
            if event.kind in ("GAP_OPEN", "GAP_HEALED") and event.asset_id:
                folded[event.asset_id] = event.kind == "GAP_OPEN"
        if all(type(r) is dict for r in rows):
            assert case.run(capsys, [], [dict(r) for r in rows])[0] == 0 and paper_state(case)[0].gapped_assets == tuple(sorted(k for k, v in folded.items() if v)), rows
    # The price after a gap is the one of the new book, never the one of the last book before it.
    new = quote(3, [["0.50", "1"]], [["0.55", "1"]])
    for rows in ([fine(1), empty(2), new], [fine(1), gap(A, 2), new, heal(A, 3)]):
        assert [(e.bids, e.asks) for e in mapped(*rows)[-1:]] == [(native(new).bids, native(new).asks)]
        assert mapped(*rows)[-2].bids == () or mapped(*rows)[-2].kind == "BOOK"
    # Every sequence of at most four rows: gapped exactly while a gap of either kind is open, by a second small count of both kinds.
    makers = dict(U=lambda t: (quote(t, tag="u"), True), u=lambda t: (quote(t, tag="u"), False), E=lambda t: (empty(t), True), e=lambda t: (empty(t), False), X=lambda t: (crossed(t), True), x=lambda t: (crossed(t), False),
                  O=lambda t: (gap(A, t), True), H=lambda t: (heal(A, t), True), T=lambda t: (trade(A, t, "SELL", "0.40", "5"), True))
    count = 0
    for length in range(1, 5):
        for word in product(makers, repeat=length):
            for same_time in (False, True):
                rows = [(native(r), w) for n, k in enumerate(word) for r, w in (makers[k](3 if same_time else n + 1),)]
                rows = [(forward.replace(r, lineage=f"{r.lineage}:{n}"), w) for n, (r, w) in enumerate(rows)]
                events = list(forward.with_gaps(rows))
                engine, source, own, trusts, fresh = False, False, False, True, False
                for event in events:
                    engine = {"GAP_OPEN": True, "GAP_HEALED": False}.get(event.kind, engine)
                for n, k in enumerate(word):
                    if k in "Uu" and (k == "U" or trusts):
                        own, trusts, fresh = False, True, True
                    elif k in "EeXxu":
                        own, fresh, trusts = True, False, k == "E" or trusts and k in "eu"
                    elif k == "O":
                        source, trusts = True, False
                    elif k == "H" and (source or own):
                        now = source and not own and trusts and fresh and same_time
                        source, own, fresh = False, not now, fresh and now
                assert engine == (source or own), (word, same_time)
                assert list(forward.with_gaps(forward.source_rows(events))) == events and [r for r, _w in forward.source_rows(events)] == [r for r, _w in rows], (word, same_time)
                count += 1
    assert count == 2 * (9 + 9 ** 2 + 9 ** 3 + 9 ** 4)


def test_nothing_uses_a_book_from_before_a_gap(tmp_path, capsys) -> None:
    new = new_book()
    late = binding_args(latency_ns=S)

    def go(name, rows, events, *extra, binding=late):
        case = Case(tmp_path, name, plan(binding))
        code, out = case.run(capsys, rows, events, *extra)
        assert code == 0 and case.verify(capsys)[0] == 0, out
        state, log = paper_state(case)
        assert out["report"]["market_gaps"]["gapped_assets"] == list(state.gapped_assets) and not set(dict(state.marks)) & set(state.gapped_assets)
        return case, state, log, out["report"]
    why = lambda log: [d["reason"] for t, _at, d in log if t == "ORDER_CANCELLED"]  # noqa: E731
    used = lambda log: [d["market_truth_lineage"] for t, _at, d in log if t == "ORDER_ARRIVAL_REFERENCE"]  # noqa: E731
    buy = [cand("buy", A, 2, "0.90")]
    # The order waits when the gap opens and arrives before, in or at the end of the gap; the next book has another price.
    for bad in ([quote("2.5", BID, [])], [gap(A, "2.5")], [quote("3.5", BID, [])], [gap(A, "3.5")]):
        end = [quote(4, *new)] + ([heal(A, 4)] if bad[0]["kind"] == "GAP_OPEN" else [])
        case, state, log, _report = go(f"wait{bad[0]['kind']}{bad[0]['receive_time_ns']}", buy, [quote(1), *bad, *end, quote(5, *new), trade(A, 6, "SELL", "0.50", "5")])
        assert ends(case) == {"buy": "ATTEMPTED_INTENT"} and why(log) == ["MARKET_STATE_UNAVAILABLE"] and not state.fills and not used(log) and state.account.reserved_cash == "0"
        # Without a new book the order ends too, and no price is given.
        case, state, log, _report = go(f"open{bad[0]['kind']}{bad[0]['receive_time_ns']}", buy, [quote(1), *bad], "--finish-time-ns", str(at(5)))
        assert why(log) == ["MARKET_STATE_UNAVAILABLE"] and not state.fills and state.gapped_assets == (yes(A),) and state.marks == ()
    # An order that arrives after the gap, or in the moment of its end, fills from the new book.
    for over in ("2.6", "3"):
        for bad, end in ((quote("2.2", BID, []), []), (gap(A, "2.2"), [heal(A, over)])):
            _case, state, log, _report = go(f"after{over}{bad['kind']}", buy, [quote(1), bad, quote(over, *new), *end, quote(5, *new)])
            assert [f.price for f in state.fills] == ["0.55"] and used(log)[0].startswith("book-gap-v1:MARK:") or over == "3" and [f.price for f in state.fills] == ["0.55"]
    # A decision takes only what was received strictly before it. In the moment of the gap the order goes out, and it does not fill.
    bad = quote(2, BID, [])
    case, state, log, _report = go("cutoff", [cand("same", A, 2, "0.90")], [quote(1), bad, quote(4, *new), quote(5, *new)])
    assert ends(case) == {"same": "ATTEMPTED_INTENT"} and not state.fills and why(log) == ["MARKET_STATE_UNAVAILABLE"]
    case, _state, _log, _report = go("cutoff2", [cand("next", A, "2.000000001", "0.90")], [quote(1), bad])  # the old quote is young enough and still not used
    assert ends(case) == {"next": "GAPPED_BOOK"}
    case, _state, _log, _report = go("never", [cand("n", A, 3, "0.90"), cand("m", B, "3.1", "0.90")], [quote(2, [], [])])
    assert ends(case) == {"n": "GAPPED_BOOK", "m": "NO_BOOK"}
    # A held position stays held without a price; its exit waits, does not fill and is free again. Risk lets no other order pass meanwhile.
    fast = [quote(1), quote("3.1"), quote("4.9")]
    exits = [*buy, cand("exit", A, 5, "0.10")]
    case, state, log, report = go("sell", [*exits, cand("other", B, "5.8", "0.90")], [*fast, quote("5.5", [], ASK), quote("5.6", market=B)])
    assert ends(case) == dict(buy="ATTEMPTED_INTENT", exit="ATTEMPTED_INTENT", other="ATTEMPTED_INTENT") and [(p.asset_id, p.quantity) for p in state.account.positions] == [(yes(A), "10")]
    assert report["outcomes"]["unrealized"] == "UNKNOWN" and report["market_gaps"]["positions_without_price"] == [yes(A)] and report["funnel"]["risk_denied"] == 1
    case, state, log, report = go("sell2", exits, [*fast, quote("5.5", [], ASK), quote(7, *new), quote(8, *new)])
    assert len(state.fills) == 1 and why(log) == ["MARKET_STATE_UNAVAILABLE"] and report["outcomes"]["unrealized"] != "UNKNOWN" and report["market_gaps"]["positions_without_price"] == []
    # Its end is known: the position is settled in the gap.
    case, state, _log, report = go("settled", buy, [*fast, quote("5.5", [], ASK), resolution(A, 6, yes(A))])
    assert state.account.positions == () and report["outcomes"]["realized"] == "5.716" and report["outcomes"]["unsettled_positions"] == []
    # A markout whose moment lies in a gap stays unknown; after it, it comes from the new book.
    marked = binding_args(latency_ns=S, markout_horizon_ns=2 * S)
    for name, end, status in (("in", "5.5", "MARKET_DATA_UNAVAILABLE"), ("after", "4.5", "AVAILABLE")):
        _case, state, _log, _report = go(f"markout{name}", buy, [quote(1), quote("3.1"), quote(4, BID, []), quote(end, *new), quote(6, *new)], binding=marked)
        assert [m.status for m in state.markouts] == [status] and (state.orders[0].markout_lineage or "").startswith("book-gap-v1:MARK:") == (name == "after")
    # A passive order takes nothing from trades in the gap, keeps what it had and ends with the next book.
    resting = binding_args(execution_mode="PASSIVE_MAKER", latency_ns=S, order_ttl_ns=60 * S)
    start = [quote(1), trade(A, "3.1", "SELL", "0.40", "54")]
    for bad in (quote("3.5", BID, []), gap(A, "3.5")):
        end = [heal(A, 5)] if bad["kind"] == "GAP_OPEN" else []
        _case, state, log, _report = go(f"passive{bad['kind']}", buy, [*start, bad, trade(A, 4, "SELL", "0.40", "50"), quote(5, *new), *end, trade(A, 6, "SELL", "0.40", "50")], binding=resting)
        assert [f.quantity for f in state.fills] == ["4"] and why(log) == ["MARKET_STATE_UNAVAILABLE"] and state.account.reserved_cash == "0"
    _case, state, _log, _report = go("passiveopen", buy, [*start, trade(A, 4, "SELL", "0.40", "50")], binding=resting)  # without the gap that trade fills the rest
    assert sum(Decimal(f.quantity) for f in state.fills) == 10
    # A passive sale in a gap: the position stays.
    held = [quote(1), trade(A, "3.1", "SELL", "0.40", "60"), quote("3.2"), quote("4.9")]
    for bad, sold in (([quote("6.1", [], ASK)], 1), ([], 2)):
        _case, state, _log, _report = go(f"passivesell{sold}", [*buy, cand("exit", A, 5, "0.10")], [*held, *bad, trade(A, 7, "BUY", "0.42", "60")], binding=resting)
        assert len(state.fills) == sold and [p.quantity for p in state.account.positions if Decimal(p.quantity)] == ["10"] * (2 - sold)
        assert _report["market_gaps"]["positions_without_price"] == [yes(A)] * (2 - sold)
    # An asset that was sold out misses no price.
    _case, state, _log, report = go("soldout", [*buy, cand("exit", A, 5, "0.10")], [*fast, quote("6.1"), quote("6.5", [], ASK)])
    assert len(state.fills) == 2 and report["market_gaps"]["gapped_assets"] == [yes(A)] and report["market_gaps"]["positions_without_price"] == []
    short = binding_args(execution_mode="PASSIVE_MAKER", latency_ns=S, order_ttl_ns=2 * S)
    _case, state, _log, _report = go("expired", buy, [quote(1), quote("3.5", BID, []), quote(6, BID, [], tag="again")], binding=short)
    assert [o.status for o in state.orders] == ["EXPIRED"] and state.account.reserved_cash == "0"


def test_a_recorded_store_with_untradeable_books_runs_to_a_report(tmp_path, capsys) -> None:
    one = Recorded(tmp_path, "one")
    one.book(0)
    one.change(1, ("SELL", "0.42", "0"))  # the last level goes
    one.change(2, ("SELL", "0.44", "5"))
    one.book(3, [], ASK)
    one.book(4, [], [])
    one.book(5)
    one.native_gap(6, "OPEN")
    one.book(7)
    one.native_gap(7, "HEALED")
    before = sha_file(one.market)
    code, out = one.go(capsys, one.rows("0.5", "1.5", "2.5", "3.5", "4.5", "5.5", "6.5", "7.5"))
    assert code == 0, out
    assert ends(one) == {"r0.5": "ATTEMPTED_INTENT", "r1.5": "GAPPED_BOOK", "r2.5": "ATTEMPTED_INTENT", "r3.5": "GAPPED_BOOK", "r4.5": "GAPPED_BOOK", "r5.5": "ATTEMPTED_INTENT", "r6.5": "GAPPED_BOOK", "r7.5": "ATTEMPTED_INTENT"}
    assert [o.status for o in paper_state(one)[0].orders] == ["CANCELLED", "CANCELLED", "CANCELLED", "OPEN"]  # each of them waited when the next gap opened
    healed = lambda flag: ["BOOK", f"GAP_HEALED:HEALED:{flag}", f"BOOK:MARK:{flag}"]  # noqa: E731
    assert told(journal(one)) == ["BOOK", "GAP_OPEN:EMPTY_ASK:CHANGE", *healed("CHANGE"), "GAP_OPEN:EMPTY_BID:SNAPSHOT", "GAP_OPEN:EMPTY_BOOK:SNAPSHOT", *healed("SNAPSHOT"), "GAP_OPEN", "BOOK", "GAP_HEALED", "BOOK:MARK:SNAPSHOT"]
    assert one.verify(capsys)[1]["report"] == out["report"] == one.verify_source(capsys)[1]["report"] and sha_file(one.market) == before
    assert out["report"]["market_gaps"] == dict(rule="s10-paper-book-gap-v1", added_by_reason=dict(dict.fromkeys(forward.GAP_REASONS, 0), EMPTY_ASK=1, EMPTY_BID=1, EMPTY_BOOK=1), source_gaps=1, gapped_assets=[], positions_without_price=[])
    # A heal without its book, a gap that stays open, and both causes at once.
    two = Recorded(tmp_path, "two")
    two.book(0)
    two.native_gap(1, "OPEN")
    two.native_gap(2, "HEALED")
    two.change(3, ("SELL", "0.41", "5"))
    two.book(4, BID, [])
    two.native_gap(4, "OPEN")
    two.book(5)
    assert two.go(capsys, two.rows("1.5", "2.5", "3.5", "4.5", "5.5"))[0] == 0 and set(ends(two).values()) == {"GAPPED_BOOK"}
    assert told(journal(two)) == ["BOOK", "GAP_OPEN", "GAP_OPEN:HEAL_HELD:SNAPSHOT", "GAP_OPEN:AWAITING_SNAPSHOT:CHANGE", "GAP_OPEN:EMPTY_ASK:SNAPSHOT", "GAP_OPEN", "BOOK"]
    # A heal later than its new book waits for the next whole book. Two assets lose their source in one moment.
    three = Recorded(tmp_path, "three")
    three.book(0)
    three.native_gap(1, "OPEN")
    three.native_gap(1, "OPEN", "8")
    three.book(2)
    three.native_gap(3, "HEALED")
    assert three.go(capsys, three.rows("3.5"))[0] == 0 and ends(three) == {"r3.5": "GAPPED_BOOK"}
    three.book(4)
    assert three.go(capsys, three.rows("3.5", "4.5"))[0] == 0 and ends(three)["r4.5"] == "ATTEMPTED_INTENT"
    assert told(journal(three)) == ["BOOK", "GAP_OPEN", "GAP_OPEN", "BOOK", "GAP_OPEN:HEAL_HELD:SNAPSHOT", *healed("SNAPSHOT")]
    # A whole book that comes while the store is read is still a whole book: its flag is asked for after the rows.
    racing, first_read = Recorded(tmp_path, "racing"), forward.Wp169ReadOnlyTail.read_new
    racing.book(0)
    racing.book(1, *CASES["CROSSED"])

    def slow(self, *, limit):
        if racing.frames == 2:
            racing.book(2)
        return first_read(self, limit=limit)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(forward.Wp169ReadOnlyTail, "read_new", slow)
        code, out = racing.go(capsys, [])
        assert code == 0, out
    assert told(journal(racing))[-4:] == ["GAP_OPEN:CROSSED:SNAPSHOT", *healed("SNAPSHOT")] and racing.verify_source(capsys)[0] == 0
    # A gap row that is read before an earlier observation refuses too, and the next run reads both.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(forward.Wp169ReadOnlyTail, "read_new", lambda self, *, limit: tuple(sorted(first_read(self, limit=limit), key=lambda e: not e.lineage.startswith("wp169-gap:"))))
        late = Recorded(tmp_path, "late")
        late.book(0)
        late.native_gap(1, "OPEN")
        assert refused(late.go(capsys, late.rows(2))) == "MARKET_EVENT_ORDER_INVALID" and kinds(late.ledger()) == ["PLAN_FROZEN"]
    assert late.go(capsys, late.rows(2))[0] == 0
    # A gap row before an observation of its time means a store in the middle of a write.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(forward.Wp169ReadOnlyTail, "read_new", lambda self, *, limit: tuple(sorted(first_read(self, limit=limit), key=lambda e: (e.receive_time_ns, not e.lineage.startswith("wp169-gap:")))))
        early = Recorded(tmp_path, "early")
        early.book(0)
        early.native_gap(1, "OPEN")
        early.book(1, stamp=1)
        assert refused(early.go(capsys, early.rows(2))) == "WP169_READ_INCOMPLETE" and kinds(early.ledger()) == ["PLAN_FROZEN"]
    assert early.go(capsys, early.rows(2))[0] == 0
    broken = Recorded(tmp_path, "broken")
    broken.book(0)
    with closing(sqlite3.connect(broken.market)) as db:
        db.execute("DROP TABLE normalized_occurrences")
        db.commit()
    for _attempt in range(3):
        assert refused(broken.go(capsys, broken.rows(2))).startswith("WP169_") and kinds(broken.ledger()) == ["PLAN_FROZEN"]


def test_a_run_in_parts_or_after_a_stop_gives_the_same_events(tmp_path, capsys, monkeypatch) -> None:
    steps = [lambda c: c.book(0), lambda c: c.change(1, ("SELL", "0.42", "0")), lambda c: c.change(2, ("SELL", "0.44", "5")), lambda c: c.native_gap(3, "OPEN"), lambda c: c.book(4),
             lambda c: c.native_gap(4, "HEALED"), lambda c: c.book(5, BID, []), lambda c: c.book(6), lambda c: c.book(7, stamp=6), lambda c: c.book(8, stamp=6)]  # the last three rows are one observation, sent again
    whole = Recorded(tmp_path, "whole")
    for step in steps:
        step(whole)
    assert whole.go(capsys, whole.rows("6.5"))[0] == 0
    wanted = journal(whole)
    assert len({e.lineage for e in wanted if e.kind == "BOOK" and not e.lineage.startswith("book-gap")}) == 4 and told(wanted)[-2:] == ["BOOK", "BOOK"]
    parts = Recorded(tmp_path, "parts")
    for n, step in enumerate(steps):
        step(parts)
        assert parts.go(capsys, [], "--max-market-events", "1")[0] == 0 and journal(parts) == wanted[:len(journal(parts))], n
        assert parts.go(capsys, [])[0] == 0 and parts.verify_source(capsys)[0] == 0
    assert journal(parts) == wanted
    limited = Recorded(tmp_path, "limited")
    for step in steps[:3]:
        step(limited)
    assert refused(limited.go(capsys, [], "--max-market-events", "2")) == "WP169_READ_INCOMPLETE" and limited.go(capsys, [], "--max-market-events", "3")[0] == 0
    # A real stop at every event of the journal, then one more run.
    process = PaperEngine.process_market_event
    for stop in range(len(wanted)):
        case, left = Recorded(tmp_path, f"stop{stop}"), [stop]
        for step in steps:
            step(case)

        def dies(self, event):
            if not left[0]:
                raise RuntimeError("SIMULATED_CRASH")
            left[0] -= 1
            process(self, event)
        with monkeypatch.context() as m:
            m.setattr(PaperEngine, "process_market_event", dies)
            with pytest.raises(RuntimeError):
                case.go(capsys, case.rows("8.5"))
        assert len(journal(case)) == stop
        code, out = case.go(capsys, case.rows("8.5", "8.6"))
        assert code == 0 and journal(case) == wanted and case.verify_source(capsys)[0] == 0, out
        assert ends(case) == {"r8.5": "NO_COMMITTED_NATIVE_INTENT", "r8.6": "ATTEMPTED_INTENT"}
    # A history that changed, lost its end or has other times refuses, and nothing is written.
    files = lambda c: {n: sha_file(c.run_dir / n) for n in (forward.LEDGER, forward.PAPER, forward.REPORT)}  # noqa: E731
    for name, own in (("shorter", steps[:6]), ("changed", [steps[0], lambda c: c.book(1, [], ASK), *steps[2:]]), ("later", [steps[0], lambda c: c.change("1.5", ("SELL", "0.42", "0")), *steps[2:]]),
                      ("reordered", [steps[0], lambda c: c.change(1, ("SELL", "0.44", "5")), lambda c: c.change(2, ("SELL", "0.42", "0")), *steps[3:]])):
        other = Recorded(tmp_path, name)
        for step in own:
            step(other)
        before, kept = files(parts), parts.market
        parts.market = other.market
        assert refused(parts.go(capsys, [])) == refused(parts.verify_source(capsys)) == "WP169_HISTORY_CHANGED" and files(parts) == before
        parts.market = kept
    with PaperStore(parts.run_dir / forward.PAPER) as store:  # after a crash, an event that the store never held
        PaperEngine.open(store).process_market_event(forward.replace(wanted[0], lineage="foreign:row", event_time_ns=parts.START + 9 * S, receive_time_ns=parts.START + 9 * S))
    for reason in ("PAPER_STORE_FOREIGN", "WP169_HISTORY_CHANGED"):  # a finished run knows its own end; without that end the store decides
        before = files(parts)
        assert refused(parts.go(capsys, [])) == reason and files(parts) == before
        ledger = parts.run_dir / forward.LEDGER
        ledger.write_bytes(b"".join(ledger.read_bytes().splitlines(keepends=True)[:-1]))
    # Replay files: with every row again or only with new ones; a row that somebody else wrote after a crash refuses.
    rows = [quote(1), quote(2, BID, []), quote(3), gap(A, 4), quote(5), heal(A, 5), quote(6, *CASES["CROSSED"]), quote(7)]
    full = Case(tmp_path, "full", plan())
    assert full.run(capsys, [], rows)[0] == 0
    for name, second_file in (("again", rows), ("only", rows[3:])):
        case = Case(tmp_path, name, plan())
        assert case.run(capsys, [], rows[:3])[0] == 0 and case.run(capsys, [], second_file)[0] == 0 and journal(case) == journal(full)
    assert refused(case.run(capsys, [], rows, label="IMPORTED_UNVERIFIED")) == "MARKET_SOURCE_CHANGED"
    for name, lineage, reason in (("foreign", "foreign:row", "PAPER_STORE_FOREIGN"), ("made", "book-gap-v1:MARK:SNAPSHOT:foreign:row", "PAPER_STORE_FOREIGN"), ("odd", "book-gap-v1:OTHER:SNAPSHOT:x", "GAP_RULE_INVALID")):
        case, left = Case(tmp_path, name, plan()), [3]
        with monkeypatch.context() as m:
            m.setattr(PaperEngine, "process_market_event", dies)
            left[0] = 3
            with pytest.raises(RuntimeError):
                case.run(capsys, [], rows)
        with PaperStore(case.run_dir / forward.PAPER) as store:
            PaperEngine.open(store).process_market_event(native(dict(quote(3, tag="f"), lineage=lineage)))
        before = [sha_file(case.run_dir / n) for n in (forward.LEDGER, forward.PAPER)]
        assert refused(case.run(capsys, [], rows)) == reason and [sha_file(case.run_dir / n) for n in (forward.LEDGER, forward.PAPER)] == before


def rewritten(case, change) -> None:
    """Edit the first entry of a ledger and compute every hash again."""
    prev, lines = None, []
    for entry in case.ledger():
        body = dict(entry["body"])
        if entry["seq"] == 0:
            change(body)
        prev_hash = forward._entry_hash(entry["seq"], prev, entry["kind"], body)
        lines.append(forward.canonical(dict(seq=entry["seq"], prev=prev, kind=entry["kind"], body=body, hash=prev_hash)) + b"\n")
        prev = prev_hash
    (case.run_dir / forward.LEDGER).write_bytes(b"".join(lines))


def test_a_changed_gap_is_refused_by_cold_verification(tmp_path, capsys, monkeypatch) -> None:
    """Each forged directory is written by the real runner with a wrong rule, so that every hash chain in it is right."""
    rule = forward.with_gaps
    named = lambda e, name: e.lineage.startswith(f"book-gap-v1:{name}:")  # noqa: E731
    swap = lambda name, **new: lambda events: [forward.replace(e, **{k: v(e) if callable(v) else v for k, v in new.items()}) if named(e, name) else e for e in events]  # noqa: E731
    later = lambda name: lambda events: [x for e in events for x in ([e, forward.replace(e, event_time_ns=e.event_time_ns + 1)] if named(e, name) else [e])]  # noqa: E731

    def early(events):
        at_gap = next(n for n, e in enumerate(events) if named(e, "EMPTY_ASK"))
        old = events[at_gap - 1]
        return [*events[:at_gap + 1], forward.replace(old, kind="GAP_HEALED", lineage="book-gap-v1:HEALED:SNAPSHOT:" + old.lineage, bids=(), asks=(), receive_time_ns=events[at_gap].receive_time_ns), *events[at_gap + 1:]]
    forged = dict(reason=swap("EMPTY_ASK", lineage=lambda e: e.lineage.replace("EMPTY_ASK", "EMPTY_BID")), levels=swap("EMPTY_ASK", bids=()), no_mark=lambda ev: [e for e in ev if not named(e, "MARK")],
                  no_heal=lambda ev: [e for e in ev if not named(e, "HEALED")], no_heal_no_mark=lambda ev: [e for e in ev if not named(e, "HEALED") and not named(e, "MARK")], twice=later("HEALED"), gap_twice=later("EMPTY_ASK"),
                  market=swap("EMPTY_ASK", market_id=B), price=swap("MARK", asks=(("0.99", "1"),)), early=early, flag=swap("MARK", lineage=lambda e: e.lineage.replace("SNAPSHOT", "CHANGE")),
                  name=swap("EMPTY_ASK", lineage=lambda e: e.lineage.replace("EMPTY_ASK", "NICE")), other_flag=swap("EMPTY_ASK", lineage=lambda e: e.lineage.replace("SNAPSHOT", "HALF")),
                  no_source=swap("EMPTY_ASK", lineage="book-gap-v1:EMPTY_ASK:SNAPSHOT:"), source=swap("MARK", lineage="book-gap-v1:MARK:SNAPSHOT:made:up"), stranger=swap("HEALED", lineage="book-gap-v1:HEALED:SNAPSHOT:made:up"))
    rows = [quote(1), quote(2, BID, []), quote(3), quote(4)]
    honest = Case(tmp_path, "honest", plan())
    assert honest.run(capsys, [], rows)[0] == 0 and honest.verify(capsys)[0] == 0
    for name, change in forged.items():
        case = Case(tmp_path, name, plan())
        with monkeypatch.context() as m:
            m.setattr(forward, "with_gaps", lambda source: iter(change(list(rule(source)))))
            m.setattr(forward, "gap_report", lambda *_a: {})
            assert case.run(capsys, [], rows)[0] == 0, name
        assert journal(case) != journal(honest) and refused(case.verify(capsys)) == "GAP_RULE_INVALID", name
    healed = next(e for e in journal(honest) if named(e, "HEALED"))
    for events in ([healed], [native(quote(1)), healed], *([forward.replace(healed, lineage=x)] for x in ("book-gap-v1:MARK:SNAPSHOT:", "book-gap-v1:MARK:HALF:x", "book-gap-v1:x", "book-gap-v1:"))):
        with pytest.raises(forward.ForwardStop, match="^GAP_RULE_INVALID$"):
            forward.source_rows(events)
    rewritten(honest, lambda body: body.update(gap_rule="s10-paper-book-gap-v2"))
    assert refused(honest.verify(capsys)) == refused(honest.run(capsys, [], rows)) == "GAP_RULE_INVALID"
    # With the store also an exchange that the rule alone cannot see: a tradeable book instead of a gap, and a row that is not there.
    for name, own in (("exchanged", lambda source: [(forward.replace(e, bids=e.bids or (("0.40", "50"),), asks=e.asks or (("0.42", "50"),)), w) for e, w in source]), ("removed", lambda source: [r for n, r in enumerate(source) if n != 1])):
        case = Recorded(tmp_path, name)
        case.book(0)
        case.book(1, BID, [])
        case.book(2)
        with monkeypatch.context() as m:
            m.setattr(forward, "with_gaps", lambda source: rule(own(list(source))))
            assert case.go(capsys, [])[0] == 0
        assert case.verify(capsys)[0] == 0 and refused(case.verify_source(capsys)) == refused(case.go(capsys, [])) == "WP169_HISTORY_CHANGED"
    replayed = Case(tmp_path, "replayed", plan())
    assert replayed.run(capsys, [], rows)[0] == 0
    replayed.market = case.market
    assert refused(Recorded.verify_source(replayed, capsys)) == "MARKET_SOURCE_CHANGED"


def test_an_earlier_run_directory_keeps_its_meaning_and_is_not_continued(tmp_path, capsys) -> None:
    healthy = [quote(1), quote(2, tag="b"), quote(3, market=B), trade(A, 3, "SELL", "0.40", "5"), quote(4, *new_book())]
    assert mapped(*healthy) == [native(x) for x in healthy]
    rows, events = tape("SSSSE")
    for name, case, argv in (("v1", Case(tmp_path, "v1", plan()), ([cand("a", A, 2.5, "0.90"), cand("n", C, 5, "0.90")], healthy)), ("v2", Case2(tmp_path, "v2", wide()), (rows, events))):
        code, out = case.run(capsys, *argv)
        assert code == 0 and journal(case) == [native(x) for x in argv[1]], name  # the native events are the rows themselves
        rewritten(case, lambda body: body.pop("gap_rule"))
        code, cold = case.verify(capsys)
        gaps, head = out["report"].pop("market_gaps"), out["report"].pop("ledger_head")
        assert code == 0 and cold["report"].pop("ledger_head") != head and cold["report"] == out["report"] and "market_gaps" not in cold["report"] and gaps["rule"] == forward.GAP_RULE
        before = {n: sha_file(case.run_dir / n) for n in (forward.LEDGER, forward.PAPER, forward.REPORT)}
        assert refused(case.run(capsys, *argv)) == "NEW_RUN_DIRECTORY_REQUIRED" and {n: sha_file(case.run_dir / n) for n in before} == before
        case.market = case.plan
        assert refused(Recorded.verify_source(case, capsys)) == "NEW_RUN_DIRECTORY_REQUIRED"
    # An earlier directory cannot hold what this rule adds, and the key is written for a new one.
    late = Case(tmp_path, "late", plan())
    assert late.run(capsys, [], [quote(1), quote(2, BID, [])])[0] == 0 and late.ledger()[0]["body"]["gap_rule"] == "s10-paper-book-gap-v1"
    rewritten(late, lambda body: body.pop("gap_rule"))
    assert refused(late.verify(capsys)) == "GAP_RULE_INVALID"


def test_a_refused_source_uses_up_no_decision(tmp_path, capsys, monkeypatch) -> None:
    rows = [cand("a", A, 2, "0.90"), cand("b", A, 4, "0.90")]
    good, bad = [quote(1), quote(3), quote(5)], dict(asks=[["0.42", "0"]])
    for place in range(3):  # before, between and after the decisions
        case = Case(tmp_path, f"corrupt{place}", plan())
        events = [dict(e, **bad) if n == place else e for n, e in enumerate(good)]
        ledgers = set()
        for _attempt in range(3):
            assert refused(case.run(capsys, rows, events)) == "MARKET_EVENT_INVALID"
            ledgers.add(sha_file(case.run_dir / forward.LEDGER))
        assert len(ledgers) == 1 and kinds(case.ledger()) == ["PLAN_FROZEN"]
        assert case.run(capsys, rows, good)[0] == 0 and ends(case)["a"] == "ATTEMPTED_INTENT"  # nothing was used up
    long = Case(tmp_path, "long", plan())  # the name of the added event would be longer than the engine takes
    assert refused(long.run(capsys, rows, [quote(1), dict(quote(3, BID, []), lineage="x" * 4096)])) == "MARKET_EVENT_INVALID" and kinds(long.ledger()) == ["PLAN_FROZEN"]
    # Times that go back: in one file, between two files and in a store.
    back = Case(tmp_path, "back", plan())
    assert refused(back.run(capsys, rows, [quote(3), quote(1)])) == "REPLAY_NOT_TIME_ORDERED"
    assert back.run(capsys, [], [quote(3)])[0] == 0
    before = sha_file(back.run_dir / forward.LEDGER)
    assert refused(back.run(capsys, rows, [quote(1, tag="old")])) == "MARKET_EVENT_ORDER_INVALID" and sha_file(back.run_dir / forward.LEDGER) == before
    assert back.run(capsys, [], [quote(3, tag="same time")])[0] == 0
    store = Recorded(tmp_path, "store")
    store.book(2)
    store.book(1)
    for _attempt in range(2):
        assert refused(store.go(capsys, store.rows(3))) == "WP169_TIMES_GO_BACK" and kinds(store.ledger()) == ["PLAN_FROZEN"]
    moved = Recorded(tmp_path, "moved")  # one asset in two markets
    moved.book(0)
    moved.book(1, market="0x" + "b" * 64)
    for _attempt in range(2):
        assert refused(moved.go(capsys, moved.rows(3))) == "MARKET_EVENT_INVALID" and kinds(moved.ledger()) == ["PLAN_FROZEN"]
    # A real crash after STARTED still ends once.
    crash = Case(tmp_path, "crash", plan())
    with monkeypatch.context() as m:
        m.setattr(PaperEngine, "process_market_event", lambda self, event: (_ for _ in ()).throw(RuntimeError("SIMULATED_CRASH")))
        with pytest.raises(RuntimeError):
            crash.run(capsys, rows, good)
    for _attempt in range(2):
        assert crash.run(capsys, rows, good)[0] == 0
    assert ends(crash) == {"a": "NO_COMMITTED_NATIVE_INTENT", "b": "ATTEMPTED_INTENT"} and kinds(crash.ledger()).count("TERMINAL") == 2


def test_the_report_names_gaps_and_never_as_a_result(tmp_path, capsys) -> None:
    rows, events = tape("SSSS")
    m = MARKETS[4]
    rows += [second(cand("idea", m, 50, "0.60"), idea("menu:i", "i"))]
    events += [*(quote(49, market=x) for x in MARKETS[:3]), quote(48, market=m), quote("49.5", *CASES["LOCKED"], market=m), quote("49.6", [], ASK, market=MARKETS[3])]
    events.sort(key=lambda e: e["receive_time_ns"])
    case = Case2(tmp_path, "gap", wide())
    code, out = case.run(capsys, rows, events)
    assert code == 0 and case.verify(capsys)[1]["report"] == out["report"], out
    end, report = terminals(case.ledger())["occurrence:idea"], out["report"]
    assert (end["terminal_class"], end["reason"], end["quoted_ask"]) == ("SOURCE_GAP", "GAPPED_BOOK", None)
    assert report["market_gaps"] == dict(rule="s10-paper-book-gap-v1", added_by_reason=dict(dict.fromkeys(forward.GAP_REASONS, 0), LOCKED=1, EMPTY_BID=1), source_gaps=0,
                                         gapped_assets=sorted([yes(m), yes(MARKETS[3])]), positions_without_price=[yes(MARKETS[3])])
    assert report["outcomes"]["unrealized"] == "UNKNOWN" and report["outcomes"]["realized"] == "0" and not any(report["claims"].values())
    (one,) = report["programmes"]["ideas"]
    assert one["net"] is None and one["cost"] is None and one["selected"] is False and report["programmes"]["net"] == dict(STANDARD="0", EXPLORE="0") and report["programmes"]["left_out"] == {"GAPPED_BOOK": 1}
    assert report["funnel"]["by_class"]["SOURCE_GAP"] == 1 and report["authority"]["live"] is False
    # The gaps end; what was counted stays counted.
    code, out = case.run(capsys, rows, [*events, *(quote(51, market=x) for x in MARKETS[:5])])
    assert code == 0 and out["report"]["outcomes"]["unrealized"] != "UNKNOWN" and out["report"]["market_gaps"]["added_by_reason"]["LOCKED"] == 1
    assert out["report"]["market_gaps"]["gapped_assets"] == out["report"]["market_gaps"]["positions_without_price"] == []


def test_the_daily_loss_limit_stops_at_exact_equality(tmp_path, capsys) -> None:
    """A won standard entry keeps the money above the start, so the limit is a share of exactly 1000."""
    rows, events = tape("SSSSE" * 2, over={0: 54, 4: 55})
    events = sorted([*events, resolution(MARKETS[0], 54, yes(MARKETS[0])), resolution(MARKETS[4], 55, MARKETS[4] + "-no")], key=lambda e: e["receive_time_ns"])
    probe = Case2(tmp_path, "probe", wide())
    code, out = probe.run(capsys, rows, events)
    assert code == 0, out
    lost = -Decimal(out["report"]["programmes"]["net"]["EXPLORE"])
    assert lost > 0 and Decimal(out["report"]["programmes"]["net"]["STANDARD"]) > lost and "reason" not in terminals(probe.ledger())["occurrence:o9"]
    for percent, reason in ((lost / 10, "EXPLORATION_DAILY_LOSS_REACHED"), (lost / 10 + Decimal("0.0000001"), None), (lost / 10 - Decimal("0.0000001"), "EXPLORATION_DAILY_LOSS_REACHED")):
        case = Case2(tmp_path, f"at{percent}", wide(dict(daily_loss_percent=format(percent, "f"))))
        assert case.run(capsys, rows, events)[0] == 0 and terminals(case.ledger())["occurrence:o9"].get("reason") == reason, percent


def test_the_mapping_is_one_pass_and_bounded(tmp_path) -> None:
    count, asked = 20_000, []

    def rows():
        for n in range(count):
            asked.append(n)
            sides = CASES["EMPTY_ASK"] if n % 10 == 1 else CASES["CROSSED"] if n % 10 == 5 else (BID, ASK)
            yield native(quote(1 + n * 0.001, *sides, market=(A, B)[n % 2], tag=str(n))), True
    events, stream = [], forward.with_gaps(rows())
    for event in stream:
        events.append(event)
        assert len(events) <= 3 * len(asked)
    assert asked == list(range(count))  # each row is read once, in order
    names = [forward._added(e.lineage)[0] for e in events if e.lineage.startswith("book-gap-v1:")]
    assert {n: names.count(n) for n in set(names)} == dict(EMPTY_ASK=2000, CROSSED=2000, HEALED=4000, MARK=4000) and len(events) == count + 8000
    assert forward.MAX_NEW_EVENTS == 5_000_000


# ---------------------------------------------------------------- version 3: one cycle of the standing system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01)

SEG = 600  # seconds of one segment
OPEN_ENTRIES = dict(theme=1, topic=8, all=8)


def no(market: str) -> str:
    return yes(market).replace("-yes", "-no")


def asks(market, seconds, bid="0.40", ask="0.42", asset=None, tag="", size="50") -> dict:
    return dict(book(market, seconds, bid, ask, size=size, asset=asset or yes(market)), lineage=f"synthetic:v3:{asset or yes(market)}:{seconds}:{tag}")


def pair(market, p, *, tag="", programme="STANDARD", theme=None, topic="topic:x", half=None, start=0, holding=7200, known=None, menu="menu:v3") -> list[dict]:
    """Both sides of one market, as the step service freezes them."""
    p, half = Decimal(p), Decimal(half or ("0.05" if programme == "STANDARD" else "0.15"))
    known = at(start - 5) if known is None else known
    name, theme = f"cycle{tag}:{market}", theme or f"event:{market}"
    rows = []
    for side, asset, value in (("YES", yes(market), p), ("NO", no(market), 1 - p)):
        text = lambda v: format(min(max(v, Decimal(0)), Decimal(1)), "f")  # noqa: E731
        whole = None if programme == "STANDARD" else dict(
            claim="synthetic claim", rationale="synthetic", theme=theme, p_low=text(value - half), p_high=text(value + half), supports=["a"], contradicts=["b"],
            sources=[dict(receipt_id="r", known_since_ns=known)], exit_rule="value or time", holding_until_ns=at(start + holding), alternative="NO_TRADE", said=[])
        rows.append(dict(occurrence_id=f"{name}:{side}", market_id=market, asset_id=asset, fair_value=text(value), source_time_ns=known, decision_time_ns=at(start + 45),
                         programme=programme, menu_id=None if whole is None else menu + tag, hypothesis=whole, kind="ENTRY", side=side, pair_id=f"{name}:YES", theme=theme, topic=topic,
                         holding_until_ns=at(start + holding), signal_sha256=h("signal"), input_times_ns=dict(signal=known, source=known, fee=known)))
    return rows


def leave(market, value, *, tag="", start=0, side="YES", kind="EXIT", theme=None, topic="topic:x") -> dict:
    ended = kind == "HORIZON_REACHED"
    return dict(occurrence_id=f"cycle{tag}:{market}:EXIT", market_id=market, asset_id=yes(market) if side == "YES" else no(market), fair_value=value, source_time_ns=at(start - 5),
                decision_time_ns=at(start + 45), programme="STANDARD", menu_id=None, hypothesis=None, kind=kind, side=side, pair_id=None, theme=theme or f"event:{market}", topic=topic,
                holding_until_ns=at(start), signal_sha256=None if ended else h("signal"), input_times_ns=dict.fromkeys(("signal", "source", "fee"), None if ended else at(start - 5)))


class Cycles:
    """Cycles of one portfolio, each with the files that the step service writes."""

    def __init__(self, root: Path, markets=(A, B, C, D), **changes):
        self.root, self.markets, self.changes, self.dirs = root, markets, changes, []
        root.mkdir()

    fourth = fifth = False

    def files(self, rows, events, *, ends=None, choices=None, opening=None, start=None, changes=None, name=None, ordered=True) -> tuple[dict, list[str]]:
        rows = sorted(rows, key=lambda r: (r["kind"] == "ENTRY", r["programme"] == "EXPLORE", r["occurrence_id"])) if ordered else rows
        n = len(self.dirs)
        start, folder = n * SEG if start is None else start, self.root / (name or f"{n:06d}")
        folder.mkdir()
        before = self.dirs[-1] if self.dirs else None
        opening = opening or (forward.closing_state(before / "run", self.fourth) if before else forward.first_opening(self.fourth))
        choices = choices or dict(schema_id=forward.CHOICES_SCHEMA_V2, idea_map="AS_ESTIMATED", idea_labels=[0, 0], cutoff_ns=0, ledger_sha256=None)
        put = lambda file, value: (folder / file).write_bytes(forward.canonical(value) + b"\n") and sha_file(folder / file)  # noqa: E731
        whole = {**self.changes, **(changes or {})}
        assets = {a: m for m in self.markets for a in (yes(m), no(m))}
        binding = binding_args(subject_refs=list(self.markets), allowed_market_ids=list(self.markets), decision_time_start_ns=at(start), decision_time_end_ns=at(start + SEG),
                               created_time_ns=at(start + 10), max_data_age_ns=60 * S)
        value = plan(binding, schema=forward.PLAN_SCHEMA_V3, frozen_at_ns=at(start + 20), session_label=f"cycle-{n}", exploration=forward_limits(),
                     opening_sha256=put("opening.json", opening), choices_sha256=put("choices.json", choices), assets=assets, open_entries=OPEN_ENTRIES,
                     segment=dict(number=n, opened_ns=at(start), decision_ns=at(start + 45)))
        if self.fourth:
            value.update(schema=forward.PLAN_SCHEMA_V4, exploration=forward_limits(window=100), policy=policy_4(least_notional={m: "1" for m in self.markets}))
            value["binding"].update(market_fee_rates=[[m, "0.01"] for m in sorted(self.markets)])
        if self.fifth:
            value.update(schema=forward.PLAN_SCHEMA_V5, policy=policy_5(least_shares={m: "5" for m in self.markets}))
        value["risk_limits"] = dict(value["risk_limits"], max_market_data_age_ns=60 * S, **({"unpriced_holdings": "WORST_CASE"} if self.fifth else {}))
        for key, change in whole.items():
            value[key] = dict(value[key], **change) if type(change) is dict and key != "assets" else change
        put("plan.json", value)
        put("candidates.json", dict(schema=forward.CANDIDATES_SCHEMA_V4 if self.fourth else forward.CANDIDATES_SCHEMA_V3, candidates=rows))
        put("replay.json", dict(schema=forward.REPLAY_SCHEMA, label="SYNTHETIC_TEST_ONLY", events=sorted(events, key=lambda e: e["receive_time_ns"])))
        argv = ["run", "--plan", "plan.json", "--candidates", "candidates.json", "--opening", "opening.json", "--choices", "choices.json", "--replay-events", "replay.json"]
        argv = [str(folder / a) if a.endswith(".json") else a for a in argv] + ["--run-dir", str(folder / "run"), "--max-decisions", "50", "--finish-time-ns", str(at(start + SEG))]
        if ends is not None:
            put("ends.json", dict(schema=forward.ENDS_SCHEMA, ends=ends))
            argv += ["--ends", str(folder / "ends.json")]
        if before:
            argv += ["--previous-run", str(before / "run")]
        self.folder = folder
        return value, argv

    def go(self, capsys, rows, events, **more) -> dict:
        _, argv = self.files(rows, events, **more)
        code, out = cli(capsys, *argv)
        assert code == 0, out
        self.dirs.append(self.folder)
        return out["report"]

    def refuses(self, capsys, rows, events, **more) -> str:
        _, argv = self.files(rows, events, name=f"refused-{len(list(self.root.iterdir()))}", **more)
        return refused(cli(capsys, *argv))

    def said(self, n=-1) -> dict:
        return {k: v.get("reason") or v["terminal_class"] for k, v in terminals(forward.read_ledger(self.dirs[n] / "run" / forward.LEDGER)).items()}

    def state(self, n=-1):
        with PaperStore(self.dirs[n] / "run" / forward.PAPER) as store:
            return PaperEngine.open(store).state

    def verify(self, capsys, n=-1, *extra) -> tuple[int, dict]:
        n = range(len(self.dirs))[n]
        return cli(capsys, "verify", "--plan", str(self.dirs[n] / "plan.json"), "--run-dir", str(self.dirs[n] / "run"),
                   *(["--previous-run", str(self.dirs[n - 1] / "run")] if n else []), *extra)


def forward_limits(**change) -> dict:
    return dict(dict(schema_id=forward.EXPLORATION_SCHEMA, target_percent=10, upper_percent=20, window=50, standard_first=4, thesis_percent="1", aggregate_percent="5", daily_loss_percent="2",
                     comparator_percent=20, min_edge="0.01", seed="synthetic-seed"), **change)


def both(market, start=0, y=("0.40", "0.42"), n=("0.56", "0.58"), times=(1, 44, 46, 599)) -> list[dict]:
    """Books of both assets of a market around the decision of a segment."""
    return [asks(market, start + s, *q, asset=a) for s in times for a, q in ((yes(market), y), (no(market), n))]


def test_a_third_plan_version_binds_choices_and_opening_before_the_decision(tmp_path, capsys, monkeypatch) -> None:
    case, feed = Cycles(tmp_path / "ok"), both(A) + both(B)
    report = case.go(capsys, pair(A, "0.60") + pair(B, "0.30"), feed)
    assert report["schema"] == forward.REPORT_SCHEMA_V3
    # The book at the decision picks the side: Yes of A, No of B; the other row says so.
    assert case.said() == {f"cycle:{A}:YES": "ATTEMPTED_INTENT", f"cycle:{A}:NO": "OTHER_SIDE_CHOSEN", f"cycle:{B}:YES": "OTHER_SIDE_CHOSEN", f"cycle:{B}:NO": "ATTEMPTED_INTENT"}
    assert {p.asset_id for p in case.state().account.positions} == {yes(A), no(B)}
    assert case.verify(capsys)[0] == 0
    # A side whose book is too old at the decision is no choice, however good it looks; the fresh side is taken.
    old = Cycles(tmp_path / "old", binding=dict(max_data_age_ns=30 * S))
    old.go(capsys, pair(A, "0.60"), [e for e in both(A, n=("0.28", "0.30")) if e["asset_id"] == no(A) or e["receive_time_ns"] < at(40) or e["receive_time_ns"] > at(500)])
    assert old.said() == {f"cycle:{A}:YES": "OTHER_SIDE_CHOSEN", f"cycle:{A}:NO": "ATTEMPTED_INTENT"}
    # The next cycle starts from exactly that and only from that.
    opening = forward.closing_state(case.dirs[0] / "run")
    assert [e["asset_id"] for e in opening["entries"]] == [yes(A), no(B)] and opening["tags"] == ["STANDARD"] * 2 and opening["as_of_ns"] == at(SEG)
    assert opening["previous"]["ledger_hash"] == forward.read_ledger(case.dirs[0] / "run" / forward.LEDGER)[-1]["hash"]
    later = both(A, SEG) + both(B, SEG)
    for change in (dict(tags=["STANDARD"] * 3), dict(as_of_ns=1), dict(entries=opening["entries"][:1]), dict(closed_net=dict(STANDARD="5", EXPLORE="0")),
                   dict(entries=[dict(opening["entries"][0], quantity="11"), opening["entries"][1]])):
        assert case.refuses(capsys, [], later, opening=dict(opening, **change)) == "OPENING_NOT_OF_THE_RUN_BEFORE"
    assert case.refuses(capsys, [], later, opening=forward.first_opening()) == "OPENING_NOT_OF_THE_RUN_BEFORE"
    assert case.refuses(capsys, [], later, opening=dict(opening, extra=1)) == "OPENING_INVALID"
    assert case.refuses(capsys, [], later, changes=dict(opening_sha256="0" * 64)) == "OPENING_CHANGED"
    assert case.refuses(capsys, [], later, changes=dict(choices_sha256="0" * 64)) == "CHOICES_CHANGED"
    assert case.refuses(capsys, [], later, changes=dict(risk_limits=dict(initial_cash="101"))) == "INITIAL_CASH_CHANGED"
    assert case.refuses(capsys, [], later, changes=dict(assets={yes(C): C})) == "HELD_ASSET_NOT_IN_PLAY"
    # A learned map counts only when its cutoff lies before the decision, and its labels and row are part of it.
    learnt = lambda **c: dict(dict(schema_id=forward.CHOICES_SCHEMA_V2, idea_map="HALF_WAY_TO_EVEN", idea_labels=[3, 20], cutoff_ns=at(SEG + 44), ledger_sha256=h("row")), **c)  # noqa: E731
    for change, code in ((dict(cutoff_ns=at(SEG + 45)), "CHOICES_NOT_KNOWN_BEFORE_THE_DECISION"), (dict(schema_id=forward.CHOICES_SCHEMA), "CHOICES_INVALID"),
                         (dict(idea_labels=[21, 20]), "CHOICES_INVALID"), (dict(ledger_sha256="row"), "CHOICES_INVALID"), (dict(idea_map="MINE"), "CHOICES_INVALID")):
        assert case.refuses(capsys, [], later, choices=learnt(**change)) == code
    # A held asset is left at its value or its horizon; the map moves the value of an exit but never a horizon.
    rows = [leave(A, "0.10", tag="1", start=SEG), leave(B, "0", tag="1", start=SEG, side="NO", kind="HORIZON_REACHED")]
    case.go(capsys, rows, later, choices=learnt(idea_map="HALF_WAY_TO_EVEN"))
    done = terminals(forward.read_ledger(case.dirs[1] / "run" / forward.LEDGER))
    assert done[f"cycle1:{A}:EXIT"]["probability_used"] == "0.3" and done[f"cycle1:{B}:EXIT"]["probability_used"] == "0"
    assert not case.state().account.positions and case.verify(capsys)[0] == 0
    # Without its position an exit row buys nothing, whatever its value says.
    case.go(capsys, [leave(C, "0.95", tag="2", start=2 * SEG)], both(C, 2 * SEG))
    assert set(case.said().values()) == {"NOT_HELD"} and not case.state().orders

    # ---- times: every input is older than the freeze, the decision is the one of the segment, both sides come together.
    fresh = Cycles(tmp_path / "times")
    good = pair(A, "0.60")
    for late in ("signal", "source", "fee"):
        rows = [dict(r, input_times_ns=dict(r["input_times_ns"], **{late: at(20)})) for r in good]
        assert fresh.refuses(capsys, rows, feed) == "INPUT_NOT_KNOWN_BEFORE_THE_FREEZE"
    assert fresh.refuses(capsys, [dict(r, source_time_ns=at(20)) for r in good], feed) == "INPUT_NOT_KNOWN_BEFORE_THE_FREEZE"
    assert fresh.refuses(capsys, [dict(r, decision_time_ns=at(46)) for r in good], feed) == "DECISION_TIME_NOT_OF_THE_SEGMENT"
    for rows in (good[:1], good[1:], [good[0], dict(good[1], fair_value="0.41")], [good[0], dict(good[1], theme="event:other")], [good[0], dict(good[1], side="YES")],
                 [dict(r, asset_id=yes(E)) for r in good[:1]], [dict(r, extra=1) for r in good], [dict(r, holding_until_ns=at(45)) for r in good], [dict(r, signal_sha256=None) for r in good]):
        assert fresh.refuses(capsys, rows, feed) == "CANDIDATES_INVALID"
    assert fresh.refuses(capsys, good, feed, opening=dict(forward.first_opening(), as_of_ns=at(20))) == "INPUT_NOT_KNOWN_BEFORE_THE_FREEZE"
    assert fresh.refuses(capsys, good, feed, ordered=False) == "CANDIDATES_NOT_IN_ORDER"
    assert fresh.refuses(capsys, [good[0], good[0]], feed) == "CANDIDATES_OCCURRENCE_COLLISION"
    for change in (dict(segment=dict(decision_ns=at(20))), dict(segment=dict(opened_ns=at(20))), dict(open_entries=dict(all=9)), dict(open_entries=dict(theme=0)), dict(opening_sha256="x")):
        assert fresh.refuses(capsys, good, feed, changes=change) == "PLAN_INVALID"
    # A segment that ended before the order could arrive gives no order.
    _, argv = fresh.files(good, feed, name="short")
    argv[argv.index("--finish-time-ns") + 1] = str(at(45) + 49_999_999)
    assert cli(capsys, *argv)[0] == 0
    fresh.dirs.append(fresh.folder)
    assert set(fresh.said().values()) == {"SEGMENT_ENDED"} and not fresh.state().orders

    # ---- open entries: each limit is reached at its number, and a market that is held is not entered again.
    two = lambda **b: pair(A, "0.60") + pair(B, "0.60", **b)  # noqa: E731
    for name, rows, limits, reason in (("theme", two(theme=f"event:{A}"), dict(), "OPEN_ENTRIES_OF_THEME_REACHED"), ("topic", two(), dict(topic=1), "OPEN_ENTRIES_OF_TOPIC_REACHED"),
                                       ("all", two(topic="topic:y"), dict(topic=1, all=1), "OPEN_ENTRIES_REACHED"), ("none", two(), dict(), "ATTEMPTED_INTENT")):
        limited = Cycles(tmp_path / f"open-{name}", open_entries=dict(OPEN_ENTRIES, **limits))
        limited.go(capsys, rows, feed)
        assert (limited.said()[f"cycle:{A}:YES"], limited.said()[f"cycle:{B}:YES"]) == ("ATTEMPTED_INTENT", reason)
    again = Cycles(tmp_path / "again", open_entries=dict(theme=2, topic=8, all=8))
    again.go(capsys, good, feed)
    again.go(capsys, pair(A, "0.60", tag="1", start=SEG), both(A, SEG))
    assert again.said()[f"cycle1:{A}:YES"] == "MARKET_ALREADY_HELD" and len(again.state().account.positions) == 1

    # ---- ends: one winner for a market; a repeated one is left out, a second one stops, none is decided after it.
    end = lambda market, seconds, winner: dict(market_id=market, winner_asset_id=winner, receive_time_ns=at(seconds), raw_sha256=h(f"raw{seconds}"))  # noqa: E731
    closed = Cycles(tmp_path / "ends")
    closed.go(capsys, good + pair(B, "0.60"), feed, ends=[end(A, 300, yes(A)), end(A, 400, yes(A)), end(B, 30, no(B))])
    assert closed.said()[f"cycle:{B}:YES"] == closed.said()[f"cycle:{B}:NO"] == "MARKET_ENDED"
    assert not closed.state().account.positions and Decimal(closed.state().account.realized_pnl) > 0
    conflict = Cycles(tmp_path / "conflict")
    assert conflict.refuses(capsys, good, feed, ends=[end(A, 300, yes(A)), end(A, 400, no(A))]) == "RESOLUTION_CONFLICT"
    assert conflict.refuses(capsys, good, feed + [resolution(A, 200, yes(A))], ends=[end(A, 400, no(A))]) == "RESOLUTION_CONFLICT"
    assert conflict.refuses(capsys, good, feed, ends=[dict(end(A, 300, yes(A)), raw_sha256="x")]) == "ENDS_INVALID"

    # ---- a crash after any event goes on to the same store; changed inputs refuse.
    whole, broken = Cycles(tmp_path / "whole"), Cycles(tmp_path / "broken")
    whole.go(capsys, good + pair(B, "0.30"), feed)
    real, seen = PaperEngine.process_market_event, []

    def dies(self, event):
        seen.append(1)
        if len(seen) == 7:
            raise KeyboardInterrupt
        return real(self, event)
    _, argv = broken.files(good + pair(B, "0.30"), feed)
    monkeypatch.setattr(PaperEngine, "process_market_event", dies)
    with pytest.raises(KeyboardInterrupt):
        forward.main(argv)
    monkeypatch.setattr(PaperEngine, "process_market_event", real)
    capsys.readouterr()
    changed = list(argv)
    changed[changed.index("--finish-time-ns") + 1] = str(at(SEG - 1))
    assert refused(cli(capsys, *changed)) == "CYCLE_INPUT_CHANGED"
    assert cli(capsys, *argv)[0] == 0
    broken.dirs.append(broken.folder)
    assert broken.state().last_market_receive_ns == whole.state().last_market_receive_ns
    assert broken.verify(capsys)[0] == 0


def _rows(events) -> list:
    return [(e, True) for e in events]


def _wild(rng, markets=(A, B)) -> list[PaperMarketEvent]:
    """A tape that is dense in gaps, heals, trades, empties, crossings, ends and equal receive times."""
    now, out, n = 0.0, [], 0
    prices = [("0.40", "0.42"), ("0.60", "0.62"), ("0.20", "0.24"), ("0.45", "0.55")]
    while now < 130:
        now += rng.choice((0, 0, 0.5, 1, 3, 20)) * rng.random()
        market, n = rng.choice(markets), n + 1
        asset, kind = rng.choice((yes(market), no(market))), rng.random()
        when = round(now, 3)
        if kind < 0.45:
            out.append(native(asks(market, when, *rng.choice(prices), asset=asset, tag=str(n), size=str(rng.randint(1, 30)))))
        elif kind < 0.65:
            out.append(native(dict(trade(market, when, "BUY", "0.42", "1"), asset_id=asset, lineage=f"t{n}")))
        elif kind < 0.78:
            out.append(native(dict(gap(market, when), asset_id=asset, lineage=f"g{n}")))
        elif kind < 0.91:
            out.append(native(dict(heal(market, when), asset_id=asset, lineage=f"h{n}")))
        elif kind < 0.985:
            bad = rng.choice(list(CASES.values()))
            out.append(native(dict(asks(market, when, asset=asset, tag=str(n)), bids=bad[0], asks=bad[1])))
        elif not any(e.kind == "RESOLUTION" and e.market_id == market for e in out):
            out.append(native(dict(resolution(market, when, rng.choice((yes(market), None))), lineage=f"r{n}")))
    return out


def _played(tmp_path, name, value, events, finish):
    _, _, binding, limits = forward.load_plan(value)
    with PaperStore(tmp_path / name, create=True) as store:
        engine = PaperEngine.create_research(store, binding, limits, session_label="x", created_time_ns=at(20))
        done, asked = 0, []
        for asset, market in ((yes(A), A), (no(B), B)):
            while done < len(events) and events[done].receive_time_ns < at(45):
                engine.process_market_event(events[done])
                done += 1
            asked.append(forward.decide(engine, dict(rule=dict(min_edge="0.01", max_quantity="25")), "ESTIMATE", dict(market_id=market, asset_id=asset, fair_value="0.95", source_time_ns=at(1),
                                                                                                                       decision_time_ns=at(45))))
        for event in events[done:]:
            engine.process_market_event(event)
        engine.advance_time(finish)
        state = engine.state
        return dict(asked=[(k, {x: v for x, v in d.items() if x != "paper_head"}) for k, d in asked], orders=state.orders, fills=state.fills, markouts=state.markouts, account=state.account,
                    pending=state.resolution_pending, risk=state.risk_decisions, gapped=state.gapped_assets)


def test_the_thinned_feed_decides_and_fills_like_every_event(tmp_path, capsys) -> None:
    case = Cycles(tmp_path / "plan", markets=(A, B), risk_limits=dict(max_position_quantity="50"))
    value, argv = case.files([], [], changes=dict(binding=binding_args(subject_refs=[A, B], allowed_market_ids=[A, B], latency_ns=2 * S, markout_horizon_ns=20 * S, max_data_age_ns=60 * S)))
    path, assets, finish = Path(argv[2]), value["assets"], at(130)
    marks, names = forward.marks_of(value, finish), ("orders", "fills", "markouts", "account", "pending", "risk", "asked", "gapped")
    assert marks == [at(s) for s in (0, 45, 47, 60, 67, 120, 130)]

    def same(tape, name) -> tuple[dict, int]:
        whole = [e for e in forward.with_gaps(forward._limits_of(_rows(tape), assets), set(assets)) if e.receive_time_ns <= finish]
        short = forward.thinned(whole, marks)
        assert [e for e in whole if e in short] == short  # the same events in the same order, none changed
        a, b = _played(tmp_path, f"{name}-a.sqlite3", path, whole, finish), _played(tmp_path, f"{name}-b.sqlite3", path, short, finish)
        for key in names:
            assert a[key] == b[key], (name, key)
        return a, len(whole) - len(short)

    # ---- the tapes of the refused drafts: a trade is the first event after the arrival, before a gap, an end or a heal.
    B0 = lambda s, b="0.40", k="0.42", t="": native(asks(A, s, b, k, tag=t))  # noqa: E731
    T = lambda s, t="": native(dict(trade(A, s, "BUY", "0.42", "1"), lineage=f"t{s}{t}"))  # noqa: E731
    G, H = lambda s: native(gap(A, s)), lambda s: native(heal(A, s))  # noqa: E731
    R = lambda s: native(resolution(A, s, yes(A)))  # noqa: E731
    filled = same([B0(40), B0(46, "0.41", "0.43"), T(47.5), G(48), B0(50), H(50), B0(70)], "gap")[0]
    assert filled["fills"]
    same([B0(40), T(46.5), T(47.5), R(48), B0(50)], "end")
    waiting = same([B0(40), G(46), T(46.9), B0(47.5, "0.60", "0.62"), T(47.5), H(47.5), B0(49)], "heal")[0]
    assert [o.status for o in waiting["orders"]] == ["CANCELLED"] and not waiting["fills"]  # nothing fills from the book before the gap
    same([B0(40), T(40), B0(45), T(45), B0(47), T(47), B0(47, "0.44", "0.46", "second")], "equal")

    # ---- a decision needs a fresh whole book: none, an old one and one that started with a price change refuse.
    assert same([T(44)], "none")[0]["asked"][0][1]["reason"] in ("NO_BOOK", "GAPPED_BOOK")
    change = [(native(asks(A, 44)), False)]
    assert [e.kind for e in forward.with_gaps(change, set(assets))] == ["GAP_OPEN"]
    # ---- at most five levels: what lies deeper is not filled.
    deep = native(dict(asks(A, 44), asks=[[f"0.4{i}", "2"] for i in range(2, 9)]))
    taken = same([deep, replace_time(deep, 48)], "deep")[0]
    assert sum(Decimal(f.quantity) for f in taken["fills"]) == 10

    # ---- filtering to the assets in play before or after the gap rule is the same.
    rng, left_out, fills = random.Random(20261228), 0, 0
    for i in range(60):
        tape = _wild(rng)
        mine = {yes(A): A, no(A): A}
        early = list(forward.with_gaps(forward._limits_of(_rows(tape), mine), set(mine)))
        late = [e for e in forward.with_gaps(_rows(tape), set(assets)) if e.asset_id in mine or e.asset_id is None and e.market_id == A]
        assert early == late
        got, fewer = same(tape, f"wild{i}")
        left_out, fills = left_out + fewer, fills + len(got["fills"])
    assert left_out > 300 and fills > 15


def replace_time(event: PaperMarketEvent, seconds) -> PaperMarketEvent:
    return replace(event, event_time_ns=at(seconds) - 1, receive_time_ns=at(seconds), lineage=f"{event.lineage}:{seconds}")


def test_shares_and_loss_limits_hold_over_continued_stores(tmp_path, capsys) -> None:
    markets = tuple(f"market:fwd-p{i}" for i in range(8))
    cash = dict(risk_limits=dict(initial_cash="1000", max_total_gross_exposure="1000", max_single_order_notional="50", max_per_market_gross_exposure="60", max_session_drawdown="1000", max_utc_day_loss="1000"))

    def said(case, n=-1):
        return {k.split(":", 1)[1].replace("market:fwd-", ""): v for k, v in case.said(n).items() if v != "OTHER_SIDE_CHOSEN"}
    # ---- four standard entries, then the uncertain programme: cut after any number of them, the admissions are the same.
    given = []
    for cut in range(1, 6):
        case = Cycles(tmp_path / f"cut{cut}", markets=markets, **cash)
        groups = [markets[:cut], markets[cut:5]] if cut < 5 else [markets[:5]]
        for i, group in enumerate(groups):
            rows = [r for m in group if m != markets[4] for r in pair(m, "0.60", tag=str(i), start=i * SEG)] + [r for m in group if m == markets[4] for r in pair(m, "0.60", tag=str(i), start=i * SEG, programme="EXPLORE")]
            case.go(capsys, rows, [e for m in markets[:5] for e in both(m, i * SEG)])  # a held market without a book would stop all
        last = len(case.dirs)
        case.go(capsys, [r for m in markets[5:7] for r in pair(m, "0.60", tag="9", start=last * SEG, programme="EXPLORE")], [e for m in markets for e in both(m, last * SEG)])
        account = case.state().account
        given.append((sorted((p.asset_id, p.quantity, p.cost_basis) for p in account.positions), account.cash))
        assert "EXPLORATION_SHARE_USED" in said(case).values()
        assert case.verify(capsys)[0] == 0
    assert all(g == given[0] for g in given), given
    # The cut lets nothing in that one store refuses: with four standard entries first, one uncertain one of five is already over ten percent.
    assert len(given[0][0]) == 4

    # ---- an uncertain entry after nine standard ones; its theme and money limits go on in the next store.
    many = tuple(f"market:fwd-m{i:02d}" for i in range(14))
    case = Cycles(tmp_path / "many", markets=many[:8], open_entries=dict(theme=8, topic=8, all=8), **cash)
    case.go(capsys, [r for m in many[:8] for r in pair(m, "0.60")], [e for m in many[:8] for e in both(m)])
    ends_ = [dict(market_id=m, winner_asset_id=yes(m), receive_time_ns=at(SEG + 100), raw_sha256=h(m)) for m in many[:8]]
    case.go(capsys, [], [e for m in many[:8] for e in both(m, SEG)], ends=ends_)
    assert not case.state().account.positions
    case.markets = many[8:14]
    quotes = lambda which, n: [e for m in which for e in both(m, n * SEG)]  # noqa: E731
    case.go(capsys, pair(many[8], "0.60", tag="2", start=2 * SEG), quotes(many[8:9], 2))
    case.go(capsys, pair(many[9], "0.60", tag="3", start=3 * SEG, programme="EXPLORE", theme="event:one"), quotes(many[8:10], 3))
    opening = forward.closing_state(case.dirs[-1] / "run")
    assert opening["tags"] == ["STANDARD"] * 9 + ["EXPLORE"]
    paid = Decimal(opening["entries"][1]["basis"])
    assert opening["entries"][1]["theme"] == "event:one" and 0 < paid <= 10  # one percent of 1000
    case.go(capsys, pair(many[10], "0.60", tag="4", start=4 * SEG), quotes(many[8:11], 4))
    assert forward.closing_state(case.dirs[-1] / "run")["entries"][1]["basis"] == opening["entries"][1]["basis"]
    # A loss of today stays a loss of today in the next store.
    lost = [dict(market_id=many[9], winner_asset_id=no(many[9]), receive_time_ns=at(5 * SEG + 100), raw_sha256=h("lost"))]
    case.go(capsys, [], quotes(many[8:11], 5), ends=lost)
    opening = forward.closing_state(case.dirs[-1] / "run")
    assert opening["explore_days"] == {"2026-09-01": format(-paid, "f")} and Decimal(opening["closed_net"]["EXPLORE"]) == -paid and len(opening["entries"]) == 2
    for i in range(6, 9):  # enough standard entries that the share allows one more
        fresh = tuple(f"market:fwd-n{i}{j}" for j in range(4))
        case.markets = tuple(sorted({e["market_id"] for e in forward.closing_state(case.dirs[-1] / "run")["entries"]})) + fresh
        done = [dict(market_id=m, winner_asset_id=yes(m), receive_time_ns=at(i * SEG + 300), raw_sha256=h(m)) for m in case.markets]
        case.go(capsys, [r for m in fresh for r in pair(m, "0.60", tag=str(i), start=i * SEG)], quotes(case.markets, i), ends=done)
    assert forward.closing_state(case.dirs[-1] / "run")["tags"].count("STANDARD") >= 20
    case.markets = (E,)
    reasons = lambda folder: {v.get("reason") or v["terminal_class"] for v in terminals(forward.read_ledger(folder / "run" / forward.LEDGER)).values()}  # noqa: E731
    for name, change, answer in (("tight", dict(daily_loss_percent="0.2"), "EXPLORATION_DAILY_LOSS_REACHED"), ("wide", {}, "ATTEMPTED_INTENT")):
        _, argv = case.files(pair(E, "0.60", tag="9", start=9 * SEG, programme="EXPLORE"), both(E, 9 * SEG), changes=dict(exploration=change), name=name)
        assert cli(capsys, *argv)[0] == 0
        assert reasons(case.folder) == {answer, "OTHER_SIDE_CHOSEN"}

    # ---- open entries for a theme, a topic and in all, over the cut; both sides and a second entry are refused.
    for name, limit, second_, reason in (("theme", dict(theme=1, topic=8, all=8), dict(theme="event:s"), "OPEN_ENTRIES_OF_THEME_REACHED"), ("topic", dict(theme=8, topic=1, all=8), {}, "OPEN_ENTRIES_OF_TOPIC_REACHED"),
                                         ("all", dict(theme=8, topic=8, all=1), {}, "OPEN_ENTRIES_REACHED")):
        for cut in (False, True):
            case = Cycles(tmp_path / f"open-{name}-{cut}", open_entries=limit)
            first = lambda s, t: pair(A, "0.60", tag=t, start=s, theme="event:s")  # noqa: E731
            other = lambda s, t: pair(B, "0.60", tag=t, start=s, **(second_ or dict(theme="event:t")))  # noqa: E731
            if cut:
                case.go(capsys, first(0, "0"), both(A))
                case.go(capsys, other(SEG, "1"), both(A, SEG) + both(B, SEG))
            else:
                case.go(capsys, first(0, "0") + other(0, "0"), both(A) + both(B))
            assert reason in case.said().values() and len(case.state().account.positions) == 1
    case = Cycles(tmp_path / "again", open_entries=dict(theme=8, topic=8, all=8))
    case.go(capsys, pair(A, "0.60"), both(A))
    case.go(capsys, pair(A, "0.30", tag="1", start=SEG), both(A, SEG))
    assert set(case.said().values()) == {"MARKET_ALREADY_HELD", "OTHER_SIDE_CHOSEN"}


# ---------------------------------------------------------------- version 4: the guard, exact fees, the bootstrap and the ranking

BOOT = dict(max_fills=5, min_events=3, max_attempts=10, days=14, entry_percent="0.25", aggregate_percent="1", daily_loss_percent="0.5", drawdown_percent="1")


def policy_4(**change) -> dict:
    return dict(dict(shrinkage="0.25", ranking_weight="0.50", bootstrap=dict(BOOT), entries_until_ns=at(40 * 86_400), least_notional={}), **change)


class Fourth(Cycles):
    """The same cycles under a plan of version 4, with a portfolio in which a quarter of a percent is worth an order."""

    fourth = True

    def __init__(self, root, markets=(A, B, C, D), **changes):
        super().__init__(root, markets, **{**dict(risk_limits=dict(initial_cash="10000", max_single_order_notional="100", max_per_market_gross_exposure="100", max_total_gross_exposure="800",
                                                                   max_session_drawdown="500", max_utc_day_loss="200", minimum_free_cash_reserve="0")), **changes})

    def judged(self, n=-1) -> dict:
        return next(e["body"] for e in forward.read_ledger(self.dirs[n] / "run" / forward.LEDGER) if e["kind"] == "JUDGED")


def pair_4(market, p, *, width="0.10", review=None, **more) -> list[dict]:
    return [dict(r, width=width, review=review) for r in pair(market, p, **more)]


def leave_4(market, value, **more) -> dict:
    return dict(leave(market, value, **more), width=None, review=None)


def second_look(value, primary=1, fresh=True) -> dict:
    return dict(second=value, primary=primary, fresh=fresh)


def test_a_forecast_far_from_the_market_needs_its_review(tmp_path, capsys) -> None:
    def said(name, p, review=None, y=("0.02", "0.04"), n=("0.96", "0.98")) -> tuple[str, dict]:
        case = Fourth(tmp_path / name, policy=dict(least_notional={m: "0.4" for m in (A, B, C, D)}))
        case.go(capsys, pair_4(A, p, review=review), both(A, y=y, n=n))
        assert case.verify(capsys)[0] == 0
        return case.said()[f"cycle:{A}:YES"], case.judged()["pairs"][f"cycle:{A}:YES"]
    # The real case: 0.30 against a market of 0.03. Nothing is bought, however good the edge looks, and every value is kept.
    reason, facts = said("powell", "0.30")
    assert reason == "MARKET_DISAGREEMENT_UNRESOLVED" and facts["triggers"] == ["GAP", "ODDS", "TAIL"] and facts["detail"] == "SECOND_FORECAST_MISSING"
    assert (facts["raw"], facts["market"], facts["adjusted"]) == ("0.30", "0.03", "0.2325")
    assert said("one-source", "0.30", second_look("0.28"))[1]["detail"] == "NO_CORROBORATING_EVIDENCE"
    assert said("old", "0.30", second_look("0.28", 2, False))[1]["detail"] == "PRIMARY_EVIDENCE_OLD"
    assert said("far", "0.30", second_look("0.19", 2))[1]["detail"] == "FORECASTS_TOO_FAR_APART"
    assert said("none", "0.30", second_look(None, 2))[1]["detail"] == "SECOND_FORECAST_MISSING"
    # With its review the lower of both values decides, moved towards the market.
    reason, facts = said("reviewed", "0.30", second_look("0.28", 2))
    assert reason == "ATTEMPTED_INTENT" and facts["value"] == "0.28" and Decimal(facts["adjusted"]) == Decimal("0.75") * Decimal("0.28") + Decimal("0.25") * Decimal("0.03")
    # Close to the market nothing needs a review.
    reason, facts = said("near", "0.50", y=("0.40", "0.42"), n=("0.58", "0.60"))
    assert reason == "ATTEMPTED_INTENT" and facts["triggers"] == [] and facts["edge"] is not None


def test_a_learned_value_needs_the_same_review_and_never_helps_an_idea(tmp_path, capsys, monkeypatch) -> None:
    """The map learned from outcomes stands between the forecast and the decision, so the guard looks at its value too."""
    def said(name, p, learned, review=None) -> tuple[str, dict]:
        monkeypatch.setattr(forward, "mapped_value", lambda _choice, row: learned if row["side"] == "YES" else format(1 - Decimal(learned), "f"))
        case = Fourth(tmp_path / name, policy=dict(least_notional={m: "0.4" for m in (A, B, C, D)}))
        case.go(capsys, pair_4(A, p, review=review), both(A, y=("0.49", "0.51"), n=("0.49", "0.51")))
        return case.said()[f"cycle:{A}:YES"], case.judged()["pairs"][f"cycle:{A}:YES"]
    reason, facts = said("map-alone", "0.50", "0.78")
    assert (reason, facts["detail"], facts["triggers"]) == ("MARKET_DISAGREEMENT_UNRESOLVED", "SECOND_FORECAST_MISSING", ["GAP", "ODDS"])
    assert said("turned", "0.66", "0.42", second_look("0.62"))[1]["detail"] == "LEARNED_VALUE_TOO_FAR"
    assert said("nothing-left", "0.66", "0.50", second_look("0.62"))[1]["detail"] == "LEARNED_VALUE_TOO_FAR"
    assert said("higher", "0.74", "0.82", second_look("0.72"))[1]["mapped"] == "0.72"
    assert said("lower", "0.74", "0.65", second_look("0.72"))[1]["mapped"] == "0.65"
    assert said("other-side", "0.30", "0.20", second_look("0.32"))[1]["mapped"] == "0.32"


def test_without_a_market_to_compare_with_nothing_is_entered(tmp_path, capsys) -> None:
    for name, y, n, reason in (("wide", ("0.30", "0.45"), ("0.55", "0.70"), "MARKET_BENCHMARK_MISSING"), ("apart", ("0.40", "0.42"), ("0.50", "0.52"), "BOOKS_DISAGREE")):
        case = Fourth(tmp_path / name)
        case.go(capsys, pair_4(A, "0.48"), both(A, y=y, n=n))
        assert set(case.said().values()) == {reason}


def test_the_decision_and_the_fill_pay_the_exact_fee_of_the_market(tmp_path, capsys) -> None:
    rates = lambda rate: dict(binding=dict(market_fee_rates=[[m, rate if m == A else "0"] for m in (A, B, C, D)], fee_rate_bps="700"), fee=dict(fee_rate="0.07"))  # noqa: E731
    feed = both(A, y=("0.40", "0.42"), n=("0.58", "0.60"))
    case = Fourth(tmp_path / "paid", **rates("0.05"))
    case.go(capsys, pair_4(A, "0.50"), feed)
    fill = case.state().fills[0]
    assert Decimal(fill.fee) == (Decimal(fill.quantity) * Decimal("0.05") * Decimal("0.42") * Decimal("0.58")).quantize(Decimal("0.00001"))
    # 0.4775 is left of 0.50 after the shrinkage; 0.0575 before the fee. The flat bound of seven percent of the price would still pass,
    # so the exact fee is seen at the limit: 0.05 x 0.42 x 0.58 = 0.01218.
    edge = Decimal(case.judged()["pairs"][f"cycle:{A}:YES"]["edge"])
    assert edge == Decimal("0.4775") - Decimal("0.42") - Decimal("0.01218")
    for name, least, reason in (("at", edge, "ATTEMPTED_INTENT"), ("above", edge + Decimal("0.00001"), "EDGE_BELOW_MIN")):
        case = Fourth(tmp_path / name, **rates("0.05"), rule=dict(min_edge=format(least, "f")))
        case.go(capsys, pair_4(A, "0.50"), feed)
        assert case.said()[f"cycle:{A}:YES"] == reason


def test_an_order_needs_depth_and_the_least_size_of_the_venue(tmp_path, capsys) -> None:
    feed = both(A, y=("0.40", "0.42"), n=("0.58", "0.60"))
    for name, change, events, reason in (("unknown", dict(least_notional=dict.fromkeys((A, B, C, D))), feed, "LEAST_ORDER_UNKNOWN"),
                                         ("small", dict(least_notional={m: "4.21" for m in (A, B, C, D)}), feed, "ORDER_BELOW_THE_LEAST_SIZE"),
                                         ("exact", dict(least_notional={m: "4.2" for m in (A, B, C, D)}), feed, "ATTEMPTED_INTENT"),
                                         ("thin", dict(), [dict(e, asks=[["0.42", "9"]]) if e["asset_id"] == yes(A) else dict(e, asks=[["0.60", "9"]]) for e in feed], "TOO_LITTLE_DEPTH")):
        case = Fourth(tmp_path / name, policy=change)
        case.go(capsys, pair_4(A, "0.50"), events)
        assert case.said()[f"cycle:{A}:YES"] == reason, name


def explore_4(market, p="0.50", **more) -> list[dict]:
    return pair_4(market, p, programme="EXPLORE", width=more.pop("width", "0.30"), **more)


DAYS = 86_400


def test_the_bootstrap_buys_once_per_event_and_day_and_then_never_again(tmp_path, capsys) -> None:
    case, quotes = Fourth(tmp_path / "boot"), dict(y=("0.40", "0.42"), n=("0.58", "0.60"))

    def cycle(market, day, **more) -> str:
        start, tag = day * DAYS + 100 * len(case.dirs) * 10, str(len(case.dirs))
        case.go(capsys, explore_4(market, tag=tag, start=start, theme=more.get("theme")), [e for m in (A, B, C, D) for e in both(m, start, **quotes)], start=start)
        assert case.verify(capsys)[0] == 0
        return case.said()[f"cycle{tag}:{market}:YES"]
    assert cycle(A, 0) == "ATTEMPTED_INTENT"
    state = forward.closing_state(case.dirs[-1] / "run", True)
    assert state["tags"] == ["BOOTSTRAP"] and state["bootstrap"]["attempts"] == 1 and [f["event"] for f in state["bootstrap"]["fills"]] == [f"event:{A}"]
    assert Decimal(state["entries"][0]["quantity"]) == 3  # one unit of money at 0.42 needs three shares
    assert cycle(B, 0) == "COLD_START_WAIT"  # one a day
    assert cycle(C, 1, theme=f"event:{A}") == "OPEN_ENTRIES_OF_THEME_REACHED"
    assert cycle(B, 1) == cycle(C, 2) == cycle(D, 3) == "ATTEMPTED_INTENT"
    late = 15 * DAYS
    case.go(capsys, [], both(A, late), start=late)
    assert forward.closing_state(case.dirs[-1] / "run", True)["bootstrap"]["closed"] == "TIME_OVER"


def test_a_closed_bootstrap_stays_closed_whatever_a_new_plan_says(tmp_path, capsys) -> None:
    case = Fourth(tmp_path / "closed", policy=dict(bootstrap=dict(BOOT, max_fills=3, max_attempts=3, days=1)))
    case.go(capsys, [], both(A))
    first = forward.closing_state(case.dirs[-1] / "run", True)["bootstrap"]
    assert first["started_ns"] == at(45) and first["ends_ns"] == at(45) + DAYS * S and first["closed"] is None
    case.go(capsys, explore_4(A, tag="1", start=2 * DAYS), both(A, 2 * DAYS, y=("0.40", "0.42"), n=("0.58", "0.60")), start=2 * DAYS, changes=dict(policy=dict(bootstrap=dict(BOOT))))
    assert case.said()[f"cycle1:{A}:YES"] == "BOOTSTRAP_EXHAUSTED"  # and with standard entries in the portfolio it would say SHARE_CAP_REACHED
    closed = forward.closing_state(case.dirs[-1] / "run", True)["bootstrap"]
    assert closed["closed"] == "TIME_OVER" and closed["ends_ns"] == first["ends_ns"] and not closed["fills"]


def test_the_owner_record_ends_the_bootstrap_earlier(tmp_path, capsys) -> None:
    case = Fourth(tmp_path / "record", policy=dict(entries_until_ns=at(500)))
    case.go(capsys, [], both(A))
    assert forward.closing_state(case.dirs[-1] / "run", True)["bootstrap"] == dict(started_ns=at(45), ends_ns=at(500), attempts=0, fills=[], closed="TIME_OVER")


def test_a_crash_never_gives_a_bootstrap_attempt_back(tmp_path, capsys, monkeypatch) -> None:
    case, feed = Fourth(tmp_path / "crash"), both(A, y=("0.40", "0.42"), n=("0.58", "0.60"))
    _, argv = case.files(explore_4(A), feed)
    real = PaperEngine.submit
    monkeypatch.setattr(PaperEngine, "submit", lambda self, intent: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        forward.main(argv)
    monkeypatch.setattr(PaperEngine, "submit", real)
    capsys.readouterr()
    assert cli(capsys, *argv)[0] == 0
    case.dirs.append(case.folder)
    state = forward.closing_state(case.dirs[-1] / "run", True)["bootstrap"]
    assert state["attempts"] == 1 and state["fills"] == [] and case.verify(capsys)[0] == 0


def test_a_standard_entry_never_waits_for_the_share_and_the_share_has_its_own_name(tmp_path, capsys) -> None:
    case, quotes = Fourth(tmp_path / "share", policy=dict(bootstrap=dict(BOOT, max_fills=3, max_attempts=3, days=1))), dict(y=("0.40", "0.42"), n=("0.58", "0.60"))
    case.go(capsys, pair_4(A, "0.50"), both(A, **quotes))
    start = 2 * DAYS
    case.go(capsys, explore_4(B, tag="1", start=start) + pair_4(C, "0.50", tag="1", start=start), both(B, start, **quotes) + both(C, start, **quotes), start=start)
    assert case.said()[f"cycle1:{C}:YES"] == "ATTEMPTED_INTENT" and case.said()[f"cycle1:{B}:YES"] == "SHARE_CAP_REACHED"


def test_the_ideas_are_tried_in_the_order_of_their_score(tmp_path, capsys, monkeypatch) -> None:
    quotes = dict(y=("0.40", "0.42"), n=("0.58", "0.60"))
    feed = both(A, **quotes) + both(B, **quotes) + both(C, y=("0.02", "0.04"), n=("0.96", "0.98"))
    ideas = explore_4(A, "0.50", width="0.60") + explore_4(B, "0.50", width="0.25") + explore_4(C, "0.30", width="0.21")
    case = Fourth(tmp_path / "ranked", exploration=dict(comparator_percent=10, seed="synthetic-seed-1"))
    case.go(capsys, ideas, feed)
    judged = case.judged()
    # The idea that is refused never takes the place of one that may be tried.
    assert case.said()[f"cycle:{C}:YES"] == "MARKET_DISAGREEMENT_UNRESOLVED" and judged["arm"] in ("BEST_SCORE", "SEEDED_COMPARATOR")
    assert set(judged["propensity"]) == {f"cycle:{A}:YES", f"cycle:{B}:YES"} and sum(map(Fraction, judged["propensity"].values())) == 1
    first = judged["order"][0]
    other = ({f"cycle:{A}:YES", f"cycle:{B}:YES"} - {first}).pop()
    assert case.said()[first] == "ATTEMPTED_INTENT" and case.said()[other] == "ANOTHER_IDEA_OF_THE_MENU_WAS_CHOSEN"
    if judged["arm"] == "BEST_SCORE":
        assert first == f"cycle:{B}:YES"
    assert Decimal(judged["pairs"][f"cycle:{B}:YES"]["score"]) > Decimal(judged["pairs"][f"cycle:{A}:YES"]["score"])


def test_a_version_4_plan_follows_a_version_3_portfolio_and_not_the_other_way(tmp_path, capsys) -> None:
    case = Fourth(tmp_path / "change")
    case.fourth = False
    case.go(capsys, pair(A, "0.60"), both(A))
    case.fourth = True
    case.go(capsys, [leave_4(A, "0.10", tag="1", start=SEG)], both(A, SEG))
    assert case.said() == {f"cycle1:{A}:EXIT": "ATTEMPTED_INTENT"} and not case.state().account.positions and case.verify(capsys)[0] == 0
    with pytest.raises(forward.ForwardStop, match="OPENING_INVALID"):
        forward.closing_state(case.dirs[-1] / "run")


def test_an_exit_is_judged_with_the_same_shrinkage(tmp_path, capsys) -> None:
    case = Fourth(tmp_path / "exit", exploration=dict(), rule=dict(min_edge="0.03"))
    case.go(capsys, pair_4(A, "0.50"), both(A, y=("0.40", "0.42"), n=("0.58", "0.60")))
    # A value of 0.365 against a market of 0.41 is 0.37625 after the shrinkage; the bid of 0.40 is not 0.03 better.
    case.go(capsys, [leave_4(A, "0.365", tag="1", start=SEG)], both(A, SEG, y=("0.40", "0.42"), n=("0.58", "0.60")))
    assert case.said()[f"cycle1:{A}:EXIT"] == "EDGE_BELOW_MIN"
    done = terminals(forward.read_ledger(case.dirs[-1] / "run" / forward.LEDGER))[f"cycle1:{A}:EXIT"]
    assert Decimal(done["probability_used"]) == Decimal("0.37625")


def test_a_version_4_file_is_checked_part_by_part(tmp_path, capsys) -> None:
    case, feed, good = Fourth(tmp_path / "parts"), both(A), pair_4(A, "0.45")
    for change in (dict(shrinkage="0.10"), dict(shrinkage="0.26"), dict(ranking_weight="0.70"), dict(bootstrap=dict(BOOT, max_fills=6)), dict(bootstrap=dict(BOOT, days=15)),
                   dict(entries_until_ns="1"), dict(least_notional={A: "1"}), dict(least_notional={m: 1 for m in (A, B, C, D)}), dict(least_notional={m: "0" for m in (A, B, C, D)}), dict(more=1)):
        assert case.refuses(capsys, good, feed, changes=dict(policy=change)) == "PLAN_INVALID", change
    assert case.refuses(capsys, good, feed, changes=dict(binding=dict(market_fee_rates=None))) == "PLAN_INVALID"
    assert case.refuses(capsys, good, feed, changes=dict(exploration=dict(window=50))) == "PLAN_INVALID"
    for change in (dict(width="-0.1"), dict(width="1.1"), dict(width=None), dict(review={}), dict(review=second_look("1.2")), dict(review=second_look("0.3", True)), dict(review=second_look("0.3", 1, 1))):
        assert case.refuses(capsys, [dict(r, **change) for r in good], feed) == "CANDIDATES_INVALID", change
    assert case.refuses(capsys, [good[0], dict(good[1], width="0.2")], feed) == "CANDIDATES_INVALID"


def policy_5(**change) -> dict:
    return {**{k: v for k, v in policy_4().items() if k != "least_notional"}, "least_shares": {}, "research_only": [], **change}


class Fifth(Fourth):
    fifth = True


def test_version_5_reads_the_least_order_as_shares_and_keeps_one_dollar(tmp_path, capsys) -> None:
    feed, every = both(A, y=("0.40", "0.42"), n=("0.58", "0.60")), (A, B, C, D)
    for name, least, p, events, reason in (("unknown", None, "0.50", feed, "LEAST_ORDER_UNKNOWN"), ("more", "10.1", "0.50", feed, "ORDER_BELOW_THE_LEAST_SIZE"), ("exact", "10", "0.50", feed, "ATTEMPTED_INTENT"),
                                           # five shares are allowed here, and ten of them for four cents each are still no whole dollar
                                           ("cents", "5", "0.10", both(A, y=("0.02", "0.04"), n=("0.96", "0.98")), "ORDER_BELOW_THE_LEAST_SIZE")):
        case = Fifth(tmp_path / name, policy=dict(least_shares={m: least for m in every}))
        case.go(capsys, pair_4(A, p, review=second_look(p, 2)), events)
        assert case.said()[f"cycle:{A}:YES"] == reason and case.verify(capsys)[0] == 0, name
    # An entry of the learning share takes the smallest order: 5 shares, or as many as one dollar buys.
    for price, other, shares in ((("0.40", "0.42"), ("0.58", "0.60"), "5"), (("0.08", "0.10"), ("0.90", "0.92"), "10")):
        assert forward._smallest(policy_5(least_shares={A: "5"}), A, Decimal(price[1])) == Decimal(shares)
    assert forward._smallest(policy_4(least_notional={A: "5"}), A, Decimal("0.42")) == 12  # an older plan keeps its own reading
    boot = Fifth(tmp_path / "boot")
    boot.go(capsys, explore_4(A), feed)
    bought = list(boot.state().orders)
    assert [Decimal(o.quantity) for o in bought] == [Decimal(5)], bought


def test_a_research_market_is_judged_like_every_other_and_never_sent(tmp_path, capsys) -> None:
    feed = [e for m in (A, B, C) for e in both(m, y=("0.40", "0.42"), n=("0.58", "0.60"))]
    case = Fifth(tmp_path / "research", policy=dict(research_only=sorted((A, C))))
    rows = pair_4(A, "0.50") + pair_4(B, "0.50") + pair_4(C, "0.42")
    case.go(capsys, rows, feed)
    said, pairs = case.said(), case.judged()["pairs"]
    assert (said[f"cycle:{A}:YES"], said[f"cycle:{B}:YES"], said[f"cycle:{C}:YES"]) == ("RESEARCH_ONLY", "ATTEMPTED_INTENT", "EDGE_BELOW_MIN")
    assert {k: v for k, v in pairs[f"cycle:{A}:YES"].items() if k not in ("market_id", "reason")} == {k: v for k, v in pairs[f"cycle:{B}:YES"].items() if k not in ("market_id", "reason")}
    assert {o.market_id for o in case.state().orders} == {B} and case.verify(capsys)[0] == 0
    # The learning share and its bootstrap send nothing either, and no attempt is used.
    boot = Fifth(tmp_path / "boot", policy=dict(research_only=[A]))
    boot.go(capsys, explore_4(A), both(A, y=("0.40", "0.42"), n=("0.58", "0.60")))
    assert boot.said()[f"cycle:{A}:YES"] == "RESEARCH_ONLY" and not boot.state().orders and not forward.closing_state(boot.dirs[-1] / "run", True)["bootstrap"]["attempts"]


def test_a_held_market_without_a_price_no_longer_stops_the_sale_of_another(tmp_path, capsys) -> None:
    """R006. Two positions; in the second cycle only one of them has a book. Version 4 kept both, version 5 sells the one that can be sold."""
    near = dict(y=("0.40", "0.42"), n=("0.58", "0.60"))
    for kind, left in ((Fourth, {A, B}), (Fifth, {B})):
        case = kind(tmp_path / kind.__name__)
        case.go(capsys, pair_4(A, "0.50") + pair_4(B, "0.50"), both(A, **near) + both(B, **near))
        assert {p.market_id for p in case.state().account.positions} == {A, B}
        case.go(capsys, [leave_4(A, "0.10", tag="1", start=SEG)], both(A, SEG, **near))
        assert {p.market_id for p in case.state().account.positions} == left and case.verify(capsys)[0] == 0
        assert ("MARKET_DATA_UNAVAILABLE" in {r for d in case.state().risk_decisions for r in d.reason_codes}) is (kind is Fourth)


def test_only_a_version_5_plan_has_the_new_places_and_names(tmp_path, capsys) -> None:
    feed, good, every = both(A), pair_4(A, "0.45"), (A, B, C, D)
    new, old = Fifth(tmp_path / "new"), Fourth(tmp_path / "old")
    new.go(capsys, good, feed, changes=dict(open_entries=dict(theme=2, topic=6, all=16)))
    for change in (dict(open_entries=dict(theme=2, topic=6, all=17)), dict(policy=dict(least_shares={A: "5"})), dict(policy=dict(least_shares={m: "0" for m in every})), dict(policy=dict(least_notional={m: "5" for m in every})),
                   dict(policy=dict(research_only=None)), dict(policy=dict(research_only=[1])), dict(policy=dict(research_only=[A, A])), dict(policy=dict(research_only=sorted((A, B))[::-1])), dict(policy=dict(research_only=["0xother"])), dict(risk_limits=dict(unpriced_holdings=None)), dict(risk_limits=dict(unpriced_holdings="IGNORE"))):
        assert new.refuses(capsys, good, feed, changes=change) == "PLAN_INVALID", change
    for change in (dict(open_entries=dict(theme=2, topic=6, all=9)), dict(policy=dict(research_only=[])), dict(policy=dict(least_shares={m: "5" for m in every})), dict(risk_limits=dict(unpriced_holdings="WORST_CASE"))):
        assert old.refuses(capsys, good, feed, changes=change) == "PLAN_INVALID", change


def forged(path: Path, change) -> None:
    """The ledger of a run with changed rows and every hash worked out again, as somebody who wants to hide the change would do."""
    entries = change([dict(kind=e["kind"], body=json.loads(json.dumps(e["body"]))) for e in forward.read_ledger(path)])
    prev, lines = None, []
    for seq, entry in enumerate(entries):
        whole = dict(seq=seq, prev=prev, kind=entry["kind"], body=entry["body"], hash=forward._entry_hash(seq, prev, entry["kind"], entry["body"]))
        prev = whole["hash"]
        lines.append(forward.canonical(whole) + b"\n")
    path.write_bytes(b"".join(lines))


def test_a_changed_judgement_is_found_cold(tmp_path, capsys) -> None:
    """R010. A changed value, reason, book, place or order of the rows with recomputed hashes is refused."""
    of = lambda entries, kind: [e for e in entries if e["kind"] == kind]  # noqa: E731
    near = dict(y=("0.40", "0.42"), n=("0.58", "0.60"))

    def refuses(name, rows, feed, change, answer="JUDGEMENT_CHANGED") -> None:
        case = Fourth(tmp_path / name)
        case.go(capsys, rows, feed)
        path = case.dirs[0] / "run" / forward.LEDGER
        honest = path.read_bytes()
        assert case.verify(capsys)[1]["status"] == "VERIFIED"
        forged(path, lambda entries: change(entries, case) or entries)
        assert path.read_bytes() != honest and refused(case.verify(capsys)) == answer, name

    def value(entries, _case):
        of(entries, "JUDGED")[0]["body"]["pairs"][f"cycle:{A}:YES"]["market"] = "0.45"

    def earlier_book(entries, case):  # a whole and true judgement of a book that was no longer the last one
        found, plan = of(entries, "JUDGED")[0], entries[0]["body"]["plan"]
        rows = [e["body"]["candidate"] for e in sorted(of(entries, "STARTED"), key=lambda e: e["body"]["row_index"])]
        with PaperStore(case.dirs[0] / "run" / forward.PAPER) as store:
            old = [e for e in store.events() if e.event_type == "MARKET_EVENT"][1]
            state = forward._replay_journal(tuple(e for e in store.events() if e.sequence <= old.sequence))
        choice = of(entries, "RUN_INVOKED")[0]["body"]["choices"]
        again = dict(forward.judge(state, plan, rows, choice), paper_head=dict(found["body"]["paper_head"], sequence=old.sequence, event_hash=old.event_hash))
        assert again["pairs"] != found["body"]["pairs"]
        found["body"] = json.loads(json.dumps(again))

    def judged_last(entries, _case):
        found = entries.pop(next(n for n, e in enumerate(entries) if e["kind"] == "JUDGED"))
        entries.insert(max(n for n, e in enumerate(entries) if e["kind"] == "TERMINAL") + 1, found)

    def other_order(entries, _case):
        first = next(n for n, e in enumerate(entries) if e["kind"] == "STARTED")
        last = max(n for n, e in enumerate(entries) if e["kind"] == "TERMINAL")
        pairs = [entries[n:n + 2] for n in range(first, last + 1, 2)]
        entries[first:last + 1] = [e for two in reversed(pairs) for e in two]

    def other_reason(entries, _case):
        next(e for e in of(entries, "TERMINAL") if e["body"].get("reason") == "MARKET_DISAGREEMENT_UNRESOLVED")["body"]["reason"] = "EDGE_BELOW_MIN"

    def other_choice(entries, _case):
        next(e for e in of(entries, "TERMINAL") if e["body"]["terminal_class"] == "ATTEMPTED_INTENT")["body"]["probability_used"] = "0.99"

    def no_place(entries, _case):
        entries[:] = [e for e in entries if e["kind"] != "RESERVED"]

    def late_place(entries, _case):
        place = entries.pop(next(n for n, e in enumerate(entries) if e["kind"] == "RESERVED"))
        entries.insert(max(n for n, e in enumerate(entries) if e["kind"] == "TERMINAL") + 1, place)

    refuses("value", pair_4(A, "0.50"), both(A, **near), value)
    refuses("book", pair_4(A, "0.50"), both(A, y=("0.30", "0.32"), n=("0.68", "0.70"), times=(1,)) + both(A, times=(44, 46, 599), **near), earlier_book)
    refuses("last", pair_4(A, "0.50"), both(A, **near), judged_last)
    refuses("order", pair_4(A, "0.50") + pair_4(B, "0.55"), both(A, **near) + both(B, **near), other_order)
    refuses("reason", pair_4(A, "0.30"), both(A, y=("0.02", "0.04"), n=("0.96", "0.98")), other_reason)
    refuses("choice", pair_4(A, "0.50"), both(A, **near), other_choice)
    unfilled = both(A, times=(1, 44), **near)
    refuses("place", explore_4(A), unfilled, no_place)
    refuses("late", explore_4(A), unfilled, late_place)


def test_what_a_cycle_leaves_for_learning_names_every_judged_market(tmp_path, capsys) -> None:
    case = Fourth(tmp_path / "facts")
    case.go(capsys, pair_4(A, "0.50") + explore_4(B), both(A, y=("0.40", "0.42"), n=("0.58", "0.60")))
    facts = forward.cycle_facts(case.dirs[0] / "run")
    assert facts["bootstrap"]["attempts"] == 0 and set(facts["judged"]) == {f"cycle:{A}:YES", f"cycle:{B}:YES"}
    assert facts["judged"][f"cycle:{B}:YES"]["reason"] == "MARKET_BENCHMARK_MISSING" and facts["judged"][f"cycle:{A}:YES"]["reason"] is None
