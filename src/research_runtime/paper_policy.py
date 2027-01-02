"""The paper policy: a fixed guard against a model that stands far from the market, shrinkage towards the market, one finite bootstrap
of uncertain entries, and the ranking of ideas. Pure functions over exact decimals; nothing here reads a file, a clock or a network.

The guard, the fees, the bootstrap and every risk limit are fixed. What may be learned is only the closed table ``KNOBS``."""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
import random
import re

from src.data_layer.analytical_research.research_optimization import _require, canonical, sha
from src.paper_trading.accounting import exact_fee  # noqa: F401  # the one fee function, named here for its users

GAP, ODDS, ODDS_GAP = Decimal("0.15"), Decimal(3), Decimal("0.03")
TAIL, TAIL_GAP, EXTREME = Decimal("0.05"), Decimal("0.05"), Decimal("0.25")
NEAR, WIDEST_BOOK = Decimal("0.10"), Decimal("0.10")  # the venue itself shows no midpoint of a book that is wider than ten cents
DAY_NS = 86_400 * 1_000_000_000
# Simultaneous entries, and markets in play beside them: first what a record of version 1 or 2 and a plan up to version 4 allow, then the newer ones.
OLD_ENTRIES, OLD_IN_PLAY, MAX_ENTRIES, MAX_IN_PLAY = 8, 8, 16, 24


# ------------------------------------------------------------------ the market as a benchmark


def benchmark(bid: Decimal | None, ask: Decimal | None) -> Decimal | None:
    """The midpoint of a tight book with two open sides, else None: then the market says nothing that a forecast can be held against."""
    if bid is None or ask is None or not 0 < bid < ask < 1 or ask - bid > WIDEST_BOOK:
        return None
    return (bid + ask) / 2


def disagreement(model: Decimal, market: Decimal) -> tuple[str, ...]:
    """Every reason why this forecast needs an independent review. The same for Yes and for No, and without a division."""
    _require(0 < market < 1 and 0 <= model <= 1, "MARKET_BENCHMARK_INVALID")
    gap, ours, theirs = abs(model - market), model * (1 - market), market * (1 - model)
    return tuple(name for name, hit in (
        ("GAP", gap >= GAP), ("ODDS", gap >= ODDS_GAP and (ours >= ODDS * theirs or theirs >= ODDS * ours)),
        ("TAIL", gap >= TAIL_GAP and not TAIL < market < 1 - TAIL)) if hit)


def review(first: Decimal, second: Decimal | None, market: Decimal, primary: int, fresh: bool) -> dict:
    """What a second blind forecast makes of a disagreement. ``primary``: distinct primary sources that both batches rest on. The value
    is the one of the two that favours the chosen side less, so a review can never make an idea look better."""
    if second is None:
        reason = "SECOND_FORECAST_MISSING"
    elif primary < 1:
        reason = "NO_PRIMARY_EVIDENCE"
    elif not fresh:
        reason = "PRIMARY_EVIDENCE_OLD"
    elif (first - market) * (second - market) <= 0:
        reason = "SIDES_DIFFER"
    elif abs(first - second) > NEAR:
        reason = "FORECASTS_TOO_FAR_APART"
    elif max(abs(first - market), abs(second - market)) >= EXTREME and primary < 2:
        reason = "NO_CORROBORATING_EVIDENCE"
    else:
        return {"reason": None, "value": min(first, second) if first > market else max(first, second)}
    return {"reason": reason, "value": None}


def adjusted(model: Decimal, market: Decimal, weight: Decimal) -> Decimal:
    """The forecast moved towards the market by a fixed share. The raw forecast is kept beside it."""
    return (1 - weight) * model + weight * market


# ------------------------------------------------------------------ the finite bootstrap

BOOTSTRAP_CLOSED, BOOTSTRAP_WAITS = "BOOTSTRAP_EXHAUSTED", "COLD_START_WAIT"


