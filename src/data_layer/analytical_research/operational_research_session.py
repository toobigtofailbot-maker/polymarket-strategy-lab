"""Operational research session rules (S10-CAP-OPERATIONAL-SCALING-01).

Pure validation and derivation only: no file, clock, process or network access. The operator command
(``tools/alpha/run_operational_completion.py``) reads the bytes and calls these rules; the study journal rules stay in
``prospective_study``. Nothing here grants an approval, accepts evidence, trades or activates anything.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from src.data_layer.analytical_research import prospective_study as PS
from src.data_layer.analytical_research.prospective_study import _fields, _match, count, digest, require, when

SESSION_SCHEMA = "s10-capture-session-v1"
COHORT_SCHEMA = "s10-frozen-cohort-v1"
ACCEPTANCE_SCHEMA = "s10-native-origin-acceptance-v1"
HUNTER_SCHEMA = "s10-hunter-study-forecast-v1"
SET_SCHEMA = "s10-hermes-specialist-batch-set-v1"
MAX_CHUNK = 500
MAX_PLANS = 8

# Child outcomes (3.6 E). Only these three may be read again, each as a new child.
CAPTURED, PAGE_ONLY, KILLED, FAILED, INTERRUPTED, UNCERTAIN = (
    "CAPTURED_BOUNDED", "PAGE_ONLY", "KILLED", "FAILED", "INTERRUPTED", "UNCERTAIN")
RETRYABLE = (FAILED, INTERRUPTED, KILLED)
DONE = (CAPTURED, PAGE_ONLY)
NORMAL_ENDS = ("DURATION_EXPIRED", "NETWORK_CALL_LIMIT")
STOPPERS = ("KILL", "EXPIRY")


# ------------------------------------------------------------------ A: the owner session record


def validate_session(value: object) -> dict:
    """An owner session record: one release, the five native hosts, one ordered slice of one frozen cohort."""
    code = "SESSION_RECORD_INVALID"
    record = _fields(value, "schema_id record_id approver operation purpose release hosts rights cohort chunk state_root valid_from "
                            "valid_until per_attempt max_attempts max_retries_per_market cost_ceiling_usd budget rolling", code)
    require(record["schema_id"] == SESSION_SCHEMA and record["operation"] == "PUBLIC_CAPTURE_SESSION"
            and record["purpose"] in ("DECISION", "SETTLEMENT"), code)
    _match(PS._NAME_RE, record["record_id"], code)
    require(type(record["approver"]) is str and 0 < len(record["approver"].strip()) <= 200, code)
    _match(PS._RELEASE_RE, record["release"], code)
    require(record["hosts"] == list(PS.HOSTS), "CAPTURE_HOSTS_MISMATCH")
    rights = _fields(record["rights"], "statement source", "CAPTURE_RIGHTS_MISSING")
    require(all(type(v) is str and 0 < len(v.strip()) <= 2000 for v in rights.values()), "CAPTURE_RIGHTS_MISSING")
    require(type(record["cohort"]) is str and 0 < len(record["cohort"]) <= 200, code)
    if record["purpose"] == "DECISION":
        chunk = _fields(record["chunk"], "start end", code)
        require(type(chunk["start"]) is int and type(chunk["end"]) is int and 0 <= chunk["start"] < chunk["end"]
                and chunk["end"] - chunk["start"] <= MAX_CHUNK, code)
    else:
        _match(PS._SHA_RE, _fields(record["chunk"], "study", code)["study"], code)
    require(type(record["state_root"]) is str and 0 < len(record["state_root"]) <= 1024, code)
    start, end = when(record["valid_from"], code), when(record["valid_until"], code)
    require(start < end <= start + timedelta(days=7), code)
    for limit in _fields(record["per_attempt"], " ".join(PS.CEILINGS), code).values():
        count(limit, "CAPTURE_CEILING_INVALID")
    count(record["max_retries_per_market"], code, 0, 2)
    count(record["max_attempts"], code, 1, MAX_CHUNK * 3)
    require(type(record["cost_ceiling_usd"]) is int and record["cost_ceiling_usd"] == 0, "CAPTURE_PAID_SOURCE_REFUSED")
    budget = _fields(record["budget"], "budget_id total_requests total_bytes total_seconds", code)
    _match(PS._NAME_RE, budget["budget_id"], code)
    for key in ("total_requests", "total_bytes", "total_seconds"):
        count(budget[key], "CAPTURE_CEILING_INVALID")
    rolling = _fields(record["rolling"], "window_seconds requests", code)
    count(rolling["window_seconds"], code, 3600, 7 * 86400)
    count(rolling["requests"], "CAPTURE_CEILING_INVALID")
    return record


def admitted(session: dict, cohort: dict, study_markets: list | None = None) -> list[dict]:
    """The markets this record admits, in order: its chunk of the cohort's eligible list, or the named study's enrolment."""
    require(session["cohort"] == cohort["cohort_id"], "SESSION_COHORT_MISMATCH")
    eligible = [e["market"] for e in cohort["eligible"]]
    if session["purpose"] == "DECISION":
        require(study_markets is None and session["chunk"]["end"] <= len(eligible), "SESSION_COHORT_MISMATCH")
        markets = eligible[session["chunk"]["start"]:session["chunk"]["end"]]
    else:
        require(study_markets is not None and all(m in eligible for m in study_markets), "SESSION_COHORT_MISMATCH")
        markets = sorted(study_markets, key=lambda m: int(m["market_id"]))
    require(len(markets) > 0 and session["max_attempts"] <= len(markets) * (1 + session["max_retries_per_market"]),
            "SESSION_RECORD_INVALID")
    return markets


def child_plan(session: dict, market: dict) -> dict:
    """The derived, never supplied, v1 plan of one session child."""
    return {"schema_id": PS.PLAN_SCHEMA, "release": session["release"], "markets": [market], "rights": session["rights"],
            "hosts": session["hosts"], "starts_at": session["valid_from"], "ends_at": session["valid_until"],
            "ceilings": session["per_attempt"]}


def marker_name(session_sha256: str, ordinal: int) -> str:
    return f"attempt-session-{session_sha256}-{ordinal:05d}.json"


def child_name(ordinal: int) -> str:
    return f"child-{ordinal:05d}"


def stop_reason(kill_present: bool, now: str, session: dict) -> str | None:
    """The trusted check before and during every child: a kill file or the end of validity stops the run."""
    return "KILL" if kill_present else "EXPIRY" if when(now) >= when(session["valid_until"]) else None


# ------------------------------------------------------------------ E: outcomes from native terminals only


def _terminal(value: object) -> dict | None:
    if value is None:
        return None
    found = _fields(value, "status error_codes stop_reason", "SESSION_EVIDENCE_INVALID")
    require(type(found["status"]) is str and type(found["error_codes"]) is list, "SESSION_EVIDENCE_INVALID")
    return found


def outcome(native: dict, accepted: int) -> str:
    """One child's outcome from its separately recorded page and runtime terminals and the recomputed accepted rows."""
    try:
        found = _fields(native, "status error_codes stop_reason page runtime stopped_by wall_ms", "SESSION_EVIDENCE_INVALID")
        page, runtime, by = _terminal(found["page"]), _terminal(found["runtime"]), found["stopped_by"]
        require(page is not None and by in ("NONE",) + STOPPERS, "SESSION_EVIDENCE_INVALID")
    except PS.StudyStop:
        return UNCERTAIN
    stopped = lambda t: t["status"] == "STOPPED" and t["stop_reason"] == "CALLER_STOP"  # noqa: E731 - only the session sets it
    if stopped(page) or (runtime is not None and stopped(runtime)):
        return KILLED if by in STOPPERS else UNCERTAIN
    if page["status"] == "FAILED" or (page["status"] == "STOPPED" and page["stop_reason"] == "NETWORK_CALL_LIMIT"):
        return FAILED
    if page["status"] != "OK":
        return UNCERTAIN
    if runtime is None:
        return PAGE_ONLY
    if runtime["status"] == "FAILED":
        return FAILED
    if runtime["status"] == "STOPPED" and runtime["stop_reason"] in NORMAL_ENDS:
        return CAPTURED if accepted > 0 else PAGE_ONLY
    return UNCERTAIN


