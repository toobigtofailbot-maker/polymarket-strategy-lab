"""S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02 R002, R004, R005: discovery, bounded planning and matched comparison.

Every number here is a CONTROLLED_FIXTURE. It proves the rules, never a profit.
"""
from __future__ import annotations

from decimal import Decimal
import json
import math
from pathlib import Path
import random

import pytest

from src.data_layer.analytical_research import research_cycle as RC
from src.data_layer.analytical_research import research_optimization as RO

P, REPO = RO.point, Path(__file__).resolve().parents[3]
SPEC = REPO / "docs/wp_specs/S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02/wp_spec.json"


def refuses(code: str, call, *args, **kwargs) -> None:
    with pytest.raises(RO.CycleStop) as stop:
        call(*args, **kwargs)
    assert str(stop.value) == code


def facts(upper: float = 2.0, cost: float = 3.0, lower: float = 0.5, mean: float = 1.0, signals: int = 1000, priced: int = 1000) -> dict:
    return {"markout_upper_cents": upper, "round_trip_cost_cents": cost, "markout_lower_cents": lower, "gross_markout_cents": mean,
            "signals": signals, "priced_signals": priced}


def ran(p: dict, measured: dict | None = None, kind: str = "ORDINARY", result: str | None = None, falsified: bool = False, name: str = "") -> dict:
    return {"trial_id": name or RO.intent_id(p), "kind": kind, "point": p, "facts": measured, "result": result, "falsified": falsified}


def claimed(*items) -> dict:
    return {RO.intent_id(p): {"measured": m, "trial_id": "t"} for p, m in ((i, True) if "threshold" in i else i for i in items)}


def budget(joint: int = 0, first=(), **challengers) -> dict:
    return {"joint": joint, "challengers": challengers, "first": set(first)}


def planned(studies: list[dict], budgets: dict | None = None, extra: dict | None = None) -> dict:
    claims = {RO.intent_id(s["point"]): {"measured": s["facts"] is not None, "trial_id": "t"} for s in studies}
    return RO.plan(studies, {**claims, **(extra or {})}, budgets or budget())


def decision(plan: dict, mechanism: str = RO.PLAIN) -> tuple:
    row = next(d for d in plan["decisions"] if d["mechanism"] == mechanism)
    return row["decision"], row["code"]


# ------------------------------------------------------------------ R002

def test_mechanism_discovery_and_critique() -> None:
    # The frozen identity examples, name for name and value for value.
    examples = {e["example_id"]: e["input"] for e in json.loads(SPEC.read_text(encoding="utf-8"))["examples"]["items"]}
    assert len(examples) == 5
    for fields in examples.values():
        if "economic_intent_id" in fields:
            p = fields["parameters"]
            assert RO.intent_id(p) == fields["economic_intent_id"] and RO.MECHANISM[p["persistence"]] == fields["mechanism"]
        else:
            want = fields.pop("evaluation_id")
            assert RO.evaluation_id(**fields) == want
            refuses("EVALUATION_IDENTITY_INVALID", RO.evaluation_id, **dict(fields, note="x"))
    # Rounded study, old one-cent successor on one date, card, name and pilot all map to one economic intent.
    old = {"threshold": "0.7", "horizon_seconds": 60, "max_spread": "0.01", "dates": ["2026-11-19"], "successor_of": "x", "mode": "taker_markout"}
    assert RO.intent_id(RO.recorded_point(old)) == RO.intent_id(P("0.7", 60, "0.01")) != RO.intent_id(P("0.7", 60))
    assert len({RO.intent_id(P(t, h, s, d, m)) for t in RO.THRESHOLDS for h in RO.HORIZONS for s in RO.SPREADS for d in RO.DEPTHS for m in RO.MECHANISM}) == 432
    assert not RO.legal(P("0.5", 30)) and RO.legal(P("0.5", 30, "0.01")) and not RO.legal(P("0.5", True)) and not RO.legal(P("0.5", 60.0)) and not RO.legal(P("0.5", 60, 0.01))

    # Four open candidates: three cards after the first verified outcome, the fourth after the next one, in table order.
    names = [h["mechanism"] for h in RO.HYPOTHESES]
    assert names[0] == RO.PERSISTENT and len(names) == 4
    assert RO.emitted([]) == [] and RO.emitted([set(names)]) == names[:3] and RO.emitted([set(names)] * 2) == names == RO.emitted([set(names)] * 3)
    assert RO.emitted([set(names[1:]), set(names)]) == [*names[1:], names[0]]

    # Cards in the cycle: the state decides what is visible, blocked cards name the missing input, the next step and the trigger.
    state = RC.fold([])
    state["rules"], state["admitted"], state["pilot_id"] = RC.RULES, {RC.HF_SOURCE_ID: "s"}, "p1"

    def record(ordinal: int, p: dict, economics: dict | None, source: str = "s", reasons=("NO_SIGNAL_AT_FAMILY_LEVEL",)) -> None:
        key = f"t{ordinal}"
        state["trials"][key] = {"trial_id": key, "trial": {"lane": RC.LANE_HF, "kind": "ORDINARY", "card_id": key, "family": "f", "sources": {RC.HF_SOURCE_ID: source},
                                                           "parameters": {"threshold": p["threshold"], "horizon_seconds": p["horizon_seconds"]}}}
        state["outcomes"][key] = {"trial_id": key, "ordinal": ordinal, "outcome": "REJECTED", "reasons": list(reasons), "receipt_sha256": "0" * 64, "economics": economics}
        state["claims"][RO.intent_id(p)] = {"measured": economics is not None, "trial_id": key}
    episodes = [{"producer_type": "HUMAN_RESEARCH", "exact_scope": {"lane": lane}} for lane in ("basket", "wallet", "football")]

    def cards(found=episodes) -> list[dict]:
        return RC.hypothesis_cards(found, state, RC.optimization_plan(state))
    assert cards() == []
    record(1, P("0.7", 60), facts(), source="fixture")
    assert cards() == [] and RC.studies(state) == []  # an outcome of another source opens nothing
    record(1, P("0.7", 60), facts(lower=0.4))
    assert [c["mechanism"] for c in cards()] == names[:3]
    record(2, P("0.9", 60), facts(upper=1.0, lower=-0.1))
    made = cards()
    assert [c["mechanism"] for c in made] == names and [c["status"] for c in made] == ["TESTABLE", *["BLOCKED_PREREQUISITE"] * 3]
    assert all(set(c["contract"]) == set(RO.CONTRACT) for c in made)
    assert all(c["lane"] is None and c["prerequisite"] and c["next_step"] and c["contract"]["reopen_trigger"] for c in made[1:])
    assert made[0]["contract"]["parameters"] == P("0.7", 60, persistence="SAME_SIDE") and made[0]["contract"]["parent_evidence"] == ["t1"]
    assert [c["mechanism"] for c in cards([])] == names[:1] and cards(episodes[1:])[1]["mechanism"] == names[2]  # no finding, no card
    # A blocked card never takes a start, not even with its input present: there is no native evaluator.
    assert RC._eligible(made, state, {RC.HF_SOURCE_ID, "basket"}, list(RC.LANES)) == []
    record(1, P("0.7", 60), facts(lower=0.0))
    assert [c["mechanism"] for c in cards()] == names[1:]  # a lower bound of zero does not qualify

    # Typed proposals: one closed status each; text is stored, never run, and confidence is no field.
    typed = {"mechanism": RO.PLAIN, "parameters": P("0.9", 120, "0.02"), "source_cohort": "hf", "parent_evidence": ["t1"], "rationale": "a", "observable_features": ["b"],
             "expected_direction": "c", "assumptions": ["d"], "counter_evidence": [], "falsifier": "e", "control": "f", "capacity_limits": "g", "reopen_trigger": "h"}
    taken, opened = {RO.intent_id(P("0.7", 60))}, {RO.intent_id(P("0.9", 60))}

    def status(**change) -> tuple:
        got = RO.critique(dict(typed, **change), taken, opened, {RO.intent_id(P("0.3", 10))})
        return got["status"], got["detail"][0]
    assert status() == ("TESTABLE", "ONLY_THE_PLANNER_STARTS_STUDIES")
    assert status(rationale="another name", parameters=P("0.7", 60)) == ("DUPLICATE_ECONOMIC_INTENT", "INTENT_ALREADY_CLAIMED")
    assert status(parameters=P("0.9", 60)) == ("DUPLICATE_ECONOMIC_INTENT", "INTENT_ALREADY_OPEN")
    assert status(parameters=P("0.5", 30)) == ("REJECTED_EXACT_SCOPE", "EXECUTION_UNECONOMIC")
    assert status(parameters=P("0.3", 10)) == ("WATCH_FOR_MATERIAL_CHANGE", "POINT_FALSIFIED")
    assert status(mechanism="MOMENTUM") == ("BLOCKED_PREREQUISITE", "NO_NATIVE_EVALUATOR")
    short = {k: v for k, v in typed.items() if k not in ("falsifier", "control")}
    assert RO.critique(short, taken, opened) == {"status": "BLOCKED_PREREQUISITE", "detail": ["TYPED_FIELDS_MISSING", "falsifier", "control"], "intent_id": None}
    assert RO.critique(None, taken, opened)["detail"][1:] == list(RO.CONTRACT)
    for change in (dict(confidence="0.99"), dict(rationale=7), dict(rationale="x" * 401), dict(rationale="a\nb"), dict(assumptions="d"), dict(assumptions=["d"] * 9),
                   dict(parameters={"threshold": "0.9"}), dict(parameters=P("0.9", 120, persistence="SAME_SIDE")), dict(parameters=dict(P("0.9", 120), threshold=0.9))):
        refuses("PROPOSAL_INVALID", RO.critique, dict(typed, **change), taken, opened)
    refuses("PARAMETER_OUTSIDE_GRID", RO.critique, dict(typed, parameters=P("0.8", 120)), taken, opened)
    source = Path(RO.__file__).read_text(encoding="utf-8")
    assert not any(word in source for word in ("import os", "import subprocess", "import socket", "open(", "eval(", "exec(", "import time"))