def bootstrap_refusal(state: dict, limits: dict, start_equity: Decimal, event: str, now_ns: int, lost_today: Decimal, drawdown: Decimal) -> tuple[str, str] | None:
    """(reason, detail) or None. ``state`` holds the whole campaign, so neither a restart, a new day nor a new record gives anything
    back. An attempt that waits holds its place; one that ended without a fill gives the place back but stays counted."""
    fills, taken, day = state["fills"], [*state["fills"], *state["pending"]], now_ns // DAY_NS
    for hit, detail in ((state["closed"] is not None, state["closed"]), (len(fills) >= limits["max_fills"], "FILLS_USED"), (state["attempts"] >= limits["max_attempts"], "ATTEMPTS_USED"),
                        (now_ns >= state["ends_ns"], "TIME_OVER"), (drawdown > start_equity * Decimal(limits["drawdown_percent"]) / 100, "DRAWDOWN")):
        if hit:
            return BOOTSTRAP_CLOSED, detail
    for hit, detail in ((any(t["event"] == event for t in taken), "EVENT_USED"), (any(t["day"] == day for t in taken), "DAY_USED"), (len(taken) >= limits["max_fills"], "PLACES_RESERVED"),
                        (lost_today >= start_equity * Decimal(limits["daily_loss_percent"]) / 100, "DAILY_LOSS")):
        if hit:
            return BOOTSTRAP_WAITS, detail
    return None


def bootstrap_quantity(ask: Decimal, least_notional: Decimal | None, worst: Decimal, most_shares: Decimal, cap: Decimal, room: Decimal) -> Decimal | None:
    """The smallest whole number of shares that the venue takes, or None when it could cost more than a limit allows. ``worst``: what one
    share may cost with its fee, because the price can move before the fill. Nothing is rounded over a cap."""
    if least_notional is None or least_notional <= 0:
        return None
    quantity = (least_notional / ask).to_integral_value(ROUND_CEILING)
    return quantity if quantity <= most_shares and quantity * worst <= min(cap, room) else None


# ------------------------------------------------------------------ the ranking of ideas

EDGE_SCALE = Decimal("0.20")


def score(width: Decimal, edge: Decimal, weight: Decimal) -> Decimal:
    """The quality of a forecast (a narrow defended range) against its edge after cost, each between 0 and 1. An edge above the scale
    earns nothing more: it is more often a mistake than a gift."""
    return weight * (1 - min(max(width, Decimal(0)), Decimal(1))) + (1 - weight) * min(max(edge, Decimal(0)), EDGE_SCALE) / EDGE_SCALE


# ------------------------------------------------------------------ fee and size of one order from public numbers
# The hunter pilot keeps its own copy, because its bytes are pinned by its gate; a test holds both to the same answers.

SHARE_QUANTUM = Decimal("0.01")
USD_QUANTUM = Decimal("0.00001")


def fee_max(shares: Decimal, price: Decimal, rate: Decimal, exponent: int) -> Decimal:
    """``q x r x (p(1-p))^e`` rounded UP to 0.00001 (native ``_taker_fee`` form)."""
    with localcontext() as context:
        context.prec = 64
        factor = (price * (1 - price)) ** exponent if exponent else Decimal(1)
        return (shares * rate * factor).quantize(USD_QUANTUM, rounding=ROUND_CEILING)


def size_order(*, ask, depth, rate, exponent, cap, floor, gamma_min, book_min, seconds_delay) -> tuple[Decimal, Decimal]:
    """Largest 0.01-share q with q*ask + fee_max(q) <= cap at the fresh best ask; else a closed abstain."""
    _require(0 < ask < 1, "PILOT_VENUE_INVALID")
    hi = int((cap / ask / SHARE_QUANTUM).to_integral_value(rounding=ROUND_FLOOR))
    lo = 0
    while lo < hi:
        mid = (lo + hi + 1) // 2
        q = SHARE_QUANTUM * mid
        if q * ask + fee_max(q, ask, rate, exponent) <= cap:
            lo = mid
        else:
            hi = mid - 1
    q = SHARE_QUANTUM * lo
    fee = fee_max(q, ask, rate, exponent)
    _require(lo > 0 and q * ask + fee >= floor and q * ask >= gamma_min and q >= book_min, "MINIMUM_UNSATISFIABLE_WITHIN_FEE_INCLUSIVE_CAP")
    _require(depth >= q, "DEPTH_BELOW_SIZE")
    _require(seconds_delay == 0, "SECONDS_DELAY_UNSUPPORTED")
    return q, fee