def market_state(children: list[str], max_retries: int) -> str:
    """NOT_REACHED, a done outcome, RETRYABLE or EXHAUSTED from one market's child outcomes in ordinal order."""
    if not children:
        return "NOT_REACHED"
    last = children[-1]
    if last in DONE or last == UNCERTAIN:
        return last
    return "RETRYABLE" if len(children) <= max_retries else "EXHAUSTED"


# ------------------------------------------------------------------ D: frozen cohort and native origin acceptance


def validate_acceptance(value: object, subject_kind: str, subject_sha256: str, release: str) -> bool:
    """True only for an independent acceptance of exactly this native subject; any other shape or subject is a mismatch."""
    try:
        found = _fields(value, "schema_id acceptance_id accepted_by subject_kind subject_sha256 release evidence_origin accepted_at",
                        "ACCEPTANCE_INVALID")
        _match(PS._NAME_RE, found["acceptance_id"], "ACCEPTANCE_INVALID")
        when(found["accepted_at"], "ACCEPTANCE_INVALID")
        require(type(found["accepted_by"]) is str and 0 < len(found["accepted_by"].strip()) <= 200, "ACCEPTANCE_INVALID")
    except PS.StudyStop:
        return False
    return (found["schema_id"], found["subject_kind"], found["subject_sha256"], found["release"], found["evidence_origin"]) == (
        ACCEPTANCE_SCHEMA, subject_kind, subject_sha256, release, PS.CAPTURED)