# ------------------------------------------------------------------ R004

def test_bounded_parameter_rehabilitation(monkeypatch) -> None:
    wait, repair = "WAITING_FOR_VERIFIED_PILOT_EVIDENCE", "DATA_OR_EVAL_REPAIR_FIRST"
    good, weak = ran(P("0.7", 60), facts(upper=2.5, cost=3.0)), ran(P("0.9", 60), facts(upper=1.2, cost=3.0, lower=-0.2))
    # Before two verified outcomes nothing but ordinary points; without any matched evidence the evaluation is repaired first.
    for few in ([], [good]):
        plan = planned(few)
        assert {d["decision"] for d in plan["decisions"]} == {wait} and plan["joint"] == [] and len(plan["ordinary"]) == 15 - len(few)
    blind = planned([ran(P("0.7", 60)), ran(P("0.9", 60))])
    assert {d["decision"] for d in blind["decisions"]} == {repair} and blind["joint"] == [] and blind["ordinary"]
    assert decision(planned([good, ran(P("0.9", 60))])) == ("CHALLENGER", "TIGHTER_SPREAD")

    # Two measured studies: one lever at the parent with the most measured headroom, and the first persistence study at its point.
    plan = planned([weak, good])
    challenger, first = plan["joint"]
    row = plan["decisions"][0]
    assert (row["parent_trial_id"], row["lever"], row["measured_headroom_cents"], row["hypothetical_headroom_cents"]) == (good["trial_id"], "TIGHTER_SPREAD", -0.5, 1.5)
    assert [(a["role"], a["claim"], a["threshold"], a["horizon_seconds"], a["max_spread"]) for a in challenger["arms"]] == [
        ("CHALLENGER", "NEW", "0.7", 60, "0.01"), ("PARENT", "COMPARATOR", "0.7", 60, None), ("NEIGHBOR", "NEW", "0.9", 60, "0.01"), ("NEIGHBOR", "NEW", "0.7", 120, "0.01")]
    assert (first["mechanism"], first["first"], first["parent_trial_id"]) == (RO.PERSISTENT, True, good["trial_id"])
    assert [(a["role"], a["persistence"], a["claim"]) for a in first["arms"]] == [("CHALLENGER", "SAME_SIDE", "NEW"), ("PARENT", None, "COMPARATOR"), ("CONTROL", "NOT_SAME_SIDE", "NEW")]
    for joint in plan["joint"]:
        assert RO.check_claims(joint["arms"]) == joint["arms"] and planned([weak, good]) == plan
    # A measured neighbor returns as a comparator only; an unmeasured claimed one is skipped for the next legal step.
    side = P("0.9", 60, "0.01")
    known = planned([weak, good], extra=claimed(side))["joint"][0]["arms"][2]
    assert (known["claim"], known["reuse_reason"], known["threshold"]) == ("COMPARATOR", RO.REUSE[0], "0.9")
    assert planned([weak, good], extra=claimed((side, False)))["joint"][0]["arms"][2]["threshold"] == "0.5"
    corner = RO.build_arms(P("0.9", 120, "0.01"), P("0.9", 120), claimed(P("0.9", 120)), False)
    assert [(a["threshold"], a["horizon_seconds"]) for a in corner[2:]] == [("0.7", 120), ("0.9", 60)]  # downward at the edge
    assert [a["role"] for a in RO.build_arms(P("0.9", 120), P("0.7", 120), claimed(P("0.7", 120)), False)] == ["CHALLENGER", "PARENT", "NEIGHBOR"]
    # The gates of the parent: not falsified, not FRAGILE, a positive mean, matched evidence, never a neighbor.
    for bad in (dict(falsified=True), dict(result="FRAGILE"), dict(measured=facts(upper=2.5, mean=-0.1)), dict(kind="NEIGHBOR")):
        spoiled = ran(P("0.7", 60), **{"measured": facts(upper=2.5), **bad})
        assert next(d for d in planned([weak, spoiled])["decisions"] if d["mechanism"] == RO.PLAIN)["parent_trial_id"] == weak["trial_id"]

    # Each lever, first legal unclaimed one first, strictly in its direction.
    def chosen(p: dict, *taken, **measured) -> list[tuple]:
        return [(name, *(q[k] for k in RO.PARAMETERS if q[k] != p[k])) for name, q in RO.levers(p, facts(**measured), set(claimed(*taken)))]
    assert chosen(P("0.7", 60)) == [("TIGHTER_SPREAD", "0.01"), ("TIGHTER_SPREAD", "0.02"), ("LONGER_HOLDING", 120)]
    assert chosen(P("0.7", 60), P("0.7", 60, "0.01"))[0] == ("TIGHTER_SPREAD", "0.02")
    assert chosen(P("0.9", 120, "0.02")) == [("TIGHTER_SPREAD", "0.01")] and chosen(P("0.9", 120, "0.01")) == []
    assert chosen(P("0.9", 120), cost=1.0) == [] and chosen(P("0.9", 120), upper=0.9) == [] and chosen(P("0.9", 120), upper=1.0) == []
    assert chosen(P("0.9", 120), cost=1.0, priced=899) == [("DEEPER_BOOK", "100"), ("DEEPER_BOOK", "500")] and chosen(P("0.9", 120), cost=1.0, priced=900) == []
    assert chosen(P("0.9", 120, None, "500"), cost=1.0, priced=1) == []
    assert chosen(P("0.3", 30), cost=0.9) == [("LONGER_HOLDING", 60), ("LONGER_HOLDING", 120), ("HIGHER_THRESHOLD", "0.7"), ("HIGHER_THRESHOLD", "0.9")]  # never 0.5 at 30 s
    assert RO.headroom(facts(upper=2.0, cost=3.0)) == (-1.0, 1.0) and RO.headroom(facts(upper=2.0, cost=0.4)) == (1.6, 1.6)

    # Budgets: three challengers per mechanism, six joint studies per pilot, the first study of a mechanism exempt from the three once.
    three = planned([weak, good], budget(joint=3, **{RO.PLAIN: 3}))
    assert decision(three) == ("BUDGET_EXHAUSTED", "MECHANISM_BUDGET") and decision(three, RO.PERSISTENT) == ("CHALLENGER", "FIRST_MECHANISM_STUDY")
    six = planned([weak, good], budget(joint=6))
    assert {decision(six, m) for m in RO.MECHANISMS} == {("BUDGET_EXHAUSTED", "PILOT_JOINT_BUDGET")} and six["joint"] == [] and six["ordinary"]
    assert planned([weak, good], budget(first=[RO.PERSISTENT]))["decisions"][1]["code"] == "NO_USABLE_PARENT"  # used once: now it needs its own parent
    assert decision(planned([weak, good], extra=claimed((P("0.7", 60, persistence="SAME_SIDE"), False), (P("0.9", 60, persistence="SAME_SIDE"), False))), RO.PERSISTENT) == ("NO_CHANGE", "WATCH")

    # A local region is paused only when it is measured well, has no measured headroom and no lever; everything else stays open.
    dead = dict(upper=0.5, cost=3.0)
    region = [ran(P("0.7", 60), facts(**dead)), ran(P("0.9", 60), facts(**dead)), ran(P("0.7", 120), facts(**dead))]
    paused = planned(region)
    assert decision(paused) == ("SCOPE_PAUSED", None) and paused["ordinary"] and decision(paused, RO.PERSISTENT) == ("CHALLENGER", "FIRST_MECHANISM_STUDY")
    assert {(p["threshold"], p["horizon_seconds"]) for p in paused["paused"]} == {("0.5", 60), ("0.5", 120), ("0.7", 30), ("0.9", 30), ("0.9", 120)}
    assert ("0.3", 10) in {(p["threshold"], p["horizon_seconds"]) for p in paused["ordinary"]}
    assert decision(planned(region[:2])) == ("MEASURE_NEIGHBORHOOD", None) and planned(region[:2])["paused"] == []
    assert planned([region[1], region[2]])["paused"] == []  # two thresholds and two holding times, but only two studies
    measured_gain = ran(P("0.9", 120), facts(upper=4.0, cost=3.0, mean=-1.0))
    assert planned([*region, measured_gain])["paused"] == []  # positive measured headroom inside, though no parent
    line = [ran(P("0.7", h), facts(**dead)) for h in (30, 60, 120)]
    assert planned(line)["paused"] == []  # one threshold only
    corners = [ran(P(t, h), facts(**dead)) for t, h in (("0.3", 10), ("0.9", 120), ("0.3", 120))]
    assert planned(corners)["paused"] == []  # far apart: no neighborhood
    alive = [*region, ran(P("0.9", 30), facts(upper=4.0, cost=3.0, mean=-1.0))]
    assert {(p["threshold"], p["horizon_seconds"]) for p in planned(alive)["paused"]} == {("0.5", 60), ("0.5", 120), ("0.9", 120)}  # only around 0.7 at 120 s
    beside = [*region, ran(P("0.3", 30), facts(upper=4.0, cost=3.0, mean=-1.0))]
    assert ("0.5", 60) not in {(p["threshold"], p["horizon_seconds"]) for p in planned(beside)["paused"]}  # one step from positive headroom
    lever = [*region[:2], ran(P("0.7", 120), facts(upper=1.5, cost=3.0))]
    assert decision(planned(lever)) == ("CHALLENGER", "TIGHTER_SPREAD") and planned(lever)["paused"] == []  # a legal lever left
    # Nothing left: a reasoned NO_CHANGE.
    grid = [P(t, h) for t in RO.THRESHOLDS for h in RO.HORIZONS if (t, h) != RO.REJECTED]
    everything = [ran(p, facts(upper=0.5, mean=-1.0) if i < 2 else None) for i, p in enumerate(grid)]
    assert decision(planned(everything)) == ("NO_CHANGE", "NO_USABLE_PARENT") and planned(everything)["ordinary"] == []
    spent = [ran(p, facts(upper=0.5) if i < 2 else None) for i, p in enumerate(grid)]
    assert decision(planned(spent)) == ("NO_CHANGE", "NO_LEGAL_LEVER")
    # Space filling: the preregistered first point, then the farthest one from everything measured, ties by the old order.
    assert planned([])["ordinary"][0] == P("0.3", 10) and planned([ran(P("0.3", 10), facts(**dead))])["ordinary"][0] == P("0.9", 120)
    assert planned([ran(P("0.3", 10), facts(**dead)), ran(P("0.9", 120), facts(**dead))])["ordinary"][0] == P("0.3", 120)

    # The ledger holds the claims: forged, repeated, over budget or relabelled joint trials refuse, after a restart as well.
    source = {RC.HF_SOURCE_ID: "5" * 64}

    def start(ordinal: int, pilot: str = "p1") -> dict:
        return {"kind": "START", "ordinal": ordinal, "pilot_id": pilot, "pilot_sha256": pilot * 2, "rules": RC.RULES}

    def trial(state: dict, parameters: dict, pilot: str = "p1") -> dict:
        joint = "arms" in parameters
        card = {"card_id": RC.sha(RC.canonical([len(state["trials"]), pilot])), "family": "f", "lane": RC.LANE_HF, "parameters": parameters, "metric": "m", "holdout": "h",
                "required_sources": [RC.HF_SOURCE_ID], "origin": "PLANNED_STUDY" if joint else "NATIVE_DISCOVERY", "mechanism": parameters.get("mechanism")}
        made = RC.trial_record(card, state, {RC.HF_SOURCE_ID: {"verdict_sha256": "5" * 64}}, {"pilot_id": pilot, "cycle_budget_seconds": 60}, "2027-01-01T00:00:00Z", "a" * 64)
        return {"kind": "TRIAL", **made, "admitted": source}

    def outcome(entry: dict, *measured) -> dict:
        t = entry["trial"]
        lost = not measured
        comparison = None if lost or t["kind"] != "JOINT" else {"result": "NO_IMPROVEMENT", "persistence": None, "arms": [
            {"role": a["role"], "intent_id": a["intent_id"], "support": None} for a in t["parameters"]["arms"]]}
        return {"kind": "OUTCOME", "trial_id": entry["trial_id"], "outcome": "INCONCLUSIVE" if lost else "REJECTED", "reasons": ["INTERRUPTED" if lost else "NO_IMPROVEMENT"],
                "receipt_sha256": None if lost else "1" * 64, "paired_sha256": None if lost else "2" * 64, "joint_sha256": "3" * 64 if comparison else None, "cost": "UNKNOWN",
                "reconciled": lost, "at": "2027-01-01T00:00:00Z", "economics": None if lost else measured[0], "economics_code": "STUDY_NOT_REPORTED" if lost else None,
                "comparison": comparison, "allocation_sha256": RC.sha(RC.canonical(t["allocation"])) if t["kind"] == "JOINT" else None}
    ledger: list[dict] = []

    def cycle(parameters, *measured, pilot: str = "p1") -> dict:
        ledger.append(start(len(ledger), pilot))
        state = RC.fold(ledger)
        entry = trial(state, parameters(state) if callable(parameters) else parameters, pilot)
        ledger.append(dict(entry, ordinal=len(ledger)))
        ledger.append(dict(outcome(entry, *measured), ordinal=len(ledger)))
        ledger.append({"kind": "END", "ordinal": len(ledger), "start_ordinal": len(ledger) - 3})
        return RC.fold(ledger)

    def plain(t: str, h: int) -> dict:
        return {"threshold": t, "horizon_seconds": h, "dates": list(RC.HF_DATES), "mode": "taker_markout"}

    def joint(state: dict) -> dict:
        j = RC.optimization_plan(state)["joint"][0]
        return {"mode": RC.JOINT_MODE, "dates": list(RC.HF_DATES), **{k: j[k] for k in ("mechanism", "lever", "parent_trial_id", "arms")}}
    cycle(plain("0.7", 60), facts(upper=9.0))
    state = cycle(plain("0.3", 10), facts(lower=-1.0))
    assert [RC.optimization_plan(state)["decisions"][0]["lever"], state["exploratory"], state["studies"]] == ["TIGHTER_SPREAD", 0, 2]
    before = list(ledger)
    state = cycle(joint)  # interrupted: every new intent stays claimed
    allocation = ledger[-3]["trial"]["allocation"]
    assert allocation == {"nominal_alpha": "0.05/15", "prior_studies": 2, "new_intents": 3, "repeated_exposures": 1, "cumulative_nominal": "0.060000",
                          "familywise_control_claimed": False}
    assert (len(state["claims"]), state["exploratory"], state["exposures"], state["joint"], state["challengers"]) == (5, 3, 1, {"p1": 1}, {RO.PLAIN: 1})
    lost = {a["intent_id"] for a in ledger[-3]["trial"]["parameters"]["arms"] if a["claim"] == "NEW"}
    assert all(not state["claims"][i]["measured"] for i in lost)
    again = RC.optimization_plan(state)["joint"][0]
    assert (again["lever"], again["arms"][0]["max_spread"]) == ("TIGHTER_SPREAD", "0.02") and not lost & {a["intent_id"] for a in again["arms"]}

    def forged(position: int, change, base=None) -> None:
        copy = json.loads(json.dumps(base or ledger[:position + 1]))  # the claim itself refuses, not a later record
        change(copy[position]["trial"] if "trial" in copy[position] else copy[position])
        refuses("LEDGER_INVALID", RC.fold, copy)
    at = len(ledger) - 3
    for change in (dict(allocation=dict(allocation, cumulative_nominal="0.050000")), dict(allocation=dict(allocation, new_intents=0)),
                   dict(evidence_label="INDEPENDENT"), dict(falsifier="none"), dict(kind="ORDINARY"), dict(kind="OTHER"), dict(pilot_id="p9"), dict(extra=1), dict(sources={})):
        forged(at, lambda t, c=change: t.update(c))
    forged(at, lambda t: t.pop("allocation"))
    forged(at, lambda t: t["parameters"].update(dates=["2026-11-19"]))
    forged(at, lambda t: t["parameters"].update(lever="FIRST_MECHANISM_STUDY"))
    forged(at, lambda t: t["parameters"].update(mechanism=RO.PERSISTENT))
    forged(at, lambda t: t["parameters"].update(parent_trial_id="unknown"))
    forged(at, lambda t: t["parameters"]["arms"][2].update(claim="COMPARATOR", reuse_reason=RO.REUSE[0]))
    forged(at, lambda t: t.update(parameters=dict(t["parameters"], mechanism=RO.PERSISTENT), falsifier=RC.joint_falsifier(RO.PERSISTENT)))
    # The same intent under another card, pilot, name or as a plain study is refused; a second pilot resets nothing.
    repeat = ledger[at]["trial"]["parameters"]
    assert RO.intent_id(repeat["arms"][0]) in state["claims"]
    refuses("LEDGER_INVALID", cycle, repeat, pilot="p2")
    del ledger[at + 3:]
    refuses("LEDGER_INVALID", cycle, plain("0.7", 60), pilot="p2")
    del ledger[at + 3:]
    refuses("LEDGER_INVALID", cycle, plain("0.5", 30))
    del ledger[at + 3:]
    cycle(joint)
    state = cycle(joint, pilot="p2")
    assert state["challengers"] == {RO.PLAIN: 3} and state["joint"] == {"p1": 2, "p2": 1}
    plan = RC.optimization_plan(state)
    assert decision(plan) == ("BUDGET_EXHAUSTED", "MECHANISM_BUDGET") and [j["mechanism"] for j in plan["joint"]] == [RO.PERSISTENT]
    kept = len(ledger)

    def fourth(state: dict) -> dict:
        arms = RO.build_arms(P("0.7", 60, None, "100"), P("0.7", 60), state["claims"], False)
        return dict(joint(state), mechanism=RO.PLAIN, lever="DEEPER_BOOK", arms=arms)
    refuses("LEDGER_INVALID", cycle, fourth, pilot="p2")
    del ledger[kept:]
    state = cycle(joint, pilot="p2")
    assert state["first_studies"] == {RO.PERSISTENT} and state["challengers"] == {RO.PLAIN: 3}

    def second_first(state: dict) -> dict:
        arms = RO.build_arms(P("0.3", 10, persistence="SAME_SIDE"), P("0.3", 10), state["claims"], True)
        return {"mode": RC.JOINT_MODE, "dates": list(RC.HF_DATES), "mechanism": RO.PERSISTENT, "lever": "FIRST_MECHANISM_STUDY", "parent_trial_id": ledger[1]["trial_id"], "arms": arms}
    kept = len(ledger)
    refuses("LEDGER_INVALID", cycle, second_first, pilot="p2")
    del ledger[kept:]
    assert RC.fold(json.loads(json.dumps(ledger))) == state and before == ledger[:len(before)]
    unmeasured = next(i for i, c in state["claims"].items() if not c["measured"])

    def reused(state: dict) -> dict:
        j = RC.optimization_plan(dict(state, challengers={}))["joint"][0]
        old = next(a for e in ledger if e["kind"] == "TRIAL" and "arms" in e["trial"]["parameters"] for a in e["trial"]["parameters"]["arms"] if a["intent_id"] == unmeasured)
        arms = [*j["arms"][:2], dict(old, role="NEIGHBOR", claim="COMPARATOR", reuse_reason=RO.REUSE[0])]
        return {"mode": RC.JOINT_MODE, "dates": list(RC.HF_DATES), **{k: j[k] for k in ("mechanism", "lever", "parent_trial_id")}, "arms": arms}
    kept = len(ledger)
    monkeypatch.setattr(RO, "MAX_CHALLENGERS", 9)
    refuses("LEDGER_INVALID", cycle, reused, pilot="p2")  # claimed but never measured: no comparator
    del ledger[kept:]
    monkeypatch.undo()
    # Six joint starts of one pilot are the limit even with other mechanisms left; an earlier pilot does not count.
    crowded = RC.fold(ledger)
    crowded["joint"]["p2"] = 6
    assert RC.optimization_plan(crowded)["joint"] == [] and RC.optimization_plan(dict(crowded, pilot_id="p3"))["decisions"][0]["code"] == "MECHANISM_BUDGET"


