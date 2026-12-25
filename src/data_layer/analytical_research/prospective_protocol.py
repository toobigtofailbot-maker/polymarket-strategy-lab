"""The registered comparison of a baseline and a wider search on data nobody has read (S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01).

The rules are the ones registered in ``docs/research_platform_runtime_baseline_contract.md`` before any such data existed;
this module only holds them as records and checks: 240 consecutive unread hours of one source, hours 1 to 120 for the search of both
arms and 121 to 240 for one confirmation, at most one nominated point per arm, one opening, one result.

Pure: no file, clock, process or network. Records are chained by digest, so a later one names exactly what it rests on. The
confirmation hours are known here only as digests until both nominations exist. Nothing here fetches data, starts a cycle,
qualifies an edge or changes a limit.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import random
import re

from src.data_layer.analytical_research import mechanism_evaluators as ME
from src.data_layer.analytical_research import research_optimization as RO
from src.data_layer.analytical_research.research_optimization import _require, canonical, sha

SOURCE_SCHEMA = "s10-prospective-source-v2"  # version 1 had no declared feeds; it was never released and is refused
PLAN_SCHEMA = "s10-prospective-plan-v2"
OWNER_SCHEMA = "s10-prospective-owner-record-v1"
NOMINATION_SCHEMA = "s10-prospective-nomination-v1"
OPENING_SCHEMA = "s10-prospective-opening-v1"
RESULT_SCHEMA = "s10-prospective-result-v1"
ARMS = ("BASELINE", "ADAPTIVE")
RULES = {"search_hours": 120, "confirmation_hours": 120, "starts_per_arm": 24, "points_per_arm": 1, "nominated_by": "BEST_LOWER_BOUND",
         "arms": {"BASELINE": {"ceiling": "BASELINE", "selection": "FIXED"}, "ADAPTIVE": {"ceiling": "AGGRESSIVE", "selection": "ADAPTIVE"}},
         "alpha": "0.05", "alpha_divided_by": "NOMINATED_POINTS", "block_hours": RO.BLOCK_HOURS, "min_blocks": RO.MIN_BLOCKS,
         "min_priced_signals": RO.MIN_PRICED, "net_of": ["DISPLAYED_COST", "VERIFIED_FEES", "ONE_CENT_PER_SHARE"], "extension": "NEVER",
         "no_point": "NO_TRADE_NET_ZERO"}
HOURS = RULES["search_hours"] + RULES["confirmation_hours"]
MAX_LAG = timedelta(days=7)  # an hour first seen later than this after it ended was filled in afterwards
SOURCE_KEYS = {"schema_id", "source_id", "revision", "feeds", "rights", "fees", "hours"}
OWNER_KEYS = {"schema_id", "kind", "decision", "record_id", "approver", "source_id", "revision", "statement", "document_sha256", "decided_at"}
DECISIONS = {"RIGHTS": "RESEARCH_USE_GRANTED", "FEES": "SCHEDULE_VERIFIED"}  # any other decision withdraws the fact
FEE_KEYS = ("rate", "exponent", "from", "to")
FILE = re.compile(r"(?P<feed>[A-Za-z0-9_][A-Za-z0-9_./-]*)/(?P<date>\d{4}-\d{2}-\d{2})/(?P<hour>\d{2})\.[a-z]+")
_HEX, _HOUR, _UTC = re.compile(r"[0-9a-f]{64}"), re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}"), re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def _digest(value: object) -> bool:
    return type(value) is str and _HEX.fullmatch(value) is not None


def _name(value: object) -> bool:
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,200}", value) is not None


def _hour(text: object) -> datetime:
    try:
        _require(type(text) is str and _HOUR.fullmatch(text) is not None, "PROSPECTIVE_SOURCE_INVALID")
        return datetime.strptime(text, "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
    except ValueError:
        raise RO.CycleStop("PROSPECTIVE_SOURCE_INVALID") from None


def _at(text: object, code: str) -> datetime:
    try:
        _require(type(text) is str and _UTC.fullmatch(text) is not None, code)
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise RO.CycleStop(code) from None


def _fee(fee: dict) -> bool:
    return type(fee["rate"]) is str and re.fullmatch(r"0(\.[0-9]{1,6})?", fee["rate"]) is not None and type(fee["exponent"]) is int and 0 <= fee["exponent"] <= 4


# ------------------------------------------------------------------ inventory

def new_inventory(source_id: str, revision: str, feeds: list[str]) -> dict:
    value = {"schema_id": SOURCE_SCHEMA, "source_id": source_id, "revision": revision, "feeds": sorted(feeds), "rights": {"status": "UNKNOWN", "evidence_sha256": None, "decided_at": None},
             "fees": {"status": "UNKNOWN", "evidence_sha256": None, "decided_at": None, "rate": None, "exponent": None, "from": None, "to": None}, "hours": []}
    return check_source(value)


def check_source(value: object) -> dict:
    """The closed inventory of one accumulating source: which hour is held in which bytes, and when each was first seen. The
    feeds are declared before the first capture, and every held hour has exactly one file of each, named for that hour."""
    code = "PROSPECTIVE_SOURCE_INVALID"
    _require(type(value) is dict and set(value) == SOURCE_KEYS and value["schema_id"] == SOURCE_SCHEMA and _name(value["source_id"]) and _name(value["revision"]), code)
    rights, fees, rows, feeds = value["rights"], value["fees"], value["hours"], value["feeds"]
    _require(type(feeds) is list and len(feeds) > 0 and all(map(_name, feeds)) and feeds == sorted(set(feeds)), code)
    _require(type(rights) is dict and set(rights) == {"status", "evidence_sha256", "decided_at"} and rights["status"] in ("RESOLVED", "UNKNOWN"), code)
    _require(type(fees) is dict and set(fees) == {"status", "evidence_sha256", "decided_at", *FEE_KEYS} and fees["status"] in ("VERIFIED", "UNKNOWN"), code)
    for fact in (rights, fees):  # a fact is undecided, or it names the owner record that granted or refused it
        _require(fact["status"] == "UNKNOWN" and fact["evidence_sha256"] is None and fact["decided_at"] is None or _digest(fact["evidence_sha256"]) and _at(fact["decided_at"], code), code)
    _require(_fee(fees) and _hour(fees["from"]) < _hour(fees["to"]) if fees["status"] == "VERIFIED" else all(fees[k] is None for k in FEE_KEYS), code)
    _require(type(rows) is list, code)
    for row in rows:
        _require(type(row) is dict and set(row) == {"hour", "files", "first_seen"} and type(row["files"]) is list and len(row["files"]) > 0
                 and all(type(f) is dict and set(f) == {"path", "sha256"} and _name(f["path"]) and ".." not in f["path"].split("/") and _digest(f["sha256"]) for f in row["files"])
                 and [f["path"] for f in row["files"]] == sorted({f["path"] for f in row["files"]}), code)
        named = [FILE.fullmatch(f["path"]) for f in row["files"]]
        _require(None not in named and all(f"{n['date']}T{n['hour']}" == row["hour"] for n in named) and sorted(n["feed"] for n in named) == feeds, "HOUR_NOT_COMPLETE")
        _require(_at(row["first_seen"], code) >= _hour(row["hour"]) + timedelta(hours=1), "HOUR_SEEN_BEFORE_IT_ENDED")
    hours = [row["hour"] for row in rows]
    _require(hours == sorted(set(hours)), code)
    paths = [f["path"] for row in rows for f in row["files"]]
    _require(len(set(paths)) == len(paths), code)
    return value


def owner_facts(record: object, kind: str, inventory: dict, document_sha256: str, at: str) -> dict:
    """The rights or the fees that one owner record states for exactly this source, about one document whose bytes were at
    hand. This binds who decided what, when and on which text; whether the text says so stays the owner's judgement. Any other
    decision than the granting one withdraws the fact, a record never replaces a later one, and of two records of
    the same second the refusal counts."""
    code = "OWNER_RECORD_INVALID"
    keys = OWNER_KEYS | (set(FEE_KEYS) if kind == "FEES" else set())
    _require(type(record) is dict and set(record) == keys and record["schema_id"] == OWNER_SCHEMA and record["kind"] == kind
             and all(type(record[k]) is str and 0 < len(record[k].strip()) <= 2000 for k in ("record_id", "approver", "statement", "decision")), code)
    _require((record["source_id"], record["revision"]) == (inventory["source_id"], inventory["revision"]), "OWNER_RECORD_OF_ANOTHER_SOURCE")
    _require(record["document_sha256"] == document_sha256, "OWNER_RECORD_OF_ANOTHER_DOCUMENT")
    _require(_at(record["decided_at"], code) <= _at(at, code), code)
    held, own = inventory[kind.lower()], sha(canonical(record))
    granted = record["decision"] == DECISIONS[kind]
    _require(held["decided_at"] is None or held["evidence_sha256"] == own or held["decided_at"] < record["decided_at"]
             or held["decided_at"] == record["decided_at"] and not granted, "OWNER_RECORD_NOT_LATER")
    status = {"status": "UNKNOWN" if not granted else "RESOLVED" if kind == "RIGHTS" else "VERIFIED", "evidence_sha256": own, "decided_at": record["decided_at"]}
    return status if kind == "RIGHTS" else {**status, **{k: record[k] if granted else None for k in FEE_KEYS}}


def add_hours(inventory: dict, captured: list[dict], seen_at: str) -> tuple[dict, dict]:
    """(new inventory, counts). Append-only: the same bytes again change nothing, other bytes for a held hour refuse, and the
    first-seen time of an hour never moves. A capture may stop anywhere and be repeated."""
    held, added, repeated = {row["hour"]: row for row in inventory["hours"]}, 0, 0
    for row in captured:
        files = sorted(({"path": f["path"], "sha256": f["sha256"]} for f in row["files"]), key=lambda f: f["path"])
        known = held.get(row["hour"])
        if known is None:
            held[row["hour"]] = {"hour": row["hour"], "files": files, "first_seen": seen_at}
            added += 1
        else:
            _require(known["files"] == files, "CAPTURED_HOUR_CHANGED")
            repeated += 1
    return check_source({**inventory, "hours": [held[h] for h in sorted(held)]}), {"added": added, "repeated": repeated}


# ------------------------------------------------------------------ readiness

def readiness(source: dict, read_hours: set, sealed: tuple[str, ...], registered: dict) -> dict:
    """What the source has and what is missing for one registered run. ``read_hours``: every hour any study, person or agent
    has read. ``registered``: the {revision, dates} that the evaluator and the cycle of this release accept; a window they
    cannot read is not ready. The first admissible window is taken, never the best looking one."""
    check_source(source)
    why, usable = {"ALREADY_READ": 0, "SEALED": 0, "FILLED_IN_AFTERWARDS": 0}, []
    for row in source["hours"]:
        end = _hour(row["hour"]) + timedelta(hours=1)
        code = ("ALREADY_READ" if row["hour"] in read_hours else "SEALED" if any(token in part.lower() for token in sealed for part in (row["hour"], *(f["path"] for f in row["files"])))
                else "FILLED_IN_AFTERWARDS" if _at(row["first_seen"], "PROSPECTIVE_SOURCE_INVALID") - end > MAX_LAG else None)
        if code is None:
            usable.append(row["hour"])
        else:
            why[code] += 1
    runs: list[list[str]] = []
    for hour in usable:
        if runs and _hour(hour) - _hour(runs[-1][-1]) == timedelta(hours=1):
            runs[-1].append(hour)
        else:
            runs.append([hour])
    window = next((r[:HOURS] for r in runs if len(r) >= HOURS), None)
    fees, longest = source["fees"], max(map(len, runs), default=0)
    priced = window is not None and fees["status"] == "VERIFIED" and _hour(fees["from"]) <= _hour(window[0]) and _hour(window[-1]) < _hour(fees["to"])
    days = set() if window is None else {(_hour(window[0]) + timedelta(hours=i)).strftime("%Y-%m-%d") for i in range(HOURS)}
    codes = [c for c, bad in (("RIGHTS_UNRESOLVED", source["rights"]["status"] != "RESOLVED"), ("CONSECUTIVE_UNREAD_HOURS_MISSING", window is None),
                              ("FEES_UNKNOWN" if fees["status"] == "UNKNOWN" else "FEES_NOT_VALID_FOR_THE_WINDOW", fees["status"] == "UNKNOWN" or window is not None and not priced),
                              ("EVALUATOR_NOT_REGISTERED_FOR_THIS_SOURCE", source["revision"] != registered["revision"] or not days <= set(registered["dates"]))) if bad]
    return {"status": "BLOCKED" if codes else "READY", "codes": codes, "source_sha256": sha(canonical(source)), "held_hours": len(source["hours"]), "unusable_hours": why,
            "gaps": max(len(runs) - 1, 0), "longest_run_hours": longest, "current_run_hours": len(runs[-1]) if runs else 0, "hours_still_needed": max(HOURS - longest, 0),
            "window": None if window is None else [window[0], window[-1]]}


def freeze(source: dict, read_hours: set, sealed: tuple[str, ...], registered: dict, *, evaluator_sha256: str, release_sha: str, seed: int, at: str) -> dict:
    """The one plan of a run. Digests of the confirmation files are fixed here; their names are not given to the search."""
    found = readiness(source, read_hours, sealed, registered)
    _require(found["status"] == "READY", found["codes"][0] if found["codes"] else "PROSPECTIVE_SOURCE_INVALID")
    _require(_digest(evaluator_sha256) and type(release_sha) is str and re.fullmatch(r"[0-9a-f]{40}", release_sha) is not None and type(seed) is int and seed >= 0, "PROSPECTIVE_PLAN_INVALID")
    rows = {row["hour"]: row for row in source["hours"]}
    first = _hour(found["window"][0])
    hours = [(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H") for i in range(HOURS)]
    cut = RULES["search_hours"]
    _require(_at(at, "PROSPECTIVE_PLAN_INVALID") >= max(_at(rows[h]["first_seen"], "PROSPECTIVE_PLAN_INVALID") for h in hours), "PLAN_OLDER_THAN_ITS_DATA")
    return {"schema_id": PLAN_SCHEMA, "rules": RULES, "rules_sha256": sha(canonical(RULES)), "source_id": source["source_id"], "revision": source["revision"], "feeds": source["feeds"],
            "source_sha256": found["source_sha256"], "rights": source["rights"], "fees": source["fees"], "evaluator_sha256": evaluator_sha256, "release_sha": release_sha,
            "seed": seed, "frozen_at": at, "search": [rows[h] for h in hours[:cut]],
            "confirmation": {"hours": [hours[cut], hours[-1]], "files_sha256": sha(canonical([rows[h] for h in hours[cut:]]))}}


def check_plan(plan: object) -> dict:
    code = "PROSPECTIVE_PLAN_INVALID"
    _require(type(plan) is dict and set(plan) == {"schema_id", "rules", "rules_sha256", "source_id", "revision", "feeds", "source_sha256", "rights", "fees", "evaluator_sha256", "release_sha", "seed",
                                                  "frozen_at", "search", "confirmation"} and plan["schema_id"] == PLAN_SCHEMA, code)
    _require(plan["rules"] == RULES and plan["rules_sha256"] == sha(canonical(RULES)), "REGISTERED_RULES_CHANGED")
    _require(type(plan["search"]) is list and len(plan["search"]) == RULES["search_hours"] and type(plan["confirmation"]) is dict
             and set(plan["confirmation"]) == {"hours", "files_sha256"} and plan["fees"]["status"] == "VERIFIED" and plan["rights"]["status"] == "RESOLVED", code)
    check_source({"schema_id": SOURCE_SCHEMA, **{k: plan[k] for k in ("source_id", "revision", "feeds", "rights", "fees")}, "hours": plan["search"]})
    first = _hour(plan["search"][0]["hour"])  # the search is the unbroken run right before the sealed hours, so none of them can be put into it
    hours = [(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H") for i in range(HOURS)]
    _require([row["hour"] for row in plan["search"]] == hours[:RULES["search_hours"]] and plan["confirmation"]["hours"] == [hours[RULES["search_hours"]], hours[-1]], code)
    return plan


def confirmation_hours(plan: dict) -> list[str]:
    first = _hour(plan["confirmation"]["hours"][0])
    return [(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H") for i in range(RULES["confirmation_hours"])]


# ------------------------------------------------------------------ nomination, opening, result

def nominate(plan: dict, arm: str, candidates: object, *, starts: int, ledger_sha256: str, hours_read: list[str], at: str, cpu_seconds: int | None = None) -> dict:
    """One arm's single choice after its search: the candidate with the best lower bound above zero, or none. ``candidates``
    are {point_id, lower_cents, priced, receipt_sha256}; ``hours_read`` is every hour the arm's studies opened."""
    check_plan(plan)
    code = "NOMINATION_INVALID"
    _require(type(arm) is str and arm in ARMS and type(starts) is int and _digest(ledger_sha256) and type(candidates) is list
             and (cpu_seconds is None or type(cpu_seconds) is int and cpu_seconds >= 0), code)
    _require(starts == RULES["starts_per_arm"], "ARM_STARTS_NOT_COMPLETE")  # both arms use the same 24; a start without a card counts
    _require(set(hours_read) <= {row["hour"] for row in plan["search"]}, "CONFIRMATION_HOURS_READ_BEFORE_NOMINATION")
    _require(_at(at, code) >= _at(plan["frozen_at"], code), code)
    for c in candidates:
        _require(type(c) is dict and set(c) == {"point_id", "lower_cents", "priced", "receipt_sha256"} and _digest(c["point_id"]) and _digest(c["receipt_sha256"])
                 and type(c["lower_cents"]) in (int, float) and abs(c["lower_cents"]) < 100 and type(c["priced"]) is int and c["priced"] >= 0, code)
    fit = [c for c in candidates if c["priced"] >= RULES["min_priced_signals"] and c["lower_cents"] > 0]
    best = min(fit, key=lambda c: (-c["lower_cents"], c["point_id"]), default=None)
    return {"schema_id": NOMINATION_SCHEMA, "plan_sha256": sha(canonical(plan)), "arm": arm, "starts": starts, "cpu_seconds": cpu_seconds, "ledger_sha256": ledger_sha256, "candidates": len(candidates),
            "point_id": None if best is None else best["point_id"], "lower_cents": None if best is None else best["lower_cents"],
            "receipt_sha256": None if best is None else best["receipt_sha256"], "at": at}


