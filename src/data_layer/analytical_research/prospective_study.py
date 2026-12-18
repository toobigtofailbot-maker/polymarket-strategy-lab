"""Pure rules of one approved public capture, its settlement and one prospective study (S10-CAP-INTEGRATED-LIVE-OPS-01).

* Capture: a plan and a separate approval record must agree exactly before anything is contacted.
* Settlement: a winner is read only from archived raw bytes; every doubt stays ``UNRESOLVED``.
* Study: one frozen protocol, one ordered journal, one evaluation of ``net_usdc_per_intended_share``.

No file, clock, network, registry or store is touched here: the operator command supplies bytes and times. A digest shows
which bytes were used, never who approved them. Nothing here accepts a study, a method or an edge.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation, localcontext
import hashlib
import json
import re

from src.data_layer.analytical_research import forecast_evaluation as FE
from src.data_layer.analytical_research import source_grounding as SG

WP_ID = "S10-CAP-INTEGRATED-LIVE-OPS-01"
CORPUS_CLASS = "LOCAL_REAL_PIT"
FIXTURE, CAPTURED = "CONTROLLED_FIXTURE", "RECORDED_CAPTURE"
CEILING = {FIXTURE: "TECHNICAL_ONLY", CAPTURED: "CONSISTENT_AS_RECORDED"}

PLAN_SCHEMA = "s10-capture-plan-v1"
APPROVAL_SCHEMA = "s10-capture-approval-v1"
HOSTS = ("clob.polymarket.com", "data-api.polymarket.com", "gamma-api.polymarket.com", "polygon.drpc.org",
         "ws-subscriptions-clob.polymarket.com")  # the five public hosts one native run contacts
CEILINGS = {"requests": "max_network_calls", "bytes": "max_store_bytes", "rows": "max_store_rows",
            "reconnects": "max_reconnect_attempts", "retries": "max_retries", "runtime_seconds": "max_runtime_seconds"}

PROTOCOL_SCHEMA = "s10-prospective-study-protocol-v1"
POLICY_SCHEMA, RULE_SCHEMA = "s10-study-discovery-policy-v1", "s10-study-decision-rule-v1"
POLICY_V2, RULE_V2 = "s10-study-discovery-policy-v2", "s10-study-decision-rule-v2"  # S10-CAP-OPERATIONAL-SCALING-01
HUNTER_RULE = "HUNTER_ENTRY_ECONOMICS_V1"  # the native Hunter entry economics, measured as its own frozen method
SELECTION = "ONE_MARKET_PER_EVENT_GROUP_LOWEST_MARKET_ID_FIRST"  # the one selection that _enrolment implements
DECISION = "BUY_THE_UNDERPRICED_OUTCOME_AT_CHANCE_MINUS_EDGE"  # the one rule that decide() implements
MAX_UNIVERSE = 20_000
JOURNAL_SCHEMA = "s10-prospective-study-journal-v1"
MEASURE = "net_usdc_per_intended_share"
Z_95 = Decimal("1.6448536269514722")
Z_80 = Decimal("0.8416212335729143")
Z_TWO_SIDED = Decimal("1.9599639845400545")
ADVERSE = (Decimal("0.01"), Decimal("0.03"))
HURDLE = Decimal("0.01")
COVERAGE = Decimal("0.90")
MIN_EVENTS, MAX_EVENTS = 200, 4000
MIN_EMBARGO, MAX_CADENCE, MAX_FAILURES = 7 * 86400, 300, 5
DEFAULT_SD, MIN_SD_EVENTS = Decimal("0.50"), 30

_SHA_RE = re.compile(r"[0-9a-f]{64}")
_RELEASE_RE = re.compile(r"[0-9a-f]{40}")
_CONDITION_RE = re.compile(r"0x[0-9a-f]{64}")
_TOKEN_RE = re.compile(r"[1-9][0-9]{0,77}")
_MARKET_RE = re.compile(r"[1-9][0-9]{0,18}")
_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}")
_COST_MODEL_RE = re.compile(r"costmodel:sha256:[0-9a-f]{64}")
_TIME_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{6})?Z")
_EXACT_UTC_RE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-9]{2}:[0-9]{2})(?:\.([0-9]{6}|[0-9]{9}))?Z")
_EPOCH = datetime(1970, 1, 1)
NS_PER_SECOND = 10**9
_DECIMAL_RE = re.compile(r"-?(0|[1-9][0-9]{0,11})(\.[0-9]{1,30})?")


class StudyStop(SG.GroundingStop):
    """Closed refusal with a stable code; never echoes input."""


def require(condition: bool, code: str) -> None:
    if not condition:
        raise StudyStop(code)


def digest(value: object) -> str:
    return hashlib.sha256(SG.canonical_bytes(value)).hexdigest()


def when(value: object, code: str = "TIMESTAMP_INVALID") -> datetime:
    require(type(value) is str and _TIME_RE.fullmatch(value) is not None, code)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise StudyStop(code) from None


def exact_utc_ns(value: object, code: str = "TIMESTAMP_INVALID") -> int:
    """Parse whole, microsecond or nanosecond UTC timestamps with exact integer arithmetic."""
    match = _EXACT_UTC_RE.fullmatch(value) if type(value) is str else None
    require(match is not None, code)
    clock, fraction = match.groups()
    try:
        elapsed = datetime.fromisoformat(clock) - _EPOCH
    except ValueError:
        raise StudyStop(code) from None
    return (elapsed.days * 86400 + elapsed.seconds) * NS_PER_SECOND + int((fraction or "").ljust(9, "0"))


def exact_utc_stamp(ns: int, code: str = "HUNTER_CLOCK_INVALID") -> str:
    require(type(ns) is int, code)
    seconds, fraction = divmod(ns, NS_PER_SECOND)
    try:
        clock = (_EPOCH + timedelta(seconds=seconds)).isoformat(timespec="seconds")
    except OverflowError:
        raise StudyStop(code) from None
    suffix = "" if fraction == 0 else f".{fraction // 1000:06d}" if fraction % 1000 == 0 else f".{fraction:09d}"
    stamp = clock + suffix + "Z"
    require(exact_utc_ns(stamp, code) == ns, code)
    return stamp


def number(value: object, code: str, low: str | None = "0", high: str | None = None) -> Decimal:
    require(type(value) is str and _DECIMAL_RE.fullmatch(value) is not None, code)
    result = Decimal(value)
    require((low is None or result >= Decimal(low)) and (high is None or result <= Decimal(high)), code)
    return result


def count(value: object, code: str, low: int = 1, high: int = 2**63 - 1) -> int:
    require(type(value) is int and low <= value <= high, code)
    return value


def _match(pattern: re.Pattern, value: object, code: str) -> str:
    require(type(value) is str and pattern.fullmatch(value) is not None, code)
    return value


def _fields(value: object, keys: str, code: str) -> dict:
    require(type(value) is dict and set(value) == set(keys.split()), code)
    return value


def validate_market(value: object, code: str) -> dict:
    market = _fields(value, "market_id condition_id token_ids", code)
    _match(_MARKET_RE, market["market_id"], code)
    _match(_CONDITION_RE, market["condition_id"], code)
    tokens = market["token_ids"]
    require(type(tokens) is list and len(tokens) == 2 and tokens[0] != tokens[1], code)
    for token in tokens:
        _match(_TOKEN_RE, token, code)
    return market


# ------------------------------------------------------------------ capture plan, approval record, admission

SHARED = ("release", "hosts", "markets", "ceilings")


def _shared(value: dict, code: str) -> None:
    _match(_RELEASE_RE, value["release"], code)
    require(value["hosts"] == list(HOSTS), "CAPTURE_HOSTS_MISMATCH")  # a run never contacts an unnamed host
    # one native run follows one condition, so one plan names exactly one market
    require(type(value["markets"]) is list and len(value["markets"]) == 1, code)
    validate_market(value["markets"][0], code)
    for limit in _fields(value["ceilings"], " ".join(CEILINGS), code).values():
        count(limit, "CAPTURE_CEILING_INVALID")


def validate_plan(value: object) -> dict:
    code = "CAPTURE_PLAN_INVALID"
    plan = _fields(value, "schema_id release markets rights hosts starts_at ends_at ceilings", code)
    require(plan["schema_id"] == PLAN_SCHEMA, code)
    _shared(plan, code)
    rights = _fields(plan["rights"], "statement source", "CAPTURE_RIGHTS_MISSING")
    require(all(type(v) is str and 0 < len(v.strip()) <= 2000 for v in rights.values()), "CAPTURE_RIGHTS_MISSING")
    require(when(plan["starts_at"], code) < when(plan["ends_at"], code), code)
    return plan


def validate_approval(value: object) -> dict:
    code = "CAPTURE_APPROVAL_INVALID"
    record = _fields(value, "schema_id record_id approver operation plan_sha256 release rights_sha256 hosts markets ceilings "
                            "state_root valid_from valid_until attempts cost_ceiling_usd budget", code)
    require(record["schema_id"] == APPROVAL_SCHEMA and record["operation"] == "PUBLIC_CAPTURE", code)
    _match(_NAME_RE, record["record_id"], code)
    require(type(record["approver"]) is str and 0 < len(record["approver"].strip()) <= 200, code)
    _shared(record, code)
    for key in ("plan_sha256", "rights_sha256"):
        _match(_SHA_RE, record[key], code)
    require(type(record["state_root"]) is str and 0 < len(record["state_root"]) <= 1024, code)
    require(when(record["valid_from"], code) < when(record["valid_until"], code), code)
    require(type(record["attempts"]) is int and record["attempts"] == 1, code)
    require(type(record["cost_ceiling_usd"]) is int and record["cost_ceiling_usd"] == 0, "CAPTURE_PAID_SOURCE_REFUSED")
    budget = _fields(record["budget"], "budget_id total_requests total_bytes total_seconds", code)
    _match(_NAME_RE, budget["budget_id"], code)
    for key in ("total_requests", "total_bytes", "total_seconds"):
        count(budget[key], "CAPTURE_CEILING_INVALID")
    return record


def admit(plan: dict, plan_sha256: str, record: dict, record_sha256: str, typed_digest: str, release: str, now: datetime) -> int:
    """Seconds this run may last, after every shared field, the exact release and both windows agree."""
    require(typed_digest == record_sha256, "CAPTURE_DIGEST_MISMATCH")
    require(record["plan_sha256"] == plan_sha256 and record["rights_sha256"] == digest(plan["rights"])
            and all(record[k] == plan[k] for k in SHARED), "CAPTURE_APPROVAL_MISMATCH")
    require(plan["release"] == release, "CAPTURE_RELEASE_MISMATCH")
    require(when(plan["starts_at"]) <= now and when(record["valid_from"]) <= now, "CAPTURE_WINDOW_NOT_OPEN")
    seconds = int((min(when(plan["ends_at"]), when(record["valid_until"])) - now).total_seconds())
    require(seconds >= 1, "CAPTURE_WINDOW_CLOSED")
    return min(seconds, plan["ceilings"]["runtime_seconds"])


V1_MARKER = "plan_sha256 record_sha256 budget reserved at"
CHILD_MARKER = V1_MARKER + " kind session_sha256 ordinal market_id retry_of until"


def ledger(markers: list) -> list[dict]:
    """The one closed reader of a state root's attempt markers: a single-run (v1) or a session-child marker, nothing else.
    Every session's ordinals are exactly 0..n-1."""
    ordinals: dict = {}
    for marker in markers:
        child = type(marker) is dict and "kind" in marker
        marker = _fields(marker, CHILD_MARKER if child else V1_MARKER, "CAPTURE_LEDGER_INVALID")
        require(type(marker["budget"]) is dict and type(marker["reserved"]) is dict, "CAPTURE_LEDGER_INVALID")
        when(marker["at"], "CAPTURE_LEDGER_INVALID")
        if child:
            require(marker["kind"] == "SESSION_CHILD" and marker["record_sha256"] == marker["session_sha256"]
                    and type(marker["ordinal"]) is int and marker["ordinal"] >= 0
                    and (marker["retry_of"] is None or type(marker["retry_of"]) is int), "CAPTURE_LEDGER_INVALID")
            _match(_SHA_RE, marker["session_sha256"], "CAPTURE_LEDGER_INVALID")
            when(marker["until"], "CAPTURE_LEDGER_INVALID")
            ordinals.setdefault(marker["session_sha256"], []).append(marker["ordinal"])
    require(all(sorted(v) == list(range(len(v))) for v in ordinals.values()), "CAPTURE_LEDGER_INVALID")
    return markers


