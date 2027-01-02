"""S10-PAPER-FORWARD-01: finite offline research-paper forward decision and evidence loop.

Turns a pre-frozen research-only plan plus a time-ordered imported candidate file into native
WP173 research-paper intents, records every candidate occurrence in an append-only hash-chained
ledger, reconciles that full funnel with the unchanged native snapshot and, only for a matching
StrategyVersion, feeds the snapshot to the native PERFORMANCE_UPDATE through an offline
FakeHermesBackend.

Subcommands: ``run`` (finite run-once; rerun on the same run directory resumes), ``verify``
(cold, read-only) and ``feedback`` (optional, offline). Explicit paths only. No product,
provider or account network (a guard fails the run on any socket use), no scheduler, no
credentials, no order or live path. Every result is simulated research paper evidence with no
execution authority; nothing here is a venue return, edge, qualification or OOS claim.

A version 2 plan (S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01) adds one bounded programme of uncertain ideas beside the
standard one. Each row is tagged STANDARD or EXPLORE. Of a menu of ideas one is chosen by a recorded rule with its
propensity, and it may enter only while the share of first-filled entries, the virtual loss limits and the unchanged native
risk check all allow it. The share is a limit and never a duty. Version 1 plans run and verify exactly as before.

A new run directory carries a gap rule (S10-CAP-PAPER-BOOK-GAP-CLOSURE-01): a recorded book that nobody can trade on reaches
the unchanged engine as a named native gap. See section "Books that nobody can trade on" of the contract.

A version 3 plan is one cycle of the standing paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01). It binds the opening portfolio,
the learned choice and the segment before the decision, goes on from the closed store of the cycle before, freezes both sides
of a market, exits what is held and reads a thinned feed that decides and fills like every event.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation
from fractions import Fraction
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Iterable, Iterator

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.paper_trading import PaperEngine, PaperMarketEvent, PaperRiskLimits, PaperStore  # noqa: E402
from src.paper_trading.engine import _replay_journal, valid_marks  # noqa: E402
from src.paper_trading.models import (  # noqa: E402
    PaperTradingError, build_paper_intent, build_research_strategy_binding, canonical_json_bytes, dataclass_from_mapping,
    decimal_value, validate_market_event,
)
from src.paper_trading.runtime import Wp169ReadOnlyTail  # noqa: E402
from src.research_runtime import paper_policy as PP  # noqa: E402
from src.research_runtime.paper_performance_bridge import (  # noqa: E402
    build_research_paper_performance_snapshot, snapshot_to_mapping,
)
from src.research_runtime.hermes_controlled_runtime import autonomous_feedback as fb  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import strategy_manager as sm  # noqa: E402
from src.data_layer.analytical_research import research_feedback as learned  # noqa: E402
from src.strategy_lifecycle import load_strategy_lifecycle_store  # noqa: E402
from tools.alpha.run_discovery_learning_proof import (  # noqa: E402
    ProofStop, _EchoDraftBackend, canonical, no_network,
)

PLAN_SCHEMA = "s10-paper-forward-plan-v1"
CANDIDATES_SCHEMA = "s10-paper-forward-candidates-v1"
REPLAY_SCHEMA = "s10-paper-forward-replay-v1"
FEEDBACK_SCHEMA = "s10-paper-forward-feedback-input-v1"
REPORT_SCHEMA = "s10-paper-forward-report-v1"
PLAN_SCHEMA_V2, CANDIDATES_SCHEMA_V2, REPORT_SCHEMA_V2 = (
    "s10-paper-forward-plan-v2", "s10-paper-forward-candidates-v2", "s10-paper-forward-report-v2")
PLAN_SCHEMA_V3, CANDIDATES_SCHEMA_V3, REPORT_SCHEMA_V3 = (
    "s10-paper-forward-plan-v3", "s10-paper-forward-candidates-v3", "s10-paper-forward-report-v3")
PLAN_SCHEMA_V4, CANDIDATES_SCHEMA_V4, REPORT_SCHEMA_V4, OPENING_SCHEMA_V2 = (
    "s10-paper-forward-plan-v4", "s10-paper-forward-candidates-v4", "s10-paper-forward-report-v4", "s10-paper-forward-opening-v2")
PLAN_SCHEMA_V5 = "s10-paper-forward-plan-v5"  # a version 4 plan with more places, the least order in shares and markets that are only judged
WITH_POLICY = (PLAN_SCHEMA_V4, PLAN_SCHEMA_V5)
OPENING_SCHEMA, CHOICES_SCHEMA_V2, ENDS_SCHEMA = "s10-paper-forward-opening-v1", "s10-research-choices-v2", "s10-paper-forward-ends-v1"
ENTRY, EXIT, HORIZON = ROW_KINDS = ("ENTRY", "EXIT", "HORIZON_REACHED")
MAX_LEVELS, MARK_NS = 5, 60 * 1_000_000_000
EXPLORATION_SCHEMA, CHOICES_SCHEMA = "s10-paper-exploration-v1", "s10-research-choices-v1"
STANDARD, EXPLORE = PROGRAMMES = ("STANDARD", "EXPLORE")
BOOTSTRAP, SAME_BOOK, WINDOW_V4 = "BOOTSTRAP", Decimal("0.02"), 100  # the third is a tag of an uncertain entry, never a programme of its own
MAX_MENU, MAX_REFERENCES = 16, 8
MAX_NEW_EVENTS, ROUNDING = 5_000_000, Decimal("1e-12")  # the tick asks for less; a longer backlog is applied by hand
RULE = "FAIR_VALUE_EDGE_V1"
RESEARCH_POLICY = "NON_CONFIRMATORY_RESEARCH_PAPER"
LEDGER, PAPER, REPORT = "ledger.jsonl", "paper_store.sqlite3", "report.json"
NO_TRADE_CLASSES = ("ABSTAINED_NO_TRADE", "SOURCE_FUTURE", "SOURCE_STALE", "SOURCE_GAP",
                    "WRONG_SCOPE", "COST_UNKNOWN")
INTENT_CLASSES = ("ATTEMPTED_INTENT", "RECOVERED")
TERMINAL_CLASSES = NO_TRADE_CLASSES + INTENT_CLASSES + ("INTERRUPTED_OR_UNKNOWN",)
ORDER_STATUSES = ("PENDING_RISK", "OPEN", "PARTIALLY_FILLED", "REJECTED", "FILLED", "CANCELLED", "EXPIRED")
CLOSED_STATUSES = ("REJECTED", "FILLED", "CANCELLED", "EXPIRED")
SOURCE_LABELS = {"WP169": "WP169_ACCEPTED_OBSERVATION", "SYNTHETIC_TEST_ONLY": "SYNTHETIC_TEST_ONLY",
                 "IMPORTED_UNVERIFIED": "IMPORTED_UNVERIFIED_MARKET_EVENTS"}
_PLAN_KEYS = {"schema", "frozen_at_ns", "session_label", "binding", "risk_limits", "rule", "fee",
              "outcome_handling", "strategy_version_id"}
_CANDIDATE_KEYS = {"occurrence_id", "market_id", "asset_id", "fair_value", "source_time_ns", "decision_time_ns"}
_EVENT_KEYS = {"kind", "market_id", "asset_id", "event_time_ns", "receive_time_ns", "lineage", "bids", "asks",
               "side", "price", "size", "winner_asset_id"}
GAP_RULE, ADDED = "s10-paper-book-gap-v1", "book-gap-v1:"
GAP_REASONS = ("EMPTY_BOOK", "EMPTY_BID", "EMPTY_ASK", "CROSSED", "LOCKED", "AWAITING_SNAPSHOT", "HEAL_HELD")


_EXPLORATION_KEYS = {"schema_id", "target_percent", "upper_percent", "window", "standard_first", "thesis_percent", "aggregate_percent",
                     "daily_loss_percent", "comparator_percent", "min_edge", "seed"}
_HYPOTHESIS_KEYS = {"claim", "rationale", "theme", "p_low", "p_high", "supports", "contradicts", "sources", "exit_rule", "holding_until_ns",
                    "alternative", "said"}
_PLAN_KEYS_V3 = {"exploration", "opening_sha256", "choices_sha256", "segment", "assets", "open_entries"}
_ROW_KEYS_V3 = {"programme", "menu_id", "hypothesis", "kind", "side", "pair_id", "theme", "topic", "holding_until_ns", "signal_sha256", "input_times_ns"}
_PLAN_KEYS_V4, _ROW_KEYS_V4 = _PLAN_KEYS_V3 | {"policy"}, _ROW_KEYS_V3 | {"width", "review"}
_ENTRY_KEYS = {"occurrence_id", "programme", "theme", "topic", "market_id", "asset_id", "quantity", "basis", "net", "days", "bought", "paid", "quote",
               "holding_until_ns"}


class ForwardStop(Exception):
    """Fail-closed stop with a stable reason code."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise ForwardStop(code)


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _int_ns(value: object) -> bool:
    return type(value) is int and value >= 0


def _dec(value: object, code: str) -> Decimal:
    _require(type(value) is str, code)
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ForwardStop(code) from None
    _require(number.is_finite(), code)
    return number


def _reject_float(_text: str) -> None:
    raise ValueError("float")


def _load_json(path: Path, code: str, *, floats: bool = False) -> tuple[dict, bytes]:
    """Prices, sizes and money stay decimal strings; only the native usage record may carry floats."""
    try:
        raw = Path(path).read_bytes()
        value = json.loads(raw, parse_float=None if floats else _reject_float)
    except (OSError, ValueError, RecursionError):
        raise ForwardStop(code) from None
    _require(type(value) is dict, code)
    return value, raw


def _outside_repo(path: Path) -> Path:
    resolved = Path(path).resolve()
    _require(resolved != REPO_ROOT and REPO_ROOT not in resolved.parents, "PATH_INSIDE_REPOSITORY")
    return resolved


# ---------------------------------------------------------------- plan, candidates, market source

def load_plan(path: Path) -> tuple[dict, str, object, PaperRiskLimits]:
    plan, raw = _load_json(path, "PLAN_INVALID")
    fourth = plan.get("schema") in WITH_POLICY
    third = fourth or plan.get("schema") == PLAN_SCHEMA_V3
    second = third or plan.get("schema") == PLAN_SCHEMA_V2
    _require(set(plan) == _PLAN_KEYS | (_PLAN_KEYS_V4 if fourth else _PLAN_KEYS_V3 if third else {"exploration"} if second else set())
             and plan["schema"] == (plan["schema"] if fourth else PLAN_SCHEMA_V3 if third else PLAN_SCHEMA_V2 if second else PLAN_SCHEMA) and _int_ns(plan["frozen_at_ns"])
             and type(plan["session_label"]) is str and plan["session_label"]
             and plan["outcome_handling"] == "NATIVE_SETTLEMENT_ONLY"
             and (plan["strategy_version_id"] is None or type(plan["strategy_version_id"]) is str),
             "PLAN_INVALID")
    args = plan["binding"]
    _require(type(args) is dict and args.get("reserved_evidence_policy") == RESEARCH_POLICY
             and args.get("reserved_evidence_refs") == [], "PLAN_NOT_RESEARCH_ONLY")
    rule = plan["rule"]
    _require(type(rule) is dict and set(rule) == {"name", "min_edge", "max_quantity"} and rule["name"] == RULE,
             "PLAN_INVALID")
    _require(_dec(rule["max_quantity"], "PLAN_INVALID") > 0 and _dec(rule["min_edge"], "PLAN_INVALID") >= 0,
             "PLAN_INVALID")
    _require(type(plan["fee"]) is dict and type(plan["risk_limits"]) is dict, "PLAN_INVALID")
    try:
        binding = build_research_strategy_binding(**{k: tuple(v) if type(v) is list else v for k, v in args.items()})
        limits = PaperRiskLimits(**plan["risk_limits"])
    except (TypeError, PaperTradingError):
        raise ForwardStop("PLAN_INVALID") from None
    _require(binding.research_paper_only and not binding.live_promotion_eligible and not binding.gate_c_eligible
             and Decimal(binding.real_capital_usd) == 0, "PLAN_NOT_RESEARCH_ONLY")
    if second:
        _require(binding.execution_mode == "AGGRESSIVE_TAKER" and _exploration_ok(plan["exploration"]), "PLAN_INVALID")
    if third:
        _require(binding.order_ttl_ns is None and _third_ok(plan), "PLAN_INVALID")
    _require(_fourth_ok(plan, binding) if fourth else binding.market_fee_rates is None, "PLAN_INVALID")
    _require(limits.unpriced_holdings == ("WORST_CASE" if plan["schema"] == PLAN_SCHEMA_V5 else None), "PLAN_INVALID")
    return plan, _sha_bytes(raw), binding, limits


def _hex(value: object) -> bool:
    return type(value) is str and len(value) == 64 and set(value) <= set("0123456789abcdef")


def _third_ok(plan: dict) -> bool:
    """The parts that bind one cycle to its opening portfolio, its learned choice and its segment."""
    segment, most = plan["segment"], plan["open_entries"]
    entries, in_play = (PP.MAX_ENTRIES, PP.MAX_IN_PLAY) if plan["schema"] == PLAN_SCHEMA_V5 else (PP.OLD_ENTRIES, PP.OLD_IN_PLAY)
    return _hex(plan["opening_sha256"]) and _hex(plan["choices_sha256"]) \
        and type(segment) is dict and set(segment) == {"number", "opened_ns", "decision_ns"} and all(map(_int_ns, segment.values())) \
        and segment["opened_ns"] < plan["frozen_at_ns"] < segment["decision_ns"] \
        and type(plan["assets"]) is dict and len(plan["assets"]) <= 2 * in_play and all(_short(a, 200) and _short(m, 200) for a, m in plan["assets"].items()) \
        and type(most) is dict and set(most) == {"theme", "topic", "all"} and all(type(v) is int and 1 <= v <= entries for v in most.values())


def _fourth_ok(plan: dict, binding) -> bool:
    """The policy that a version 4 cycle decides with, and the exact fee and least order of every market in play."""
    value, most, fifth = plan["policy"], plan["exploration"], plan["schema"] == PLAN_SCHEMA_V5
    least = "least_shares" if fifth else "least_notional"
    if type(value) is not dict or set(value) != {"shrinkage", "ranking_weight", "bootstrap", "entries_until_ns", least, *(("research_only",) if fifth else ())}:
        return False
    only = value["research_only"] if fifth else []
    if type(only) is not list or not all(type(m) is str for m in only) or only != sorted(set(only) & set(binding.allowed_market_ids)):
        return False
    return PP.knob_ok("shrinkage", value["shrinkage"], fifth) \
        and PP.knob_ok("ranking_weight", value["ranking_weight"]) and PP.bootstrap_ok(value["bootstrap"]) and _int_ns(value["entries_until_ns"]) and most["window"] == WINDOW_V4 \
        and binding.market_fee_rates is not None and type(value[least]) is dict and tuple(sorted(value[least])) == binding.allowed_market_ids \
        and all(v is None or _dec(v, "PLAN_INVALID") > 0 for v in value[least].values())


def _exploration_ok(value: object) -> bool:
    """The frozen limits of the uncertain programme. The owner may tighten them; no plan can widen them."""
    if type(value) is not dict or set(value) != _EXPLORATION_KEYS or value["schema_id"] != EXPLORATION_SCHEMA:
        return False
    whole = ((5, 20, "target_percent"), (value["target_percent"], 20, "upper_percent"), (20, 1000, "window"), (4, 100, "standard_first"),
             (10, 50, "comparator_percent"))
    if not all(type(value[k]) is int for _low, _high, k in whole) or not all(low <= value[k] <= high for low, high, k in whole):
        return False
    loss = [_dec(value[k], "PLAN_INVALID") for k in ("thesis_percent", "aggregate_percent", "daily_loss_percent")]
    return all(0 < x <= limit for x, limit in zip(loss, (1, 5, 2))) and _dec(value["min_edge"], "PLAN_INVALID") >= 0 \
        and type(value["seed"]) is str and 8 <= len(value["seed"]) <= 128