def _both(plan: dict, nominations: list[dict]) -> dict[str, dict]:
    own = sha(canonical(plan))
    _require(type(nominations) is list and [n.get("arm") if type(n) is dict else None for n in nominations] == list(ARMS)
             and all(n.get("schema_id") == NOMINATION_SCHEMA and n.get("plan_sha256") == own for n in nominations), "BOTH_NOMINATIONS_REQUIRED")
    return {n["arm"]: n for n in nominations}


def open_confirmation(plan: dict, nominations: list[dict], source: dict, at: str) -> dict:
    """The one opening of the sealed hours, only after both arms have chosen. Without a nominated point they stay unread."""
    check_plan(plan)
    chosen = _both(plan, nominations)
    _require(all(_at(n["at"], "NOMINATION_INVALID") <= _at(at, "OPENING_INVALID") for n in nominations), "OPENING_INVALID")
    rows = {row["hour"]: row for row in check_source(source)["hours"]}
    files = [rows.get(h) for h in confirmation_hours(plan)]
    _require(None not in files and sha(canonical(files)) == plan["confirmation"]["files_sha256"], "CONFIRMATION_DATA_CHANGED")
    points = sorted({n["point_id"] for n in chosen.values() if n["point_id"] is not None})
    return {"schema_id": OPENING_SCHEMA, "plan_sha256": sha(canonical(plan)), "nominations_sha256": [sha(canonical(n)) for n in nominations], "points": points,
            "alpha": None if not points else format(float(RULES["alpha"]) / len(points), ".6f"), "files": files if points else [], "at": at}