def _caps(budget: dict, reserved: dict, markers: list[dict], now: str, windows: list) -> None:
    """Every limit in force over the common ledger: this budget's totals and every rolling window, of any session."""
    used = {"requests": 0, "bytes": 0, "runtime_seconds": 0}
    for marker in markers:
        if marker["budget"].get("budget_id") == budget["budget_id"]:
            require(marker["budget"] == budget, "CAPTURE_BUDGET_MISMATCH")  # one id has one total
            for key in used:
                used[key] += count(marker["reserved"].get(key), "CAPTURE_LEDGER_INVALID")
    for key, total in (("requests", "total_requests"), ("bytes", "total_bytes"), ("runtime_seconds", "total_seconds")):
        require(used[key] + reserved[key] <= budget[total], "CAPTURE_BUDGET_EXHAUSTED")
    moment = when(now)
    for window in windows:
        start = moment - timedelta(seconds=window["window_seconds"])
        recent = sum(count(m["reserved"].get("requests"), "CAPTURE_LEDGER_INVALID") for m in markers if when(m["at"]) > start)
        require(recent + reserved["requests"] <= window["requests"], "CAPTURE_ROLLING_EXHAUSTED")


def reserve(record: dict, record_sha256: str, markers: list[dict], now: str, windows: list = ()) -> dict:
    """The one attempt marker: it reserves the full ceilings, whatever the run later uses. ``windows`` are the rolling
    limits of every session record in the state root."""
    for marker in ledger(markers):
        require(marker["plan_sha256"] != record["plan_sha256"] and marker["record_sha256"] != record_sha256,
                "CAPTURE_ATTEMPT_CONSUMED")
    _caps(record["budget"], record["ceilings"], markers, now, windows)
    return {"plan_sha256": record["plan_sha256"], "record_sha256": record_sha256, "budget": record["budget"],
            "reserved": record["ceilings"], "at": now}


def reserve_child(session: dict, session_sha256: str, market_id: str, retry_of: int | None, plan_sha256: str, markers: list[dict],
                  now: str, windows: list) -> dict:
    """The next durable ordinal of one session. A retry is a full new reservation of the same derived plan."""
    mine = []
    for marker in ledger(markers):
        child = "kind" in marker
        require(child or marker["record_sha256"] != session_sha256, "CAPTURE_ATTEMPT_CONSUMED")
        if child and marker["session_sha256"] == session_sha256:
            mine.append(marker)
    require(len(mine) < session["max_attempts"], "CAPTURE_ATTEMPTS_EXHAUSTED")
    tries = [m for m in mine if m["market_id"] == market_id]
    require(len(tries) <= session["max_retries_per_market"], "CAPTURE_RETRIES_EXHAUSTED")
    require((retry_of is None) == (not tries) and (retry_of is None or retry_of == tries[-1]["ordinal"]), "CAPTURE_LEDGER_INVALID")
    _caps(session["budget"], session["per_attempt"], markers, now, windows)
    return {"kind": "SESSION_CHILD", "plan_sha256": plan_sha256, "record_sha256": session_sha256, "budget": session["budget"],
            "reserved": session["per_attempt"], "at": now, "session_sha256": session_sha256, "ordinal": len(mine),
            "market_id": market_id, "retry_of": retry_of, "until": session["valid_until"]}


