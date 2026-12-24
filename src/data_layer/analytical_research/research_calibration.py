"""Versioned research profiles, the adaptive profile rule and decision accounting (S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01).

Pure: no file, clock, process or network. A profile changes only how widely the research cycle searches used development
data: which parents, levers and extra measured points one study may use. It has no field for evidence rules, the hurdle,
qualification, simulated or live risk, orders or capital, so a wider profile finds more questions and never an easier answer.
"""
from __future__ import annotations

from src.data_layer.analytical_research import research_optimization as RO
from src.data_layer.analytical_research.research_optimization import _require, canonical, sha

PROFILE_SCHEMA = "s10-research-profile-v1"
SELECTION_SCHEMA = "s10-research-profile-selection-v1"
MODE = "RESEARCH_ONLY"


def _profile(name: str, joint: int, challengers: int, probes: int, wide: bool) -> dict:
    return {"schema_id": PROFILE_SCHEMA, "name": name, "mode": MODE, "joint_per_pilot": joint, "challengers_per_mechanism": challengers,
            "probes_per_study": probes, "unmet_lever_conditions_rank_last": wide, "fragile_parents_allowed": wide,
            "first_mechanism_study_on_uncertain_signal": wide}


# BASELINE is exactly rule set 2. The wider limits stay inside the 24 starts of one pilot; one study reads the source once
# whatever its number of measured points, so points per study cost almost nothing and starts are the scarce unit.
PROFILES = (_profile("BASELINE", RO.MAX_JOINT, RO.MAX_CHALLENGERS, 0, False),
            _profile("BALANCED", 10, 5, 32, False),
            _profile("AGGRESSIVE", 16, 8, RO.MAX_PROBES, True))
LEVELS = tuple(p["name"] for p in PROFILES)
TABLE_SHA256 = sha(canonical(list(PROFILES)))
SELECTIONS = ("FIXED", "ADAPTIVE")
STREAK = 2  # consecutive finished studies of one kind before the adaptive level moves


def profile(name: str) -> dict:
    return dict(PROFILES[LEVELS.index(name)])


def check_selection(value: object) -> dict:
    """The owner's choice: the widest level allowed, how it is used, and the digest of the exact table it was read from."""
    _require(type(value) is dict and set(value) == {"schema_id", "ceiling", "selection", "profiles_sha256"} and value["schema_id"] == SELECTION_SCHEMA
             and type(value["ceiling"]) is str and value["ceiling"] in LEVELS and type(value["selection"]) is str and value["selection"] in SELECTIONS
             and value["profiles_sha256"] == TABLE_SHA256, "RESEARCH_PROFILE_INVALID")
    return value


# ------------------------------------------------------------------ adaptive level

VERDICTS = ("OPEN_CANDIDATE", "ANSWERED", "UNINFORMATIVE")
MEASURED_NOT_PROVEN = ("TOO_FEW_BLOCKS", "INTERVAL_INCLUDES_ZERO")  # better and positive after cost, only not yet proven


def verdict(outcome: dict) -> str:
    """What one finished study taught: a candidate that waits for data, a clear answer, or nothing."""
    comparison = outcome.get("comparison")
    if comparison is not None:
        if comparison["result"] == "LEAD_FOR_FRESH_DATA" or comparison["code"] in MEASURED_NOT_PROVEN:
            return "OPEN_CANDIDATE"
        if any(m["facts"] is not None and m["facts"]["net_after_adverse_cents"] > 0 for m in comparison.get("probes", ())):
            return "OPEN_CANDIDATE"
        return "UNINFORMATIVE" if comparison["result"] == "INSUFFICIENT_EVIDENCE" else "ANSWERED"
    if outcome["outcome"] == "PROMISING_RESEARCH_ONLY":
        return "OPEN_CANDIDATE"
    return "ANSWERED" if outcome.get("economics") else "UNINFORMATIVE"


