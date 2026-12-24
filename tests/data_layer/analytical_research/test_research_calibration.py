"""Research profiles, the adaptive level, measured-only points and decision accounting (R002). CONTROLLED_FIXTURE: no market data."""
import itertools
import random
from pathlib import Path

import pytest

from src.data_layer.analytical_research import research_calibration as CAL
from src.data_layer.analytical_research import research_cycle as RC
from src.data_layer.analytical_research import research_optimization as RO

P = RO.point
A, U, C = "ANSWERED", "UNINFORMATIVE", "OPEN_CANDIDATE"
ADAPTIVE = {"schema_id": CAL.SELECTION_SCHEMA, "ceiling": "AGGRESSIVE", "selection": "ADAPTIVE", "profiles_sha256": CAL.TABLE_SHA256}


def facts(net=-2.0, mean=1.0, half=0.5, priced=500, cost=2.0):
    """Matched facts with a given gain after cost and one cent, in cents per share."""
    gap = -(net + 1.0)
    return {"gross_markout_cents": mean, "markout_lower_cents": mean - half, "markout_upper_cents": mean + half, "round_trip_cost_cents": cost, "gap_cents": gap,
            "gap_low_cents": gap - half, "net_after_adverse_cents": net, "signals": priced, "priced_signals": priced, "fees": "UNKNOWN"}


def ran(p, measured, kind="ORDINARY", trial="t0", result=None):
    return {"trial_id": trial, "kind": kind, "point": p, "facts": measured, "result": result, "falsified": False}


def claims_of(studies):
    return {RO.intent_id(s["point"]): {"measured": s["facts"] is not None, "trial_id": s["trial_id"]} for s in studies}


def planned(studies, name, wanted=(), first=(RO.PERSISTENT,), claims=None, joint=0, **challengers):
    return RO.plan(studies, claims or claims_of(studies), {"joint": joint, "challengers": challengers, "first": set(first)}, True, None if name is None else CAL.profile(name), list(wanted))


def test_research_profiles_are_closed_and_research_only() -> None:
    assert CAL.LEVELS == ("BASELINE", "BALANCED", "AGGRESSIVE") and {p["mode"] for p in CAL.PROFILES} == {"RESEARCH_ONLY"}
    base = CAL.profile("BASELINE")
    assert (base["joint_per_pilot"], base["challengers_per_mechanism"], base["probes_per_study"]) == (6, 3, 0) and not any(v for v in base.values() if type(v) is bool)
    # Each level only widens the search. No level has a field that could soften evidence, risk or authority.
    for low, high in itertools.pairwise(CAL.PROFILES):
        assert set(low) == set(high) and all(low[k] <= high[k] for k in low if k not in ("name", "schema_id", "mode"))
    assert not {k for k in base for word in ("hurdle", "alpha", "priced", "risk", "order", "capital", "notional", "live", "qualif") if word in k}
    CAL.profile("BASELINE")["probes_per_study"] = 9
    assert CAL.profile("BASELINE") == base  # a caller cannot change the table
    assert CAL.check_selection(dict(ADAPTIVE)) == ADAPTIVE
    for change in (dict(ceiling="SIM_EXPLORATORY"), dict(ceiling="LIVE"), dict(ceiling=2), dict(ceiling=["BASELINE"]), dict(selection="AUTO"), dict(selection=None), dict(profiles_sha256="0" * 64),
                   dict(schema_id="s10-research-profile-v1"), dict(joint_per_pilot=99)):
        with pytest.raises(RO.CycleStop, match="RESEARCH_PROFILE_INVALID"):
            CAL.check_selection({**ADAPTIVE, **change})
    for bad in (None, [], "AGGRESSIVE", {k: v for k, v in ADAPTIVE.items() if k != "ceiling"}):
        with pytest.raises(RO.CycleStop):
            CAL.check_selection(bad)


