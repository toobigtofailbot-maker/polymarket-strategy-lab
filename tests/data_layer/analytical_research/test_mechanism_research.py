"""S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 R002-R004: mechanism evaluators, the registered comparison and matured feedback.

Every price here is a controlled fixture. It proves the rules, never an edge."""
from __future__ import annotations

import copy
import json

import pytest

from src.data_layer.analytical_research import mechanism_evaluators as ME
from src.data_layer.analytical_research import prospective_protocol as PP
from src.data_layer.analytical_research import research_cycle as RC
from src.data_layer.analytical_research import research_feedback as FB
from src.data_layer.analytical_research import research_optimization as RO

D, H0 = "a" * 64, 500_000
FEE = {"rate": "0.02", "exponent": 1, "from_ms": 1, "to_ms": 1 << 50, "evidence_sha256": D}


def book(leg, at, ask, size="500", bid=None):
    return {"leg": leg, "event_ms": at - 5, "received_ms": at, "asks": [[ask, size]], "bids": [[bid or f"{float(ask) - 0.01:.2f}", size]]}


def linked(price=lambda i: "0.44", hours=126, size="500", first=H0):
    """Two legs, one signal minute each hour, the other minutes without a fresh book."""
    books = [book(leg, (first + h) * ME.HOUR_MS + at, price(h), size) for h in range(hours) for leg in ("a", "b") for at in (0, 1_000, 5_000)]
    return {"schema_id": ME.OBSERVATIONS_SCHEMA, "mechanism": ME.LINKED, "source_id": ME.SOURCES[ME.LINKED], "rights": {"status": "RESOLVED", "evidence_sha256": D},
            "capture": "CONTEMPORANEOUS", "period_hours": [first, first + hours], "fees": {"a": FEE, "b": FEE}, "books": books,
            "families": [{"family_id": "f", "legs": ["a", "b"], "exhaustive_basis": "COMPLEMENT_TOKENS", "rule_sha256": D}]}


def wallet(gain="0.60", hours=126, **changes):
    books, activity = [], []
    for h in range(hours):
        at = (H0 + h) * ME.HOUR_MS + 600_000
        activity.append({"activity_id": f"t{h}", "wallet": "w", "leg": "a", "kind": "BUY", "shares": "10", "event_ms": at, "public_ms": at + 2_000, "reconciled": True, **changes})
        for d, hold in ((d, hold) for d in (5_000, 30_000) for hold in (60_000, 300_000)):
            before = at - hold - 10_000
            entry = at + 2_000 + d
            books += [book("a", before, "0.50"), book("a", before + hold, "0.50"), book("a", entry, "0.50"), book("a", entry + hold, gain)]
    books = list({(b["received_ms"]): b for b in books}.values())
    out = linked(hours=hours)
    del out["families"]
    return {**out, "mechanism": ME.WALLET, "source_id": ME.SOURCES[ME.WALLET], "books": books, "fees": {"a": FEE}, "activity": activity,
            "cohort": {"formed_ms": H0 * ME.HOUR_MS, "rule_sha256": D, "wallets": ["w"]}}


def report(value):
    return ME.study(value, trial_id=D, protocol_sha256=D, observations_sha256=D)


def result(value, after=0):
    return ME.result(report(value), D, value["mechanism"], after, "1" * 64)


def refused(value, code, call=ME.check_observations):
    with pytest.raises(RO.CycleStop) as stop:
        call(value)
    assert str(stop.value) == code


# ------------------------------------------------------------------ R003

def test_linked_legs_net_economics():
    found = result(linked())
    points = dict(zip([(p["edge"], p["shares"], p["latency_ms"]) for p in ME.POINTS[ME.LINKED]], found["points"]))
    small = points["0.01", 20, 1_000]
    # Two legs at 0.44 pay 1: minus 0.88, the fee 0.02 * 0.44 * 0.56 on each leg and one cent for each of two shares.
    assert small["net_cents"] == pytest.approx(100 * (1 - 0.88 - 2 * 0.02 * 0.44 * 0.56 - 0.02)) and small["priced"] == 126
    assert small["decision"] == "LEAD_FOR_FRESH_DATA" and small["lower_cents"] > 0 and small["probability"] > 0.99
    assert ME.outcome(found) == ("INCONCLUSIVE", ["LEAD_FOR_FRESH_DATA"])  # never a promotion
    # Prices alone are no arbitrage: 0.49 + 0.49 is below 1 and still does not pay its costs.
    calm = report(linked(lambda i: "0.49"))["points"][0]["counts"]
    assert calm["priced"] == 0 and calm["abstained"] > 0
    # The delay is paid for: the second leg moved beyond its limit, so the first one is sold back at the bid.
    moved = linked()
    for b in moved["books"]:
        if b["leg"] == "b" and b["received_ms"] % ME.HOUR_MS:
            b.update(asks=[["0.60", "500"]], bids=[["0.59", "500"]])
    worse = report(moved)["points"][0]
    assert worse["counts"]["partial"] == worse["counts"]["priced"] == 126 and ME.result(report(moved), D, ME.LINKED, 0, D)["points"][0]["code"] == "NOT_ABOVE_NO_TRADE"
    lost = float(worse["hours"][0][2])
    assert lost == pytest.approx(0.43 - 0.44 - 0.02 * (0.44 * 0.56 + 0.43 * 0.57) - 0.02)
    thin = report(linked(size="19"))["points"][0]["counts"]
    assert thin["no_depth"] > 0 and thin["priced"] == 0
    # One signal per event and quiet time: a second minute of the same event is the same opportunity.
    again = linked(hours=1)
    again["books"] += [dict(b, received_ms=b["received_ms"] + 60_000, event_ms=b["event_ms"] + 60_000) for b in again["books"]]
    counts = report(again)["points"][0]["counts"]
    assert (counts["priced"], counts["repeated"]) == (1, 1)