# ------------------------------------------------------------------ settlement from archived raw bytes


def _loads(body: bytes) -> object:
    def unique(pairs):
        require(len({k for k, _ in pairs}) == len(pairs), "SETTLEMENT_BYTES_INVALID")
        return dict(pairs)
    try:
        return json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise StudyStop("SETTLEMENT_BYTES_INVALID") from None


def _listed(value: object) -> list:
    """Gamma sends some arrays as JSON text."""
    if type(value) is str:
        value = _loads(value.encode("utf-8"))
    require(type(value) is list, "SETTLEMENT_BYTES_INVALID")
    return value


def _venue_time(value: object) -> datetime:
    """Venue spellings: epoch milliseconds, ``...Z`` or ``YYYY-MM-DD HH:MM:SS+00``."""
    try:
        if type(value) is int or (type(value) is str and value.isdigit()):
            return datetime.fromisoformat("1970-01-01T00:00:00+00:00") + timedelta(milliseconds=int(value))
        found = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(found.tzinfo is not None, "SETTLEMENT_TIME_MISSING")
        return found
    except (ValueError, AttributeError, OverflowError):
        raise StudyStop("SETTLEMENT_TIME_MISSING") from None


def _signals(market: dict, row: dict) -> list[tuple[str, datetime]]:
    """(winning token, venue time) for every final message of this exact condition in one archived row."""
    tokens, out = market["token_ids"], []
    document = _loads(row["body"])
    if row["source_kind"] == "WS":
        for message in document if type(document) is list else [document]:
            if type(message) is not dict or message.get("event_type") != "market_resolved" \
                    or message.get("market") != market["condition_id"]:
                continue
            if "assets_ids" in message:
                require(sorted(map(str, _listed(message["assets_ids"]))) == sorted(tokens), "SETTLEMENT_ASSET_UNKNOWN")
            require(message.get("winning_asset_id") in tokens, "SETTLEMENT_ASSET_UNKNOWN")
            out.append((message["winning_asset_id"], _venue_time(message.get("timestamp"))))
    elif row["source_kind"] == "GAMMA" and type(document) is dict and document.get("conditionId") == market["condition_id"]:
        final = str(document.get("umaResolutionStatus") or "").lower() == "resolved" or document.get("automaticallyResolved") is True
        if document.get("closed") is True and final:
            require(str(document.get("id")) == market["market_id"] and sorted(_listed(document.get("clobTokenIds"))) == sorted(tokens),
                    "SETTLEMENT_ASSET_UNKNOWN")
            try:
                payouts = [Decimal(str(p)) for p in _listed(document.get("outcomePrices"))]
            except InvalidOperation:
                raise StudyStop("SETTLEMENT_PAYOUT_NOT_FULL") from None
            require(sorted(payouts) == [0, 1], "SETTLEMENT_PAYOUT_NOT_FULL")
            winner = _listed(document["clobTokenIds"])[payouts.index(Decimal(1))]
            out.append((winner, _venue_time(document.get("closedTime") or document.get("umaEndDate"))))
    return out


def rule_terms(document: object) -> dict | None:
    """The material resolution terms of one Gamma market page, or None when it states no rule text.

    ``rule_sha256`` covers question, rule text and resolution source. ``rule_text_sha256`` is the sha256 of the rule text
    bytes (Gamma ``description``), the same representation as the native ``rule_content_sha256`` of a grounded rule file."""
    if type(document) is not dict or type(document.get("description")) is not str or not document["description"]:
        return None
    return {"rule_sha256": digest({k: document.get(k) for k in ("question", "description", "resolutionSource")}),
            "rule_text_sha256": hashlib.sha256(document["description"].encode("utf-8")).hexdigest()}


def settle(market: dict, rows: list[dict], committed_at: str, due: datetime | None = None, terms: str | None = None) -> dict:
    """One label from archived bytes, or UNRESOLVED with the reason. ``rows`` are all candidate raw occurrences.

    With ``due``, a row received after it does not exist yet: the label is fixed as of the evaluation time. With ``terms``
    (the enrolled ``rule_sha256``) every archived Gamma page of this market must still state them: a changed or unprovable
    rule leaves the market unresolved."""
    committed, found, late, pages = when(committed_at), [], False, []
    try:
        for row in rows:
            if due is not None and when(row["received_at"]) > due:
                late = True
                continue
            if terms is not None and row["source_kind"] == "GAMMA":
                document = _loads(row["body"])
                if type(document) is dict and document.get("conditionId") == market["condition_id"]:
                    pages.append(rule_terms(document))
            for winner, resolved in _signals(market, row):
                require(resolved <= when(row["received_at"]), "SETTLEMENT_CLOCK_INCONSISTENT")
                require(resolved > committed, "SETTLEMENT_NOT_AFTER_COMMITMENT")
                found.append((winner, resolved, row["received_at"], row["occurrence_id"]))
        require(bool(found), "SETTLEMENT_RECEIVED_AFTER_DUE" if late else "SETTLEMENT_NOT_OBSERVED")
        require(len({f[0] for f in found}) == 1, "SETTLEMENT_CONFLICT")
        if terms is not None:
            require(bool(pages) and None not in pages, "SETTLEMENT_RULE_UNPROVEN")
            require(all(t["rule_sha256"] == terms for t in pages), "SETTLEMENT_RULE_CHANGED")
    except StudyStop as stop:
        return {"status": "UNRESOLVED", "reason": str(stop), "winning_token_id": None, "resolved_at": None,
                "received_at": None, "raw_occurrence_ids": []}
    return {"status": "SETTLED", "reason": None, "winning_token_id": found[0][0],
            "resolved_at": min(f[1] for f in found).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "received_at": min(f[2] for f in found), "raw_occurrence_ids": sorted({f[3] for f in found})}


# ------------------------------------------------------------------ study protocol and sample size


def _moments(values: list[Decimal]) -> tuple[Decimal, Decimal]:
    """Mean and sample standard deviation (N - 1)."""
    mean = sum(values, Decimal(0)) / len(values)
    return mean, (sum(((v - mean) ** 2 for v in values), Decimal(0)) / (len(values) - 1)).sqrt()


def required_events(target_mean: Decimal, deviation: Decimal) -> int:
    with localcontext() as ctx:
        ctx.prec = 50
        size = ((Z_95 + Z_80) * deviation / (target_mean - HURDLE)) ** 2
        return max(MIN_EVENTS, int(size.to_integral_value(rounding=ROUND_CEILING)))


def development_deviation(protocol: dict) -> Decimal:
    """Deviation of the measure over independent development events, or the stated 0.50 when there are too few."""
    values = [Decimal(e["net_usdc_per_intended_share"]) for e in protocol["development"]]
    if len(values) < MIN_SD_EVENTS:
        return DEFAULT_SD
    with localcontext() as ctx:
        ctx.prec = 50
        deviation = _moments(values)[1]
    require(deviation > 0, "PROTOCOL_DEVELOPMENT_INVALID")
    return deviation