def test_adaptive_level_escalates_reverts_and_holds() -> None:
    at = lambda *v, **c: CAL.level({**ADAPTIVE, **c}, list(v))  # noqa: E731
    assert at() == ("BALANCED", "ADAPTIVE_START", False) and at(ceiling="BASELINE") == ("BASELINE", "ADAPTIVE_START", False)
    assert at(A) == ("BALANCED", "ADAPTIVE_START", False)
    assert at(A, A) == ("AGGRESSIVE", "ESCALATED_NO_CANDIDATE", False) and at(A, A, A, A) == ("AGGRESSIVE", "AT_CEILING", False)
    assert at(A, A, ceiling="BALANCED") == ("BALANCED", "AT_CEILING", False)
    assert at(U, U) == ("BASELINE", "REVERTED_UNINFORMATIVE", True) and at(U, U, U, U)[:2] == ("BASELINE", "AT_BASELINE")
    assert at(A, U, A, U) == ("BALANCED", "ADAPTIVE_START", False)  # one of a kind is never a streak
    assert at(A, A, C) == ("AGGRESSIVE", "RETAINED_OPEN_CANDIDATE", False) and at(A, C, A)[0] == "BALANCED"  # a candidate restarts the count
    # After a revert the level is held until a study teaches something; then it can rise again.
    assert at(U, U, U)[2] and not at(U, U, A)[2] and at(U, U, A, A)[0] == "BALANCED"
    assert at(U, U, A, A, selection="FIXED") == ("AGGRESSIVE", "FIXED_BY_OWNER", True)
    # A pure function of the history: never above the ceiling, one step at a time, the same again after a restart.
    for top, n in itertools.product(CAL.LEVELS, range(7)):
        for history in itertools.product((A, U, C), repeat=n):
            got = at(*history, ceiling=top)
            assert CAL.LEVELS.index(got[0]) <= CAL.LEVELS.index(top) and got == at(*history, ceiling=top)
            if n:
                assert abs(CAL.LEVELS.index(got[0]) - CAL.LEVELS.index(at(*history[:-1], ceiling=top)[0])) <= 1


def test_study_verdicts_separate_thin_from_answered() -> None:
    def joint(result, code=None, probes=()):
        return CAL.verdict({"comparison": {"result": result, "code": code, "probes": [{"intent_id": "x", "facts": f, "code": None} for f in probes]}})
    assert joint("LEAD_FOR_FRESH_DATA") == joint("INSUFFICIENT_EVIDENCE", "TOO_FEW_BLOCKS") == joint("INSUFFICIENT_EVIDENCE", "INTERVAL_INCLUDES_ZERO") == C
    assert joint("NO_IMPROVEMENT") == joint("FRAGILE") == A and joint("INSUFFICIENT_EVIDENCE", "ARM_PRICED_BELOW_100") == joint("INSUFFICIENT_EVIDENCE", "NO_NEIGHBOR") == U
    assert joint("NO_IMPROVEMENT", None, [None, facts(net=0.4)]) == C and joint("NO_IMPROVEMENT", None, [None, facts(net=-0.1)]) == A
    assert CAL.verdict({"outcome": "PROMISING_RESEARCH_ONLY", "economics": {}}) == C and CAL.verdict({"outcome": "REJECTED", "economics": facts()}) == A
    assert CAL.verdict({"outcome": "INCONCLUSIVE", "economics": None}) == U


