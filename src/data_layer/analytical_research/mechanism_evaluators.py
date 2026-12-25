"""Evaluators of two mechanisms beside displayed imbalance (S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01).

* ``LINKED_COMPLEMENT_CONTRACTS``: buy every leg of an event whose legs are exhaustive when all of them together cost less
  than the payout, and take what the books really give a moment later, including legs that fill only in part.
* ``PUBLIC_WALLET_FLOW_DECAY``: copy the public buys of a cohort that was formed before the period, after they are public
  and after a delay, and sell after a fixed time; a buy of the same outcome without the event is the control.

Pure: no file, clock, process or network. One admitted observation document goes in, hourly net sums per closed point come
out. Every figure is USDC per intended share after displayed depth, dated fees and one cent for every share traded. Prices
are never filled in: an unknown fee, a missing book or a late record is counted under its own name. A result is at most a
lead for fresh data.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from decimal import Decimal, InvalidOperation
import re

from src.data_layer.analytical_research import research_optimization as RO
from src.data_layer.analytical_research.research_optimization import _require, canonical, sha
from src.execution_feasibility import evaluator as EV

OBSERVATIONS_SCHEMA = "s10-mechanism-observations-v1"
PROTOCOL_SCHEMA = "s10-mechanism-protocol-v1"
REPORT_SCHEMA = "s10-mechanism-report-v1"
LINKED, WALLET = "LINKED_COMPLEMENT_CONTRACTS", "PUBLIC_WALLET_FLOW_DECAY"
HOUR_MS, GRID_MS, FRESH_MS, COOLDOWN_MS = 3_600_000, 60_000, 5_000, 600_000
CENT = Decimal("0.01")
# Closed and counted: every point is tried by every study, so the bound of one point is 0.05 divided by their number.
POINTS = {LINKED: tuple({"edge": e, "shares": s, "latency_ms": d} for e in ("0.01", "0.03") for s in (20, 100) for d in (1_000, 5_000)),
          WALLET: tuple({"latency_ms": d, "horizon_ms": h, "shares": 100} for d in (5_000, 30_000) for h in (60_000, 300_000, 3_600_000))}
SOURCES = {LINKED: "linked_leg_books", WALLET: "wallet_flow_books"}  # the source id an owner pilot has to admit
COMMON = {"schema_id", "mechanism", "source_id", "rights", "capture", "period_hours", "fees", "books"}
EXTRA = {LINKED: {"families"}, WALLET: {"cohort", "activity"}}
BASES = ("COMPLEMENT_TOKENS", "OFFICIAL_RULE_TEXT")  # why at least one leg must pay; prices are never the reason
_HEX = re.compile(r"[0-9a-f]{64}")


def points_sha256(mechanism: str) -> str:
    return sha(canonical(list(POINTS[mechanism])))


def point_id(mechanism: str, point: dict) -> str:
    return sha(canonical([mechanism, point]))


def _ms(value: object) -> bool:
    return type(value) is int and 0 < value < 1 << 53


def _digest(value: object) -> bool:
    return type(value) is str and _HEX.fullmatch(value) is not None


def _levels(value: object, best_low: bool) -> tuple:
    """((price, shares), ...) best first, strictly ordered, inside (0, 1)."""
    try:
        _require(type(value) is list and all(type(r) is list and len(r) == 2 and all(type(x) is str for x in r) for r in value), "BOOK_INVALID")
        rows = tuple((Decimal(p), Decimal(s)) for p, s in value)
        _require(all(p.is_finite() and s.is_finite() and 0 < p < 1 and s > 0 for p, s in rows), "BOOK_INVALID")
    except InvalidOperation:
        raise RO.CycleStop("BOOK_INVALID") from None
    prices = [p for p, _ in rows]
    _require(prices == sorted(set(prices), reverse=not best_low), "BOOK_INVALID")
    return rows


def _books(rows: object, first: int, last: int) -> dict[str, tuple[list, list]]:
    """leg -> (receive times, books). An exact repeat of a capture counts once, a different book at the same time refuses."""
    _require(type(rows) is list and len(rows) > 0, "BOOK_INVALID")
    found: dict[tuple, tuple] = {}
    for row in rows:
        _require(type(row) is dict and set(row) == {"leg", "event_ms", "received_ms", "asks", "bids"} and type(row["leg"]) is str and row["leg"] != ""
                 and _ms(row["event_ms"]) and _ms(row["received_ms"]), "BOOK_INVALID")
        _require(row["event_ms"] <= row["received_ms"], "OBSERVATION_FROM_THE_FUTURE")
        _require(first <= row["received_ms"] < last, "OBSERVATION_OUTSIDE_PERIOD")
        asks, bids = _levels(row["asks"], True), _levels(row["bids"], False)
        _require(not asks or not bids or bids[0][0] < asks[0][0], "BOOK_INVALID")
        key, value = (row["leg"], row["received_ms"]), (row["event_ms"], asks, bids)
        _require(found.setdefault(key, value) == value, "OBSERVATION_CONFLICT")
    out: dict[str, tuple[list, list]] = {}
    for (leg, at), value in sorted(found.items()):
        times, books = out.setdefault(leg, ([], []))
        times.append(at)
        books.append(value)
    return out


def _fees(value: object, first: int, last: int) -> dict[str, dict | None]:
    """leg -> its dated fee record, or None while it is unknown. No default rate exists."""
    _require(type(value) is dict, "FEES_INVALID")
    for leg, fee in value.items():
        _require(type(leg) is str and (fee is None or type(fee) is dict and set(fee) == {"rate", "exponent", "from_ms", "to_ms", "evidence_sha256"}), "FEES_INVALID")
        if fee is not None:
            _require(type(fee["rate"]) is str and re.fullmatch(r"0(\.[0-9]{1,6})?", fee["rate"]) is not None and type(fee["exponent"]) is int
                     and 0 <= fee["exponent"] <= 4 and _ms(fee["from_ms"]) and _ms(fee["to_ms"]) and _digest(fee["evidence_sha256"]), "FEES_INVALID")
    return {leg: fee if fee is not None and fee["from_ms"] <= first and last <= fee["to_ms"] else None for leg, fee in value.items()}


def check_observations(value: object) -> dict:
    """The closed document of one admitted source, parsed; anything unresolved, backfilled or outside its period refuses."""
    _require(type(value) is dict and value.get("schema_id") == OBSERVATIONS_SCHEMA and type(value.get("mechanism")) is str and value["mechanism"] in POINTS
             and set(value) == COMMON | EXTRA[value["mechanism"]] and value["source_id"] == SOURCES[value["mechanism"]], "OBSERVATIONS_INVALID")
    rights = value["rights"]
    _require(type(rights) is dict and set(rights) == {"status", "evidence_sha256"}, "OBSERVATIONS_INVALID")
    _require(rights["status"] == "RESOLVED" and _digest(rights["evidence_sha256"]), "RIGHTS_UNRESOLVED")
    _require(value["capture"] == "CONTEMPORANEOUS", "BACKFILLED_OBSERVATIONS")
    period = value["period_hours"]
    _require(type(period) is list and len(period) == 2 and all(_ms(h) for h in period) and period[0] < period[1], "OBSERVATIONS_INVALID")
    first, last = period[0] * HOUR_MS, period[1] * HOUR_MS
    out = {"mechanism": value["mechanism"], "period_hours": period, "books": _books(value["books"], first, last), "fees": _fees(value["fees"], first, last)}
    if value["mechanism"] == LINKED:
        rows = value["families"]
        _require(type(rows) is list and len(rows) > 0, "FAMILIES_INVALID")
        for f in rows:
            _require(type(f) is dict and set(f) == {"family_id", "legs", "exhaustive_basis", "rule_sha256"} and type(f["family_id"]) is str
                     and type(f["legs"]) is list and 2 <= len(f["legs"]) <= 32 and all(type(leg) is str for leg in f["legs"]) and len(set(f["legs"])) == len(f["legs"])
                     and (f["exhaustive_basis"] is None or f["exhaustive_basis"] in BASES) and _digest(f["rule_sha256"]), "FAMILIES_INVALID")
            _require(f["exhaustive_basis"] != BASES[0] or len(f["legs"]) == 2, "FAMILIES_INVALID")
        legs = [leg for f in rows for leg in f["legs"]]
        _require(len({f["family_id"] for f in rows}) == len(rows) and len(set(legs)) == len(legs), "FAMILIES_INVALID")  # a leg in two events is one bet twice
        return {**out, "families": sorted(rows, key=lambda f: f["family_id"])}
    cohort = value["cohort"]
    _require(type(cohort) is dict and set(cohort) == {"formed_ms", "rule_sha256", "wallets"} and _ms(cohort["formed_ms"]) and _digest(cohort["rule_sha256"])
             and type(cohort["wallets"]) is list and all(type(w) is str and w for w in cohort["wallets"]) and len(set(cohort["wallets"])) == len(cohort["wallets"]) > 0, "COHORT_INVALID")
    _require(cohort["formed_ms"] <= first, "COHORT_FORMED_WITH_LATER_EVIDENCE")
    return {**out, "wallets": set(cohort["wallets"]), "activity": _activity(value["activity"], first, last)}


def _activity(rows: object, first: int, last: int) -> list[dict]:
    _require(type(rows) is list, "ACTIVITY_INVALID")
    found: dict[str, dict] = {}
    for a in rows:
        _require(type(a) is dict and set(a) == {"activity_id", "wallet", "leg", "kind", "shares", "event_ms", "public_ms", "reconciled"}
                 and all(type(a[k]) is str and a[k] for k in ("activity_id", "wallet", "leg")) and a["kind"] in ("BUY", "SELL", "TRANSFER_IN", "TRANSFER_OUT", "REWARD")
                 and type(a["shares"]) is str and re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,6})?", a["shares"]) is not None and _ms(a["event_ms"]) and (a["public_ms"] is None or _ms(a["public_ms"]))
                 and type(a["reconciled"]) is bool, "ACTIVITY_INVALID")
        _require(a["public_ms"] is None or a["event_ms"] <= a["public_ms"], "OBSERVATION_FROM_THE_FUTURE")
        _require(first <= a["event_ms"] < last, "OBSERVATION_OUTSIDE_PERIOD")
        _require(found.setdefault(a["activity_id"], a) == a, "OBSERVATION_CONFLICT")
    return sorted(found.values(), key=lambda a: (a["event_ms"], a["activity_id"]))


# ------------------------------------------------------------------ displayed books

def _known(books: dict, leg: str, at: int) -> tuple | None:
    """The newest book that had been received at ``at`` and is still fresh; nothing later is ever seen."""
    times, rows = books.get(leg, ((), ()))
    i = bisect_right(times, at) - 1
    return rows[i] if i >= 0 and at - times[i] <= FRESH_MS else None


def _next(books: dict, leg: str, at: int) -> tuple[int, tuple] | None:
    """The first book received from ``at`` on, within the freshness limit: the one an order sent then would meet."""
    times, rows = books.get(leg, ((), ()))
    i = bisect_left(times, at)
    return (times[i], rows[i]) if i < len(times) and times[i] - at <= FRESH_MS else None


def _take(levels: tuple, shares: Decimal, limit: Decimal | None = None) -> list[tuple[Decimal, Decimal]]:
    """Displayed fills up to ``shares``, never beyond a buy limit."""
    out, left = [], shares
    for price, size in levels:
        if left <= 0 or limit is not None and price > limit:
            break
        out.append((price, min(left, size)))
        left -= out[-1][1]
    return out


def _shares(fills: list) -> Decimal:
    return sum((s for _, s in fills), Decimal(0))


def _value(fills: list) -> Decimal:
    return sum((p * s for p, s in fills), Decimal(0))


def _fee(fills: list, fee: dict) -> Decimal:
    return EV._taker_fee(fills, Decimal(fee["rate"]), fee["exponent"])  # the native venue formula


class _Tally:
    """Counts by name and hourly sums of one point."""

    def __init__(self, names: tuple) -> None:
        self.counts, self.hours = dict.fromkeys(names, 0), {}

    def add(self, at: int, net: Decimal, reference: Decimal) -> None:
        row = self.hours.setdefault(at // HOUR_MS, [0, Decimal(0), Decimal(0)])
        row[0], row[1], row[2] = row[0] + 1, row[1] + net, row[2] + reference
        self.counts["priced"] += 1

    def rows(self) -> list[list]:
        return [[h, n, format(a, "f"), format(b, "f")] for h, (n, a, b) in sorted(self.hours.items())]


LINKED_COUNTS = ("not_exhaustive", "fee_unknown", "leg_missing", "no_depth", "abstained", "repeated", "unpriced", "partial", "priced")
WALLET_COUNTS = ("not_a_buy", "outside_cohort", "not_reconciled", "latency_unverified", "imported_inventory", "fee_unknown", "repeated", "unpriced", "no_depth", "no_control", "priced")
SIGNALS = {LINKED: ("unpriced", "priced"), WALLET: ("fee_unknown", "unpriced", "no_depth", "no_control", "priced")}  # what a priced sample has to be most of


def _linked(obs: dict, point: dict) -> _Tally:
    """Reference column: what the prices promised when the signal appeared, so the cost of the delay stays visible."""
    tally, edge, shares = _Tally(LINKED_COUNTS), Decimal(point["edge"]), Decimal(point["shares"])
    books, fees, last = obs["books"], obs["fees"], obs["period_hours"][1] * HOUR_MS
    for family in obs["families"]:
        legs = family["legs"]
        if family["exhaustive_basis"] is None:
            tally.counts["not_exhaustive"] += 1
            continue
        if any(fees.get(leg) is None for leg in legs):
            tally.counts["fee_unknown"] += 1
            continue
        quiet = 0
        for at in range(obs["period_hours"][0] * HOUR_MS, last, GRID_MS):
            seen = [_known(books, leg, at) for leg in legs]
            if None in seen:
                tally.counts["leg_missing"] += 1
                continue
            fills = [_take(b[1], shares) for b in seen]
            if any(_shares(f) < shares for f in fills):
                tally.counts["no_depth"] += 1
                continue
            promised = shares - sum(_value(f) + _fee(f, fees[leg]) + CENT * _shares(f) for f, leg in zip(fills, legs))
            if promised <= edge * shares:
                tally.counts["abstained"] += 1
                continue
            if at < quiet:
                tally.counts["repeated"] += 1
                continue
            quiet = at + COOLDOWN_MS
            met = [_next(books, leg, at + point["latency_ms"]) for leg in legs]
            if None in met:
                tally.counts["unpriced"] += 1
                continue
            bought = [_take(b[1], shares, f[-1][0]) for (_, b), f in zip(met, fills)]
            whole = min(_shares(f) for f in bought)
            tally.counts["partial"] += whole < shares
            net = whole  # only a complete set pays one; every surplus leg is sold into the displayed bids at once
            for (_, book), got, leg in zip(met, bought, legs):
                sold = _take(book[2], _shares(got) - whole)
                net += _value(sold) - _value(got) - _fee(got, fees[leg]) - _fee(sold, fees[leg]) - CENT * (_shares(got) + _shares(sold))
            tally.add(at, net / shares, promised / shares)
    return tally


def _round_trip(obs: dict, leg: str, at: int, point: dict) -> Decimal | str:
    """Buy at the first book from ``at`` on, sell at the first one after the holding time; net per share, or why not."""
    entry = _next(obs["books"], leg, at)
    out = None if entry is None else _next(obs["books"], leg, entry[0] + point["horizon_ms"])
    if out is None:
        return "unpriced"
    shares, fee = Decimal(point["shares"]), obs["fees"][leg]
    bought, sold = _take(entry[1][1], shares), _take(out[1][2], shares)
    if _shares(bought) < shares or _shares(sold) < shares:
        return "no_depth"
    return (_value(sold) - _value(bought) - _fee(bought, fee) - _fee(sold, fee) - 2 * CENT * shares) / shares


def _wallet(obs: dict, point: dict) -> _Tally:
    """Reference column: the same trade without the event, one holding time earlier, on the same outcome."""
    tally, held, open_until, imported = _Tally(WALLET_COUNTS), {}, {}, set()
    for a in obs["activity"]:
        if a["wallet"] not in obs["wallets"]:
            tally.counts["outside_cohort"] += 1
            continue
        key, shares = (a["wallet"], a["leg"]), Decimal(a["shares"])
        held[key] = held.get(key, Decimal(0)) + (shares if a["kind"] == "BUY" else -shares if a["kind"] in ("SELL", "TRANSFER_OUT") else 0)
        if a["kind"] in ("TRANSFER_IN", "REWARD") or held[key] < 0:  # it holds what nobody saw it buy, so its trades show no skill
            imported.add(a["wallet"])
        if a["kind"] != "BUY":
            tally.counts["not_a_buy"] += 1
        elif a["wallet"] in imported:
            tally.counts["imported_inventory"] += 1
        elif not a["reconciled"]:
            tally.counts["not_reconciled"] += 1
        elif a["public_ms"] is None:
            tally.counts["latency_unverified"] += 1
        elif obs["fees"].get(a["leg"]) is None:
            tally.counts["fee_unknown"] += 1
        else:
            at = a["public_ms"] + point["latency_ms"]
            if at < open_until.get(a["leg"], 0):  # several wallets in one outcome are one opportunity
                tally.counts["repeated"] += 1
                continue
            open_until[a["leg"]] = at + point["horizon_ms"]
            net = _round_trip(obs, a["leg"], at, point)
            control = _round_trip(obs, a["leg"], a["event_ms"] - point["horizon_ms"] - 2 * FRESH_MS, point)
            if type(net) is str:
                tally.counts[net] += 1
            elif type(control) is str:
                tally.counts["no_control"] += 1
            else:
                tally.add(at, net, control)
    return tally


def study(observations: object, *, trial_id: str, protocol_sha256: str, observations_sha256: str) -> dict:
    """The report of one study: every closed point over one admitted document, raw hourly sums and counts only."""
    obs = check_observations(observations)
    run = _linked if obs["mechanism"] == LINKED else _wallet
    rows = []
    for point in POINTS[obs["mechanism"]]:
        tally = run(obs, point)
        rows.append({"point_id": point_id(obs["mechanism"], point), "counts": tally.counts, "hours": tally.rows()})
    return {"schema_id": REPORT_SCHEMA, "command": "mechanism-study", "trial_id": trial_id, "protocol_sha256": protocol_sha256,
            "observations_sha256": observations_sha256, "mechanism": obs["mechanism"], "period_hours": obs["period_hours"], "points": rows}


# ------------------------------------------------------------------ result of one report

DECISIONS = ("LEAD_FOR_FRESH_DATA", "REJECTED", "UNKNOWN")
ALPHA = 0.05


def _drawdown(values: list[float]) -> float:
    total = peak = worst = 0.0
    for v in values:
        total += v
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return worst


def _judge(mechanism: str, row: dict, seed: int, studied_before: bool) -> dict:
    """One decision with its first reason. ``probability`` is the share of block resamples above zero: a forecast that a
    later source shows a positive net, to be scored when one arrives."""
    hours, counts = [(h, n, float(a), float(b)) for h, n, a, b in row["hours"]], row["counts"]
    out = {"point_id": row["point_id"], "decision": "UNKNOWN", "code": None, "priced": counts["priced"], "net_cents": None, "reference_cents": None,
           "lower_cents": None, "drawdown_cents": None, "probability": None}
    signals = sum(counts[k] for k in SIGNALS[mechanism])
    if studied_before:
        return {**out, "code": "PERIOD_ALREADY_STUDIED"}
    if counts["priced"] < RO.MIN_PRICED:
        return {**out, "code": "FEE_UNKNOWN" if counts["fee_unknown"] else "PRICED_BELOW_100"}
    n = counts["priced"]
    net = sum(h[2] for h in hours) / n
    reference = sum(h[3] for h in hours) / n
    out.update(net_cents=round(100 * net, 6), reference_cents=round(100 * reference, 6), drawdown_cents=round(100 * _drawdown([h[2] for h in hours]), 6))
    if 2 * n <= signals:
        return {**out, "code": "PRICED_MINORITY"}
    draws = RO.block_draws([h[:3] for h in hours], seed)
    if draws is None:
        return {**out, "code": "TOO_FEW_BLOCKS"}
    alpha = ALPHA / len(POINTS[mechanism])
    lower = RO.lower_bound(draws, alpha)
    out.update(lower_cents=round(100 * lower, 6), probability=round((sum(d > 0 for d in draws) + 0.5) / (len(draws) + 1), 6))
    if net <= 0:
        return {**out, "decision": "REJECTED", "code": "NOT_ABOVE_NO_TRADE"}
    if mechanism == WALLET and net <= reference:
        return {**out, "decision": "REJECTED", "code": "NOT_ABOVE_CONTROL"}
    if mechanism == WALLET and RO.lower_bound(RO.block_draws([(h, c, a - b) for h, c, a, b in hours], seed), alpha) <= 0:
        return {**out, "code": "CONTROL_BOUND_NOT_ABOVE_ZERO"}
    if lower <= 0:
        return {**out, "code": "LOWER_BOUND_NOT_ABOVE_ZERO"}  # better than nothing on average, but not shown
    if out["drawdown_cents"] > 100 * net * n:
        return {**out, "decision": "REJECTED", "code": "ADVERSE_DRAWDOWN"}
    return {**out, "decision": "LEAD_FOR_FRESH_DATA", "code": None}


def check_report(report: object, trial_id: str, mechanism: str) -> dict:
    """Closed fields and arithmetic form of one report; its figures are recomputed from the hourly sums by ``result``."""
    code = "RECEIPT_INVALID"
    _require(type(report) is dict and set(report) == {"schema_id", "command", "trial_id", "protocol_sha256", "observations_sha256", "mechanism", "period_hours", "points"}
             and report["schema_id"] == REPORT_SCHEMA and report["command"] == "mechanism-study" and report["trial_id"] == trial_id and report["mechanism"] == mechanism
             and _digest(report["protocol_sha256"]) and _digest(report["observations_sha256"]), code)
    period, names = report["period_hours"], set(LINKED_COUNTS if mechanism == LINKED else WALLET_COUNTS)
    _require(type(period) is list and len(period) == 2 and all(_ms(h) for h in period) and period[0] < period[1] and type(report["points"]) is list, code)
    _require([r.get("point_id") if type(r) is dict else None for r in report["points"]] == [point_id(mechanism, p) for p in POINTS[mechanism]], code)
    for r in report["points"]:
        _require(set(r) == {"point_id", "counts", "hours"} and type(r["counts"]) is dict and set(r["counts"]) == names
                 and all(type(v) is int and v >= 0 for v in r["counts"].values()) and type(r["hours"]) is list, code)
        last = -1
        for h in r["hours"]:
            _require(type(h) is list and len(h) == 4 and type(h[0]) is int and last < h[0] and period[0] <= h[0] <= period[1] + 1 and type(h[1]) is int and h[1] > 0
                     and all(type(x) is str and re.fullmatch(r"-?[0-9]{1,9}(\.[0-9]{1,40})?", x) is not None for x in h[2:]), code)
            last = h[0]
        _require(sum(h[1] for h in r["hours"]) == r["counts"]["priced"], code)
    return report


def result(report: dict, trial_id: str, mechanism: str, after_hour: int, receipt_sha256: str) -> dict:
    """The recorded result of one study. ``after_hour``: where the last study of this mechanism ended; hours before it were
    read already and can neither mature an earlier decision nor open a lead."""
    check_report(report, trial_id, mechanism)
    seed = int(receipt_sha256[:16], 16)
    before = report["period_hours"][0] < after_hour
    return {"mechanism": mechanism, "period_hours": report["period_hours"], "points": [_judge(mechanism, r, seed, before) for r in report["points"]]}


RESULT_POINT_KEYS = {"point_id", "decision", "code", "priced", "net_cents", "reference_cents", "lower_cents", "drawdown_cents", "probability"}


def check_result(value: object, mechanism: str) -> dict:
    """Closed form of a recorded result; ``verify`` recomputes its figures from the stored receipt."""
    _require(type(value) is dict and set(value) == {"mechanism", "period_hours", "points"} and value["mechanism"] == mechanism and type(value["period_hours"]) is list
             and len(value["period_hours"]) == 2 and all(_ms(h) for h in value["period_hours"]) and type(value["points"]) is list
             and [p.get("point_id") if type(p) is dict else None for p in value["points"]] == [point_id(mechanism, p) for p in POINTS[mechanism]]
             and all(set(p) == RESULT_POINT_KEYS and p["decision"] in DECISIONS and (p["code"] is None) == (p["decision"] == DECISIONS[0]) for p in value["points"]), "RECEIPT_INVALID")
    return value


def outcome(found: dict) -> tuple[str, list[str]]:
    """One closed outcome; even a lead stays INCONCLUSIVE until a separate test on untouched data."""
    decisions = {p["decision"] for p in found["points"]}
    if "LEAD_FOR_FRESH_DATA" in decisions:
        return "INCONCLUSIVE", ["LEAD_FOR_FRESH_DATA"]
    if decisions == {"REJECTED"}:
        return "REJECTED", ["NO_POINT_ABOVE_ITS_BASELINE"]
    codes = sorted({p["code"] for p in found["points"] if p["decision"] == "UNKNOWN"})
    return ("NOT_TESTABLE" if all(p["net_cents"] is None for p in found["points"]) else "INCONCLUSIVE"), codes