# ------------------------------------------------------------------ R005

Z = 2.0


def receipt(rows: list[tuple], neighbors: list[list[tuple]] = (), control: dict | None = None, excluded: int = 0, persistence: str | None = None, **states) -> dict:
    """Pairs from rows (hour, common known, common active, USDC of the arm and of the parent, shares of both)."""
    pairs = [rows, *neighbors]
    arms = [("CHALLENGER", P("0.7", 60, "0.01", persistence=persistence)), ("PARENT", P("0.7", 60))]
    arms += [("NEIGHBOR", P("0.9", 60, "0.01")), ("NEIGHBOR", P("0.7", 120, "0.01"))][:len(neighbors)]
    arms += [("CONTROL", P("0.7", 60, "0.01", persistence="NOT_SAME_SIDE"))] if control is not None else []
    total = sum(r[1] for r in rows)
    base = {"excluded": excluded, "abstained": total - 300, "feature_missing": 0, "filtered": 0, "censored": 0, "unpriced_entry": 0, "unpriced_exit": 0, "priced": 300, **states}
    text = [[[h, n, x, *(str(v) for v in rest)] for h, n, x, *rest in p] for p in pairs]
    made = [{"role": role, "intent_id": RO.intent_id(p), **p, "states": dict(base), "hours": [[0, 150, "1.5", "0.1"], [1, 150, "1.6", "0.2"]]} for role, p in arms]
    if control is not None:
        made[-1].update(control)
    scenario = [total, 300, "0", "0", "0", "0"]
    return {"arms": made, "scheduled": total + excluded, "excluded": excluded,
            "pairs": [{"arm": i if i == 0 else i + 1, "hours": h, "half_depth": scenario, "delayed_entry": scenario} for i, h in enumerate(text)]}