def _identity(market_id: object, condition_id: object, tokens: object) -> dict | None:
    try:
        return PS.validate_market({"market_id": str(market_id), "condition_id": condition_id,
                                   "token_ids": [str(t) for t in tokens] if type(tokens) is list else tokens}, "COHORT_INVALID")
    except PS.StudyStop:
        return None


def screener_core(manifest: dict, raw_markets: dict, manifest_sha256: str, release: str, accepted: bool) -> dict:
    """Cohort core from one verified screener manifest; ``raw_markets`` = {market id: archived Gamma row} of its pages."""
    coverage, summary = manifest["coverage"], manifest["summary"]
    observed, eligible = [], []
    for row in manifest["markets"]:
        observed.append({"market_id": row["market_id"], "state": row["selection_state"], "reasons": list(row["reason_codes"])})
        if row["selection_state"] in ("SELECTED", "NOT_ACQUIRED") and row["market_id"] in raw_markets:
            raw = raw_markets[row["market_id"]]
            tokens = PS._listed(raw.get("clobTokenIds")) if raw.get("clobTokenIds") is not None else None
            found = _identity(row["market_id"], raw.get("conditionId"), tokens)
            if found is not None:
                eligible.append({"market": found})
    pagination = coverage["stop_reason"] == "PAGE_BOUND_REACHED" and coverage["conflicting_ids"] == 0
    return _core("SCREENER", release, manifest_sha256, manifest["as_of_utc"], observed, eligible, accepted, "SCREENER_MANIFEST", {
        "native": {k: coverage[k] for k in ("stop_reason", "conflicting_ids", "pages_requested", "available", "unavailable",
                                              "invalid", "book_counts", "external_universe_completeness")},
        "assessment": summary["assessment"]}, pagination,
        pagination and summary["assessment"] == "MECHANICS_OBSERVATIONS_COMPLETE_FOR_CAPTURE")


def hunter_core(manifest: dict, terminal_sha256: str, release: str, accepted: bool) -> dict:
    """Cohort core from one verified Hunter operation: its universe, triage and queue are already re-derived natively."""
    observed, eligible = [], []
    for market in manifest["markets"]:
        observed.append({"market_id": market.get("gamma_market_id"), "state": "ELIGIBLE" if market.get("reason") is None else "INELIGIBLE",
                         "reasons": [] if market.get("reason") is None else [market["reason"]]})
        if market.get("reason") is None:
            found = _identity(market.get("gamma_market_id"), market.get("condition_id"), market.get("tokens"))
            if found is not None:
                eligible.append({"market": found})
    cutoff = datetime.fromtimestamp(manifest["clocks"]["source_cutoff_ns"] // 10**9, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _core("HUNTER_PIT", release, terminal_sha256, cutoff, observed, eligible, accepted, "HUNTER_TERMINAL",
                 {"pagination": "UNPROVEN", "discovery": manifest["discovery"]}, False, False)