def test_linked_legs_refuse_unproven_inputs():
    unknown = linked()
    unknown["fees"]["b"] = None
    found = result(unknown)
    assert ME.outcome(found) == ("NOT_TESTABLE", ["FEE_UNKNOWN"]) and {p["probability"] for p in found["points"]} == {None}
    expired = linked()
    expired["fees"]["a"] = dict(FEE, to_ms=(H0 + 1) * ME.HOUR_MS)  # not valid for the whole period
    assert ME.outcome(result(expired)) == ("NOT_TESTABLE", ["FEE_UNKNOWN"])
    open_set = linked()
    open_set["families"][0]["exhaustive_basis"] = None
    assert report(open_set)["points"][0]["counts"]["not_exhaustive"] == 1 and ME.outcome(result(open_set))[0] == "NOT_TESTABLE"
    base = linked(hours=2)
    late = dict(base["books"][0], event_ms=base["books"][0]["received_ms"] + 1)
    for change, code in (
            ({"rights": {"status": "UNKNOWN", "evidence_sha256": D}}, "RIGHTS_UNRESOLVED"), ({"capture": "BACKFILLED"}, "BACKFILLED_OBSERVATIONS"),
            ({"books": base["books"] + [late]}, "OBSERVATION_FROM_THE_FUTURE"), ({"period_hours": [H0, H0 + 1]}, "OBSERVATION_OUTSIDE_PERIOD"),
            ({"books": base["books"] + [dict(base["books"][0], asks=[["0.45", "1"]])]}, "OBSERVATION_CONFLICT"),
            ({"books": [dict(base["books"][0], asks=[["0.40", "1"]], bids=[["0.41", "1"]])]}, "BOOK_INVALID"),
            ({"families": base["families"] * 2}, "FAMILIES_INVALID"), ({"extra": 1}, "OBSERVATIONS_INVALID"), ({"source_id": "other"}, "OBSERVATIONS_INVALID"),
            ({"families": [dict(base["families"][0], legs=["a", "b", "c"])]}, "FAMILIES_INVALID"),
            ({"fees": {"a": dict(FEE, rate="free"), "b": FEE}}, "FEES_INVALID")):
        refused({**base, **change}, code)
    assert report({**base, "books": base["books"] * 2}) == report(base)  # an exact repeat of a capture counts once
    assert {p["code"] for p in result(linked(), after=H0 + 1)["points"]} == {"PERIOD_ALREADY_STUDIED"}


def test_public_wallet_flow_controls():
    found = result(wallet())
    points = dict(zip([(p["latency_ms"], p["horizon_ms"]) for p in ME.POINTS[ME.WALLET]], found["points"]))
    good = points[5_000, 60_000]
    net = 0.59 - 0.50 - 0.02 * (0.25 + 0.59 * 0.41) - 0.02
    assert good["net_cents"] == pytest.approx(100 * net) and good["decision"] == "LEAD_FOR_FRESH_DATA"
    assert good["reference_cents"] == pytest.approx(100 * (0.49 - 0.50 - 0.02 * (0.25 + 0.49 * 0.51) - 0.02))
    assert report(wallet(hours=1))["points"][2]["counts"]["unpriced"] == 1  # no book one hour later: unpriced, never assumed
    assert {p["code"] for p in result(wallet("0.51"))["points"] if p["net_cents"] is not None} == {"NOT_ABOVE_NO_TRADE"}

    def counts(**changes):
        return report(wallet(hours=3, **changes))["points"][0]["counts"]
    assert counts(public_ms=None)["latency_unverified"] == 3 and counts(reconciled=False)["not_reconciled"] == 3
    assert counts(wallet="other")["outside_cohort"] == 3 and counts(kind="REWARD")["not_a_buy"] == 3
    late = wallet(hours=1)
    late["activity"][0]["public_ms"] += 1_200_000  # the copy starts when the trade is public, not when it happened
    assert report(late)["points"][0]["counts"]["unpriced"] == 1
    # A wallet that received or sold more than it was seen to buy shows no skill of its own from then on.
    for kind, first in (("TRANSFER_IN", 0), ("SELL", 0)):
        value = wallet(hours=3)
        value["activity"].insert(0, dict(value["activity"][0], activity_id="x", kind=kind, event_ms=value["activity"][0]["event_ms"] - 1))
        assert report(value)["points"][0]["counts"]["imported_inventory"] == 3, kind
    # Two wallets buying one outcome are one opportunity, and a cohort chosen with later knowledge refuses.
    twice = wallet(hours=3)
    twice["cohort"]["wallets"].append("v")
    twice["activity"] += [dict(a, activity_id="v" + a["activity_id"], wallet="v") for a in twice["activity"]]
    assert (report(twice)["points"][0]["counts"]["priced"], report(twice)["points"][0]["counts"]["repeated"]) == (3, 3)
    twice["cohort"]["formed_ms"] += 1
    refused(twice, "COHORT_FORMED_WITH_LATER_EVIDENCE")
    refused({**wallet(hours=1), "activity": wallet(hours=1)["activity"] + [dict(wallet(hours=1)["activity"][0], shares="11")]}, "OBSERVATION_CONFLICT")
    unknown = wallet()
    unknown["fees"] = {}
    assert ME.outcome(result(unknown)) == ("NOT_TESTABLE", ["FEE_UNKNOWN"])