def fee_scenario(plan: dict, binding) -> str:
    """Return the fee label, or COST_UNKNOWN when the plan fee is not a proven upper bound."""
    fee = plan["fee"]
    if fee.get("basis") == "SYNTHETIC_TEST_ONLY" and set(fee) == {"basis"}:
        return "SYNTHETIC_TEST_ONLY"
    if set(fee) != {"basis", "fee_rate", "fee_exponent", "maker_rebate_bps"} \
            or fee["basis"] != "CONSERVATIVE_UPPER_BOUND_ESTIMATE":
        return "COST_UNKNOWN"
    try:
        rate, rebate = _dec(fee["fee_rate"], "X"), _dec(fee["maker_rebate_bps"], "X")
    except ForwardStop:
        return "COST_UNKNOWN"
    # rate*(p(1-p))^e <= rate*p <= p*bps/1e4 for every p in [0,1] only when e >= 1 (integer).
    if (type(fee["fee_exponent"]) is not int or fee["fee_exponent"] < 1 or rate < 0 or rebate != 0
            or Decimal(binding.maker_rebate_bps) != 0 or Decimal(binding.fee_rate_bps) < rate * 10_000):
        return "COST_UNKNOWN"
    return "ESTIMATE"


def load_candidates_v3(path: Path, plan: dict) -> tuple[list[dict], str]:
    """The rows of one cycle. Every input is older than the freeze and every decision is later; both sides of a market come together."""
    value, raw = _load_json(path, "CANDIDATES_INVALID")
    rows, code, fourth = value.get("candidates"), "CANDIDATES_INVALID", plan["schema"] in WITH_POLICY
    _require(set(value) == {"schema", "candidates"} and value["schema"] == (CANDIDATES_SCHEMA_V4 if fourth else CANDIDATES_SCHEMA_V3) and type(rows) is list, code)
    for row in rows:
        _require(type(row) is dict and set(row) == _CANDIDATE_KEYS | (_ROW_KEYS_V4 if fourth else _ROW_KEYS_V3) and row["kind"] in ROW_KINDS and row["side"] in ("YES", "NO")
                 and all(_short(row[k], 200) for k in ("occurrence_id", "market_id", "asset_id", "theme", "topic"))
                 and plan["assets"].get(row["asset_id"]) == row["market_id"] and _int_ns(row["source_time_ns"]) and _int_ns(row["holding_until_ns"])
                 and type(row["input_times_ns"]) is dict and set(row["input_times_ns"]) == {"signal", "source", "fee"}, code)
        _require(0 <= _dec(row["fair_value"], code) <= 1 and row["programme"] in PROGRAMMES and _programme_ok(row), code)
        _require(row["decision_time_ns"] == plan["segment"]["decision_ns"], "DECISION_TIME_NOT_OF_THE_SEGMENT")
        times = list(row["input_times_ns"].values())
        if row["kind"] == HORIZON:
            _require(row["programme"] == STANDARD and Decimal(row["fair_value"]) == 0 and times == [None] * 3 and row["signal_sha256"] is None, code)
        else:
            _require(all(map(_int_ns, times)) and _hex(row["signal_sha256"]), code)
        _require(all(t < plan["frozen_at_ns"] for t in [row["source_time_ns"], *times] if t is not None), "INPUT_NOT_KNOWN_BEFORE_THE_FREEZE")
        if row["kind"] == ENTRY:
            _require(row["holding_until_ns"] > row["decision_time_ns"] and (row["programme"] == STANDARD or row["hypothesis"]["theme"] == row["theme"]
                                                                            and row["hypothesis"]["holding_until_ns"] == row["holding_until_ns"]), code)
        else:
            _require(row["programme"] == STANDARD and row["pair_id"] is None, code)
        _require(not fourth or _looked_at_ok(row), code)
    _require(len({r["occurrence_id"] for r in rows}) == len({r["asset_id"] for r in rows}) == len(rows), "CANDIDATES_OCCURRENCE_COLLISION")
    pairs: dict[str, list[dict]] = {}
    for row in rows:
        if row["kind"] == ENTRY:
            pairs.setdefault(row["pair_id"], []).append(row)
    exits = {r["market_id"] for r in rows if r["kind"] != ENTRY}
    for name, pair in pairs.items():  # the Yes row gives the pair its name and stands for the market
        yes = next((r for r in pair if r["side"] == "YES"), None)
        _require(len(pair) == 2 and yes is not None and yes["occurrence_id"] == name and yes["market_id"] not in exits, code)
        no = next(r for r in pair if r is not yes)
        _require(no["side"] == "NO" and Decimal(no["fair_value"]) == 1 - Decimal(yes["fair_value"])
                 and all(no[k] == yes[k] for k in ("market_id", "programme", "menu_id", "theme", "topic", "holding_until_ns", "signal_sha256", "input_times_ns", "source_time_ns", *(("width", "review") if fourth else ()))), code)
    _require(len({p[0]["market_id"] for p in pairs.values()}) == len(pairs) and len({r["menu_id"] for r in rows if r["programme"] == EXPLORE}) <= 1, code)
    order = [(row["kind"] == ENTRY, row["programme"] == EXPLORE, row["occurrence_id"]) for row in rows]
    _require(order == sorted(order), "CANDIDATES_NOT_IN_ORDER")
    return rows, _sha_bytes(raw)


def _looked_at_ok(row: dict) -> bool:
    """The width of the stated range and the second look at a forecast, both told for Yes. A row that only leaves has neither."""
    if row["kind"] != ENTRY:
        return row["width"] is None and row["review"] is None
    second = row["review"]
    return 0 <= _dec(row["width"], "CANDIDATES_INVALID") <= 1 and (second is None or type(second) is dict and set(second) == {"second", "primary", "fresh"} and type(second["primary"]) is int
                                                                  and 0 <= second["primary"] <= MAX_MENU and type(second["fresh"]) is bool
                                                                  and (second["second"] is None or 0 <= _dec(second["second"], "CANDIDATES_INVALID") <= 1))


def load_candidates(path: Path, frozen_at_ns: int, second: bool = False) -> tuple[list[dict], str]:
    value, raw = _load_json(path, "CANDIDATES_INVALID")
    rows = value.get("candidates")
    _require(set(value) == {"schema", "candidates"} and value["schema"] == (CANDIDATES_SCHEMA_V2 if second else CANDIDATES_SCHEMA)
             and type(rows) is list, "CANDIDATES_INVALID")
    previous, first = None, {}
    for row in rows:
        _require(type(row) is dict and set(row) == _CANDIDATE_KEYS | ({"programme", "menu_id", "hypothesis"} if second else set())
                 and all(type(row[k]) is str and row[k] for k in ("occurrence_id", "market_id", "asset_id"))
                 and _int_ns(row["source_time_ns"]) and _int_ns(row["decision_time_ns"]), "CANDIDATES_INVALID")
        fair = _dec(row["fair_value"], "CANDIDATES_INVALID")
        _require(0 <= fair <= 1, "CANDIDATES_INVALID")
        _require(frozen_at_ns < row["source_time_ns"] and frozen_at_ns < row["decision_time_ns"],
                 "PLAN_NOT_FROZEN_BEFORE_CANDIDATES")
        _require(previous is None or row["decision_time_ns"] >= previous, "CANDIDATES_NOT_TIME_ORDERED")
        previous = row["decision_time_ns"]
        first.setdefault(row["occurrence_id"], row)
        _require(not second or _programme_ok(row), "CANDIDATES_INVALID")
    # Native intent ids are content-derived; two occurrences on one asset at one decision time collide.
    keys = [(r["asset_id"], r["decision_time_ns"]) for r in first.values()]
    _require(len(keys) == len(set(keys)), "CANDIDATES_OCCURRENCE_COLLISION")
    return rows, _sha_bytes(raw)


def _short(value: object, limit: int = 400) -> bool:
    return type(value) is str and 0 < len(value.strip()) <= limit and value.isprintable()


def _programme_ok(row: dict) -> bool:
    """A standard row names no idea. An uncertain one names its whole idea: what speaks for it and against it, the range, its
    sources, how it ends and that doing nothing was the alternative. A missing part makes the file invalid, not the idea poor."""
    if row["programme"] == STANDARD:
        return row["menu_id"] is None and row["hypothesis"] is None
    h = row["hypothesis"]
    if row["programme"] != EXPLORE or not _short(row["menu_id"], 96) or type(h) is not dict or set(h) != _HYPOTHESIS_KEYS:
        return False
    low, high = _dec(h["p_low"], "CANDIDATES_INVALID"), _dec(h["p_high"], "CANDIDATES_INVALID")
    lists = all(type(h[k]) is list and 1 <= len(h[k]) <= MAX_REFERENCES for k in ("supports", "contradicts", "sources")) and type(h["said"]) is list
    return lists and all(_short(h[k]) for k in ("claim", "rationale", "exit_rule")) and _short(h["theme"], 96) and h["alternative"] == "NO_TRADE" \
        and 0 <= low <= Decimal(row["fair_value"]) <= high <= 1 and low < high and all(_short(x) for k in ("supports", "contradicts") for x in h[k]) \
        and all(type(s) is dict and set(s) == {"receipt_id", "known_since_ns"} and _short(s["receipt_id"], 128) and _int_ns(s["known_since_ns"]) for s in h["sources"]) \
        and _int_ns(h["holding_until_ns"]) and h["holding_until_ns"] > row["decision_time_ns"] and len(h["said"]) <= len(learned.ROLE_KINDS) \
        and all(type(s) is dict and set(s) == {"role", "prediction"} and learned.prediction_ok(s["role"], _number(s["prediction"])) for s in h["said"])


def _number(value: object) -> object:
    """A probability or cost that a role said is written as decimal text, as every number of these files."""
    return float(_dec(value, "CANDIDATES_INVALID")) if type(value) is str else value


def _levels(value: object) -> tuple[tuple[str, str], ...]:
    _require(type(value) is list and all(type(item) is list and len(item) == 2
                                         and all(type(x) is str for x in item) for item in value),
             "REPLAY_INVALID")
    return tuple((price, size) for price, size in value)


def load_replay(path: Path) -> tuple[list[PaperMarketEvent], str, str]:
    value, raw = _load_json(path, "REPLAY_INVALID")
    _require(set(value) == {"schema", "label", "events"} and value["schema"] == REPLAY_SCHEMA
             and value["label"] in ("SYNTHETIC_TEST_ONLY", "IMPORTED_UNVERIFIED")
             and type(value["events"]) is list, "REPLAY_INVALID")
    events, lineages, last = [], set(), None
    for item in value["events"]:
        _require(type(item) is dict and set(item) <= _EVENT_KEYS and _int_ns(item.get("receive_time_ns"))
                 and _int_ns(item.get("event_time_ns")) and type(item.get("lineage")) is str and item["lineage"] not in lineages, "REPLAY_INVALID")
        _require(last is None or item["receive_time_ns"] >= last, "REPLAY_NOT_TIME_ORDERED")
        last = item["receive_time_ns"]
        lineages.add(item["lineage"])
        try:
            events.append(PaperMarketEvent(
                item.get("kind"), item.get("market_id"), item.get("asset_id"), item["event_time_ns"],
                item["receive_time_ns"], item["lineage"], _levels(item.get("bids", [])),
                _levels(item.get("asks", [])), item.get("side"), item.get("price"), item.get("size"),
                item.get("winner_asset_id")))
        except TypeError:
            raise ForwardStop("REPLAY_INVALID") from None
    return events, _sha_bytes(raw), value["label"]


# ---------------------------------------------------------------- books that nobody can trade on

@dataclass
class _Asset:
    """What the gap rule remembers of one asset."""
    market: str | None = None
    native: bool = False  # a gap of the source is open
    local: bool = False  # a gap of this rule is open
    waits: bool = False  # only a whole book is trusted
    good: PaperMarketEvent | None = None  # the last usable trusted book


def _limits_of(rows: list, assets: dict) -> list:
    """The rows of the assets in play, with at most five levels of each side."""
    markets = set(assets.values())
    return [(replace(e, bids=e.bids[:MAX_LEVELS], asks=e.asks[:MAX_LEVELS]) if e.kind == "BOOK" else e, whole) for e, whole in rows
            if (e.asset_id in assets if e.asset_id is not None else e.market_id in markets)]


def with_ends(rows: list, ends: list[PaperMarketEvent]) -> list:
    """Ends from the catalogue after the rows of the same time. One market has one winner; a second one stops the cycle."""
    merged = sorted([*((e, w, 0) for e, w in rows), *((e, True, 1) for e in ends)], key=lambda r: (r[0].receive_time_ns, r[2]))
    winners, out = {}, []
    for event, whole, _ in merged:
        if event.kind == "RESOLUTION":
            known = winners.get(event.market_id)
            _require(None in (known, event.winner_asset_id) or known == event.winner_asset_id, "RESOLUTION_CONFLICT")
            if known is not None:
                continue
            if event.winner_asset_id is not None:
                winners[event.market_id] = event.winner_asset_id
        out.append((event, whole))
    return out


def marks_of(plan: dict, finish_ns: int) -> list[int]:
    """The times at which the thinned feed must agree with every event."""
    opened, decision, binding = plan["segment"]["opened_ns"], plan["segment"]["decision_ns"], plan["binding"]
    arrival = decision + binding["latency_ns"]
    return sorted({*range(opened, finish_ns, MARK_NS), decision, arrival, arrival + binding["markout_horizon_ns"], finish_ns})


def thinned(events: list[PaperMarketEvent], marks: list[int]) -> list[PaperMarketEvent]:
    """The events that decide, fill, cancel and mark like all of them: around every gap, heal and end, and around every mark."""
    keep, by_asset, markets = set(), {}, {}
    for i, event in enumerate(events):
        by_asset.setdefault(event.asset_id, []).append(i)
        if event.asset_id is not None:
            markets[event.asset_id] = event.market_id
    for asset, places in by_asset.items():
        books = [i for i in places if events[i].kind == "BOOK"]
        times, book_times = [events[i].receive_time_ns for i in places], [events[i].receive_time_ns for i in books]
        for mark in marks:
            for found, at in ((places, times), (books, book_times)):
                for cut in (bisect_left(at, mark), bisect_right(at, mark)):
                    keep.update(found[cut - 1:cut] if cut else ())
            keep.update(places[(first := bisect_left(times, mark)):first + 1])
        for n, i in enumerate(places):
            if events[i].kind in ("GAP_OPEN", "GAP_HEALED", "RESOLUTION"):
                keep.update(places[max(n - 1, 0):n + 2])
                keep.update(books[last - 1:last] if (last := bisect_left(books, i)) else ())
        if asset is not None:
            for i in (i for i in by_asset.get(None, ()) if events[i].kind == "RESOLUTION" and events[i].market_id == markets[asset]):
                keep.update(books[last - 1:last] if (last := bisect_left(books, i)) else ())
    return [events[i] for i in sorted(keep)]


def third_feed(plan: dict, rows: list, ends: list[PaperMarketEvent], finish_ns: int) -> list[PaperMarketEvent]:
    """The events of one version 3 cycle, always worked out from the whole segment up to its end."""
    known = [r for r in with_ends(_limits_of(rows, plan["assets"]), [e for e in ends if e.market_id in plan["assets"].values()]) if r[0].receive_time_ns <= finish_ns]
    return thinned(list(with_gaps(known, set(plan["assets"]))), marks_of(plan, finish_ns))


def load_ends(path: Path | None) -> tuple[list[PaperMarketEvent], str | None]:
    """Ends of markets that the catalogue pages of the segment proved, each with the digest of its raw bytes."""
    if path is None:
        return [], None
    value, raw = _load_json(path, "ENDS_INVALID")
    _require(set(value) == {"schema", "ends"} and value["schema"] == ENDS_SCHEMA and type(value["ends"]) is list, "ENDS_INVALID")
    out = []
    for item in value["ends"]:
        _require(type(item) is dict and set(item) == {"market_id", "winner_asset_id", "receive_time_ns", "raw_sha256"} and _short(item["market_id"], 200)
                 and _short(item["winner_asset_id"], 200) and _int_ns(item["receive_time_ns"]) and _hex(item["raw_sha256"]), "ENDS_INVALID")
        at = item["receive_time_ns"]
        out.append(PaperMarketEvent("RESOLUTION", item["market_id"], None, at, at, f"catalogue-end:{item['market_id']}:{item['raw_sha256']}",
                                    winner_asset_id=item["winner_asset_id"]))
    return out, _sha_bytes(raw)


