"""Model profile selection and quota admission of version 2 specialist plans (S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01).

Pure decisions over four owner files in one private directory, plus the only writer of its ledger:

* ``eligibility.json``: the profiles the owner verified for the account, and the quality approvals of low effort;
* ``policy.json``: mode, budgets, tiers and one upper-bound charge per profile and window;
* ``snapshot.json``: the allowance the owner read in Settings / Usage, with both window clocks and the attempts it includes;
* ``ledger.jsonl``: append-only and hash-chained; one reservation per plan digest, ever, and at most one terminal.

All amounts are integer basis points of one window (0..10000). An unknown, stale or malformed value admits nothing. A
reservation counts until a newer snapshot names it, whatever its terminal; a missing terminal is UNKNOWN and stays counted.

S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01 adds one row kind for work under a standing owner record. ``CLAIMED`` holds one specialist
plan or one chat window; its admission is a rolling sum over all claims and reservations and needs no owner reading.

Nothing here reads a credential, opens a socket or asks a provider; the custody object calls ``reserve`` before its first child.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat

from . import delegated_specialists as DS

ELIGIBILITY_SCHEMA = "s10-reasoning-eligibility-v1"
POLICY_SCHEMA = "s10-reasoning-policy-v1"
SNAPSHOT_SCHEMA = "s10-quota-snapshot-v1"
REASONING_KEYS = frozenset(("profile", "profile_id", "eligibility_sha256", "policy_sha256", "selection", "work_class", "charge_bp",
                            "quota_root"))
TIERS = ("LOW", "MEDIUM", "ESCALATION")
ESCALATIONS = ("MATERIAL_CONTRADICTION", "REVIEWER_BLOCKER_UNRESOLVED", "REPEATED_FAILURE_SAME_CAUSE", "MATERIAL_ECONOMIC_DECISION")
SIMPLE_CONTRACTS = ("role-output-p1-v2", "role-output-p1-v3", "role-output-p4-v2")  # the only ones that low effort may ever serve
BUDGET_LIMIT = {"CALIBRATION": 5000, "ROUTINE": 8500}
RESERVE_BP, WHOLE = 1500, 10_000
WINDOWS = {"five_hour": 18_000, "weekly": 604_800}  # seconds
NS = 10 ** 9
SNAPSHOT_MAX_AGE_NS, DAY_NS, UNAVAILABLE_PAUSE_NS = 1800 * NS, 86_400 * NS, 900 * NS
MAX_FILE, MAX_LEDGER = 1 << 18, 1 << 24
OUTCOMES = ("COMPLETED", "FAILED", "USAGE_LIMIT", "HTTP_403", "HTTP_503", "UNKNOWN")
LANES = ("SPECIALIST", "CHAT")
CLAIM_USE_NS = 1800 * NS  # a derived document ends 900 seconds after its claim and a request runs at most 900 more
OPEN_CLAIM_NS, MAX_TURNS, MAX_CLAIM_COUNT = 900 * NS, 10, 20
LIMIT_PAUSES_NS, UNAVAILABLE_LONG_NS = (18_000 * NS, 86_400 * NS), 21_600 * NS
BOUND_KEYS = {"standing_sha256", "issued_ns", "valid_until_ns", "allowance_bp", "chat_headroom_bp", "campaigns_per_day", "turns_per_day"}
COUNTS, TOKENS = ("reserved", "sent", "answered", "completed"), ("input", "cached", "output", "reasoning")
_SHA = re.compile("[0-9a-f]{64}")
ROW_KEYS = {"SNAPSHOT": {"snapshot_sha256", "observed_at_ns", "included"},
            "RESERVED": {"plan_sha256", "profile_id", "model", "work_class", "charge_bp", "eligibility_sha256", "policy_sha256",
                         "snapshot_sha256"},
            "CLAIMED": {"plan_sha256", "profile_id", "model", "lane", "charge_bp", "turns", "eligibility_sha256", "policy_sha256",
                        "standing_sha256", "claim_ordinal"},
            "TERMINAL": {"plan_sha256", "outcome", "counts", "tokens"}}


class PolicyStop(Exception):
    """Only a closed code crosses this boundary."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise PolicyStop(code)


def _hex(value: object) -> bool:
    return type(value) is str and _SHA.fullmatch(value) is not None