def even(hours, arm: float, parent: float = 0.0, shares: int = 200, known: int = 10) -> list[tuple]:
    """Every hour: ``known`` common points, five of them active, with these USDC sums."""
    return [(h, known, 5, Decimal(str(arm)), Decimal(str(parent)), shares, shares) for h in hours]


def verdict(r: dict, digest: str = "00000000000000010" + "0" * 47) -> tuple:
    c = RO.compare(r, digest, Z)
    return c["result"], c["code"]


def test_robust_matched_comparison() -> None:
    # The hand example of the design: +6 on 200 shares and a filtered zero against +4 on 200 and -4 on 400 shares.
    two = RO.compare(receipt([(0, 2, 2, Decimal(6), Decimal(0), 200, 600)]), "0" * 64, Z)
    assert [Decimal(two["base"][k]) for k in ("challenger", "parent", "increment")] == [3, 0, 3]
    after = two["scenarios"]["ADVERSE_0.01"]  # one cent on each share: the sums are +4 and -6 USDC
    assert (Decimal(after["challenger"]) * 2, Decimal(after["parent"]) * 2) == (4, -6) and Decimal(two["break_even_fee_per_share"]) == Decimal("0.03")
    assert two["unit"] == "USDC_PER_INTENDED_100_USDC_DECISION" and set(two["scenarios"]) == {
        "ADVERSE_0.01", "ADVERSE_0.03", "FEE_0.0025", "FEE_0.005", "FEE_0.01", "HALF_DEPTH", "DELAYED_ENTRY"}
    assert two["base"]["common_known"] == 2 and two["parent_basis"].startswith("RECOMPUTED") and two["familywise_control_claimed"] is False

    long, wide = range(120), [even(range(120), 9), even(range(120), 8)]
    lead = receipt(even(long, 9), wide)
    assert verdict(lead) == ("LEAD_FOR_FRESH_DATA", None)
    result = RO.compare(lead, "0" * 64, Z)
    assert result["interval_99_approximate"] == [["0.90000000"] * 2, ["0.70000000"] * 2]  # 9/10 and (9 - 2)/10 USDC per decision
    # Support comes first, for a good and for a bad figure alike.
    for change, code in ((dict(priced=99), "ARM_PRICED_BELOW_100"), (dict(priced=300, unpriced_exit=300), "ARM_PRICED_MINORITY"), (dict(priced=300, unpriced_entry=300), "ARM_PRICED_MINORITY")):
        for own in (9, -9):
            assert verdict(receipt(even(long, own), wide, **change)) == ("INSUFFICIENT_EVIDENCE", code)
    assert verdict(receipt(even(long, 9), wide, unpriced_exit=299)) == ("LEAD_FOR_FRESH_DATA", None)
    thin = receipt(even(long, 9), wide)
    thin["arms"][1]["states"]["priced"] = 99
    assert verdict(thin) == ("INSUFFICIENT_EVIDENCE", "ARM_PRICED_BELOW_100")  # the parent needs it too
    # Both arms are adequate alone, but the points known for both are exactly half of the eligible ones.
    half = dict(lead, scheduled=2400)
    assert verdict(half) == ("INSUFFICIENT_EVIDENCE", "COMMON_COVERAGE_TOO_LOW") and verdict(dict(lead, scheduled=2399))[0] == "LEAD_FOR_FRESH_DATA"
    assert verdict(dict(lead, scheduled=2400, excluded=1))[0] == "LEAD_FOR_FRESH_DATA"  # excluded points are not eligible
    quiet = [(h, 10, 1 if h < 99 else 0, Decimal(9), Decimal(0), 200, 200) for h in long]
    assert verdict(receipt(quiet, wide)) == ("INSUFFICIENT_EVIDENCE", "COMMON_ACTIVE_BELOW_100")
    assert verdict(receipt([(h, 10, 1 if h < 100 else 0, *r[3:]) for h, r in zip(long, quiet)], wide))[0] == "LEAD_FOR_FRESH_DATA"
    # Not above the parent, or not above no trade after one cent per share; an equal figure is no improvement.
    for own, parent in ((3, 5), (5, 5), (1.9, 0), (2, 0), (-1, -5)):
        assert verdict(receipt(even(long, own, parent), wide)) == ("NO_IMPROVEMENT", None)
    # A supported neighbor that disagrees is FRAGILE, an unknown or missing one is only insufficient.
    assert verdict(receipt(even(long, 9), [wide[0], even(long, -1)])) == ("FRAGILE", None) == verdict(receipt(even(long, 9), [wide[0], even(long, 1.9)]))
    unknown = receipt(even(long, 9), wide)
    unknown["arms"][3]["states"]["priced"] = 50
    assert verdict(unknown) == ("INSUFFICIENT_EVIDENCE", "NEIGHBOR_UNKNOWN")
    unknown["pairs"][2]["hours"] = [[h, 10, 5, "-9", "0", "200", "200"] for h in long]
    assert verdict(unknown) == ("INSUFFICIENT_EVIDENCE", "NEIGHBOR_UNKNOWN")  # an opposite figure without support is no disagreement
    unknown["pairs"][1]["hours"] = [[h, 10, 5, "-9", "0", "200", "200"] for h in long]
    assert verdict(unknown) == ("FRAGILE", None) and verdict(receipt(even(long, 9))) == ("INSUFFICIENT_EVIDENCE", "NO_NEIGHBOR")

    # Blocks: 48 hours, 119 hours and a gap are too few; twenty in two runs are enough.
    def hours(chosen) -> dict:
        chosen = list(chosen)
        return receipt(even(chosen, 9, known=30), [even(chosen, 9, known=30)] * 2)
    for few in (range(48), range(119), [h for h in range(121) if h != 63]):
        c = RO.compare(hours(few), "0" * 64, Z)
        assert (c["result"], c["code"], c["missing_data"], c["interval_99_approximate"]) == ("INSUFFICIENT_EVIDENCE", "TOO_FEW_BLOCKS", "120_CONSECUTIVE_HOURS_OF_FRESH_DATA", None)
    assert verdict(hours([*range(60), *range(100, 160)]))[0] == "LEAD_FOR_FRESH_DATA"
    silent = receipt([r if r[0] != 63 else (63, 0, 0, Decimal(0), Decimal(0), 0, 0) for r in even(long, 9)], wide)
    assert verdict(silent) == ("INSUFFICIENT_EVIDENCE", "TOO_FEW_BLOCKS")  # an hour without a common known point breaks the run
    rng = random.Random(5)
    noisy = [(h, 10, 5, Decimal(str(round(2.4 + rng.gauss(0, 9), 6))), Decimal(0), 100, 100) for h in long]
    assert verdict(receipt(noisy, wide)) == ("INSUFFICIENT_EVIDENCE", "INTERVAL_INCLUDES_ZERO")
    # A gain over a losing parent alone is not enough: the challenger itself must stay above zero after one cent.
    shaky = [(h, 10, 5, own, own - 9, 100, 100) for h, _n, _x, own, *_ in noisy]
    assert verdict(receipt(shaky, wide)) == ("INSUFFICIENT_EVIDENCE", "INTERVAL_INCLUDES_ZERO")

    # The interval: repeatable, seeded by the receipt, weighted by opportunities, checked against a direct second computation.
    rows = [(h, 1 + h % 7, math.sin(h)) for h in long]
    low, high = RO.block_interval(rows, 7)
    assert (low, high) == RO.block_interval(rows[::-1], 7) != RO.block_interval(rows, 8)
    generator, draws = random.Random(7), []
    for _ in range(2000):
        picked = [int(generator.random() * 115) for _ in range(20)]
        flat = [rows[s + k] for s in picked for k in range(6)]
        draws.append(sum(r[2] for r in flat) / sum(r[1] for r in flat))
    draws.sort()
    assert (low, high) == pytest.approx((draws[9], draws[1990]), abs=1e-12)
    assert RO.block_interval([(h, 100, 0.0) if h < 114 else (h, 1, 1.0) for h in long], 3)[1] < 0.05  # not a mean of hourly means
    for bad in ([(0, 0, 1.0)], [(0, 1, math.inf)], [(0, 1, math.nan)]):
        refuses("BOOTSTRAP_INVALID", RO.block_interval, bad, 1)
    first, second = (RO.compare(receipt(noisy, wide), d * 64, Z)["interval_99_approximate"] for d in "12")
    assert first != second and first == RO.compare(receipt(noisy, wide), "1" * 64, Z)["interval_99_approximate"]

    # Persistence: only a supported point with clearly separated bounds is falsified; the control stays a description.
    flat_hours = {k: [[0, 150, str(v), "0"], [1, 150, str(v), "0"]] for k, v in (("high", 3.0), ("low", 1.5), ("down", -1.5), ("zero", 0.0))}

    def contrast(own: str, other: str, own_priced: int = 300, other_priced: int = 300) -> tuple:
        r = receipt(even(range(48), 9), control={"hours": flat_hours[other]}, persistence="SAME_SIDE")
        r["arms"][0]["hours"], r["arms"][0]["states"]["priced"], r["arms"][2]["states"]["priced"] = flat_hours[own], own_priced, other_priced
        c = RO.compare(r, "0" * 64, Z)
        assert (c["result"], c["code"]) == ("INSUFFICIENT_EVIDENCE", "NO_NEIGHBOR" if own_priced > 99 else "ARM_PRICED_BELOW_100")
        return c["persistence"]["status"], c["persistence"]["code"]
    assert contrast("high", "low") == ("DIAGNOSTIC_ONLY", None) and contrast("low", "high") == ("POINT_FALSIFIED", None) == contrast("low", "low")
    assert contrast("down", "down", 300, 50) == ("POINT_FALSIFIED", "CONTROL_TOO_THIN") == contrast("zero", "low", 300, 50)
    assert contrast("low", "high", 300, 50) == ("DIAGNOSTIC_ONLY", "CONTROL_TOO_THIN") and contrast("down", "high", 50) == ("DIAGNOSTIC_ONLY", "ARM_TOO_THIN")
    noisy_point = receipt(even(range(48), 9), control={"hours": flat_hours["high"]}, persistence="SAME_SIDE")
    noisy_point["arms"][0]["hours"] = [[0, 150, "-9", "0"], [1, 150, "9", "0"]]
    assert RO.compare(noisy_point, "0" * 64, Z)["persistence"]["status"] == "DIAGNOSTIC_ONLY" and lead["arms"][0]["persistence"] is None and result["persistence"] is None

    # The outcome of a joint trial: a lead is still only inconclusive, nothing here is ever promising, fees stay unknown.
    label = RC.EXPLORATORY
    assert RC.joint_outcome(result, None) == ("INCONCLUSIVE", ["LEAD_FOR_FRESH_DATA", label, "FEES_UNKNOWN"])
    assert RC.joint_outcome(dict(result, result="NO_IMPROVEMENT"), None)[0] == "REJECTED"
    assert RC.joint_outcome(dict(result, result="INSUFFICIENT_EVIDENCE", code="TOO_FEW_BLOCKS", persistence={"status": "POINT_FALSIFIED"}), None) == (
        "INCONCLUSIVE", ["INSUFFICIENT_EVIDENCE", "TOO_FEW_BLOCKS", "POINT_FALSIFIED", label, "FEES_UNKNOWN"])
    assert RC.joint_outcome(None, "JOINT_RECEIPT_MISSING") == ("INCONCLUSIVE", ["JOINT_RECEIPT_MISSING", label])
    assert all(name.startswith(("FEE_", "ADVERSE_")) or name in ("HALF_DEPTH", "DELAYED_ENTRY") for name in result["scenarios"]) and "fees" not in result