def test_profiles_widen_the_search_only() -> None:
    test_prospective_protocol_is_registered_with_unknown_result()  # the comparison that will judge the profiles is fixed first
    history = [ran(P("0.3", 10), facts(), trial="a"), ran(P("0.7", 60), facts(), trial="b")]
    before, base = planned(history, None), planned(history, "BASELINE")
    assert base == before and all(not RO.probes(j["arms"]) for j in base["joint"])  # BASELINE is the earlier rule set, byte for byte
    for name in ("BALANCED", "AGGRESSIVE"):
        plan = planned(history, name)
        limit = CAL.profile(name)["probes_per_study"]
        for j, old in zip(plan["joint"], before["joint"]):
            assert j["arms"][:len(old["arms"])] == old["arms"] and RO.probes(j["arms"]) == min(limit, RO.MAX_PROBES - len([a for a in old["arms"] if not RO.ordinary(a)]))
            RO.check_claims(j["arms"])
            assert RO.protocol_version(j["arms"]) == 4 and RO.protocol_version(old["arms"]) == 3
            extra = j["arms"][len(old["arms"]):]
            assert {a["role"] for a in extra} == {"PROBE"} and {a["claim"] for a in extra} == {"NEW"} and not any(RO.ordinary(a) for a in extra)
    # Before the first controlled study no point that needs the earlier second is measured on the side.
    early = planned(history, "AGGRESSIVE", first=())["joint"]
    assert all(a["persistence"] is None for j in early if not j["first"] for a in j["arms"] if a["role"] == "PROBE")
    # Specialist points go first, once, and only if they are free.
    mine = [P("0.9", 120, "0.01", "500"), P("0.3", 10), P("0.9", 120, "0.01", "500")]
    got = planned(history, "BALANCED", mine[:2])["joint"][0]["arms"]
    assert [{k: a[k] for k in RO.PARAMETERS} for a in got if a["role"] == "PROBE"][0] == mine[0]
    # The wide level tries what the cost condition would have refused, after everything that meets it, and says so.
    poor = [ran(P("0.9", 120), facts(net=-9, cost=0.5), trial="a"), ran(P("0.7", 60), dict(facts(), markout_upper_cents=-1.0), trial="b")]
    strict, wide = planned(poor, "BASELINE"), planned(poor, "AGGRESSIVE")
    if not strict["joint"]:
        assert wide["joint"] and wide["decisions"][0]["search"]["candidates"][0]["condition"] == "NOT_MET_ADVISORY"
    # A fragile parent is a question at the wide level and closed below it; a falsified one stays closed at every level.
    shaky = [ran(P("0.7", 60), facts(), trial="a", result="FRAGILE"), ran(P("0.5", 10), None, trial="b")]
    assert planned(shaky, "BALANCED")["decisions"][0]["decision"] == "MEASURE_NEIGHBORHOOD" and planned(shaky, "AGGRESSIVE")["decisions"][0]["decision"] == "CHALLENGER"
    assert planned([dict(shaky[0], falsified=True), shaky[1]], "AGGRESSIVE")["decisions"][0]["decision"] == "MEASURE_NEIGHBORHOOD"
    # Budgets still end the search, and one study with many points is still one study for the evidence gate.
    assert planned(history, "AGGRESSIVE", joint=16)["decisions"][0]["code"] == "PILOT_JOINT_BUDGET" and not planned(history, "AGGRESSIVE", joint=16)["joint"]
    one = [ran(P("0.3", 10), facts(), trial="a"), ran(P("0.3", 10, "0.01"), facts(), "PROBE", "a")]
    assert planned(one, "AGGRESSIVE")["decisions"][0]["decision"] == "WAITING_FOR_VERIFIED_PILOT_EVIDENCE"


def test_prospective_protocol_is_registered_with_unknown_result() -> None:
    text = (Path(__file__).resolve().parents[3] / "docs/research_platform_runtime_baseline_contract.md").read_text(encoding="utf-8")
    part = " ".join(text.split("### Prospective comparison, registered before any fresh data")[1].split("\n## ")[0].split())
    for value in ("240 consecutive hours", "Hours 1 to 120 are for search", "hours 121 to 240 for one confirmation", "same 24 starts, separate state roots", "at most one point, by the best lower bound",
                  "after cost, verified fees and one cent", "0.05 divided by the number of nominated points", "6-hour blocks", "missing confirmation hour ends the test as insufficient",
                  "100 priced signals or 20 blocks", "before nomination", "Result: UNKNOWN"):
        assert value in part, value