# ------------------------------------------------------------------ the signed policy and its closed table of knobs

POLICY_SCHEMA, POLICY_SCHEMA_V2 = "s10-paper-policy-v1", "s10-paper-policy-v2"  # version 2 differs only in SHRINKAGE_V2, and only an owner signs it
OFF, BOUNDED = ADAPTATION = ("OFF", "BOUNDED")
# name -> (first value, lowest, highest, one step). Nothing outside this table can ever be learned.
KNOBS = {"min_edge": ("0.030", "0.025", "0.050", "0.005"), "exploration_min_edge": ("0.020", "0.020", "0.035", "0.005"), "exploration_percent": ("10", "5", "20", "5"),
         "shrinkage": ("0.25", "0.15", "0.50", "0.05"), "holding_hours": ("72", "24", "72", "12"), "ranking_weight": ("0.50", "0.35", "0.65", "0.05"),
         "size_multiplier": ("1.00", "0.50", "1.50", "0.25")}
SHRINKAGE_V2 = ("0.25", "0.15", "0.80", "0.05")
UNMATCHED = ("exploration_percent", "holding_hours", "ranking_weight")  # one judged market shows nothing about these, so no paired comparison exists yet
_BOOT_WHOLE = {"max_fills": (3, 5), "min_events": (3, 5), "max_attempts": (3, 10), "days": (1, 14)}
_BOOT_PERCENT = {"entry_percent": "0.25", "aggregate_percent": "1", "daily_loss_percent": "0.5", "drawdown_percent": "1"}


def _amount(value: object) -> Decimal | None:
    return Decimal(value) if type(value) is str and re.fullmatch(r"\d{1,6}(\.\d{1,6})?", value, re.A) else None


def _place(knob: str, value: Decimal, second: bool = False) -> str | None:
    first, low, high, step = map(Decimal, SHRINKAGE_V2 if second and knob == "shrinkage" else KNOBS[knob])
    return "OUTSIDE_THE_RANGE" if not low <= value <= high else "NOT_ON_THE_GRID" if (value - first) % step else None


def knob_ok(knob: str, value: object, second: bool = False) -> bool:
    """``second``: under a policy of version 2."""
    return (found := _amount(value)) is not None and _place(knob, found, second) is None


def bootstrap_ok(value: object) -> bool:
    """The limits of the bootstrap as proposed, or tighter."""
    return type(value) is dict and set(value) == {*_BOOT_WHOLE, *_BOOT_PERCENT} and all(type(value[k]) is int and low <= value[k] <= high for k, (low, high) in _BOOT_WHOLE.items()) \
        and value["min_events"] <= value["max_fills"] <= value["max_attempts"] and all((x := _amount(value[k])) is not None and 0 < x <= Decimal(most) for k, most in _BOOT_PERCENT.items())


def check_policy(value: object) -> dict:
    """The policy section of a signed record. The owner may tighten the bootstrap and choose inside the table; nothing here can widen it."""
    _require(type(value) is dict and set(value) == {"schema_id", "bootstrap", "knobs", "adaptation", "size_multiplier_signed"} and value["schema_id"] in (POLICY_SCHEMA, POLICY_SCHEMA_V2)
             and type(value["adaptation"]) is str and value["adaptation"] in ADAPTATION and type(value["size_multiplier_signed"]) is bool and bootstrap_ok(value["bootstrap"])
             and type(value["knobs"]) is dict and set(value["knobs"]) == set(KNOBS) and all(knob_ok(k, v, value["schema_id"] == POLICY_SCHEMA_V2) for k, v in value["knobs"].items())
             and (value["size_multiplier_signed"] or Decimal(value["knobs"]["size_multiplier"]) == 1), "POLICY_INVALID")
    return value