def validate_protocol(value: object) -> dict:
    code = "PROTOCOL_FIELDS_INVALID"
    p = _fields(value, "schema_id study_label release corpus_class evidence_origin method pipeline_sha256 decision_rule "
                       "decision_rule_sha256 discovery_policy discovery_policy_sha256 event_group_key measure window split development "
                       "size target_mean "
                       "enrolment_target expected_events cadence_seconds max_capture_failures fixed_study_cost_usd "
                       "cost_model_id", code)
    require(p["schema_id"] == PROTOCOL_SCHEMA and p["corpus_class"] == CORPUS_CLASS and p["evidence_origin"] in CEILING
            and p["event_group_key"] == "event_id" and p["measure"] == MEASURE, code)
    _match(_NAME_RE, p["study_label"], code)
    _match(_RELEASE_RE, p["release"], code)
    _match(_COST_MODEL_RE, p["cost_model_id"], code)  # the one native cost model of every execution and of the later first look
    method = _fields(p["method"], "method_id method_sha256", code)
    _match(_NAME_RE, method["method_id"], code)
    for found in (method["method_sha256"], p["pipeline_sha256"], p["decision_rule_sha256"], p["discovery_policy_sha256"]):
        _match(_SHA_RE, found, code)
    found = p["discovery_policy"]
    v2 = type(found) is dict and found.get("schema_id") == POLICY_V2
    policy = _fields(found, "schema_id selection universe" + " cohort_id pagination_complete observed_complete" * v2, "PROTOCOL_POLICY_INVALID")
    universe = policy["universe"]
    require(not v2 or (type(policy["cohort_id"]) is str and 0 < len(policy["cohort_id"]) <= 200
                       and type(policy["pagination_complete"]) is bool and type(policy["observed_complete"]) is bool),
            "PROTOCOL_POLICY_INVALID")
    require(policy["schema_id"] in (POLICY_SCHEMA, POLICY_V2) and policy["selection"] == SELECTION and type(universe) is list
            and 0 < len(universe) <= MAX_UNIVERSE and all(type(m) is str and _MARKET_RE.fullmatch(m) for m in universe)
            and universe == sorted(set(universe), key=int), "PROTOCOL_POLICY_INVALID")
    require(digest(policy) == p["discovery_policy_sha256"], "PROTOCOL_POLICY_DIGEST_MISMATCH")
    if type(p["decision_rule"]) is dict and p["decision_rule"].get("schema_id") == RULE_V2:
        rule = _fields(p["decision_rule"], "schema_id rule pipeline_values execution_pipeline_sha256 execution_decision_rule_sha256 "
                                           "mapping", "PROTOCOL_DECISION_RULE_INVALID")
        require(rule["rule"] == HUNTER_RULE and type(rule["pipeline_values"]) is dict and type(rule["mapping"]) is dict,
                "PROTOCOL_DECISION_RULE_INVALID")
        for found in (rule["execution_pipeline_sha256"], rule["execution_decision_rule_sha256"]):
            _match(_SHA_RE, found, "PROTOCOL_DECISION_RULE_INVALID")
    else:
        rule = _fields(p["decision_rule"], "schema_id rule min_edge tick", "PROTOCOL_DECISION_RULE_INVALID")
        require(rule["schema_id"] == RULE_SCHEMA and rule["rule"] == DECISION, "PROTOCOL_DECISION_RULE_INVALID")
        number(rule["min_edge"], "PROTOCOL_DECISION_RULE_INVALID", "0.001", "0.5")
        number(rule["tick"], "PROTOCOL_DECISION_RULE_INVALID", "0.0001", "0.1")
    require(digest(rule) == p["decision_rule_sha256"], "PROTOCOL_DECISION_RULE_DIGEST_MISMATCH")
    window = _fields(p["window"], "starts_at ends_at longest_horizon_seconds grace_seconds", code)
    start, end = when(window["starts_at"]), when(window["ends_at"])
    horizon = count(window["longest_horizon_seconds"], code, 1, 366 * 86400)
    count(window["grace_seconds"], code, 0, 90 * 86400)
    split = _fields(p["split"], "development_start selection_start development_end embargo_seconds", "PROTOCOL_SPLIT_INVALID")
    opened, selection, closed = (when(split[k]) for k in ("development_start", "selection_start", "development_end"))
    embargo = count(split["embargo_seconds"], "PROTOCOL_SPLIT_INVALID", 1, 366 * 86400)
    require(opened < selection < closed and start < end, "PROTOCOL_SPLIT_INVALID")
    require(embargo >= max(MIN_EMBARGO, horizon) and start >= closed + timedelta(seconds=embargo), "PROTOCOL_EMBARGO_INVALID")
    events, roles = p["development"], set()
    require(type(events) is list and 2 <= len(events) <= MAX_EVENTS, "PROTOCOL_DEVELOPMENT_INVALID")
    for event in events:
        event = _fields(event, "event_group market_id decided_at known_at net_usdc_per_intended_share", "PROTOCOL_DEVELOPMENT_INVALID")
        for key in ("event_group", "market_id"):
            _match(_NAME_RE, event[key], "PROTOCOL_DEVELOPMENT_INVALID")
        decided, known = when(event["decided_at"]), when(event["known_at"])
        boundary = selection if decided < selection else closed
        require(opened <= decided < known < boundary, "PROTOCOL_DEVELOPMENT_INVALID")  # nothing crosses its own boundary
        require(boundary == selection or decided >= selection + timedelta(seconds=embargo), "PROTOCOL_EMBARGO_INVALID")
        roles.add(boundary)
        number(event["net_usdc_per_intended_share"], "PROTOCOL_DEVELOPMENT_INVALID", None)
    require(len({e["event_group"] for e in events}) == len({e["market_id"] for e in events}) == len(events) and len(roles) == 2,
            "PROTOCOL_DEVELOPMENT_INVALID")
    size = _fields(p["size"], "shares min_price max_price", "PROTOCOL_SIZE_INVALID")
    shares = count(size["shares"], "PROTOCOL_SIZE_INVALID", 10, 1_000_000)
    low, high = (number(size[k], "PROTOCOL_SIZE_INVALID") for k in ("min_price", "max_price"))
    require(0 < low <= high < 1 and shares * high <= 100, "PROTOCOL_SIZE_INVALID")
    count(p["cadence_seconds"], "PROTOCOL_STOP_INVALID", 1, MAX_CADENCE)
    count(p["max_capture_failures"], "PROTOCOL_STOP_INVALID", 1, MAX_FAILURES)
    if p["fixed_study_cost_usd"] is not None:  # null is an honest unknown: the study can then only be inconclusive
        number(p["fixed_study_cost_usd"], "PROTOCOL_COST_INVALID")
    target_mean = number(p["target_mean"], "PROTOCOL_POWER_INVALID", None, "1")
    require(target_mean > HURDLE, "PROTOCOL_POWER_INVALID")
    needed = required_events(target_mean, development_deviation(p))
    target = count(p["enrolment_target"], "PROTOCOL_POWER_INVALID", 1, MAX_EVENTS)
    require(target * COVERAGE >= needed and count(p["expected_events"], "PROTOCOL_POWER_INVALID") >= target, "PROTOCOL_POWER_INVALID")
    return p


def decide(protocol: dict, p_yes: str, market_p_yes: str | None) -> dict:
    """The frozen decision rule over one verified probability and the decision-time book's Yes price.

    Buy the side the forecast prices at least ``min_edge`` above the book, at its chance minus ``min_edge`` rounded down to
    ``tick``, for the protocol's shares; otherwise REFUSED with the reason. No book price is no decision."""
    rule, size = protocol["decision_rule"], protocol["size"]
    if market_p_yes is None:
        return {"decision": "REFUSED", "reason": "BOOK_PRICE_UNKNOWN", "side": None, "limit_price": None}
    edge, gap, tick = Decimal(rule["min_edge"]), Decimal(p_yes) - Decimal(market_p_yes), Decimal(rule["tick"])
    if gap >= edge:
        side, chance = "YES", Decimal(p_yes)
    elif -gap >= edge:
        side, chance = "NO", 1 - Decimal(p_yes)
    else:
        return {"decision": "REFUSED", "reason": "EDGE_BELOW_RULE", "side": None, "limit_price": None}
    limit = ((chance - edge) / tick).to_integral_value(rounding=ROUND_FLOOR) * tick
    if not Decimal(size["min_price"]) <= limit <= Decimal(size["max_price"]):
        return {"decision": "REFUSED", "reason": "LIMIT_OUTSIDE_PROTOCOL", "side": None, "limit_price": None}
    return {"decision": "TRADE", "reason": None, "side": side, "limit_price": format(limit.normalize(), "f")}