def test_measured_point_earns_one_comparison() -> None:
    thin, lucky, sure = P("0.9", 120, "0.01"), P("0.9", 60, "0.01"), P("0.7", 60, "0.01")
    history = [ran(P("0.3", 10), facts(), trial="a"), ran(P("0.7", 30), facts(), trial="b"), ran(lucky, facts(net=3.0, half=6.0), "PROBE", "c"),
               ran(sure, facts(net=0.5, half=0.2), "PROBE", "c"), ran(thin, facts(net=9.0, priced=99), "PROBE", "c")]
    claims = claims_of(history)
    first = planned(history, "BALANCED", claims=claims)["joint"][0]
    # The best lower bound goes first, not the luckiest mean, and the nearest point with another filter is its parent.
    assert (first["lever"], first["parent_trial_id"]) == (RO.PROMOTION, "b") and {k: first["arms"][0][k] for k in RO.PARAMETERS} == sure
    assert (first["arms"][0]["claim"], first["arms"][0]["reuse_reason"]) == ("COMPARATOR", RO.PROMOTED) and RO.check_claims(first["arms"]) and RO.protocol_version(first["arms"]) == 4
    claims[RO.intent_id(sure)]["compared"] = True
    assert {k: planned(history, "BALANCED", claims=claims)["joint"][0]["arms"][0][k] for k in RO.PARAMETERS} == lucky
    claims[RO.intent_id(lucky)]["compared"] = True
    assert all(j["lever"] != RO.PROMOTION for j in planned(history, "BALANCED", claims=claims)["joint"])  # the thin one never qualifies
    # A profile without measured-only points never compares one, also right after a wide search (the owner's rollback).
    assert all(j["lever"] != RO.PROMOTION for j in planned(history, "BASELINE", claims=claims_of(history))["joint"])
    alone = [history[0], history[1], ran(lucky, facts(net=-0.1, half=0.01), "PROBE", "c")]
    assert all(j["lever"] != RO.PROMOTION for j in planned(alone, "BALANCED")["joint"])  # below cost and one cent
    # Rule set 2 knows no such step, and a claimed challenger with another reason is refused.
    assert all(j["lever"] != RO.PROMOTION for j in planned(history, None)["joint"])
    for change in (dict(reuse_reason=None), dict(reuse_reason=RO.REUSE[0]), dict(claim="NEW")):
        with pytest.raises(RO.CycleStop, match="ARMS_INVALID"):
            RO.check_claims([dict(first["arms"][0], **change), *first["arms"][1:]])


def test_points_of_one_study_do_not_pause_a_region() -> None:
    cold = facts(mean=0.5, half=0.1)  # its upper markout stays below its cost
    grid = [P(t, h, "0.01") for t in ("0.3", "0.5", "0.7") for h in (10, 30, 60)]
    paused = lambda rows: RO.open_points(rows, claims_of(rows))[1]  # noqa: E731
    base = [ran(P("0.3", 10), cold, trial="a"), ran(P("0.5", 30), cold, trial="b")]
    assert not paused(base) and not paused(base + [ran(p, cold, "PROBE", "b") for p in grid])
    assert paused(base + [ran(p, cold, "PROBE", "c") for p in grid])  # a third study is separate evidence


def test_probe_arms_are_closed() -> None:
    arms = planned([ran(P("0.3", 10), facts(), trial="a"), ran(P("0.7", 60), facts(), trial="b")], "BALANCED")["joint"][0]["arms"]
    probe = next(a for a in arms if a["role"] == "PROBE")
    plain = {**P("0.9", 30), "intent_id": RO.intent_id(P("0.9", 30))}
    for bad in ([probe, *arms], arms[:1] + [probe], [*arms, probe], [*arms[:-1], dict(probe, claim="COMPARATOR", reuse_reason=RO.REUSE[0])], [*arms[:-1], dict(probe, **plain)],
                [*arms[:-1], dict(probe, role="WATCH")], [arms[1], arms[0], *arms[2:]], [*arms, dict(arms[1], role="PROBE")]):
        with pytest.raises(RO.CycleStop, match="ARMS_"):
            RO.check_claims(bad)