def level(selection: dict, verdicts: list[str]) -> tuple[str, str, bool]:
    """(level, reason, held) after the finished studies of this rule set, oldest first. ``held``: a revert stays until a
    study teaches something again, so an empty search cannot undo it."""
    top = LEVELS.index(selection["ceiling"])
    if selection["selection"] == "FIXED":
        return LEVELS[top], "FIXED_BY_OWNER", True
    at, reason, held, streak, last = min(1, top), "ADAPTIVE_START", False, 0, None
    for v in verdicts:
        streak = streak + 1 if v == last else 1
        last = v
        if v == "OPEN_CANDIDATE":
            reason, held, streak = "RETAINED_OPEN_CANDIDATE", False, 0
        elif streak == STREAK:
            up = v == "ANSWERED"
            moved = min(at + 1, top) if up else max(at - 1, 0)
            reason = ("ESCALATED_NO_CANDIDATE" if up else "REVERTED_UNINFORMATIVE") if moved != at else ("AT_CEILING" if up else "AT_BASELINE")
            at, held, streak = moved, not up, 0
        elif v == "ANSWERED":
            held = False
    return LEVELS[at], reason, held


def wider(name: str, ceiling: str) -> list[str]:
    return list(LEVELS[LEVELS.index(name) + 1:LEVELS.index(ceiling) + 1])


# ------------------------------------------------------------------ decision accounting

DISPOSITIONS = ("SELECTED", "MEASURED", "CLAIMED_NOT_MEASURED", "SCOPE_PAUSED", "OPEN_ORDINARY", "DEFERRED_TO_LATER_STUDY",
                "WAITS_FOR_FIRST_CONTROLLED_STUDY", "REJECTED_EXACT_SCOPE")


def population(claims: dict, paused: list[dict], first_done: bool, arms: list[dict]) -> dict:
    """Where every point of the closed domain stands when one study is chosen; the counts always sum to the whole domain."""
    chosen, held = {a["intent_id"] for a in arms if a["claim"] == "NEW"}, {RO.intent_id(p) for p in paused}
    counts = dict.fromkeys(DISPOSITIONS, 0)
    for p in RO.domain():
        own, mechanism = RO.intent_id(p), RO.MECHANISM[p["persistence"]]
        claim = claims.get(own)
        counts["REJECTED_EXACT_SCOPE" if not RO.legal(p) else "SELECTED" if own in chosen else
               ("MEASURED" if claim["measured"] else "CLAIMED_NOT_MEASURED") if claim is not None else "SCOPE_PAUSED" if own in held else "OPEN_ORDINARY" if RO.ordinary(p) else
               "WAITS_FOR_FIRST_CONTROLLED_STUDY" if mechanism != RO.PLAIN and not first_done else "DEFERRED_TO_LATER_STUDY"] += 1
    return counts


def accuracy(rows: list[tuple]) -> dict:
    """Of (accepted, qualified) decisions: ``qualified`` is a matured label fixed before the decision, None while unknown and
    "CENSORED" when it can never be seen. Rates use known labels only and are None without a denominator."""
    n = dict.fromkeys(("true_positive", "false_positive", "false_negative", "true_negative", "unknown", "censored"), 0)
    for accepted, qualified in rows:
        _require(type(accepted) is bool and (qualified is None or qualified == "CENSORED" or type(qualified) is bool), "DECISION_ROW_INVALID")
        n["unknown" if qualified is None else "censored" if qualified == "CENSORED" else
          ("true_" if accepted == qualified else "false_") + ("positive" if accepted else "negative")] += 1
    known_bad, known_good = n["false_positive"] + n["true_negative"], n["false_negative"] + n["true_positive"]
    known = known_bad + known_good
    return {**n, "decisions": len(rows), "label_coverage": round(known / len(rows), 6) if rows else None,
            "false_positive_rate": round(n["false_positive"] / known_bad, 6) if known_bad else None,
            "false_negative_rate": round(n["false_negative"] / known_good, 6) if known_good else None}
