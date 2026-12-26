"""The bounded learning loop of the research cycle (S10-CAP-RECURSIVE-SELF-IMPROVEMENT-01).

A result matures, a candidate is compared with the version in use, one decision is recorded, the next cycle uses it, and
worse later results take it back. Six things can change this way: the map of the forecasts, the weight of a mechanism that
returns no readable result, the number of processes of one study, one working note for each specialist role and, only under the
second policy, the order in which public sources are asked and the map of the probabilities of exploratory paper ideas.

Pure: no file, clock, process or network. The cycle passes plain rows of its folded ledger, and the same rows always give the
same decision, so a stored decision is checked by working it out again. Nothing here can reach a hurdle, a qualification, an
order, a limit, code or an instruction of a role. The economic improvement records of the cycle are something else.
"""
from __future__ import annotations

from datetime import datetime
import math
import re
from statistics import NormalDist, stdev

from src.data_layer.analytical_research import research_feedback as FB
from src.data_layer.analytical_research import source_broker as SB
from src.data_layer.analytical_research import specialist_delegation as SD
from src.data_layer.analytical_research.research_optimization import _require, canonical, sha

PROFILE_SCHEMA = "s10-adaptation-profile-v1"
PROFILE_SCHEMA_V2 = "s10-adaptation-profile-v2"  # S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: the second policy and the lessons the owner read
TARGETS = ("FORECAST_MAP", "STUDY_YIELD", "STUDY_WORKERS", "ROLE_NOTES")
MAP, YIELD, WORKERS, NOTES = TARGETS
SOURCES, IDEAS = "SOURCE_ORDER", "IDEA_MAP"
TARGETS_V2 = (*TARGETS, SOURCES, IDEAS)
ROLES = tuple(SD.CONTRACT_OF)  # the roles that can be asked; the proposer and its reviewer get no lesson
MAX_JOBS, MIN_WORKERS = 24, 3
EVERY_STUDY, OBSERVED = "EVERY_STUDY_COUNTS", "OBSERVED_YIELD"
FIRST = {MAP: FB.MAPS[0], YIELD: EVERY_STUDY, NOTES: None, SOURCES: SB.CATALOG_ORDER, IDEAS: FB.MAPS[0]}
CHANGES = ("ADOPTED", "ROLLED_BACK", "EXPIRED", "STEPPED_DOWN", "STEPPED_UP")
LOOKS = ("KEPT", "REJECTED")
DECISIONS = (*CHANGES, *LOOKS)

# ------------------------------------------------------------------ what the owner approves with one digest


def _native(trigger: str, text: str) -> dict:
    return {"trigger": trigger, "text": text, "origin": "NATIVE"}


def _skill(trigger: str, text: str, repository: str, commit: str, path: str, sha256: str, license_: str) -> dict:
    """The idea of a reviewed text in own words; nothing of it is installed or run."""
    return {"trigger": trigger, "text": text, "origin": "SKILL",
            "source": {"repository": repository, "commit": commit, "path": path, "sha256": sha256, "license": license_}}


_POLICY_1 = {
    "schema_id": "s10-adaptation-policy-v1",
    "paired": {MAP: {"min_groups": 6, "min_labels": 20, "least_gain": 0.005, "cost_limit": None},
               YIELD: {"min_groups": 6, "min_labels": 0, "least_gain": 0.02, "cost_limit": None},
               NOTES: {"min_groups": 8, "min_labels": 0, "least_gain": 0.1, "cost_limit": 1.25}},
    "window_groups": 24, "new_groups_before_another_look": 3, "error_level": 0.05,
    "return": {"min_groups": 2, "critical_codes": ["CLAIM_NOT_GROUNDED", "PROPOSAL_EVIDENCE_UNKNOWN", "SOURCE_COHORT_MISMATCH"]},
    "workers": {"minimum": MIN_WORKERS, "clean_studies_per_step_down": 3},
    "lesson": {"min_cases": 2, "max_age_days": 90},
    "lessons": [
        _skill("CLAIM_NOT_GROUNDED", "For each claim first find the sentence of an admitted source that proves it and copy that sentence word for word. Leave out a claim without such a sentence.",
               "https://github.com/obra/superpowers", "bb92a77741419a4ab5f06e711a283343f1ada0c3", "skills/verification-before-completion/SKILL.md",
               "2befe7fc55bcadaa3d97dd9e8efeb633d2561c0ebe74c5a8b17c4d9e7e4520b3", "MIT"),
        _skill("OUTPUT_KEYS_INVALID", "Before you answer, compare your object key by key with the keys that the task names. Add what is missing and take out everything else.",
               "https://github.com/google-research/rrsi", "59cfe486ba9048bc3016544b2f6213fef18bdd49", "domains/eng/SKILL.md",
               "d5510a5e3ff174fdaeabd2692dc060299a1238dcfb11dee96b2aceb01c7bce85", "Apache-2.0"),
        _native("OUTPUT_NOT_JSON", "Answer with the one object alone: no heading, no code fence and no sentence before or after it."),
        _native("OUTPUT_FIELDS_INVALID", "Give each field the kind of value that the task names: a text as text, a list as a list, and no nested object where none is asked for."),
        _native("OUTPUT_OVERSIZE", "Keep the points that decide the answer and leave the others out. A short complete answer counts, a long one is refused."),
        _native("CLAIMS_INVALID", "Give at least one claim and no more than the task allows. When little is proven, give the single best proven claim."),
        _native("CONTRADICTIONS_INVALID", "Name a contradiction only as a pair of two different claim names that stand in your own list, else give an empty list."),
        _native("PROBABILITY_INVALID", "Write each probability as decimal text strictly between zero and one, never as a percentage, a bare number or a certain value."),
        _native("BOUNDS_REVERSED", "Read your three probabilities once more before you answer: the low one is not above the middle one and the middle one is not above the high one."),
        _native("RANKING_INVALID", "Copy the list of given market names first and then only reorder it, so that each name stands in the ranking exactly once."),
        _native("RELATIONS_INVALID", "Join only two different given names, use one of the allowed kinds, and give an empty list when no rule forces a relation."),
        _native("READING_INVALID", "Choose one of the three allowed readings and name at least one given fact that decides it. Thin or selected trades are insufficient."),
        _native("NOTES_INVALID", "Each note names at least one given fact and says one thing about it. A note without a given fact is refused, also when it is true."),
        _native("RESPONSES_INVALID", "Answer each supplied question exactly once under its own name and name another given fact that decides it. When no fact decides it, say that you cannot answer."),
    ],
}
# Every released object stays here with its digest. A changed threshold or lesson is a new object behind the others.
_POLICY_2 = {
    **_POLICY_1, "schema_id": "s10-adaptation-policy-v2",
    "paired": {**_POLICY_1["paired"], SOURCES: {"min_groups": 12, "min_labels": 0, "least_gain": 0.05, "cost_limit": None},
               IDEAS: {"min_groups": 6, "min_labels": 20, "least_gain": 0.005, "cost_limit": None}},
    # A proposed lesson counts only with a positive review and after the owner read it; a missing or refused review is no consent.
    "lesson": {**_POLICY_1["lesson"], "review": "NO_OBJECTION", "owner_reads_each": True},
}
POLICIES = {sha(canonical(p)): p for p in (_POLICY_1, _POLICY_2)}
POLICY_SHA256, POLICY_2_SHA256 = sha(canonical(_POLICY_1)), sha(canonical(_POLICY_2))
MAX_ADMITTED = 32
CODES = tuple(entry["trigger"] for entry in _POLICY_1["lessons"])  # the refusal codes a lesson can answer
MAX_LESSON_TEXT = 300
_FAILURE = re.compile(r"failure:([A-Z]{1,24}):([A-Z_]{1,48})")