def challenger_refusal(policy: dict, now: dict, knob: str, value: str) -> str | None:
    """Why this one change may not be tried against the values in use, or None."""
    if policy["adaptation"] != BOUNDED:
        return "ADAPTATION_OFF"
    if knob not in KNOBS:
        return "NOT_A_KNOB"
    if knob in UNMATCHED:
        return "NO_MATCHED_SAMPLE"
    if knob == "size_multiplier" and not policy["size_multiplier_signed"]:
        return "KNOB_NOT_SIGNED"
    found = _amount(value)
    if found is None:
        return "VALUE_INVALID"
    if (reason := _place(knob, found, policy["schema_id"] == POLICY_SCHEMA_V2)) is not None:
        return reason
    step = abs(found - Decimal(now[knob]))
    return "KNOB_UNCHANGED" if step == 0 else "STEP_TOO_WIDE" if step > Decimal(KNOBS[knob][3]) else None


# ------------------------------------------------------------------ promotion and rollback

DRAWS, ONE_SIDED = 2000, 0.10
FLOORS = {"forecasts": (50, "TOO_FEW_FORECASTS"), "closed": (30, "TOO_FEW_CLOSED_POSITIONS"), "clusters": (20, "TOO_FEW_EVENTS"),
          "held_out_clusters": (20, "HELD_OUT_TOO_SMALL"), "held_out_closed": (10, "HELD_OUT_TOO_SMALL")}
WAIT_NS, NEW_OUTCOMES, BRIER_MARGIN, DRAWDOWN_MARGIN = 7 * DAY_NS, 10, 0.005, 1.10


def lower_bound(by_event: dict[str, list[float]], seed: str) -> float:
    """The one-sided 90 % lower bound of the mean paired difference. Whole events are drawn, so many results of one event stay one piece
    of evidence; the draws follow from the seed and the data alone."""
    groups = [by_event[k] for k in sorted(by_event)]
    _require(bool(groups) and all(groups), "NO_PAIRED_RESULT")
    draw, means = random.Random(int(sha(canonical([seed, {k: [repr(float(x)) for x in v] for k, v in sorted(by_event.items())}])), 16)), []
    sums, sizes = [sum(g) for g in groups], [len(g) for g in groups]
    for _ in range(DRAWS):
        picked = [draw.randrange(len(groups)) for _ in groups]
        means.append(sum(sums[i] for i in picked) / sum(sizes[i] for i in picked))
    return sorted(means)[int(DRAWS * ONE_SIDED)]


WAITS = {reason for _, reason in FLOORS.values()} | {"OBSERVED_TOO_SHORT", "PROMOTED_TOO_RECENTLY", "TOO_FEW_NEW_OUTCOMES"}  # not yet a verdict; every other reason ends the trial
TOPIC_CASES = 5


def outcome(case: dict, knobs: dict) -> tuple[float, float]:
    """(net result, squared error) of one judged and ended market under these values. A bought share is held to the end of the market,
    which is simpler than the real exits; both sides of a comparison are simplified in the same way."""
    fair, price, rate = adjusted(Decimal(case["mapped"]), Decimal(case["market"]), Decimal(knobs["shrinkage"])), Decimal(case["price"] or 0), Decimal(case["fee_rate"])
    error, cost, standard = float((fair - int(case["won"])) ** 2), price + rate * price * (1 - price), case["programme"] == "STANDARD"
    edge = (fair if case["side"] == "YES" else 1 - fair) - cost
    if not case["fits"] or edge < Decimal(knobs["min_edge" if standard else "exploration_min_edge"]):
        return 0.0, error
    return float((int(case["won"] is (case["side"] == "YES")) - cost) * (Decimal(knobs["size_multiplier"]) if standard else 1)), error


ENOUGH_EVIDENCE, MODEL_PART = 10.0, 0.25


def evidence(events: list[tuple[float, float, bool | None]]) -> float:
    """How strongly events speak against the market price and for the forecasts; each is (forecast, market price, won), one for each event.
    Each event multiplies the value by how much likelier its result was under the price moved a quarter of the way to the forecast. If the
    price is right, every factor is one on average, so the value reaches ``ENOUGH_EVIDENCE`` in at most one of ten such series however
    often somebody looks (Ville's inequality). That holds only while neither the choice nor the order of the events depends on their
    results, which the caller sees to. ``None``: due and without a result; the smaller factor stands, so the value is never too high."""
    total = 1.0
    for p, m, won in events:
        m = min(max(m, 0.01), 0.99)
        moved = m + MODEL_PART * (min(max(p, 0.01), 0.99) - m)
        yes, no = moved / m, (1 - moved) / (1 - m)
        total *= min(yes, no) if won is None else yes if won else no
    return total


