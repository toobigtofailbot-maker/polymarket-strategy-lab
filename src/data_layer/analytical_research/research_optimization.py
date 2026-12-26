"""Pure discovery, planning and comparison rules of the research cycle (S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02).

No file, clock, process or network access. ``research_cycle.py`` keeps records, fold and outcome mapping and calls in
here for: the legal parameter domain and arm validation, the economic intent of a hypothesis (its identity for
duplicates and budgets), the closed hypothesis table, the bounded planner over recorded evidence, and the comparison
of the arms of one joint receipt. Nothing here starts a study, reads data, approves or promotes anything.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import random
import re


class CycleStop(Exception):
    """Closed refusal: the message is the stable code only."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise CycleStop(code)


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ legal domain and identities

THRESHOLDS = ("0.3", "0.5", "0.7", "0.9")
HORIZONS = (10, 30, 60, 120)
REJECTED = ("0.5", 30)
DATES = ("2026-11-18", "2026-11-19")
SPREADS = (None, "0.02", "0.01")  # loosest first: a later entry is strictly tighter
DEPTHS = (None, "100", "500")  # displayed USDC at the best entry price; a later entry is strictly deeper
SAME, NOT_SAME = "SAME_SIDE", "NOT_SAME_SIDE"
PLAIN, PERSISTENT, CONTROL_MECHANISM = "DISPLAYED_IMBALANCE", "PERSISTENT_DISPLAYED_IMBALANCE", "NONPERSISTENT_CONTROL"
MECHANISM = {None: PLAIN, SAME: PERSISTENT, NOT_SAME: CONTROL_MECHANISM}
MECHANISMS = (PLAIN, PERSISTENT)  # the ones with a native evaluator that may be parents
PARAMETERS = ("threshold", "horizon_seconds", "max_spread", "min_entry_notional", "persistence")
COHORT = {"dataset_revision": "16f1ba8d8073d4eba275d75d71d81392d3e9e7c7", "development_dates": list(DATES)}
MODELS = {"cost_model": "DISPLAYED_SPREAD_FEES_UNKNOWN", "feature_model": "TOP_IMBALANCE_30S_GRID_5S_FRESH",
          "fill_model": "TAKER_100_USDC_DISPLAYED_DEPTH"}
ROLES = (("CHALLENGER", "PARENT"), ("CHALLENGER", "PARENT", "NEIGHBOR"), ("CHALLENGER", "PARENT", "NEIGHBOR", "NEIGHBOR"),
         ("CHALLENGER", "PARENT", "CONTROL"))
ARM_KEYS = frozenset({"role", "intent_id", *PARAMETERS})
CLAIM_KEYS = ARM_KEYS | {"claim", "reuse_reason"}
REUSE = ("ALIGNED_COMPARATOR", "PARENT_RECOMPUTED_UNDER_EXACT_FILL")  # neighbor or control, parent
FILL_RULE = "EXACT"
PROTOCOL_VERSION = 3
PROTOCOL_VERSION_PROBES = 4  # version 3 plus measured-only points after the compared arms; only rule set 3 plans one
PROMOTION, PROMOTED = "PROMOTED_PROBE", "MEASURED_PROBE_COMPARED_ONCE"
PROBE, MAX_PROBES = "PROBE", 416  # every point of the domain that is not a plain grid point


def point(threshold: str, horizon: int, spread: str | None = None, depth: str | None = None, persistence: str | None = None) -> dict:
    return dict(zip(PARAMETERS, (threshold, horizon, spread, depth, persistence)))


def legal(p: dict) -> bool:
    """Inside the closed domain and not the rejected plain point; a boolean or float never passes as a listed value."""
    return (type(p["horizon_seconds"]) is int and p["horizon_seconds"] in HORIZONS and p["threshold"] in THRESHOLDS
            and all(v is None or type(v) is str for v in (p["max_spread"], p["min_entry_notional"], p["persistence"]))
            and p["max_spread"] in SPREADS and p["min_entry_notional"] in DEPTHS and p["persistence"] in MECHANISM
            and {k: p[k] for k in PARAMETERS} != point(*REJECTED))


def domain() -> list[dict]:
    """Every point of the closed domain in one fixed order, the rejected one included."""
    return [point(t, h, s, d, k) for k in MECHANISM for t in THRESHOLDS for h in HORIZONS for s in SPREADS for d in DEPTHS]


def ordinary(p: dict) -> bool:
    """A plain grid point. Only its own study can qualify it, so no other study takes it as a mere measured point."""
    return p["max_spread"] is p["min_entry_notional"] is p["persistence"] is None


def intent_id(p: dict) -> str:
    """The economic intent. Names, origin, dates, protocol, pilot and fill rounding are not part of it."""
    return sha(canonical({"cohort": COHORT, **MODELS, "mechanism": MECHANISM[p["persistence"]],
                          "parameters": {k: p[k] for k in PARAMETERS}}))


def recorded_point(parameters: dict) -> dict:
    """The economic parameters of an ordinary, version 1 or version 2 study card."""
    return point(parameters["threshold"], parameters["horizon_seconds"], parameters.get("max_spread"))


def evaluation_id(**fields: object) -> str:
    """Binds a receipt to one arm of one run; it gives no research credit."""
    _require(set(fields) == {"dates", "fill_rule", "intent_id", "plan_sha256", "protocol_sha256", "protocol_version", "role",
                             "trial_id"}, "EVALUATION_IDENTITY_INVALID")
    return sha(canonical(fields))


def probes(arms: list[dict]) -> int:
    """How many measured-only points a study carries; they are always its last arms."""
    return sum(a["role"] == PROBE for a in arms)


def protocol_version(arms: list[dict]) -> int:
    """Version 4 only for what version 3 does not know: measured-only points, or a challenger that was one before."""
    return PROTOCOL_VERSION_PROBES if probes(arms) or arms[0].get("claim", "NEW") != "NEW" else PROTOCOL_VERSION