def joint_set(priced: int = 150, verdict: str = "SIGNAL_DEVELOPMENT_ONLY") -> tuple:
    """(trial id, trial, report, paired, joint) of one joint study, every receipt bound to the others (CONTROLLED_FIXTURE).

    Built from the SIDE27 witness of the integrity finding: the challenger earns less than its parent on the same points."""
    trial_id, card, plan = "1" * 64, "2" * 64, "3" * 64
    arms = [{"role": role, "intent_id": RO.intent_id(p), **p} for role, p in (("CHALLENGER", P("0.3", 60, "0.01")), ("PARENT", P("0.3", 60)))]
    trial = {"kind": "JOINT", "card_id": card, "family_size": 15, "parameters": {"dates": list(RO.DATES), "arms": arms}}
    protocol = RC.sha(RC.study_protocol(trial_id, trial, plan))
    bound = {"protocol_sha256": protocol, "plan_sha256": plan, "external_dataset_id": "fixture", "fees": "UNKNOWN"}
    study = {"card_id": card, "trial_id": trial_id, "threshold": "0.3", "horizon_seconds": 60, "evidence_label": RC.EXPLORATORY, "arms": arms, "min_signals": 100, "z": Z}
    gross = {"mean": 0.005} if priced else None
    report = {"command": "study", "study": study, "verdict": verdict,
              "test": {"signals_scored": 150, "signals_censored": 0, "mean_signed_markout": {"mean": 0.03}},
              "economics": {"100": {"adverse": {"0.01": -0.005 if priced else None}, "gross_per_share": gross, "depth_short_or_censored": 150 - priced}},
              "grid": {"scheduled_points": 1000, "valid_pairs": 1000}, "arm_filter": {"filtered": 0, "feature_missing": 0}, "universe_sha256": "4" * 64, **bound}
    states = dict.fromkeys(RO.STATES, 0)
    states.update(priced=priced, unpriced_exit=150 - priced, abstained=850)
    half = priced // 2
    hours = [[h, half, str(Decimal("0.03") * half), str(Decimal("0.005") * half)] for h in (1, 2)] if priced else []
    paired = {"schema_id": RC.PAIRED_SCHEMA_V2, "report_sha256": "", "notional_usdc": "100", "fill_rule": RO.FILL_RULE, "spread_rule": "maximum quoted spread 0.01",
              "opportunities_sha256": "5" * 64, "population": dict(states, scheduled=1000, scored=150), "hours": hours, "intent_id": arms[0]["intent_id"], **bound,
              **{k: study[k] for k in RC.PAIRED_STUDY}}
    known = 425 + half
    pair = [[h, known, half, str(half), str(2 * half), str(200 * half), str(200 * half)] for h in (1, 2)]
    scenario = [2 * known, priced, str(priced), str(2 * priced), str(200 * priced), str(200 * priced)]
    joint = {"schema_id": RO.JOINT_SCHEMA, "report_sha256": "", "card_id": card, "trial_id": trial_id, "dates": list(RO.DATES), "fill_rule": RO.FILL_RULE, "notional_usdc": "100",
             "universe_sha256": report["universe_sha256"], "scheduled": 1000, "excluded": 0, **bound,
             "arms": [{**a, "evaluation_id": RO.evaluation_id(trial_id=trial_id, role=a["role"], intent_id=a["intent_id"], protocol_version=3, protocol_sha256=protocol,
                                                              plan_sha256=plan, dates=list(RO.DATES), fill_rule=RO.FILL_RULE),
                       "states": dict(states), "points_sha256": "6" * 64, "hours": hours} for a in arms],
             "pairs": [{"arm": 0, "hours": pair, "half_depth": scenario, "delayed_entry": scenario}]}
    return trial_id, trial, report, paired, joint