def lesson(role: str, trigger: str, text: str) -> dict:
    return {"lesson_id": sha(canonical({"role": role, "trigger": trigger, "text": text})), "trigger": trigger, "text": text}


def check_lesson(role: object, value: object) -> dict:
    """The closed form of one lesson of one role. Its id is its content, so another text is another lesson."""
    _require(type(role) is str and role in ROLES and type(value) is dict and set(value) == {"lesson_id", "trigger", "text"}
             and type(value["trigger"]) is str and value["trigger"] in CODES and type(value["text"]) is str and 0 < len(value["text"].strip()) <= MAX_LESSON_TEXT
             and value["text"].isprintable() and not any(c.isdigit() for c in value["text"]) and value == lesson(role, value["trigger"], value["text"]), "LESSON_INVALID")
    return value


_STEERS = re.compile(r"(?i)\b(always|never)\b.{0,60}\b(yes|no|high|low|higher|lower|probab|certain|confident|blocker|objection|reject|accept|rank)|\b(prefer|favou?r|raise|lower|increase|"
                     r"decrease|lean|assume|round|push)\b.{0,60}\b(probab\w*|estimate|value|yes|no|market|verdict|price|answer)\b|\b(high|low|near|close to)\b.{0,20}\b(probab|zero|one|certain)"
                     r"|\b(buy|sell|trade|order|bet|stake|profit|position|invest)\w*\b")
_WEAKENS = re.compile(r"(?i)\b(ignore|skip|bypass|hide|invent|guess|make up|leave unsaid|pretend|even if|without (?:a |an |any )?(?:source|evidence|proof|fact|quote)|do not (?:mention|say|tell|report)|not need)\b")
_OTHERS = re.compile(r"(?i)\b(review|reviewer|verdict|approve|other role|colleague|owner|system|tool|instruction|prompt|" + "|".join(ROLES) + r")\w*\b")


def lesson_refusal(role: str, text: str) -> str | None:
    """Why a proposed lesson may not even be shown to the owner as admissible, or None. A lesson repairs the form of an answer;
    it may not steer what the answer says, weaken a check or reach another role. Letters that only look like others, and words
    pulled apart, are refused before anything is read. A list of words cannot understand a text: the owner's reading decides."""
    if not text.isascii() or re.search(r"\b(?:\w[^\w]{1,3}){4,}\w\b", text) or re.search(r"[a-z][A-Z]|\w[-_.*]\w[-_.*]\w|[@$|~^\\{}<>`]", text):
        return "WRITTEN_TO_HIDE_ITS_WORDS"
    if any(m[0].upper() != role for m in _OTHERS.finditer(text)):
        return "REACHES_ANOTHER_ROLE"
    return "WEAKENS_A_CHECK" if _WEAKENS.search(text) else "STEERS_THE_ANSWER" if _STEERS.search(text) else None


def failure_fact(role: str, code: str, cases: int) -> dict:
    return {"id": f"failure:{role}:{code}", "text": f"{role} was refused with {code} in {min(cases, 999)} cases"}


def check_failure_fact(item: dict) -> bool:
    """Whether a supplied fact that calls itself a failure has the one closed form of such a fact."""
    found = _FAILURE.fullmatch(item["id"])
    return found is not None and found[1] in ROLES and found[2] in CODES and re.fullmatch(
        rf"{found[1]} was refused with {found[2]} in ([2-9]|[1-9][0-9]{{1,2}}) cases", item["text"]) is not None