def _int(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def _strict(raw: bytes, code: str) -> dict:
    try:
        return DS._strict_loads(raw)
    except (ValueError, RecursionError):
        raise PolicyStop(code) from None


# ------------------------------------------------------------------ owner records


def _charge(value: object) -> bool:
    return type(value) is list and len(value) == 2 and all(_int(v, 1, WHOLE) for v in value)


def check_eligibility(value: dict) -> dict:
    code = "ELIGIBILITY_INVALID"
    _require(set(value) == {"schema_id", "account_ref", "approved_by", "recorded_at_ns", "profiles", "quality"}
             and value["schema_id"] == ELIGIBILITY_SCHEMA and _hex(value["account_ref"]) and _text(value["approved_by"])
             and _int(value["recorded_at_ns"], 1, 1 << 63) and type(value["profiles"]) is list and type(value["quality"]) is list, code)
    for rows, keys in ((value["profiles"], {"profile_id", "catalog_evidence_sha256"}),
                       (value["quality"], {"profile_id", "contract", "evidence_sha256"})):
        _require(all(type(r) is dict and set(r) == keys and all(_hex(v) for k, v in r.items() if k != "contract")
                     and r.get("contract", SIMPLE_CONTRACTS[0]) in SIMPLE_CONTRACTS for r in rows), code)
    return value


def _text(value: object) -> bool:
    return type(value) is str and 0 < len(value.strip()) <= 200


def check_policy(value: dict) -> dict:
    code = "POLICY_INVALID"
    _require(set(value) == {"schema_id", "approved_by", "mode", "budget_bp", "core_bp", "escalation_bp", "max_campaigns_per_day", "tiers",
                            "charges", "calibration_evidence_sha256"}
             and value["schema_id"] == POLICY_SCHEMA and _text(value["approved_by"]) and type(value["mode"]) is str
             and value["mode"] in BUDGET_LIMIT and _int(value["budget_bp"], 1, BUDGET_LIMIT[value["mode"]])
             and _int(value["core_bp"], 0, value["budget_bp"]) and _int(value["escalation_bp"], 0, value["budget_bp"])
             and value["core_bp"] + value["escalation_bp"] <= value["budget_bp"]
             and _int(value["max_campaigns_per_day"], 1, 4) and type(value["tiers"]) is dict and set(value["tiers"]) == set(TIERS)
             and type(value["charges"]) is dict and all(_hex(k) and _charge(v) for k, v in value["charges"].items())
             and (_hex(value["calibration_evidence_sha256"]) if value["mode"] == "ROUTINE" else value["calibration_evidence_sha256"] is None), code)
    for tier, chosen in value["tiers"].items():
        if chosen is None:
            continue
        _require(type(chosen) is dict and set(chosen) == {"model", "effort"} and type(chosen["model"]) is str
                 and chosen["effort"] in DS.REASONING_EFFORTS.get(chosen["model"], ()), code)
        rare = chosen["effort"] == "high" or chosen["model"].endswith("-astra")
        _require(rare if tier == "ESCALATION" else not rare and chosen["effort"] == tier.lower(), code)
    return value


def check_snapshot(value: dict) -> dict:
    code = "QUOTA_SNAPSHOT_INVALID"
    _require(set(value) == {"schema_id", "account_ref", "observed_at_ns", "provenance", "windows", "model_limits", "included"}
             and value["schema_id"] == SNAPSHOT_SCHEMA and _hex(value["account_ref"]) and _int(value["observed_at_ns"], 1, 1 << 63)
             and value["provenance"] in ("OWNER_SETTINGS_USAGE", "SUPPORTED_TELEMETRY")
             and type(value["windows"]) is dict and set(value["windows"]) == set(WINDOWS) and type(value["model_limits"]) is dict
             and type(value["included"]) is list and all(_hex(v) for v in value["included"])
             and len(set(value["included"])) == len(value["included"]), code)
    for name, window in value["windows"].items():
        _require(type(window) is dict and set(window) == {"remaining_bp", "start_ns", "reset_ns"} and _int(window["remaining_bp"], 0, WHOLE), code)
        start, reset = window["start_ns"], window["reset_ns"]
        _require(start is not None and reset is not None, "QUOTA_WINDOW_UNKNOWN")  # no capacity is ever inferred from a missing clock
        _require(type(start) is int and type(reset) is int and reset - start == WINDOWS[name] * NS
                 and start <= value["observed_at_ns"] < reset, code)
    _require(all(model in DS.REASONING_EFFORTS and type(limit) is dict and set(limit) == set(WINDOWS)
                 and all(_int(v, 0, WHOLE) for v in limit.values()) for model, limit in value["model_limits"].items()), code)
    return value


# ------------------------------------------------------------------ selection


def select(contract: str, escalation: str | None, eligibility: dict, policy: dict) -> dict:
    """The whole two-role batch profile, deterministic from the contract, one closed condition and the two owner records.
    An unavailable choice raises DEFERRED_*: it is never replaced by a weaker profile."""
    _require(contract in DS.ROLE_CONTRACTS and DS.profiled_contract(contract), "ROLE_CONTRACT_INVALID")
    _require(escalation is None or escalation in ESCALATIONS, "ESCALATION_CONDITION_INVALID")
    known = {p["profile_id"] for p in eligibility["profiles"]}
    approved = {(q["profile_id"], q["contract"]) for q in eligibility["quality"]}

    def profile(tier: str) -> dict | None:
        chosen = policy["tiers"][tier]
        return None if chosen is None else DS.reasoning_profile(chosen["model"], chosen["effort"])

    def low_allowed(found: dict | None) -> bool:
        return found is not None and contract in SIMPLE_CONTRACTS and (DS.reasoning_profile_id(found), contract) in approved
    low = profile("LOW")
    if escalation is not None:
        found, rule = profile("ESCALATION"), "ESCALATION"
        _require(found is None or found["effort"] != "low" or low_allowed(found), "DEFERRED_EFFORT_NOT_APPROVED")
    elif low_allowed(low) and DS.reasoning_profile_id(low) in known:
        found, rule = low, "LOW_QUALITY_APPROVED"
    else:
        found, rule = profile("MEDIUM"), "MEDIUM"
    _require(found is not None and DS.reasoning_profile_id(found) in known, "DEFERRED_PROFILE_NOT_ELIGIBLE")
    own = DS.reasoning_profile_id(found)
    _require(own in policy["charges"], "DEFERRED_CHARGE_UNKNOWN")
    return {"profile": found, "profile_id": own, "selection": {"rule": rule, "escalation": escalation},
            "work_class": "CORE" if escalation is None else "ESCALATION", "charge_bp": list(policy["charges"][own])}


def contract_of(plan: dict) -> str:
    """The profiled contract of a plan, from its two roles. Every role pair belongs to one contract family; the versions of
    one family that carry a profile share one selection rule, so the oldest of them stands for all."""
    found = [k for k, v in DS.ROLE_CONTRACTS.items() if DS.profiled_contract(k) and list(v[0]) == plan["roles"]]
    _require(bool(found) and len({k.rpartition("-")[0] for k in found}) == 1 and len({k in SIMPLE_CONTRACTS for k in found}) == 1, "ROLE_CONTRACT_INVALID")
    return found[0]


# ------------------------------------------------------------------ ledger


def _most(row: dict) -> int:
    """The largest count that the end of this attempt can name."""
    return MAX_CLAIM_COUNT if row["kind"] == "CLAIMED" else 2


def parse_ledger(raw: bytes) -> list[dict]:
    """Every row in order, or one refusal: a torn, edited, reordered or repeated row admits nothing until the owner looks."""
    code, rows, prev, reserved, ended, used = "QUOTA_LEDGER_INVALID", [], "0" * 64, {}, set(), set()
    _require(len(raw) <= MAX_LEDGER and (not raw or raw.endswith(b"\n")), code)
    for line in raw.split(b"\n")[:-1]:
        row = _strict(line, code)
        kind = row.get("kind")
        _require(type(kind) is str and kind in ROW_KEYS and set(row) == {"kind", "ordinal", "prev", "at_ns"} | ROW_KEYS[kind]
                 and DS._canonical(row) == line and type(row["ordinal"]) is int and row["ordinal"] == len(rows) and row["prev"] == prev
                 and _int(row["at_ns"], rows[-1]["at_ns"] if rows else 1, 1 << 63), code)
        if kind == "SNAPSHOT":
            _require(_hex(row["snapshot_sha256"]) and _int(row["observed_at_ns"], 1, 1 << 63) and type(row["included"]) is list
                     and all(_hex(v) for v in row["included"]), code)
        elif kind == "RESERVED":
            _require(all(_hex(row[k]) for k in ("plan_sha256", "profile_id", "eligibility_sha256", "policy_sha256", "snapshot_sha256"))
                     and row["plan_sha256"] not in reserved and type(row["model"]) is str and row["model"] in DS.REASONING_EFFORTS
                     and row["work_class"] in ("CORE", "ESCALATION") and _charge(row["charge_bp"]), code)
            reserved[row["plan_sha256"]] = row
        elif kind == "CLAIMED":
            _require(all(_hex(row[k]) for k in ("plan_sha256", "profile_id", "eligibility_sha256", "policy_sha256", "standing_sha256"))
                     and row["plan_sha256"] not in reserved and type(row["model"]) is str and row["model"] in DS.REASONING_EFFORTS
                     and row["lane"] in LANES and _charge(row["charge_bp"]) and _int(row["claim_ordinal"], 0, 1 << 32)
                     and (row["turns"] is None if row["lane"] == "SPECIALIST" else _int(row["turns"], 1, MAX_TURNS))
                     and (row["standing_sha256"], row["claim_ordinal"]) not in used, code)
            reserved[row["plan_sha256"]] = row
            used.add((row["standing_sha256"], row["claim_ordinal"]))
        else:
            _require(_hex(row["plan_sha256"]) and row["plan_sha256"] in reserved and row["plan_sha256"] not in ended and row["outcome"] in OUTCOMES
                     and type(row["counts"]) is dict and set(row["counts"]) == set(COUNTS)
                     and all(v == "UNKNOWN" or _int(v, 0, _most(reserved[row["plan_sha256"]])) for v in row["counts"].values())
                     and type(row["tokens"]) is dict and set(row["tokens"]) == set(TOKENS)
                     and all(v == "UNKNOWN" or _int(v, 0, 1 << 32) for v in row["tokens"].values()), code)
            ended.add(row["plan_sha256"])
        rows.append(row)
        prev = hashlib.sha256(line).hexdigest()
    return rows


def _paused(rows: list[dict], snapshot: dict, eligibility: dict, eligibility_sha256: str, now_ns: int) -> str | None:
    """Why the last provider answers stop new work. No reset time is ever read from an error."""
    reserved = {r["plan_sha256"]: r for r in rows if r["kind"] in ("RESERVED", "CLAIMED")}
    ends = [r for r in rows if r["kind"] == "TERMINAL"]
    for end in ends:
        if end["outcome"] == "USAGE_LIMIT" and snapshot["observed_at_ns"] <= end["at_ns"]:
            return "PAUSED_USAGE_LIMIT"
        if end["outcome"] == "HTTP_403" and (eligibility["recorded_at_ns"] <= end["at_ns"]
                                             or eligibility_sha256 == reserved[end["plan_sha256"]]["eligibility_sha256"]):
            return "STOPPED_ELIGIBILITY_RESTRICTED"
    if ends and ends[-1]["outcome"] == "HTTP_503" and (
            now_ns < ends[-1]["at_ns"] + UNAVAILABLE_PAUSE_NS
            or [e["outcome"] for e in ends[-3:]] == ["HTTP_503"] * 3 and snapshot["observed_at_ns"] <= ends[-1]["at_ns"]):
        return "PAUSED_PROVIDER_UNAVAILABLE"
    return None


def admission(rows: list[dict], snapshot: dict, snapshot_sha256: str, eligibility: dict, eligibility_sha256: str, policy: dict,
              chosen: dict, plan_sha256: str | None, now_ns: int) -> str | None:
    """None when one new reservation fits every limit of both windows, else the first closed reason."""
    reservations = [r for r in rows if r["kind"] in ("RESERVED", "CLAIMED")]  # a claim uses the same account
    known = {r["plan_sha256"]: r for r in reservations}
    if plan_sha256 in known:
        return "PLAN_ALREADY_RESERVED"
    if rows and now_ns < rows[-1]["at_ns"]:
        return "QUOTA_CLOCK_REGRESSED"
    if snapshot["account_ref"] != eligibility["account_ref"]:
        return "QUOTA_ACCOUNT_MISMATCH"
    if not 0 <= now_ns - snapshot["observed_at_ns"] <= SNAPSHOT_MAX_AGE_NS or any(now_ns >= w["reset_ns"] for w in snapshot["windows"].values()):
        return "QUOTA_SNAPSHOT_STALE"
    included = set(snapshot["included"])
    if any(p not in known or known[p]["at_ns"] >= snapshot["observed_at_ns"] for p in included):
        return "QUOTA_RECONCILIATION_INVALID"  # only an attempt made before the observation can be part of it
    accepted = [r for r in rows if r["kind"] == "SNAPSHOT"]
    if accepted and accepted[-1]["snapshot_sha256"] != snapshot_sha256 and (
            snapshot["observed_at_ns"] <= accepted[-1]["observed_at_ns"] or not set(accepted[-1]["included"]) <= included):
        return "QUOTA_RECONCILIATION_INVALID"
    paused = _paused(rows, snapshot, eligibility, eligibility_sha256, now_ns)
    if paused:
        return paused
    if sum(now_ns - r["at_ns"] < DAY_NS for r in reservations) >= policy["max_campaigns_per_day"]:
        return "DEFERRED_DAILY_CAP"
    model, cap = chosen["profile"]["model"], policy["core_bp"] if chosen["work_class"] == "CORE" else policy["escalation_bp"]
    for i, (name, seconds) in enumerate(WINDOWS.items()):
        window, charge = snapshot["windows"][name], chosen["charge_bp"][i]
        left, held = window["remaining_bp"], sum(r["charge_bp"][i] for r in reservations if r["plan_sha256"] not in included)
        elapsed, width = min(max(now_ns - window["start_ns"], 0), seconds * NS), seconds * NS
        pace = min(policy["budget_bp"], policy["budget_bp"] * elapsed // width + max(c[i] for c in policy["charges"].values()))
        if WHOLE - left + held + charge > policy["budget_bp"]:
            return "DEFERRED_BUDGET"
        if left - held - charge < RESERVE_BP:
            return "DEFERRED_RESERVE"
        if WHOLE - left + held + charge > pace:
            return "DEFERRED_PACE"
        if sum(r["charge_bp"][i] for r in reservations if r.get("work_class", "CORE") == chosen["work_class"] and r["at_ns"] >= window["start_ns"]) + charge > cap:
            return "DEFERRED_CLASS_CAP"
        if model in snapshot["model_limits"]:
            own = sum(r["charge_bp"][i] for r in reservations if r["model"] == model and r["plan_sha256"] not in included)
            if snapshot["model_limits"][model][name] - own - charge < RESERVE_BP:
                return "DEFERRED_MODEL_LIMIT"
    return None


# ------------------------------------------------------------------ claims under a standing owner record


def check_bounds(value: object) -> dict:
    """The part of a standing record that limits model work. Its reader has checked the record itself."""
    _require(type(value) is dict and set(value) == BOUND_KEYS and _hex(value["standing_sha256"])
             and _int(value["issued_ns"], 1, 1 << 63) and _int(value["valid_until_ns"], value["issued_ns"] + 1, 1 << 63)
             and _charge(value["allowance_bp"]) and type(value["chat_headroom_bp"]) is list and len(value["chat_headroom_bp"]) == 2
             and all(_int(h, 0, a) for h, a in zip(value["chat_headroom_bp"], value["allowance_bp"]))
             and _int(value["campaigns_per_day"], 0, 1000) and _int(value["turns_per_day"], 0, 1000), "CLAIM_BOUNDS_INVALID")
    return value


def pause(rows: list[dict], issued_ns: int, now_ns: int) -> tuple[str, int | None] | None:
    """(reason, end of the wait or None for "until a new record") after the last provider answers. These are waits of this
    system: no reset time is read from an error. Only a completed answer ends a row of equal ones."""
    ends = [r for r in rows if r["kind"] == "TERMINAL"]
    if any(e["outcome"] == "HTTP_403" and issued_ns <= e["at_ns"] for e in ends):
        return "STOPPED_ELIGIBILITY_RESTRICTED", None
    done = max((i for i, e in enumerate(ends) if e["outcome"] == "COMPLETED"), default=-1)
    limits, down = ([e["at_ns"] for e in ends[done + 1:] if e["outcome"] == kind] for kind in ("USAGE_LIMIT", "HTTP_503"))
    if len(limits) > len(LIMIT_PAUSES_NS):
        if issued_ns <= limits[-1]:
            return "STOPPED_USAGE_LIMIT", None
    elif limits and now_ns < (until := limits[-1] + LIMIT_PAUSES_NS[len(limits) - 1]):
        return "PAUSED_USAGE_LIMIT", until
    if down and now_ns < (until := down[-1] + (UNAVAILABLE_LONG_NS if len(down) >= 3 else UNAVAILABLE_PAUSE_NS)):
        return "PAUSED_PROVIDER_UNAVAILABLE", until
    return None


def open_work(rows: list[dict]) -> list[dict]:
    """Claims and reservations without an end, oldest first."""
    ended = {r["plan_sha256"] for r in rows if r["kind"] == "TERMINAL"}
    return [r for r in rows if r["kind"] in ("RESERVED", "CLAIMED") and r["plan_sha256"] not in ended]


def rolling(rows: list[dict], now_ns: int) -> list[int]:
    """What all lanes may have used in any provider window that is still open, whenever that window began."""
    return [sum(r["charge_bp"][i] for r in rows if r["kind"] in ("RESERVED", "CLAIMED") and now_ns - r["at_ns"] <= seconds * NS + CLAIM_USE_NS)
            for i, seconds in enumerate(WINDOWS.values())]


def claim_charge(lane: str, charge_bp: list[int], turns: int | None) -> list[int]:
    """The upper bound of one claim: one plan of two sends, or for a conversation half of it for each turn, rounded up."""
    _require(lane in LANES, "CLAIM_INVALID")
    if lane == "SPECIALIST":
        _require(turns is None, "CLAIM_INVALID")
        return list(charge_bp)
    _require(_int(turns, 1, MAX_TURNS), "CLAIM_INVALID")
    return [(c * turns + 1) // 2 for c in charge_bp]


def claim_admission(rows: list[dict], bounds: dict, budget_bp: int, lane: str, charge_bp: list[int], turns: int | None,
                    plan_sha256: str | None, ordinal: int | None, slot_free: bool, now_ns: int) -> str | None:
    """None when one new claim fits every limit of the standing record, else the first closed reason."""
    if any(r["plan_sha256"] == plan_sha256 for r in rows if r["kind"] in ("RESERVED", "CLAIMED")):
        return "PLAN_ALREADY_RESERVED"
    if any((r["standing_sha256"], r["claim_ordinal"]) == (bounds["standing_sha256"], ordinal) for r in rows if r["kind"] == "CLAIMED"):
        return "CLAIM_ORDINAL_USED"
    if rows and now_ns < rows[-1]["at_ns"]:
        return "QUOTA_CLOCK_REGRESSED"
    if not bounds["issued_ns"] <= now_ns < bounds["valid_until_ns"]:
        return "STANDING_RECORD_NOT_VALID"
    if max(bounds["allowance_bp"]) > budget_bp:
        return "ALLOWANCE_ABOVE_POLICY"
    if not slot_free or any(now_ns - r["at_ns"] < OPEN_CLAIM_NS for r in open_work(rows)):
        return "ANOTHER_CLAIM_OPEN"
    paused = pause(rows, bounds["issued_ns"], now_ns)
    if paused:
        return paused[0]
    day = [r for r in rows if now_ns - r["at_ns"] < DAY_NS]
    if lane == "SPECIALIST":
        if sum(r["kind"] == "RESERVED" or r["kind"] == "CLAIMED" and r["lane"] == lane for r in day) >= bounds["campaigns_per_day"]:
            return "DEFERRED_DAILY_CAP"
    elif sum(r["turns"] for r in day if r["kind"] == "CLAIMED" and r["lane"] == lane) + turns > bounds["turns_per_day"]:
        return "DEFERRED_DAILY_CAP"
    kept = bounds["chat_headroom_bp"] if lane == "SPECIALIST" else [0, 0]
    if any(used + new > allowed - free for used, new, allowed, free in zip(rolling(rows, now_ns), charge_bp, bounds["allowance_bp"], kept)):
        return "DEFERRED_ALLOWANCE"
    return None


# ------------------------------------------------------------------ private directory


def _private(root: object) -> Path:
    """An existing real directory outside this repository that only its owner can enter."""
    path = Path(str(root))
    try:
        info = os.lstat(path)
        ok = path.is_absolute() and stat.S_ISDIR(info.st_mode) and path.resolve() == path
    except (OSError, ValueError):
        raise PolicyStop("QUOTA_ROOT_UNSAFE") from None
    repo = Path(__file__).resolve().parents[3]
    _require(ok and repo != path and repo not in path.parents, "QUOTA_ROOT_UNSAFE")
    if hasattr(os, "geteuid"):
        _require(info.st_uid == os.geteuid() and not info.st_mode & 0o077, "QUOTA_ROOT_UNSAFE")
    return path


def _read(root: Path, name: str, code: str, limit: int = MAX_FILE) -> bytes:
    try:
        info = os.lstat(root / name)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit, "QUOTA_ROOT_UNSAFE")
        return (root / name).read_bytes()
    except OSError:
        raise PolicyStop(code) from None


@contextmanager
def _lock(root: Path):
    try:
        import fcntl
    except ImportError:
        raise PolicyStop("PLATFORM_UNSUPPORTED") from None
    with open(root / "quota.lock", "ab") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PolicyStop("QUOTA_BUSY") from None
        yield


def _owner_records(root: Path) -> tuple[dict, str, dict, str]:
    raws = [_read(root, name, code) for name, code in (("eligibility.json", "ELIGIBILITY_MISSING"), ("policy.json", "POLICY_MISSING"))]
    return (check_eligibility(_strict(raws[0], "ELIGIBILITY_INVALID")), hashlib.sha256(raws[0]).hexdigest(),
            check_policy(_strict(raws[1], "POLICY_INVALID")), hashlib.sha256(raws[1]).hexdigest())


def _verdict(root: Path, records: tuple, chosen: dict, plan_sha256: str | None, now_ns: int) -> tuple[str | None, list[dict], bytes, dict, str]:
    raw = _read(root, "snapshot.json", "QUOTA_SNAPSHOT_MISSING")
    snapshot, digest = check_snapshot(_strict(raw, "QUOTA_SNAPSHOT_INVALID")), hashlib.sha256(raw).hexdigest()
    ledger = _read(root, "ledger.jsonl", "QUOTA_LEDGER_MISSING", MAX_LEDGER)  # the owner creates it empty; a lost one is never replaced
    rows = parse_ledger(ledger)
    return admission(rows, snapshot, digest, *records[:3], chosen, plan_sha256, now_ns), rows, ledger, snapshot, digest


def plan_reasoning(root: object, contract: str, escalation: str | None, now_ns: int) -> tuple[dict, str]:
    """(the closed ``reasoning`` field of a new plan, what admission would say now). Writes nothing and reserves nothing."""
    path = _private(root)
    records = _owner_records(path)
    chosen = select(contract, escalation, records[0], records[2])
    try:
        verdict = _verdict(path, records, chosen, None, now_ns)[0] or "ADMISSIBLE_NOW"
    except PolicyStop as stop:
        verdict = str(stop)
    return {**chosen, "eligibility_sha256": records[1], "policy_sha256": records[3], "quota_root": str(path)}, verdict


def _claim_parts(root: Path, need: dict, bounds: dict) -> tuple[dict, dict, str, str]:
    """(profile and charge of the claim, policy, digests of both owner files); ``need`` is what the caller asks for."""
    _require(type(need) is dict and set(need) == {"lane", "contract", "profile_id", "turns"} and need["lane"] in LANES, "CLAIM_INVALID")
    check_bounds(bounds)
    eligibility, eligibility_sha256, policy, policy_sha256 = _owner_records(root)
    if need["lane"] == "SPECIALIST":
        _require((need["profile_id"] is None or _hex(need["profile_id"])) and need["turns"] is None, "CLAIM_INVALID")
        chosen = select(need["contract"], None, eligibility, policy)
        _require(need["profile_id"] in (None, chosen["profile_id"]), "SELECTION_MISMATCH")
        own, model, charge = chosen["profile_id"], chosen["profile"]["model"], chosen["charge_bp"]
    else:
        own = need["profile_id"]
        _require(need["contract"] is None and _hex(own), "CLAIM_INVALID")
        _require(own in {p["profile_id"] for p in eligibility["profiles"]}, "DEFERRED_PROFILE_NOT_ELIGIBLE")
        _require(own in policy["charges"], "DEFERRED_CHARGE_UNKNOWN")
        models = [m for m, efforts in DS.REASONING_EFFORTS.items() for e in efforts if DS.reasoning_profile_id(DS.reasoning_profile(m, e)) == own]
        _require(len(models) == 1, "DEFERRED_PROFILE_NOT_ELIGIBLE")
        model, charge = models[0], policy["charges"][own]
    found = {"lane": need["lane"], "turns": need["turns"], "profile_id": own, "model": model,
             "charge_bp": claim_charge(need["lane"], charge, need["turns"])}
    _require(max(found["charge_bp"]) <= WHOLE, "DEFERRED_ALLOWANCE")
    return found, policy, eligibility_sha256, policy_sha256


def claim_view(root: object, need: dict, bounds: dict, slot_free: bool, now_ns: int) -> str:
    """What the admission of such a claim would say now. Writes nothing."""
    path = _private(root)
    try:
        found, policy, *_ = _claim_parts(path, need, bounds)
        rows = parse_ledger(_read(path, "ledger.jsonl", "QUOTA_LEDGER_MISSING", MAX_LEDGER))
        return claim_admission(rows, bounds, policy["budget_bp"], found["lane"], found["charge_bp"], found["turns"], None, None, slot_free,
                               now_ns) or "ADMISSIBLE_NOW"
    except PolicyStop as stop:
        return str(stop)


def claim(root: object, need: dict, bounds: dict, plan_sha256: str, ordinal: int, slot_free: bool, now_ns: int) -> str:
    """Admit and record one claim before anything of it starts, or refuse with no trace. The digest of its ledger row."""
    path = _private(root)
    _require(_hex(plan_sha256) and _int(ordinal, 0, 1 << 32), "CLAIM_INVALID")
    with _lock(path):
        found, policy, eligibility_sha256, policy_sha256 = _claim_parts(path, need, bounds)
        ledger = _read(path, "ledger.jsonl", "QUOTA_LEDGER_MISSING", MAX_LEDGER)
        rows = parse_ledger(ledger)
        code = claim_admission(rows, bounds, policy["budget_bp"], found["lane"], found["charge_bp"], found["turns"], plan_sha256, ordinal,
                               slot_free, now_ns)
        _require(code is None, str(code))
        return _append(path, ledger, rows, [{"kind": "CLAIMED", "plan_sha256": plan_sha256, **found, "eligibility_sha256": eligibility_sha256,
                                             "policy_sha256": policy_sha256, "standing_sha256": bounds["standing_sha256"],
                                             "claim_ordinal": ordinal}], now_ns)


def end_lost_claims(root: object, now_ns: int) -> int:
    """End each open claim as UNKNOWN. Only for a caller that holds the slot, so that none of them can still run."""
    path = _private(root)
    lost = [r["plan_sha256"] for r in open_work(parse_ledger(_read(path, "ledger.jsonl", "QUOTA_LEDGER_MISSING", MAX_LEDGER)))
            if r["kind"] == "CLAIMED"]
    for digest in lost:
        end(path, digest, "UNKNOWN", {}, {}, now_ns)
    return len(lost)


def _append(root: Path, ledger: bytes, rows: list[dict], new: list[dict], at_ns: int) -> str:
    """Chain and durably append ``new`` in one write; the digest of the last row."""
    prev, data = hashlib.sha256(ledger.split(b"\n")[-2]).hexdigest() if rows else "0" * 64, b""
    for i, row in enumerate(new):
        line = DS._canonical(dict(row, ordinal=len(rows) + i, prev=prev, at_ns=at_ns))
        prev, data = hashlib.sha256(line).hexdigest(), data + line + b"\n"
    parse_ledger(ledger + data)
    with open(root / "ledger.jsonl", "ab") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    return prev


def reserve(plan: dict, plan_sha256: str, now_ns: int) -> str:
    """Admit and record the one reservation of this exact plan, or refuse with no trace. The digest of its ledger row."""
    need = plan["reasoning"]
    _require(type(need) is dict and set(need) == REASONING_KEYS, "REASONING_FIELD_INVALID")
    root = _private(need["quota_root"])
    with _lock(root):
        records = _owner_records(root)
        _require(need["eligibility_sha256"] == records[1], "ELIGIBILITY_CHANGED")
        _require(need["policy_sha256"] == records[3], "POLICY_CHANGED")
        chosen = select(contract_of(plan), need["selection"].get("escalation") if type(need["selection"]) is dict else None, records[0], records[2])
        _require(DS._canonical(chosen) == DS._canonical({k: need[k] for k in chosen}), "SELECTION_MISMATCH")
        code, rows, ledger, snapshot, digest = _verdict(root, records, chosen, plan_sha256, now_ns)
        _require(code is None, str(code))
        accepted = [r["snapshot_sha256"] for r in rows if r["kind"] == "SNAPSHOT"]
        new = [] if accepted and accepted[-1] == digest else [
            {"kind": "SNAPSHOT", "snapshot_sha256": digest, "observed_at_ns": snapshot["observed_at_ns"], "included": snapshot["included"]}]
        new.append({"kind": "RESERVED", "plan_sha256": plan_sha256, "profile_id": chosen["profile_id"], "model": chosen["profile"]["model"],
                    "work_class": chosen["work_class"], "charge_bp": chosen["charge_bp"], "eligibility_sha256": records[1],
                    "policy_sha256": records[3], "snapshot_sha256": digest})
        return _append(root, ledger, rows, new, now_ns)


def outcome_of(answers: object, done: bool) -> str:
    """One closed outcome from what the provider answered: ``answers`` are (HTTP status or None, error label) pairs."""
    seen = answers if type(answers) is list else []
    if any(status == 429 or label in ("USAGE_LIMIT_REACHED", "SUBSCRIPTION_SHARING_USAGE_LIMIT_EXCEEDED", "INSUFFICIENT_QUOTA")
           for status, label in seen):
        return "USAGE_LIMIT"
    if any(status == 403 for status, _ in seen):
        return "HTTP_403"
    if any(status == 503 for status, _ in seen):
        return "HTTP_503"
    return "COMPLETED" if done else "FAILED"


def terminal(plan: dict, plan_sha256: str, outcome: str, counts: dict, tokens: dict, now_ns: int) -> str:
    """Record how a reserved attempt ended. It never releases the reservation; only a newer snapshot can name it as included."""
    return end(plan["reasoning"]["quota_root"], plan_sha256, outcome, counts, tokens, now_ns)


def end(quota_root: object, plan_sha256: str, outcome: str, counts: dict, tokens: dict, now_ns: int) -> str:
    """The one end of a reservation or claim. It gives nothing back."""
    root = _private(quota_root)
    with _lock(root):
        ledger = _read(root, "ledger.jsonl", "QUOTA_LEDGER_MISSING", MAX_LEDGER)
        rows = parse_ledger(ledger)
        most = max((_most(r) for r in rows if r["kind"] in ("RESERVED", "CLAIMED") and r["plan_sha256"] == plan_sha256), default=2)
        row = {"kind": "TERMINAL", "plan_sha256": plan_sha256, "outcome": outcome,
               "counts": {k: v if _int(v := counts.get(k), 0, most) else "UNKNOWN" for k in COUNTS},
               "tokens": {k: v if _int(v := tokens.get(k), 0, 1 << 32) else "UNKNOWN" for k in TOKENS}}
        return _append(root, ledger, rows, [row], max(now_ns, rows[-1]["at_ns"] if rows else 1))