def test_mechanism_report_is_closed():
    good = report(linked(hours=130))
    forged = copy.deepcopy(good)
    forged["points"][0]["counts"]["priced"] += 1
    for bad in (forged, {**good, "extra": 1}, {**good, "trial_id": "b" * 64}, {**good, "points": good["points"][:-1]}, {**good, "period_hours": [H0]}, []):
        refused(bad, "RECEIPT_INVALID", lambda v: ME.result(v, D, ME.LINKED, 0, D))
    assert json.loads(RO.canonical(good)) == good and all(p["counts"].keys() == set(ME.LINKED_COUNTS) for p in good["points"])


# ------------------------------------------------------------------ R004

def study(n, nets, probability=0.8, code=None, mechanism=ME.LINKED):
    """One recorded study whose points all share one forecast; ``nets`` in cents, None is a point nobody could price."""
    ids = [ME.point_id(mechanism, p) for p in ME.POINTS[mechanism]]
    rows = [{"point_id": i, "decision": "UNKNOWN" if x is None else "LEAD_FOR_FRESH_DATA" if x > 0 and code is None else "REJECTED", "code": "FEE_UNKNOWN" if x is None else code if x > 0 else
             "NOT_ABOVE_NO_TRADE", "priced": 0 if x is None else 120, "net_cents": x, "reference_cents": x, "lower_cents": x if x is None else x / 2, "drawdown_cents": x if x is None else 1.0,
             "probability": None if x is None else probability} for i, x in zip(ids, nets)]
    return {"trial_id": f"{n:064x}", "profile": "AGGRESSIVE", "mechanism": mechanism, "period_hours": [H0 + 200 * n, H0 + 200 * n + 130], "points": rows}


@pytest.mark.parametrize("name, code", [("observations.json", None), ("other.json", "OBSERVATIONS_MISSING")])
def test_mechanism_source_needs_its_observations_before_a_start(name, code):
    """A source that could only end in a refused study is blocked at its admission and uses no start."""
    raw, control = b"{}", json.dumps({"source_id": "linked_leg_books", "status": "ADMITTED_FOR_RESEARCH", "canonical_pit": False}).encode()
    manifest = f"{RC.sha(raw)}  {name}\n".encode()
    entry = {"source_id": "linked_leg_books", "manifest_sha256": RC.sha(manifest), "source_json_sha256": RC.sha(control)}
    listing = [("data", "dir", 0, ""), (f"data/{name}", "file", 2, RC.sha(raw)), ("SOURCE.json", "file", len(control), RC.sha(control)), ("MANIFEST.sha256", "file", len(manifest), RC.sha(manifest))]
    verdict = RC.finish_source_verdict(entry, listing, manifest, control, ())
    assert (verdict["status"], verdict.get("code")) == (("ADMITTED_FOR_RESEARCH", None) if code is None else ("BLOCKED", code))