def check_arms(arms: object, keys: frozenset = ARM_KEYS) -> list[dict]:
    """The arms of one joint study: closed fields, roles, legal values, recomputed identities, no duplicate."""
    _require(type(arms) is list and all(type(a) is dict and set(a) == keys for a in arms)
             and all(type(a["role"]) is str for a in arms), "ARMS_INVALID")
    compared = arms[:len(arms) - probes(arms)]
    _require(tuple(a["role"] for a in compared) in ROLES and len(arms) - len(compared) <= MAX_PROBES
             and not any(ordinary(a) for a in arms[len(compared):]), "ARMS_INVALID")
    for a in arms:
        try:
            ok = legal(a)
        except TypeError:
            ok = False
        _require(ok, "EXACT_REJECTED_HYPOTHESIS" if {k: a[k] for k in PARAMETERS} == point(*REJECTED) else "PARAMETER_OUTSIDE_GRID")
        _require(a["role"] == PROBE or (a["persistence"] == NOT_SAME) == (a["role"] == "CONTROL"), "ARMS_INVALID")
        _require(a["intent_id"] == intent_id(a), "ARMS_INVALID")
    _require(len({a["intent_id"] for a in arms}) == len(arms), "ARMS_DUPLICATE")
    return arms


def _reuse(role: str) -> str:
    return PROMOTED if role == "CHALLENGER" else REUSE[role == "PARENT"]


def check_claims(arms: object) -> list[dict]:
    """The frozen arms of a protocol or trial: also who is a new claim and why a measured intent is used again."""
    check_arms(arms, CLAIM_KEYS)
    _require((arms[0]["claim"] == "NEW" or arms[0]["reuse_reason"] == PROMOTED) and arms[1]["claim"] == "COMPARATOR"
             and all(a["claim"] == "NEW" for a in arms if a["role"] == PROBE)
             and all((a["claim"], a["reuse_reason"]) in (("NEW", None), ("COMPARATOR", _reuse(a["role"]))) for a in arms), "ARMS_INVALID")
    return arms


# ------------------------------------------------------------------ hypotheses

CONTRACT = ("mechanism", "parameters", "source_cohort", "parent_evidence", "rationale", "observable_features", "expected_direction",
            "assumptions", "counter_evidence", "falsifier", "control", "capacity_limits", "reopen_trigger")
STATUSES = ("TESTABLE", "BLOCKED_PREREQUISITE", "DUPLICATE_ECONOMIC_INTENT", "REJECTED_EXACT_SCOPE", "WATCH_FOR_MATERIAL_CHANGE")
MAX_NEW_CARDS = 3
MAX_TEXT = 400


def _hypothesis(mechanism: str, rationale: str, features: list[str], direction: str, assumptions: list[str], falsifier: str,
                control: str, capacity: str, reopen: str, missing: str | None, next_step: str | None, lane: str | None) -> dict:
    return {"mechanism": mechanism, "rationale": rationale, "observable_features": features, "expected_direction": direction,
            "assumptions": assumptions, "falsifier": falsifier, "control": control, "capacity_limits": capacity,
            "reopen_trigger": reopen, "missing": missing, "next_step": next_step, "lane": lane}


LEVER_FALSIFIER = "the increment over the parent, or the result after 1 cent per share, is not above zero on common known points"

# Code-owned and closed. ``lane`` names the adopted finding that opens a row; the first row opens from ordinary studies.
HYPOTHESES = (
    _hypothesis(PERSISTENT, "a quote that stays one-sided reflects waiting demand, a single one may be noise",
                ["top-of-book imbalance now", "top-of-book imbalance 30 s earlier"], "signed midpoint move with the heavier side",
                ["30 s persistence is visible in fresh snapshots", "fees unknown"],
                "the supported signed markout is not above zero or not above the control", "same signal without persistence",
                "100 USDC at displayed depth", "new source cohort or a changed feature definition",
                "ORDINARY_MATCHED_STUDY_WITH_POSITIVE_LOWER_MARKOUT", "continue the ordinary studies", None),
    _hypothesis("LINKED_COMPLEMENT_CONTRACTS", "legs of one event that together cost less than their payout repay the difference",
                ["executable prices of all legs at one instant"], "sum of all legs after fees below the payout",
                ["all legs fill together"], "no leg set stays below the payout after verified fees", "same legs at shuffled instants",
                "smallest displayed leg", "a synchronized all-leg source and verified fee facts are admitted",
                "SYNCHRONIZED_ALL_LEG_PRICES_VERIFIED_FEES_AND_EVALUATOR", "obtain verified fee facts", "basket"),
    _hypothesis("PUBLIC_WALLET_FLOW_DECAY", "flow of informed accounts may move prices for a short time after it is public",
                ["public wallet activity as of its publication", "executable prices after it"], "price move with the flow, decaying",
                ["publication time is known"], "matched copies do not beat unmatched controls after cost", "unmatched trades at equal times",
                "displayed depth after publication", "an as-of activity feed joined to executable prices is admitted",
                "AS_OF_ACTIVITY_JOINED_TO_EXECUTABLE_PRICES_AND_EVALUATOR", "extend the matched on-chain sample", "wallet"),
    _hypothesis("SPORTS_RESOLUTION_RULE_DISCREPANCY", "a price may reflect the common reading of a rule, not its text",
                ["rule text as of the decision", "independent result source"], "price moves toward the rule-text value",
                ["rule text is stable"], "no price difference against matched ordinary rules", "markets with ordinary rules",
                "displayed depth before the event", "join coverage and rule texts as of decision time are admitted",
                "JOIN_COVERAGE_RULE_TEXTS_AS_OF_DECISION_AND_EVALUATOR", "raise the join coverage of the admitted results", "football"),
)


BY_MECHANISM = {h["mechanism"]: h for h in HYPOTHESES}


def emitted(present_by_outcome: list[set]) -> list[str]:
    """Which hypotheses are visible after each verified outcome: at most three new ones each time, the rest later."""
    seen: list[str] = []
    for present in present_by_outcome:
        seen += [h["mechanism"] for h in HYPOTHESES if h["mechanism"] in present and h["mechanism"] not in seen][:MAX_NEW_CARDS]
    return seen