def evaluation_at(protocol: dict) -> datetime:
    window = protocol["window"]
    return when(window["ends_at"]) + timedelta(seconds=window["longest_horizon_seconds"] + window["grace_seconds"])


# ------------------------------------------------------------------ ordered study journal

KINDS = {"FREEZE": "protocol", "ENROL": "as_of discovery_policy_sha256 selection_sha256 captures events refused",
         "FORECAST": "event_group decision reason p_yes market_p_yes cutoff decided_at token_id limit_price method_sha256 producer "
                     "cost_usd",
         "EXECUTION": "event_group economics_receipt_id evidence_origin market capture_receipt_id token_id outcome_label yes_label "
                      "decided_at shares limit_price filled principal fee depth_for_size p_yes cutoff source_receipt_id market_p_yes "
                      "cost_usd method_sha256 cost_model_id",
         "CAPTURE_FAILURE": "reason_code", "CLOSE": "experiment_id membership_sha256", "RELEASE": "experiment_id captures",
         "RESULT": "settlements evaluation evidence_receipt_id"}


def new_state() -> dict:
    return {"protocol": None, "phase": "NEW", "last_at": None, "events": {}, "refused": [], "failures": 0, "frozen_at": None, "closed": None,
            "released": None, "result": None}


def _probability(value: object, code: str) -> Decimal:
    result = number(value, code)
    require(0 < result < 1, code)
    return result


def apply(state: dict, kind: str, body: object, at: str) -> dict:
    """One journal step. The same function admits a new entry and re-reads an old journal."""
    require(type(kind) is str and kind in KINDS, "STUDY_ENTRY_INVALID")
    body = _fields(body, KINDS[kind], "STUDY_ENTRY_INVALID")
    moment, p = when(at), state["protocol"]
    require(state["last_at"] is None or moment >= when(state["last_at"]), "STUDY_CLOCK_REVERSED")
    allowed = {"FREEZE": ("NEW",), "ENROL": ("OPEN",), "FORECAST": ("OPEN",), "CAPTURE_FAILURE": ("OPEN",), "CLOSE": ("OPEN",),
               "EXECUTION": ("OPEN", "CLOSED"), "RELEASE": ("CLOSED",), "RESULT": ("RELEASED",)}
    require(state["phase"] in allowed[kind], "STUDY_ORDER_INVALID")
    state = dict(state, last_at=at, events=dict(state["events"]))
    if kind == "FREEZE":
        validate_protocol(body["protocol"])
        require(moment < when(body["protocol"]["window"]["starts_at"]), "STUDY_NOT_PROSPECTIVE")
        return dict(state, protocol=body["protocol"], phase="OPEN", frozen_at=at)
    if kind == "ENROL":
        window = p["window"]
        require(when(window["starts_at"]) <= moment < when(window["ends_at"]), "STUDY_WINDOW_CLOSED")
        require(state["failures"] < p["max_capture_failures"], "STUDY_STOPPED_CAPTURE_FAILURES")
        require(body["discovery_policy_sha256"] == p["discovery_policy_sha256"] and when(body["as_of"]) <= moment, "STUDY_POLICY_MISMATCH")
        captures, refused, universe = body["captures"], body["refused"], set(p["discovery_policy"]["universe"])
        require(type(body["events"]) is list and type(refused) is list and type(captures) is list and len(captures) > 0
                and all(type(c) is str for c in captures) and captures == sorted(set(captures)), "STUDY_ENTRY_INVALID")
        for item in refused:
            item = _fields(item, "capture_receipt_id market_id reason", "STUDY_ENTRY_INVALID")
            _match(_NAME_RE, item["reason"], "STUDY_ENTRY_INVALID")
            require(item["market_id"] in universe, "STUDY_CAPTURE_OUTSIDE_POLICY")
        disposed = sorted([e["capture_receipt_id"] for e in body["events"] if type(e) is dict] + [r["capture_receipt_id"] for r in refused])
        require(disposed == captures, "STUDY_SELECTION_INCOMPLETE")  # every captured market enrolled or refused, once
        require(body["selection_sha256"] == digest({k: body[k] for k in ("captures", "events", "refused")}), "STUDY_SELECTION_MISMATCH")
        used = {e["event_group"] for e in p["development"]} | set(state["events"])
        markets = {e["market_id"] for e in p["development"]} | {e["market"]["market_id"] for e in state["events"].values()}
        prior = sorted([e["market"]["market_id"] for e in state["events"].values()] + [r["market_id"] for r in state["refused"]], key=int)
        state["refused"] = state["refused"] + refused
        for event in body["events"]:
            event = _fields(event, "event_group market yes_token_id horizon_ends_at question_sha256 rule_sha256 rule_text_sha256 "
                                   "capture_receipt_id", "STUDY_ENTRY_INVALID")
            _match(_NAME_RE, event["event_group"], "STUDY_ENTRY_INVALID")
            for key in ("question_sha256", "rule_sha256", "rule_text_sha256"):
                _match(_SHA_RE, event[key], "STUDY_ENTRY_INVALID")
            market = validate_market(event["market"], "STUDY_ENTRY_INVALID")
            require(market["market_id"] in universe, "STUDY_CAPTURE_OUTSIDE_POLICY")
            require(event["event_group"] not in used and market["market_id"] not in markets, "STUDY_EVENT_REPEATED")
            require(event["yes_token_id"] in market["token_ids"], "STUDY_ENTRY_INVALID")
            longest = moment + timedelta(seconds=window["longest_horizon_seconds"])
            require(moment < when(event["horizon_ends_at"]) <= longest, "STUDY_HORIZON_INVALID")
            used.add(event["event_group"])
            markets.add(market["market_id"])
            state["events"][event["event_group"]] = {**event, "enrolled_at": at, "forecast": None, "execution": None}
        # the frozen order holds across the whole journal: each batch disposes of the next undisposed markets, each once
        order, batch = p["discovery_policy"]["universe"], sorted([e["market"]["market_id"] for e in body["events"]]
                                                                + [r["market_id"] for r in refused], key=int)
        require(batch == order[len(prior):len(prior) + len(batch)], "STUDY_SELECTION_OUT_OF_ORDER")  # so `prior` is always a prefix
        require(len(state["events"]) <= p["enrolment_target"], "STUDY_TARGET_EXCEEDED")
        return state
    if kind in ("FORECAST", "EXECUTION"):
        event = state["events"].get(body["event_group"]) if type(body["event_group"]) is str else None
        require(event is not None, "STUDY_EVENT_NOT_ENROLLED")
        if body["cost_usd"] is not None:
            number(body["cost_usd"], "STUDY_ENTRY_INVALID")
        entry = {k: v for k, v in body.items() if k != "event_group"}
        check = _forecast if kind == "FORECAST" else _execution
        check(p, event, entry, moment)
        state["events"][body["event_group"]] = dict(event, **{kind.lower(): dict(entry, at=at)})
        return state
    if kind == "CAPTURE_FAILURE":
        _match(_NAME_RE, body["reason_code"], "STUDY_ENTRY_INVALID")
        return dict(state, failures=state["failures"] + 1)
    if kind == "CLOSE":
        done = len(state["events"]) == p["enrolment_target"] or state["failures"] >= p["max_capture_failures"]
        require(done or moment >= when(p["window"]["ends_at"]), "STUDY_WINDOW_OPEN")
        require(len(state["events"]) > 0, "STUDY_EMPTY")
        require(body["membership_sha256"] == membership_sha256(state), "STUDY_MEMBERSHIP_MISMATCH")
        return dict(state, phase="CLOSED", closed=dict(body, at=at))
    if kind == "RELEASE":
        require(moment >= evaluation_at(p), "STUDY_EVALUATION_NOT_DUE")
        require(body["experiment_id"] == state["closed"]["experiment_id"], "STUDY_EXPERIMENT_MISMATCH")
        require(type(body["captures"]) is list and all(type(c) is str for c in body["captures"])
                and body["captures"] == sorted(set(body["captures"])), "STUDY_ENTRY_INVALID")
        return dict(state, phase="RELEASED", released=dict(body, at=at))
    require(type(body["settlements"]) is dict and set(body["settlements"]) == set(state["events"]), "STUDY_SETTLEMENT_INCOMPLETE")
    for group, outcome in body["settlements"].items():
        _settlement(state, state["events"][group], outcome)
    require(body["evaluation"] == evaluate(p, study_events(state, body["settlements"]), state["failures"]), "STUDY_RESULT_MISMATCH")
    return dict(state, phase="COMPLETE", result=dict(body, at=at))


