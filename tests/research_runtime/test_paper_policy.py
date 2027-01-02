"""The fixed guard, the finite bootstrap and the exact fee of the paper policy: pure rules, exact decimals, closed reasons."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from src.data_layer.analytical_research.oracle3_upstream_bridge import load_upstream
from src.data_layer.analytical_research.research_optimization import CycleStop
from src.paper_trading.models import PaperTradingError
from src.research_runtime import paper_policy as PP

NS = 1_000_000_000
DAY = 86_400 * NS


@pytest.mark.parametrize("model, market, found", [
    ("0.30", "0.03", ("GAP", "ODDS", "TAIL")),  # the recorded extreme idea
    ("0.65", "0.50", ("GAP",)), ("0.6499", "0.50", ()),  # 0.15 itself triggers
    ("0.09", "0.06", ()), ("0.045", "0.015", ("ODDS",)), ("0.0449", "0.015", ()), ("0.17", "0.06", ("ODDS",)), ("0.0899", "0.03", ("ODDS", "TAIL")),
    ("0.10", "0.05", ("TAIL",)), ("0.0999", "0.05", ()), ("0.90", "0.95", ("TAIL",)),
    ("0.02", "0.049", ()), ("0.019", "0.055", ("ODDS",)),  # the inverse ratio counts as well
    ("1", "0.90", ("ODDS",)), ("0", "0.10", ("ODDS",)), ("0.50", "0.50", ()),
])
def test_the_guard_names_every_trigger(model, market, found):
    assert PP.disagreement(D(model), D(market)) == found


def test_the_guard_is_the_same_for_yes_and_no():
    for a in range(0, 101, 3):
        for b in range(1, 100, 2):
            p, m = D(a) / 100, D(b) / 100
            assert PP.disagreement(p, m) == PP.disagreement(1 - p, 1 - m), (p, m)


@pytest.mark.parametrize("market", ["0", "1", "-0.1", "1.1"])
def test_a_market_without_two_open_sides_has_no_benchmark(market):
    with pytest.raises(CycleStop, match="MARKET_BENCHMARK_INVALID"):
        PP.disagreement(D("0.5"), D(market))


@pytest.mark.parametrize("bid, ask, found", [
    ("0.40", "0.44", D("0.42")), ("0.40", "0.50", D("0.45")), ("0.40", "0.51", None),  # wider than ten cents is no benchmark
    (None, "0.44", None), ("0.40", None, None), ("0.44", "0.40", None), ("0.44", "0.44", None), ("0", "0.05", None), ("0.95", "1", None),
])
def test_the_benchmark_is_the_midpoint_of_a_tight_two_sided_book(bid, ask, found):
    assert PP.benchmark(None if bid is None else D(bid), None if ask is None else D(ask)) == found


@pytest.mark.parametrize("change, reason", [
    ({}, None), ({"second": None}, "SECOND_FORECAST_MISSING"), ({"second": "0.31"}, "FORECASTS_TOO_FAR_APART"), ({"second": "0.30"}, None),
    ({"first": "0.15", "second": "0.06"}, "SIDES_DIFFER"), ({"first": "0.15", "second": "0.10", "market": "0.10"}, "SIDES_DIFFER"), ({"primary": 0}, "NO_PRIMARY_EVIDENCE"), ({"fresh": False}, "PRIMARY_EVIDENCE_OLD"),
])
def test_a_review_passes_only_with_a_second_blind_forecast_near_the_first(change, reason):
    case = {"first": "0.20", "second": "0.22", "market": "0.10", "primary": 1, "fresh": True, **change}
    said = PP.review(D(case["first"]), None if case["second"] is None else D(case["second"]), D(case["market"]), case["primary"], case["fresh"])
    assert said["reason"] == reason and (said["value"] is None) == (reason is not None)


def test_an_extreme_gap_needs_a_second_primary_source():
    assert PP.review(D("0.30"), D("0.28"), D("0.03"), 1, True)["reason"] == "NO_CORROBORATING_EVIDENCE"
    assert PP.review(D("0.30"), D("0.28"), D("0.03"), 2, True) == {"reason": None, "value": D("0.28")}


def test_a_review_takes_the_value_that_favours_the_chosen_side_less():
    assert PP.review(D("0.60"), D("0.55"), D("0.40"), 1, True)["value"] == D("0.55")
    assert PP.review(D("0.40"), D("0.45"), D("0.60"), 1, True)["value"] == D("0.45")  # No is worth 0.55, not 0.60


def test_shrinkage_moves_towards_the_market_and_never_past_it():
    assert PP.adjusted(D("0.60"), D("0.40"), D("0.25")) == D("0.55")
    assert 1 - PP.adjusted(D("0.60"), D("0.40"), D("0.25")) == PP.adjusted(D("0.40"), D("0.60"), D("0.25"))


BOOT = {"max_fills": 5, "min_events": 3, "max_attempts": 10, "days": 14, "entry_percent": "0.25", "aggregate_percent": "1", "daily_loss_percent": "0.5", "drawdown_percent": "1"}


def state(**change):
    return {"started_ns": DAY, "ends_ns": 15 * DAY, "attempts": 0, "fills": [], "pending": [], "closed": None, **change}


def fills(*events, day=1):
    return [{"event": e, "day": day + i} for i, e in enumerate(events)]


@pytest.mark.parametrize("change, event, at, loss, down, reason", [
    ({}, "e1", 2, "0", "0", None),
    ({"closed": "FILLS_USED"}, "e1", 2, "0", "0", "BOOTSTRAP_EXHAUSTED"),
    ({"attempts": 10}, "e1", 2, "0", "0", "BOOTSTRAP_EXHAUSTED"), ({"attempts": 9}, "e1", 2, "0", "0", None),
    ({"fills": fills("a", "b", "c", "d", "e")}, "f", 9, "0", "0", "BOOTSTRAP_EXHAUSTED"),
    ({}, "e1", 15, "0", "0", "BOOTSTRAP_EXHAUSTED"),  # started on day 1, so day 15 is the end of 14 days
    ({}, "e1", 2, "0", "100.01", "BOOTSTRAP_EXHAUSTED"), ({}, "e1", 2, "0", "100", None),
    ({"fills": fills("e1")}, "e1", 5, "0", "0", "COLD_START_WAIT"), ({"pending": fills("e1")}, "e1", 5, "0", "0", "COLD_START_WAIT"),
    ({"fills": fills("a", day=2)}, "e1", 2, "0", "0", "COLD_START_WAIT"), ({"pending": fills("a", day=2)}, "e1", 2, "0", "0", "COLD_START_WAIT"),
    ({}, "e1", 2, "50", "0", "COLD_START_WAIT"), ({}, "e1", 2, "49.99", "0", None),
])
def test_the_bootstrap_is_finite_and_one_time(change, event, at, loss, down, reason):
    found = PP.bootstrap_refusal(state(**change), BOOT, D(10_000), event, at * DAY, D(loss), D(down))
    assert (found and found[0]) == reason


def test_pending_attempts_hold_their_places():
    full = state(fills=fills("a", "b", "c"), pending=fills("d", "e", day=8))
    assert PP.bootstrap_refusal(full, BOOT, D(10_000), "f", 12 * DAY, D(0), D(0)) == ("COLD_START_WAIT", "PLACES_RESERVED")


@pytest.mark.parametrize("ask, least, worst, most, room, found", [
    ("0.50", "5", "1.07", "50", "100", D(10)), ("0.33", "5", "1.07", "50", "100", D(16)),  # 15 shares would be 4.95
    ("0.05", "5", "1", "50", "500", None),  # 100 shares are needed and the record allows 50
    ("0.20", "5", "1", "50", "100", D(25)), ("0.20", "5", "1.01", "50", "100", None),  # what one share may cost at worst counts into the cap, not its quote
    ("0.50", "5", "1", "50", "10", D(10)), ("0.50", "5", "1", "50", "9.99", None), ("0.50", None, "1", "50", "100", None), ("0.50", "0", "1", "50", "100", None),
])
def test_the_bootstrap_takes_the_smallest_order_the_venue_accepts(ask, least, worst, most, room, found):
    assert PP.bootstrap_quantity(D(ask), None if least is None else D(least), D(worst), D(most), D(25), D(room)) == found


@pytest.mark.parametrize("quantity, price, rate, found", [
    ("100", "0.50", "0.05", "1.25000"), ("100", "0.50", "0", "0"), ("1", "0.01", "0.01", "0.00010"), ("7", "0.333", "0.04", "0.06219"),
])
def test_the_exact_fee_is_the_documented_formula(quantity, price, rate, found):
    assert PP.exact_fee(D(quantity), D(price), D(rate)) == D(found)


@pytest.mark.parametrize("price", ["0", "1"])
def test_a_price_at_either_end_has_no_fee_and_no_fill(price):
    with pytest.raises(PaperTradingError, match="FEE_INVALID"):
        PP.exact_fee(D("5"), D(price), D("0.05"))


def test_the_exact_fee_agrees_with_the_native_schedule_and_is_never_below_the_page():
    for rate in ("0.01", "0.04", "0.05", "0.07"):
        for cents in range(1, 100):
            for quantity in ("1", "5", "37", "50", "1000"):
                native = load_upstream()[0].PolymarketSchedule.from_gamma_market({"feeSchedule": {"rate": float(rate), "exponent": 1, "takerOnly": True}}).fee(D(cents) / 100, D(quantity))
                assert PP.exact_fee(D(quantity), D(cents) / 100, D(rate)) == native


# ------------------------------------------------------------------ the ranking and what may be learned


def test_the_ranking_weighs_a_narrow_range_against_the_edge():
    narrow = PP.score(D("0.10"), D("0.02"), D("0.50"))
    assert narrow == D("0.50") * D("0.90") + D("0.50") * D("0.10")
    assert PP.score(D("0.10"), D("0.90"), D("0.50")) == PP.score(D("0.10"), D("0.20"), D("0.50"))  # an implausible edge earns nothing more
    assert PP.score(D("0.10"), D("-1"), D("0.50")) == D("0.45")


def policy(**change):
    return {"schema_id": PP.POLICY_SCHEMA, "bootstrap": dict(BOOT), "knobs": {k: v[0] for k, v in PP.KNOBS.items()}, "adaptation": "BOUNDED", "size_multiplier_signed": False, **change}


def test_the_proposed_policy_is_valid():
    assert PP.check_policy(policy()) == policy()


@pytest.mark.parametrize("change", [
    {"schema_id": "other"}, {"adaptation": "FREE"}, {"adaptation": True}, {"size_multiplier_signed": 1}, {"more": 1},
    *({"bootstrap": {**BOOT, **wide}} for wide in ({"max_fills": 6}, {"max_fills": True}, {"min_events": 2}, {"max_attempts": 11}, {"days": 15}, {"entry_percent": "0.26"}, {"entry_percent": "0"},
                                                  {"aggregate_percent": "1.1"}, {"daily_loss_percent": "0.6"}, {"drawdown_percent": "2"}, {"drawdown_percent": "NaN"}, {"entry_percent": 0.25}, {"max_fills": 2})),
    *({"knobs": {**{k: v[0] for k, v in PP.KNOBS.items()}, **k}} for k in ({"min_edge": "0.024"}, {"min_edge": "0.0301"}, {"shrinkage": "0.55"}, {"holding_hours": "73"}, {"holding_hours": "80"},
                                                                          {"size_multiplier": "1.25"}, {"other": "1"}, {"min_edge": 0.03})),
])
def test_the_owner_may_tighten_the_policy_and_nothing_widens_it(change):
    with pytest.raises(CycleStop, match="POLICY_INVALID"):
        PP.check_policy(policy(**change))


def test_only_a_policy_of_version_2_lets_the_market_weigh_more_than_half():
    wide = lambda value, schema=PP.POLICY_SCHEMA_V2: policy(schema_id=schema, knobs={**policy()["knobs"], "shrinkage": value})  # noqa: E731
    assert PP.check_policy(wide("0.80")) and PP.check_policy(wide("0.55"))
    for value in (wide("0.85"), wide("0.57"), wide("0.55", PP.POLICY_SCHEMA), policy(schema_id=PP.POLICY_SCHEMA_V2, knobs={**policy()["knobs"], "min_edge": "0.055"})):
        with pytest.raises(CycleStop, match="POLICY_INVALID"):
            PP.check_policy(value)
    half = {**policy()["knobs"], "shrinkage": "0.50"}
    assert PP.challenger_refusal(policy(), half, "shrinkage", "0.55") == "OUTSIDE_THE_RANGE" and PP.challenger_refusal(wide("0.50"), half, "shrinkage", "0.55") is None


def test_a_tighter_bootstrap_and_a_signed_size_are_valid():
    PP.check_policy(policy(bootstrap={**BOOT, "max_fills": 3, "max_attempts": 4, "days": 1, "entry_percent": "0.1"}))
    PP.check_policy(policy(size_multiplier_signed=True, knobs={**policy()["knobs"], "size_multiplier": "1.25"}))


@pytest.mark.parametrize("knob, value, reason", [
    ("min_edge", "0.035", None), ("min_edge", "0.025", None), ("min_edge", "0.030", "KNOB_UNCHANGED"), ("min_edge", "0.040", "STEP_TOO_WIDE"), ("min_edge", "0.020", "OUTSIDE_THE_RANGE"),
    ("shrinkage", "0.30", None), ("shrinkage", "0.31", "NOT_ON_THE_GRID"), ("size_multiplier", "1.25", "KNOB_NOT_SIGNED"),
    ("exploration_percent", "15", "NO_MATCHED_SAMPLE"), ("holding_hours", "60", "NO_MATCHED_SAMPLE"), ("ranking_weight", "0.55", "NO_MATCHED_SAMPLE"), ("max_session_drawdown", "9", "NOT_A_KNOB"), ("min_edge", "1e-2", "VALUE_INVALID"),
])
def test_a_challenger_moves_one_knob_one_step_inside_its_range(knob, value, reason):
    assert PP.challenger_refusal(policy(), policy()["knobs"], knob, value) == reason


def test_nothing_is_tried_while_the_owner_keeps_the_adaptation_off():
    assert PP.challenger_refusal(policy(adaptation="OFF"), policy()["knobs"], "min_edge", "0.035") == "ADAPTATION_OFF"


def test_the_lower_bound_resamples_whole_events():
    steady = {f"e{i}": [0.02, 0.02] for i in range(20)}
    assert PP.lower_bound(steady, "seed-1234") == pytest.approx(0.02)
    one_event = {"big": [1.0] * 50, **{f"e{i}": [-0.01] for i in range(19)}}
    assert PP.lower_bound(one_event, "seed-1234") < 0  # fifty results of one event are one piece of evidence
    assert PP.lower_bound(one_event, "seed-1234") == PP.lower_bound(dict(reversed(one_event.items())), "seed-1234")


GOOD = {"forecasts": 50, "closed": 30, "clusters": 20, "held_out_clusters": 20, "held_out_closed": 10, "violations": 0, "lower_bound": 0.001, "worse_topics": 0, "brier_change": 0.005, "net_change": 0.0,
        "drawdown_now": 10.0, "drawdown_new": 11.0, "started_ns": DAY, "last_promotion_ns": DAY, "new_outcomes": 10}


@pytest.mark.parametrize("change, reason", [
    ({}, None), ({"violations": 1}, "INVARIANT_VIOLATED"), ({"forecasts": 49}, "TOO_FEW_FORECASTS"), ({"closed": 29}, "TOO_FEW_CLOSED_POSITIONS"), ({"clusters": 19}, "TOO_FEW_EVENTS"),
    ({"held_out_clusters": 19}, "HELD_OUT_TOO_SMALL"), ({"held_out_closed": 9}, "HELD_OUT_TOO_SMALL"), ({"started_ns": DAY + 1}, "OBSERVED_TOO_SHORT"), ({"last_promotion_ns": DAY + 1}, "PROMOTED_TOO_RECENTLY"),
    ({"new_outcomes": 9}, "TOO_FEW_NEW_OUTCOMES"), ({"lower_bound": 0.0}, "NOT_BETTER"), ({"lower_bound": float("nan")}, "NOT_BETTER"), ({"brier_change": 0.0051}, "CALIBRATION_WORSE"),
    ({"net_change": -0.0001}, "NET_WORSE"), ({"drawdown_new": 11.01}, "DRAWDOWN_WORSE"), ({"last_promotion_ns": None}, None),
])
def test_a_promotion_meets_every_floor(change, reason):
    assert PP.promotion_refusal({**GOOD, **change}, 8 * DAY) == reason


@pytest.mark.parametrize("change, reason", [
    ({}, None), ({"violations": 1}, "INVARIANT_VIOLATED"), ({"telemetry": False}, "TELEMETRY_MISSING"), ({"record_ok": False}, "RECORD_INVALID"),
    ({"outcomes": 9, "upper_bound": -1.0}, None), ({"upper_bound": -0.0001}, "WORSE_THAN_BEFORE"), ({"upper_bound": 0.0}, None),
])
def test_a_promoted_value_goes_back_by_itself(change, reason):
    assert PP.rollback_reason({"violations": 0, "telemetry": True, "record_ok": True, "outcomes": 10, "upper_bound": 0.5, **change}) == reason


# ------------------------------------------------------------------ what one judged and ended market says about a knob


def case(n, won, *, mapped="0.60", market="0.50", side="YES", price="0.51", programme="STANDARD", fits=True, event=None, topic="t") -> dict:
    return dict(event=event or f"e{n}", market_id=f"m{n}", topic=topic, at_ns=n, programme=programme, mapped=mapped, market=market, side=side, price=price, fee_rate="0", fits=fits, won=won)


NOW = {k: v[0] for k, v in PP.KNOBS.items()}


def test_the_result_of_a_case_follows_from_the_values_in_use():
    # 0.75 * 0.60 + 0.25 * 0.50 = 0.575: an edge of 0.065 over 0.51, held to the end of the market.
    assert PP.outcome(case(1, True), NOW) == pytest.approx((0.49, 0.425 ** 2))
    assert PP.outcome(case(1, False), NOW)[0] == pytest.approx(-0.51)
    assert PP.outcome(case(1, True, fits=False), NOW)[0] == 0 and PP.outcome(case(1, True, price="0.55"), NOW)[0] == 0  # an edge of 0.025 is below 0.030
    assert PP.outcome(case(1, True, price="0.55", programme="EXPLORE"), NOW)[0] == pytest.approx(0.45)  # and above the 0.020 of an uncertain one
    assert PP.outcome(case(1, False, mapped="0.40", side="NO"), NOW)[0] == pytest.approx(0.49)
    assert PP.outcome(case(1, True), {**NOW, "size_multiplier": "1.50"})[0] == pytest.approx(0.735) and PP.outcome(case(1, True, programme="EXPLORE"), {**NOW, "size_multiplier": "1.50"})[0] == pytest.approx(0.49)
    assert PP.outcome(dict(case(1, True), fee_rate="0.05"), NOW)[0] == pytest.approx(0.49 - 0.05 * 0.51 * 0.49)


def test_two_values_are_compared_over_the_same_cases():
    lost = [case(n, False, price="0.54") for n in range(10)]  # an edge of 0.035: bought at 0.030 and not at 0.040
    seen = PP.compare(lost, NOW, "min_edge", "0.040")
    assert seen["net_change"] == pytest.approx(5.4) and seen["brier_change"] == 0 and seen["drawdown_now"] == pytest.approx(5.4) and seen["drawdown_new"] == 0 and seen["worse_topics"] == 0
    assert set(seen["by_event"]) == {f"e{n}" for n in range(10)} and seen["by_event"]["e1"] == [pytest.approx(0.54)]
    mixed = [*lost, *(case(20 + n, True, price="0.54", topic="other") for n in range(5))]
    assert PP.compare(mixed, NOW, "min_edge", "0.040")["worse_topics"] == 1


def test_one_challenger_is_named_from_the_past_alone():
    bad = [case(n, False, price="0.542") for n in range(20)]
    assert PP.proposal(bad, policy(), NOW) == ("min_edge", "0.035") and PP.proposal(bad[:19], policy(), NOW) is None  # twenty events first
    assert PP.proposal([dict(c, won=c["at_ns"] % 2 == 0, price="0.40") for c in bad], policy(adaptation="OFF"), NOW) is None
    assert PP.proposal([case(n, True, fits=False) for n in range(20)], policy(), NOW) is None  # nothing was bought under any value, so nothing is better


def test_a_topic_that_gets_worse_stops_a_promotion():
    assert PP.promotion_refusal({**GOOD, "worse_topics": 1}, 8 * DAY) == "TOPIC_WORSE"