def critique(proposal: object, claimed: set, open_intents: set, falsified: set = frozenset()) -> dict:
    """One closed status for a typed specialist proposal. Its text is only stored, never run, and no confidence score exists."""
    fields = proposal if type(proposal) is dict else {}
    missing = [k for k in CONTRACT if k not in fields]
    if missing:
        return {"status": "BLOCKED_PREREQUISITE", "detail": ["TYPED_FIELDS_MISSING", *missing], "intent_id": None}
    _require(set(fields) == set(CONTRACT), "PROPOSAL_INVALID")
    texts = [fields[k] for k in ("mechanism", "source_cohort", "rationale", "expected_direction", "falsifier", "control", "capacity_limits", "reopen_trigger")]
    for k in ("parent_evidence", "observable_features", "assumptions", "counter_evidence"):
        _require(type(fields[k]) is list and len(fields[k]) <= 8, "PROPOSAL_INVALID")
        texts += fields[k]
    _require(all(type(t) is str and 0 < len(t) <= MAX_TEXT and t.isprintable() for t in texts), "PROPOSAL_INVALID")
    p = fields["parameters"]
    if fields["mechanism"] not in MECHANISMS:
        return {"status": "BLOCKED_PREREQUISITE", "detail": ["NO_NATIVE_EVALUATOR"], "intent_id": None}
    _require(type(p) is dict and set(p) == set(PARAMETERS) and all(v is None or type(v) in (str, int) for v in p.values())
             and MECHANISM.get(p["persistence"]) == fields["mechanism"], "PROPOSAL_INVALID")
    if p == point(*REJECTED):
        return {"status": "REJECTED_EXACT_SCOPE", "detail": ["EXECUTION_UNECONOMIC"], "intent_id": None}
    _require(legal(p), "PARAMETER_OUTSIDE_GRID")
    own = intent_id(p)
    status, detail = ("WATCH_FOR_MATERIAL_CHANGE", ["POINT_FALSIFIED"]) if own in falsified else (
        "DUPLICATE_ECONOMIC_INTENT", ["INTENT_ALREADY_CLAIMED" if own in claimed else "INTENT_ALREADY_OPEN"]) if own in claimed | open_intents else (
        "TESTABLE", ["ONLY_THE_PLANNER_STARTS_STUDIES"])
    return {"status": status, "detail": detail, "intent_id": own}


# ------------------------------------------------------------------ planner

MAX_CHALLENGERS = 3  # per mechanism on the unchanged cohort, over all pilots
MAX_JOINT = 6  # per pilot
OPTIMISTIC_COST_CENTS = 1.0  # a planning assumption: the round trip at a one cent spread, never a measured cost
MAX_UNPRICED = 0.1


def headroom(facts: dict) -> tuple[float, float]:
    """(measured, HYPOTHETICAL) cents per share. The second only ranks one diagnostic; it closes nothing."""
    upper, cost = facts["markout_upper_cents"], facts["round_trip_cost_cents"]
    return round(upper - cost, 4), round(upper - min(cost, OPTIMISTIC_COST_CENTS), 4)


def _one_lever_changes(p: dict, facts: dict) -> list[tuple[str, dict, bool]]:
    """Every one-lever change in the declared order, each strictly in its direction, and whether its evidence condition holds."""
    measured, hypothetical = headroom(facts)
    open_cost = hypothetical > 0
    table = (("TIGHTER_SPREAD", "max_spread", SPREADS[SPREADS.index(p["max_spread"]) + 1:][::-1], open_cost and facts["round_trip_cost_cents"] > OPTIMISTIC_COST_CENTS),
             ("DEEPER_BOOK", "min_entry_notional", DEPTHS[DEPTHS.index(p["min_entry_notional"]) + 1:],
              open_cost and facts["signals"] - facts["priced_signals"] > MAX_UNPRICED * facts["signals"]),
             ("LONGER_HOLDING", "horizon_seconds", HORIZONS[HORIZONS.index(p["horizon_seconds"]) + 1:], open_cost),
             ("HIGHER_THRESHOLD", "threshold", THRESHOLDS[THRESHOLDS.index(p["threshold"]) + 1:], measured > 0))
    return [(name, dict(p, **{key: v}), holds) for name, key, values, holds in table for v in values]


def levers(p: dict, facts: dict, claimed: set) -> list[tuple[str, dict]]:
    """Every legal unclaimed one-lever change, first choice first, each strictly in its direction."""
    return [(name, q) for name, q, holds in _one_lever_changes(p, facts) if holds and legal(q) and intent_id(q) not in claimed]


def _cell(p: dict) -> tuple[int, int]:
    return THRESHOLDS.index(p["threshold"]), HORIZONS.index(p["horizon_seconds"])


def _near(p: dict, q: dict) -> bool:
    return all(abs(a - b) <= 1 for a, b in zip(_cell(p), _cell(q)))


def _eligible_parent(s: dict, fragile: bool = False) -> bool:
    return (s["kind"] in ("ORDINARY", "CHALLENGER", PROBE) and s["facts"] is not None and s["facts"]["gross_markout_cents"] > 0
            and not s["falsified"] and (fragile or s["result"] != "FRAGILE"))


def region_paused(center: dict, studies: list[dict], claimed: set) -> bool:
    """Only this local region: adequately measured, no measured headroom, no cheaper diagnostic left. The points of one
    study share their hours, so three separate studies are needed, not three points."""
    region = [s for s in studies if s["facts"] is not None and _near(center, s["point"])]
    return (len({s["trial_id"] for s in region}) >= 3 and len({s["point"]["threshold"] for s in region}) > 1
            and len({s["point"]["horizon_seconds"] for s in region}) > 1 and all(headroom(s["facts"])[0] <= 0 for s in region)
            and not any(_eligible_parent(s) and levers(s["point"], s["facts"], claimed) for s in region))