def _confirm(rows: object, opening: dict, seed: int, wanted: list[str]) -> dict:
    """One nominated point on the confirmation hours: net per share after displayed cost, verified fees and one cent."""
    code = "CONFIRMATION_INVALID"
    _require(type(rows) is dict and set(rows) == {"hours_read", "hours", "unpriced", "fees_verified", "receipt_sha256"} and type(rows["hours_read"]) is list
             and type(rows["hours"]) is list and type(rows["unpriced"]) is int and rows["unpriced"] >= 0 and type(rows["fees_verified"]) is bool and _digest(rows["receipt_sha256"]), code)
    out = {"result": "INSUFFICIENT", "code": None, "priced": 0, "unpriced": rows["unpriced"], "net_cents": None, "lower_cents": None, "drawdown_cents": None,
           "worst_hour_cents": None, "receipt_sha256": rows["receipt_sha256"]}
    place = {h: i for i, h in enumerate(wanted)}
    _require(set(rows["hours_read"]) <= set(wanted) and all(type(r) is list and len(r) == 3 and r[0] in place and type(r[1]) is int and r[1] > 0
                                                            and type(r[2]) in (int, float) and math.isfinite(r[2]) for r in rows["hours"]) and len({r[0] for r in rows["hours"]}) == len(rows["hours"]), code)
    if set(rows["hours_read"]) != set(wanted):
        return {**out, "code": "CONFIRMATION_HOUR_MISSING"}
    if not rows["fees_verified"]:
        return {**out, "code": "FEES_UNKNOWN"}
    n = out["priced"] = sum(r[1] for r in rows["hours"])
    if n < RULES["min_priced_signals"]:
        return {**out, "code": "PRICED_BELOW_100"}
    ordered = [100 * r[2] for r in sorted(rows["hours"])]
    out.update(drawdown_cents=round(ME._drawdown(ordered), 6), worst_hour_cents=round(min(ordered), 6))
    draws = RO.block_draws([(place[h], c, float(v)) for h, c, v in rows["hours"]], seed)
    out["net_cents"] = round(100 * sum(r[2] for r in rows["hours"]) / n, 6)
    if draws is None:
        return {**out, "code": "TOO_FEW_BLOCKS"}
    lower = RO.lower_bound(draws, float(opening["alpha"]))
    return {**out, "lower_cents": round(100 * lower, 6), "result": "SURVIVED" if lower > 0 else "NOT_CONFIRMED"}