def test_probe_choice_spreads_and_has_a_limit() -> None:
    history = [ran(P("0.3", 10), facts(), trial="a"), ran(P("0.7", 60), facts(), trial="b")]
    arms = planned(history, "BALANCED")["joint"][0]["arms"]
    new = [a for a in arms if a["role"] == "PROBE"]
    known = [s["point"] for s in history] + [a for a in arms if a["role"] != "PROBE"]
    free = [p for p in RO.domain() if RO.legal(p) and not RO.ordinary(p) and RO.intent_id(p) not in {a["intent_id"] for a in arms if a["role"] != "PROBE"}]
    for a in new:  # an independent statement of the rule: each next point is as far as possible from everything before it
        away = [min(RO.grid_distance(p, q) for q in known) for p in free]
        assert RO.intent_id(free[away.index(max(away))]) == a["intent_id"]
        known.append(free.pop(away.index(max(away))))
    assert RO.intent_id(next(p for p in RO.domain() if not RO.legal(p))) not in {a["intent_id"] for a in RO.choose_probes([], history, {}, [], True, RO.MAX_PROBES)}
    wide = planned(history, "AGGRESSIVE")["joint"][0]["arms"]
    assert RO.check_claims(wide) and RO.probes(wide) > 400
    extra = [dict(new[0], **P("0.3", 10, "0.01"), intent_id=RO.intent_id(P("0.3", 10, "0.01")))] * (RO.MAX_PROBES + 1 - RO.probes(wide))
    with pytest.raises(RO.CycleStop, match="ARMS_INVALID"):
        RO.check_claims(wide + extra)


def test_population_counts_every_point_once() -> None:
    rng, all_ids = random.Random(5), [RO.intent_id(p) for p in RO.domain()]
    assert len(set(all_ids)) == 432 and sum(RO.legal(p) for p in RO.domain()) == 431
    fresh = CAL.population({}, [], False, [])
    assert fresh == {**dict.fromkeys(CAL.DISPOSITIONS, 0), "OPEN_ORDINARY": 15, "DEFERRED_TO_LATER_STUDY": 128, "WAITS_FOR_FIRST_CONTROLLED_STUDY": 288, "REJECTED_EXACT_SCOPE": 1}
    assert CAL.population({}, [], True, [])["DEFERRED_TO_LATER_STUDY"] == 128 + 288
    for _ in range(20):
        claims = {i: {"measured": rng.random() < 0.5} for i in rng.sample(all_ids, rng.randrange(200))}
        arms = [{"intent_id": i, "claim": rng.choice(("NEW", "COMPARATOR"))} for i in rng.sample(all_ids, 9)]
        got = CAL.population(claims, [P("0.3", 10)], rng.random() < 0.5, arms)
        assert sum(got.values()) == 432 and set(got) == set(CAL.DISPOSITIONS)


def test_decision_accuracy_keeps_unknown_apart() -> None:
    got = CAL.accuracy([(True, True), (True, False), (False, True), (False, False), (False, False), (True, None), (False, None), (False, "CENSORED")])
    assert (got["false_positive_rate"], got["false_negative_rate"], got["unknown"], got["censored"], got["label_coverage"]) == (round(1 / 3, 6), 0.5, 2, 1, 0.625)
    empty = CAL.accuracy([(True, None), (False, "CENSORED")])
    assert (empty["false_positive_rate"], empty["false_negative_rate"], empty["label_coverage"]) == (None, None, 0.0) and CAL.accuracy([])["label_coverage"] is None
    for bad in ((1, True), (True, 1), (True, "YES")):
        with pytest.raises(RO.CycleStop, match="DECISION_ROW_INVALID"):
            CAL.accuracy([bad])