def open_points(studies: list[dict], claims: dict) -> tuple[list[dict], list[dict]]:
    """(routable, paused) unclaimed ordinary grid points, routable ones farthest from everything measured first."""
    plain = [s for s in studies if MECHANISM[s["point"]["persistence"]] == PLAIN]
    claimed = set(claims)
    paused = [s["point"] for s in plain if s["facts"] is not None and region_paused(s["point"], plain, claimed)]
    grid = [point(t, h) for t in THRESHOLDS for h in HORIZONS if (t, h) != REJECTED]
    todo = [p for p in grid if intent_id(p) not in claimed]
    closed = [p for p in todo if any(_near(p, c) for c in paused)
              and not any(s["facts"] is not None and _near(p, s["point"]) and headroom(s["facts"])[0] > 0 for s in plain)]
    done = [_cell(s["point"]) for s in plain if s["facts"] is not None]  # with none, the preregistered order decides
    distance = {id(p): min((sum(abs(a - b) for a, b in zip(_cell(p), c)) for c in done), default=0) for p in todo}
    return sorted((p for p in todo if p not in closed), key=lambda p: (-distance[id(p)], grid.index(p))), closed


def _arm(role: str, p: dict, claims: dict) -> dict:
    own = intent_id(p)
    return {"role": role, "intent_id": own, **p, "claim": "COMPARATOR" if own in claims else "NEW",
            "reuse_reason": _reuse(role) if own in claims else None}


def build_arms(challenger: dict, parent: dict, claims: dict, control: bool) -> list[dict]:
    """The frozen arms of one joint study. A claimed intent returns only when it was measured, as a comparator."""
    arms = [_arm("CHALLENGER", challenger, claims), _arm("PARENT", parent, claims)]

    def usable(p: dict) -> bool:
        claim = claims.get(intent_id(p))
        return legal(p) and (claim is None or claim["measured"])
    if control:
        other = dict(challenger, persistence=NOT_SAME)
        return arms + ([_arm("CONTROL", other, claims)] if usable(other) else [])
    for key, values in (("threshold", THRESHOLDS), ("horizon_seconds", HORIZONS)):
        at = values.index(challenger[key])
        choice = next((q for i in (at + 1, at - 1) if 0 <= i < len(values) for q in [dict(challenger, **{key: values[i]})] if usable(q)), None)
        if choice is not None and intent_id(choice) not in {a["intent_id"] for a in arms}:  # an equal arm keeps its first role
            arms.append(_arm("NEIGHBOR", choice, claims))
    return arms


MAX_LISTED = 4  # candidates kept per parent in the evidence-directed record


def grid_distance(p: dict, q: dict) -> int:
    """Steps between two points on the closed grid, summed over all five parameters."""
    domains = (THRESHOLDS, HORIZONS, SPREADS, DEPTHS, tuple(MECHANISM))
    return sum(abs(d.index(p[k]) - d.index(q[k])) for k, d in zip(PARAMETERS, domains))


def directed_choice(parents: list[dict], measured: list[dict], claimed: set, first: bool, baseline: tuple | None,
                    advisory: bool = False) -> tuple[tuple | None, dict]:
    """(choice, its record) of the evidence-directed rules. ``parents`` passed every gate already and come best first;
    ``measured``: the measured points of this mechanism; ``baseline``: what the previous rules choose on the same evidence.

    The first feasible lever of the first parent that has one decides, as before. Only within that lever the point farthest
    from everything measured goes first, then the declared order, then the intent. No metric crosses two mechanisms.
    ``advisory``: a lever whose cost condition is not met is tried after every parent's met ones instead of never."""
    if advisory:
        strict = directed_choice(parents, measured, claimed, first, baseline)
        if strict[0] is not None:
            return strict
    choice, listed, removed, passed = None, [], [], []
    for s in parents:
        if choice is not None:
            passed.append({"trial_id": s["trial_id"], "reason": "LOWER_RANKED_PARENT"})
            continue
        changes = [("FIRST_MECHANISM_STUDY", dict(s["point"], persistence=SAME), True)] if first else _one_lever_changes(s["point"], s["facts"])
        feasible, out = [], []
        for order, (lever, q, holds) in enumerate(changes):
            own = intent_id(q)
            why = "EXACT_REJECTED_HYPOTHESIS" if not legal(q) else "INTENT_ALREADY_CLAIMED" if own in claimed else None if holds or advisory else "LEVER_CONDITION_NOT_MET"
            row = {"lever": lever, "intent_id": own}
            if why is not None:
                out.append({**row, "reason": why})
            elif feasible and feasible[0][2]["lever"] != lever:
                out.append({**row, "reason": "LATER_LEVER"})
            else:
                away = min((grid_distance(q, m) for m in measured), default=None)
                feasible.append((order, q, {**row, "distance": away, **({} if holds else {"condition": "NOT_MET_ADVISORY"})}))
        if not feasible:
            passed.append({"trial_id": s["trial_id"], "reason": "NO_FEASIBLE_CHANGE"})
            continue
        feasible.sort(key=lambda c: (-(c[2]["distance"] or 0), c[0], c[2]["intent_id"]))
        choice = (s, feasible[0][2]["lever"], feasible[0][1])
        listed, removed = [c[2] for c in feasible[:MAX_LISTED]], out + [
            {"lever": c[2]["lever"], "intent_id": c[2]["intent_id"], "reason": "CLOSER_TO_MEASURED_POINTS"} for c in feasible[1:]]
    return choice, {"parent_trial_id": None if choice is None else choice[0]["trial_id"], "candidates": listed, "removed": removed, "other_parents": passed,
                    "selected_intent_id": None if choice is None else listed[0]["intent_id"],
                    "selected_reason": None if choice is None else "ONLY_FEASIBLE_CHANGE" if len(listed) == 1 else "NO_MEASURED_POINT_DECLARED_ORDER"
                    if listed[0]["distance"] is None else "EQUAL_DISTANCE_DECLARED_ORDER" if listed[0]["distance"] == listed[1]["distance"] else "FARTHEST_FROM_MEASURED_POINTS",
                    "baseline": None if baseline is None else {"parent_trial_id": baseline[0]["trial_id"], "lever": baseline[1], "intent_id": intent_id(baseline[2])}}