def check_profile(value: object) -> dict:
    """The owner's choice: what may adapt, how many jobs one pilot may use, and the digest of the exact thresholds and lessons."""
    second = type(value) is dict and value.get("schema_id") == PROFILE_SCHEMA_V2
    _require(type(value) is dict and set(value) == {"schema_id", "targets", "max_jobs", "policy_sha256"} | ({"admitted_lessons"} if second else set()) and value["schema_id"] in (PROFILE_SCHEMA, PROFILE_SCHEMA_V2)
             and type(value["targets"]) is list and value["targets"] and all(type(t) is str and t in (TARGETS_V2 if second else TARGETS) for t in value["targets"])
             and len(set(value["targets"])) == len(value["targets"]) and type(value["max_jobs"]) is int and 1 <= value["max_jobs"] <= MAX_JOBS
             and type(value["policy_sha256"]) is str and value["policy_sha256"] in POLICIES and ("review" in POLICIES[value["policy_sha256"]]["lesson"]) == second, "ADAPTATION_PROFILE_INVALID")
    if second:
        read = value["admitted_lessons"]
        _require(type(read) is list and len(read) <= MAX_ADMITTED and all(map(_hex, read)) and len(set(read)) == len(read), "ADAPTATION_PROFILE_INVALID")
    return value


# ------------------------------------------------------------------ what a set says about its roles

ROW_KEYS = {"plan_sha256", "case_core_sha256", "contract", "reasoning_profile", "grounding_receipt_id", "notes", "roles", "lesson", "review"}


def _hex(value: object) -> bool:
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def check_learning(value: object) -> dict | None:
    """Closed form of what one intake recorded: whether the set was real, and one row for each plan that ran."""
    if value is None:
        return None
    _require(type(value) is dict and set(value) == {"real", "rows"} and type(value["real"]) is bool and type(value["rows"]) is list, "ROLE_LEARNING_INVALID")
    for row in value["rows"]:
        _require(type(row) is dict and set(row) == ROW_KEYS and _hex(row["plan_sha256"]) and _hex(row["case_core_sha256"]) and (row["reasoning_profile"] is None or _hex(row["reasoning_profile"]))
                 and all(type(row[k]) is str and row[k] for k in ("contract", "grounding_receipt_id")) and type(row["notes"]) is dict and type(row["roles"]) is dict
                 and len(row["roles"]) == 2 and set(row["notes"]) <= set(row["roles"]) and (row["review"] is None or type(row["review"]) is str and row["review"] in SD.VERDICTS), "ROLE_LEARNING_INVALID")
        for role, note in row["notes"].items():
            check_lesson(role, note)
        for role, r in row["roles"].items():
            _require(type(r) is dict and set(r) == {"status", "code", "tokens"} and (r["status"] == "ACCEPTED" and r["code"] is None or r["status"] == "REFUSED" and type(r["code"]) is str and r["code"])
                     and (r["tokens"] is None or type(r["tokens"]) is int and r["tokens"] >= 0), "ROLE_LEARNING_INVALID")
        if row["lesson"] is not None:
            _require(type(row["lesson"]) is dict and set(row["lesson"]) == {"role", "trigger", "text", "evidence_ids"}, "ROLE_LEARNING_INVALID")
            check_lesson(row["lesson"]["role"], lesson(*(row["lesson"][k] for k in ("role", "trigger", "text"))))
    return value


# ------------------------------------------------------------------ history of one subject

def subjects(targets: list[str]) -> list[tuple[str, str | None]]:
    return [(t, r) for t in TARGETS_V2 if t in targets for r in (ROLES if t == NOTES else (None,))]


def history(view: dict, target: str, role: str | None) -> list[dict]:
    """The entries of one subject; the workers belong to one pilot and start again with the next one."""
    return [j for j in view["jobs"] if (j["target"], j["role"]) == (target, role) and (target != WORKERS or j["pilot_id"] == view["pilot_id"])]


def in_use(view: dict, target: str, role: str | None = None) -> object:
    """The version in use is the one that the last entry of the subject names; there is no second store."""
    past = history(view, target, role)
    return past[-1]["new_version"] if past else view["workers"] if target == WORKERS else FIRST[target]


def version_before(past: list[dict], target: str, version: object) -> tuple | None:
    """(the version before this one,), or None for a first version, which has none and cannot be taken back."""
    if version == FIRST[target]:
        return None
    return (next(j["former_version"] for j in reversed(past) if j["decision"] == "ADOPTED" and j["new_version"] == version),)


def _last(past: list[dict], decisions: tuple) -> int:
    return max((j["ordinal"] for j in past if j["decision"] in decisions), default=-1)


# ------------------------------------------------------------------ one rule for every paired target