def conclude(plan: dict, nominations: list[dict], opening: dict, measured: dict, at: str) -> dict:
    """The one result. An arm without a point did not trade and stands at zero; an insufficient point is unknown, not zero."""
    check_plan(plan)
    chosen = _both(plan, nominations)
    _require(type(opening) is dict and opening.get("schema_id") == OPENING_SCHEMA and opening.get("plan_sha256") == sha(canonical(plan))
             and opening.get("nominations_sha256") == [sha(canonical(n)) for n in nominations] and type(measured) is dict and set(measured) == set(opening["points"]), "OPENING_INVALID")
    wanted = confirmation_hours(plan)
    points = {p: _confirm(measured[p], opening, plan["seed"], wanted) for p in opening["points"]}
    arms = {a: {"result": "NO_TRADE", "net_cents": 0.0} if n["point_id"] is None else {k: points[n["point_id"]][k] for k in ("result", "net_cents")} for a, n in chosen.items()}
    known = all(a["result"] != "INSUFFICIENT" for a in arms.values())
    reported = {a: {"starts": n["starts"], "points_measured": n["candidates"], "cpu_seconds": n["cpu_seconds"],
                    **({} if n["point_id"] is None else {k: points[n["point_id"]][k] for k in ("priced", "unpriced", "drawdown_cents", "worst_hour_cents")}
                       | {"turnover_usdc": 200 * points[n["point_id"]]["priced"], "capacity": "DISPLAYED_LEVELS_FOR_100_USDC_ONLY"})} for a, n in chosen.items()}
    return {"schema_id": RESULT_SCHEMA, "plan_sha256": sha(canonical(plan)), "opening_sha256": sha(canonical(opening)), "points": points, "arms": arms, "reported": reported,
            "adaptive_minus_baseline_cents": round(arms["ADAPTIVE"]["net_cents"] - arms["BASELINE"]["net_cents"], 6) if known else None,
            "status": "INSUFFICIENT" if not known else "SURVIVOR_FOR_SEPARATE_QUALIFICATION" if any(a["result"] == "SURVIVED" for a in arms.values()) else "NO_SURVIVOR",
            "changes_live_limits": False, "at": at}