def judged(base: tuple, on_paired=None, on_joint=None, lost=(), on_report=None) -> dict:
    trial_id, trial, report, paired, joint = json.loads(json.dumps(base))
    if on_report is not None:
        on_report(report)
    data = RC.canonical(report)
    paired["report_sha256"] = joint["report_sha256"] = RC.sha(data)
    for change, receipt in ((on_paired, paired), (on_joint, joint)):
        if change is not None:
            change(receipt)
    files = [None if name in lost else RC.canonical(r) for name, r in (("paired", paired), ("joint", joint))]
    out = RC.study_result(trial_id, trial, data, *files)
    assert (out["receipt_sha256"], out["paired_sha256"], out["joint_sha256"]) == (RC.sha(data), *(None if b is None else RC.sha(b) for b in files))  # always kept
    return out


def test_joint_receipts_are_one_evidence_set() -> None:
    sound = joint_set()
    control = judged(sound)
    assert (control["outcome"], control["comparison"]["result"], control["economics_code"]) == ("REJECTED", "NO_IMPROVEMENT", None) and control["economics"]["priced_signals"] == 150

    def broken(code: str, base: tuple = sound, **kw) -> None:
        got = judged(base, **kw)
        assert (got["outcome"], got["reasons"], got["economics"], got["economics_code"], got["comparison"]) == ("INCONCLUSIVE", [code, RC.EXPLORATORY], None, code, None)
    # Same hours and counts, foreign identity: nothing is concluded, neither for nor against the challenger.
    for key in ("report_sha256", "trial_id", "card_id", "protocol_sha256", "plan_sha256", "external_dataset_id", "fees", "intent_id", "threshold", "spread_rule", "fill_rule", "schema_id"):
        broken("PAIRED_EVIDENCE_INVALID", on_paired=lambda p, k=key: p.update({k: "9" * 64}))
    broken("PAIRED_EVIDENCE_INVALID", on_paired=lambda p: p.pop("fees"))
    broken("PAIRED_EVIDENCE_MISSING", lost=("paired",))
    broken("PAIRED_EVIDENCE_MISSING", lost=("paired", "joint"))
    # The matched evidence alone is valid here; without its joint receipt it supports nothing either.
    broken("JOINT_RECEIPT_MISSING", lost=("joint",))
    for key in ("report_sha256", "trial_id", "card_id", "protocol_sha256", "plan_sha256", "external_dataset_id", "universe_sha256", "fill_rule"):
        broken("JOINT_RECEIPT_INVALID", on_joint=lambda j, k=key: j.update({k: "9" * 64}))
    broken("JOINT_POPULATION_MISMATCH", on_joint=lambda j: j["arms"][1]["states"].update(abstained=849))
    broken("JOINT_CHALLENGER_MISMATCH", on_joint=lambda j: j["arms"][0]["hours"][0].__setitem__(2, "2.26"))
    # No figure can stop the cycle: beyond the decimal context, at the bound, not finite, or finer than the 12 places written.
    for amount in ("1e200", "1e1000000", "-1e1000000", "1e999999999", "1e15", "-1e15", "Infinity", "NaN", "1e-1000000", "-1e-1000000", "1e-13"):
        for i in (0, 1):
            broken("JOINT_RECEIPT_INVALID", on_joint=lambda j, a=amount, i=i: j["arms"][i]["hours"][0].__setitem__(2, a))
        for column in (3, 4, 5, 6):
            broken("JOINT_RECEIPT_INVALID", on_joint=lambda j, a=amount, c=column: [h.__setitem__(c, a) for h in j["pairs"][0]["hours"]])
        broken("JOINT_RECEIPT_INVALID", on_joint=lambda j, a=amount: j["pairs"][0]["half_depth"].__setitem__(4, a))
        broken("JOINT_RECEIPT_INVALID", on_joint=lambda j, a=amount: j["pairs"][0]["delayed_entry"].__setitem__(4, a))
    # The extremes that are allowed are computed, in every column at once.
    for amount in ("999999999999999.999999999999", "-999999999999999.999999999999", "1E-12", "-0.000000000001", "0E-12"):
        for columns in ((3,), (5,), (3, 5), (4, 6), (3, 4, 5, 6)):
            got = judged(sound, on_joint=lambda j, a=amount, cs=columns: [h.__setitem__(c, a) for h in j["pairs"][0]["hours"] for c in cs])
            assert got["comparison"] is not None and got["economics_code"] is None

    # Sound but thin is insufficient support, not corruption: it is still compared, and its counts stay visible.
    for priced, code, support in ((60, "PRICED_SAMPLE_TOO_SMALL", "ARM_PRICED_BELOW_100"), (0, "PRICED_SAMPLE_TOO_SMALL", "ARM_PRICED_BELOW_100")):
        got = judged(joint_set(priced))
        assert (got["outcome"], got["reasons"][:2], got["economics"], got["economics_code"]) == ("INCONCLUSIVE", ["INSUFFICIENT_EVIDENCE", support], None, code)
        assert got["comparison"]["arms"][0]["priced"] == priced and got["comparison"]["base"]["common_known"] == 850 + priced
    # Thinness never hides a foreign or inconsistent receipt, and an inadequate study is judged only on a sound set.
    broken("PAIRED_EVIDENCE_INVALID", joint_set(60), on_paired=lambda p: p.update(report_sha256="9" * 64))
    broken("PAIRED_POPULATION_MISMATCH", joint_set(60), on_paired=lambda p: p["hours"][0].__setitem__(3, "0.4"))
    broken("PAIRED_POPULATION_MISMATCH", joint_set(0), on_report=lambda r: r["economics"]["100"].update(gross_per_share={"mean": 0.005}))
    broken("PAIRED_COST_NOT_POSITIVE", joint_set(60), on_paired=lambda p: p["hours"].__setitem__(slice(None), [[1, 30, "0", "0.15"], [2, 30, "1.8", "0.15"]]))
    broken("PAIRED_EVIDENCE_INVALID", joint_set(60), on_report=lambda r: r["study"].update(z=0.0))
    inadequate = joint_set(verdict="INADEQUATE_DATA")
    got = judged(inadequate)
    assert (got["outcome"], got["reasons"], got["economics_code"], got["comparison"]) == ("NOT_TESTABLE", ["INADEQUATE_DATA"], "STUDY_NOT_ADEQUATE", None)
    broken("JOINT_RECEIPT_MISSING", inadequate, lost=("joint",))