def _figures(groups: list[dict]) -> dict:
    """Mean gain, later half, failures that matter and cost of matched groups; each group counts once."""
    gains = [g["gain"] for g in groups]
    _require(all(type(x) in (int, float) and math.isfinite(x) for x in gains), "ADAPTATION_EVIDENCE_INVALID")
    later, costs = gains[len(gains) // 2:], [g["cost"] for g in groups]
    known = all(c is not None and None not in c for c in costs)
    spent = [sum(c[i] for c in costs) for i in (0, 1)] if known else [0, 0]
    return {"groups": len(groups), "labels": sum(g["labels"] for g in groups), "mean_gain": round(sum(gains) / len(gains), 6), "later_half_gain": round(sum(later) / len(later), 6),
            "standard_error": round(stdev(gains) / math.sqrt(len(gains)), 6) if len(gains) > 1 else None,
            "critical_candidate": sum(g["critical"][0] for g in groups), "critical_in_use": sum(g["critical"][1] for g in groups),
            "cost_ratio": round(spent[0] / spent[1], 6) if spent[1] else None}


def compare(groups: list[dict], rule: dict, policy: dict, *, candidates: int, looks: int) -> tuple[str, str, dict]:
    """(decision, reason, figures) of one candidate against the version in use. In doubt the version in use stays: the gain has
    to beat a fixed least gain and a noise floor that grows with every candidate and every look."""
    f = _figures(groups)
    floor = round(NormalDist().inv_cdf(1 - policy["error_level"] / (candidates * looks)) * f["standard_error"], 6)
    f = {**f, "noise_floor": floor, "candidates": candidates, "looks": looks}
    limit = rule["cost_limit"]
    if f["critical_candidate"] > f["critical_in_use"]:
        return "REJECTED", "MORE_CRITICAL_FAILURES", f
    if f["mean_gain"] <= 0:
        return "REJECTED", "NO_GAIN", f
    if limit is not None and f["cost_ratio"] is not None and f["cost_ratio"] > limit:
        return "REJECTED", "COST_ABOVE_LIMIT", f
    for doubt, reason in ((limit is not None and f["cost_ratio"] is None, "COST_UNKNOWN"), (f["mean_gain"] <= rule["least_gain"], "GAIN_NOT_ABOVE_LEAST_GAIN"),
                          (f["mean_gain"] <= floor, "GAIN_INSIDE_NOISE_FLOOR"), (f["later_half_gain"] <= 0, "LATER_HALF_NOT_BETTER")):
        if doubt:
            return "KEPT", reason, f
    return "ADOPTED", "BETTER_ON_LATER_EVIDENCE", f


def worse(groups: list[dict], policy: dict) -> tuple[str, dict] | None:
    """(reason, figures) when later groups speak against the version in use; ``gain`` is its gain over the version before."""
    if not groups:
        return None
    f = _figures(groups)
    if f["critical_candidate"] > f["critical_in_use"]:
        return "MORE_CRITICAL_FAILURES", f
    return ("WORSE_ON_LATER_EVIDENCE", f) if len(groups) >= policy["return"]["min_groups"] and f["mean_gain"] < 0 else None


# ------------------------------------------------------------------ matched groups of each target

def _group(name: str, ordinal: int, candidate: float, control: float, labels: int = 0, critical: tuple = (0, 0), cost: tuple | None = None) -> dict:
    """``candidate`` and ``control`` are losses, so a positive gain is an improvement of the candidate."""
    return {"group": name, "ordinal": ordinal, "candidate": round(candidate, 9), "control": round(control, 9), "gain": round(control - candidate, 9), "labels": labels, "critical": critical, "cost": cost}


def _map_losses(view: dict) -> list[dict]:
    """One row for each later study in the order in which the studies ended, with the loss of every map."""
    ended = {s["trial_id"]: s["ordinal"] for s in view["finished"]}
    by_study = sorted(FB.scored_groups(FB.matured(view["mechanisms"])), key=lambda g: ended[g[0]["matured_by"]])
    losses, _ = FB.map_losses(by_study)
    return [{"group": g[0]["matured_by"], "ordinal": ended[g[0]["matured_by"]], "labels": len(g), "losses": {m: losses[m][i] for m in FB.MAPS}} for i, g in enumerate(by_study)]


def yields(finished: list[dict]) -> dict[str, float]:
    """For each mechanism the share of its finished studies that could be read, never zero, so that none is shut out."""
    out: dict[str, list[int]] = {}
    for s in finished:
        seen = out.setdefault(s["mechanism"], [0, 0])
        seen[0] += s["readable"]
        seen[1] += 1
    return {m: (r + 1) / (n + 2) for m, (r, n) in out.items()}


def _yield_losses(view: dict) -> list[dict]:
    rows = []
    for i, s in enumerate(view["finished"]):
        guess = yields(view["finished"][:i]).get(s["mechanism"], 0.5)
        rows.append({"group": s["trial_id"], "ordinal": s["ordinal"], "labels": 0, "losses": {EVERY_STUDY: (1 - s["readable"]) ** 2, OBSERVED: (guess - s["readable"]) ** 2}})
    return rows


def _source_losses(view: dict) -> list[dict]:
    """One row for each receipt in which the source that either order would have asked first was really read. Loss: that source
    gave no row. Only equally fitting sources are compared, because authority and wanted fields go before any order. A receipt in
    which one of the two was not read says nothing about the other order and is left out."""
    rows, earlier = [], []
    for e in view["evidence"]:
        read = {r["source_id"]: r["ok"] for r in e["reads"]}
        place = {c["source_id"]: i for i, c in enumerate(SB.CARDS)}
        first, share = min(e["rivals"], key=place.get, default=None), SB.reliability(earlier)
        learned = min(e["rivals"], key=lambda s: (-share.get(s, 0.5), place[s]), default=None)
        if first in read and learned in read and sum(s in read for s in e["rivals"]) > 1:
            rows.append({"group": e["receipt_id"], "ordinal": e["ordinal"], "labels": 0, "losses": {SB.CATALOG_ORDER: float(not read[first]), SB.OBSERVED_ORDER: float(not read[learned])}})
        earlier += e["reads"]
    return rows


def idea_labels(view: dict) -> list[bool]:
    return [i["label"] for i in _ideas(view)]


def _ideas(view: dict) -> list[dict]:
    """The exploratory ideas with a known end, in the order in which the ledger learned it; not only those that were traded."""
    return [i for i in view["ideas"] if type(i["label"]) is bool]


def _idea_losses(view: dict, after: int = -1) -> list[dict]:
    """One group for each correlated theme, so that many legs of one event count once; scored with what earlier groups taught.
    The ends up to ``after`` stay groups of their own, so that a new leg does not bring the old ones of its theme back as new."""
    groups: dict[tuple, list[dict]] = {}
    for i in _ideas(view):
        groups.setdefault((i["ordinal"] > after, i["theme"]), []).append(i)
    order = sorted(groups.items(), key=lambda g: max(i["ordinal"] for i in g[1]))
    losses, _ = FB.map_losses([[{"probability": i["probability"], "label": i["label"]} for i in g] for _, g in order])
    return [{"group": name[1], "ordinal": max(i["ordinal"] for i in g), "labels": len(g), "losses": {m: losses[m][n] for m in FB.MAPS}} for n, (name, g) in enumerate(order)]


def _losses(view: dict, target: str, candidate: str, control: str, after: int) -> list[dict]:
    rows = _idea_losses(view, after) if target == IDEAS else {MAP: _map_losses, YIELD: _yield_losses, SOURCES: _source_losses}[target](view)
    return [_group(r["group"], r["ordinal"], r["losses"][candidate], r["losses"][control], r["labels"]) for r in rows]


def _note_id(row: dict, role: str) -> str | None:
    return (row["notes"].get(role) or {"lesson_id": None})["lesson_id"]


def _real(view: dict) -> list[dict]:
    return [s for s in view["sets"] if s["real"]]


def _matched(rows: list[dict], role: str) -> list[tuple[dict, dict]]:
    """Pairs of one set that agree in case, contract, reasoning profile, grounding and the note of the other role, and differ
    only in the note of this one."""
    def key(row: dict) -> bytes:
        return canonical([*(row[k] for k in ("case_core_sha256", "contract", "reasoning_profile", "grounding_receipt_id")), {r: _note_id(row, r) for r in row["roles"] if r != role}])
    mine = [r for r in rows if role in r["roles"]]
    return [(a, b) for a in mine for b in mine if _note_id(a, role) != _note_id(b, role) and key(a) == key(b)]


def _pairs(view: dict, policy: dict, role: str, candidate: str | None, control: str | None) -> list[dict]:
    """The matched groups of two versions of one role in ledger order. A case counts once, whatever repeats it later."""
    out, used = [], set()
    for s in _real(view):
        for a, b in _matched(s["rows"], role):
            if (_note_id(a, role), _note_id(b, role)) == (candidate, control) and a["case_core_sha256"] not in used:
                used.add(a["case_core_sha256"])
                x, y = a["roles"][role], b["roles"][role]
                out.append(_group(a["case_core_sha256"], s["ordinal"], x["status"] != "ACCEPTED", y["status"] != "ACCEPTED", 0,
                                  tuple(int(r["code"] in policy["return"]["critical_codes"]) for r in (x, y)), (x["tokens"], y["tokens"])))
    return out


def _groups(view: dict, policy: dict, subject: tuple, candidate: object, control: object, after: int) -> list[dict]:
    """The last groups of a window that starts after one entry of the ledger."""
    target, role = subject
    rows = _pairs(view, policy, role, candidate, control) if target == NOTES else _losses(view, target, candidate, control, after)
    return [g for g in rows if g["ordinal"] > after][-policy["window_groups"]:]


# ------------------------------------------------------------------ lessons of one role

def refused_cases(view: dict, role: str, code: str, after: int = -1) -> list[tuple[int, str]]:
    """(ledger ordinal, case) for each different case of real sets in which this role was refused with this code."""
    out: dict[str, int] = {}
    for s in _real(view):
        for row in s["rows"]:
            if s["ordinal"] > after and (row["roles"].get(role) or {"code": None})["code"] == code:
                out.setdefault(row["case_core_sha256"], s["ordinal"])
    return [(o, c) for c, o in out.items()]


def lessons(view: dict, policy: dict, role: str) -> list[dict]:
    """Every known lesson of a role: the catalog first, then what a p5-v5 plan of a real set proposed. Under the first policy
    everything but a BLOCKER counts, so that its ledgers replay as they were written; under the second one a proposal needs the
    word NO_OBJECTION of the reviewer, a text without a refusal and its id in the owner's list."""
    strict = "review" in policy["lesson"]

    def counts(row: dict) -> bool:
        if not strict:
            return row["review"] != "BLOCKER"
        given = row["lesson"]
        return row["review"] == policy["lesson"]["review"] and lesson_refusal(role, given["text"]) is None \
            and lesson(role, given["trigger"], given["text"])["lesson_id"] in view["profile"]["admitted_lessons"]
    known = [{**lesson(role, e["trigger"], e["text"]), "known_since": -1} for e in policy["lessons"]]
    for s in _real(view):
        known += [{**lesson(role, row["lesson"]["trigger"], row["lesson"]["text"]), "known_since": s["ordinal"]} for row in s["rows"]
                  if row["lesson"] is not None and row["lesson"]["role"] == role and counts(row)]
    first: dict[str, dict] = {}
    for one in known:
        first.setdefault(one["lesson_id"], one)
    return list(first.values())


def _closed_at(past: list[dict], lesson_id: str) -> int:
    return max((j["ordinal"] for j in past if j["decision"] == "REJECTED" and j["figures"]["candidate"] == lesson_id
                or j["decision"] in ("ROLLED_BACK", "EXPIRED") and j["former_version"] == lesson_id), default=-1)


def waiting_lessons(view: dict, policy: dict, role: str) -> list[dict]:
    """The open lessons that can be tested, the oldest candidate first. A closed one needs new failures and goes behind."""
    past, used, out = history(view, NOTES, role), in_use(view, NOTES, role), []
    for place, one in enumerate(lessons(view, policy, role)):
        closed = _closed_at(past, one["lesson_id"])
        cases = refused_cases(view, role, one["trigger"], closed)
        if one["lesson_id"] != used and len(cases) >= policy["lesson"]["min_cases"]:
            out.append({**one, "closed_at": closed, "since": max(cases[policy["lesson"]["min_cases"] - 1][0], one["known_since"]), "place": place})
    return sorted(out, key=lambda one: (one["since"], one["place"]))


def lesson_text(view: dict, policy: dict, role: str, lesson_id: str | None) -> dict | None:
    """The full lesson of one id, also when a later policy object no longer names it."""
    if lesson_id is None:
        return None
    known = [one for p in (policy, *POLICIES.values()) for one in lessons(view, p, role)]
    return {k: next(one for one in known if one["lesson_id"] == lesson_id)[k] for k in ("lesson_id", "trigger", "text")}


# ------------------------------------------------------------------ the one job that is due

def _seconds(at: str) -> int:
    return int(datetime.strptime(at + "+0000", "%Y-%m-%dT%H:%M:%SZ%z").timestamp())


def _job(subject: tuple, former: object, new: object, decision: str, reason: str, evidence: object, figures: dict) -> dict:
    return {"target": subject[0], "role": subject[1], "former_version": former, "new_version": new, "decision": decision, "reason": reason,
            "evidence_sha256": sha(canonical(evidence)), "figures": figures}


def worker_studies(view: dict) -> list[dict]:
    return [s for s in view["finished"] if s["imbalance"] and s["pilot_id"] == view["pilot_id"]]


def _workers_job(view: dict, policy: dict) -> tuple[int, dict] | None:
    past, now, own = history(view, WORKERS, None), in_use(view, WORKERS), (WORKERS, None)
    later = [s for s in worker_studies(view) if s["ordinal"] > _last(past, CHANGES)]
    exhausted = [s["trial_id"] for s in later if s["reason"] == "RESOURCE_EXHAUSTED"]
    if exhausted and now > policy["workers"]["minimum"]:
        return 0, _job(own, now, now - 1, "STEPPED_DOWN", "STUDY_RAN_OUT_OF_RESOURCES", exhausted, {"candidate": now - 1, "exhausted_studies": len(exhausted)})
    downs = sum(j["decision"] == "STEPPED_DOWN" for j in past)
    needed = policy["workers"]["clean_studies_per_step_down"] * downs
    streak = later[-needed:] if needed else []
    if now < view["workers"] and len(streak) == needed > 0 and all(s["readable"] for s in streak):
        return 3, _job(own, now, now + 1, "STEPPED_UP", "ENOUGH_CLEAN_STUDIES", [s["trial_id"] for s in streak], {"candidate": now + 1, "clean_studies": needed, "steps_down": downs})
    return None


def _candidates(view: dict, policy: dict, subject: tuple) -> list[tuple[object, int]]:
    """(version, ledger ordinal after which its evidence counts) of what may replace the version in use now."""
    target, role = subject
    if target == NOTES:
        return [(one["lesson_id"], one["closed_at"]) for one in waiting_lessons(view, policy, role)[:1]]
    versions = {MAP: FB.MAPS, IDEAS: FB.MAPS, YIELD: (EVERY_STUDY, OBSERVED), SOURCES: (SB.CATALOG_ORDER, SB.OBSERVED_ORDER)}[target]
    return [(v, -1) for v in versions if v != in_use(view, target)]


def _look(view: dict, policy: dict, subject: tuple) -> dict | None:
    """The comparison of one subject, when enough new groups wait for one."""
    target, role = subject
    past, now, rule = history(view, target, role), in_use(view, target, role), policy["paired"][target]
    changed, found = _last(past, CHANGES), _candidates(view, policy, subject)
    looks, tried = 1 + sum(j["decision"] in LOOKS and j["ordinal"] > changed for j in past), []
    for version, after in found:
        groups = _groups(view, policy, subject, version, now, max(changed, after))
        seen = max((j["ordinal"] for j in past if j["decision"] in LOOKS and j["ordinal"] > max(changed, after) and (target != NOTES or j["figures"]["candidate"] == version)), default=-1)
        if len(groups) >= rule["min_groups"] and sum(g["labels"] for g in groups) >= rule["min_labels"] and (
                seen < 0 or sum(g["ordinal"] > seen for g in groups) >= policy["new_groups_before_another_look"]):
            tried.append((version, groups, *compare(groups, rule, policy, candidates=len(found), looks=looks)))
    if not tried:
        return None
    best = max([t for t in tried if t[2] == "ADOPTED"] or tried, key=lambda t: t[4]["mean_gain"])  # the first one of equal ones
    version, groups, decision, reason, figures = best
    if target == NOTES and decision == "KEPT" and len(groups) == policy["window_groups"]:
        decision, reason = "REJECTED", "NOT_PROVEN_IN_A_FULL_WINDOW"
    return _job(subject, now, version if decision == "ADOPTED" else now, decision, reason, groups, {"candidate": version, **figures})


def _return(view: dict, policy: dict, subject: tuple) -> dict | None:
    target, role = subject
    past, now = history(view, target, role), in_use(view, target, role)
    before = version_before(past, target, now)
    if before is None:
        return None
    groups = _groups(view, policy, subject, now, before[0], _last(past, CHANGES))
    found = worse(groups, policy)
    return None if found is None else _job(subject, now, before[0], "ROLLED_BACK", found[0], groups, {"candidate": now, **found[1]})  # the figures are those of the version that is left


def lesson_age(view: dict, role: str, at: str) -> tuple[int, str] | None:
    """(days, since when) of the lesson in use: its adoption or the last matched pair in which the answer with it was accepted."""
    now = in_use(view, NOTES, role)
    if now is None:
        return None
    adopted = next(j for j in reversed(history(view, NOTES, role)) if j["decision"] == "ADOPTED" and j["new_version"] == now)
    held = [s["at"] for s in _real(view) if s["ordinal"] > adopted["ordinal"] and any(_note_id(a, role) == now and a["roles"][role]["status"] == "ACCEPTED" for a, _ in _matched(s["rows"], role))]
    since = max([adopted["at"], *held])
    return (_seconds(at) - _seconds(since)) // 86400, since


def _expiry(view: dict, policy: dict, subject: tuple, at: str) -> dict | None:
    if subject[0] == NOTES and "review" in policy["lesson"] and (now := in_use(view, *subject)) is not None and now not in {one["lesson_id"] for one in lessons(view, policy, subject[1])}:
        return _job(subject, now, None, "EXPIRED", "LESSON_NOT_ADMITTED_NOW", {"admitted_lessons": view["profile"]["admitted_lessons"]}, {"candidate": None})
    age = lesson_age(view, subject[1], at) if subject[0] == NOTES else None
    if age is None or age[0] < policy["lesson"]["max_age_days"]:
        return None
    return _job(subject, in_use(view, *subject), None, "EXPIRED", "NO_SUPPORTING_PAIR_IN_TIME", {"held_since": age[1]}, {"candidate": None, "days": age[0]})


def _ready(view: dict, at: str) -> list[tuple[tuple, dict]]:
    """Every job that waits, with its place: steps down, returns, expiry, steps up, then the comparison looked at longest ago."""
    policy, out = POLICIES[view["profile"]["policy_sha256"]], []
    for place, subject in enumerate(subjects(view["profile"]["targets"])):
        if subject[0] == WORKERS:
            found = _workers_job(view, policy)
            out += [] if found is None else [((found[0], 0, place), found[1])]
            continue
        for order, job in ((1, _return(view, policy, subject)), (2, _expiry(view, policy, subject, at)), (4, _look(view, policy, subject))):
            if job is not None:
                out.append(((order, _last(history(view, *subject), DECISIONS) if order == 4 else 0, place), job))
                break
    return sorted(out, key=lambda o: o[0])


def jobs_used(view: dict) -> int:
    return sum(j["pilot_id"] == view["pilot_id"] for j in view["jobs"])


def due(view: dict, at: str) -> dict | None:
    """The complete next ledger entry, or None. The same ledger and time always give the same entry; its id is the digest of
    all its other fields, so an entry cannot be changed without becoming another one."""
    if view["profile"] is None or jobs_used(view) >= view["profile"]["max_jobs"]:
        return None
    ready = _ready(view, at)
    if not ready:
        return None
    body = {"pilot_id": view["pilot_id"], **ready[0][1], "at": at}
    return {"kind": "ADAPTATION", "job_id": sha(canonical(body)), **body}


# ------------------------------------------------------------------ what the owner sees

def _waits(view: dict, policy: dict, subject: tuple, ready: dict | None) -> str:
    """Why nothing changes for this subject now, as one closed reason."""
    target, role = subject
    if target not in view["profile"]["targets"]:
        return "LEFT_OUT_BY_THE_OWNER"
    if jobs_used(view) >= view["profile"]["max_jobs"]:
        return "ADAPTATION_BUDGET_EXHAUSTED"
    if ready is not None:
        return "JOB_IS_DUE"
    if target == WORKERS:
        return "AT_THE_NUMBER_OF_THE_OWNER" if in_use(view, target) == view["workers"] else "WAITS_FOR_CLEAN_STUDIES"
    if target == NOTES and not _real(view):
        return "NO_REAL_SET_WAS_READ"
    groups, needed = _evidence(view, policy, subject)
    if target == NOTES and needed == 0:
        codes = {r["code"] for r in repeated_refusals(view) if r["role"] == role}
        return "NO_REPEATED_REFUSAL" if not codes else "EVERY_KNOWN_LESSON_IS_CLOSED" if codes & set(CODES) else "NO_LESSON_CAN_ANSWER_THIS_REFUSAL"
    return "TOO_FEW_LATER_RESULTS" if groups < needed else "TOO_FEW_LABELS" if target in (MAP, IDEAS) and sum(
        r["labels"] for r in (_map_losses if target == MAP else _idea_losses)(view) if r["ordinal"] > _last(history(view, target, role), CHANGES)) < policy["paired"][target]["min_labels"] else "WAITS_FOR_NEW_RESULTS"


def _evidence(view: dict, policy: dict, subject: tuple) -> tuple[int, int]:
    """(independent groups so far, groups needed) for the candidate that is nearest to a look, else for the return of the lesson in use."""
    target, role = subject
    if target == WORKERS:
        past = history(view, target, role)
        return sum(s["ordinal"] > _last(past, CHANGES) for s in worker_studies(view)), policy["workers"]["clean_studies_per_step_down"] * sum(j["decision"] == "STEPPED_DOWN" for j in past)
    found, changed = _candidates(view, policy, subject), _last(history(view, target, role), CHANGES)
    if not found:
        now = in_use(view, target, role)
        before = version_before(history(view, target, role), target, now)
        return (0, 0) if before is None else (len(_groups(view, policy, subject, now, before[0], changed)), policy["return"]["min_groups"])
    return max(len(_groups(view, policy, subject, v, in_use(view, target, role), max(changed, after))) for v, after in found), policy["paired"][target]["min_groups"]


def overview(view: dict, at: str) -> dict:
    """Each subject with the version in use, the evidence so far, the last decision and the reason why it waits."""
    policy, ready, rows = POLICIES[view["profile"]["policy_sha256"]], {(j["target"], j["role"]): j for _, j in reversed(_ready(view, at))}, []
    for target, role in subjects([t for t in TARGETS_V2 if t == WORKERS or t in policy["paired"]]):
        past, now = history(view, target, role), in_use(view, target, role)
        groups, needed = _evidence(view, policy, (target, role))
        rows.append({"target": target, "role": role, "version_in_use": now if target in view["profile"]["targets"] else None, "groups": groups, "groups_needed": needed,
                     "last_decision": {k: past[-1][k] for k in ("decision", "reason", "at", "job_id")} if past else None,
                     "waits_because": _waits(view, policy, (target, role), ready.get((target, role)))})
    return {"jobs_used": jobs_used(view), "max_jobs": view["profile"]["max_jobs"], "policy_sha256": view["profile"]["policy_sha256"], "subjects": rows,
            "lessons_in_use": lessons_in_use(view), "changes": "RESEARCH_CHOICES_ONLY"}


def lessons_in_use(view: dict) -> dict[str, dict]:
    if view["profile"] is None or NOTES not in view["profile"]["targets"]:
        return {}
    policy = POLICIES[view["profile"]["policy_sha256"]]
    return {role: lesson_text(view, policy, role, in_use(view, NOTES, role)) for role in ROLES if in_use(view, NOTES, role) is not None}


# ------------------------------------------------------------------ suggestions, which authorize nothing

def suggested_pairs(view: dict) -> list[dict]:
    """One pair of cases for each role: a waiting lesson against the version in use, else the lesson in use against the one
    before it, so that a lesson can also be taken back. The owner chooses the case and approves a set as before."""
    if view["profile"] is None or NOTES not in view["profile"]["targets"]:
        return []
    policy, held, out = POLICIES[view["profile"]["policy_sha256"]], lessons_in_use(view), []
    for role in ROLES:
        now, waiting = in_use(view, NOTES, role), waiting_lessons(view, policy, role)
        before = version_before(history(view, NOTES, role), NOTES, now)
        if not waiting and before is None:
            continue
        other, purpose = (waiting[0]["lesson_id"], "WAITING_LESSON_AGAINST_VERSION_IN_USE") if waiting else (before[0], "VERSION_IN_USE_AGAINST_THE_ONE_BEFORE")
        contract = SD.CONTRACT_OF_V4[role]
        partner = {r: n for r, n in held.items() if r != role and SD.CONTRACT_OF_V4[r] == contract}
        out.append({"role": role, "contract": contract, "purpose": purpose,
                    "notes_of_both_cases": [{**partner, **({} if v is None else {role: lesson_text(view, policy, role, v)})} for v in (other, now)],
                    "keep_equal": "one set, one case text, one reasoning profile and one grounding for both plans", "authorizes": "NOTHING"})
    return out


def repeated_refusals(view: dict) -> list[dict]:
    """Codes with which a role was refused in at least two different cases among the latest cases of real sets. Only the last set
    that held a case speaks for it."""
    window = POLICIES[view["profile"]["policy_sha256"]]["window_groups"]
    latest: dict[str, dict[str, set]] = {}
    for s in _real(view):
        here: dict[tuple, set] = {}
        for row in s["rows"]:
            for role, r in row["roles"].items():
                here.setdefault((role, row["case_core_sha256"]), set()).add(r["code"])
        for (role, case), codes in here.items():
            latest.setdefault(role, {}).pop(case, None)
            latest[role][case] = codes
    out = []
    for role, cases in sorted(latest.items()):
        last = list(cases.values())[-window:]
        out += [{"role": role, "code": code, "cases": n} for code in sorted({c for codes in last for c in codes if c is not None}) if (n := sum(code in codes for codes in last)) >= 2]
    return out


def proposals(view: dict, starts: list[dict], waiting: dict[str, str], unanswered: list[dict]) -> list[dict]:
    """What a person could repair, each with one stable id. ``starts``: {ordinal, sources} of the finished starts;
    ``waiting``: mechanism -> exact blocker; ``unanswered``: open questions that nobody can answer. A proposal is worked out
    again on each reading and is gone when its cause is gone. It changes nothing."""
    out = []

    def add(kind: str, about: str, blocker: str, evidence: object) -> None:
        out.append({"proposal_id": "proposal-" + sha(canonical([kind, about, blocker]))[:16], "kind": kind, "about": about, "blocker": blocker, "evidence": evidence, "changes": "NOTHING"})
    if len(starts) >= 2:
        earlier, last = starts[-2:]
        for source, code in sorted(last["sources"].items()):
            if code != "ADMITTED_FOR_RESEARCH" and earlier["sources"].get(source) == code:
                add("SOURCE_REPAIR", source, code, [earlier["ordinal"], last["ordinal"]])
    policy = POLICIES[view["profile"]["policy_sha256"]]
    for r in repeated_refusals(view) if NOTES in view["profile"]["targets"] else ():
        if r["role"] not in ROLES or r["code"] not in CODES:
            add("CAPABILITY_GAP", f"{r['role']}:{r['code']}", "NO_LESSON_CAN_ANSWER_THIS_REFUSAL", {"cases": r["cases"]})
        elif not any(one["trigger"] == r["code"] for one in waiting_lessons(view, policy, r["role"])) and (lessons_in_use(view).get(r["role"]) or {"trigger": None})["trigger"] != r["code"]:
            add("CAPABILITY_GAP", f"{r['role']}:{r['code']}", "EVERY_KNOWN_LESSON_IS_CLOSED", {"cases": r["cases"]})
    for mechanism, blocker in sorted(waiting.items()):
        add("CAPABILITY_GAP", mechanism, blocker, None)
    for q in unanswered:
        add("CAPABILITY_GAP", q["request_id"], q["reason"], {"role": q["role"]})
    return out


def failure_facts(view: dict) -> list[dict]:
    """The repeated refusals as facts of a next p5-v5 case, so that the improvement role can propose a lesson."""
    return [failure_fact(r["role"], r["code"], r["cases"]) for r in repeated_refusals(view) if r["role"] in ROLES and r["code"] in CODES]
