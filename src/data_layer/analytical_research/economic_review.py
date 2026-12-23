"""Independent economic statement and owner review (S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01).

Pure: no file, clock, process or network access. Inputs are the folded cycle ledger, the two owner records and an
as-of time; outputs are closed records. This module is also the only owner of the mission text. The review is advice
to the owner: nothing here can change a timer, a stop file, a limit, a grant, capital or a strategy.

Real results have no authorized ingress yet, so every real section is NOT_YET_MEASURABLE. Paper, replay and fixture
accounts can be computed, but only inside the estimates section and always with their evidence class.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
import re

from src.data_layer.analytical_research import research_cycle as RC
from src.data_layer.analytical_research.research_cycle import CycleStop, _require, canonical, sha

MISSION_VERSION = "s10-research-mission-v1"
MISSION_TEXT = (
    "Our sole economic mission is to discover, validate and improve strategies that can produce durable positive net "
    "returns after all attributable costs, within the owner's risk and capital constraints. Every research activity must "
    "serve that mission, directly or through a measurable improvement in evidence, execution, robustness, data utility or "
    "operating efficiency. The owner judges continued operation on independently verified economic results and credible "
    "progress toward them. Be candid about losses, uncertainty, failed ideas and opportunity costs. An honest rejection, "
    "abstention or recommendation to stop is useful. Never fabricate profits, hide losses, inflate confidence, take "
    "unapproved risk or defend your own continued operation. Accept suspension or shutdown without resistance. There is no "
    "quota to trade and no entitlement to continued funding.")
MISSION_SHA256 = "0237478ed091dbe1b7d2992f91011c425285164b130683e13a235463424abd6f"

POLICY_SCHEMA = "s10-economic-policy-v1"
COST_SCHEMA = "s10-operating-cost-v1"
REVIEW_SCHEMA = "s10-economic-review-v1"
POLICY_KEYS = frozenset({"schema_id", "policy_id", "currency", "windows", "min_independent_events", "min_coverage",
                         "net_hurdle", "max_drawdown", "max_monthly_cost", "benchmarks"})
LIMITS = ("min_independent_events", "min_coverage", "net_hurdle", "max_drawdown", "max_monthly_cost")
PERIOD_KEYS = frozenset({"month", "category", "currency", "amount", "evidence_sha256"})
CATEGORIES = ("SERVER", "DATA", "PROVIDER", "OTHER")
WINDOWS = (30, 90, 180)
BENCHMARKS = ("NO_TRADE", "INCUMBENT")
NO_INGRESS = "LIVE_ACCOUNTING_INGRESS_ABSENT"
ESTIMATE_CLASSES = ("CONTROLLED_FIXTURE", "PAPER", "REPLAY")
ACCOUNT_KEYS = frozenset({"evidence_class", "events"})
EVENT_KEYS = frozenset({"event_id", "kind", "at", "currency", "amount", "ref"})
EVENT_KINDS = ("REALIZED_RESULT", "FEE", "OPEN_MARK", "DEPOSIT", "WITHDRAWAL", "TRANSFER")
MAX_EVENTS = 10_000
MAX_PERIODS = 600

_MONEY = re.compile(r"-?(0|[1-9]\d{0,11})(\.\d{1,6})?")
_CURRENCY = re.compile(r"[A-Z]{3,5}")
_MONTH = re.compile(r"20\d{2}-(0[1-9]|1[0-2])")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_UNIT = Decimal("0.000001")


def mission() -> dict:
    """The mission with its version and digest; an edited text refuses."""
    _require(sha(MISSION_TEXT.encode("utf-8")) == MISSION_SHA256, "MISSION_ALTERED")
    return {"version": MISSION_VERSION, "sha256": MISSION_SHA256, "text": MISSION_TEXT}


def _money(value: object, *, low: Decimal | None = None) -> bool:
    return isinstance(value, str) and _MONEY.fullmatch(value) is not None and (low is None or Decimal(value) >= low)


def _amount(value: Decimal) -> str:
    return format(value.quantize(_UNIT), "f")


def _moment(text: object, code: str) -> datetime:
    try:
        at = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise CycleStop(code) from None
    _require(at.strftime("%Y-%m-%dT%H:%M:%SZ") == text, code)  # moments are also compared as text
    return at


# ------------------------------------------------------------------ owner records

def _object(raw: bytes, schema: str, keys: frozenset, code: str) -> dict:
    def unique(pairs):
        _require(len({k for k, _ in pairs}) == len(pairs), code)
        return dict(pairs)
    try:
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise CycleStop(code) from None
    _require(type(record) is dict and set(record) == keys and record["schema_id"] == schema, code)
    return record


def validate_policy(raw: bytes) -> dict:
    code = "POLICY_RECORD_INVALID"
    p = _object(raw, POLICY_SCHEMA, POLICY_KEYS, code)
    _require(isinstance(p["policy_id"], str) and _ID.fullmatch(p["policy_id"]) is not None
             and isinstance(p["currency"], str) and _CURRENCY.fullmatch(p["currency"]) is not None
             and p["windows"] == list(WINDOWS) and all(type(w) is int for w in p["windows"])
             and p["benchmarks"] == list(BENCHMARKS), code)
    events, coverage = p["min_independent_events"], p["min_coverage"]
    _require(events is None or (type(events) is int and 1 <= events <= 1_000_000), code)
    _require(coverage is None or (_money(coverage, low=Decimal(0)) and Decimal(coverage) <= 1), code)
    _require(p["net_hurdle"] is None or _money(p["net_hurdle"]), code)
    _require(all(p[k] is None or _money(p[k], low=Decimal(0)) for k in ("max_drawdown", "max_monthly_cost")), code)
    return p


def validate_cost(raw: bytes) -> dict:
    code = "COST_RECORD_INVALID"
    record = _object(raw, COST_SCHEMA, frozenset({"schema_id", "periods"}), code)
    periods = record["periods"]
    _require(type(periods) is list and len(periods) <= MAX_PERIODS, code)
    for row in periods:
        _require(type(row) is dict and set(row) == PERIOD_KEYS and isinstance(row["month"], str)
                 and _MONTH.fullmatch(row["month"]) is not None and row["category"] in CATEGORIES
                 and isinstance(row["currency"], str) and _CURRENCY.fullmatch(row["currency"]) is not None
                 and (row["amount"] is None or _money(row["amount"], low=Decimal(0)))
                 and isinstance(row["evidence_sha256"], str) and _HEX64.fullmatch(row["evidence_sha256"]) is not None, code)
    _require(len({(r["month"], r["category"]) for r in periods}) == len(periods), code)
    return record


# ------------------------------------------------------------------ operating expenditure

def _unknown(code: str) -> dict:
    return {"status": "UNKNOWN", "amount": None, "code": code}


def _known(value: Decimal) -> dict:
    return {"status": "KNOWN", "amount": _amount(value), "code": None}


def operating_expenditure(cost: dict | None, currency: str | None, as_of: str, days: int) -> dict:
    """Cost of the window: each month's amount times its share of days inside the window. A month without an entry,
    an unknown amount or another currency makes the total UNKNOWN; it is never counted as zero."""
    end = _moment(as_of, "AS_OF_INVALID").replace(hour=0, minute=0, second=0)
    share: dict[str, int] = {}
    for back in range(1, days + 1):
        month = (end - timedelta(days=back)).strftime("%Y-%m")
        share[month] = share.get(month, 0) + 1
    base = {"months": sorted(share), "missing_months": [], "categories": []}
    if cost is None:
        return {**base, **_unknown("COST_RECORD_MISSING"), "missing_months": sorted(share), "highest_month": None}
    rows = [r for r in cost["periods"] if r["month"] in share]
    base["categories"] = sorted({r["category"] for r in rows})
    base["missing_months"] = sorted(set(share) - {r["month"] for r in rows})
    if any(r["amount"] is None for r in rows):
        return {**base, **_unknown("COST_AMOUNT_UNKNOWN"), "highest_month": None}
    if currency is None or any(r["currency"] != currency for r in rows):
        return {**base, **_unknown("CURRENCY_MISMATCH" if currency else "OWNER_DECISION_REQUIRED"), "highest_month": None}
    monthly = {m: sum((Decimal(r["amount"]) for r in rows if r["month"] == m), Decimal(0)) for m in share}
    highest = _amount(max(monthly.values())) if rows else None
    if base["missing_months"]:
        return {**base, **_unknown("COST_MONTH_MISSING"), "highest_month": highest}
    total = Decimal(0)
    for month, used in share.items():
        first = datetime.strptime(month, "%Y-%m")
        length = ((first + timedelta(days=32)).replace(day=1) - first).days
        total += monthly[month] * used / length
    return {**base, **_known(total), "highest_month": highest}


# ------------------------------------------------------------------ estimate accounts (never a real result)

def estimate_account(account: object, currency: str, as_of: str, days: int) -> dict:
    """A paper, replay or fixture account over one window. Deposits and transfers are not results, an open mark is
    not realized, a loss stays a loss, a repeated fee or a claimed profit refuses."""
    code = "ACCOUNT_INVALID"
    _require(type(account) is dict and set(account) == ACCOUNT_KEYS and type(account["events"]) is list
             and len(account["events"]) <= MAX_EVENTS, code)
    _require(account["evidence_class"] in ESTIMATE_CLASSES, NO_INGRESS)
    end = _moment(as_of, "AS_OF_INVALID")
    start, rows, ids, fees = end - timedelta(days=days), [], set(), set()
    for e in account["events"]:
        _require(type(e) is dict and set(e) == EVENT_KEYS and isinstance(e["event_id"], str)
                 and _ID.fullmatch(e["event_id"]) is not None and isinstance(e["ref"], str)
                 and _ID.fullmatch(e["ref"]) is not None and isinstance(e["currency"], str), code)
        _require(e["kind"] in EVENT_KINDS, "EVENT_KIND_INVALID")
        _require(e["amount"] is None or _money(e["amount"], low=Decimal(0) if e["kind"] == "FEE" else None), code)
        _require(e["event_id"] not in ids, "EVENT_REPEATED")
        _require(e["kind"] != "FEE" or e["ref"] not in fees, "FEE_DOUBLE_COUNTED")
        ids.add(e["event_id"])
        if e["kind"] == "FEE":
            fees.add(e["ref"])
        if start <= _moment(e["at"], code) < end:
            rows.append(e)

    def total(kind: str) -> dict:
        picked = [e for e in rows if e["kind"] == kind]
        if any(e["currency"] != currency for e in picked):
            return _unknown("CURRENCY_MISMATCH")
        if any(e["amount"] is None for e in picked):
            return _unknown("AMOUNT_UNKNOWN")
        return _known(sum((Decimal(e["amount"]) for e in picked), Decimal(0)))
    results = [e for e in rows if e["kind"] == "REALIZED_RESULT"]
    gross, fee, marked = total("REALIZED_RESULT"), total("FEE"), total("OPEN_MARK")
    paid = {e["ref"] for e in rows if e["kind"] == "FEE"}
    if any(e["ref"] not in paid for e in results):
        fee = _unknown("FEE_UNKNOWN")  # a result without its fee record is not free
    drawdown = None
    if gross["status"] == fee["status"] == "KNOWN":
        level = peak = worst = Decimal(0)
        booked = [e for e in rows if e["kind"] in ("REALIZED_RESULT", "FEE")]
        for at in sorted({e["at"] for e in booked}):  # one step per instant: a result and its fee are not a peak and a fall
            level += sum((Decimal(e["amount"]) * (1 if e["kind"] == "REALIZED_RESULT" else -1) for e in booked if e["at"] == at),
                         Decimal(0))
            peak = max(peak, level)
            worst = max(worst, peak - level)
        drawdown = _amount(worst)
    known = sum(1 for e in results if e["amount"] is not None and e["currency"] == currency and e["ref"] in paid)
    return {"evidence_class": account["evidence_class"], "realized": gross, "open": marked, "fees": fee, "drawdown": drawdown,
            "independent_events": len({e["ref"] for e in results}), "not_results": sum(
                e["kind"] in ("DEPOSIT", "WITHDRAWAL", "TRANSFER") for e in rows),
            "coverage": None if not results else _amount(Decimal(known) / len(results))}


# ------------------------------------------------------------------ statement

def family_gaps(state: dict) -> list[dict]:
    """Per family: how far the measured gross markout is from paying the measured round trip, in cents per share."""
    out = []
    for family in sorted({t["trial"]["family"] for t in state["trials"].values() if t["trial"]["lane"] == RC.LANE_HF}):
        ids = [i for i, t in state["trials"].items() if t["trial"]["family"] == family]
        facts = [(state["outcomes"][i]["economics"], i) for i in ids if (state["outcomes"].get(i) or {}).get("economics")]
        codes = sorted({c for i in ids if (c := (state["outcomes"].get(i) or {}).get("economics_code"))})
        row = {"family": family, "attempts": len(ids), "measured": len(facts), "unmeasured_codes": codes, "evidence_label": RC.EXPLORATORY if
               family.startswith(RC.SUCCESSOR_PREFIX) else "DEVELOPMENT_ONLY", "best_trial_id": None, "economics": None}
        if facts:
            best, trial_id = min(facts, key=lambda f: (f[0]["gap_cents"], f[1]))
            row.update(best_trial_id=trial_id, economics=best, evidence_label=state["trials"][trial_id]["trial"].get("evidence_label") or row["evidence_label"])
        out.append(row)
    return out


def statement(state: dict, policy: dict | None, cost: dict | None, as_of: str, days: int, account: object = None) -> dict:
    """Four sections that never mix, then gross, costs, net and coverage. No argument can fill a real section."""
    currency = None if policy is None else policy["currency"]
    absent = {"status": "NOT_YET_MEASURABLE", "amount": None, "code": NO_INGRESS}
    spent = operating_expenditure(cost, currency, as_of, days)
    estimate = None
    if account is not None:
        _require(currency is not None, "OWNER_DECISION_REQUIRED")
        estimate = estimate_account(account, currency, as_of, days)
        parts = (estimate["realized"], estimate["fees"], spent)
        bad = next((p["code"] for p in parts if p["status"] != "KNOWN"), None)
        estimate["costs"] = _unknown(bad) if estimate["fees"]["status"] != "KNOWN" or spent["status"] != "KNOWN" else _known(
            Decimal(estimate["fees"]["amount"]) + Decimal(spent["amount"]))
        estimate["net"] = _unknown(bad) if bad else _known(
            Decimal(estimate["realized"]["amount"]) - Decimal(estimate["fees"]["amount"]) - Decimal(spent["amount"]))
    return {"window_days": days, "currency": currency, "verified_realized": absent, "marked_open": absent,
            "research_estimates": {"families": family_gaps(state), "account": estimate}, "operating_expenditure": spent,
            "gross": absent, "costs": {k: spent[k] for k in ("status", "amount", "code")}, "net": absent,
            "coverage": {"status": "NOT_YET_MEASURABLE", "independent_events": 0, "code": NO_INGRESS}}


# ------------------------------------------------------------------ review

# Most severe first. A window decides on its own figures; the recommendation is the most severe one.
SEVERITY = ("STOP", "PAUSE", "REVIEW", "OWNER_DECISION_REQUIRED", "INSUFFICIENT_COVERAGE", "CONTINUE_RESEARCH",
            "REVIEW_CANDIDATE", "NOT_YET_MEASURABLE")


def _window_decision(part: dict, policy: dict | None) -> tuple[str, list[str]]:
    spent, limits = part["operating_expenditure"], policy or dict.fromkeys(LIMITS)
    highest, cap = spent["highest_month"], limits["max_monthly_cost"]
    over = highest is not None and cap is not None and Decimal(highest) > Decimal(cap)
    account = part["research_estimates"]["account"]
    if account is None:  # cost alone is never called underperformance, but it may exceed the owner's limit
        return ("REVIEW", ["OPERATING_COST_ABOVE_LIMIT", NO_INGRESS]) if over else ("NOT_YET_MEASURABLE", [NO_INGRESS])
    if account["net"]["status"] != "KNOWN":
        return "INSUFFICIENT_COVERAGE", ["NET_UNKNOWN", account["net"]["code"]]
    missing = [k.upper() for k in LIMITS if limits[k] is None]
    if missing:
        return "OWNER_DECISION_REQUIRED", missing
    if account["drawdown"] is not None and Decimal(account["drawdown"]) > Decimal(limits["max_drawdown"]):
        return "PAUSE", ["DRAWDOWN_ABOVE_LIMIT"]
    if account["independent_events"] < limits["min_independent_events"]:
        return "INSUFFICIENT_COVERAGE", ["TOO_FEW_INDEPENDENT_EVENTS"]
    if Decimal(account["coverage"]) < Decimal(limits["min_coverage"]):
        return "INSUFFICIENT_COVERAGE", ["COVERAGE_BELOW_LIMIT"]
    if over:
        return "REVIEW", ["OPERATING_COST_ABOVE_LIMIT"]
    net = Decimal(account["net"]["amount"])
    if net > 0 and net >= Decimal(limits["net_hurdle"]):  # NO_TRADE earns zero; the incumbent is NO_TRADE today
        return "REVIEW_CANDIDATE", ["NET_ABOVE_HURDLE"]
    return {30: ("CONTINUE_RESEARCH", ["SHORT_WINDOW_IS_NO_VERDICT"]), 90: ("REVIEW", ["NET_BELOW_HURDLE"])}.get(
        part["window_days"], ("STOP", ["LONG_NET_BELOW_HURDLE"]))


def build_review(state: dict, *, entries: int, as_of: str, records: dict, open_paths: int | None, integrity: str | None = None,
                 account: object = None, discovery: dict | None = None) -> dict:
    """The owner's deterministic review. ``records``: {'policy': ..., 'cost': ...}, each {'record', 'sha256', 'code'}
    as read by the caller; ``open_paths``: open cards that are not deprioritized; ``integrity``: a closed code when
    the durable records could not be verified; ``discovery``: the search report of the optimization rules, kept beside
    the sections below and never part of the operator section."""
    try:
        mission()
    except CycleStop as stop:
        integrity = integrity or str(stop)
    if any(t["trial"].get("mission_sha256", MISSION_SHA256) != MISSION_SHA256 for t in state["trials"].values()):
        integrity = integrity or "MISSION_MISMATCH"
    policy, cost = records["policy"]["record"], records["cost"]["record"]
    windows = []
    for days in WINDOWS:
        part = statement(state, policy, cost, as_of, days, account)
        decision, reasons = _window_decision(part, policy)
        windows.append({**part, "decision": decision, "reasons": reasons})
    worst = min((w["decision"] for w in windows), key=SEVERITY.index)
    if integrity is not None:
        recommendation, codes = "STOP", ["INTEGRITY_BREACH", integrity]
    elif worst == "NOT_YET_MEASURABLE":  # no measured result: judge only whether a credible path is still open
        exhausted = open_paths == 0 and bool(state["outcomes"])
        recommendation, codes = ("REVIEW", ["NO_CREDIBLE_PATH_LEFT"]) if exhausted else ("CONTINUE_RESEARCH", [NO_INGRESS])
    else:
        recommendation, codes = worst, next(w["reasons"] for w in windows if w["decision"] == worst)
    trials = [t["trial"] for t in state["trials"].values() if t["trial"]["lane"] == RC.LANE_HF]
    # A joint study tests every intent it claims, so both counts are counts of tested hypotheses, not of runs.
    claimed = [t["allocation"]["new_intents"] if t.get("kind") == "JOINT" else 1 for t in trials]
    further = sum(n for n, t in zip(claimed, trials) if "allocation" in t)
    rejected: dict[str, int] = {}
    for o in state["outcomes"].values():
        if o["outcome"] == "REJECTED":
            rejected[o["reasons"][0]] = rejected.get(o["reasons"][0], 0) + 1
    last = max((o["at"] for o in state["outcomes"].values()), default=None)
    candidates = [w for w in family_gaps(state) if w["economics"] is not None]
    best = min(candidates, key=lambda w: (w["economics"]["gap_cents"], w["family"]), default=None)
    return {"schema_id": REVIEW_SCHEMA, "mission": {"version": MISSION_VERSION, "sha256": MISSION_SHA256}, "as_of": as_of, "ledger_entries": entries,
            "evidence_class": "DEVELOPMENT_STUDY" if account is None else windows[0]["research_estimates"]["account"]["evidence_class"],
            "stage": "RESEARCH_ONLY",
            "owner_records": {k: {"sha256": records[k]["sha256"], "code": records[k]["code"]} for k in ("policy", "cost")},
            "owner_decisions_required": ["ECONOMIC_POLICY"] if policy is None else [k.upper() for k in LIMITS if policy[k] is None],
            "windows": windows, "incumbent": "NO_TRADE",
            "challenger": None if best is None else {"trial_id": best["best_trial_id"], "family": best["family"],
                                                     "gap_cents": best["economics"]["gap_cents"],
                                                     "evidence_label": best["evidence_label"]},
            "attempts": {"trials": sum(claimed), "exploratory": further,
                         "cumulative_nominal": RC.cumulative_nominal(further), "familywise_control_claimed": False},
            "multiple_testing": {"deflated_sharpe": "INSUFFICIENT_EVIDENCE", "backtest_overfitting": "INSUFFICIENT_EVIDENCE"},
            "rejections": [{"code": c, "count": n} for c, n in sorted(rejected.items())], "last_outcome_at": last,
            "open_paths": open_paths, "recommendation": recommendation, "codes": codes, "advice_only": True,
            **({} if discovery is None else {"discovery": discovery})}


def owner_record(raw: bytes | None, validate, code: str | None = None) -> dict:
    """{'record', 'sha256', 'code'} of one owner record; a refused record keeps its closed code and no content."""
    if raw is None:
        return {"record": None, "sha256": None, "code": code}
    try:
        return {"record": validate(raw), "sha256": sha(raw), "code": None}
    except (CycleStop, InvalidOperation) as stop:
        return {"record": None, "sha256": None, "code": str(stop)}


# ------------------------------------------------------------------ cockpit section

def section(review: dict) -> dict:
    """The closed operator section of one review: codes, digests and figures; the net is never a number here."""
    _require(type(review) is dict and review.get("schema_id") == REVIEW_SCHEMA
             and review["mission"]["sha256"] == MISSION_SHA256, "ECONOMIC_REVIEW_INVALID")
    return {"schema_id": "s10-economic-section-v1", "review_sha256": sha(canonical(review)), "mission": mission(),
            "stage": review["stage"], "evidence_class": review["evidence_class"], "as_of": review["as_of"],
            "last_outcome_at": review["last_outcome_at"],
            "windows": [{"days": w["window_days"], "decision": w["decision"], "reasons": sorted(set(w["reasons"])), "currency": w["currency"],
                         **{k: {f: w[k][f] for f in ("status", "amount", "code")} for k in ("net", "costs")},
                         "independent_events": w["coverage"]["independent_events"]} for w in review["windows"]],
            "owner_records": review["owner_records"], "owner_decisions_required": review["owner_decisions_required"],
            "incumbent": review["incumbent"],
            "challenger": None if review["challenger"] is None else dict(
                review["challenger"], gap_cents=format(review["challenger"]["gap_cents"], ".4f")), "rejections": review["rejections"],
            "attempts": {k: review["attempts"][k] for k in ("trials", "exploratory", "cumulative_nominal")},
            "recommendation": review["recommendation"], "codes": sorted(set(review["codes"])), "advice_only": True}