def _core(kind, release, subject_sha256, as_of, observed, eligible, accepted, subject_kind, coverage, pagination, observed_complete):
    eligible = sorted({e["market"]["market_id"]: e for e in eligible}.values(), key=lambda e: int(e["market"]["market_id"]))
    return {"schema_id": COHORT_SCHEMA, "source_kind": kind, "source_release": release, "release_proven": False,
            "source_subject_kind": subject_kind, "source_sha256": subject_sha256, "as_of": as_of,
            "observed": sorted(observed, key=lambda o: (str(o["market_id"]),)), "eligible": eligible, "coverage": coverage,
            "pagination_complete": pagination, "observed_complete": observed_complete, "external_universe": "UNPROVEN",
            "evidence_origin": PS.CAPTURED if accepted else PS.FIXTURE}


def cohort_id(core: dict) -> str:
    return f"{COHORT_SCHEMA}:sha256:{digest(core)}"


def check_policy(protocol: dict, cohort: dict) -> None:
    """A v2 discovery policy is exactly this frozen cohort: same id, coverage flags and eligible order."""
    policy = protocol["discovery_policy"]
    require(policy["schema_id"] == PS.POLICY_V2 and policy["cohort_id"] == cohort["cohort_id"]
            and policy["pagination_complete"] is cohort["pagination_complete"]
            and policy["observed_complete"] is cohort["observed_complete"]
            and policy["universe"] == [e["market"]["market_id"] for e in cohort["eligible"]], "STUDY_COHORT_MISMATCH")
    require(protocol["evidence_origin"] == cohort["evidence_origin"], "MIXED_EVIDENCE_ORIGIN")


# ------------------------------------------------------------------ H: Hunter decision clock and producer identity


def decision_clock(evaluated_ns: int, influence_ns: int | None, finding_ends_ns: list[int]) -> int:
    """The latest moment any input of the decision existed; never an earlier one and never a chosen later one."""
    values = [evaluated_ns] + ([influence_ns] if influence_ns is not None else []) + list(finding_ends_ns)
    require(all(type(v) is int and v > 0 for v in values), "HUNTER_CLOCK_INVALID")
    return max(values)


def oriented_p_yes(payout_lower: str | None, token_id: str | None, yes_token_id: str) -> str | None:
    """The probability the native economics used, stated for Yes; null when no candidate reached economics."""
    if payout_lower is None:
        return None
    lower = Decimal(payout_lower)
    return format(lower if token_id == yes_token_id else 1 - lower, "f")


def hunter_receipt_id(core: dict) -> str:
    return "hunter:sha256:" + digest(core)


# ------------------------------------------------------------------ G: specialist batch set


def validate_batch_set(value: object) -> dict:
    code = "SET_INVALID"
    found = _fields(value, "schema_id set_id approved_by release host_id set_root valid_until_ns plans skipped", code)
    require(found["schema_id"] == SET_SCHEMA, code)
    _match(PS._NAME_RE, found["set_id"], code)
    _match(PS._RELEASE_RE, found["release"], code)
    require(type(found["approved_by"]) is str and 0 < len(found["approved_by"].strip()) <= 200
            and type(found["host_id"]) is str and 0 < len(found["host_id"]) <= 200
            and type(found["set_root"]) is str and 0 < len(found["set_root"]) <= 1024
            and type(found["valid_until_ns"]) is int and found["valid_until_ns"] > 0, code)
    plans, skipped = found["plans"], found["skipped"]
    require(type(plans) is list and 1 <= len(plans) <= MAX_PLANS and type(skipped) is list and len(skipped) <= MAX_PLANS, code)
    for plan in plans:
        plan = _fields(plan, "plan_sha256 contract rubric_commitment", code)
        _match(PS._SHA_RE, plan["plan_sha256"], code)
        require(all(type(plan[k]) is str and 0 < len(plan[k]) <= 200 for k in ("contract", "rubric_commitment")), code)
    require(len({p["plan_sha256"] for p in plans}) == len(plans), code)
    for item in skipped:
        item = _fields(item, "contract reason_code case_sha256", code)
        _match(PS._SHA_RE, item["case_sha256"], code)
        require(all(type(item[k]) is str and 0 < len(item[k]) <= 200 for k in ("contract", "reason_code")), code)
    return found


# ------------------------------------------------------------------ F: study production states


def disposition(states: list[str]) -> str:
    """What the driver may do for one market from its decision children's outcomes (oldest first)."""
    if any(s == UNCERTAIN for s in states):
        return "WAITING_FOR_CAPTURE"
    if CAPTURED in states:
        return "ENROL"
    return "WAITING_FOR_CAPTURE" if not states or states[-1] == INTERRUPTED else "ENROL_OR_REFUSE"