def promoted(own: list[dict], claims: dict) -> tuple[dict, dict] | None:
    """(probe, parent) for the one matched comparison a measured-only point can earn: it paid its cost and one cent more on
    enough priced opportunities. The best lower bound goes first, not the luckiest mean; the parent is the nearest measured
    point with another filter, because one with the same filter is a neighbour that has to agree. Its claim was already counted, so comparing it opens no new intent."""
    ready = [s for s in own if s["kind"] == PROBE and s["facts"]["net_after_adverse_cents"] > 0 and s["facts"]["priced_signals"] >= MIN_PRICED
             and claims[intent_id(s["point"])]["measured"] and not claims[intent_id(s["point"])].get("compared")]
    for s in sorted(ready, key=lambda s: (2 * s["facts"]["gap_cents"] - s["facts"]["gap_low_cents"], intent_id(s["point"]))):
        others = [q for q in own if q["point"] != s["point"] and claims[intent_id(q["point"])]["measured"]]
        if others:
            return s, min(others, key=lambda q: (all(q["point"][k] == s["point"][k] for k in ("max_spread", "min_entry_notional")), grid_distance(s["point"], q["point"]), q["facts"]["gap_cents"], intent_id(q["point"])))
    return None


def choose_probes(arms: list[dict], studies: list[dict], claims: dict, wanted: list[dict], first_done: bool, limit: int) -> list[dict]:
    """Up to ``limit`` more points for the same pass over the source: grounded specialist proposals first, then always the
    point farthest from everything measured or already chosen. A plain point keeps its own study; every point that needs the
    earlier second waits until the first controlled study ran. They are measured, never compared here, and never a result."""
    taken = set(claims) | {a["intent_id"] for a in arms}
    free = [p for p in domain() if legal(p) and not ordinary(p) and (first_done or p["persistence"] is None)
            and intent_id(p) not in taken]
    chosen = [p for p in wanted if p in free][:limit]
    free = [p for p in free if p not in chosen]
    if len(chosen) + len(free) <= limit:
        return [_arm(PROBE, p, claims) for p in chosen + free]
    known = [s["point"] for s in studies if s["facts"] is not None] + arms + chosen
    away = [min(grid_distance(p, q) for q in known) for p in free]
    while free and len(chosen) < limit:
        at = max(range(len(free)), key=lambda i: (away[i], -i))
        chosen.append(free.pop(at))
        away.pop(at)
        away = [min(d, grid_distance(p, chosen[-1])) for d, p in zip(away, free)]
    return [_arm(PROBE, p, claims) for p in chosen]


def plan(studies: list[dict], claims: dict, budgets: dict, directed: bool = False, profile: dict | None = None, wanted: list[dict] = ()) -> dict:
    """One closed decision per mechanism from recorded evidence, and the joint studies it allows, best first.

    ``studies``: verified outcomes in ledger order, each {trial_id, kind, point, facts, result, falsified}. ``claims``:
    intent id -> {measured}. ``budgets``: {joint: starts of this pilot, challengers: {mechanism: starts}, first: set}.
    ``directed``: the evidence-directed rules; the gates and budgets are the same and each decision also records its search.
    ``profile``: a research profile of rule set 3, which sets the budgets and how wide the search is; ``wanted``: its grounded
    specialist points. Without one everything is as in the rule set before."""
    limits = (MAX_JOINT, MAX_CHALLENGERS) if profile is None else (profile["joint_per_pilot"], profile["challengers_per_mechanism"])
    wide, early = (False, False) if profile is None else (profile["fragile_parents_allowed"], profile["first_mechanism_study_on_uncertain_signal"])
    claimed, joint, decisions = set(claims), [], []
    routable, paused = open_points(studies, claims)
    matched = [s for s in studies if s["facts"] is not None]
    gate = "WAITING_FOR_VERIFIED_PILOT_EVIDENCE" if len({s["trial_id"] for s in studies}) < 2 else None if matched else "DATA_OR_EVAL_REPAIR_FIRST"

    def rank(s: dict) -> tuple:
        return -headroom(s["facts"])[0], studies.index(s)
    for mechanism in MECHANISMS:
        own = [s for s in matched if MECHANISM[s["point"]["persistence"]] == mechanism]
        first = mechanism == PERSISTENT and mechanism not in budgets["first"]
        row = {"mechanism": mechanism, "decision": "NO_CHANGE", "code": None, "parent_trial_id": None, "lever": None,
               "measured_headroom_cents": None, "hypothetical_headroom_cents": None}
        parents = sorted((s for s in (matched if first else own) if _eligible_parent(s, wide) and (
            not first or s["kind"] == "ORDINARY" and (early or s["facts"]["markout_lower_cents"] > 0))), key=rank)
        choice = None
        for s in parents:
            options = [("FIRST_MECHANISM_STUDY", dict(s["point"], persistence=SAME))] if first else levers(s["point"], s["facts"], claimed)
            options = [o for o in options if intent_id(o[1]) not in claimed and legal(o[1])]
            if options:
                choice = (s, *options[0])
                break
        if directed:
            supported = sorted(parents, key=lambda s: (s["facts"]["priced_signals"] < MIN_PRICED, *rank(s)))
            choice, search = directed_choice(supported, [s["point"] for s in own], claimed, first, choice,
                                             profile is not None and profile["unmet_lever_conditions_rank_last"])
            row["search"] = {**search, "budgets": {"joint_starts": budgets["joint"], "joint_limit": limits[0],
                                                   "challenger_starts": budgets["challengers"].get(mechanism, 0), "challenger_limit": limits[1]}}
        lift = None if first or profile is None or not profile["probes_per_study"] else promoted(own, claims)
        if lift is not None:
            choice = (lift[1], PROMOTION, lift[0]["point"])
            row["search"].update(parent_trial_id=lift[1]["trial_id"], candidates=[{"lever": PROMOTION, "intent_id": intent_id(lift[0]["point"]), "distance": 0}],
                                 selected_intent_id=intent_id(lift[0]["point"]), selected_reason="MEASURED_ABOVE_COST_AND_ONE_CENT")
        if gate is not None:
            row["decision"] = gate
        elif budgets["joint"] >= limits[0] or not first and budgets["challengers"].get(mechanism, 0) >= limits[1]:
            row.update(decision="BUDGET_EXHAUSTED", code="PILOT_JOINT_BUDGET" if budgets["joint"] >= limits[0] else "MECHANISM_BUDGET")
        elif choice is not None:
            parent, lever, challenger = choice
            measured, hypothetical = headroom(parent["facts"])
            row.update(decision="CHALLENGER", code=lever, lever=lever, parent_trial_id=parent["trial_id"],
                       measured_headroom_cents=measured, hypothetical_headroom_cents=hypothetical)
            joint.append({"mechanism": mechanism, "first": first, "lever": lever, "parent_trial_id": parent["trial_id"],
                          "arms": build_arms(challenger, parent["point"], claims, first), "headroom": measured})
        elif own and region_paused(min(own, key=rank)["point"], own, claimed):
            row["decision"] = "SCOPE_PAUSED"
        elif mechanism == PLAIN and routable:
            row["decision"] = "MEASURE_NEIGHBORHOOD"
        else:
            row["code"] = "WATCH" if first else "NO_LEGAL_LEVER" if parents else "NO_USABLE_PARENT"
        decisions.append(row)
    joint.sort(key=lambda j: (j["lever"] != PROMOTION, j["first"], -j["headroom"], j["mechanism"]))
    for j in joint if profile is not None else ():
        j["arms"] += choose_probes(j["arms"], studies, claims, list(wanted), PERSISTENT in budgets["first"], profile["probes_per_study"])
    return {"decisions": decisions, "joint": joint, "ordinary": routable, "paused": paused}