def _native(event: PaperMarketEvent) -> None:
    """What the engine takes and the paper store can write; anything else would stop the run after a decision was started."""
    try:
        validate_market_event(event)
        _require(all(type(x) in (str, type(None)) for x in (event.side, event.price, event.size, event.winner_asset_id)), "MARKET_EVENT_INVALID")
        canonical_json_bytes(vars(event))
    except (PaperTradingError, TypeError):
        raise ForwardStop("MARKET_EVENT_INVALID") from None
    _require(event.receive_time_ns < 2 ** 63, "MARKET_EVENT_INVALID")


def untradeable(book: PaperMarketEvent) -> str | None:
    """Why nobody can trade on this book, or None for a usable one. Corrupt data is never called a gap: it refuses."""
    _require(book.asset_id is not None and (book.side, book.price, book.size, book.winner_asset_id) == (None,) * 4, "MARKET_EVENT_INVALID")
    try:
        bids, asks = ([(decimal_value(p, nonnegative=True), decimal_value(q, nonnegative=True)) for p, q in side] for side in (book.bids, book.asks))
    except (TypeError, ValueError):
        raise ForwardStop("MARKET_EVENT_INVALID") from None
    _require(all(p <= 1 and q > 0 for p, q in bids + asks) and bids == sorted(bids, reverse=True) and asks == sorted(asks), "MARKET_EVENT_INVALID")
    if not bids or not asks:
        return "EMPTY_ASK" if bids else "EMPTY_BID" if asks else "EMPTY_BOOK"
    return None if bids[0][0] < asks[0][0] else "LOCKED" if bids[0][0] == asks[0][0] else "CROSSED"


def with_gaps(rows: Iterable[tuple[PaperMarketEvent, bool]], waiting: Iterable[str] = ()) -> Iterator[PaperMarketEvent]:
    """The rule s10-paper-book-gap-v1: source rows, each with the flag of a whole book, to the events of the native engine.
    The assets in ``waiting`` start without a trusted book, so only a whole one opens them."""
    assets, seen = {a: _Asset(waits=True) for a in waiting}, set()
    for event, whole in rows:
        book = event.kind == "BOOK"
        _native(replace(event, kind="GAP_OPEN") if book else event)
        # The paper store would leave out an exact repeat without a word.
        _require(not event.lineage.startswith(ADDED) and (event.lineage, event.receive_time_ns) not in seen, "MARKET_EVENT_INVALID")
        seen.add((event.lineage, event.receive_time_ns))
        if not book and (event.asset_id is None or event.kind not in ("GAP_OPEN", "GAP_HEALED")):
            yield event
            continue
        one = assets.setdefault(event.asset_id, _Asset())
        _require(one.market in (None, event.market_id), "MARKET_EVENT_INVALID")

        def added(name: str, kind: str, **levels) -> PaperMarketEvent:
            return replace(event, kind=kind, lineage=f"{ADDED}{name}:{'SNAPSHOT' if whole or not book else 'CHANGE'}:{event.lineage}", **levels)
        if book:
            one.market, reason = event.market_id, untradeable(event)
            if reason is None and one.waits and not whole:
                reason = "AWAITING_SNAPSHOT"
            if reason is not None:
                one.local, one.good = True, None
                one.waits = reason in ("CROSSED", "LOCKED") or one.waits and not whole
                yield added(reason, "GAP_OPEN")
                continue
            yield event
            if one.local and not one.native:
                # The new book comes first, so an order that waited since before the gap cannot fill from the old one.
                yield added("HEALED", "GAP_HEALED", bids=(), asks=())
                yield added("MARK", "BOOK")
            one.local, one.waits, one.good = False, False, event
        elif event.kind == "GAP_OPEN":
            one.native = one.waits = True
            yield event
        elif not one.native and not one.local:
            yield event
        elif not one.waits and one.good is not None and one.good.receive_time_ns == event.receive_time_ns:
            one.native = False
            yield event
            yield added("MARK", "BOOK", bids=one.good.bids, asks=one.good.asks)
        else:
            one.native, one.local, one.good = False, True, None
            yield added("HEAL_HELD", "GAP_OPEN")


def _added(lineage: str) -> tuple[str, bool, str] | None:
    """Name, flag of a whole book and source lineage of an event that the rule added."""
    if not lineage.startswith(ADDED):
        return None
    name, _, rest = lineage[len(ADDED):].partition(":")
    flag, _, source = rest.partition(":")
    _require(name in (*GAP_REASONS, "HEALED", "MARK") and flag in ("SNAPSHOT", "CHANGE") and bool(source), "GAP_RULE_INVALID")
    return name, flag == "SNAPSHOT", source


def source_rows(events: list[PaperMarketEvent]) -> list[tuple[PaperMarketEvent, bool]]:
    """The source rows that a journal was made from."""
    rows = []
    for event in events:
        name, whole, lineage = _added(event.lineage) or (None, True, event.lineage)
        if name == "HEALED":  # the book before it is the one that ended the gap; only here its flag was written
            _require(bool(rows) and rows[-1][0].lineage == lineage, "GAP_RULE_INVALID")
            rows[-1] = (rows[-1][0], whole)
        elif name != "MARK":
            kind = event.kind if name is None else "GAP_HEALED" if name == "HEAL_HELD" else "BOOK"
            rows.append((replace(event, kind=kind, lineage=lineage), whole))
    return rows


def _journal(store: PaperStore) -> list[PaperMarketEvent]:
    return [dataclass_from_mapping(PaperMarketEvent, event.data) for event in store.events() if event.event_type == "MARKET_EVENT"]


def _gap_rule(frozen: dict) -> bool:
    """Whether a run directory carries the rule. A directory from before it keeps its own meaning and is only read."""
    _require(frozen.get("gap_rule", GAP_RULE) == GAP_RULE, "GAP_RULE_INVALID")
    return "gap_rule" in frozen


def gap_report(store: PaperStore, engine: PaperEngine) -> dict:
    """Counts of gaps. None of them is a result."""
    opened = [_added(e.lineage) for e in _journal(store) if e.kind == "GAP_OPEN"]
    names, marks = [a[0] for a in opened if a], valid_marks(engine.state)
    return dict(rule=GAP_RULE, added_by_reason={r: names.count(r) for r in GAP_REASONS}, source_gaps=opened.count(None),
                gapped_assets=list(engine.state.gapped_assets),
                positions_without_price=[p.asset_id for p in engine.state.account.positions if p.asset_id not in marks])


def _in_order(store: Path) -> bool:
    """Whether no row was received before an earlier one. The native reader orders each pass by time and goes on after the number
    of its last row, so with times that go back it could leave a row out or give it twice."""
    with closing(sqlite3.connect(f"{Path(store).resolve().as_uri()}?mode=ro", uri=True)) as db:
        return not any(db.execute(f"SELECT 1 FROM (SELECT received_at AS t, LAG(received_at) OVER (ORDER BY {number}) AS b FROM {table}) WHERE t < b LIMIT 1").fetchone()
                       for table, number in (("normalized_occurrences WHERE status='ACCEPTED'", "archive_sequence"), ("gap_events", "sequence")))


def recorded_rows(path: Path, most: int) -> list[tuple[PaperMarketEvent, bool]]:
    """Every row of a WP169 store, read in bounded passes, each with the flag of a whole book."""
    try:
        tail, events = Wp169ReadOnlyTail(path), []
        _require(_in_order(path), "WP169_TIMES_GO_BACK")
        while not tail.bootstrap_complete and len(events) < most:
            events += tail.read_new(limit=min(10_000, most - len(events)))
        # Asked after the rows, so that a book which came in between is not taken for a price change.
        with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)) as db:
            whole = {row[0] for row in db.execute("SELECT observation_id FROM normalized_occurrences WHERE event_kind='book' AND status='ACCEPTED'")}
    except (PaperTradingError, sqlite3.Error) as exc:
        raise ForwardStop(f"WP169_{exc}" if isinstance(exc, PaperTradingError) else "WP169_SOURCE_UNAVAILABLE") from None
    # A truncated read would let later decisions use a book that unread earlier events replaced. A gap row before an observation
    # of the same time was read while the recorder wrote; the next run reads both in their order.
    _require(tail.bootstrap_complete and not any(a.receive_time_ns == b.receive_time_ns and a.lineage.startswith("wp169-gap:") and not b.lineage.startswith("wp169-gap:")
                                                 for a, b in zip(events, events[1:])), "WP169_READ_INCOMPLETE")
    return [(e, e.lineage in whole) for e in events]


def market_events(args, journal: list[PaperMarketEvent], kind: str | None) -> tuple[Iterator[PaperMarketEvent], dict, set]:
    """Return the events that follow the journal, the source identity and every lineage the source holds."""
    applied = source_rows(journal)
    if args.replay_events is not None:
        events, digest, label = load_replay(args.replay_events)
        source, done = dict(kind=label, sha256=digest), {e.lineage for e, _whole in applied}
        rows, lineages = applied + [(e, True) for e in events if e.lineage not in done], {e.lineage for e in events}
    else:
        source = dict(kind="WP169", sha256=None)
    _require(kind in (None, source["kind"]), "MARKET_SOURCE_CHANGED")
    if args.replay_events is None:
        # The store only grows, so the limit counts rows that this run did not apply yet.
        _require(1 <= args.max_market_events <= MAX_NEW_EVENTS, "WP169_INPUT_INVALID")
        rows = recorded_rows(args.market_truth_store, len(applied) + args.max_market_events)
        lineages = {e.lineage for e, _whole in rows}
    stream = with_gaps(rows)
    _require(list(islice(stream, len(journal))) == journal, "WP169_HISTORY_CHANGED" if source["kind"] == "WP169" else "PAPER_STORE_FOREIGN")
    return stream, source, lineages


def third_events(args, journal: list[PaperMarketEvent], kind: str | None) -> tuple[Iterator[PaperMarketEvent], dict, set]:
    """The same for a version 3 cycle: the sealed segment is read whole each time, so a run after a crash works out the same feed."""
    ends, ends_sha = args.third["ends"]
    if args.replay_events is not None:
        found, digest, label = load_replay(args.replay_events)
        rows, source = [(e, True) for e in found], dict(kind=label, sha256=digest, ends_sha256=ends_sha)
    else:
        _require(1 <= args.max_market_events <= MAX_NEW_EVENTS, "WP169_INPUT_INVALID")
        rows, source = recorded_rows(args.market_truth_store, args.max_market_events), dict(kind="WP169", sha256=None, ends_sha256=ends_sha)
    _require(kind in (None, source["kind"]), "MARKET_SOURCE_CHANGED")
    events = third_feed(args.third["plan"], rows, ends, args.finish_time_ns)
    _require(events[:len(journal)] == journal, "WP169_HISTORY_CHANGED" if source["kind"] == "WP169" else "PAPER_STORE_FOREIGN")
    return iter(events[len(journal):]), source, {(_added(e.lineage) or (0, 0, e.lineage))[2] for e in events}


def _checked(events: Iterable[PaperMarketEvent], last: int) -> list[PaperMarketEvent]:
    """Every new event as the engine will take it, before a decision is started."""
    out = []
    for event in events:
        _native(event)
        _require(event.receive_time_ns >= last, "MARKET_EVENT_ORDER_INVALID")
        last = event.receive_time_ns
        out.append(event)
    return out


_FOREIGN_TYPES = {"SESSION_INITIALIZED", "CONTROL_CHANGED"}


def _require_own_writes(entries: list[dict], store: PaperStore, lineages: set, open_rows: list[dict]) -> None:
    """After a crash, every journal event past the last recorded head must come from this run's inputs."""
    last = max(e["body"]["paper_head"]["sequence"] for e in entries if "paper_head" in e["body"])
    keys = {(r["market_id"], r["asset_id"], r["decision_time_ns"]) for r in open_rows}
    for event in store.events():
        if event.sequence <= last:
            continue
        data = event.data
        _require(event.event_type not in _FOREIGN_TYPES
                 and (event.event_type != "MARKET_EVENT" or (_added(data["lineage"]) or (0, 0, data["lineage"]))[2] in lineages)
                 and (event.event_type != "ORDER_PENDING_RISK"
                      or (data["order"]["market_id"], data["order"]["asset_id"],
                          data["order"]["created_time_ns"]) in keys)
                 and data.get("reason") not in ("MANUAL_PAPER_CANCEL", "SESSION_KILLED"), "PAPER_STORE_FOREIGN")


# ---------------------------------------------------------------- ledger

def _entry_hash(seq: int, prev: str | None, kind: str, body: dict) -> str:
    return _sha_bytes(canonical(dict(seq=seq, prev=prev, kind=kind, body=body)))


def read_ledger(path: Path) -> list[dict]:
    try:
        lines = Path(path).read_bytes().split(b"\n")
    except OSError:
        raise ForwardStop("LEDGER_UNAVAILABLE") from None
    _require(lines[-1] == b"", "LEDGER_TAMPERED")
    entries, prev = [], None
    for seq, line in enumerate(lines[:-1]):
        try:
            entry = json.loads(line)
        except ValueError:
            raise ForwardStop("LEDGER_TAMPERED") from None
        _require(type(entry) is dict and set(entry) == {"seq", "prev", "kind", "body", "hash"}
                 and entry["seq"] == seq and entry["prev"] == prev and canonical(entry) == line
                 and entry["hash"] == _entry_hash(seq, prev, entry["kind"], entry["body"]), "LEDGER_TAMPERED")
        entries.append(entry)
        prev = entry["hash"]
    _require(bool(entries) and entries[0]["kind"] == "PLAN_FROZEN", "LEDGER_TAMPERED")
    return entries