# ------------------------------------------------------------------ what the registered size can see

def operating_figures(hour_sd_cents: float, nominated: int, seed: int = 7, trials: int = 200) -> dict:
    """How often the registered test would confirm a point that earns nothing, and the smallest true net it finds in four of
    five runs, for independent hours of this spread; hours that move together need more. Simulated, and it changes no rule.
    The bound shifts with the mean, so one set of samples gives every net at once."""
    _require(type(nominated) is int and 1 <= nominated <= len(ARMS) and hour_sd_cents > 0 and trials >= 20, "POWER_INVALID")
    rng, short = random.Random(seed), []
    for i in range(trials):
        rows = [(h, 1, rng.gauss(0.0, hour_sd_cents)) for h in range(RULES["confirmation_hours"])]
        short.append(-RO.lower_bound(RO.block_draws(rows, seed + i), float(RULES["alpha"]) / nominated))
    return {"nominal_alpha": float(RULES["alpha"]) / nominated, "simulated_false_confirmation_rate": sum(s < 0 for s in short) / trials,
            "detectable_net_cents": round(sorted(short)[int(0.8 * trials)], 4), "hour_sd_cents": hour_sd_cents, "trials": trials, "evidence_label": "SIMULATED"}


# ------------------------------------------------------------------ from the native records of the displayed imbalance lane

