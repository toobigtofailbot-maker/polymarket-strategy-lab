"""S10-CAP-BOT-IMPROVEMENT-01 read-only agent improvement / recovery projection loader (W11).

Standard library only. It reads exactly one operator-configured file whose exact SHA-256 the operator configured
separately, on every request: bounded lstat-safe read (no link, reparse point, hardlink or oversize), digest
comparison, strict JSON (duplicate keys and non-finite constants refused), exact canonical bytes, then a closed
schema with internal consistency (denominators, overlays, lineage and the projection id recomputed). Any failure is
one closed ``SOURCE_UNAVAILABLE``. It never imports a native runner or verifier, never touches sockets or the
process-global network guard, never writes, and never accepts a browser-supplied path or digest.

The projection is a recorded offline verified export: not a fresh host, provider or account check, not live
currentness and not author authentication (the pin binds bytes, not who made them). It carries no economic,
execution, provider, Alpha or approval authority.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any

MAX_PROJECTION_BYTES = 1 << 20
SCHEMA_ID = "a9-operations-projection-v1"
WP_ID = "S10-CAP-BOT-IMPROVEMENT-01"
VERSION = "a9-bot-improvement-v1"
PREFIX = "a9projection:sha256:"
LABEL = "RECORDED_OFFLINE_VERIFIED_PROJECTION_NOT_A_FRESH_HOST_PROVIDER_OR_ACCOUNT_CHECK_NOT_AUTHOR_AUTHENTICATION"
ROLES = ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9")
ROLE_NAMES = {"A1": "A1_SCOUT", "A2": "A2_RESEARCH", "A3": "A3_FORECASTER", "A4": "A4_FALSIFIER",
              "A5": "A5_RELATIONS", "A6": "A6_WALLET", "A7": "A7_EXECUTION_ECONOMICS", "A8": "A8_LEARNING",
              "A9": "A9_IMPROVEMENT"}
STATES = ("CONSUMED", "REFUSED", "FAILED", "QUARANTINED", "SKIPPED", "UNKNOWN")
OVERLAYS = {"NONE": None, "A8_SUCCESSOR_B5A": "A8", "A9_SUCCESSOR_W10": "A9"}
LANES = ("RECURRING_FAILURES", "INTEGRATION_GAPS", "QUALITY_REGRESSION", "EFFICIENCY", "PINNED_UPSTREAM",
         "ARCHITECTURE_DEBT")
LANE_OUTCOMES = ("CANDIDATE", "NO_CHANGE", "REQUEST_FOR_EVIDENCE", "REFUSAL")
CANDIDATE_KINDS = ("OPEN_DEFECT_FIX", "UNPINNED_REGRESSION_GUARD", "DIFF_HYGIENE_DEFECT")
NEXT_ACTION = {"SEALED_VERIFIED": "NONE_SEALED", "SEALED_TAMPERED": "DISTINCT_NEXT_CYCLE_ONLY",
               "WRITER_MAY_BE_ACTIVE": "NONE_REFUSE_WHILE_WRITER_MAY_BE_ACTIVE",
               "UNLOCKED_INCOMPLETE": "NATIVE_RESUME", "UNLOCKED_INTERRUPTED": "NATIVE_RESUME",
               "QUARANTINED": "DISTINCT_NEXT_CYCLE_ONLY", "TORN_UNCERTAIN": "DISTINCT_NEXT_CYCLE_ONLY",
               "LAYOUT_UNKNOWN": "NONE_REFUSE_UNKNOWN_LAYOUT"}
FIXED = {
    "schema_id": SCHEMA_ID, "wp_id": WP_ID, "version": VERSION,
    "verification_basis": "OFFLINE_NATIVE_COLD_VERIFY_BEFORE_EXPORT",
    "currentness": "RECORDED_OFFLINE_NOT_A_FRESH_HOST_PROVIDER_OR_ACCOUNT_CHECK",
    "authorship": "NOT_AUTHENTICATED_PIN_BINDS_BYTES_ONLY",
    "economics": {"status": "UNKNOWN_NOT_EVALUATED", "authority": "NONE"},
    "evidence_classes": {"synthetic": "B5A_LATER_OUTCOME_SANITIZED_SYNTHETIC",
                         "prior_scripted": "W01_OFFLINE_SCRIPTED_HARNESS_RECORDED",
                         "current_actual": "OFFLINE_NATIVE_VERIFIERS_THIS_EXPORT",
                         "engineered_vs_operational": "ENGINEERED_OFFLINE_NOT_OPERATIONAL"},
    "authority": {"read_only": True, "economic": "NONE", "execution": "NONE", "provider": "NONE", "alpha": "NONE",
                  "approval": "NONE"},
}
TOP_KEYS = set(FIXED) | {"release_head_sha", "evidence_as_of", "lineage", "cases", "roles", "proposal", "recovery",
                         "projection_id"}
CASE_KEYS = {"b4_receipt_id", "campaign_id", "slot", "case_id", "source_kind", "route", "verify_status",
             "verify_reason", "roles", "denominator"}
ROLE_KEYS = {"role", "requested", "state", "reason", "native_status", "attempted", "api_calls", "cost_status",
             "latency_status", "overlay"}
SUMMARY_KEYS = {"name", "slots", "requested", "usage_observed", "usage_unknown", "latency_unknown"} | {
    s.lower() for s in STATES}
PROPOSAL_KEYS = {"a9_receipt_id", "proposal_id", "proposal_kind", "candidate_kind", "candidate_lane", "lane_outcomes",
                 "findings", "status", "intake_id", "intake_status"}
RECOVERY_KEYS = {"inspection_id", "kind", "classification", "allowed_next", "lock_present"}
OPERATIONS_KEYS = {"schema_id", "generated_at", "mode", "evidence_origin", "evidence_ceiling", "receipts", "cost_per_event_usd", "blockers",
                   "kill_state", "live_orders", "capital_usd"}
ECONOMIC_KEYS = {"schema_id", "review_sha256", "mission", "stage", "evidence_class", "as_of", "last_outcome_at", "windows", "owner_records",
                 "owner_decisions_required", "incumbent", "challenger", "rejections", "attempts", "recommendation", "codes", "advice_only"}
WINDOW_KEYS = {"days", "decision", "reasons", "currency", "net", "costs", "independent_events"}
MISSION_SHA256 = "0237478ed091dbe1b7d2992f91011c425285164b130683e13a235463424abd6f"  # the text has one owner, economic_review.py
# What each evidence class can say. Study evidence has no measured result; an estimate account is labelled and never real.
STUDY_DECISIONS = ("NOT_YET_MEASURABLE", "REVIEW")
STUDY_RECOMMENDATIONS = ("CONTINUE_RESEARCH", "REVIEW", "STOP")
DECISIONS = ("STOP", "PAUSE", "REVIEW", "OWNER_DECISION_REQUIRED", "INSUFFICIENT_COVERAGE", "CONTINUE_RESEARCH", "REVIEW_CANDIDATE")
ESTIMATE_CLASSES = ("CONTROLLED_FIXTURE", "PAPER", "REPLAY")
CEILINGS = {"CONTROLLED_FIXTURE": "TECHNICAL_ONLY", "RECORDED_CAPTURE": "CONSISTENT_AS_RECORDED"}
RECEIPT_KINDS = {"IMPROVEMENT": "s10-improvement-receipt-v1", "LEARNING": "s10-learning-cohort-receipt-v1", "STUDY": "study",
                 "PAPER": "s10-paper-cycle-receipt-v1"}
# One spelling, so text order is time order. The loader reads no clock: the page shows the recorded time, not an age.
MOMENT_RE = re.compile(r"20[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z")

_HEX = "[0-9a-f]{64}"
ID = {name: re.compile(re.escape(prefix) + _HEX) for name, prefix in (
    ("b4", "b4receipt:sha256:"), ("campaign", "b4campaign:sha256:"), ("case", "b4case:sha256:"),
    ("b5a", "b5areceipt:sha256:"), ("a9", "a9receipt:sha256:"), ("proposal", "a9proposal:sha256:"),
    ("nonproposal", "a9nonproposal:sha256:"), ("intake", "a9intake:sha256:"), ("inspection", "a9inspection:sha256:"),
    ("projection", PREFIX))}
CODE_RE = re.compile(r"[A-Z][A-Z0-9_:]{0,95}")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
SLOT_RE = re.compile(r"case-[0-9]{2}")
SHA1_RE = re.compile(r"[0-9a-f]{40}")
UTC_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
SHA256_RE = re.compile(_HEX)
# Belt and braces: the closed fields already exclude free text; any credential-shaped byte run still refuses.
SECRET_RE = re.compile(r"(?i)(-----BEGIN|private[_ -]?key|passphrase|password|bearer\s|api[_-]?key|"
                       r"\bsk-[a-z0-9]|\bghp_|\bgho_|\bxox[abps]-|\bAKIA[0-9A-Z]{8})")


class AgentOpsUnavailable(Exception):
    """Closed, payload-free failure (served as SOURCE_UNAVAILABLE)."""

    def __init__(self) -> None:
        super().__init__("SOURCE_UNAVAILABLE")


def _need(condition: bool) -> None:
    if not condition:
        raise AgentOpsUnavailable()


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def projection_id(body: dict) -> str:
    return PREFIX + hashlib.sha256(b"a9:projection\n" + canonical_bytes(body)).hexdigest()


def check_config(path: object, expected_sha256: object) -> None:
    """Startup check: both or neither; an absolute path and a lowercase hex SHA-256."""
    if path is None and expected_sha256 is None:
        return
    if path is None or expected_sha256 is None:
        raise ValueError("AGENT_IMPROVEMENT_CONFIG_PARTIAL")
    if not isinstance(path, Path) or not path.is_absolute():
        raise ValueError("AGENT_IMPROVEMENT_PATH_INVALID")
    if type(expected_sha256) is not str or SHA256_RE.fullmatch(expected_sha256) is None:
        raise ValueError("AGENT_IMPROVEMENT_DIGEST_INVALID")


def _read(path: Path) -> bytes:
    try:
        info = os.lstat(path)
        _need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= MAX_PROJECTION_BYTES
              and not getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        try:
            _need(os.fstat(fd).st_ino == info.st_ino)
            chunks, size = [], 0
            while size <= MAX_PROJECTION_BYTES:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
        finally:
            os.close(fd)
    except OSError:
        raise AgentOpsUnavailable() from None
    raw = b"".join(chunks)
    _need(0 < len(raw) <= MAX_PROJECTION_BYTES)
    return raw


def _strict(raw: bytes) -> Any:
    def pairs(items):
        keys = [k for k, _ in items]
        _need(len(set(keys)) == len(keys))
        return dict(items)

    def constant(_name):
        raise AgentOpsUnavailable()
    try:
        text = raw.decode("utf-8")
        value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise AgentOpsUnavailable() from None
    _need(SECRET_RE.search(text) is None)
    return value


def _keys(value: object, keys: set) -> None:
    _need(type(value) is dict and set(value) == keys)


def _is(value: object, pattern: re.Pattern) -> bool:
    return type(value) is str and pattern.fullmatch(value) is not None


def _opt(value: object, pattern: re.Pattern) -> bool:
    return value is None or _is(value, pattern)


def _enum(value: object, allowed: Any) -> bool:
    return type(value) is str and value in allowed  # type first: an unhashable value is never a membership probe


def _count(value: object) -> bool:
    return type(value) is int and 0 <= value <= 1 << 31


def _role_cell(cell: object, role: str) -> None:
    _keys(cell, ROLE_KEYS)
    _need(cell["role"] == role and type(cell["requested"]) is bool and _enum(cell["state"], STATES)
          and _opt(cell["reason"], CODE_RE) and _opt(cell["native_status"], TOKEN_RE)
          and type(cell["attempted"]) is bool and (cell["api_calls"] is None or _count(cell["api_calls"]))
          and _is(cell["cost_status"], CODE_RE)
          and cell["latency_status"] == "UNKNOWN_NOT_OBSERVED")
    _need(not (cell["state"] == "SKIPPED" and cell["attempted"]))  # a skipped slot never carries an attempt
    overlay = cell["overlay"]
    _keys(overlay, {"kind", "receipt_id", "status"})
    _need(_enum(overlay["kind"], OVERLAYS) and (OVERLAYS[overlay["kind"]] in (None, role)))
    if overlay["kind"] == "NONE":
        _need(overlay["receipt_id"] is None and overlay["status"] is None)
    else:
        _need(cell["state"] == "SKIPPED" and _is(overlay["status"], CODE_RE))
        _need(_is(overlay["receipt_id"], ID["b5a" if role == "A8" else "a9"]))


def _case(case: object, b4_ids: list) -> None:
    _keys(case, CASE_KEYS)
    _need(_enum(case["b4_receipt_id"], b4_ids) and _is(case["campaign_id"], ID["campaign"])
          and _is(case["slot"], SLOT_RE) and _is(case["case_id"], ID["case"])
          and _enum(case["source_kind"], ("B2", "B3")) and _is(case["route"], CODE_RE)
          and _is(case["verify_status"], CODE_RE)
          and _opt(case["verify_reason"], CODE_RE))
    roles = case["roles"]
    _need(type(roles) is list and len(roles) == len(ROLES))
    for cell, role in zip(roles, ROLES):
        _role_cell(cell, role)
    states = [c["state"] for c in roles]
    expected = {"slots": len(roles), "requested": sum(c["requested"] for c in roles),
                **{s.lower(): states.count(s) for s in STATES}}
    _need(type(case["denominator"]) is dict and canonical_bytes(case["denominator"]) == canonical_bytes(expected))


def _summaries(cases: list) -> dict:
    out = {}
    for role in ROLES:
        cells = [c["roles"][ROLES.index(role)] for c in cases]
        out[role] = {"name": ROLE_NAMES[role], "slots": len(cells),
                     **{s.lower(): sum(1 for c in cells if c["state"] == s) for s in STATES},
                     "requested": sum(c["requested"] for c in cells),
                     "usage_observed": sum(1 for c in cells if c["api_calls"] is not None),
                     "usage_unknown": sum(1 for c in cells if c["api_calls"] is None), "latency_unknown": len(cells)}
    return out


def _operations(section: object) -> None:
    """The optional operations section: closed codes, ids, times and one cost; never a payload, a path or an authority."""
    _keys(section, OPERATIONS_KEYS)
    _need(section["schema_id"] == "s10-operations-section-v1" and _is(section["generated_at"], MOMENT_RE)
          and _enum(section["mode"], ("OFFLINE", "PAPER")) and _enum(section["evidence_origin"], CEILINGS)
          and section["evidence_ceiling"] == CEILINGS[section["evidence_origin"]]
          and _enum(section["kill_state"], ("ENGAGED", "CLEAR", "UNKNOWN"))
          and _opt(section["cost_per_event_usd"], re.compile(r"[0-9]{1,9}\.[0-9]{12}"))
          and type(section["live_orders"]) is int and type(section["capital_usd"]) is int
          and section["live_orders"] == section["capital_usd"] == 0)
    receipts, blockers = section["receipts"], section["blockers"]
    _need(type(receipts) is list and len(receipts) <= len(RECEIPT_KINDS))
    for item in receipts:
        _keys(item, {"kind", "receipt_id", "recorded_at"})
        _need(_enum(item["kind"], RECEIPT_KINDS)
              and _is(item["receipt_id"], re.compile(re.escape(RECEIPT_KINDS[item["kind"]]) + ":sha256:" + _HEX))
              and _opt(item["recorded_at"], MOMENT_RE) and (item["recorded_at"] or "") <= section["generated_at"])
    _need([item["kind"] for item in receipts] == sorted(k for k in RECEIPT_KINDS if k != "PAPER" or section["mode"] == "PAPER"))
    _need(type(blockers) is list and 1 <= len(blockers) <= 64 and all(_is(b, CODE_RE) for b in blockers)
          and blockers == sorted(set(blockers)) and "INTEGRATION_INCOMPLETE" in blockers
          and (section["kill_state"] == "CLEAR") == ("KILL_SWITCH_" + section["kill_state"] not in blockers))


def _codes(value: object, low: int, high: int) -> bool:
    return type(value) is list and low <= len(value) <= high and all(_is(c, CODE_RE) for c in value) and value == sorted(set(value))


def _economic_review(section: object) -> None:
    """The optional owner review: mission, codes, digests and costs. No real result exists, so the net is never a number."""
    _keys(section, ECONOMIC_KEYS)
    mission, study = section["mission"], section["evidence_class"] == "DEVELOPMENT_STUDY"
    _keys(mission, {"version", "sha256", "text"})
    _need(mission["version"] == "s10-research-mission-v1" and mission["sha256"] == MISSION_SHA256 and type(mission["text"]) is str
          and hashlib.sha256(mission["text"].encode("utf-8", "replace")).hexdigest() == MISSION_SHA256)
    _need(section["schema_id"] == "s10-economic-section-v1" and _is(section["review_sha256"], SHA256_RE) and section["stage"] == "RESEARCH_ONLY"
          and (study or _enum(section["evidence_class"], ESTIMATE_CLASSES)) and _is(section["as_of"], MOMENT_RE)
          and _opt(section["last_outcome_at"], MOMENT_RE) and (section["last_outcome_at"] or "") <= section["as_of"]
          and section["incumbent"] == "NO_TRADE" and section["advice_only"] is True and _codes(section["codes"], 1, 16)
          and _enum(section["recommendation"], STUDY_RECOMMENDATIONS if study else DECISIONS))
    windows = section["windows"]
    _need(type(windows) is list and len(windows) == 3)
    for window, days in zip(windows, (30, 90, 180)):
        _keys(window, WINDOW_KEYS)
        _need(type(window["days"]) is int and window["days"] == days and _enum(window["decision"], STUDY_DECISIONS if study else DECISIONS)
              and _codes(window["reasons"], 1, 16) and _opt(window["currency"], re.compile(r"[A-Z]{3,5}"))
              and type(window["independent_events"]) is int and window["independent_events"] == 0)
        net, costs = window["net"], window["costs"]
        _keys(net, {"status", "amount", "code"})
        _keys(costs, {"status", "amount", "code"})
        _need(net["status"] == "NOT_YET_MEASURABLE" and net["amount"] is None and net["code"] == "LIVE_ACCOUNTING_INGRESS_ABSENT")
        if costs["status"] == "KNOWN":
            _need(_is(costs["amount"], re.compile(r"[0-9]{1,15}\.[0-9]{6}")) and costs["code"] is None and window["currency"] is not None)
        else:  # an unknown cost stays unknown; it is never shown as zero
            _need(costs["status"] == "UNKNOWN" and costs["amount"] is None and _is(costs["code"], CODE_RE))
    records = section["owner_records"]
    _keys(records, {"policy", "cost"})
    for record in records.values():
        _keys(record, {"sha256", "code"})
        _need(_opt(record["sha256"], SHA256_RE) and _opt(record["code"], CODE_RE) and (record["sha256"], record["code"]) != (None, None))
    decisions = section["owner_decisions_required"]
    _need(type(decisions) is list and len(decisions) <= 5 and all(_is(d, CODE_RE) for d in decisions)
          and (records["policy"]["sha256"] is not None or decisions == ["ECONOMIC_POLICY"]))
    challenger, attempts = section["challenger"], section["attempts"]
    if challenger is not None:
        _keys(challenger, {"trial_id", "family", "gap_cents", "evidence_label"})
        _need(_is(challenger["trial_id"], SHA256_RE) and _is(challenger["family"], re.compile(r"[a-z][a-z0-9:_.-]{0,199}"))
              and _is(challenger["gap_cents"], re.compile(r"-?[0-9]{1,6}\.[0-9]{4}"))
              and _enum(challenger["evidence_label"], ("DEVELOPMENT_ONLY", "EXPLORATORY_DEVELOPMENT_ONLY")))
    _keys(attempts, {"trials", "exploratory", "cumulative_nominal"})
    _need(_count(attempts["trials"]) and _count(attempts["exploratory"]) and attempts["exploratory"] <= attempts["trials"]
          and attempts["cumulative_nominal"] == format(0.05 * (1 + attempts["exploratory"] / 15), ".6f"))
    rejections = section["rejections"]
    _need(type(rejections) is list and len(rejections) <= 32)
    for item in rejections:
        _keys(item, {"code", "count"})
        _need(_is(item["code"], CODE_RE) and _count(item["count"]) and item["count"] > 0)


def validate_projection(raw: bytes) -> dict:
    """The closed schema of the A9 operations projection, internal consistency included; raises on any defect."""
    data = _strict(raw)
    try:
        same = canonical_bytes(data) == raw  # one exact byte form; reordered or reformatted bytes refuse
    except (ValueError, RecursionError):  # an overflowed exponent, a lone surrogate or too deep a container
        raise AgentOpsUnavailable() from None
    _need(same)
    _need(type(data) is dict)
    _keys(data, TOP_KEYS | ({"operations", "economic_review"} & set(data)))
    if "operations" in data:
        _operations(data["operations"])
    if "economic_review" in data:
        _economic_review(data["economic_review"])
    _need(all(canonical_bytes(data[k]) == canonical_bytes(v) for k, v in FIXED.items()))
    _need(_is(data["release_head_sha"], SHA1_RE) and _opt(data["evidence_as_of"], UTC_RE))
    lineage = data["lineage"]
    _keys(lineage, {"b4_receipt_ids", "b5a_receipt_id", "a9_receipt_id", "intake_id"})
    b4_ids = lineage["b4_receipt_ids"]
    _need(type(b4_ids) is list and 1 <= len(b4_ids) <= 4 and all(_is(i, ID["b4"]) for i in b4_ids)
          and len(set(b4_ids)) == len(b4_ids)
          and _opt(lineage["b5a_receipt_id"], ID["b5a"]) and _opt(lineage["a9_receipt_id"], ID["a9"])
          and _opt(lineage["intake_id"], ID["intake"]))
    _need(lineage["intake_id"] is None or lineage["a9_receipt_id"] is not None)
    cases = data["cases"]
    _need(type(cases) is list and 1 <= len(cases) <= 64)
    for case in cases:
        _case(case, b4_ids)
    _need(len({(c["b4_receipt_id"], c["slot"]) for c in cases}) == len(cases)
          and len({c["case_id"] for c in cases}) == len(cases)
          and {c["b4_receipt_id"] for c in cases} == set(b4_ids))
    for role, kind, key in (("A8", "A8_SUCCESSOR_B5A", "b5a_receipt_id"), ("A9", "A9_SUCCESSOR_W10", "a9_receipt_id")):
        linked = [c["roles"][ROLES.index(role)]["overlay"] for c in cases
                  if c["roles"][ROLES.index(role)]["overlay"]["kind"] == kind]
        _need(len(linked) == (lineage[key] is not None) and all(o["receipt_id"] == lineage[key] for o in linked))
    _need(type(data["roles"]) is dict and canonical_bytes(data["roles"]) == canonical_bytes(_summaries(cases)))
    proposal = data["proposal"]
    if proposal is None:
        _need(lineage["a9_receipt_id"] is None)
    else:
        _keys(proposal, PROPOSAL_KEYS)
        kind = proposal["proposal_kind"]
        _need(proposal["a9_receipt_id"] == lineage["a9_receipt_id"] is not None
              and proposal["intake_id"] == lineage["intake_id"] and _enum(kind, ("PROPOSAL", "NONPROPOSAL"))
              and _is(proposal["proposal_id"], ID["proposal" if kind == "PROPOSAL" else "nonproposal"])
              and proposal["status"] == "PENDING_SIDE27_REVIEW"
              and proposal["intake_status"] == ("NOT_SUPPLIED" if proposal["intake_id"] is None
                                                else "PENDING_SIDE27_REVIEW")
              and _count(proposal["findings"]))
        if kind == "PROPOSAL":
            _need(_enum(proposal["candidate_kind"], CANDIDATE_KINDS) and _enum(proposal["candidate_lane"], LANES)
                  and proposal["findings"] >= 1)
        else:
            _need(proposal["candidate_kind"] is None and proposal["candidate_lane"] is None
                  and proposal["findings"] == 0)
        lanes = proposal["lane_outcomes"]
        _need(type(lanes) is dict and set(lanes) == set(LANES) and all(_enum(v, LANE_OUTCOMES) for v in lanes.values()))
        _need(kind == "PROPOSAL" or "CANDIDATE" not in lanes.values())  # a non-proposal never hides a candidate
    recovery = data["recovery"]
    _need(type(recovery) is list and len(recovery) <= 4)
    for item in recovery:
        _keys(item, RECOVERY_KEYS)
        _need(_is(item["inspection_id"], ID["inspection"]) and _enum(item["kind"], ("B4", "B5A", "A9"))
              and _enum(item["classification"], NEXT_ACTION) and item["allowed_next"] == NEXT_ACTION[item["classification"]]
              and type(item["lock_present"]) is bool)
        _need(item["lock_present"] == (item["classification"] == "WRITER_MAY_BE_ACTIVE"))
    _need(len({i["inspection_id"] for i in recovery}) == len(recovery))
    body = {k: v for k, v in data.items() if k != "projection_id"}
    _need(data["projection_id"] == projection_id(body))
    return data


STATUS_KEYS = {"schema_id", "as_of", "pilot_id", "rules", "tick", "ledger_head", "starts_used", "max_starts", "valid_until", "next_tick_utc", "versions",
               "sources", "gaps", "tool_candidates", "paper", "ideas", "roles", "open_gates", "authorizes"}
STATUS_LABEL = "RECORDED_BY_THE_LOCAL_RESEARCH_CYCLE_NOT_VERIFIED_HERE_AND_SIMULATED_WHERE_IT_SAYS_PAPER"
STATUS_STALE_SECONDS = 6000  # a tick may take 95 minutes until it reports; after that a due tick was missed
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_MONEY = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,20})?")


PAPER_STATUS_SCHEMA = "s10-autonomous-paper-status-v2"
PAPER_STATUS_LABEL = "RECORDED_BY_THE_AUTONOMOUS_PAPER_SYSTEM_NOT_VERIFIED_HERE_AND_EVERY_ORDER_AND_FILL_IS_SIMULATED"
PAPER_STALE_SECONDS = 180  # its step service renews its file at least every minute
PAPER_LABELS = ("REAL_PUBLIC_DATA", "SIMULATED_EXECUTION", "FIXTURE", "STALE", "UNKNOWN")
PART_STATES = ("RUNNING", "WAITING", "OFF", "REFUSED", "ENDED", "STALE", "UNKNOWN")
PAIRED_ROLES = {"SCOUT", "RESEARCHER", "FORECASTER", "FALSIFIER", "RELATIONS", "WALLET", "EXECUTION", "LEARNING", "IMPROVEMENT", "IMPROVEMENT_REVIEWER"}
_SHARE = re.compile(r"[01](\.[0-9]{1,20})?")
_AMOUNT = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,40})?")


def _time(value: object) -> bool:
    return value is None or type(value) is int and 0 < value < 1 << 63


def _text(value: object, most: int = 400) -> bool:
    return value is None or type(value) is str and 0 < len(value) <= most and value.isprintable()


def _counts(value: object, most: int = 64) -> bool:
    return type(value) is dict and len(value) <= most and all(_is(k, CODE_RE) and _count(v) for k, v in value.items())


def _amounts(value: dict, *names: str) -> bool:
    return all(value[name] == "UNKNOWN" or _is(value[name], _AMOUNT) for name in names)


def _paper_policy(value: object) -> None:
    """The signed policy in use, or null under a record that signs none."""
    if value is None:
        return
    knobs = {"min_edge", "exploration_min_edge", "exploration_percent", "shrinkage", "holding_hours", "ranking_weight", "size_multiplier"}
    _keys(value, {"adaptation", "knobs", "signed", "judged", "second_looks_open", "bootstrap", "tried"})
    _need(_enum(value["adaptation"], ("OFF", "BOUNDED")) and _count(value["judged"]) and _count(value["second_looks_open"]) and type(value["tried"]) is list and len(value["tried"]) <= 5)
    for part in (value["knobs"], value["signed"]):
        _keys(part, knobs)
        _need(all(_is(v, _AMOUNT) for v in part.values()))
    boot = value["bootstrap"]
    _keys(boot, {"known", "attempts", "max_attempts", "fills", "max_fills", "ends_ns", "closed"})
    _need(type(boot["known"]) is bool and all(_count(boot[k]) for k in ("attempts", "max_attempts", "fills", "max_fills"))  # a new record may allow less than was used
          and _time(boot["ends_ns"]) and _opt(boot["closed"], CODE_RE))
    for row in value["tried"]:
        _keys(row, {"at_ns", "action", "knob", "value", "before", "reason"})
        _need(_time(row["at_ns"]) and _is(row["action"], CODE_RE) and _enum(row["knob"], tuple(knobs)) and _is(row["value"], _AMOUNT) and _is(row["before"], _AMOUNT) and _opt(row["reason"], CODE_RE))


def _paper_status(data: dict, now_utc: str, stale_before_utc: str) -> dict:
    """The closed status of the autonomous paper system. An unknown number stays UNKNOWN or null, never zero; a synthetic source is
    FIXTURE in each part; an old, stopped, ended or refused state never has a healthy condition."""
    word = lambda v: _is(v, _WORD)  # noqa: E731
    code = lambda v: _opt(v, CODE_RE)  # noqa: E731
    _keys(data, {"schema_id", "at", "source_label", "result_label", "evidence_label", "record", "parts", "feed", "cycles", "paper", "roles", "signals", "sources", "learning", "policy", "checked", "store"})
    source, record, parts = data["source_label"], data["record"], data["parts"]
    _need(_is(data["at"], MOMENT_RE) and data["at"] <= now_utc and _enum(source, ("REAL_PUBLIC_DATA", "FIXTURE", "UNKNOWN")) and data["result_label"] == "SIMULATED_EXECUTION"
          and data["evidence_label"] == "NON_CONFIRMATORY_RESEARCH_PAPER" and (record is None) == (source == "UNKNOWN"))
    if record is not None:
        _keys(record, {"authorization_id", "sha256", "allows", "entries_until", "valid_until", "release"})
        _need(word(record["authorization_id"]) and _is(record["sha256"], SHA256_RE) and _is(record["allows"], CODE_RE) and _is(record["entries_until"], MOMENT_RE) and _is(record["valid_until"], MOMENT_RE)
              and _is(record["release"], SHA1_RE))
    _keys(parts, {"collect", "step", "models"})
    for name, more in (("collect", set()), ("step", {"refused"}), ("models", {"for_ever", "usage", "chat"})):
        part = parts[name]
        _keys(part, {"state", "label", "reason", "last_ns", "next_ns"} | more)
        _need(_enum(part["state"], PART_STATES) and _enum(part["label"], PAPER_LABELS) and code(part["reason"]) and _time(part["last_ns"]) and _time(part["next_ns"])
              and (part["label"] == part["state"] if part["state"] in ("STALE", "UNKNOWN") else (part["label"] == "FIXTURE") == (source == "FIXTURE")))
    refused, usage = parts["step"]["refused"], parts["models"]["usage"]
    _need(type(refused) is dict and len(refused) <= 16 and all(_is(k, TOKEN_RE) and _is(v, CODE_RE) for k, v in refused.items()) and type(parts["models"]["for_ever"]) is bool and code(parts["models"]["chat"]))
    if usage is not None:
        _keys(usage, {"charged_bp", "allowance_bp", "campaigns_today", "campaigns_per_day", "turns_today", "turns_per_day", "account_remaining"})
        _need(all(type(usage[k]) is list and len(usage[k]) == 2 and all(_count(n) for n in usage[k]) for k in ("charged_bp", "allowance_bp"))
              and all(_count(usage[k]) for k in ("campaigns_today", "campaigns_per_day", "turns_today", "turns_per_day")) and usage["account_remaining"] == "UNKNOWN")
    feed, cycles, paper = data["feed"], data["cycles"], data["paper"]
    _keys(feed, {"segments_sealed", "open_segment", "last_reason", "rows", "last_event_ns", "passed", "scan", "markets_known", "markets_ended"})
    _need(all(_count(feed[k]) for k in ("segments_sealed", "passed", "markets_known", "markets_ended")) and all(feed[k] is None or _count(feed[k]) for k in ("open_segment", "rows"))
          and code(feed["last_reason"]) and _time(feed["last_event_ns"]) and feed["markets_ended"] <= feed["markets_known"])
    if feed["scan"] is not None:
        _keys(feed["scan"], {"pages", "markets_read", "reasons", "stopped", *(("survey",) if "survey" in feed["scan"] else ())})  # only a look under a record of version 3 has one
        survey = feed["scan"].get("survey", {})
        _need(type(survey) is dict and len(survey) <= 32 and all(_is(k, TOKEN_RE) and _counts(v) for k, v in survey.items()))
        _need(_count(feed["scan"]["pages"]) and _count(feed["scan"]["markets_read"]) and _counts(feed["scan"]["reasons"]) and code(feed["scan"]["stopped"]))
    _keys(cycles, {"frozen", "finished", "last", "orders", "fills", "settled", "risk_denied", "exits_refused"})
    _need(all(_count(v) for k, v in cycles.items() if k != "last") and cycles["finished"] <= cycles["frozen"] and (cycles["last"] is None) == (cycles["finished"] == 0))
    if cycles["last"] is not None:
        last = cycles["last"]
        _keys(last, {"cycle", "segment", "decision_ns", "rows", "reasons", "idea_map", "finished_ns", "outcomes"})
        _need(all(_count(last[k]) for k in ("cycle", "segment", "rows")) and _time(last["decision_ns"]) and _time(last["finished_ns"]) and _counts(last["reasons"]) and word(last["idea_map"])
              and type(last["outcomes"]) is dict and len(last["outcomes"]) <= 64 and all(word(k) and _is(v, CODE_RE) for k, v in last["outcomes"].items()))
    _keys(paper, {"initial_cash", "cash", "realized", "unrealized", "fees", "equity", "positions", "entries", "explore_entries", "closed_entries"})
    _need(_amounts(paper, "initial_cash", "cash", "realized", "unrealized", "fees", "equity") and (paper["unrealized"] != "UNKNOWN" or paper["equity"] == "UNKNOWN") and _count(paper["closed_entries"])
          and (paper["entries"] is None and paper["explore_entries"] is None or _count(paper["entries"]) and _count(paper["explore_entries"]) and paper["explore_entries"] <= paper["entries"])
          and type(paper["positions"]) is list and len(paper["positions"]) <= 16)
    for held in paper["positions"]:
        _keys(held, {"market_id", "asset_id", "programme", "theme", "topic", "quantity", "holding_until_ns", "cost", "state", "question"})
        _need(all(word(held[k]) for k in ("market_id", "asset_id", "theme", "topic")) and _enum(held["programme"], ("STANDARD", "EXPLORE")) and _enum(held["state"], ("HELD", "HELD_UNMANAGED"))
              and _is(held["quantity"], _AMOUNT) and _is(held["cost"], _AMOUNT) and _time(held["holding_until_ns"]) and _text(held["question"]))
    _keys(data["roles"], PAIRED_ROLES)
    for role in data["roles"].values():
        _keys(role, {"asked", "accepted", "refused", "failed", "waiting", "last_ns", "skipped"})
        _need(all(_count(role[k]) for k in ("asked", "accepted", "refused", "failed", "waiting")) and role["asked"] == sum(role[k] for k in ("accepted", "refused", "failed", "waiting"))
              and _time(role["last_ns"]) and (role["last_ns"] is None) == (role["asked"] == 0) and code(role["skipped"]))
    _need(type(data["signals"]) is list and len(data["signals"]) <= 16)
    for signal in data["signals"]:
        _keys(signal, {"market_id", "question", "p_low", "p_yes", "p_high", "valid_until_ns", "state"})
        _need(word(signal["market_id"]) and _text(signal["question"]) and all(_is(signal[k], _SHARE) for k in ("p_low", "p_yes", "p_high")) and _time(signal["valid_until_ns"]) and _is(signal["state"], CODE_RE))
    _keys(data["sources"], {"asked", "delivered", "refused"})
    _need(all(_count(v) for v in data["sources"].values()) and data["sources"]["delivered"] + data["sources"]["refused"] <= data["sources"]["asked"])
    learning = data["learning"]
    _need((learning is None) == (record is None))
    if learning is not None:
        _keys(learning, {"idea_map", "forecasts", "labels", "censored", "jobs_used", "max_jobs", "waits_because", "groups", "groups_needed", "topics", "families", "joined_themes", "proposed_lessons"})
        _need(word(learning["idea_map"]) and code(learning["waits_because"]) and all(_count(learning[k]) for k in ("forecasts", "labels", "censored", "jobs_used", "max_jobs", "joined_themes"))
              and all(learning[k] is None or _count(learning[k]) for k in ("groups", "groups_needed")) and learning["censored"] <= learning["labels"] <= learning["forecasts"]
              and type(learning["topics"]) is dict and len(learning["topics"]) <= 64 and type(learning["families"]) is dict and len(learning["families"]) <= 32 and type(learning["proposed_lessons"]) is list and len(learning["proposed_lessons"]) <= 3)
        for name, topic in learning["topics"].items():
            _keys(topic, {"state", "changes_ns", "ended_entries"})
            _need(word(name) and _enum(topic["state"], ("ACTIVE", "QUARANTINED", "RETEST")) and _time(topic["changes_ns"]) and _count(topic["ended_entries"]))
        for name, one in learning["families"].items():
            _keys(one, {"events", "model_error", "market_error", "net_per_share", "evidence", "state"})
            _keys(one["evidence"], {"forecaster", "falsifier", "both"})
            _need(_is(name, CODE_RE) and _count(one["events"]) and _amounts(one, "model_error", "market_error", "net_per_share") and _amounts(one["evidence"], "forecaster", "falsifier", "both") and _enum(one["state"], ("LEARNING", "PROVEN", "WORSE_THAN_THE_MARKET")))
        for lesson in learning["proposed_lessons"]:
            _keys(lesson, {"role", "trigger", "text"})
            _need(all(v is not None and _text(v) for v in lesson.values()))
    _paper_policy(data["policy"])
    checked, store = data["checked"], data["store"]
    if checked is not None:
        _keys(checked, {"status", "reason", "scope", "at_ns", "full_at_ns", "rows", "segments", "cycles"})
        good = checked["status"] == "VERIFIED"
        _need(_enum(checked["status"], ("VERIFIED", "REFUSED")) and code(checked["reason"]) and good == (checked["reason"] is None) and _time(checked["at_ns"]) and _time(checked["full_at_ns"])
              and (_enum(checked["scope"], ("EVERYTHING", "SINCE_THE_LAST")) and checked["at_ns"] is not None and checked["full_at_ns"] is not None if good else checked["scope"] is None and checked["full_at_ns"] is None)
              and all(_count(checked[k]) if good else checked[k] is None for k in ("rows", "segments", "cycles")))
    _keys(store, {"used_bytes", "max_bytes", "free_bytes", "packed"})
    size = lambda v: type(v) is int and 0 <= v < 1 << 63  # noqa: E731
    _need(size(store["used_bytes"]) and size(store["free_bytes"]) and (store["max_bytes"] is None or size(store["max_bytes"])) and (store["packed"] is None or _count(store["packed"])) and (store["max_bytes"] is None) == (record is None))
    allows, step, collect = record and record["allows"], parts["step"]["state"], parts["collect"]["state"]
    condition = ("STALE" if data["at"] < stale_before_utc else "NO_RECORD" if record is None else allows if allows in ("STOPPED", "NOT_YET_VALID") else "ENDED" if allows not in ("ACTIVE", "EXITS_ONLY") or step == "ENDED"
                 else "DEGRADED" if step != "RUNNING" or checked is not None and checked["status"] != "VERIFIED" or collect in ("REFUSED", "STALE", "UNKNOWN", "ENDED") or parts["collect"]["reason"] == "STREAM_LOST" else allows)
    return {"status": data, "condition": condition, "label": PAPER_STATUS_LABEL}


def load_research_status(path: Path, now_utc: str, stale_before_utc: str, paper_stale_before_utc: str | None = None) -> dict:
    """S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: what the last tick recorded, read on every request. No digest can be pinned
    for a file of every tick, so the label says that nothing was verified here; an old, stopped or blocked state is never RUNNING."""
    raw = _read(path)
    data = _strict(raw)
    try:
        _need(canonical_bytes(data) == raw)
    except (ValueError, RecursionError):
        raise AgentOpsUnavailable() from None
    if type(data) is dict and data.get("schema_id") == PAPER_STATUS_SCHEMA:
        return _paper_status(data, now_utc, paper_stale_before_utc or stale_before_utc)
    _keys(data, STATUS_KEYS)
    word, count = (lambda v: _is(v, _WORD)), _count
    _need(data["schema_id"] == "s10-research-status-v1" and data["authorizes"] == "NOTHING" and all(_is(data[k], MOMENT_RE) for k in ("as_of", "valid_until", "next_tick_utc"))
          and data["as_of"] <= now_utc and data["as_of"] < data["next_tick_utc"] and word(data["pilot_id"]) and word(data["rules"]) and all(count(data[k]) for k in ("starts_used", "max_starts", "gaps", "tool_candidates")) and type(data["open_gates"]) is list and all(type(g) is str for g in data["open_gates"]) and _codes(sorted(data["open_gates"]), 0, 16))
    _keys(data["tick"], {"status", "code"})
    _need(_is(data["tick"]["status"], CODE_RE) and _opt(data["tick"]["code"], CODE_RE))
    _keys(data["ledger_head"], {"ordinal", "sha256"})
    _need(count(data["ledger_head"]["ordinal"]) and _is(data["ledger_head"]["sha256"], SHA256_RE))
    for name, keys, limit in (("versions", {"target", "role", "version", "last_decision", "waits_because"}, 32), ("sources", {"source_id", "reads", "gave_a_row"}, 64), ("roles", {"role", "known", "themes", "state"}, 16)):
        _need(type(data[name]) is list and len(data[name]) <= limit)
        for row in data[name]:
            _keys(row, keys)
            _need(all(v is None or (count(v) if k in ("reads", "gave_a_row", "known", "themes") else word(v)) for k, v in row.items()))
    _keys(data["ideas"], {"seen", "ended"})
    _need(all(count(v) for v in data["ideas"].values()) and data["ideas"]["ended"] <= data["ideas"]["seen"])
    paper = data["paper"]
    if paper is not None:
        _keys(paper, {"at", "entries", "explore_entries", "shortfall", "net"})
        _keys(paper["net"], {"STANDARD", "EXPLORE"})
        _need(_is(paper["at"], MOMENT_RE) and all(count(paper[k]) for k in ("entries", "explore_entries", "shortfall")) and paper["explore_entries"] <= paper["entries"] and all(_is(v, _MONEY) for v in paper["net"].values()))
    status = data["tick"]["status"]
    condition = "STALE" if data["next_tick_utc"] < stale_before_utc else status if status in ("STOPPED", "BLOCKED", "PAUSED") else "ENDED" if data["valid_until"] <= now_utc else "RUNNING"
    return {"status": data, "condition": condition, "label": STATUS_LABEL}


def load_local_notes(path: Path) -> dict:
    """What the small local model worded from counted figures, and how its last runs ended. The figures stand beside every sentence."""
    if not os.path.lexists(path):
        return {"state": "NOT_RUN_YET"}
    try:
        data = _strict(_read(path))
        _keys(data, {"schema_id", "model", "authority", "last", "note", "runs"})
        _need(data["schema_id"] == "polymarket-local-notes-v1" and data["authority"] == "WORDS_ONLY" and _is(data["model"], _WORD) and type(data["runs"]) is list and 0 < len(data["runs"]) <= 30)
        for row in data["runs"]:
            _keys(row, {"at_ns", "state", "reason", "used"})
            _need(_time(row["at_ns"]) and row["at_ns"] is not None and _enum(row["state"], ("WRITTEN", "NOT_WRITTEN")) and _opt(row["reason"], CODE_RE) and (row["reason"] is None) == (row["state"] == "WRITTEN"))
            if row["used"] is not None:
                _keys(row["used"], {"load_seconds", "answer_seconds", "peak_memory_gib", "prompt_tokens", "answer_tokens"})
                _need(all(v is None or type(v) in (int, float) and 0 <= v < 1e9 for v in row["used"].values()))
        _need(data["last"] == data["runs"][-1])
        note = data["note"]
        if note is not None:
            _keys(note, {"at_ns", "lines", "left_out", "facts"})
            _need(_time(note["at_ns"]) and note["at_ns"] is not None and _count(note["left_out"]) and type(note["facts"]) is dict and 0 < len(note["facts"]) <= 16
                  and all(_is(k, _WORD) and v is not None and _text(v) for k, v in note["facts"].items()) and type(note["lines"]) is list and 0 < len(note["lines"]) <= 5)
            for line in note["lines"]:
                _keys(line, {"text", "facts"})
                _need(line["text"] is not None and _text(line["text"], 200) and type(line["facts"]) is list and 0 < len(line["facts"]) <= 3 and all(type(n) is str and n in note["facts"] for n in line["facts"]))
    except (AgentOpsUnavailable, KeyError, TypeError, ValueError):
        return {"state": "FAILED"}
    return {"state": "READ", **{k: data[k] for k in ("model", "last", "note", "runs")}}


def load_projection(path: Path, expected_sha256: str) -> dict:
    """Read on every request: the pinned bytes, then the closed schema. Never cached, never written."""
    raw = _read(path)
    digest = hashlib.sha256(raw).hexdigest()
    _need(digest == expected_sha256)
    return {"projection": validate_projection(raw), "projection_sha256": digest, "label": LABEL}