def test_rejection_to_outcome_to_next_decision():
    first, second = study(0, [3, 3, 3, 3, -1, -1, -1, None]), study(1, [2, -2, None, 1, 4, -1, -3, 1])
    rows = FB.matured([first, second])
    assert [r["label"] for r in rows[:8]] == [True, False, "CENSORED", True, True, False, False, True] and {r["label"] for r in rows[8:]} == {None}
    found = FB.report(rows)
    d = found["decisions"]
    assert (d["true_positive"], d["false_positive"], d["false_negative"], d["true_negative"], d["censored"], d["unknown"]) == (2, 1, 1, 2, 1, 7)
    assert found["missed_net_cents"] == 4 and found["accepted_loss_cents"] == 2 and found["independent_studies"] == 1
    # The point that nobody could price was no rejection, so its later gain is no wrong rejection either.
    assert found["undecided"] == {"decisions": 2, "later_positive": 1, "later_not_positive": 0, "without_outcome": 1}
    silent = FB.report(FB.matured([study(0, [None] * 8), study(1, [2] * 8)]))
    assert silent["decisions"]["false_negative"] == silent["missed_net_cents"] == 0 and silent["decisions"]["false_negative_rate"] is None and silent["undecided"]["later_positive"] == 8
    assert found["scores"]["n"] == 6 and float(found["scores"]["brier"]) == pytest.approx((3 * 0.04 + 3 * 0.64) / 6)
    assert sum(b["n"] for b in found["reliability"]) == 6
    # Late, overlapping or earlier hours are no outcome of an earlier decision.
    overlapping = {**study(1, [2] * 8), "period_hours": [H0 + 100, H0 + 260]}
    assert {r["label"] for r in FB.matured([first, overlapping])} == {None}
    assert {r["label"] for r in FB.matured([second, first])} == {None}
    assert {r["label"] for r in FB.matured([first, study(1, [2] * 6, mechanism=ME.WALLET)])} == {None}
    # The forecast says 0.8 and is right far less often: a flatter mapping wins, and one bad study takes it back.
    poor = [study(n, [1, 1, -1, -1, -1, -1, -1, -1]) for n in range(5)]
    few = FB.choose_map(FB.matured(poor[:3]))
    assert (few["map"], few["reason"], few["studies"]) == ("AS_ESTIMATED", "TOO_FEW_MATURED_OUTCOMES", 2)
    many = FB.choose_map(FB.matured([study(n, [-1] * 8, mechanism=m) for m in (ME.LINKED,) for n in range(3)]) * 2)
    assert (many["map"], many["studies"], many["labels"]) == ("AS_ESTIMATED", 2, 32) and many["reason"] == "TOO_FEW_MATURED_OUTCOMES"  # many labels of two studies stay two
    changed = FB.choose_map(FB.matured(poor))
    assert changed["map"] == "EARLIER_BASE_RATE" and changed["reason"] == "CHALLENGER_BETTER_ON_LATER_OUTCOMES" and changed["mean_brier"]["EARLIER_BASE_RATE"] < changed["mean_brier"]["AS_ESTIMATED"]
    back = FB.choose_map(FB.matured([*poor, study(5, [1] * 8)]))
    assert (back["map"], back["reason"]) == ("AS_ESTIMATED", "CHALLENGER_ROLLED_BACK")
    kept = FB.choose_map(FB.matured([study(n, [1] * 8) for n in range(5)]))
    assert (kept["map"], kept["reason"]) == ("AS_ESTIMATED", "CHAMPION_KEPT")
    # What was learned changes the next decision: an untested mechanism first, then the one with the less certain answer.
    raw = FB.choose_map([])
    assert FB.mechanism_information(ME.LINKED, [], raw) == 1.0
    assert FB.mechanism_information(ME.LINKED, poor, raw) == round(FB.entropy(0.8), 6) < FB.mechanism_information(ME.LINKED, poor, changed)
    assert FB.entropy(1) == FB.entropy(0) == 0


def test_waterfall_counts_every_point_once():
    def facts(gross, gap, net, n=500):
        return {"priced_signals": n, "gross_markout_cents": gross, "gap_cents": gap, "net_after_adverse_cents": net, "gap_low_cents": gap - 1}
    where = {"mechanism": RO.PLAIN, "profile": "BASELINE", "period": "d", "lead": False}
    tried = [{**where, "facts": f} for f in (None, facts(1, 1, -2, 50), facts(-1, 2, -3), facts(1, 0.5, -1.5), facts(2, -0.5, -0.5), facts(3, -2, 1))] + [{**where, "facts": facts(3, -2, 1), "lead": True}]
    rows = FB.waterfall(tried, [study(0, [3, None, -1, 1, 1, 1, 1, 1], code="LOWER_BOUND_NOT_ABOVE_ZERO")])
    assert rows[0]["passed"] == dict(zip(FB.STAGES, (7, 5, 4, 3, 2, 1))) and sum(rows[0]["stopped"].values()) == 6
    assert rows[0]["stopped"]["UNKNOWN_NOT_PROVEN_FEES_UNKNOWN"] == 1 and rows[1]["passed"]["TRIED"] == 8 and rows[1]["stopped"]["UNKNOWN_FEE_UNKNOWN"] == 1
    assert all(sum(r["stopped"].values()) + r["passed"]["LEAD"] == r["passed"]["TRIED"] for r in rows)
    # Information of the measured lane falls as its nearest point becomes hopeless; nothing measured is one bit.
    s = [{"facts": facts(1, 5, -6), "point": RO.point("0.3", 10)}]
    assert FB.imbalance_information([], RO.PLAIN) == 1.0 > FB.imbalance_information(s, RO.PLAIN)