def _forecast(p: dict, event: dict, body: dict, moment: datetime) -> None:
    code = "STUDY_FORECAST_INVALID"
    require(event["forecast"] is None, "STUDY_FORECAST_REPEATED")
    if hunter_rule(p) and type(body["producer"]) is dict and body["producer"].get("kind") == "HUNTER":
        decided = exact_utc_ns(body["decided_at"])
        cutoff = exact_utc_ns(body["cutoff"])
        require(body["decided_at"] == exact_utc_stamp(decided) and body["cutoff"] == exact_utc_stamp(cutoff),
                "STUDY_PRODUCER_LINK_INVALID")
        committed = exact_utc_ns(moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
        require(exact_utc_ns(event["enrolled_at"]) <= decided and cutoff <= decided, "STUDY_CUTOFF_INVALID")
        require(decided <= committed <= decided + p["cadence_seconds"] * NS_PER_SECOND
                and committed < exact_utc_ns(event["horizon_ends_at"]), "STUDY_COMMITMENT_LATE")
    else:
        decided = when(body["decided_at"])
        require(when(event["enrolled_at"]) <= decided and when(body["cutoff"]) <= decided, "STUDY_CUTOFF_INVALID")
        require(decided <= moment <= decided + timedelta(seconds=p["cadence_seconds"]), "STUDY_COMMITMENT_LATE")
        require(moment < when(event["horizon_ends_at"]), "STUDY_COMMITMENT_LATE")
    require(body["method_sha256"] == p["method"]["method_sha256"], "STUDY_METHOD_MISMATCH")
    _producer(p, event, body)
    for key in ("p_yes", "market_p_yes"):
        if body[key] is not None:
            _probability(body[key], code)
    if body["producer"]["kind"] == "RESEARCH":  # derived from the verified probability and the book, never chosen by a caller
        require(body["p_yes"] is not None, code)
        rule = decide(p, body["p_yes"], body["market_p_yes"])
        side = None if body["token_id"] is None else "YES" if body["token_id"] == event["yes_token_id"] else "NO"
        require((body["decision"], body["reason"], side) == (rule["decision"], rule["reason"], rule["side"])
                and (body["limit_price"] is None) == (rule["limit_price"] is None)
                and (rule["limit_price"] is None or number(body["limit_price"], code) == Decimal(rule["limit_price"])),
                "STUDY_DECISION_RULE_MISMATCH")
    if body["decision"] == "TRADE":
        require(body["reason"] is None and body["p_yes"] is not None and body["token_id"] in event["market"]["token_ids"], code)
        limit, size = number(body["limit_price"], code), p["size"]
        require(Decimal(size["min_price"]) <= limit <= Decimal(size["max_price"]), "STUDY_PRICE_OUTSIDE_PROTOCOL")
    else:
        require(body["decision"] == "REFUSED" and type(body["reason"]) is str and _NAME_RE.fullmatch(body["reason"]) is not None
                and body["token_id"] is None and body["limit_price"] is None, code)


PRODUCERS = {"DECLARED": "kind source_receipt_id",
             "RESEARCH": "kind receipt_id economics_receipt_id source_receipt_id acceptance evidence_origin pipeline_sha256 question_sha256 "
                         "rule_sha256 terms_sha256 decision_rule_sha256",
             "HUNTER": "kind receipt_id source_receipt_id economics_receipt_id capture_receipt_id evidence_origin pipeline_sha256 "
                       "decision_rule_sha256 study_rule_sha256 question_sha256 rule_sha256 terms_sha256 intended_shares fee_bound"}
NULLABLE = {"economics_receipt_id", "intended_shares", "fee_bound"}  # HUNTER: present only for a TRADE
INDEPENDENT = "INDEPENDENTLY_ACCEPTED_AS_RECORDED"


def hunter_rule(protocol: dict) -> bool:
    return protocol["decision_rule"]["schema_id"] == RULE_V2


def _producer(p: dict, event: dict, body: dict) -> None:
    """Who made this decision. RESEARCH is a cold-verified research receipt; DECLARED is a typed file and never qualifies."""
    found = body["producer"]
    require(type(found) is dict and found.get("kind") in PRODUCERS, "STUDY_PRODUCER_UNSUPPORTED")
    found = _fields(found, PRODUCERS[found["kind"]], "STUDY_PRODUCER_INVALID")
    hunter = found["kind"] == "HUNTER"
    for key in set(found) - {"kind"}:
        require((hunter and key in NULLABLE and found[key] is None) or (type(found[key]) is str and 0 < len(found[key]) <= 200),
                "STUDY_PRODUCER_INVALID")
    require(found["kind"] == "DECLARED" or hunter == hunter_rule(p), "STUDY_PRODUCER_RULE_MISMATCH")
    if hunter:
        rule = p["decision_rule"]
        require(found["source_receipt_id"] == found["receipt_id"], "STUDY_PRODUCER_LINK_INVALID")
        require(found["evidence_origin"] == p["evidence_origin"], "MIXED_EVIDENCE_ORIGIN")
        require(found["pipeline_sha256"] == rule["execution_pipeline_sha256"] == p["pipeline_sha256"], "STUDY_PIPELINE_MISMATCH")
        require(found["decision_rule_sha256"] == rule["execution_decision_rule_sha256"]
                and found["study_rule_sha256"] == p["decision_rule_sha256"], "STUDY_DECISION_RULE_MISMATCH")
        require(found["question_sha256"] == event["question_sha256"], "STUDY_PRODUCER_MARKET_MISMATCH")
        require(found["rule_sha256"] == event["rule_text_sha256"] and found["terms_sha256"] == event["rule_sha256"], "STUDY_RULE_MISMATCH")
        trade = body["decision"] == "TRADE"
        require(all((found[k] is not None) == trade for k in NULLABLE), "STUDY_PRODUCER_LINK_INVALID")
        if trade:
            require(number(found["intended_shares"], "STUDY_PRODUCER_INVALID") > 0, "STUDY_PRODUCER_INVALID")
            number(found["fee_bound"], "STUDY_PRODUCER_INVALID")
    if found["kind"] == "RESEARCH":
        require(found["evidence_origin"] == p["evidence_origin"], "MIXED_EVIDENCE_ORIGIN")
        require(found["pipeline_sha256"] == p["pipeline_sha256"], "STUDY_PIPELINE_MISMATCH")
        require(found["question_sha256"] == event["question_sha256"], "STUDY_PRODUCER_MARKET_MISMATCH")
        # the specialist's grounded rule and the B3 decision-time page state the enrolled resolution terms
        require(found["rule_sha256"] == event["rule_text_sha256"] and found["terms_sha256"] == event["rule_sha256"], "STUDY_RULE_MISMATCH")
        require(found["decision_rule_sha256"] == p["decision_rule_sha256"], "STUDY_DECISION_RULE_MISMATCH")


def _execution(p: dict, event: dict, body: dict, moment: datetime) -> None:
    code, forecast = "STUDY_EXECUTION_INVALID", event["forecast"]
    require(forecast is not None and forecast["decision"] == "TRADE", "STUDY_EXECUTION_WITHOUT_DECISION")
    require(event["execution"] is None, "STUDY_EXECUTION_REPEATED")
    require(body["evidence_origin"] == p["evidence_origin"], "MIXED_EVIDENCE_ORIGIN")
    require(body["market"] == event["market"] and all(body[k] == forecast[k] for k in (
        "token_id", "limit_price", "decided_at", "p_yes", "cutoff", "market_p_yes", "cost_usd", "method_sha256")), "STUDY_EXECUTION_MISMATCH")
    producer = forecast["producer"]  # the very receipt the producer priced, not one with equal numbers
    require(body["source_receipt_id"] == producer["source_receipt_id"]
            and (producer["kind"] not in ("RESEARCH", "HUNTER") or body["economics_receipt_id"] == producer["economics_receipt_id"]),
            "STUDY_EXECUTION_NOT_THE_PRODUCERS")
    require((body["token_id"] == event["yes_token_id"]) == (body["outcome_label"] == body["yes_label"]), "STUDY_ORIENTATION_MISMATCH")
    require(body["cost_model_id"] == p["cost_model_id"], "STUDY_COST_MODEL_MISMATCH")
    limit = Decimal(forecast["limit_price"])
    if hunter_rule(p):  # rule v2: the producer's own fractional quantity, filled all or none
        shares = number(producer["intended_shares"], code)
        require(body["shares"] == producer["intended_shares"], "STUDY_SIZE_CHANGED")
    else:
        shares = p["size"]["shares"]
        require(body["shares"] == str(shares), "STUDY_SIZE_CHANGED")
    filled, principal = (number(body[k], code) for k in ("filled", "principal"))
    require(filled <= shares and principal <= filled * limit and (filled > 0) == (principal > 0), code)
    if body["fee"] is not None:
        number(body["fee"], code)
    if hunter_rule(p):
        require(filled in (0, shares), "FOK_NOT_FILLED")  # a partial B3 fill is recorded as no fill before it reaches here
        require(body["fee"] == "0" if filled == 0 else body["fee"] is None or Decimal(body["fee"]) >= Decimal(producer["fee_bound"]), code)
    require(type(body["depth_for_size"]) is bool and type(body["economics_receipt_id"]) is str, code)


def membership_sha256(state: dict) -> str:
    """Exactly which event groups and markets the holdout contains."""
    return digest(sorted([g, e["market"]["market_id"], e["enrolled_at"]] for g, e in state["events"].items()))


def _settlement(state: dict, event: dict, outcome: object) -> None:
    """One recorded outcome: a label needs its raw occurrences and captures, and must have arrived by the due time."""
    code, due = "STUDY_SETTLEMENT_INVALID", evaluation_at(state["protocol"])
    outcome = _fields(outcome, "status reason winning_token_id resolved_at received_at raw_occurrence_ids captures", code)
    ids, captures = outcome["raw_occurrence_ids"], outcome["captures"]
    require(type(ids) is list and type(captures) is list and all(type(c) is str for c in captures)
            and set(captures) <= set(state["released"]["captures"]), code)
    if outcome["status"] == "SETTLED":
        require(outcome["reason"] is None and len(ids) > 0 and len(captures) > 0 and outcome["winning_token_id"] in event["market"]["token_ids"]
                and when(outcome["resolved_at"]) <= when(outcome["received_at"]) <= due, code)
    else:
        require(outcome["status"] == "UNRESOLVED" and type(outcome["reason"]) is str and outcome["winning_token_id"] is None, code)


def study_events(state: dict, settlements: dict) -> list[dict]:
    """One evaluation row for every enrolled event, traded or not."""
    rows, due = [], evaluation_at(state["protocol"])
    for group, event in sorted(state["events"].items()):
        forecast, execution, outcome = event["forecast"], event["execution"], settlements[group]
        # a label resolved or received after the due time, or without raw evidence, stays unresolved
        settled = outcome["status"] == "SETTLED" and bool(outcome["raw_occurrence_ids"]) \
            and when(outcome["resolved_at"]) <= due and when(outcome["received_at"]) <= due
        if settled and forecast is not None:
            require(outcome["winning_token_id"] in event["market"]["token_ids"]
                    and when(outcome["resolved_at"]) > when(forecast["at"]), "STUDY_SETTLEMENT_INVALID")
        traded = forecast is not None and forecast["decision"] == "TRADE"
        rows.append({
            "event_group": group, "decision": "MISSING" if forecast is None else forecast["decision"],
            "p_yes": forecast and forecast["p_yes"], "market_p_yes": forecast and forecast["market_p_yes"],
            "yes": int(outcome["winning_token_id"] == event["yes_token_id"]) if settled else None,
            "payout_per_share": int(outcome["winning_token_id"] == forecast["token_id"]) if settled and traded else None,
            "cost_usd": forecast and forecast["cost_usd"],
            **{k: execution and execution[k] for k in ("filled", "principal", "fee", "depth_for_size")}})
    return rows


# ------------------------------------------------------------------ the one evaluation


def event_return(row: dict, shares: int, adverse: Decimal, cost: Decimal) -> Decimal:
    """R_i. Spread and depth are already inside the executable principal, so they are never subtracted again."""
    if row["decision"] != "TRADE" or Decimal(row["filled"]) == 0:
        return -cost / shares  # a refusal or no-fill is never free
    filled = Decimal(row["filled"])
    payout = filled * (row["payout_per_share"] or 0)  # a fill that is still unresolved pays nothing
    return (payout - Decimal(row["principal"]) - Decimal(row["fee"]) - adverse * filled - cost) / shares


def _statistic(returns: list[Decimal]) -> Decimal | None:
    if len(returns) < 2:
        return None
    mean, deviation = _moments(returns)
    if deviation == 0:
        return None
    # rounded down once, so the recorded number and the compared number are the same
    return (mean - Z_95 * deviation / Decimal(len(returns)).sqrt()).quantize(Decimal("1e-12"), rounding=ROUND_FLOOR)


def _quality(rows: list[dict]) -> dict:
    """Model against market on the same events, scored by the native scorer and kept apart from trading return."""
    scores = {k: [FE.score_one(Decimal(r[k]), r["yes"]) for r in rows] for k in ("p_yes", "market_p_yes")}
    bins = [{"bin": i, "n": 0, "mean_p": Decimal(0), "yes": 0} for i in range(10)]
    for row in rows:
        target = bins[min(9, int(Decimal(row["p_yes"]) * 10))]
        target.update(n=target["n"] + 1, mean_p=target["mean_p"] + Decimal(row["p_yes"]), yes=target["yes"] + row["yes"])
    for item in bins:
        item["mean_p"] = text(item["mean_p"] / item["n"]) if item["n"] else None
    out = {"scored": len(rows), "calibration_bins": bins, "paired_brier_difference": None}
    for name, key in (("model", "p_yes"), ("market", "market_p_yes")):
        out[name] = {k: text(sum((s[k] for s in scores[key]), Decimal(0)) / len(rows)) if rows else None for k in ("brier", "log_loss")}
    if len(rows) >= 2:
        mean, deviation = _moments([m["brier"] - b["brier"] for m, b in zip(scores["p_yes"], scores["market_p_yes"])])
        margin = Z_TWO_SIDED * deviation / Decimal(len(rows)).sqrt()
        out["paired_brier_difference"] = {"mean": text(mean), "low": text(mean - margin), "high": text(mean + margin)}
    return out


def text(value: Decimal | None) -> str | None:
    return None if value is None else format(value.quantize(Decimal("1e-12")), "f")


def evaluate(protocol: dict, rows: list[dict], failures: int = 0) -> dict:
    """Every enrolled event once, both adverse cases, all blockers. PASS here is a measurement, never an acceptance."""
    shares, total = protocol["size"]["shares"], len(rows)
    whole = (lambda f: f > 0) if hunter_rule(protocol) else (lambda f: f == shares)  # rule v2 fills its own quantity or nothing
    require(total > 0 and len({r["event_group"] for r in rows}) == total, "STUDY_EVENT_REPEATED")
    traded = [r for r in rows if r["decision"] == "TRADE"]
    scored = [r for r in rows if None not in (r["p_yes"], r["market_p_yes"], r["yes"])]
    needed = required_events(Decimal(protocol["target_mean"]), development_deviation(protocol))
    unclear, negative = [], []
    with localcontext() as ctx:
        ctx.prec = 50
        known = protocol["fixed_study_cost_usd"] is not None and all(r["cost_usd"] is not None for r in rows)
        executed = all(None not in (r["filled"], r["principal"], r["fee"]) for r in traded)
        for flag, code in ((not known, "COST_UNKNOWN"), (not executed, "FILL_OR_FEE_UNKNOWN"),
                           (any(r["decision"] == "MISSING" for r in rows), "DECISION_MISSING"),
                           (failures >= protocol["max_capture_failures"], "CAPTURE_FAILURES"),
                           (len(scored) < needed, "SCORED_EVENTS_BELOW_REQUIRED"),
                           (len(scored) < COVERAGE * total, "SCORED_COVERAGE_BELOW_90_PERCENT")):
            if flag:
                unclear.append(code)
        cases, smallest = {str(a): None for a in ADVERSE}, None
        statistic, money = None, None
        if known and executed:
            fixed = Decimal(protocol["fixed_study_cost_usd"]) / total
            costs = [Decimal(r["cost_usd"]) + fixed for r in rows]
            returns = {a: [event_return(r, shares, a, c) for r, c in zip(rows, costs)] for a in ADVERSE}
            cases = {str(a): _statistic(v) for a, v in returns.items()}
            if None in cases.values():
                unclear.append("ZERO_VARIANCE")
            else:
                statistic = min(cases.values())
                if statistic < HURDLE:
                    negative.append("STATISTIC_BELOW_HURDLE")
                elif not hunter_rule(protocol):  # rule v2 measures over a reference size, never a passing order size
                    smallest = _smallest_size(returns, costs, shares)
            filled = sum((Decimal(r["filled"]) for r in traded), Decimal(0))
            principal = sum((Decimal(r["principal"]) for r in traded), Decimal(0))
            net = sum(returns[ADVERSE[0]], Decimal(0)) * shares
            money = {"total_net_usdc": text(net), "net_per_filled_share": text(net / filled) if filled else None,
                     "fill_rate": (text(Decimal(sum(whole(Decimal(r["filled"])) for r in traded)) / len(traded)) if hunter_rule(protocol)
                                   else text(filled / (shares * len(traded)))) if traded else None,
                     "return_on_principal": text(net / principal) if principal else None}
        quality = _quality(scored)
        if scored and Decimal(quality["model"]["brier"]) > Decimal(quality["market"]["brier"]):
            negative.append("MODEL_BRIER_WORSE_THAN_MARKET")
        if not traded or sum(r["depth_for_size"] is True for r in traded) < COVERAGE * len(traded):
            negative.append("DEPTH_FOR_SIZE_BELOW_90_PERCENT")
        counts = {"enrolled": total, "forecast": sum(r["p_yes"] is not None for r in rows), "traded": len(traded),
                  "refused": sum(r["decision"] == "REFUSED" for r in rows), "missing": sum(r["decision"] == "MISSING" for r in rows),
                  "unresolved": sum(r["yes"] is None for r in rows), "scored": len(scored), "required": needed}
        for name, test in (("unfilled", lambda f: f == 0), ("partly_filled", lambda f: 0 < f and not whole(f)), ("filled", whole)):
            counts[name] = sum(r["filled"] is not None and test(Decimal(r["filled"])) for r in traded)
        counts["fill_unknown"] = sum(r["filled"] is None for r in traded)
        status = "INCONCLUSIVE" if unclear else "NOT_QUALIFIED" if negative else "PASS"
        return {"measure": MEASURE, "status": status, "blockers": unclear + negative, "shares": str(shares), "counts": counts,
                "statistic": text(statistic), "statistic_by_adverse": {k: text(v) for k, v in cases.items()}, "hurdle": str(HURDLE),
                "smallest_passing_shares": None if smallest is None else str(smallest), "reported_only": money, "quality": quality,
                "profitability_claim": False, "self_accepted": False}


def _smallest_size(returns: dict, costs: list[Decimal], shares: int) -> int:
    """Smallest whole size at which the statistic still passes with each event's unchanged cost spread over it.

    The statistic is concave in 1/size, so the passing sizes below the studied one are one unbroken range."""
    def passes(size: int) -> bool:
        shift = Decimal(1) / size - Decimal(1) / shares
        found = [_statistic([r - c * shift for r, c in zip(values, costs)]) for values in returns.values()]
        return None not in found and min(found) >= HURDLE
    low, high = 1, shares
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if passes(middle) else (middle + 1, high)
    return high


def qualification(state: dict) -> list[str]:
    """What keeps a measured PASS from being evidence for an edge, however good its numbers are."""
    producers = [e["forecast"]["producer"] for e in state["events"].values() if e["forecast"] is not None]
    blockers = ["CONTROLLED_FIXTURE_ORIGIN"] * (state["protocol"]["evidence_origin"] != CAPTURED)
    if any(x["kind"] not in ("RESEARCH", "HUNTER") for x in producers):
        blockers.append("FORECAST_PRODUCER_DECLARED")
    if any(x["kind"] == "RESEARCH" and x["acceptance"] != INDEPENDENT for x in producers):
        blockers.append("FORECAST_NOT_INDEPENDENTLY_ACCEPTED")
    if enrolment(state)["undisposed"]:
        blockers.append("SELECTION_UNIVERSE_NOT_DISPOSED")
    return blockers


def enrolment(state: dict) -> dict:
    """The full denominator of the selection: every captured market, enrolled or refused with its reason. The journal keeps
    the disposed markets a prefix of the ordered universe, so after a full target the rest is exactly the unvisited suffix."""
    reasons, p = sorted({r["reason"] for r in state["refused"]}), state["protocol"]
    rest = len(set(p["discovery_policy"]["universe"]) - {e["market"]["market_id"] for e in state["events"].values()}
               - {r["market_id"] for r in state["refused"]})
    full = len(state["events"]) >= p["enrolment_target"]  # the rest was never reached; otherwise nobody disposed of it
    return {"universe": len(p["discovery_policy"]["universe"]), "observed": len(state["events"]) + len(state["refused"]),
            "enrolled": len(state["events"]), "refused": {r: sum(x["reason"] == r for x in state["refused"]) for r in reasons},
            "not_reached": rest if full else 0, "undisposed": 0 if full else rest}


def proposal(protocol: dict, evaluation: dict, study_receipt_sha256: str, blockers: list) -> dict | None:
    """What a separately certified change could later review. It is always PENDING and no code reads it as authority."""
    if evaluation["status"] != "PASS" or blockers:
        return None
    return {"status": "PENDING", "independent_review_required": True, "evidence_ceiling": CEILING[protocol["evidence_origin"]],
            "method_id": protocol["method"]["method_id"], "method_sha256": protocol["method"]["method_sha256"],
            "corpus_proof_sha256": study_receipt_sha256, "acceptance_sha256": None,
            "decision_rule_sha256": protocol["decision_rule_sha256"], "pipeline_sha256": protocol["pipeline_sha256"],
            "min_price": protocol["size"]["min_price"], "max_price": protocol["size"]["max_price"],
            "min_shares": evaluation["smallest_passing_shares"], "max_shares": evaluation["shares"], "valid_until_ns": None}