# ------------------------------------------------------------------ comparison of one joint receipt

STATES = ("excluded", "abstained", "feature_missing", "filtered", "censored", "unpriced_entry", "unpriced_exit", "priced")
KNOWN = ("abstained", "filtered", "priced")
MIN_PRICED = 100
ADVERSE = Decimal("0.01")
SCENARIOS = (("ADVERSE_0.01", Decimal("0.01")), ("ADVERSE_0.03", Decimal("0.03")), ("FEE_0.0025", Decimal("0.0025")),
             ("FEE_0.005", Decimal("0.005")), ("FEE_0.01", Decimal("0.01")))
BLOCK_HOURS, MIN_BLOCKS, DRAWS = 6, 20, 2000
RESULTS = ("INSUFFICIENT_EVIDENCE", "NO_IMPROVEMENT", "FRAGILE", "LEAD_FOR_FRESH_DATA")


def clustered(rows: list[tuple[int, float]], z: float) -> tuple[float, float, float]:
    """(mean, lower, upper) from (count, sum) per hour: the evaluator's hour-clustered CR1 interval at its level."""
    n, g = sum(r[0] for r in rows), len(rows)
    mean = sum(r[1] for r in rows) / n
    half = z * (g / (g - 1) * sum((s - c * mean) ** 2 for c, s in rows)) ** 0.5 / n
    return mean, mean - half, mean + half