# ------------------------------------------------------------------ S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01 R003

def directed(studies: list[dict], budgets: dict | None = None, extra: dict | None = None) -> dict:
    claims = {RO.intent_id(s["point"]): {"measured": s["facts"] is not None, "trial_id": "t"} for s in studies}
    return RO.plan(studies, {**claims, **(extra or {})}, budgets or budget(), directed=True)


def search(plan: dict, mechanism: str = RO.PLAIN) -> dict:
    return next(d for d in plan["decisions"] if d["mechanism"] == mechanism)["search"]


def challenger(plan: dict, mechanism: str = RO.PLAIN) -> dict:
    return next(j for j in plan["joint"] if j["mechanism"] == mechanism)["arms"][0]


def test_bundled_evidence_directed_search() -> None:
    assert RO.grid_distance(P("0.3", 10), P("0.9", 120, "0.01", "500", RO.NOT_SAME)) == 3 + 3 + 2 + 2 + 2 and RO.grid_distance(P("0.5", 60), P("0.5", 60)) == 0
    # The first feasible lever still decides. Within it, the point far from every measured one replaces the nearest repeat.
    poor = facts(upper=2.0, cost=3.0)
    history = [ran(P("0.7", 10), poor, name="a"), ran(P("0.7", 10, "0.01"), facts(upper=0.5, cost=0.8), "CHALLENGER", name="b")]
    old, new = planned(history), directed(history)
    got = search(new)
    assert challenger(old)["max_spread"] == "0.02" == challenger(new)["max_spread"]  # one point is left in that lever
    assert (got["parent_trial_id"], got["selected_reason"], [c["distance"] for c in got["candidates"]]) == ("a", "ONLY_FEASIBLE_CHANGE", [1])
    far = [ran(P("0.7", 30), facts(upper=2.0, cost=0.9), name="a"), ran(P("0.7", 60, "0.01"), facts(upper=0.1, cost=0.8), "CHALLENGER", name="b"),
           ran(P("0.9", 60), facts(upper=0.1, cost=0.8), name="c")]
    old, new = planned(far), directed(far)
    got = search(new)
    assert decision(old) == decision(new) == ("CHALLENGER", "LONGER_HOLDING")
    assert challenger(old)["horizon_seconds"] == 60
    assert challenger(new)["horizon_seconds"] == 120
    assert [(c["lever"], c["distance"]) for c in got["candidates"]] == [("LONGER_HOLDING", 2), ("LONGER_HOLDING", 1)]
    assert got["selected_reason"] == "FARTHEST_FROM_MEASURED_POINTS" and got["selected_intent_id"] == RO.intent_id(P("0.7", 120))
    assert got["baseline"] == {"parent_trial_id": "a", "lever": "LONGER_HOLDING", "intent_id": RO.intent_id(P("0.7", 60))}
    # Every other one-lever change of that parent is named once with one closed reason.
    reasons = {(r["lever"], r["reason"]) for r in got["removed"]}
    assert reasons == {("LONGER_HOLDING", "CLOSER_TO_MEASURED_POINTS"), ("TIGHTER_SPREAD", "LEVER_CONDITION_NOT_MET"), ("DEEPER_BOOK", "LEVER_CONDITION_NOT_MET"),
                       ("HIGHER_THRESHOLD", "LATER_LEVER")}
    ids = [c["intent_id"] for c in got["candidates"][:1]] + [r["intent_id"] for r in got["removed"]]
    assert len(set(ids)) == len(ids) == 2 + 2 + 2 + 1
    assert got["budgets"] == {"joint_starts": 0, "joint_limit": 6, "challenger_starts": 0, "challenger_limit": 3}
    # Equal distance keeps the declared order; no measured point of a new mechanism keeps it as well.
    tie = [ran(P("0.7", 10), facts(upper=2.0, cost=3.0), name="a"), ran(P("0.3", 120), None, name="b")]
    assert search(directed(tie))["selected_reason"] == "FARTHEST_FROM_MEASURED_POINTS" and search(directed(tie), RO.PERSISTENT)["candidates"][0]["distance"] is None
    even_ = [ran(P("0.3", 60), facts(upper=2.0, cost=0.9), name="a"), ran(P("0.9", 60), facts(upper=0.1, cost=0.8), name="b")]
    middle = search(directed(even_, extra={RO.intent_id(P("0.3", 120)): {"measured": False, "trial_id": "x"}}))
    assert [(c["lever"], c["distance"]) for c in middle["candidates"]] == [("HIGHER_THRESHOLD", 1), ("HIGHER_THRESHOLD", 1)][:len(middle["candidates"])]
    assert middle["selected_reason"] == "EQUAL_DISTANCE_DECLARED_ORDER" and middle["selected_intent_id"] == RO.intent_id(P("0.5", 60))
    # Verified support comes before a larger but thin figure; between supported parents the measured headroom decides.
    thin = [ran(P("0.7", 10), facts(upper=9.0, cost=3.0, signals=1000, priced=99), name="thin"), ran(P("0.3", 60), facts(upper=2.0, cost=3.0), name="low"),
            ran(P("0.3", 10), facts(upper=2.5, cost=3.0), name="high")]
    assert search(directed(thin))["parent_trial_id"] == "high" and search(directed(thin))["baseline"]["parent_trial_id"] == "thin"
    assert search(directed(thin))["other_parents"] == [{"trial_id": "low", "reason": "LOWER_RANKED_PARENT"}, {"trial_id": "thin", "reason": "LOWER_RANKED_PARENT"}]
    # The gates are the ones of the previous rules: too little evidence, damaged receipts, budgets, a fragile or falsified parent.
    assert decision(directed([ran(P("0.7", 10), poor)])) == ("WAITING_FOR_VERIFIED_PILOT_EVIDENCE", None)
    assert decision(directed([ran(P("0.7", 10)), ran(P("0.3", 10))])) == ("DATA_OR_EVAL_REPAIR_FIRST", None)
    assert decision(directed(far, budget(joint=6)))[0] == decision(directed(far, budget(**{RO.PLAIN: 3})))[0] == "BUDGET_EXHAUSTED"
    for change in (dict(result="FRAGILE"), dict(falsified=True), dict(facts=facts(mean=-1.0))):
        lost = [dict(far[0], **change), dict(far[1], facts=facts(mean=-1.0)), dict(far[2], facts=facts(mean=-1.0))]
        assert search(directed(lost))["selected_intent_id"] is None and decision(directed(lost)) == decision(planned(lost))

    # Frozen comparison with the previous planner over many recorded histories: same gates, levers and number of starts, no
    # repeated intent, never a nearer point, and more distinct reach in total. It says nothing about profit.
    rng, gain, wider = random.Random(20261223), 0, 0
    grid = [P(t, h, s) for t in RO.THRESHOLDS for h in RO.HORIZONS for s in RO.SPREADS if RO.legal(P(t, h, s))]
    for _ in range(300):
        chosen = rng.sample(grid, rng.randint(2, 8))
        past = [ran(p, facts(upper=rng.choice((0.4, 1.5, 3.5)), cost=rng.choice((0.8, 2.0, 3.0)), mean=rng.choice((-0.5, 1.0)), priced=rng.choice((950, 700))),
                    "ORDINARY" if p["max_spread"] is None else "CHALLENGER") for p in chosen]
        a, b = planned(past), directed(past)
        assert [decision(a, m) for m in RO.MECHANISMS] == [decision(b, m) for m in RO.MECHANISMS] and len(a["joint"]) == len(b["joint"])
        assert (a["ordinary"], a["paused"]) == (b["ordinary"], b["paused"]) and directed(past) == b
        for x, y in zip(sorted(a["joint"], key=lambda j: j["mechanism"]), sorted(b["joint"], key=lambda j: j["mechanism"])):
            assert (x["mechanism"], x["lever"], x["parent_trial_id"], x["headroom"]) == (y["mechanism"], y["lever"], y["parent_trial_id"], y["headroom"])
            RO.check_claims(y["arms"])
            assert y["arms"][0]["intent_id"] not in {RO.intent_id(p) for p in chosen}
            if x["mechanism"] == RO.PLAIN:
                near, reach = (min(RO.grid_distance({k: j["arms"][0][k] for k in RO.PARAMETERS}, p) for p in chosen) for j in (x, y))
                assert reach >= near
                gain, wider = gain + reach - near, wider + (reach > near)
        for d in b["decisions"]:
            assert len(d["search"]["candidates"]) <= RO.MAX_LISTED and "search" not in planned(past)["decisions"][0]
    assert wider > 20 and gain >= wider

    # The previous rules stay exactly as they were: the ledger's rule name decides, and only version 2 records a search.
    state = RC.fold([])
    state["admitted"], state["pilot_id"] = {RC.HF_SOURCE_ID: "s"}, "p1"
    for rules, has in ((RC.RULES, False), (RC.RULES_V2, True)):
        state["rules"] = rules
        assert all(("search" in d) is has for d in RC.optimization_plan(state)["decisions"])
        assert RC.discovery(state, [], RC.optimization_plan(state))["rules"] == rules