def test_a_point_measured_twice_is_one_point() -> None:
    """F01-C: a measured-only point and its later promoted comparison share one source, so the domain summary counts the point."""
    source = {RC.HF_SOURCE_ID: "a" * 64}
    x, y, z = P("0.7", 60, "0.01"), P("0.8", 60, "0.01"), P("0.9", 60, "0.01")

    def study(at, first, facts_, probes=(), where=source):
        arms = [{"intent_id": RO.intent_id(p), "role": role, **p} for role, p in (("CHALLENGER", first), *((RO.PROBE, q) for q, _ in probes))]
        return ({"trial": {"lane": RC.LANE_HF, "kind": "JOINT", "sources": where, "parameters": {"arms": arms}}},
                {"ordinal": at, "trial_id": f"s{at}", "receipt_sha256": "b" * 64, "reasons": ["MEASURED"], "economics": facts_,
                 "comparison": {"result": "NO_IMPROVEMENT", "persistence": None, "probes": [{"intent_id": RO.intent_id(q), "facts": f} for q, f in probes]}})

    def domain(*made):
        state = {"admitted": source, "claims": {}, "first_studies": set(), "trials": {o["trial_id"]: t for t, o in made}, "outcomes": {o["trial_id"]: o for _t, o in made}}
        out = RC.closure(state, {"paused": [], "joint": []})
        assert out == RC.closure({**state, "outcomes": dict(reversed(state["outcomes"].items()))}, {"paused": [], "joint": []})
        return out, tuple(out[k] for k in ("with_matched_evidence", "measurements", "above_cost_and_one_cent"))
    good, bad = facts(net=0.4), facts(net=-0.3)
    out, counted = domain(study(1, y, bad, [(x, good)]), study(2, x, good))
    assert counted == (2, 3, 1) and out["unequal_measurements"] == [] and (out["nearest"]["point"], out["nearest"]["trial_id"]) == (x, "s1")
    assert domain(study(1, y, good, [(x, good), (z, good)]))[1] == (3, 3, 3)  # three points are three candidates
    assert domain(study(1, y, bad, [(x, bad)]), study(2, x, bad))[1] == (2, 3, 0)
    assert domain(study(1, y, bad, [(x, None)]), study(2, x, good))[1] == (2, 2, 1)  # a point without evidence is no measurement
    # Two different results for one point: the cautious one counts, wherever it stands, and both are shown.
    for first, second in ((good, bad), (bad, good)):
        out, counted = domain(study(1, y, facts(net=-5.0), [(x, first)]), study(2, x, second))
        assert counted == (2, 3, 0) and out["nearest"]["net_after_adverse_cents"] == -0.3
        shown, = out["unequal_measurements"]
        assert shown["intent_id"] == RO.intent_id(x) and shown["both_sides_of_the_hurdle"] is True
        assert [(m["trial_id"], m["kind"], m["net_after_adverse_cents"]) for m in shown["measured"]] == [("s1", "PROBE", first["net_after_adverse_cents"]), ("s2", "CHALLENGER", second["net_after_adverse_cents"])]
    out, counted = domain(study(1, y, bad, [(x, facts(net=0.4))]), study(2, x, facts(net=0.2)))
    assert counted == (2, 3, 1) and out["nearest"]["net_after_adverse_cents"] == 0.2 and out["unequal_measurements"][0]["both_sides_of_the_hurdle"] is False
    out, counted = domain(study(1, y, bad, [(x, facts(net=0.4, half=0.1))]), study(2, x, facts(net=0.4, half=0.9)))
    assert counted == (2, 3, 1) and out["nearest"]["trial_id"] == "s2"  # an equal mean stands with its wider interval
    # A measurement on another source is not evidence for this one.
    assert domain(study(1, y, bad, [(x, bad)]), study(2, x, good, where={RC.HF_SOURCE_ID: "c" * 64}))[1] == (2, 2, 0)