def block_draws(rows: list[tuple[int, int, float]], seed: int) -> list[float] | None:
    """Sorted resampled means of sum(value) / sum(count) from rows (hour, count, value); None with too few blocks.

    Windows of six consecutive observed hours, never wrapped and never across a missing hour. An uncalibrated screen."""
    _require(all(c > 0 and math.isfinite(v) for _h, c, v in rows), "BOOTSTRAP_INVALID")
    runs: list[list] = []
    for row in sorted(rows):
        if runs and row[0] == runs[-1][-1][0] + 1:
            runs[-1].append(row)
        else:
            runs.append([row])
    count = sum(len(r) // BLOCK_HOURS for r in runs)
    if count < MIN_BLOCKS:
        return None
    windows = [(sum(x[1] for x in r[i:i + BLOCK_HOURS]), sum(x[2] for x in r[i:i + BLOCK_HOURS]))
               for r in runs for i in range(len(r) - BLOCK_HOURS + 1)]
    rng, draws = random.Random(seed), []
    for _ in range(DRAWS):
        n = total = 0
        for _ in range(count):
            c, v = windows[int(rng.random() * len(windows))]
            n, total = n + c, total + v
        draws.append(total / n)
    _require(all(math.isfinite(d) for d in draws), "BOOTSTRAP_INVALID")
    return sorted(draws)


def block_interval(rows: list[tuple[int, int, float]], seed: int) -> tuple[float, float] | None:
    """Central 99 percent interval of the same resamples."""
    draws = block_draws(rows, seed)
    return None if draws is None else (draws[DRAWS // 200 - 1], draws[-(DRAWS // 200)])


def lower_bound(draws: list[float], alpha: float) -> float:
    """One-sided lower bound at ``alpha``, rounded to the cautious side."""
    at = int(alpha * DRAWS)
    _require(at >= 1, "BOOTSTRAP_INVALID")
    return draws[at - 1]


def arm_support(states: dict) -> str | None:
    scored = states["unpriced_entry"] + states["unpriced_exit"] + states["priced"]
    return "ARM_PRICED_BELOW_100" if states["priced"] < MIN_PRICED else "ARM_PRICED_MINORITY" if 2 * states["priced"] <= scored else None


def _totals(rows: list[list]) -> dict:
    """Sums of (known, active, USDC of the arm and of the parent, shares of both) over the common known points."""
    known, active = sum(r[0] for r in rows), sum(r[1] for r in rows)
    return {"known": known, "active": active, **{k: sum((Decimal(r[i]) for r in rows), Decimal(0))
                                                 for i, k in ((2, "arm"), (3, "parent"), (4, "arm_shares"), (5, "parent_shares"))}}


def _text(value: Decimal | float) -> str:
    return format(Decimal(value) if isinstance(value, Decimal) else Decimal(repr(value)), ".8f")


def _figures(t: dict, cost: Decimal = Decimal(0)) -> dict:
    """USDC per intended 100 USDC decision after ``cost`` per share; cost is charged on shares, never per trade."""
    if not t["known"]:
        return {"common_known": 0, "common_active": 0, "challenger": None, "parent": None, "increment": None}
    a, b = t["arm"] - cost * t["arm_shares"], t["parent"] - cost * t["parent_shares"]
    return {"common_known": t["known"], "common_active": t["active"], "challenger": _text(a / t["known"]),
            "parent": _text(b / t["known"]), "increment": _text((a - b) / t["known"])}


def compare(receipt: dict, receipt_sha256: str, z: float) -> dict:
    """The closed result of one already verified joint receipt. Every figure is USDC per intended 100 USDC decision on
    points known for both arms; NO_TRADE is zero on the same points. Used data: at most a lead for fresh data."""
    arms, eligible = receipt["arms"], receipt["scheduled"] - receipt["excluded"]
    parent_support = arm_support(arms[1]["states"])
    pairs = []
    for pair in receipt["pairs"]:
        t = _totals([r[1:] for r in pair["hours"]])
        code = arm_support(arms[pair["arm"]]["states"]) or parent_support or (
            "COMMON_COVERAGE_TOO_LOW" if 2 * t["known"] <= eligible else "COMMON_ACTIVE_BELOW_100" if t["active"] < MIN_PRICED else None)
        better = t["arm"] > t["parent"], t["arm"] - ADVERSE * t["arm_shares"] > 0
        pairs.append({"totals": t, "code": code, "agrees": None if code else all(better)})
    main, neighbors = pairs[0], pairs[1:]
    interval = None
    if main["code"]:
        result, code = "INSUFFICIENT_EVIDENCE", main["code"]
    elif not main["agrees"]:
        result, code = "NO_IMPROVEMENT", None
    elif any(n["agrees"] is False for n in neighbors):
        result, code = "FRAGILE", None
    elif not neighbors or any(n["agrees"] is None for n in neighbors):
        result, code = "INSUFFICIENT_EVIDENCE", "NEIGHBOR_UNKNOWN" if neighbors else "NO_NEIGHBOR"
    else:
        hours, seed = receipt["pairs"][0]["hours"], int(receipt_sha256[:16], 16)
        interval = [block_interval([(h, n, float(value(Decimal(a), Decimal(b), Decimal(sa)))) for h, n, _x, a, b, sa, _sb in hours if n], seed)
                    for value in (lambda a, b, _s: a - b, lambda a, _b, s: a - ADVERSE * s)]
        result, code = ("INSUFFICIENT_EVIDENCE", "TOO_FEW_BLOCKS") if None in interval else (
            ("LEAD_FOR_FRESH_DATA", None) if min(i[0] for i in interval) > 0 else ("INSUFFICIENT_EVIDENCE", "INTERVAL_INCLUDES_ZERO"))
        interval = None if None in interval else [[_text(v) for v in i] for i in interval]
    t = main["totals"]
    stress = {name: _figures(t, cost) for name, cost in SCENARIOS}
    stress.update({name: _figures(_totals([receipt["pairs"][0][key]])) for name, key in (("HALF_DEPTH", "half_depth"), ("DELAYED_ENTRY", "delayed_entry"))})
    return {"result": result, "code": code, "unit": "USDC_PER_INTENDED_100_USDC_DECISION", "eligible_points": eligible, "excluded_points": receipt["excluded"],
            "base": _figures(t), "neighbors": [{"code": n["code"], "agrees": n["agrees"], **_figures(n["totals"])} for n in neighbors],
            "arms": [{"role": a["role"], "intent_id": a["intent_id"], "support": arm_support(a["states"]), **{s: a["states"][s] for s in STATES}} for a in arms],
            "interval_99_approximate": interval, "scenarios": stress,
            "break_even_fee_per_share": _text(max(t["arm"] / t["arm_shares"], Decimal(0))) if t["arm_shares"] else None,
            **({"probes": [dict(zip(("intent_id", "facts", "code"), (a["intent_id"], *probe_facts(a, z)))) for a in arms if a["role"] == PROBE]} if probes(arms) else {}),
            "persistence": _persistence(arms, z), "missing_data": "120_CONSECUTIVE_HOURS_OF_FRESH_DATA" if code == "TOO_FEW_BLOCKS" else None,
            "parent_basis": "RECOMPUTED_UNDER_EXACT_FILL_NOT_THE_RECORDED_STUDY", "familywise_control_claimed": False}


def _persistence(arms: list[dict], z: float) -> dict | None:
    """POINT_FALSIFIED only with support and clearly separated bounds; anything weaker is a diagnostic for this point."""
    own = arms[0]
    if own["persistence"] != SAME:
        return None
    control = next((a for a in arms if a["role"] == "CONTROL"), None)

    def bounds(a: dict | None) -> tuple | None:
        ok = a is not None and arm_support(a["states"]) is None and len(a["hours"]) > 1
        return clustered([(n, float(m)) for _h, n, m, _g in a["hours"]], z) if ok else None
    mine, other = bounds(own), bounds(control)
    falsified = mine is not None and (mine[2] <= 0 or other is not None and mine[2] <= other[1])

    def cents(b: tuple | None) -> list | None:
        return None if b is None else [round(100 * v, 4) for v in b]
    return {"status": "POINT_FALSIFIED" if falsified else "DIAGNOSTIC_ONLY", "markout_cents": cents(mine), "control_markout_cents": cents(other),
            "contrast": "DESCRIPTIVE_DIFFERENT_OPPORTUNITIES",
            "code": "ARM_TOO_THIN" if mine is None else "CONTROL_TOO_THIN" if other is None else None}


def amounts(*values: object) -> None:
    """Every recorded sum is finite canonical decimal text of a size that real sums can have, with at most the 12 places
    the evaluator writes. No step here or later can then leave the range of the decimal context."""
    try:
        ok = all(type(v) is str and len(v) <= 40 and Decimal(v).is_finite() and Decimal(v).copy_abs() < 10 ** 15
                 and Decimal(v).as_tuple().exponent >= -12 for v in values)
    except InvalidOperation:
        ok = False
    _require(ok, "JOINT_RECEIPT_INVALID")


HEX64 = re.compile(r"[0-9a-f]{64}")
JOINT_SCHEMA = "s10-cap-hf-l2-joint-receipt-v1"
JOINT_SCHEMA_PROBES = "s10-cap-hf-l2-joint-receipt-v2"  # the same fields with measured-only arms at the end


def joint_schema(arms: list[dict]) -> str:
    return JOINT_SCHEMA_PROBES if probes(arms) else JOINT_SCHEMA


def probe_facts(arm: dict, z: float) -> tuple[dict | None, str | None]:
    """The matched figures of one measured-only arm in cents per share, or why it has none. Same priced opportunities for
    markout and cost, like the study facts; it only shows where to look and never enters a comparison."""
    q, code = arm["states"], arm_support(arm["states"])
    if code is None and len(arm["hours"]) < 2:
        code = "ARM_IN_ONE_HOUR"
    if code is not None:
        return None, code
    markout, gain = (clustered([(h[1], float(h[i])) for h in arm["hours"]], z) for i in (2, 3))

    def cents(value: float) -> float:
        return round(100 * value, 4)
    return {"gross_markout_cents": cents(markout[0]), "markout_lower_cents": cents(markout[1]), "markout_upper_cents": cents(markout[2]),
            "round_trip_cost_cents": cents(markout[0] - gain[0]), "gap_cents": cents(-gain[0]), "gap_low_cents": cents(-gain[2]),
            "net_after_adverse_cents": cents(gain[0] - float(ADVERSE)), "signals": q["priced"] + q["unpriced_entry"] + q["unpriced_exit"],
            "priced_signals": q["priced"], "fees": "UNKNOWN"}, None

JOINT_KEYS = frozenset({"schema_id", "report_sha256", "card_id", "trial_id", "protocol_sha256", "plan_sha256", "external_dataset_id", "fees", "dates",
                        "fill_rule", "notional_usdc", "universe_sha256", "scheduled", "excluded", "arms", "pairs"})
RECEIPT_ARM_KEYS = ARM_KEYS | {"evaluation_id", "states", "points_sha256", "hours"}


def check_joint(raw: bytes | None, *, report: dict, report_sha256: str, trial_id: str, arms: list[dict]) -> dict:
    """The joint receipt of exactly this report, trial and arms, with every count reconciled; closed codes otherwise."""
    _require(raw is not None, "JOINT_RECEIPT_MISSING")
    try:
        r = json.loads(raw)
        _require(type(r) is dict and set(r) == JOINT_KEYS and r["schema_id"] == joint_schema(arms) and r["report_sha256"] == report_sha256
                 and r["trial_id"] == trial_id == report["study"]["trial_id"] and r["card_id"] == report["study"]["card_id"]
                 and all(r[k] == report[k] for k in ("protocol_sha256", "plan_sha256", "external_dataset_id", "fees"))
                 and (r["fill_rule"], r["notional_usdc"], r["dates"]) == (FILL_RULE, "100", list(DATES))
                 and HEX64.fullmatch(r["universe_sha256"]) is not None and r["universe_sha256"] == report["universe_sha256"], "JOINT_RECEIPT_INVALID")
        _require(type(r["arms"]) is list and len(r["arms"]) == len(arms), "JOINT_RECEIPT_INVALID")
        _require(all(type(r[k]) is int and r[k] >= 0 for k in ("scheduled", "excluded")) and r["scheduled"] == report["grid"]["scheduled_points"]
                 and r["excluded"] == r["scheduled"] - report["grid"]["valid_pairs"], "JOINT_POPULATION_MISMATCH")
        for got, arm in zip(r["arms"], arms):
            _require(set(got) == RECEIPT_ARM_KEYS and all(got[k] == arm[k] for k in ARM_KEYS) and HEX64.fullmatch(got["points_sha256"]) is not None
                     and got["evaluation_id"] == evaluation_id(trial_id=trial_id, role=arm["role"], intent_id=arm["intent_id"], protocol_version=protocol_version(arms),
                                                               protocol_sha256=r["protocol_sha256"], plan_sha256=r["plan_sha256"], dates=list(DATES),
                                                               fill_rule=FILL_RULE), "JOINT_RECEIPT_INVALID")
            q = got["states"]
            _require(set(q) == set(STATES) and all(type(v) is int and v >= 0 for v in q.values()) and sum(q.values()) == r["scheduled"]
                     and q["excluded"] == r["excluded"], "JOINT_POPULATION_MISMATCH")
            amounts(*(v for h in got["hours"] for v in h[2:]))
            _require(_hours(got["hours"], 4) == q["priced"], "JOINT_POPULATION_MISMATCH")
        expected = [i for i, a in enumerate(arms) if a["role"] in ("CHALLENGER", "NEIGHBOR")]
        _require(type(r["pairs"]) is list and [p["arm"] for p in r["pairs"]] == expected, "JOINT_RECEIPT_INVALID")
        for pair in r["pairs"]:
            _require(set(pair) == {"arm", "hours", "half_depth", "delayed_entry"}, "JOINT_RECEIPT_INVALID")
            mine, base = r["arms"][pair["arm"]]["states"], r["arms"][1]["states"]
            _hours(pair["hours"], 7)
            known = [sum(q[k] for k in KNOWN) for q in (mine, base)]
            eligible = r["scheduled"] - r["excluded"]
            for i, row in enumerate(([sum(h[1] for h in pair["hours"]), sum(h[2] for h in pair["hours"])], pair["half_depth"], pair["delayed_entry"])):
                _require(type(row) is list and len(row) == (2 if i == 0 else 6) and all(type(v) is int and v >= 0 for v in row[:2]) and row[1] <= row[0]
                         and row[0] <= min(known) + (0 if i == 0 else mine["unpriced_entry"] + mine["unpriced_exit"])
                         and row[1] <= mine["priced"] + base["priced"] + (0 if i == 0 else eligible), "JOINT_POPULATION_MISMATCH")
                amounts(*row[2:])
            total = sum(h[1] for h in pair["hours"])
            _require(total >= sum(known) - eligible and all(h[2] <= h[1] for h in pair["hours"]), "JOINT_POPULATION_MISMATCH")
            amounts(*(v for h in pair["hours"] for v in h[3:]))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, RecursionError):
        raise CycleStop("JOINT_RECEIPT_INVALID") from None
    return r


def _hours(rows: object, width: int) -> int:
    """Strictly increasing hours with positive counts; returns the sum of the counts."""
    _require(type(rows) is list and all(type(h) is list and len(h) == width and type(h[0]) is int and type(h[1]) is int and h[1] > 0
                                        and (width != 7 or type(h[2]) is int and h[2] >= 0) for h in rows)
             and [h[0] for h in rows] == sorted({h[0] for h in rows}), "JOINT_POPULATION_MISMATCH")
    return sum(h[1] for h in rows)