def test_simulated_size_needs_a_proven_point():
    lead = {"decision": "LEAD_FOR_FRESH_DATA", "lower_cents": 4.0, "net_cents": 5.0, "priced": 100, "drawdown_cents": 10.0}
    assert FB.simulated_fraction(lead, "WIDE")["fraction"] == 0.04 and FB.simulated_fraction(lead, "CAUTIOUS")["fraction"] == 0.01
    assert FB.simulated_fraction({**lead, "drawdown_cents": 300.0}, "WIDE")["fraction"] == 0.02
    for bad in ("REJECTED", "UNKNOWN"):
        assert FB.simulated_fraction({**lead, "decision": bad}, "WIDE")["fraction"] == 0
    assert FB.simulated_fraction(lead, "CAUTIOUS")["live_eligible"] is False
    # A run of losses larger than everything earned is no lead, however good the mean looks.
    row = {"point_id": D, "counts": dict.fromkeys(ME.LINKED_COUNTS, 0) | {"priced": 126}, "hours": [[H0 + h, 1, "0.02", "0"] for h in range(126)]}
    assert ME._judge(ME.LINKED, row, 1, False)["decision"] == "LEAD_FOR_FRESH_DATA"
    row["hours"][60][2] = "-1.5"
    assert ME._judge(ME.LINKED, row, 1, False)["code"] in ("LOWER_BOUND_NOT_ABOVE_ZERO", "ADVERSE_DRAWDOWN")
    # A sample that is mostly unpriced decides nothing, and all eight tried points share the error rate.
    good = {**row, "hours": [[H0 + h, 1, "0.02", "0"] for h in range(126)]}
    assert ME._judge(ME.LINKED, {**good, "counts": good["counts"] | {"unpriced": 126}}, 1, False)["code"] == "PRICED_MINORITY"
    noisy = {**good, "hours": [[H0 + h, 1, "0.05" if h * 7 % 11 < 7 else "-0.04", "0"] for h in range(126)]}
    draws = RO.block_draws([(h, n, float(a)) for h, n, a, _ in noisy["hours"]], 1)
    assert ME._judge(ME.LINKED, noisy, 1, False)["lower_cents"] == round(100 * RO.lower_bound(draws, 0.05 / 8), 6) < round(100 * RO.lower_bound(draws, 0.05), 6)
    # Wallet flow: worse than its control is a rejection, better on average but unproven is not.
    def against(control):
        rows = [[H0 + h, 1, "0.05", control(h)] for h in range(126)]
        return ME._judge(ME.WALLET, {"point_id": D, "counts": dict.fromkeys(ME.WALLET_COUNTS, 0) | {"priced": 126}, "hours": rows}, 1, False)
    assert [(against(c)["decision"], against(c)["code"]) for c in (lambda h: "0.06", lambda h: "0.05", lambda h: "0.9" if h < 6 else "0", lambda h: "0.01")] == [
        ("REJECTED", "NOT_ABOVE_CONTROL"), ("REJECTED", "NOT_ABOVE_CONTROL"), ("UNKNOWN", "CONTROL_BOUND_NOT_ABOVE_ZERO"), ("LEAD_FOR_FRESH_DATA", None)]
    zero = {**row, "hours": [[H0 + h, 1, "0", "0"] for h in range(126)]}
    assert ME._judge(ME.LINKED, zero, 1, False)["code"] == "NOT_ABOVE_NO_TRADE"


# ------------------------------------------------------------------ R002

from datetime import datetime, timedelta, timezone  # noqa: E402

START = datetime(2027, 1, 1, tzinfo=timezone.utc)


def hour(i):
    return (START + timedelta(hours=i)).strftime("%Y-%m-%dT%H")