def _drawdown(results: list[float]) -> float:
    top = total = worst = 0.0
    for r in results:
        total += r
        top = max(top, total)
        worst = max(worst, top - total)
    return worst


def compare(cases: list[dict], now: dict, knob: str, value: str) -> dict:
    """The same cases under the values in use and under one changed value; what counts is the difference."""
    old, new = ([outcome(c, knobs) for c in cases] for knobs in (now, {**now, knob: value}))
    by_event: dict[str, list[float]] = {}
    topics: dict[str, list[float]] = {}
    for c, a, b in zip(cases, old, new):
        by_event.setdefault(c["event"], []).append(b[0] - a[0])
        topics.setdefault(c["topic"], []).append(b[0] - a[0])
    return {"by_event": by_event, "net_change": sum(b[0] - a[0] for a, b in zip(old, new)), "brier_change": sum(b[1] - a[1] for a, b in zip(old, new)) / max(len(cases), 1),
            "drawdown_now": _drawdown([a[0] for a in old]), "drawdown_new": _drawdown([b[0] for b in new]),
            "worse_topics": sum(len(v) >= TOPIC_CASES and sum(v) < 0 for v in topics.values())}


def proposal(cases: list[dict], policy: dict, now: dict) -> tuple[str, str] | None:
    """The one change that would have done best on the past, as the next thing to test on markets that nobody has seen yet. Past cases
    only name it; they never promote it."""
    if len({c["event"] for c in cases}) < FLOORS["clusters"][0]:
        return None
    found = []
    for knob in sorted(KNOBS):
        for step in (-Decimal(KNOBS[knob][3]), Decimal(KNOBS[knob][3])):
            value = format(Decimal(now[knob]) + step, "f")
            if challenger_refusal(policy, now, knob, value) is None:
                found.append((round(compare(cases, now, knob, value)["net_change"], 9), knob, value))
    best = max(found, key=lambda f: f[0], default=None)
    return best[1:] if best is not None and best[0] > 0 else None


def promotion_refusal(seen: dict, now_ns: int) -> str | None:
    """Why the challenger does not become the value in use, or None. A tie keeps the old value."""
    if seen["violations"]:
        return "INVARIANT_VIOLATED"
    for name, (least, reason) in FLOORS.items():
        if seen[name] < least:
            return reason
    if now_ns < seen["started_ns"] + WAIT_NS:
        return "OBSERVED_TOO_SHORT"
    if seen["last_promotion_ns"] is not None and now_ns < seen["last_promotion_ns"] + WAIT_NS:
        return "PROMOTED_TOO_RECENTLY"
    if seen["new_outcomes"] < NEW_OUTCOMES:
        return "TOO_FEW_NEW_OUTCOMES"
    if not seen["lower_bound"] > 0:
        return "NOT_BETTER"
    if not seen["brier_change"] <= BRIER_MARGIN:
        return "CALIBRATION_WORSE"
    if not seen["net_change"] >= 0:
        return "NET_WORSE"
    if seen["worse_topics"]:
        return "TOPIC_WORSE"
    return None if seen["drawdown_new"] <= seen["drawdown_now"] * DRAWDOWN_MARGIN else "DRAWDOWN_WORSE"


def rollback_reason(seen: dict) -> str | None:
    """Why the value in use goes back to the one before it, or None. It needs no permission and no waiting time."""
    if not seen["record_ok"]:
        return "RECORD_INVALID"
    if seen["violations"]:
        return "INVARIANT_VIOLATED"
    if not seen["telemetry"]:
        return "TELEMETRY_MISSING"
    return "WORSE_THAN_BEFORE" if seen["outcomes"] >= NEW_OUTCOMES and seen["upper_bound"] < 0 else None