class Ledger:
    def __init__(self, path: Path, entries: list[dict]):
        self.path, self.entries = path, entries

    def append(self, kind: str, body: dict) -> dict:
        seq = len(self.entries)
        prev = self.entries[-1]["hash"] if self.entries else None
        entry = dict(seq=seq, prev=prev, kind=kind, body=body, hash=_entry_hash(seq, prev, kind, body))
        with open(self.path, "ab") as handle:
            handle.write(canonical(entry) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.entries.append(entry)
        return entry


def _source_kind(entries: list[dict]) -> str | None:
    return next((e["body"]["market_source"]["kind"] for e in entries if e["kind"] == "RUN_INVOKED"), None)


def _head(store: PaperStore) -> dict:
    head = store.current_head()
    return dict(sequence=head.last_sequence, event_hash=head.last_event_hash)


# ---------------------------------------------------------------- decision

def _initial_status(engine: PaperEngine, order) -> str:
    decision = next(d for d in engine.state.risk_decisions if d.decision_id == order.risk_decision_id)
    return "REJECTED" if decision.result == "DENY" else "OPEN"


def _intent_body(engine: PaperEngine, order) -> dict:
    status = _initial_status(engine, order)
    return dict(intent_id=order.intent_id, order_id=order.order_id, side=order.side, quantity=order.quantity,
                reference_price=order.reference_price, risk_permitted=status != "REJECTED",
                initial_status=status, paper_head=_head(engine.store))


def _committed_order(engine: PaperEngine, row: dict):
    return next((o for o in engine.state.orders if o.asset_id == row["asset_id"]
                 and o.market_id == row["market_id"] and o.created_time_ns == row["decision_time_ns"]), None)


def _cost(binding, market_id: str, price: Decimal) -> Decimal:
    """The fee of one share at this price: the exact rate of its market where the plan names it, else the flat bound."""
    if binding.market_fee_rates is None:
        return price * Decimal(binding.fee_rate_bps) / 10_000
    return Decimal(dict(binding.market_fee_rates)[market_id]) * price * (1 - price)


def decide(engine: PaperEngine, plan: dict, fee_label: str, row: dict) -> tuple[str, dict]:
    """Closed FAIR_VALUE_EDGE_V1 decision on the native book strictly before decision time."""
    state, binding = engine.state, engine.state.binding
    decision = row["decision_time_ns"]
    if fee_label == "COST_UNKNOWN":
        return "COST_UNKNOWN", dict(reason="FEE_NOT_PROVEN_UPPER_BOUND")
    if row["market_id"] not in binding.allowed_market_ids or not (
            binding.decision_time_start_ns <= decision < binding.decision_time_end_ns):
        return "WRONG_SCOPE", dict(reason="OUTSIDE_FROZEN_COHORT_OR_WINDOW")
    if row["source_time_ns"] >= decision:
        return "SOURCE_FUTURE", dict(reason="SOURCE_NOT_BEFORE_DECISION")
    if state.last_market_receive_ns is not None and state.last_market_receive_ns >= decision:
        return "SOURCE_FUTURE", dict(reason="MARKET_STATE_AFTER_DECISION")
    book = next((b for b in state.books if b.asset_id == row["asset_id"]), None)
    if book is None or row["asset_id"] in state.gapped_assets:
        return "SOURCE_GAP", dict(reason="GAPPED_BOOK" if row["asset_id"] in state.gapped_assets else "NO_BOOK")
    if book.market_id != row["market_id"]:
        return "WRONG_SCOPE", dict(reason="ASSET_NOT_IN_MARKET")
    age = decision - book.receive_time_ns
    if age > binding.max_data_age_ns:
        return "SOURCE_STALE", dict(reason="BOOK_OLDER_THAN_MAX_DATA_AGE", book_age_ns=age)
    fair, min_edge = Decimal(row["fair_value"]), Decimal(plan["rule"]["min_edge"])
    held = next((Decimal(p.quantity) for p in state.account.positions if p.asset_id == row["asset_id"]), Decimal(0))
    free = held - Decimal(dict(state.account.reserved_positions).get(row["asset_id"], "0"))
    detail = dict(book_lineage=book.lineage, book_age_ns=age)
    taker = binding.execution_mode == "AGGRESSIVE_TAKER"
    if held <= 0:
        if not book.asks:
            return "ABSTAINED_NO_TRADE", dict(detail, reason="NO_ASK")
        ask = Decimal(book.asks[0][0])
        if fair - ask - _cost(binding, row["market_id"], ask) < min_edge:
            return "ABSTAINED_NO_TRADE", dict(detail, reason="EDGE_BELOW_MIN")
        side, quantity, price = "BUY", plan["rule"]["max_quantity"], book.asks[0][0] if taker else book.bids[0][0]
    else:
        if not book.bids or free <= 0:
            return "ABSTAINED_NO_TRADE", dict(detail, reason="NO_BID" if free > 0 else "NO_FREE_POSITION")
        bid = Decimal(book.bids[0][0])
        if bid - _cost(binding, row["market_id"], bid) - fair < min_edge:
            return "ABSTAINED_NO_TRADE", dict(detail, reason="EDGE_BELOW_MIN")
        side, quantity, price = "SELL", format(free, "f"), book.bids[0][0] if taker else book.asks[0][0]
    intent = build_paper_intent(binding, market_id=row["market_id"], asset_id=row["asset_id"], side=side,
                                quantity=quantity, order_style=binding.execution_mode, reference_price=price,
                                decision_time_ns=decision)
    order = engine.submit(intent)
    return "ATTEMPTED_INTENT", dict(detail, **_intent_body(engine, order))


# ---------------------------------------------------------------- the programme of uncertain ideas

def _candidate_of(entries: list[dict]) -> dict:
    """(asset, decision time) -> recorded candidate; native orders carry exactly these two."""
    return {(b["candidate"]["asset_id"], b["candidate"]["decision_time_ns"]): b["candidate"]
            for e in entries if e["kind"] == "STARTED" for b in (e["body"],)}


_MONEY = ("quantity", "basis", "net", "bought", "paid", "quote")


def _carried(opening: dict | None) -> dict:
    """The open entries that the store before left, each as this run goes on with it."""
    return {} if opening is None else {e["asset_id"]: dict({k: v for k, v in e.items() if k not in (*_MONEY, "days")}, closed=False, carried=True,
                                                           days={d: Decimal(v) for d, v in e["days"].items()}, **{k: Decimal(e[k]) for k in _MONEY})
                                       for e in opening["entries"]}


def all_tags(opening: dict | None, done: list[dict], reserved: Iterable[str] = ()) -> list[str]:
    """The programme of every entry of the portfolio in the order of the first fills, over all its stores. One that used a place of the
    bootstrap is named so: it counts as uncertain in every share, and only the hard check of the share itself leaves it out."""
    return ([] if opening is None else list(opening["tags"])) + [BOOTSTRAP if e["occurrence_id"] in reserved else e["programme"] for e in done if not e.get("carried")]


def _uncertain(tags: list[str]) -> int:
    return len(tags) - tags.count(STANDARD)


def episodes(store: PaperStore, engine: PaperEngine, rows: dict, opening: dict | None = None) -> list[dict]:
    """Every first-filled entry in the order of its first fill. More fills, exits and settlement belong to the entry that is
    open; an order that never filled is no entry. Its result is worked out from the native fills and settlements alone."""
    orders, open_now = {o.order_id: o for o in engine.state.orders}, _carried(opening)
    out = list(open_now.values())
    for event in store.events():
        data = event.data
        if event.event_type == "PAPER_FILL":
            quantity, money, fee = Decimal(data["quantity"]), Decimal(data["quantity"]) * Decimal(data["price"]), Decimal(data["fee"])
            if data["side"] == "BUY":
                if data["asset_id"] not in open_now:
                    row = rows[(data["asset_id"], orders[data["order_id"]].created_time_ns)]
                    open_now[data["asset_id"]] = dict(occurrence_id=row["occurrence_id"], programme=row["programme"], theme=row.get("theme") or (row["hypothesis"] or {}).get("theme"),
                                                      **({k: row[k] for k in ("topic", "market_id", "asset_id", "holding_until_ns")} if "topic" in row else {}),
                                                      quantity=Decimal(0), basis=Decimal(0), net=Decimal(0), days={}, closed=False,
                                                      bought=Decimal(0), paid=Decimal(0), quote=Decimal(orders[data["order_id"]].reference_price))
                    out.append(open_now[data["asset_id"]])
                one = open_now[data["asset_id"]]
                one["quantity"], one["basis"] = one["quantity"] + quantity, one["basis"] + money + fee
                one["bought"], one["paid"] = one["bought"] + quantity, one["paid"] + money + fee
                continue
            one = open_now[data["asset_id"]]
            _closed_part(one, quantity, money - fee, data["receive_time_ns"])
        elif event.event_type == "POSITION_SETTLED":
            one = open_now[data["asset_id"]]
            _closed_part(one, one["quantity"], one["quantity"] * Decimal(data["payoff"]), event.event_time_ns)
        else:
            continue
        if one["quantity"] == 0:
            one["closed"] = True
            del open_now[data["asset_id"]]
    return out


def _day(at_ns: int) -> str:
    return datetime.fromtimestamp(at_ns // 1_000_000_000, timezone.utc).strftime("%Y-%m-%d")


def _closed_part(one: dict, quantity: Decimal, proceeds: Decimal, at_ns: int) -> None:
    basis = one["basis"] * quantity / one["quantity"]
    one["quantity"], one["basis"], one["net"] = one["quantity"] - quantity, one["basis"] - basis, one["net"] + proceeds - basis
    one["days"][_day(at_ns)] = one["days"].get(_day(at_ns), Decimal(0)) + proceeds - basis
    one["ended_ns"] = at_ns


def share_allows(tags: list[str], waiting: int, limits: dict) -> bool:
    """Whether one more uncertain entry keeps the share, counted as if every open uncertain order filled next and no open
    standard order ever did. Both the whole run and the window of the last entries have to hold."""
    if tags.count(STANDARD) < limits["standard_first"]:
        return False
    worst = [*tags, *[EXPLORE] * waiting]
    last = worst[-(limits["window"] - 1):]
    return all((_uncertain(part) + 1) * 100 <= limits["target_percent"] * (len(part) + 1) for part in (worst, last))


def share_held(tags: list[str], limits: dict, since: int = 0) -> bool:
    """The hard limit again from the fills themselves, right after each uncertain entry of this run."""
    return all(_uncertain(part) * 100 <= limits["upper_percent"] * len(part) for i, tag in enumerate(tags) if tag == EXPLORE and i >= since
               for part in (tags[:i + 1], tags[:i + 1][-limits["window"]:]))


def choose(menu: list[dict], limits: dict) -> dict:
    """The one idea of a menu that may be tried. Mostly the one with the widest stated range, where an outcome teaches most;
    in the fixed share of menus that the seed names, any of them with equal chance, as the comparator."""
    widest = min(menu, key=lambda r: (Decimal(r["hypothesis"]["p_low"]) - Decimal(r["hypothesis"]["p_high"]), abs(Decimal(r["fair_value"]) - Decimal("0.5")), r["occurrence_id"]))
    draw = int(_sha_bytes(canonical([limits["seed"], menu[0]["menu_id"]])), 16)
    random_arm = draw % 100 < limits["comparator_percent"]
    picked = sorted(menu, key=lambda r: r["occurrence_id"])[draw // 100 % len(menu)] if random_arm else widest
    share = Fraction(limits["comparator_percent"], 100)
    return dict(occurrence_id=picked["occurrence_id"], arm="SEEDED_COMPARATOR" if random_arm else "WIDEST_RANGE",
                propensity={r["occurrence_id"]: str(share / len(menu) + (1 - share) * (r is widest)) for r in menu})


def mapped_value(context: dict, row: dict) -> str:
    """The value that decides. The learned map belongs to the Yes side; No is one minus its result, and a horizon exit has no map."""
    if row["kind"] == HORIZON:
        return "0"
    positive, labels = context["labels"]
    yes = Decimal(row["fair_value"]) if row["side"] == "YES" else 1 - Decimal(row["fair_value"])
    used = Decimal(repr(round(learned._mapped(context["map"], float(yes), [True] * positive + [False] * (labels - positive)), 6)))
    return format(used if row["side"] == "YES" else 1 - used, "f")


def programme_tag(plan: dict, row: dict, context: dict) -> dict:
    """What the ledger holds of the choice before anything is sent, so that a crash cannot lose it."""
    if "side" in row:
        mapped = dict(probability_map=context["map"], probability_used=mapped_value(context, row))
        if row["programme"] == STANDARD:
            return dict(programme=STANDARD, **mapped)
        picked = choose(context["menu"], plan["exploration"])
        return dict(programme=EXPLORE, menu_id=row["menu_id"], arm=picked["arm"], propensity=picked["propensity"][row["pair_id"]], **mapped)
    if row["programme"] == STANDARD:
        return dict(programme=STANDARD)
    picked = choose(context["menu"], plan["exploration"])
    used = Decimal(repr(round(learned._mapped(context["map"], float(row["fair_value"]), [True] * context["labels"][0] + [False] * (context["labels"][1] - context["labels"][0])), 6)))
    return dict(programme=EXPLORE, menu_id=row["menu_id"], arm=picked["arm"], propensity=picked["propensity"][row["occurrence_id"]], probability_map=context["map"], probability_used=format(used, "f"))


def _lost_today(done: list[dict], opening: dict | None, at_ns: int) -> Decimal:
    today = _day(at_ns)
    return -sum((e["days"].get(today, Decimal(0)) for e in done if e["programme"] == EXPLORE), Decimal((opening or {"explore_days": {}})["explore_days"].get(today, "0")))


def _exploration_room(engine: PaperEngine, limits: dict, row: dict, done: list[dict], mine: list[tuple], opening: dict | None) -> Decimal | None:
    """What one more uncertain entry may lose under the limits of its thesis and of all of them; None when the day has lost enough."""
    account = engine.state.account
    equity = min(Decimal(account.initial_cash), Decimal(account.cash) + sum((Decimal(p.cost_basis) for p in account.positions), Decimal(0)))  # gains never raise a limit
    if _lost_today(done, opening, row["decision_time_ns"]) >= equity * Decimal(limits["daily_loss_percent"]) / 100:
        return None
    ideas = [e for e in done if e["programme"] == EXPLORE]
    at_risk = lambda theme: sum((e["basis"] for e in ideas if theme in (None, e["theme"])), Decimal(0)) + sum(  # noqa: E731
        (Decimal(o.reserved_cash) for o, r in mine if theme in (None, r["hypothesis"]["theme"])), Decimal(0))
    return min(equity * Decimal(limits["thesis_percent"]) / 100 - at_risk(row["hypothesis"]["theme"]), equity * Decimal(limits["aggregate_percent"]) / 100 - at_risk(None))


def decide_programme(engine: PaperEngine, plan: dict, fee_label: str, row: dict, context: dict) -> tuple[str, dict]:
    """The unchanged native decision, and before an uncertain entry the frozen limits of its programme. One asset has one entry at
    a time, or a fill could not be booked to its own programme. An uncertain row only enters; a standard row leaves any position."""
    held = any(p.asset_id == row["asset_id"] and Decimal(p.quantity) > 0 for p in engine.state.account.positions)
    waiting = [o for o in engine.state.orders if o.side == "BUY" and o.status in ("PENDING_RISK", "OPEN", "PARTIALLY_FILLED")]
    entering = any(o.asset_id == row["asset_id"] for o in waiting)
    tag = programme_tag(plan, row, context)

    def left_out(reason: str) -> tuple[str, dict]:
        return "ABSTAINED_NO_TRADE", dict(tag, reason=reason)
    if row["programme"] == STANDARD:
        if entering:  # a taker entry fills at once or ends, so it is never both open and held
            return left_out("ENTRY_ALREADY_OPEN")
        klass, detail = decide(engine, plan, fee_label, row)
        return klass, dict(tag, **detail)
    limits = plan["exploration"]
    bps, ask = Decimal(engine.state.binding.fee_rate_bps) / 10_000, next((Decimal(b.asks[0][0]) for b in engine.state.books if b.asset_id == row["asset_id"] and b.asset_id not in engine.state.gapped_assets), None)
    tag.update(quoted_ask=None if ask is None else format(ask, "f"))
    if fee_label != "COST_UNKNOWN":
        if context["menu_repeated"]:
            return left_out("MENU_ALREADY_DECIDED")
        if choose(context["menu"], limits)["occurrence_id"] != row.get("pair_id", row["occurrence_id"]):
            return left_out("ANOTHER_IDEA_OF_THE_MENU_WAS_CHOSEN")
        if any(s["known_since_ns"] >= row["decision_time_ns"] for s in row["hypothesis"]["sources"]):
            return "SOURCE_FUTURE", dict(tag, reason="SOURCE_NOT_KNOWN_BEFORE_DECISION")
        rows = _candidate_of(context["entries"])
        opening = context.get("opening")
        done = episodes(engine.store, engine, rows, opening)
        if held or entering:
            return left_out("ASSET_ALREADY_HELD" if held else "ENTRY_ALREADY_OPEN")
        mine = [(o, r) for o in waiting if (r := rows[(o.asset_id, o.created_time_ns)])["programme"] == EXPLORE]
        if not share_allows(all_tags(opening, done), len(mine), limits):
            return left_out("EXPLORATION_SHARE_USED")
        room = _exploration_room(engine, limits, row, done, mine, opening)
        if room is None:
            return left_out("EXPLORATION_DAILY_LOSS_REACHED")
        # The whole price can be lost, and the fill may cost more than the quote, so the worst price of one is assumed.
        quantity = min(Decimal(plan["rule"]["max_quantity"]), (room / (1 + bps)).to_integral_value(ROUND_FLOOR)) if room > 0 else Decimal(0)
        if quantity < 1:
            return left_out("EXPLORATION_LOSS_LIMIT")
        plan = dict(plan, rule=dict(plan["rule"], min_edge=limits["min_edge"], max_quantity=format(quantity, "f")))
    klass, detail = decide(engine, plan, fee_label, dict(row, fair_value=tag["probability_used"]))
    return klass, dict(tag, **detail)


def best_side(engine: PaperEngine, pair: list[dict], context: dict) -> str | None:
    """The side with more value left after the ask and its fee, from the native book of each asset at the decision; Yes when equal."""
    state, found = engine.state, []
    bps = Decimal(state.binding.fee_rate_bps) / 10_000
    for row in sorted(pair, key=lambda r: r["side"] == "NO"):
        book = next((b for b in state.books if b.asset_id == row["asset_id"] and b.asset_id not in state.gapped_assets), None)
        if book is not None and book.asks and 0 < row["decision_time_ns"] - book.receive_time_ns <= state.binding.max_data_age_ns:
            ask = Decimal(book.asks[0][0])
            found.append((Decimal(mapped_value(context, row)) - ask - ask * bps, row["occurrence_id"]))
    return max(found, key=lambda f: f[0])[1] if found else None


def _waiting(state) -> list:
    return [o for o in state.orders if o.side == "BUY" and o.status in ("PENDING_RISK", "OPEN", "PARTIALLY_FILLED")]


def _no_place(engine: PaperEngine, row: dict, context: dict, limits: dict) -> str | None:
    """Why the open entries leave no place for one more of this market, theme and topic."""
    rows = _candidate_of(context["entries"])
    entries = [e for e in episodes(engine.store, engine, rows, context["opening"]) if not e["closed"]] + [rows[(o.asset_id, o.created_time_ns)] for o in _waiting(engine.state)]
    if any(e["market_id"] == row["market_id"] for e in entries):
        return "MARKET_ALREADY_HELD"
    for name in ("theme", "topic"):
        if sum(e[name] == row[name] for e in entries) >= limits[name]:
            return f"OPEN_ENTRIES_OF_{name.upper()}_REACHED"
    return "OPEN_ENTRIES_REACHED" if len(entries) >= limits["all"] else None


def decide_third(engine: PaperEngine, plan: dict, fee_label: str, row: dict, context: dict) -> tuple[str, dict]:
    """One row of a version 3 cycle: an exit of what is held, or the better side of a market. The native decision stays as it is."""
    tag, state, limits = fourth_choice(context["judged"], row, context) if "judged" in context else programme_tag(plan, row, context), engine.state, plan["open_entries"]

    def left_out(reason: str, klass: str = "ABSTAINED_NO_TRADE") -> tuple[str, dict]:
        return klass, dict(tag, reason=reason)
    if fee_label == "COST_UNKNOWN":
        return left_out("FEE_NOT_PROVEN_UPPER_BOUND", "COST_UNKNOWN")
    if row["decision_time_ns"] + state.binding.latency_ns > context["finish_ns"]:
        return left_out("SEGMENT_ENDED", "SOURCE_GAP")
    if row["market_id"] in context["ended"]:
        return left_out("MARKET_ENDED")
    held = {p.asset_id: p for p in state.account.positions if Decimal(p.quantity) > 0}
    mapped = dict(row, fair_value=tag["probability_used"])
    if row["kind"] != ENTRY:
        if row["asset_id"] not in held:
            return left_out("NOT_HELD")
        if row["kind"] == HORIZON:
            book = next((b for b in state.books if b.asset_id == row["asset_id"]), None)
            if book is not None and book.bids and (bid := Decimal(book.bids[0][0])) - _cost(state.binding, row["market_id"], bid) <= 0:
                return left_out("EDGE_BELOW_MIN")
            plan = dict(plan, rule=dict(plan["rule"], min_edge="0"))
        klass, detail = decide(engine, plan, fee_label, mapped)
        return klass, dict(tag, **detail)
    if row["programme"] == EXPLORE and choose(context["menu"], plan["exploration"])["occurrence_id"] != row["pair_id"]:
        return left_out("ANOTHER_IDEA_OF_THE_MENU_WAS_CHOSEN")
    side = best_side(engine, context["pair"], context)
    if side != row["occurrence_id"]:
        return left_out("NO_SIDE_WITH_A_BOOK", "SOURCE_GAP") if side is None else left_out("OTHER_SIDE_CHOSEN")
    if (reason := _no_place(engine, row, context, limits)) is not None:
        return left_out(reason)
    if row["programme"] == EXPLORE:
        return decide_programme(engine, plan, fee_label, row, context)
    klass, detail = decide(engine, plan, fee_label, mapped)
    return klass, dict(tag, **detail)


# ---------------------------------------------------------------- version 4: one judgement of every market before anything is sent

def _fresh_book(state, asset_id: str, decision_ns: int):
    book = next((b for b in state.books if b.asset_id == asset_id and b.asset_id not in state.gapped_assets), None)
    return book if book is not None and 0 < decision_ns - book.receive_time_ns <= state.binding.max_data_age_ns else None


def _middle(book) -> Decimal | None:
    return None if book is None else PP.benchmark(*(Decimal(side[0][0]) if side else None for side in (book.bids, book.asks)))


def _paid(book, quantity: Decimal) -> Decimal | None:
    """What one share costs when the whole quantity is bought from the offers that the book shows; None when they are too few."""
    left, money = quantity, Decimal(0)
    for price, size in book.asks if book is not None else ():
        take = min(left, Decimal(size))
        left, money = left - take, money + take * Decimal(price)
    return money / quantity if left == 0 else None


def _smallest(policy: dict, market: str, price: Decimal) -> Decimal | None:
    """The smallest whole number of shares for one order, or None while the venue did not say. Up to version 4 its least order was read
    as money. It is a number of shares, and an order of less than one dollar is not tried."""
    if "least_shares" in policy:
        least = policy["least_shares"][market]
        return None if least is None else max(Decimal(least), 1 / price).to_integral_value(ROUND_CEILING)
    least = policy["least_notional"][market]
    return None if least is None else max(Decimal(1), (Decimal(least) / price).to_integral_value(ROUND_CEILING))


def _below(policy: dict, market: str, price: Decimal, quantity: Decimal) -> bool:
    return quantity < _smallest(policy, market, price) if "least_shares" in policy else quantity * price < Decimal(policy["least_notional"][market])


def _judge_pair(state, plan: dict, yes: dict, no: dict, choice: dict) -> dict:
    """Everything that decides about one market, told for Yes: the raw forecast, the market, what needs a review and what it gave, the value
    after the learned map and the shrinkage, and the better side with its edge after the exact fee. ``reason`` is None when it may be tried."""
    policy, exploring, text = plan["policy"], yes["programme"] == EXPLORE, lambda v: format(v, "f")
    raw, rate = Decimal(yes["fair_value"]), Decimal(dict(state.binding.market_fee_rates)[yes["market_id"]])
    out = dict(market_id=yes["market_id"], programme=yes["programme"], width=yes["width"], raw=yes["fair_value"], fee_rate=text(rate),
               **dict.fromkeys(("market", "value", "mapped", "adjusted", "side", "price", "edge", "score", "reason", "detail")), triggers=[])

    def stop(reason: str, detail: str | None = None) -> dict:
        return dict(out, reason=reason, detail=detail)
    books = {row["side"]: _fresh_book(state, row["asset_id"], row["decision_time_ns"]) for row in (yes, no)}
    first, other = _middle(books["YES"]), _middle(books["NO"])
    if first is None and other is None:
        return stop("MARKET_BENCHMARK_MISSING")
    if first is not None and other is not None and abs(first + other - 1) > SAME_BOOK:
        return stop("BOOKS_DISAGREE")
    market, weight = first if first is not None else 1 - other, Decimal(policy["shrinkage"])
    value, mapped = raw, Decimal(mapped_value(choice, yes))
    adjusted = PP.adjusted(mapped, market, weight)
    hits = {name for v in (raw, mapped, adjusted) for name in PP.disagreement(v, market)}
    out.update(market=text(market), value=text(value), mapped=text(mapped), adjusted=text(adjusted), triggers=[t for t in ("GAP", "ODDS", "TAIL") if t in hits])
    if hits:
        seen = yes["review"] or dict(second=None, primary=0, fresh=False)
        found = PP.review(raw, None if seen["second"] is None else Decimal(seen["second"]), market, seen["primary"], seen["fresh"])
        if found["reason"] is not None:
            return stop("MARKET_DISAGREEMENT_UNRESOLVED", found["reason"])
        value = found["value"]
        mapped = Decimal(mapped_value(choice, dict(yes, fair_value=text(value))))
        if (mapped - market) * (value - market) <= 0:  # the learned map turns against what was reviewed
            return stop("MARKET_DISAGREEMENT_UNRESOLVED", "LEARNED_VALUE_TOO_FAR")
        mapped = min(mapped, value) if value > market else max(mapped, value)  # and it never makes a reviewed idea look better
        adjusted = PP.adjusted(mapped, market, weight)
        out.update(value=text(value), mapped=text(mapped), adjusted=text(adjusted))
    name, most = yes["market_id"], Decimal(plan["rule"]["max_quantity"])
    offers = [(row, books[row["side"]]) for row in (yes, no) if books[row["side"]] is not None and books[row["side"]].asks]
    if not offers:
        return stop("NO_SIDE_WITH_A_BOOK")
    if _smallest(policy, name, Decimal(1)) is None:
        return stop("LEAST_ORDER_UNKNOWN")
    found = []
    for row, book in offers:  # the better side first, then whether it can be bought: a side is never taken because the other one is too small
        ask, fair = Decimal(book.asks[0][0]), adjusted if row["side"] == "YES" else 1 - adjusted
        quantity = _smallest(policy, name, ask) if exploring else most
        paid = _paid(book, quantity)
        price = ask if paid is None else paid
        found.append((fair - price - rate * price * (1 - price), row["side"] == "YES", row["side"], price, "ORDER_BELOW_THE_LEAST_SIZE" if quantity > most or _below(policy, name, ask, quantity) else
                      "TOO_LITTLE_DEPTH" if paid is None else None))
    edge, _yes, side, price, unfit = max(found, key=lambda f: f[:2])
    out.update(side=side, price=text(price), edge=text(edge), score=text(PP.score(Decimal(yes["width"]), edge, Decimal(policy["ranking_weight"]))))
    if unfit or edge < Decimal((plan["exploration"] if exploring else plan["rule"])["min_edge"]):
        return stop(unfit or "EDGE_BELOW_MIN")
    return stop("RESEARCH_ONLY") if name in policy.get("research_only", ()) else out  # judged like every other market, and never sent


def judge(state, plan: dict, rows: list[dict], choice: dict) -> dict:
    """The judgement of all rows at the one moment of the cycle and the order in which they are tried: standard ones by their score, then
    the uncertain ones that may be tried at all. In the fixed share of cycles that the seed names, any of these comes first with equal chance."""
    pairs, exits = {}, {}
    for row in rows:
        if row["kind"] == ENTRY and row["side"] == "YES":
            pairs[row["pair_id"]] = _judge_pair(state, plan, row, next(r for r in rows if r["pair_id"] == row["pair_id"] and r["side"] == "NO"), choice)
        elif row["kind"] != ENTRY:
            value, middle = Decimal(mapped_value(choice, row)), _middle(_fresh_book(state, row["asset_id"], row["decision_time_ns"]))
            exits[row["occurrence_id"]] = format(value if row["kind"] == HORIZON or middle is None else PP.adjusted(value, middle, Decimal(plan["policy"]["shrinkage"])), "f")
    place = lambda name: (pairs[name]["reason"] is not None, -Decimal(pairs[name]["score"] or 0), name)  # noqa: E731
    order, limits = sorted(pairs, key=place), plan["exploration"]
    able, arm = [n for n in order if pairs[n]["programme"] == EXPLORE and pairs[n]["reason"] is None], None
    propensity = {}
    if able:
        draw = int(_sha_bytes(canonical([limits["seed"], next(r["menu_id"] for r in rows if r["pair_id"] == able[0])])), 16)
        share, arm = Fraction(limits["comparator_percent"], 100), "SEEDED_COMPARATOR" if draw % 100 < limits["comparator_percent"] else "BEST_SCORE"
        propensity = {n: str(share / len(able) + (1 - share) * (n == able[0])) for n in able}
        if arm == "SEEDED_COMPARATOR":
            able.insert(0, able.pop(able.index(sorted(able)[draw // 100 % len(able)])))
    rest = [n for n in order if pairs[n]["programme"] == EXPLORE and n not in able]
    return dict(pairs=pairs, exits=exits, order=[n for n in order if pairs[n]["programme"] == STANDARD] + able + rest, arm=arm, propensity=propensity)


def _reserved(entries: list[dict]) -> set[str]:
    """The entries of this run that took a place of the bootstrap; the row is written before the order, so a crash gives none back."""
    return {e["body"]["occurrence_id"] for e in entries if e["kind"] == "RESERVED"}


def _bootstrap_state(engine: PaperEngine, plan: dict, entries: list[dict], done: list[dict]) -> dict:
    """The bootstrap of the whole portfolio as this run has it now. Its end is fixed when it starts and no later plan moves it."""
    decision, policy, reserved, rows = plan["segment"]["decision_ns"], plan["policy"], _reserved(entries), _candidate_of(entries)
    before = entries[0]["body"]["opening"]["bootstrap"] or dict(started_ns=decision, ends_ns=min(decision + policy["bootstrap"]["days"] * PP.DAY_NS, policy["entries_until_ns"]), attempts=0, fills=[], closed=None)
    waiting = [rows[(o.asset_id, o.created_time_ns)] for o in _waiting(engine.state)]
    named = lambda e: dict(occurrence_id=e["occurrence_id"], event=e["theme"], day=decision // PP.DAY_NS)  # noqa: E731
    return dict(before, attempts=before["attempts"] + len(reserved), fills=[*before["fills"], *(named(e) for e in done if e["occurrence_id"] in reserved)],
                pending=[named(r) for r in waiting if r["occurrence_id"] in reserved and not any(e["occurrence_id"] == r["occurrence_id"] for e in done)])


def _bootstrap_money(engine: PaperEngine, done: list[dict], opening: dict, state: dict, at_ns: int) -> dict:
    """What the bootstrap has at risk, what the day and the whole portfolio have lost at the bids of now, and whether every bid is known."""
    bids = {b.asset_id: Decimal(b.bids[0][0]) for b in engine.state.books if b.bids and b.asset_id not in engine.state.gapped_assets}
    account, names = engine.state.account, {f["occurrence_id"] for f in state["fills"]}
    mine = [e for e in done if not e["closed"] and e["occurrence_id"] in names]
    worth = sum((Decimal(p.quantity) * bids[p.asset_id] if p.asset_id in bids else Decimal(p.cost_basis) for p in account.positions), Decimal(0))
    return dict(at_risk=sum((e["basis"] for e in mine), Decimal(0)), known=all(p.asset_id in bids for p in account.positions if Decimal(p.quantity) > 0),
                lost_today=_lost_today(done, opening, at_ns) + sum((max(Decimal(0), e["basis"] - e["quantity"] * bids.get(e["asset_id"], Decimal(0))) for e in mine), Decimal(0)),
                drawdown=max(Decimal(0), Decimal(account.initial_cash) - Decimal(account.cash) - worth))


def bootstrap_left(engine: PaperEngine, plan: dict, entries: list[dict], done: list[dict], at_ns: int) -> dict:
    """What the bootstrap leaves to the next run. Once an end is reached it stays closed."""
    state, opening = _bootstrap_state(engine, plan, entries, done), entries[0]["body"]["opening"]
    money = _bootstrap_money(engine, done, opening, state, at_ns)
    refused = PP.bootstrap_refusal(state, plan["policy"]["bootstrap"], Decimal(engine.state.account.initial_cash), "", at_ns, Decimal(0), money["drawdown"])
    return dict({k: v for k, v in state.items() if k != "pending"}, closed=refused[1] if refused and refused[0] == PP.BOOTSTRAP_CLOSED else None)


def fourth_choice(judged: dict, row: dict, choice: dict) -> dict:
    """What the ledger holds of a row before anything is sent."""
    if row["kind"] != ENTRY:
        return dict(programme=STANDARD, probability_map=choice["map"], probability_used=judged["exits"][row["occurrence_id"]])
    said = judged["pairs"][row["pair_id"]]
    value = Decimal(said["adjusted"] if said["adjusted"] is not None else said["raw"])
    return dict(programme=row["programme"], probability_map=choice["map"], probability_used=format(value if row["side"] == "YES" else 1 - value, "f"),
                **({} if row["programme"] == STANDARD else dict(menu_id=row["menu_id"], arm=judged["arm"], propensity=judged["propensity"].get(row["pair_id"], "0"))))


def decide_fourth(engine: PaperEngine, plan: dict, fee_label: str, row: dict, context: dict) -> tuple[str, dict]:
    """One row of a version 4 cycle, after the judgement of its market. The native decision and the native risk check stay as they are."""
    judged, state = context["judged"], engine.state
    tag = fourth_choice(judged, row, context)

    def left_out(reason: str, detail: str | None = None, klass: str = "ABSTAINED_NO_TRADE") -> tuple[str, dict]:
        return klass, dict(tag, reason=reason, **({} if detail is None else {"detail": detail}))
    if row["kind"] != ENTRY:
        return decide_third(engine, plan, fee_label, row, context)
    if fee_label == "COST_UNKNOWN":
        return left_out("FEE_NOT_PROVEN_UPPER_BOUND", klass="COST_UNKNOWN")
    if row["decision_time_ns"] + state.binding.latency_ns > context["finish_ns"]:
        return left_out("SEGMENT_ENDED", klass="SOURCE_GAP")
    if row["market_id"] in context["ended"]:
        return left_out("MARKET_ENDED")
    said = judged["pairs"][row["pair_id"]]
    if said["side"] not in (None, row["side"]):
        return left_out("OTHER_SIDE_CHOSEN")
    if said["reason"] is not None:
        return left_out(said["reason"], said["detail"])
    if (reason := _no_place(engine, row, context, plan["open_entries"])) is not None:
        return left_out(reason)
    mapped = dict(row, fair_value=tag["probability_used"])
    if row["programme"] == EXPLORE:
        reason, detail, quantity = _uncertain_quantity(engine, plan, row, context)
        if reason is not None:
            return left_out(reason, detail)
        book, fair, limits = _fresh_book(state, row["asset_id"], row["decision_time_ns"]), Decimal(tag["probability_used"]), plan["exploration"]
        price = _paid(book, quantity)
        if price is None:
            return left_out("TOO_LITTLE_DEPTH")
        if fair - price - _cost(state.binding, row["market_id"], price) < Decimal(limits["min_edge"]):
            return left_out("EDGE_BELOW_MIN")
        tag.update(quoted_ask=book.asks[0][0])
        plan = dict(plan, rule=dict(plan["rule"], min_edge=limits["min_edge"], max_quantity=format(quantity, "f")))
        if detail == BOOTSTRAP:
            context["ledger"].append("RESERVED", dict(occurrence_id=row["occurrence_id"]))
    klass, detail = decide(engine, plan, fee_label, mapped)
    return klass, dict(tag, **detail)


def _uncertain_quantity(engine: PaperEngine, plan: dict, row: dict, context: dict) -> tuple[str | None, str | None, Decimal | None]:
    """(why not, detail, shares) of an uncertain entry. The ordinary share comes first; where it has no place, the bootstrap may have one."""
    entries, opening, rows, limits, policy = context["entries"], context["opening"], _candidate_of(context["entries"]), plan["exploration"], plan["policy"]
    if any(e["kind"] == "TERMINAL" and e["body"].get("programme") == EXPLORE and e["body"]["terminal_class"] in INTENT_CLASSES for e in entries):
        return "ANOTHER_IDEA_OF_THE_MENU_WAS_CHOSEN", None, None
    if any(s["known_since_ns"] >= row["decision_time_ns"] for s in row["hypothesis"]["sources"]):
        return "SOURCE_NOT_KNOWN_BEFORE_DECISION", None, None
    done = episodes(engine.store, engine, rows, opening)
    mine = [(o, r) for o in _waiting(engine.state) if (r := rows[(o.asset_id, o.created_time_ns)])["programme"] == EXPLORE]
    room = _exploration_room(engine, limits, row, done, mine, opening)
    if room is None:
        return "EXPLORATION_DAILY_LOSS_REACHED", None, None
    ask, most = Decimal(_fresh_book(engine.state, row["asset_id"], row["decision_time_ns"]).asks[0][0]), Decimal(plan["rule"]["max_quantity"])
    least = _smallest(policy, row["market_id"], ask)
    worst = 1 + Decimal(engine.state.binding.fee_rate_bps) / 10_000  # the whole price can be lost, and the fill may cost more than the quote
    tags = all_tags(opening, done, _reserved(entries))
    if share_allows(tags, len(mine), limits):
        quantity = min(most, (max(room, Decimal(0)) / worst).to_integral_value(ROUND_FLOOR))
        return ("EXPLORATION_LOSS_LIMIT", None, None) if quantity < least else (None, None, quantity)
    boot, state, equity = policy["bootstrap"], _bootstrap_state(engine, plan, entries, done), Decimal(engine.state.account.initial_cash)
    money = _bootstrap_money(engine, done, opening, state, row["decision_time_ns"])
    refused = PP.bootstrap_refusal(state, boot, equity, row["theme"], row["decision_time_ns"], money["lost_today"], money["drawdown"])
    if refused is not None:
        return "SHARE_CAP_REACHED" if refused[0] == PP.BOOTSTRAP_CLOSED and STANDARD in tags else refused[0], refused[1], None
    if not money["known"]:
        return PP.BOOTSTRAP_WAITS, "MARK_UNKNOWN", None
    pending = sum((Decimal(o.reserved_cash) for o, r in mine if r["occurrence_id"] in _reserved(entries)), Decimal(0))
    quantity = PP.bootstrap_quantity(ask, least * ask if "least_shares" in policy else Decimal(policy["least_notional"][row["market_id"]]), worst, most, equity * Decimal(boot["entry_percent"]) / 100, min(room, equity * Decimal(boot["aggregate_percent"]) / 100 - money["at_risk"] - pending))
    return ("BOOTSTRAP_SIZE_NOT_POSSIBLE", None, None) if quantity is None else (None, BOOTSTRAP, quantity)


def load_choices_v2(path: Path | None, plan: dict) -> dict:
    """The map that was in use at a named cutoff, which lies before the decision."""
    _require(path is not None, "CHOICES_INVALID")
    value, raw = _load_json(path, "CHOICES_INVALID")
    _require(_sha_bytes(raw) == plan["choices_sha256"], "CHOICES_CHANGED")
    labels = value.get("idea_labels")
    _require(set(value) == {"schema_id", "idea_map", "idea_labels", "cutoff_ns", "ledger_sha256"} and value["schema_id"] == CHOICES_SCHEMA_V2
             and value["idea_map"] in learned.MAPS and type(labels) is list and len(labels) == 2 and all(map(_int_ns, labels))
             and labels[0] <= labels[1] <= 100_000 and _int_ns(value["cutoff_ns"]) and (value["ledger_sha256"] is None or _hex(value["ledger_sha256"])), "CHOICES_INVALID")
    _require(value["cutoff_ns"] < plan["segment"]["decision_ns"], "CHOICES_NOT_KNOWN_BEFORE_THE_DECISION")
    return dict(map=value["idea_map"], labels=labels, sha256=_sha_bytes(raw))


def load_opening(path: Path | None, plan: dict) -> dict:
    _require(path is not None, "OPENING_INVALID")
    value, raw = _load_json(path, "OPENING_INVALID")
    _require(_sha_bytes(raw) == plan["opening_sha256"] and raw == canonical(value) + b"\n", "OPENING_CHANGED")
    check_opening(value, plan["schema"] in WITH_POLICY)
    _require(value["as_of_ns"] < plan["frozen_at_ns"], "INPUT_NOT_KNOWN_BEFORE_THE_FREEZE")
    held = {e["asset_id"]: e["market_id"] for e in value["entries"]}
    _require(all(plan["assets"].get(a) == m for a, m in held.items()), "HELD_ASSET_NOT_IN_PLAY")
    return value


def check_opening(value: dict, fourth: bool = False) -> dict:
    code, before = "OPENING_INVALID", value.get("previous")
    _require(set(value) == {"schema", "previous", "as_of_ns", "entries", "tags", "closed_net", "explore_days", "pending", *(("bootstrap",) if fourth else ())}
             and value["schema"] == (OPENING_SCHEMA_V2 if fourth else OPENING_SCHEMA) and (not fourth or _bootstrap_state_ok(value["bootstrap"]))
             and _int_ns(value["as_of_ns"]) and type(value["entries"]) is list and type(value["tags"]) is list and all(t in (*PROGRAMMES, *((BOOTSTRAP,) if fourth else ())) for t in value["tags"])
             and type(value["closed_net"]) is dict and set(value["closed_net"]) == set(PROGRAMMES) and type(value["explore_days"]) is dict
             and type(value["pending"]) is list and all(_short(m, 200) for m in value["pending"]), code)
    _require(before is None and not (value["entries"] or value["tags"] or value["pending"] or value["explore_days"]) or type(before) is dict
             and set(before) == {"session_id", "last_sequence", "last_event_hash", "state_hash", "ledger_hash"} and _hex(before["ledger_hash"]), code)
    for entry in value["entries"]:
        _require(type(entry) is dict and set(entry) == _ENTRY_KEYS and entry["programme"] in PROGRAMMES and type(entry["days"]) is dict
                 and all(_short(entry[k], 200) for k in ("occurrence_id", "theme", "topic", "market_id", "asset_id")) and _int_ns(entry["holding_until_ns"]), code)
        _require(_dec(entry["quantity"], code) > 0, code)
    for number in [*value["closed_net"].values(), *value["explore_days"].values(), *(e[k] for e in value["entries"] for k in _MONEY), *(v for e in value["entries"] for v in e["days"].values())]:
        _dec(number, code)
    _require(len({e["market_id"] for e in value["entries"]}) == len(value["entries"]), code)
    return value


def _bootstrap_state_ok(value: object) -> bool:
    return value is None or type(value) is dict and set(value) == {"started_ns", "ends_ns", "attempts", "fills", "closed"} and all(_int_ns(value[k]) for k in ("started_ns", "ends_ns", "attempts")) \
        and (value["closed"] is None or _short(value["closed"], 60)) and type(value["fills"]) is list and all(
            type(f) is dict and set(f) == {"occurrence_id", "event", "day"} and _int_ns(f["day"]) and all(_short(f[k], 200) for k in ("occurrence_id", "event")) for f in value["fills"])


def first_opening(fourth: bool = False) -> dict:
    """What the very first cycle of a portfolio starts from."""
    return dict(schema=OPENING_SCHEMA_V2 if fourth else OPENING_SCHEMA, previous=None, as_of_ns=0, entries=[], tags=[], closed_net=dict.fromkeys(PROGRAMMES, "0"), explore_days={}, pending=[],
                **({"bootstrap": None} if fourth else {}))


def closing_state(run_dir: Path, fourth: bool = False) -> dict:
    """The opening that the finished run in ``run_dir`` leaves to the next one, from its ledger and store alone. ``fourth``: for a plan of
    version 4, which may follow a version 3 run. The other way round is refused: it would lose what the bootstrap has used."""
    entries = read_ledger(Path(run_dir) / LEDGER)
    frozen, last = entries[0]["body"], entries[-1]
    _require(frozen["plan"]["schema"] in (PLAN_SCHEMA_V3, *WITH_POLICY) and last["kind"] == "RUN_FINISHED", "PREVIOUS_RUN_NOT_FINISHED")
    _require(fourth or frozen["plan"]["schema"] == PLAN_SCHEMA_V3, "OPENING_INVALID")
    opening = frozen["opening"]
    with PaperStore(Path(run_dir) / PAPER) as store:
        engine = PaperEngine.open(store)
        _require(engine.state.control_state == "RUNNING" and engine.state.session_id == frozen["session_id"] and last["body"]["paper_head"] == _head(store), "PAPER_STORE_FOREIGN")
        head, done = store.current_head(), episodes(store, engine, _candidate_of(entries), opening)
        ended, days = [e for e in done if e["closed"]], {d: Decimal(v) for d, v in opening["explore_days"].items()}
        for one in ended:
            for day, value in one["days"].items() if one["programme"] == EXPLORE else ():
                days[day] = days.get(day, Decimal(0)) + value
        text = lambda value: format(value, "f")  # noqa: E731
        more = {}
        if fourth:
            more["bootstrap"] = None if frozen["plan"]["schema"] == PLAN_SCHEMA_V3 else bootstrap_left(engine, frozen["plan"], entries, done, last["body"]["finish_time_ns"])
        return dict(
            schema=OPENING_SCHEMA_V2 if fourth else OPENING_SCHEMA, as_of_ns=last["body"]["finish_time_ns"], **more,
            previous=dict(session_id=engine.state.session_id, last_sequence=head.last_sequence, last_event_hash=head.last_event_hash, state_hash=head.state_hash, ledger_hash=last["hash"]),
            entries=[dict({k: e[k] for k in _ENTRY_KEYS - {*_MONEY, "days"}}, days={d: text(v) for d, v in sorted(e["days"].items())}, **{k: text(e[k]) for k in _MONEY})
                     for e in done if not e["closed"]],
            tags=all_tags(opening, done, _reserved(entries)), explore_days={d: text(v) for d, v in sorted(days.items())}, pending=list(engine.state.resolution_pending),
            closed_net={p: text(sum((e["net"] for e in ended if e["programme"] == p), Decimal(opening["closed_net"][p]))) for p in PROGRAMMES})


def load_choices(path: Path | None) -> dict:
    """The probability map that the research ledger has in use, with the labels it learned from; without a file the first map."""
    if path is None or not Path(path).exists():
        return dict(map=learned.MAPS[0], labels=[0, 0], sha256=None)
    value, raw = _load_json(path, "CHOICES_INVALID", floats=True)
    labels = value.get("idea_labels")
    _require(value.get("schema_id") == CHOICES_SCHEMA and value.get("idea_map") in learned.MAPS and type(labels) is list and len(labels) == 2
             and all(map(_int_ns, labels)) and labels[0] <= labels[1] <= 100_000, "CHOICES_INVALID")
    return dict(map=value["idea_map"], labels=labels, sha256=_sha_bytes(raw))


def _judged(entries: list[dict]) -> dict | None:
    return next((e["body"] for e in entries if e["kind"] == "JUDGED"), None)


def programme_report(entries: list[dict], store: PaperStore, engine: PaperEngine, snapshot) -> dict:
    """Shares, simulated results and every idea with its later end. All of it comes from the journal, none from a claim."""
    limits, rows = entries[0]["body"]["plan"]["exploration"], _candidate_of(entries)
    opening = entries[0]["body"].get("opening")
    done = episodes(store, engine, rows, opening)
    tags, earlier = all_tags(opening, done, _reserved(entries)), {p: Decimal(0) if opening is None else Decimal(opening["closed_net"][p]) for p in PROGRAMMES}
    _require(share_held(tags, limits, *(() if opening is None else (len(opening["tags"]),))), "EXPLORATION_SHARE_BROKEN")
    # Both sides round to 28 digits, each in its own order of sums, so only a difference that no rounding makes is refused.
    _require(abs(sum((e["net"] for e in done), sum(earlier.values())) - Decimal(engine.state.account.realized_pnl)) <= ROUNDING, "PROGRAMME_RECONCILIATION_BLOCKED")
    ends: dict[str, str] = {}
    for e in store.events():  # an end without a winner is pending for the engine and may still get one; the first winner settles
        if e.event_type == "MARKET_EVENT" and e.data["kind"] == "RESOLUTION" and e.data["winner_asset_id"] is not None:
            ends.setdefault(e.data["market_id"], e.data["winner_asset_id"])
    entered, terminal = {e["occurrence_id"]: e for e in done}, _claimed(entries)[2]
    ideas = []
    for row in rows.values():
        if row["programme"] != EXPLORE:
            continue
        one, how = entered.get(row["occurrence_id"]), terminal[row["occurrence_id"]]
        end = ends.get(row["market_id"])
        ideas.append(dict(case=row["occurrence_id"], theme=row["hypothesis"]["theme"], programme=EXPLORE, probability=float(row["fair_value"]), selected=how["terminal_class"] in INTENT_CLASSES,
                          label=None if end is None else end == row["asset_id"], net=format(one["net"], "f") if one and one["closed"] else None,
                          cost=round(float(one["paid"] / one["bought"] - one["quote"]), 9) if one else None,
                          said=[dict(role=s["role"], prediction=_number(s["prediction"])) for s in row["hypothesis"]["said"]]))
    count = _uncertain(tags)
    by = {p: [e for e in done if e["programme"] == p] for p in PROGRAMMES}
    return dict(entries=len(tags), explore_entries=count, explore_share=None if not tags else round(count / len(tags), 6), window_share=None if not tags else round(_uncertain(tags[-limits["window"]:]) / len(tags[-limits["window"]:]), 6),
                shortfall=max(0, limits["target_percent"] * len(tags) // 100 - count), target_percent=limits["target_percent"], upper_percent=limits["upper_percent"],
                net={p: format(sum((e["net"] for e in g), earlier[p]), "f") for p, g in by.items()}, closed={p: sum(e["closed"] for e in g) for p, g in by.items()},
                worst_result={p: None if not g else format(min(e["net"] for e in g), "f") for p, g in by.items()},
                left_out={r: n for r in sorted({t.get("reason") for t in terminal.values() if t.get("programme") == EXPLORE and t.get("reason")}) if (n := sum(t.get("reason") == r and t.get("programme") == EXPLORE for t in terminal.values()))},
                **({"bootstrap": bootstrap_left(engine, entries[0]["body"]["plan"], entries, done, entries[-1]["body"].get("finish_time_ns", engine.state.last_market_receive_ns or 0))} if _judged(entries) else {}),
                ideas=ideas, no_trade_result="0", results="SIMULATED_NOT_EVIDENCE_OF_PROFIT")


def cycle_facts(run_dir: Path) -> dict:
    """What a finished version 3 run did, for its caller's own record: counts, money and the entries that closed, in the order of
    their end. Everything is read from the ledger and the store."""
    entries = read_ledger(Path(run_dir) / LEDGER)
    rows, terminal = _candidate_of(entries), _claimed(entries)[2]
    with PaperStore(Path(run_dir) / PAPER) as store:
        engine = PaperEngine.open(store)
        report = build_report(entries, store, engine)
        judged = _judged(entries)
        ended = sorted((e for e in episodes(store, engine, rows, entries[0]["body"]["opening"]) if e["closed"]), key=lambda e: (e["ended_ns"], e["occurrence_id"]))
        return dict(ledger_hash=entries[-1]["hash"], orders=sum(report["orders_as_of"]["by_status"].values()), fills=sum(e.event_type == "PAPER_FILL" for e in store.events()),
                    settled=sum(e.event_type == "POSITION_SETTLED" for e in store.events()), risk_denied=report["funnel"]["risk_denied"],
                    exits_refused=sum(terminal[r["occurrence_id"]].get("risk_permitted") is False for r in rows.values() if r["kind"] != "ENTRY"), not_filled=report["orders_as_of"]["not_filled_quantity"],
                    fees=report["outcomes"]["fee_total"], realized=report["outcomes"]["realized"], unrealized=report["outcomes"]["unrealized"], cash=engine.state.account.cash,
                    **({} if judged is None else {"judged": judged["pairs"], "bootstrap": report["programmes"]["bootstrap"]}),
                    reasons={t["occurrence_id"]: t.get("reason") or t["terminal_class"] for t in terminal.values()},
                    closed=[{**{k: e[k] for k in ("occurrence_id", "market_id", "asset_id", "programme", "theme", "topic", "ended_ns")}, "net": format(e["net"], "f")} for e in ended])


# ---------------------------------------------------------------- run

def _claimed(entries: list[dict]) -> tuple[dict, set, dict]:
    started, rows, terminal = {}, set(), {}
    for entry in entries:
        body = entry["body"]
        if entry["kind"] in ("STARTED", "DUPLICATE_SUPPRESSED"):
            rows.add((body["candidates_sha256"], body["row_index"]))
        if entry["kind"] == "STARTED":
            started[body["occurrence_id"]] = body
        elif entry["kind"] == "TERMINAL":
            terminal[body["occurrence_id"]] = body
    return started, rows, terminal


@contextmanager
def _alone(run_dir: Path):
    """One run at a time in one run directory: a run by hand and one of the tick would write the same ledger. The lock ends with
    the process, so a crash leaves nothing behind."""
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "lock", "a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ForwardStop("RUN_DIRECTORY_BUSY") from None
        yield


def run(args) -> dict:
    run_dir = _outside_repo(args.run_dir)
    plan, plan_sha, binding, limits = load_plan(args.plan)
    if plan["schema"] in (PLAN_SCHEMA_V3, *WITH_POLICY):
        rows, cand_sha = load_candidates_v3(args.candidates, plan)
        learned_choice, opening = load_choices_v2(args.choices, plan), load_opening(args.opening, plan)
        _require(args.finish_time_ns is not None and args.finish_time_ns > plan["segment"]["opened_ns"] and args.max_decisions >= len(rows), "SEGMENT_END_INVALID")
        _require((args.previous_run is None) == (opening["previous"] is None) and (args.previous_run is None or closing_state(args.previous_run, plan["schema"] in WITH_POLICY) == opening), "OPENING_NOT_OF_THE_RUN_BEFORE")
        args.third = dict(opening=opening, plan=plan, ends=load_ends(args.ends))
        with _alone(run_dir):
            return _open_and_run(args, run_dir, plan, plan_sha, binding, limits, fee_scenario(plan, binding), rows, cand_sha, learned_choice)
    args.third = None
    second = plan["schema"] == PLAN_SCHEMA_V2
    rows, cand_sha = load_candidates(args.candidates, plan["frozen_at_ns"], second)
    learned_choice = load_choices(args.choices) if second else None
    fee_label = fee_scenario(plan, binding)
    with _alone(run_dir):
        return _open_and_run(args, run_dir, plan, plan_sha, binding, limits, fee_label, rows, cand_sha, learned_choice)


def _open_and_run(args, run_dir, plan, plan_sha, binding, limits, fee_label, rows, cand_sha, learned_choice) -> dict:
    ledger_path, paper_path = run_dir / LEDGER, run_dir / PAPER
    if ledger_path.exists():
        ledger = Ledger(ledger_path, read_ledger(ledger_path))
        frozen = ledger.entries[0]["body"]
        _require(frozen["plan_sha256"] == plan_sha, "PLAN_CHANGED")
        _require(_gap_rule(frozen), "NEW_RUN_DIRECTORY_REQUIRED")
        store = PaperStore(paper_path)
        engine = PaperEngine.open(store)
        _require(engine.state.control_state != "RECONCILIATION_BLOCKED"
                 and engine.state.session_id == frozen["session_id"], "PAPER_STORE_FOREIGN")
        last = ledger.entries[-1]
        # After a clean finish nobody else may have written; after a crash only our own submit may have.
        _require(last["kind"] != "RUN_FINISHED" or last["body"]["paper_head"] == _head(store), "PAPER_STORE_FOREIGN")
    else:
        _require(not paper_path.exists(), "PAPER_STORE_FOREIGN")
        ledger = Ledger(ledger_path, [])
        store = PaperStore(paper_path, create=True)
        if args.previous_run is None:
            engine = PaperEngine.create_research(store, binding, limits, session_label=plan["session_label"],
                                                 created_time_ns=plan["frozen_at_ns"])
        else:
            with PaperStore(Path(args.previous_run) / PAPER) as before:
                engine = PaperEngine.create_continued(store, before, binding, limits, session_label=plan["session_label"],
                                                      created_time_ns=plan["frozen_at_ns"])
        ledger.append("PLAN_FROZEN", dict(
            plan_sha256=plan_sha, plan=plan, binding_id=binding.binding_id, session_id=engine.state.session_id,
            plan_evidence_class="LOCAL_RUN_ORDER", fee_label=fee_label, gap_rule=GAP_RULE, paper_head=_head(store),
            **({} if args.third is None else {"opening": args.third["opening"], "candidates_sha256": cand_sha})))
    try:
        return _resume_and_run(args, plan, fee_label, rows, cand_sha, ledger, store, engine, learned_choice)
    finally:
        store.close()


def _resume_and_run(args, plan, fee_label, rows, cand_sha, ledger, store, engine, learned_choice=None) -> dict:
    journal = _journal(store)
    third = args.third
    stream, source, lineages = (market_events if third is None else third_events)(args, journal, _source_kind(ledger.entries))
    if third is not None:
        same = [e["body"] for e in ledger.entries if e["kind"] == "RUN_INVOKED"]
        _require(all(b["market_source"] == source and b["finish_time_ns"] == args.finish_time_ns for b in same) and ledger.entries[0]["body"]["candidates_sha256"] == cand_sha, "CYCLE_INPUT_CHANGED")
    claimed = {(b["candidate"]["asset_id"], b["candidate"]["decision_time_ns"]): oid
               for oid, b in _claimed(ledger.entries)[0].items()}
    _require(all(claimed.get((r["asset_id"], r["decision_time_ns"]), r["occurrence_id"]) == r["occurrence_id"]
                 for r in rows), "CANDIDATES_OCCURRENCE_COLLISION")
    started, _rows, terminal = _claimed(ledger.entries)
    if ledger.entries[-1]["kind"] != "RUN_FINISHED":
        _require_own_writes(ledger.entries, store, lineages,
                            [b["candidate"] for oid, b in started.items() if oid not in terminal])
    events = _checked(stream, journal[-1].receive_time_ns if journal else 0)
    ledger.append("RUN_INVOKED", dict(candidates_sha256=cand_sha, signal_label="IMPORTED_UNVERIFIED_SIGNAL",
                                      market_source=source, max_decisions=args.max_decisions,
                                      **({} if learned_choice is None else {"choices": learned_choice}),
                                      **({} if third is None else {"finish_time_ns": args.finish_time_ns})))
    menus, decided = {}, {b["candidate"].get("menu_id"): b["candidates_sha256"] for b in _claimed(ledger.entries)[0].values()}
    for row in rows if learned_choice is not None else ():
        menus.setdefault(row["menu_id"], {}).setdefault(row["occurrence_id"], row)
    _require(all(m is None or len(g) <= MAX_MENU for m, g in menus.items()), "CANDIDATES_INVALID")
    started, seen_rows, terminal = _claimed(ledger.entries)
    for occurrence_id, body in started.items():  # reconcile STARTED without terminal exactly once
        if occurrence_id in terminal:
            continue
        order = _committed_order(engine, body["candidate"])
        if order is None:
            ledger.append("TERMINAL", dict(occurrence_id=occurrence_id, terminal_class="INTERRUPTED_OR_UNKNOWN",
                                           reason="NO_COMMITTED_NATIVE_INTENT", **body.get("choice", {})))
        else:
            ledger.append("TERMINAL", dict(occurrence_id=occurrence_id, terminal_class="RECOVERED",
                                           **body.get("choice", {}), **_intent_body(engine, order)))
    started, seen_rows, terminal = _claimed(ledger.entries)
    position, decisions, ended = 0, 0, {e.market_id for e in journal if e.kind == "RESOLUTION"}

    def feed(before_ns: int | None) -> None:
        nonlocal position
        while position < len(events) and (before_ns is None or events[position].receive_time_ns < before_ns):
            engine.process_market_event(events[position])
            if events[position].kind == "RESOLUTION":
                ended.add(events[position].market_id)
            position += 1

    stopped_at, numbered = None, list(enumerate(rows))
    if "policy" in plan:  # all rows are judged at their one moment, and that is written down before the first of them is started
        if _judged(ledger.entries) is None:
            engine.check_store_head()
            feed(plan["segment"]["decision_ns"])
            ledger.append("JUDGED", dict(judge(engine.state, plan, rows, learned_choice), paper_head=_head(store)))
        place = {name: n for n, name in enumerate(_judged(ledger.entries)["order"], 1)}
        numbered.sort(key=lambda item: (place.get(item[1]["pair_id"], 0), item[0]))
    for index, row in numbered:
        if (cand_sha, index) in seen_rows:
            continue
        if row["occurrence_id"] in started:
            claimed = started[row["occurrence_id"]]["candidate"]
            ledger.append("DUPLICATE_SUPPRESSED", dict(occurrence_id=row["occurrence_id"], candidates_sha256=cand_sha,
                                                       row_index=index, content_matches=claimed == row))
            continue
        if decisions >= args.max_decisions:
            stopped_at = row["decision_time_ns"]
            break
        # A menu is what stands at one moment. An idea that comes later was unknown then: it takes nothing from the earlier ones and gets no second draw.
        whole = [] if learned_choice is None else list(menus[row["menu_id"]].values())
        context = {} if learned_choice is None else dict(
            learned_choice, menu=[r for r in whole if r["decision_time_ns"] == row["decision_time_ns"]], entries=ledger.entries,
            menu_repeated=decided.get(row["menu_id"], cand_sha) != cand_sha or min(r["decision_time_ns"] for r in whole) < row["decision_time_ns"])
        if third is not None:
            context.update(opening=third["opening"], finish_ns=args.finish_time_ns, ended=ended, menu=[r for r in context["menu"] if r["side"] == "YES"],
                           pair=[r for r in rows if r["pair_id"] == row["pair_id"]], menu_repeated=False)
        if "policy" in plan:
            context.update(judged=_judged(ledger.entries), ledger=ledger)
        ledger.append("STARTED", dict(occurrence_id=row["occurrence_id"], candidates_sha256=cand_sha,
                                      row_index=index, candidate=row, paper_head=_head(store),
                                      **({"choice": fourth_choice(context["judged"], row, context) if "judged" in context else programme_tag(plan, row, context)} if context else {})))
        started[row["occurrence_id"]] = dict(candidate=row)
        engine.check_store_head()
        feed(row["decision_time_ns"])
        if learned_choice is None:
            klass, detail = decide(engine, plan, fee_label, row)
        else:
            klass, detail = (decide_programme if third is None else decide_fourth if "judged" in context else decide_third)(engine, plan, fee_label, row, context)
        ledger.append("TERMINAL", dict(occurrence_id=row["occurrence_id"], terminal_class=klass, **detail))
        decisions += 1
    feed(stopped_at)
    if args.finish_time_ns is not None:
        engine.advance_time(args.finish_time_ns)
    report = build_report(ledger.entries, store, engine)
    recorded = _claimed(ledger.entries)[1]
    ledger.append("RUN_FINISHED", dict(snapshot_id=report["snapshot_id"], paper_head=_head(store),
                                       decisions_this_run=decisions, bound_reached=stopped_at is not None,
                                       input_file_rows=len(rows),
                                       input_rows_not_reached=sum((cand_sha, i) not in recorded
                                                                  for i in range(len(rows))),
                                       **({} if third is None else {"finish_time_ns": args.finish_time_ns})))
    report["ledger_head"] = ledger.entries[-1]["hash"]
    Path(ledger.path.parent / REPORT).write_bytes(canonical(report) + b"\n")
    return report


# ---------------------------------------------------------------- report and reconciliation

def build_report(entries: list[dict], store: PaperStore, engine: PaperEngine) -> dict:
    snapshot = build_research_paper_performance_snapshot(store)
    snap = snapshot_to_mapping(snapshot)
    started, rows, terminal = _claimed(entries)
    suppressed = sum(e["kind"] == "DUPLICATE_SUPPRESSED" for e in entries)
    by_class = {k: sum(t["terminal_class"] == k for t in terminal.values()) for k in TERMINAL_CLASSES}
    intents = [t for t in terminal.values() if t["terminal_class"] in INTENT_CLASSES]
    orders = engine.state.orders
    by_status = {s: sum(o.status == s for o in orders) for s in ORDER_STATUSES}
    unfilled = [o for o in orders if o.status != "REJECTED" and Decimal(o.filled_quantity) < Decimal(o.quantity)]
    native_closed = dict(snapshot.closed_order_state_counts)
    _require(len(rows) == len(started) + suppressed
             and len(started) == len(terminal) and set(started) == set(terminal)
             and len(intents) == snapshot.intent_count == len({t["intent_id"] for t in intents})
             and {t["intent_id"] for t in intents} == {o.intent_id for o in orders}
             and sum(not t["risk_permitted"] for t in intents) == snapshot.risk_deny_count
             and sum(by_status.values()) == snapshot.order_count
             and all(by_status[s] == native_closed[s] for s in CLOSED_STATUSES), "FUNNEL_RECONCILIATION_BLOCKED")
    frozen = entries[0]["body"]
    source = _source_kind(entries)
    resolutions = [e.data for e in store.events()
                   if e.event_type == "MARKET_EVENT" and e.data["kind"] == "RESOLUTION"]
    pending = set(engine.state.resolution_pending)
    positions = [dict(market_id=p.market_id, asset_id=p.asset_id, quantity=p.quantity,
                      status="UNSETTLED_RESOLUTION_PENDING" if p.market_id in pending else "UNSETTLED_OPEN")
                 for p in engine.state.account.positions if Decimal(p.quantity) != 0]
    second = {} if "exploration" not in frozen["plan"] else dict(programmes=programme_report(entries, store, engine, snapshot))
    gaps = dict(market_gaps=gap_report(store, engine)) if _gap_rule(frozen) else {}
    return dict(
        schema=REPORT_SCHEMA_V4 if "policy" in frozen["plan"] else REPORT_SCHEMA_V3 if "opening" in frozen else REPORT_SCHEMA_V2 if second else REPORT_SCHEMA, **second, **gaps, snapshot_id=snapshot.snapshot_id, paper_head=_head(store),
        plan_sha256=frozen["plan_sha256"],
        labels=dict(signal="IMPORTED_UNVERIFIED_SIGNAL", market_source=SOURCE_LABELS.get(source),
                    fills="SIMULATED_PAPER_FILL", fee=frozen["fee_label"],
                    plan_evidence_class=frozen["plan_evidence_class"],
                    resolution="WP169_ACCEPTED_OBSERVATION" if source == "WP169" else "IMPORTED_UNVERIFIED_RESOLUTION"),
        funnel=dict(raw_candidate_rows=len(rows), unique_occurrences=len(started),
                    suppressed_duplicate_rows=suppressed, terminals=len(terminal), by_class=by_class,
                    native_intent_count=snapshot.intent_count, risk_denied=snapshot.risk_deny_count),
        orders_as_of=dict(cutoff_ns=snapshot.information_cutoff_ns, by_status=by_status,
                          nonterminal=["OPEN", "PARTIALLY_FILLED"], not_filled_count=len(unfilled),
                          not_filled_quantity=format(sum((Decimal(o.quantity) - Decimal(o.filled_quantity)
                                                          for o in unfilled), Decimal(0)), "f")),
        outcomes=dict(realized=snap["realized_paper_pnl"],
                      unrealized=snap["unrealized_paper_pnl"] if snap["unrealized_paper_pnl"] is not None
                      else "UNKNOWN",
                      fee_total=snap["fee_total"], resolution_pending_count=snapshot.resolution_pending_count,
                      resolutions_with_winner=sum(r["winner_asset_id"] is not None for r in resolutions),
                      resolutions_without_winner=sum(r["winner_asset_id"] is None for r in resolutions),
                      unsettled_positions=positions, all_positions_closed=not positions),
        authority=dict(research_paper_only=True, real_capital_usd="0", simulated_paper_only=True,
                       live=False, execution_authority=False, hermes_authority=False),
        claims=dict(venue_return=False, edge=False, qualification=False, oos=False, exact_venue_fee=False),
    )


def _verify_gaps(frozen: dict, journal: list[PaperMarketEvent], kind: str | None, store: Path | None) -> None:
    """Apply the rule again to the rows that the journal was made from and, where it is given, compare with the source store."""
    if not _gap_rule(frozen):
        _require(not any(e.lineage.startswith(ADDED) for e in journal), "GAP_RULE_INVALID")
        _require(store is None, "NEW_RUN_DIRECTORY_REQUIRED")
        return
    try:
        rows = source_rows(journal)
        same = list(with_gaps(rows)) == journal
    except ForwardStop:
        same = False
    _require(same, "GAP_RULE_INVALID")
    if store is not None:
        _require(kind == "WP169", "MARKET_SOURCE_CHANGED")
        source = with_gaps(recorded_rows(store, len(rows) + MAX_NEW_EVENTS))
        _require(list(islice(source, len(journal))) == journal, "WP169_HISTORY_CHANGED")


def _verify_third(args, entries: list[dict], journal: list[PaperMarketEvent]) -> None:
    """The opening again from the run before it and, where the segment is still there, the feed again from every row."""
    frozen = entries[0]["body"]
    plan, opening = frozen["plan"], frozen["opening"]
    _require(_sha_bytes(canonical(opening) + b"\n") == plan["opening_sha256"], "OPENING_CHANGED")
    before = getattr(args, "previous_run", None)
    _require((opening["previous"] is None or before is not None) and (before is None or closing_state(before, plan["schema"] in WITH_POLICY) == opening), "OPENING_NOT_OF_THE_RUN_BEFORE")
    invoked = next(e["body"] for e in entries if e["kind"] == "RUN_INVOKED")
    store, (ends, ends_sha) = getattr(args, "market_truth_store", None), load_ends(getattr(args, "ends", None))
    if store is not None:
        _require(invoked["market_source"] == dict(kind="WP169", sha256=None, ends_sha256=ends_sha), "MARKET_SOURCE_CHANGED")
        _require(third_feed(plan, recorded_rows(store, MAX_NEW_EVENTS), ends, invoked["finish_time_ns"]) == journal, "WP169_HISTORY_CHANGED")


def _verify_judged(entries: list[dict], events: tuple) -> None:
    """The judgement again from the native books of its moment and the rows that the ledger holds."""
    found, plan = _judged(entries), entries[0]["body"]["plan"]
    if "policy" not in plan:
        return
    _require(found is not None, "JUDGEMENT_CHANGED")
    rows = [b["candidate"] for b in sorted(_claimed(entries)[0].values(), key=lambda b: b["row_index"])]
    choice = next(e["body"]["choices"] for e in entries if e["kind"] == "RUN_INVOKED")
    state = _replay_journal(tuple(e for e in events if e.sequence <= found["paper_head"]["sequence"]))
    _require(dict(judge(state, plan, rows, choice), paper_head=found["paper_head"]) == found, "JUDGEMENT_CHANGED")
    _require(_ran_as_judged(entries, events, found, choice), "JUDGEMENT_CHANGED")


# Why a judged row may still end before its judgement is looked at, and the reasons that only a judgement gives.
BEFORE_JUDGEMENT = ("FEE_NOT_PROVEN_UPPER_BOUND", "SEGMENT_ENDED", "MARKET_ENDED", "NO_COMMITTED_NATIVE_INTENT")
ONLY_JUDGED = ("MARKET_BENCHMARK_MISSING", "BOOKS_DISAGREE", "MARKET_DISAGREEMENT_UNRESOLVED", "NO_SIDE_WITH_A_BOOK", "LEAST_ORDER_UNKNOWN", "OTHER_SIDE_CHOSEN")


def _ran_as_judged(entries: list[dict], events: tuple, found: dict, choice: dict) -> bool:
    """Whether the run did what was judged: once, at the last book before the decision and before any row; the rows in the judged order;
    each row with the end that its judgement allows; and an uncertain order beyond the share only from a place written down before its
    end. A place that was taken right before a crash, without an order, leaves no native trace: the caller's own record of the ledger
    hash holds that."""
    plan, opening = entries[0]["body"]["plan"], entries[0]["body"]["opening"]
    at = {(e["kind"], e["body"].get("occurrence_id")): n for n, e in enumerate(entries)}
    started, _rows, terminal = _claimed(entries)
    order = {name: n for n, name in enumerate(found["order"], 1)}
    ran = [(order.get(b["candidate"]["pair_id"], 0), b["row_index"]) for b in (e["body"] for e in entries if e["kind"] == "STARTED")]
    if sum(e["kind"] == "JUDGED" for e in entries) != 1 or ran != sorted(ran) or any(kind in ("STARTED", "RESERVED", "TERMINAL") and n < at["JUDGED", None] for (kind, _), n in at.items()) \
            or any((e.sequence <= found["paper_head"]["sequence"]) != (e.data["receive_time_ns"] < plan["segment"]["decision_ns"]) for e in events if e.event_type == "MARKET_EVENT"):
        return False
    share = share_allows(opening["tags"], 0, plan["exploration"])  # every row is sent at the one decision, before any fill of this run
    if any(not at["STARTED", name] < at["RESERVED", name] < at["TERMINAL", name] or started[name]["candidate"]["programme"] != EXPLORE or share for name in _reserved(entries)):
        return False
    for name, body in started.items():
        row, end = body["candidate"], terminal[name]
        sent, reason = end["terminal_class"] in INTENT_CLASSES, end.get("reason")
        if any(end.get(k) != v for k, v in fourth_choice(found, row, choice).items()):
            return False
        if row["kind"] != ENTRY or reason in BEFORE_JUDGEMENT:
            continue
        said = found["pairs"][row["pair_id"]]
        asked = "OTHER_SIDE_CHOSEN" if said["side"] not in (None, row["side"]) else said["reason"]
        if (sent or (reason, end.get("detail")) != (asked, None if asked == "OTHER_SIDE_CHOSEN" else said["detail"])) if asked is not None else reason in ONLY_JUDGED:
            return False
        if sent and row["programme"] == EXPLORE and not share and name not in _reserved(entries):
            return False
    return True


def verify(args) -> dict:
    """Cold, read-only: recompute chain, plan hash, gap rule, native snapshot and funnel; write nothing."""
    run_dir = Path(args.run_dir)
    plan_raw = Path(args.plan).read_bytes()
    entries = read_ledger(run_dir / LEDGER)
    frozen = entries[0]["body"]
    _require(frozen["plan_sha256"] == _sha_bytes(plan_raw), "PLAN_CHANGED")
    _require(entries[-1]["kind"] == "RUN_FINISHED", "RUN_INCOMPLETE_RESUME_REQUIRED")
    paper_path = run_dir / PAPER
    _require(paper_path.is_file(), "PAPER_STORE_FOREIGN")
    try:
        with PaperStore(paper_path) as store:
            engine = PaperEngine.open(store)
            _require(engine.state.session_id == frozen["session_id"]
                     and engine.state.control_state != "RECONCILIATION_BLOCKED", "PAPER_STORE_FOREIGN")
            journal = {e.sequence: e.event_hash for e in store.events()}
            for entry in entries:
                head = entry["body"].get("paper_head")
                _require(head is None or journal.get(head["sequence"]) == head["event_hash"], "PAPER_STORE_FOREIGN")
            if "opening" in frozen:
                _verify_third(args, entries, _journal(store))
                _verify_judged(entries, store.events())
            else:
                _verify_gaps(frozen, _journal(store), _source_kind(entries), getattr(args, "market_truth_store", None))
            report = build_report(entries, store, engine)
    except PaperTradingError as exc:
        raise ForwardStop("PAPER_STORE_FOREIGN" if "RECONCILIATION" in str(exc) else f"PAPER_{exc}") from None
    _require(report["snapshot_id"] == entries[-1]["body"]["snapshot_id"], "PAPER_STORE_ALTERED_AFTER_RUN")
    report["ledger_head"] = entries[-1]["hash"]
    return dict(status="VERIFIED", report=report)


# ---------------------------------------------------------------- feedback

def feedback(args, *, backend=None) -> dict:
    """Offline PERFORMANCE_UPDATE only for a matching lifecycle version; never changes the plan."""
    verified = verify(args)
    entries = read_ledger(Path(args.run_dir) / LEDGER)
    plan = entries[0]["body"]["plan"]
    pending = dict(status="FEEDBACK_PENDING_NO_MATCHING_LIFECYCLE", backend_calls=0,
                   snapshot_id=verified["report"]["snapshot_id"])
    if plan["strategy_version_id"] is None or args.lifecycle_store is None:
        return pending
    inputs, _raw = _load_json(args.feedback_input, "FEEDBACK_INPUT_INVALID", floats=True)
    _require(set(inputs) == {"schema", "information_cutoff", "decision_time_ns", "provider_label", "model_label",
                             "manager_clock_utc", "manager_draft", "manager_usage"}
             and inputs["schema"] == FEEDBACK_SCHEMA and type(inputs["manager_draft"]) is dict
             and "request_id" not in inputs["manager_draft"] and type(inputs["manager_usage"]) is dict
             and _int_ns(inputs["decision_time_ns"]) and type(inputs["manager_clock_utc"]) is str,
             "FEEDBACK_INPUT_INVALID")
    try:
        clock_at = datetime.fromisoformat(inputs["manager_clock_utc"].replace("Z", "+00:00"))
    except ValueError:
        raise ForwardStop("FEEDBACK_INPUT_INVALID") from None
    lifecycle = load_strategy_lifecycle_store(args.lifecycle_store)
    _require(lifecycle.is_valid, "LIFECYCLE_STORE_INVALID")
    _plan, _sha, binding, _limits = load_plan(args.plan)
    version = lifecycle.snapshot.version_by_id(plan["strategy_version_id"])
    if version is None or binding.candidate_id not in version.evidence_refs:
        return pending
    if backend is None:
        backend = _EchoDraftBackend(inputs["manager_draft"], inputs["manager_usage"])
    manager = _outside_repo(args.manager_store)
    if not manager.exists():
        sm.initialize_hermes_strategy_manager_store(manager)
    receipt = fb.run_paper_performance_update(
        paper_store_path=Path(args.run_dir) / PAPER, expected_binding=binding, lifecycle_snapshot=lifecycle.snapshot,
        strategy_version_id=plan["strategy_version_id"], information_cutoff=inputs["information_cutoff"],
        decision_time_ns=inputs["decision_time_ns"], backend=backend,
        hermes_manager_store_path=manager, provider_label=inputs["provider_label"],
        model_label=inputs["model_label"], clock=lambda: clock_at)
    return dict(status=receipt["status"], reason_code=receipt["reason_code"],
                backend_calls=getattr(backend, "call_count", 0), snapshot_id=verified["report"]["snapshot_id"],
                receipt=receipt)


# ---------------------------------------------------------------- CLI

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run")
    run_p.add_argument("--plan", type=Path, required=True)
    run_p.add_argument("--candidates", type=Path, required=True)
    run_p.add_argument("--run-dir", type=Path, required=True)
    run_p.add_argument("--max-decisions", type=int, required=True)
    run_p.add_argument("--max-market-events", type=int, default=1000)
    run_p.add_argument("--finish-time-ns", type=int, default=None)
    run_p.add_argument("--choices", type=Path, default=None)  # not read by a version 1 plan
    run_p.add_argument("--opening", type=Path, default=None)  # this and the next two are read by a version 3 plan only
    run_p.add_argument("--previous-run", type=Path, default=None)
    run_p.add_argument("--ends", type=Path, default=None)
    source = run_p.add_mutually_exclusive_group(required=True)
    source.add_argument("--replay-events", type=Path)
    source.add_argument("--market-truth-store", type=Path)
    for name in ("verify", "feedback"):
        p = sub.add_parser(name)
        p.add_argument("--plan", type=Path, required=True)
        p.add_argument("--run-dir", type=Path, required=True)
    sub.choices["verify"].add_argument("--market-truth-store", type=Path, default=None)  # compare the journal with its source too
    sub.choices["verify"].add_argument("--previous-run", type=Path, default=None)
    sub.choices["verify"].add_argument("--ends", type=Path, default=None)
    fb_p = sub.choices["feedback"]
    fb_p.add_argument("--lifecycle-store", type=Path, default=None)
    fb_p.add_argument("--feedback-input", type=Path, required=True)
    fb_p.add_argument("--manager-store", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "run" and not (1 <= args.max_decisions <= 100_000):
        print(json.dumps(dict(status="REJECTED", reason_code="MAX_DECISIONS_INVALID")))
        return 2
    with no_network() as attempts:
        try:
            result = dict(run=lambda: dict(status="COMPLETED", report=run(args)), verify=lambda: verify(args),
                          feedback=lambda: feedback(args))[args.command]()
            code = 0
        except (ForwardStop, PaperTradingError, ProofStop, OSError) as exc:
            result, code = dict(status="REJECTED", reason_code=str(exc)), 1
    if attempts:
        result, code = dict(status="REJECTED", reason_code="NETWORK_ATTEMPTED"), 1
    print(json.dumps(result, sort_keys=True, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