def imbalance_point_id(parameters: dict) -> str:
    """The parameters alone: a cohort is part of the search intent, and the confirmation is another cohort on purpose."""
    return sha(canonical(["DISPLAYED_IMBALANCE_POINT", {k: parameters[k] for k in RO.PARAMETERS}]))


def imbalance_parameters(own: str) -> dict:
    """The parameters behind a nominated identity: the domain is closed, so the identity alone names the point."""
    found = next((p for p in RO.domain() if imbalance_point_id(p) == own and RO.legal(p) and p["persistence"] != RO.NOT_SAME), None)
    _require(found is not None, "POINT_NOT_IN_THE_DOMAIN")
    return found


def imbalance_candidates(studies: list[dict], receipts: dict[str, str]) -> list[dict]:
    """Every measured point of one arm's ledger with the cautious end of its net after cost and one cent. A point measured
    twice stands with its worse measurement. The negative control is measured beside a hypothesis and is never one itself."""
    found: dict[str, dict] = {}
    for s in studies:
        if s["facts"] is None or s["point"]["persistence"] == RO.NOT_SAME:
            continue
        lower = round(s["facts"]["gap_low_cents"] - 2 * s["facts"]["gap_cents"] - 1, 6)
        own = {"point_id": imbalance_point_id(s["point"]), "lower_cents": lower, "priced": s["facts"]["priced_signals"], "receipt_sha256": receipts[s["trial_id"]]}
        if own["point_id"] not in found or lower < found[own["point_id"]]["lower_cents"]:
            found[own["point_id"]] = own
    return [found[k] for k in sorted(found)]


def imbalance_confirmation(paired: dict, fee: dict, hours_read: list[str], receipt_sha256: str) -> dict:
    """The matched receipt of one study of the nominated point as confirmation rows. The receipt has no price per fill, so
    the verified fee is taken at its largest value over all prices, for the entry and the exit: never too low."""
    _require(type(fee) is dict and set(fee) == {"rate", "exponent"} and _fee(fee), "FEES_INVALID")
    states = paired["population"]
    _require(sum(n for _h, n, _m, _g in paired["hours"]) == states["priced"] and states["scored"] == states["priced"] + states["unpriced_entry"] + states["unpriced_exit"], "CONFIRMATION_INVALID")
    cost = 0.01 + 2 * float(fee["rate"]) * 0.25 ** fee["exponent"]
    rows = [[datetime.fromtimestamp(h * 3600, tz=timezone.utc).strftime("%Y-%m-%dT%H"), n, float(gross) - n * cost] for h, n, _markout, gross in paired["hours"]]
    return {"hours_read": sorted(hours_read), "hours": rows, "unpriced": states["unpriced_entry"] + states["unpriced_exit"], "fees_verified": True, "receipt_sha256": receipt_sha256}