def at(i):
    return (START + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")


def name(i, feed="books"):
    return f"{feed}/{hour(i)[:10]}/{hour(i)[11:]}.parquet"


def source(hours=range(240), lag=2, **changes):
    value = PP.new_inventory("fresh", "r1", ["books"])
    value["hours"] = [{"hour": hour(i), "files": [{"path": name(i), "sha256": f"{i:064x}"}], "first_seen": at(i + lag)} for i in hours]
    return {**value, "rights": {"status": "RESOLVED", "evidence_sha256": D, "decided_at": at(1)},
            "fees": {"status": "VERIFIED", "evidence_sha256": D, "decided_at": at(1), "rate": "0.02", "exponent": 1, "from": hour(0), "to": hour(9999)}, **changes}


SEALED = ("2026-11-20",)
REGISTERED = {"revision": "r1", "dates": [hour(24 * i)[:10] for i in range(20)]}  # what a later source package would register


def frozen(value=None):
    return PP.freeze(value or source(), set(), SEALED, REGISTERED, evaluator_sha256=D, release_sha="c" * 40, seed=3, at=at(300))


def nominated(plan, lower=(1.5, 2.5), points=("1" * 64, "2" * 64)):
    return [PP.nominate(plan, arm, [{"point_id": p, "lower_cents": low, "priced": 200, "receipt_sha256": D}], starts=24, ledger_sha256=D, hours_read=[hour(0)], at=at(301))
            for arm, low, p in zip(PP.ARMS, lower, points)]


def measured(net=0.03, hours=range(120, 240), n=1, **changes):
    return {"hours_read": [hour(i) for i in range(120, 240)], "hours": [[hour(i), n, net * n] for i in hours], "unpriced": 0, "fees_verified": True, "receipt_sha256": D, **changes}


def test_readiness_names_every_gap():
    ready = PP.readiness(source(), set(), SEALED, REGISTERED)
    assert ready["status"] == "READY" and ready["window"] == [hour(0), hour(239)] and ready["hours_still_needed"] == 0
    for value, read, codes in (
            (source(range(239)), set(), ["CONSECUTIVE_UNREAD_HOURS_MISSING"]), (source([i for i in range(300) if i != 100]), set(), ["CONSECUTIVE_UNREAD_HOURS_MISSING"]),
            (source(range(260)), {hour(120)}, ["CONSECUTIVE_UNREAD_HOURS_MISSING"]), (source(lag=24 * 8), set(), ["CONSECUTIVE_UNREAD_HOURS_MISSING"]),
            (source(rights={"status": "UNKNOWN", "evidence_sha256": None, "decided_at": None}), set(), ["RIGHTS_UNRESOLVED"]),
            (source(fees=PP.new_inventory("x", "y", ["z"])["fees"]), set(), ["FEES_UNKNOWN"]),
            (source(fees={**source()["fees"], "to": hour(200)}), set(), ["FEES_NOT_VALID_FOR_THE_WINDOW"])):
        found = PP.readiness(value, read, SEALED, REGISTERED)
        assert found["codes"] == codes and found["status"] == "BLOCKED"
        with pytest.raises(RO.CycleStop, match=codes[0]):
            PP.freeze(value, read, SEALED, REGISTERED, evaluator_sha256=D, release_sha="c" * 40, seed=3, at=at(400))
    # Complete hours, rights and fees are not enough: the evaluator has to accept the revision and every date of the window.
    for registered in ({**REGISTERED, "revision": "r0"}, {**REGISTERED, "revision": None}, {**REGISTERED, "dates": REGISTERED["dates"][:9]}, {**REGISTERED, "dates": []}):
        found = PP.readiness(source(), set(), SEALED, registered)
        assert (found["status"], found["codes"]) == ("BLOCKED", ["EVALUATOR_NOT_REGISTERED_FOR_THIS_SOURCE"])
        with pytest.raises(RO.CycleStop, match="EVALUATOR_NOT_REGISTERED_FOR_THIS_SOURCE"):
            PP.freeze(source(), set(), SEALED, registered, evaluator_sha256=D, release_sha="c" * 40, seed=3, at=at(400))
    late = PP.readiness(source(lag=24 * 8), set(), SEALED, REGISTERED)
    assert late["unusable_hours"]["FILLED_IN_AFTERWARDS"] == 240 and late["hours_still_needed"] == 240
    assert PP.readiness(source(), set(), (hour(30)[:10],), REGISTERED)["unusable_hours"]["SEALED"] == 24
    refused(source(lag=0), "HOUR_SEEN_BEFORE_IT_ENDED", PP.check_source)
    refused({**source(), "rights": {"status": "RESOLVED", "evidence_sha256": None, "decided_at": None}}, "PROSPECTIVE_SOURCE_INVALID", PP.check_source)
    refused(source([0, 0]), "PROSPECTIVE_SOURCE_INVALID", PP.check_source)
    # Every held hour has one file of each declared feed, named for that hour. The first released form has no declared feeds.
    refused({**source(), "schema_id": "s10-prospective-source-v1"}, "PROSPECTIVE_SOURCE_INVALID", PP.check_source)
    for feeds, code in ((["books", "trades"], "HOUR_NOT_COMPLETE"), (["trades"], "HOUR_NOT_COMPLETE"), ([], "PROSPECTIVE_SOURCE_INVALID"), (["books", "books"], "PROSPECTIVE_SOURCE_INVALID")):
        refused(source(feeds=feeds), code, PP.check_source)
    wrong = source()
    wrong["hours"][5]["files"][0]["path"] = name(500)
    refused(wrong, "HOUR_NOT_COMPLETE", PP.check_source)


def test_owner_record_names_source_and_document():
    """Rights and fees come from a record about this source and one document at hand, never from an arbitrary text or digest."""
    own = PP.new_inventory("fresh", "r1", ["books"])
    base = {"schema_id": PP.OWNER_SCHEMA, "decision": "RESEARCH_USE_GRANTED", "record_id": "r-1", "approver": "owner", "source_id": "fresh", "revision": "r1", "statement": "research use allowed", "document_sha256": D, "decided_at": at(1)}
    rights, fees = {**base, "kind": "RIGHTS"}, {**base, "kind": "FEES", "decision": "SCHEDULE_VERIFIED", "rate": "0.02", "exponent": 1, "from": hour(0), "to": hour(400)}
    take = lambda record, kind="RIGHTS", document=D: PP.owner_facts(record, kind, own, document, at(2))  # noqa: E731
    assert take(rights) == {"status": "RESOLVED", "evidence_sha256": PP.sha(PP.canonical(rights)), "decided_at": at(1)} and take(fees, "FEES")["rate"] == "0.02"
    for bad, code in (("licence text", "OWNER_RECORD_INVALID"), ({**rights, "kind": "FEES"}, "OWNER_RECORD_INVALID"), ({**rights, "approver": " "}, "OWNER_RECORD_INVALID"), ({**rights, "extra": 1}, "OWNER_RECORD_INVALID"),
                      ({**rights, "decision": ""}, "OWNER_RECORD_INVALID"), ({**rights, "source_id": "other"}, "OWNER_RECORD_OF_ANOTHER_SOURCE"), ({**rights, "revision": "r2"}, "OWNER_RECORD_OF_ANOTHER_SOURCE"),
                      ({**rights, "document_sha256": "1" * 64}, "OWNER_RECORD_OF_ANOTHER_DOCUMENT"), ({**rights, "decided_at": at(3)}, "OWNER_RECORD_INVALID")):
        refused(bad, code, take)
    refused(fees, "OWNER_RECORD_INVALID", take)
    # A later refusal withdraws what was granted, an earlier record changes nothing, and the same record may come again.
    own.update(rights=take(rights), fees=take(fees, "FEES"))
    assert take(rights) == own["rights"]
    for older in ({**rights, "decided_at": at(0)}, {**rights, "statement": "another text of the same second"}, {**rights, "decision": "RESEARCH_USE_DENIED", "decided_at": at(0)}):
        refused(older, "OWNER_RECORD_NOT_LATER", take)
    denied = {**rights, "decision": "RESEARCH_USE_DENIED", "decided_at": at(2)}
    own["rights"] = take(denied)
    assert own["rights"] == {"status": "UNKNOWN", "evidence_sha256": PP.sha(PP.canonical(denied)), "decided_at": at(2)} and PP.check_source(own)
    refused(rights, "OWNER_RECORD_NOT_LATER", take)
    own["rights"] = {"status": "RESOLVED", "evidence_sha256": D, "decided_at": at(2)}
    assert take(denied)["status"] == "UNKNOWN"  # of two records of one second the refusal counts, in both orders
    own["rights"] = take(denied)
    refused({**rights, "decided_at": at(2)}, "OWNER_RECORD_NOT_LATER", take)
    own["fees"] = take({**fees, "decision": "WITHDRAWN", "decided_at": at(2)}, "FEES")
    assert own["fees"]["status"] == "UNKNOWN" and own["fees"]["rate"] is None and PP.check_source(own)
    refused({**own, "fees": {**own["fees"], "rate": "0.02"}}, "PROSPECTIVE_SOURCE_INVALID", PP.check_source)


def test_accrual_is_append_only():
    empty = PP.new_inventory("fresh", "r1", ["b"])
    rows = [{"hour": hour(i), "files": [{"path": name(i, "b"), "sha256": f"{i:064x}"}]} for i in range(3)]
    one, counts = PP.add_hours(empty, rows[:2], at(5))
    assert counts == {"added": 2, "repeated": 0}
    two, counts = PP.add_hours(one, rows, at(9))  # restarted from the beginning
    assert counts == {"added": 1, "repeated": 2} and [r["first_seen"] for r in two["hours"]] == [at(5), at(5), at(9)] and empty["hours"] == []
    refused([{"hour": hour(0), "files": [{"path": name(0, "b"), "sha256": D}]}], "CAPTURED_HOUR_CHANGED", lambda v: PP.add_hours(two, v, at(10)))


def test_registered_comparison_opens_once_and_late():
    plan = frozen()
    assert [r["hour"] for r in plan["search"]] == [hour(i) for i in range(120)] and set(plan["confirmation"]) == {"hours", "files_sha256"}
    names = [f["path"] for r in source()["hours"][121:239] for f in r["files"]]
    assert not any(n in json.dumps(plan) for n in names)  # the search cannot learn a confirmation file from its plan
    refused({**plan, "rules": {**plan["rules"], "confirmation_hours": 60}}, "REGISTERED_RULES_CHANGED", PP.check_plan)
    for i, j in ((0, 121), (119, 121), (5, 6)):  # a sealed hour in the search, a gap, a repeated hour
        wrong = json.loads(json.dumps(plan))
        wrong["search"][i] = source()["hours"][j]
        with pytest.raises(RO.CycleStop, match="PROSPECTIVE_(PLAN|SOURCE)_INVALID"):
            PP.check_plan(wrong)
    refused({**plan, "confirmation": {**plan["confirmation"], "hours": [hour(0), hour(119)]}}, "PROSPECTIVE_PLAN_INVALID", PP.check_plan)
    chosen = nominated(plan)
    refused([chosen[0]], "BOTH_NOMINATIONS_REQUIRED", lambda n: PP.open_confirmation(plan, n, source(), at(302)))
    refused(nominated(frozen(source(range(241)))), "BOTH_NOMINATIONS_REQUIRED", lambda n: PP.open_confirmation({**plan, "seed": 4}, n, source(), at(302)))
    with pytest.raises(RO.CycleStop, match="CONFIRMATION_HOURS_READ_BEFORE_NOMINATION"):
        PP.nominate(plan, "BASELINE", [], starts=24, ledger_sha256=D, hours_read=[hour(120)], at=at(301))
    for starts in (0, 23, 25):  # the registered comparison gives both arms the same 24 starts
        with pytest.raises(RO.CycleStop, match="ARM_STARTS_NOT_COMPLETE"):
            PP.nominate(plan, "BASELINE", [], starts=starts, ledger_sha256=D, hours_read=[], at=at(301))
    changed = source()
    changed["hours"][130]["files"][0]["sha256"] = D
    refused(changed, "CONFIRMATION_DATA_CHANGED", lambda s: PP.open_confirmation(plan, chosen, s, at(302)))
    opening = PP.open_confirmation(plan, chosen, source(), at(302))
    assert opening["alpha"] == "0.025000" and len(opening["files"]) == 120
    done = PP.conclude(plan, chosen, opening, {"1" * 64: measured(0.0), "2" * 64: measured(0.03)}, at(303))
    assert done["arms"]["BASELINE"]["result"] == "NOT_CONFIRMED" and done["arms"]["ADAPTIVE"] == {"result": "SURVIVED", "net_cents": 3.0}
    assert done["status"] == "SURVIVOR_FOR_SEPARATE_QUALIFICATION" and done["adaptive_minus_baseline_cents"] == 3.0 and done["changes_live_limits"] is False
    # One missing hour, no fee, too few signals or a broken block is insufficient, never a zero and never an extension.
    for bad, code in ((measured(hours_read=[hour(i) for i in range(120, 239)], hours=range(120, 239)), "CONFIRMATION_HOUR_MISSING"), (measured(fees_verified=False), "FEES_UNKNOWN"),
                      (measured(hours=range(120, 200)), "PRICED_BELOW_100"), (measured(hours=[i for i in range(120, 240) if i != 150]), "TOO_FEW_BLOCKS")):
        found = PP.conclude(plan, chosen, opening, {"1" * 64: bad, "2" * 64: measured()}, at(303))
        assert found["points"]["1" * 64]["code"] == code and found["status"] == "INSUFFICIENT" and found["adaptive_minus_baseline_cents"] is None
    # Unpriced rows are reported beside the result; no rule of the registered list lets them decide.
    thin = PP.conclude(plan, chosen, opening, {"1" * 64: measured(0.0), "2" * 64: measured(unpriced=500)}, at(303))
    assert thin["arms"]["ADAPTIVE"]["result"] == "SURVIVED" and thin["reported"]["ADAPTIVE"]["unpriced"] == 500
    refused({"1" * 64: measured()}, "OPENING_INVALID", lambda m: PP.conclude(plan, chosen, opening, m, at(303)))
    for wild in (float("inf"), float("nan")):
        refused({"1" * 64: measured(wild), "2" * 64: measured()}, "CONFIRMATION_INVALID", lambda m: PP.conclude(plan, chosen, opening, m, at(303)))
    refused({"1" * 64: measured(hours_read=[hour(0)]), "2" * 64: measured()}, "CONFIRMATION_INVALID", lambda m: PP.conclude(plan, chosen, opening, m, at(303)))
    # Without a qualifying point nothing is opened and the arm stands at zero.
    none = nominated(plan, lower=(0, -1))
    closed = PP.open_confirmation(plan, none, source(), at(302))
    assert closed["files"] == [] and PP.conclude(plan, none, closed, {}, at(303))["status"] == "NO_SURVIVOR"


def test_native_figures_become_registered_rows():
    p = dict(RO.point("0.3", 10), dates=["x"])
    facts = {"gap_low_cents": -4.0, "gap_cents": -3.0, "priced_signals": 150}
    rows = [{"trial_id": t, "point": p, "facts": f} for t, f in (("a", facts), ("b", {**facts, "gap_low_cents": -4.5}), ("c", None))]
    # Lower end of the gross is 2 * 3 - 4 = 2 cents (first) and 1.5 cents (second): one cent less, the worse one stands.
    found = PP.imbalance_candidates(rows, {"a": D, "b": "b" * 64})
    assert [(c["lower_cents"], c["receipt_sha256"]) for c in found] == [(0.5, "b" * 64)] and found[0]["point_id"] == PP.imbalance_point_id(RO.point("0.3", 10))
    control = RO.point("0.3", 10, None, None, RO.NOT_SAME)
    assert PP.imbalance_candidates([{"trial_id": "a", "point": control, "facts": facts}], {"a": D}) == []
    paired = {"hours": [[int((START + timedelta(hours=120)).timestamp()) // 3600, 2, "0.1", "0.08"]], "population": {"scored": 5, "priced": 2, "unpriced_entry": 1, "unpriced_exit": 2}}
    out = PP.imbalance_confirmation(paired, {"rate": "0.02", "exponent": 1}, [hour(120)], D)
    assert out["hours"] == [[hour(120), 2, pytest.approx(0.08 - 2 * (0.01 + 0.04 * 0.25))]] and out["unpriced"] == 3
    for changed in ({"priced": 3}, {"scored": 6}):
        refused({**paired, "population": {**paired["population"], **changed}}, "CONFIRMATION_INVALID", lambda v: PP.imbalance_confirmation(v, {"rate": "0.02", "exponent": 1}, [hour(120)], D))
    assert PP.imbalance_parameters(found[0]["point_id"]) == RO.point("0.3", 10)
    for unknown in (D, PP.imbalance_point_id(RO.point(*RO.REJECTED)), PP.imbalance_point_id(control)):  # outside the domain, the closed rejected point, the negative control
        refused(unknown, "POINT_NOT_IN_THE_DOMAIN", PP.imbalance_parameters)
    figures = PP.operating_figures(3.0, 1, trials=60)
    assert figures["evidence_label"] == "SIMULATED" and figures["simulated_false_confirmation_rate"] <= 0.15 and 0 < figures["detectable_net_cents"] < 2


def test_one_sided_bound_keeps_the_old_interval():
    rows = [(h, 1 + h % 3, (h % 7 - 3) / 100) for h in range(130)]
    draws = RO.block_draws(rows, 9)
    assert RO.block_interval(rows, 9) == (draws[9], draws[-10]) and RO.lower_bound(draws, 0.05) == draws[99] and RO.lower_bound(draws, 0.025) <= RO.lower_bound(draws, 0.05)
    assert RO.block_draws(rows[:119], 9) is None
    refused(draws, "BOOTSTRAP_INVALID", lambda d: RO.lower_bound(d, 0.0001))
