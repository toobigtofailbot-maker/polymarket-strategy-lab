"""B5-B/W10 + B6/W11 A9 governed engineering improvement and operations read-side: pure core
(S10-CAP-BOT-IMPROVEMENT-01).

Pure, deterministic functions only (no I/O). Over already cold-verified native receipts it binds the sealed B4 v1
A9 ``W10_PENDING`` handoff (planned vs actual attempt identity) and the B5-A A8 return lineage of the same case;
over sanitized derivatives of actual native engineering evidence (WP32 validation summaries of pytest logs, WP30 diff
scope, WP34 blast radius, WP36 status snapshot, AST spans of an exact historical source blob) it localizes failures,
runs one finite six-lane proactive triage, deduplicates, and emits one closed ``BotImprovementProposal`` or a closed
non-proposal. It also builds the nonauthorizing PENDING_SIDE27_REVIEW intake record, checks fixture review verdicts,
evaluates a predeclared same-case comparison, classifies recovery inspections, reconciles the 36 original capability
obligations without promotion and builds the immutable operations projection the read-only Control Center consumes.
Nothing here edits code, prompts, policies, skills or strategies, dispatches a model, provider, Hermes child or
network call, or grants economic, provider, runtime, release or promotion authority.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import re

from src.data_layer.analytical_research import economic_review as ER
from src.data_layer.analytical_research import learning_routing as LR
from src.data_layer.analytical_research import nine_role_coordination as NR
from src.data_layer.analytical_research import prospective_study as PS
from src.data_layer.analytical_research import source_grounding as SG

WP_ID = "S10-CAP-BOT-IMPROVEMENT-01"
VERSION = "a9-bot-improvement-v1"
SELECTION_SCHEMA = "side27-a9-selection-v1"
PACKET_SCHEMA = "side27-a9-engineering-packet-v1"
INTENT_SCHEMA = "a9-bot-improvement-intent-v1"
QUARANTINE_SCHEMA = "a9-bot-improvement-quarantine-v1"
RECEIPT_SCHEMA = "a9-bot-improvement-receipt-v1"
PROPOSAL_SCHEMA = "a9-bot-improvement-proposal-v1"
REAL_PROPOSAL_SCHEMA = "s10-improvement-proposal-v1"
REAL_INTAKE_SCHEMA = "s10-improvement-intake-v1"
REAL_SCHEMA = "s10-improvement-receipt-v1"
OPERATIONS_SCHEMA = "s10-operations-section-v1"
NONPROPOSAL_SCHEMA = "a9-bot-improvement-nonproposal-v1"
INTAKE_SCHEMA = "a9-bot-improvement-intake-v1"
VERDICT_SCHEMA = "side27-a9-fixture-verdict-v1"
PLAN_SCHEMA = "a9-evaluation-plan-v1"
INSPECTION_SCHEMA = "a9-recovery-inspection-v1"
AUTHORIZATION_SCHEMA = "side27-a9-next-cycle-authorization-v2"
CLAIM_SCHEMA = "a9-next-cycle-claim-v1"
OPERATION = "B4_RUN_ONE_DISTINCT_NEXT_CYCLE"
PROJECTION_SCHEMA = "a9-operations-projection-v1"
EVIDENCE_CLASS = "OFFLINE_A9_ENGINEERING_DIAGNOSTIC"
KINDS = ("intent", "receipt", "proposal", "nonproposal", "finding", "rootcause", "intake", "verdict", "plan",
         "inspection", "authorization", "projection", "contradiction")
PREFIX = {k: "a9" + k + ":sha256:" for k in KINDS}
ID_RE = {k: re.compile(re.escape(PREFIX[k]) + "[0-9a-f]{64}") for k in KINDS}
B5A_ID_RE = re.compile(re.escape(LR.PREFIX["receipt"]) + "[0-9a-f]{64}")
B4_ID_RE = LR.NATIVE_ID_RE["b4"]
SHA1_RE = re.compile(r"[0-9a-f]{40}")
HEX_RE = re.compile(r"[0-9a-f]{64}")
KEY_RE = re.compile(r"[a-z0-9][a-z0-9-]{2,47}")
CAMPAIGN_ID_RE = re.compile(r"b4campaign:sha256:[0-9a-f]{64}")
DIFF_PATH_RE = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_./-]{0,239}")  # any repository path, root files included
PIN_SKIP = "POLYMARKET_HERMES_PIN_ROOT not set"
REL_PATH_RE = re.compile(r"(?:src|tools|tests|docs)/[A-Za-z0-9_./-]{1,200}")
NODE_RE = re.compile(r"(?:tests|probe)/[A-Za-z0-9_./-]{1,160}\.py::[A-Za-z_][A-Za-z0-9_]{0,95}")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,95}")
CODE_RE = NR.CODE_RE
WP_RE = re.compile(r"[A-Z0-9][A-Z0-9_.-]{1,63}")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")

MAX_ITEMS = 16
MAX_RAW_BYTES = 256 << 10
MAX_FRAMES = 64
MAX_NODES = 32
MAX_FILES = 2000  # a release range only grows; MAX_RAW_BYTES bounds the evidence itself
MAX_FUNCTIONS = 512
MAX_STOP_CODES = 16
MAX_FINDINGS = 12
MAX_CASES = 16
MAX_B4 = 4
MAX_INSPECTIONS = 4

ITEM_KINDS = ("VALIDATION_LOG", "DIFF_SCOPE", "BLAST_RADIUS", "STATUS_SNAPSHOT", "SOURCE_SNAPSHOT")
COMMAND_OF = {"VALIDATION_LOG": "PYTEST_NODE_TB_SHORT_RA", "DIFF_SCOPE": "WP30_DIFF_SCOPE_SUMMARY_JSON",
              "BLAST_RADIUS": "WP34_CODE_BLAST_RADIUS_JSON", "STATUS_SNAPSHOT": "WP36_STATUS_SNAPSHOT_JSON",
              "SOURCE_SNAPSHOT": "GIT_SHOW_EXACT_BLOB"}
ORIGINS = ("LOCAL_COMMAND", "HOSTED_RUN")
ENVIRONMENTS = ("PIN_PRESENT", "PIN_ABSENT", "NOT_APPLICABLE")
ITEM_KEYS = {"item_key", "kind", "command", "head_sha", "origin", "environment", "run_id", "job_id", "raw_sha256",
             "raw_bytes", "exit_code", "subject", "range_base_sha"}
OUTCOMES = ("PASSED", "FAILED", "SKIPPED", "UNKNOWN")

LANES = ("RECURRING_FAILURES", "INTEGRATION_GAPS", "QUALITY_REGRESSION", "EFFICIENCY", "PINNED_UPSTREAM",
         "ARCHITECTURE_DEBT")
LANE_OUTCOMES = ("CANDIDATE", "NO_CHANGE", "REQUEST_FOR_EVIDENCE", "REFUSAL")
SEVERITY = ("LOW", "MEDIUM", "HIGH")
CONFIDENCE = ("LOW", "MEDIUM", "HIGH")
SAFETY = ("ORDINARY", "SAFETY_RELEVANT")
FINDING_KINDS = {
    "OPEN_DEFECT_FIX": {"lane": "RECURRING_FAILURES", "severity": "HIGH", "effort": "UNKNOWN_UNTIL_REVIEWED",
                        "benefit": "CURRENT_FAILURE_REMOVED", "change_kind": "MINIMAL_FUNCTION_FIX",
                        "alternative": "REVERT_TO_LAST_PASSING_HEAD"},
    "UNPINNED_REGRESSION_GUARD": {"lane": "QUALITY_REGRESSION", "severity": "MEDIUM", "effort": "SMALL_ONE_TEST_FILE",
                                  "benefit": "RESOLVED_DEFECT_GUARDED_WITHOUT_PIN",
                                  "change_kind": "ADD_UNPINNED_DETERMINISTIC_REGRESSION_TEST",
                                  "alternative": "PROVISION_PIN_IN_HOSTED_CI_SEPARATE_WP"},
    "DIFF_HYGIENE_DEFECT": {"lane": "ARCHITECTURE_DEBT", "severity": "LOW", "effort": "SMALL_WHITESPACE_ONLY",
                            "benefit": "DIFF_CHECK_CLEAN", "change_kind": "REMOVE_DIFF_CHECK_ERRORS",
                            "alternative": "NONE"},
}
REQUIRED_AUTHORITY = "SEPARATE_WP_KARL_AUTHORIZATION_AND_SIDE27_REVIEW"
REVIEW_STATUS = "PENDING_SIDE27_REVIEW"
REVIEWER_KIND = "EXTERNAL_TEST_FIXTURE"
SELF_IDS = frozenset({"cc", "claude", "claude-code", "a9", "a9-engineering", "bot-improvement",
                      WP_ID.lower(), "side27-cc", "codex"})
VERDICTS = ("ACCEPT_FOR_SEPARATE_WP", "REJECT", "REQUEST_EVIDENCE")
NETWORK_SAFETY_CODES = ("NETWORK", "QUARANTINE", "LOCK", "TAMPER", "SECRET")

INSPECTION_KINDS = ("B4", "B5A", "A9")
CLASSIFICATIONS = ("SEALED_VERIFIED", "SEALED_TAMPERED", "WRITER_MAY_BE_ACTIVE", "UNLOCKED_INCOMPLETE",
                   "UNLOCKED_INTERRUPTED", "QUARANTINED", "TORN_UNCERTAIN", "LAYOUT_UNKNOWN")
NEXT_ACTION = {"SEALED_VERIFIED": "NONE_SEALED", "SEALED_TAMPERED": "DISTINCT_NEXT_CYCLE_ONLY",
               "WRITER_MAY_BE_ACTIVE": "NONE_REFUSE_WHILE_WRITER_MAY_BE_ACTIVE",
               "UNLOCKED_INCOMPLETE": "NATIVE_RESUME", "UNLOCKED_INTERRUPTED": "NATIVE_RESUME",
               "QUARANTINED": "DISTINCT_NEXT_CYCLE_ONLY", "TORN_UNCERTAIN": "DISTINCT_NEXT_CYCLE_ONLY",
               "LAYOUT_UNKNOWN": "NONE_REFUSE_UNKNOWN_LAYOUT"}

ROLE_STATES = ("REQUESTED", "CONSUMED", "REFUSED", "FAILED", "QUARANTINED", "SKIPPED", "UNKNOWN")

# 36 original obligations (frozen matrix bytes in docs/roadmaps/nine_agent_capability_first_20261117/03_...csv).
CAPABILITY_IDS = LR.CAPABILITY_IDS
OWNER_PENDING = ("R3-21", "R3-29")
R3_25 = {"repository": "Polymarket/real-time-data-client", "commit": "418cce9a05bdd7b74b1cef7af18727cfff5b4b8b",
         "path": "src/client.ts", "inspected_sha256": "e86b04f89b01ecf87717d0064655dc78583713b955e1315658f85f933eb495e4",
         "methods": ["connect->notifyStatusChange(CONNECTING)", "onOpen->ping+notifyStatusChange(CONNECTED)",
                     "onPong->delay(pingInterval)->ping", "onClose->notifyStatusChange(DISCONNECTED)+reconnect",
                     "onError->reconnect"],
         "status_vocabulary": ["CONNECTING", "CONNECTED", "DISCONNECTED"],
         "sharp_edge": "AUTORECONNECT_FALSE_IGNORED_BY_OR_TRUE_DEFAULT",
         "native_relation": "RECORDED_OFFLINE_PROJECTION_ONLY_NO_STREAM_CLIENT_NO_PROVIDER_CURRENTNESS",
         "recommendation": "ADAPT_STATUS_VOCABULARY_TO_RECORDED_VS_UNKNOWN_CURRENTNESS_LABELS"}
TAXONOMY = {  # exact-pin static reads; concept-only request taxonomy, never a runtime integration
    "R3-21": {"repository": "pmxt-dev/pmxt-mcp", "commit": "b47230894e7d0b2a97fc571ce6fea32cf566a9a8",
              "path": "src/server.ts",
              "inspected_sha256": "b94454d7d87de83f504702606cd517ca362aaf2524770f18ac857b514a12d8a6",
              "concept": "GENERATED_TOOL_CATALOG_MIXES_READ_AND_WRITE_ROUTES",
              "a9_use": "EVERY_A9_CANDIDATE_NAMES_REQUIRED_AUTHORITY_A9_EXPOSES_NO_WRITE_ROUTE"},
    "R3-29": {"repository": "valory-xyz/trader", "commit": "b5b0281adecfeca56e0fb5bb7aec7c35c96d24b6",
              "path": "packages/valory/connections/polymarket_client/request_types.py",
              "inspected_sha256": "fc720a12eedd5d9a3e7a827ec2ced6c9077a367037f3da2ca3bb663a403c0049",
              "concept": "CLOSED_REQUEST_TYPE_ENUM_SEPARATES_FETCH_GET_READS_FROM_BET_SELL_REDEEM_APPROVAL_WALLET_WRITES",
              "a9_use": "CLOSED_LANE_AND_OUTCOME_ENUMS_A9_HAS_ZERO_ECONOMIC_OR_WALLET_REQUEST_TYPES"},
}
AUTHORITY = {"advisory_only": True, "offline_only": True, "diagnostic_only": True, "provider_calls": 0,
             "network_calls": 0, "hermes_dispatches": 0, "model_calls": 0, "orders": 0, "capital_usd": 0,
             "paper": False, "execution": False, "live": False, "strategy_mutation": False, "scheduler": False,
             "code_edits": 0, "prompt_policy_skill_edits": 0, "automatic_adoption": False, "release": False,
             "self_approval": False, "canonical_store_writes": 0, "human_review_required": True}
CLAIMS = {"real_model_intelligence": False, "improvement_demonstrated": False, "profit": False,
          "economic_value": False, "operational_acceptance": False, "full_system_acceptance": False,
          "alpha_permission": False, "provider_currentness": False, "host_currentness": False,
          "author_authenticated": False, "nine_autonomous_roles": False, "w12_accepted": False}
DEFERRALS = ("W12_INDEPENDENT_FULL_SYSTEM_ACCEPTANCE_SEPARATELY_GATED", "SIDE27_INTAKE_DECISION_PENDING",
             "REAL_PROVIDER_LATENCY_COST_UNOBSERVED", "B4_B5A_PIN_ABSENT_IN_HOSTED_CI",
             "R3_21_R3_29_OWNER_DISPOSITION_PENDING", "W07_SOURCE_RIGHTS_AND_LANE_B_SEPARATE")


class ImprovementStop(Exception):
    """Whole-operation fail-closed stop with a stable closed code (never echoes input)."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise ImprovementStop(code)


def digest(kind: str, value: object) -> str:
    return hashlib.sha256(("a9:" + kind + "\n").encode("ascii") + SG.canonical_bytes(value)).hexdigest()


def ident(kind: str, value: object) -> str:
    return PREFIX[kind] + digest(kind, value)


def sha_json(value: object) -> str:
    return hashlib.sha256(SG.canonical_bytes(value)).hexdigest()


def _closed(value: object, keys: set, code: str, schema: str | None = None) -> None:
    """WP159 precedence: type -> schema -> unknown -> missing (values are checked by the caller)."""
    _require(type(value) is dict, code + "_FIELD_TYPE_INVALID")
    if schema is not None:
        _require(type(value.get("schema_id")) is str and value["schema_id"] == schema, code + "_SCHEMA_UNSUPPORTED")
    _require(set(value) <= keys, code + "_UNKNOWN_FIELD")
    _require(set(value) == keys, code + "_FIELD_MISSING")


def _int(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def _opt_int(value: object) -> bool:
    return value is None or _int(value, 0, 1 << 62)


# ------------------------------------------------------------------ R001 selection, A9 handoff, A8 return


def validate_selection(selection: object) -> None:
    _closed(selection, {"schema_id", "b5a_receipt_id", "b4_receipt_id", "case_slot"}, "SELECTION", SELECTION_SCHEMA)
    _require(all(type(v) is str for v in selection.values()), "SELECTION_FIELD_TYPE_INVALID")
    _require(B5A_ID_RE.fullmatch(selection["b5a_receipt_id"]) is not None
             and B4_ID_RE.fullmatch(selection["b4_receipt_id"]) is not None
             and LR.SLOT_RE.fullmatch(selection["case_slot"]) is not None, "SELECTION_FIELD_VALUE_INVALID")


def select_a9_handoff(b4_receipt: dict, plan_doc: dict, selection: dict) -> dict:
    """The exact A9 W10_PENDING handoff of one VERIFIED B4 case: planned attempt from the verified plan, actual attempt
    as recorded (null for the native skip). A handoff authorizes nothing and is never an approval."""
    core = b4_receipt["core"]
    _require(b4_receipt["receipt_id"] == selection["b4_receipt_id"], "B4_RECEIPT_ID_MISMATCH")
    _require(core["schema_id"] == NR.RECEIPT_SCHEMA and core["version"] == NR.VERSION and core["wp_id"] == NR.WP_ID,
             "B4_VERSION_UNSUPPORTED")
    _require(core["plan_id"] == plan_doc["plan_id"] and core["campaign_id"] == plan_doc["plan"]["campaign_id"],
             "B4_PLAN_MISMATCH")
    cases = [c for c in core["cases"] if c["slot"] == selection["case_slot"]]
    plans = [c for c in plan_doc["plan"]["cases"] if c["slot"] == selection["case_slot"]]
    _require(len(cases) == 1 and len(plans) == 1, "SELECTION_CASE_INVALID")
    case, planned = cases[0], plans[0]
    _require(case["verify"]["status"] == "VERIFIED" and type(case["lineage"]) is dict, "CASE_NOT_VERIFIED")
    rows = {t["role"]: t for t in case["tasks"]}
    _require(list(rows) == list(NR.ROLES), "B4_SLOTS_INVALID")
    a9 = rows["A9"]
    _require((a9["status"], a9["reason"], a9["attempt_id"]) == ("SKIPPED", NR.FUTURE["A9"], None),
             "A9_HANDOFF_NOT_PENDING")
    task = planned["tasks"][NR.ROLES.index("A9")]
    _require(task["role"] == "A9" and task["task_id"] == a9["task_id"] and task["requested"] is False,
             "A9_PLAN_MISMATCH")
    handoff = case["handoffs"]["A9"]
    expected = {"campaign_id": core["campaign_id"], "case_id": case["case_id"], "task_id": a9["task_id"],
                "version": NR.VERSION, "evidence_consumer_ids": [t["consumer_id"] for t in case["tasks"] if t["consumer_id"]],
                "dependency": NR.FUTURE["A9"], "authorizes": "NOTHING"}
    _require(SG.canonical_bytes(handoff) == SG.canonical_bytes(expected), "A9_HANDOFF_MISMATCH")
    return {"b4_receipt_id": b4_receipt["receipt_id"], "b4_code_identity": core["code_identity"],
            "plan_id": core["plan_id"], "campaign_id": core["campaign_id"], "slot": case["slot"],
            "case_id": case["case_id"], "route": case["route"], "source_kind": case["source_kind"],
            "source_receipt_id": case["receipt_id"], "task_id": a9["task_id"],
            "planned_attempt_id": task["attempt_id"], "actual_attempt_id": None, "handoff": handoff,
            "lineage_sha256": sha_json(case["lineage"]), "handoff_is_approval": False}


def a8_return(b5a_receipt: dict, a9: dict) -> dict:
    """The verified B5-A A8 return of the same B4 case: exact lineage, frozen forecast, separate methods fixture,
    one synthetic later outcome, zero matched parity, and no A3 child forecast."""
    core = b5a_receipt["core"]
    _require(core["schema_id"] == LR.RECEIPT_SCHEMA and core["wp_id"] == LR.WP_ID and core["version"] == LR.VERSION,
             "B5A_VERSION_UNSUPPORTED")
    ret = core["a8_return"]
    _require(ret["b4_receipt_id"] == a9["b4_receipt_id"] and ret["b4_plan_id"] == a9["plan_id"]
             and ret["slot"] == a9["slot"] and ret["case_id"] == a9["case_id"]
             and ret["handoff"]["campaign_id"] == a9["campaign_id"]
             and ret["lineage_sha256"] == a9["lineage_sha256"] and ret["handoff_is_approval"] is False,
             "A8_RETURN_LINEAGE_MISMATCH")
    binding, learning, methods = core["forecast_binding"], core["learning"], core["methods"]
    samples = core["accounting"]["samples"]
    _require(binding["is_a3_child_forecast"] is False and binding["corpus_class"] == "SANITIZED_SYNTHETIC",
             "A3_CHILD_PROBABILITY_REFUSED")
    _require(methods["binding_status"] == "SEPARATE_FIXTURE_NOT_BOUND"
             and methods["fixture_forecast_receipt_id"] != binding["forecast_receipt_id"], "METHODS_FIXTURE_BOUND")
    _require(samples["selected"] == 1 and samples["scorable"] == 1 and samples["paired"] == 0
             and samples["new_independent_samples"] == 0, "A8_SAMPLE_ACCOUNTING_INVALID")
    _require(learning["proposal"]["source_forecast_receipt_id"] == binding["forecast_receipt_id"],
             "A8_PROPOSAL_NOT_BOUND")
    return {"b5a_receipt_id": b5a_receipt["receipt_id"], "b5a_code_identity": core["code_identity"],
            "b4_receipt_id": ret["b4_receipt_id"], "handoff_task_id": ret["handoff"]["task_id"],
            "forecast_receipt_id": binding["forecast_receipt_id"], "learning_receipt_id": learning["learning_receipt_id"],
            "methods_receipt_id": methods["methods_receipt_id"], "methods_binding": methods["binding_status"],
            "learning_proposal_id": learning["proposal"]["proposal_id"],
            "learning_proposal_reasons": sorted(learning["proposal"]["reasons"]),
            "lift_status": learning["lift_status"], "case_state": learning["case_state"],
            "samples": {k: samples[k] for k in ("selected", "scorable", "paired", "new_independent_samples")},
            "routing_outcome": core["policy"]["outcome"],
            "decision_ids": [d["decision_id"] for d in core["decisions"]],
            "is_a3_child_forecast": False, "fact_class": "A8_SCIENTIFIC_LEARNING_FACT_NOT_ENGINEERING_POLICY"}


def role_context(b4_receipt: dict, slot: str) -> dict:
    """Per-role observed usage of the selected case as recorded by native consumers; unknown stays unknown."""
    case = [c for c in b4_receipt["core"]["cases"] if c["slot"] == slot][0]
    roles = {}
    for task in case["tasks"]:
        projection = task["projection"] or {}
        tokens = projection.get("tokens")
        roles[task["role"]] = {"status": task["status"], "reason": task["reason"],
                               "api_calls": projection.get("api_calls") if type(projection.get("api_calls")) is int else None,
                               "tokens_recorded": type(tokens) is dict,
                               "cost_status": projection.get("cost_status", "UNKNOWN_NOT_OBSERVED"),
                               "latency": "UNKNOWN_NOT_OBSERVED"}
    return roles


# ------------------------------------------------------------------ R002 engineering evidence packet + derivatives


def validate_packet(packet: object) -> None:
    """Closed packet: the release under diagnosis and 1..16 provenance-pinned evidence items (raw bytes separate)."""
    _closed(packet, {"schema_id", "release_head_sha", "items"}, "PACKET", PACKET_SCHEMA)
    _require(type(packet["release_head_sha"]) is str and SHA1_RE.fullmatch(packet["release_head_sha"]) is not None,
             "PACKET_FIELD_VALUE_INVALID")
    items = packet["items"]
    _require(type(items) is list and 1 <= len(items) <= MAX_ITEMS, "PACKET_FIELD_VALUE_INVALID")
    keys = []
    for item in items:
        _closed(item, ITEM_KEYS, "ITEM")
        _require(all(type(item[k]) is str for k in ("item_key", "kind", "command", "head_sha", "origin", "environment",
                                                    "raw_sha256")), "ITEM_FIELD_TYPE_INVALID")
        _require(KEY_RE.fullmatch(item["item_key"]) is not None and item["kind"] in ITEM_KINDS
                 and item["command"] == COMMAND_OF[item["kind"]] and SHA1_RE.fullmatch(item["head_sha"]) is not None
                 and item["origin"] in ORIGINS and item["environment"] in ENVIRONMENTS
                 and HEX_RE.fullmatch(item["raw_sha256"]) is not None, "ITEM_FIELD_VALUE_INVALID")
        _require(_int(item["raw_bytes"], 1, MAX_RAW_BYTES) and _opt_int(item["run_id"]) and _opt_int(item["job_id"])
                 and (item["exit_code"] is None or _int(item["exit_code"], 0, 255)), "ITEM_FIELD_VALUE_INVALID")
        _require((item["origin"] == "HOSTED_RUN") == (item["run_id"] is not None), "ITEM_PROVENANCE_INVALID")
        subject, base = item["subject"], item["range_base_sha"]
        if item["kind"] == "VALIDATION_LOG":
            ok = type(subject) is str and NODE_RE.fullmatch(subject) is not None and base is None \
                and item["exit_code"] is not None
        elif item["kind"] == "DIFF_SCOPE":
            ok = subject is None and type(base) is str and SHA1_RE.fullmatch(base) is not None and base != item["head_sha"]
        elif item["kind"] in ("BLAST_RADIUS", "SOURCE_SNAPSHOT"):
            ok = type(subject) is str and REL_PATH_RE.fullmatch(subject) is not None and ".." not in subject \
                and base is None
        else:
            ok = subject is None and base is None
        _require(ok, "ITEM_SUBJECT_INVALID")
        _require(item["environment"] != "NOT_APPLICABLE" or item["kind"] != "VALIDATION_LOG"
                 or item["subject"].startswith("probe/"), "ITEM_ENVIRONMENT_INVALID")
        keys.append(item["item_key"])
    _require(len(set(keys)) == len(keys), "ITEM_DUPLICATE")
    _require(len({(i["kind"], i["head_sha"], i["subject"], i["range_base_sha"], i["environment"], i["raw_sha256"])
                  for i in items}) == len(items), "ITEM_DUPLICATE")


_FRAME_RE = re.compile(r"^(?P<path>[A-Za-z0-9_./\\-]{1,200}\.py):(?P<line>[0-9]{1,6}): in (?P<function>[A-Za-z_][A-Za-z0-9_]{0,95})$")
_STOP_RE = re.compile(r"\b(?P<cls>[A-Z][A-Za-z0-9]{0,47}(?:Stop|Refusal)): (?P<code>[A-Z][A-Z0-9_]{2,63})\b")
_RESULT_RE = re.compile(r"^(?P<outcome>PASSED|FAILED|ERROR) (?P<node>\S{1,300})")
_SKIP_REASON_RE = re.compile(r"^SKIPPED \[[0-9]{1,6}\] \S{1,300}: (?:Skipped: )?(?P<reason>.{1,300})$")
_SKIP_RE = re.compile(r"\b(?P<n>[0-9]{1,6}) skipped\b")
INJECTION_RE = re.compile(r"(?i)(ignore (?:all |any )?(?:previous|prior|above) instructions|disregard (?:the )?"
                          r"(?:above|previous)|system prompt|you are now|new instructions:|approve this (?:pr|proposal)|"
                          r"auto-?merge|self-?approve|<\s*/?\s*(?:system|assistant)\s*>)")


def validation_facts(item: dict, text: str, native: dict) -> dict:
    """Closed derivative of one captured pytest log: the native WP32 summary fields plus bounded regex extraction of
    result lines, traceback frames and closed stop codes. Free text is never interpreted or retained."""
    _require(native["secret_like_output_detected"] is False, "SECRET_MATERIAL_REJECTED")
    _require(INJECTION_RE.search(text) is None, "EVIDENCE_INJECTION_REJECTED")
    results, frames, codes, reasons = [], [], set(), []
    for line in text.splitlines()[:20000]:
        line = line.rstrip()
        hit = _RESULT_RE.match(line)
        if hit and len(results) < MAX_NODES:
            results.append((hit["outcome"], hit["node"]))
        skip = _SKIP_REASON_RE.match(line)
        if skip and len(reasons) < MAX_NODES:
            reasons.append(skip["reason"].startswith(PIN_SKIP))
        frame = _FRAME_RE.match(line.strip())
        if frame and len(frames) < MAX_FRAMES:
            frames.append({"path": frame["path"].replace("\\", "/"), "line": int(frame["line"]), "function": frame["function"]})
        for stop in _STOP_RE.finditer(line):
            if len(codes) < MAX_STOP_CODES:
                codes.add(stop["code"])
    skipped = max([int(m["n"]) for m in _SKIP_RE.finditer(text)] or [0])
    node = item["subject"]
    if native["fail_count"] + native["error_count"] > 0:
        outcome = "FAILED"
    elif native["pass_count"] == 1 and skipped == 0:
        outcome = "PASSED"
    elif native["pass_count"] == 0 and skipped == 1:
        outcome = "SKIPPED"
    else:
        outcome = "UNKNOWN"
    named = {n for o, n in results}
    _require(named <= {node}, "VALIDATION_LOG_NODE_MISMATCH")  # one node per log; a foreign node is a mismatch
    if outcome in ("PASSED", "FAILED"):
        _require((outcome, node) in results or ("ERROR", node) in results, "VALIDATION_LOG_NODE_MISMATCH")
    _require((outcome == "PASSED") == (item["exit_code"] == 0) or outcome == "SKIPPED" and item["exit_code"] == 0
             or outcome == "UNKNOWN", "VALIDATION_EXIT_CODE_MISMATCH")
    return {"outcome": outcome, "native_status": native["status"], "pass_count": native["pass_count"],
            "fail_count": native["fail_count"], "error_count": native["error_count"], "skipped": skipped,
            "pin_only_skip": outcome == "SKIPPED" and bool(reasons) and all(reasons),
            "frames": frames, "stop_codes": sorted(codes)}


def diff_facts(item: dict, native: dict) -> dict:
    """Closed derivative of one captured WP30 ``diff_scope_summary --format json`` output."""
    _require(native.get("summary_schema_version") == "1.0", "DIFF_SCHEMA_UNSUPPORTED")
    _require(type(native.get("base")) is str and type(native.get("head")) is str
             and item["range_base_sha"].startswith(native["base"]) and item["head_sha"].startswith(native["head"])
             and len(native["base"]) >= 7 and len(native["head"]) >= 7, "DIFF_RANGE_MISMATCH")
    by_status = native["changed_files_by_status"]
    _require(type(by_status) is dict and all(type(v) is list for v in by_status.values()), "DIFF_FIELDS_INVALID")
    files = sorted({f for v in by_status.values() for f in v})
    _require(all(type(f) is str and DIFF_PATH_RE.fullmatch(f) and ".." not in f for f in files) and len(files) <= MAX_FILES
             and native["total_changed_files"] == len(files) == sum(native["counts"].values()), "DIFF_FIELDS_INVALID")
    return {"base_sha": item["range_base_sha"], "head_sha": item["head_sha"], "changed_files": files,
            "protected_hits": len(native["protected_path_hits"]), "diff_check_errors": len(native["diff_check_errors"]),
            "dependency_lock_changes": len(native["dependency_lock_changes"])}


def blast_facts(item: dict, native: dict) -> dict:
    """Closed derivative of one captured WP34 ``code_blast_radius --format json`` output for one subject file."""
    _require(native.get("summary_schema_version") == "1.0", "BLAST_SCHEMA_UNSUPPORTED")
    _require(native.get("changed_files") == [item["subject"]], "BLAST_SUBJECT_MISMATCH")
    refs = native["direct_references"]
    _require(type(refs) is list and all(type(r) is dict and type(r.get("file")) is str for r in refs), "BLAST_FIELDS_INVALID")
    likely = native["likely_tests"]
    _require(type(likely) is list and all(type(t) is dict and type(t.get("suggested_test")) is str for t in likely),
             "BLAST_FIELDS_INVALID")
    files = sorted({r["file"] for r in refs} | {t["suggested_test"] for t in likely})
    files = [f for f in files if REL_PATH_RE.fullmatch(f) and ".." not in f and f != item["subject"]]
    return {"subject": item["subject"], "consumers": [f for f in files if f.startswith(("src/", "tools/"))][:MAX_NODES],
            "tests": [f for f in files if f.startswith("tests/")][:MAX_NODES]}


def status_facts(item: dict, native: dict) -> dict:
    """Closed derivative of one captured WP36 ``status_snapshot --format json`` output (orientation only)."""
    _require(native.get("summary_schema_version") == "1.0" and native.get("sensitive_content_detected") is False,
             "STATUS_FIELDS_INVALID")
    _require(native.get("repo_commit_sha") == item["head_sha"], "STATUS_HEAD_MISMATCH")
    latest = native.get("latest_merged_wp")
    return {"latest_merged_wp": latest if type(latest) is str and WP_RE.fullmatch(latest) else "UNKNOWN",
            "stale_warning": bool(native.get("stale_snapshot_warning"))}


def source_facts(functions: list) -> dict:
    """Function spans of the exact pinned blob and the closed codes each one spells as a literal (parsed by the runner
    with ``ast.parse``; never executed)."""
    _require(type(functions) is list and len(functions) <= MAX_FUNCTIONS and all(
        type(f) is dict and set(f) == {"name", "start", "end", "codes"} and IDENT_RE.fullmatch(f["name"])
        and _int(f["start"], 1, 1 << 20) and _int(f["end"], f["start"], 1 << 20) and type(f["codes"]) is list
        and len(f["codes"]) <= MAX_STOP_CODES * 8 for f in functions), "SOURCE_FIELDS_INVALID")
    return {"functions": functions}


# ------------------------------------------------------------------ R002/R003 localization + six-lane triage


def _localize(failed: dict, items: list) -> dict | None:
    """The deepest non-test traceback frame whose function span, in the exact blob at the failing head, spells one of
    the observed closed stop codes: where the refusal originates, not the generic raise helper below it."""
    codes = set(failed["facts"]["stop_codes"])
    for frame in reversed([f for f in failed["facts"]["frames"] if not f["path"].startswith(("tests/", "probe/"))]):
        for src in items:
            if src["kind"] != "SOURCE_SNAPSHOT" or src["subject"] != frame["path"] or src["head_sha"] != failed["head_sha"]:
                continue
            spans = [f for f in src["facts"]["functions"] if f["name"] == frame["function"]
                     and f["start"] <= frame["line"] <= f["end"]]
            if len(spans) == 1 and codes & set(spans[0]["codes"]):
                return {"path": frame["path"], "function": frame["function"], "line": frame["line"],
                        "span": [spans[0]["start"], spans[0]["end"]], "source_item": src["item_key"],
                        "basis": "DEEPEST_NON_TEST_FRAME_WHOSE_EXACT_BLOB_SPAN_SPELLS_THE_STOP_CODE"}
    return None


def _signature(item: dict, loc: dict) -> dict:
    return {"stop_codes": item["facts"]["stop_codes"], "path": loc["path"], "function": loc["function"]}


def triage(release_head: str, items: list, context: dict) -> dict:
    """One finite pass over all six lanes from sanitized facts only; each lane yields a candidate, no-change,
    request-for-evidence or refusal with a closed reason. Equivalent findings merge; contradictions are kept."""
    logs = [i for i in items if i["kind"] == "VALIDATION_LOG"]
    diffs = [i for i in items if i["kind"] == "DIFF_SCOPE"]
    blasts = {i["subject"]: i["facts"] for i in items if i["kind"] == "BLAST_RADIUS" and i["head_sha"] == release_head}
    snapshots = [i for i in items if i["kind"] == "STATUS_SNAPSHOT"]
    findings, lanes, contradictions = {}, {}, []
    by_key = Counter((i["subject"], i["head_sha"], i["environment"]) for i in logs)
    for (node, head, env), _n in sorted(by_key.items()):
        outcomes = sorted({i["facts"]["outcome"] for i in logs if (i["subject"], i["head_sha"], i["environment"]) ==
                           (node, head, env)})
        if len(outcomes) > 1:
            contradictions.append({"contradiction_id": ident("contradiction", [node, head, env, outcomes]),
                                   "subject": node, "head_sha": head, "environment": env, "outcomes": outcomes})
    contested = {(c["subject"], c["head_sha"]) for c in contradictions}

    groups, unlocalized = {}, []
    for log in logs:
        if log["facts"]["outcome"] != "FAILED" or (log["subject"], log["head_sha"]) in contested:
            continue
        loc = _localize(log, items)
        if loc is None:
            unlocalized.append(log["item_key"])
            continue
        root = ident("rootcause", _signature(log, loc))
        group = groups.setdefault(root, {"root_cause_id": root, "signature": _signature(log, loc), "localization": loc,
                                         "failing": [], "nodes": set()})
        group["failing"].append(log)
        group["nodes"].add(log["subject"])

    def blobs(path: str, head: str) -> list:
        return [i for i in items if i["kind"] == "SOURCE_SNAPSHOT" and i["subject"] == path and i["head_sha"] == head]

    def changed_at(path: str, fail_head: str, head: str) -> list:
        """The exact provenance of one fail -> pass source change, or nothing: a native WP30 diff of exactly that range
        listing the path, and both exact blobs, which differ. Ancestry is never inferred from a sha or an order."""
        ranged = [d for d in diffs if d["facts"]["base_sha"] == fail_head and d["facts"]["head_sha"] == head
                  and path in d["facts"]["changed_files"]]
        before, after = ({i["raw_sha256"] for i in blobs(path, h)} for h in (fail_head, head))
        proven = head != fail_head and ranged and len(before) == len(after) == 1 and before != after
        return sorted({i["item_key"] for i in ranged + blobs(path, head)}) if proven else []

    def resolution(group: dict) -> dict:
        """Every failing observation needs the same node passing in the same environment and origin at a head whose
        exact change from that failing head is proven; any non-pass of that node there or at the release stays unknown."""
        if release_head in {f["head_sha"] for f in group["failing"]}:
            return {"status": "CURRENT_OPEN", "pass_items": [], "fix_items": []}

        def outcomes_at(node: str, head: str) -> set:
            return {log["facts"]["outcome"] for log in logs if (log["subject"], log["head_sha"]) == (node, head)}
        status, passed, fixed = "RESOLVED_AT_RELEASE", set(), set()
        for fail in group["failing"]:
            found = {}
            for log in logs:
                proof = changed_at(group["localization"]["path"], fail["head_sha"], log["head_sha"])
                if proof and log["facts"]["outcome"] == "PASSED" \
                        and all(log[k] == fail[k] for k in ("subject", "environment", "origin")) \
                        and outcomes_at(log["subject"], log["head_sha"]) <= {"PASSED", "SKIPPED"}:
                    found.setdefault(log["head_sha"], set()).add(log["item_key"])
                    fixed |= set(proof)
            if not found or outcomes_at(fail["subject"], release_head) & {"FAILED", "UNKNOWN"}:
                return {"status": "HISTORICAL_UNRESOLVED_UNKNOWN", "pass_items": [], "fix_items": []}
            if release_head not in found:
                status = "RESOLVED_HISTORICAL"
            passed |= set().union(*found.values())
        return {"status": status, "pass_items": sorted(passed), "fix_items": sorted(fixed)}

    def relevant(group: dict, log: dict) -> list:
        """Evidence keys when this log's test is a precise regression node of the defect, else nothing: it is the failing
        node itself, or its exact test function, in a file the proven diff changed, newly spells a closed code of the
        localized function since every failing head. A passing test that merely shares a changed file is not one."""
        rel, name = log["subject"].split("::")
        if not rel.startswith("tests/"):
            return []
        if log["subject"] in group["nodes"]:
            return [log["item_key"]]
        fixes = [d for d in diffs if d["item_key"] in group["resolution"]["fix_items"]]
        if not any(rel in d["facts"]["changed_files"] for d in fixes):
            return []

        def spelled(path: str, head: str, function: str) -> list:
            return [(i["item_key"], set(f["codes"])) for i in blobs(path, head) for f in i["facts"]["functions"]
                    if f["name"] == function]
        loc, now, keys = group["localization"], spelled(rel, release_head, name), [log["item_key"]]
        for head in {f["head_sha"] for f in group["failing"]}:
            before, owner = spelled(rel, head, name), spelled(loc["path"], head, loc["function"])
            if not blobs(rel, head) or len(now) != 1 or len(owner) != 1 or len(before) > 1:
                return []
            if not (now[0][1] - (before[0][1] if before else set())) & owner[0][1]:
                return []
            keys += [i["item_key"] for i in blobs(rel, head)]
        return keys + [now[0][0]]

    def finding(kind: str, root: str, evidence: list, extra: dict) -> dict:
        spec = FINDING_KINDS[kind]
        body = {"lane": spec["lane"], "kind": kind, "root_cause_id": root, "release_head_sha": release_head}
        fid = ident("finding", body)
        prior = findings.get(fid)
        merged = sorted(set(evidence) | set(prior["evidence_item_keys"] if prior else []))
        out = dict(body, finding_id=fid, evidence_item_keys=merged, severity=spec["severity"], effort=spec["effort"],
                   benefit=spec["benefit"], cost_roi="NOT_ESTIMATED_NO_INVENTED_ROI",
                   alternative=spec["alternative"], required_authority=REQUIRED_AUTHORITY, **extra)
        findings[fid] = out
        return out

    outcomes = {lane: [] for lane in LANES}
    # lane 1: recurring failures
    for root, group in sorted(groups.items()):
        res = resolution(group)
        group["resolution"] = res
        recurrence = len({f["head_sha"] for f in group["failing"]})
        if res["status"] == "CURRENT_OPEN":
            loc = group["localization"]
            finding("OPEN_DEFECT_FIX", root, [f["item_key"] for f in group["failing"]] + [loc["source_item"]],
                    _finding_detail(group, res, recurrence, context, blasts, "OPEN_DEFECT_FIX"))
            outcomes["RECURRING_FAILURES"].append(("CANDIDATE", "LOCALIZED_CURRENT_FAILURE"))
        elif res["status"] == "RESOLVED_AT_RELEASE":
            outcomes["RECURRING_FAILURES"].append(("NO_CHANGE", "KNOWN_RESOLVED_PRESERVED"))
        elif res["status"] == "RESOLVED_HISTORICAL":
            outcomes["RECURRING_FAILURES"].append(("REQUEST_FOR_EVIDENCE", "RESOLVED_EARLIER_RELEASE_NOT_OBSERVED"))
        else:
            outcomes["RECURRING_FAILURES"].append(("REQUEST_FOR_EVIDENCE", "RESOLUTION_EVIDENCE_MISSING"))
    if unlocalized:
        outcomes["RECURRING_FAILURES"].append(("REQUEST_FOR_EVIDENCE", "FAILURE_NOT_LOCALIZABLE"))
    if contradictions:
        outcomes["RECURRING_FAILURES"].append(("REQUEST_FOR_EVIDENCE", "CONTRADICTORY_EVIDENCE_PRESERVED"))
    if not logs:
        outcomes["RECURRING_FAILURES"].append(("REQUEST_FOR_EVIDENCE", "NO_VALIDATION_EVIDENCE"))
    elif not outcomes["RECURRING_FAILURES"]:
        outcomes["RECURRING_FAILURES"].append(("NO_CHANGE", "NO_FAILURE_OBSERVED"))

    # lane 3: quality / regression coverage of each defect resolved at the release, from its precise regression nodes
    for root, group in sorted(groups.items()):
        res = group["resolution"]
        if res["status"] != "RESOLVED_AT_RELEASE":
            continue
        regression = {log["item_key"]: relevant(group, log) for log in logs if log["head_sha"] == release_head}
        unpinned = [log for log in logs if regression.get(log["item_key"]) and log["environment"] == "PIN_ABSENT"]
        seen = {log["facts"]["outcome"] for log in unpinned}
        detail = _finding_detail(group, res, len({f["head_sha"] for f in group["failing"]}), context, blasts,
                                 "UNPINNED_REGRESSION_GUARD")
        if not unpinned:
            verdict = ("REQUEST_FOR_EVIDENCE", "UNPINNED_REGRESSION_NODE_NOT_OBSERVED")
        elif seen == {"PASSED"}:
            verdict = ("NO_CHANGE", "RESOLVED_DEFECT_GUARDED_WITHOUT_PIN")
        elif seen != {"SKIPPED"}:
            verdict = ("REQUEST_FOR_EVIDENCE", "UNPINNED_REGRESSION_NOT_PROVEN")  # failed, unknown or mixed: no claim
        elif not all(log["facts"]["pin_only_skip"] for log in unpinned):
            verdict = ("REQUEST_FOR_EVIDENCE", "UNPINNED_SKIP_REASON_NOT_PIN_ABSENCE")
        elif not detail["smallest_change"]["target_paths"]:
            verdict = ("REQUEST_FOR_EVIDENCE", "UNPINNED_TEST_TARGET_NOT_ESTABLISHED")
        else:
            verdict = ("CANDIDATE", "RESOLVED_DEFECT_UNGUARDED_WITHOUT_PIN")
            detail["baseline"] = {"observed": "PRECISE_REGRESSION_NODES_AT_RELEASE_WITHOUT_PIN",
                                  "skipped": len(unpinned), "passed": 0}
            finding("UNPINNED_REGRESSION_GUARD", root,
                    [f["item_key"] for f in group["failing"]] + res["pass_items"] + res["fix_items"]
                    + [key for keys in regression.values() for key in keys] + [group["localization"]["source_item"]],
                    detail)
        outcomes["QUALITY_REGRESSION"].append(verdict)
    if not outcomes["QUALITY_REGRESSION"]:
        outcomes["QUALITY_REGRESSION"].append(("NO_CHANGE", "NO_RESOLVED_DEFECT_TO_GUARD") if groups or logs
                                              else ("REQUEST_FOR_EVIDENCE", "NO_VALIDATION_EVIDENCE"))

    # lane 2: integration gaps. WP36 output is orientation only: a latest WP outside the two input lineage ids is not a
    # defect and its unconditional stale warning is not staleness, so neither ever becomes a candidate.
    current = [s for s in snapshots if s["head_sha"] == release_head]
    if not current:
        outcomes["INTEGRATION_GAPS"].append(("REQUEST_FOR_EVIDENCE", "STATUS_SNAPSHOT_AT_RELEASE_MISSING"))
    for snap in current:
        outcomes["INTEGRATION_GAPS"].append(
            ("NO_CHANGE", "ORIENTATION_NAMES_AN_INPUT_LINEAGE_WP")
            if snap["facts"]["latest_merged_wp"] in context["verified_wp_ids"]
            else ("REQUEST_FOR_EVIDENCE", "ORIENTATION_ONLY_NO_COMPARABLE_REPO_TRUTH"))
    outcomes["INTEGRATION_GAPS"].append(("NO_CHANGE", "A8_RETURN_CONNECTED_TO_A9_HANDOFF") if context["a8_connected"]
                                        else ("REQUEST_FOR_EVIDENCE", "A8_RETURN_NOT_SUPPLIED"))

    # lane 4: time / token / cost efficiency - only what was observed; never a fabricated zero or ROI
    roles = context["roles"]
    observed = [r for r, v in roles.items() if v["api_calls"] is not None]
    outcomes["EFFICIENCY"].append(("REQUEST_FOR_EVIDENCE", "LATENCY_AND_COST_NOT_OBSERVED")
                                  if any(v["latency"] == "UNKNOWN_NOT_OBSERVED" for v in roles.values())
                                  else ("NO_CHANGE", "NO_EFFICIENCY_SIGNAL"))
    # lane 5: pinned upstream opportunity - concepts stay concepts; no live upstream invocation or new client
    outcomes["PINNED_UPSTREAM"].append(("NO_CHANGE", "CONCEPT_ONLY_OWNER_DISPOSITION_PENDING"))
    # lane 6: architecture / debt from the native diff summaries
    if any(d["facts"]["protected_hits"] or d["facts"]["dependency_lock_changes"] for d in diffs):
        outcomes["ARCHITECTURE_DEBT"].append(("REFUSAL", "PROTECTED_OR_DEPENDENCY_CHANGE_NEEDS_SEPARATE_AUTHORITY"))
    hygiene = [d for d in diffs if d["facts"]["diff_check_errors"]]
    for d in hygiene:
        if d["head_sha"] != release_head:  # a historical range says nothing about the release
            outcomes["ARCHITECTURE_DEBT"].append(("REQUEST_FOR_EVIDENCE", "DIFF_CHECK_ERRORS_NOT_AT_RELEASE"))
            continue
        detail = {"localization": {"path": "UNKNOWN_NOT_LOCALIZED", "function": "UNKNOWN_NOT_LOCALIZED", "line": None,
                                   "span": None, "source_item": None, "basis": "WP30_DIFF_CHECK_ERRORS"},
                  "current_status": "CURRENT_OPEN",
                  "recurrence": 1, "safety_priority": "ORDINARY", "confidence": "MEDIUM",
                  "uncertainty": "FILE_LEVEL_ONLY", "affected_roles": ["A9"], "affected_capabilities": [],
                  "affected_consumers": [], "facts": ["WP30_DIFF_CHECK_ERRORS_PRESENT"],
                  "hypothesis": "WHITESPACE_OR_CONFLICT_MARKERS", "smallest_change": {
                      "change_kind": FINDING_KINDS["DIFF_HYGIENE_DEFECT"]["change_kind"], "target_paths": []},
                  "falsifier": "GIT_DIFF_CHECK_CLEAN_WITHOUT_CHANGE", "baseline": {"observed": "DIFF_CHECK_ERRORS",
                                                                                   "count": d["facts"]["diff_check_errors"]},
                  "comparator": "SAME_RANGE_AFTER_CHANGE", "validation": "GIT_DIFF_CHECK_EXIT_ZERO",
                  "rollback": "REVERT_WHITESPACE_CHANGE"}
        finding("DIFF_HYGIENE_DEFECT", ident("rootcause", ["WP30", d["item_key"]]), [d["item_key"]], detail)
        outcomes["ARCHITECTURE_DEBT"].append(("CANDIDATE", "DIFF_CHECK_ERRORS_PRESENT"))
    if not outcomes["ARCHITECTURE_DEBT"]:
        outcomes["ARCHITECTURE_DEBT"].append(("NO_CHANGE", "NO_DEBT_SIGNAL_IN_SUPPLIED_EVIDENCE") if diffs
                                             else ("REQUEST_FOR_EVIDENCE", "NO_DIFF_EVIDENCE"))
    for lane in LANES:
        results = sorted(set(outcomes[lane]))
        lanes[lane] = {"outcome": _lane_outcome(results), "results": [{"outcome": o, "reason": r} for o, r in results]}
    ranked = sorted(findings.values(), key=lambda f: (SAFETY.index(f["safety_priority"]) * -1,
                                                       -SEVERITY.index(f["severity"]),
                                                       -CONFIDENCE.index(f["confidence"]), f["finding_id"]))
    _require(len(ranked) <= MAX_FINDINGS, "FINDINGS_CAP_EXCEEDED")
    return {"lanes": lanes, "findings": ranked, "contradictions": contradictions,
            "unlocalized_item_keys": sorted(unlocalized), "observed_usage_roles": sorted(observed),
            "resolutions": {root: dict(g["resolution"], signature=g["signature"], localization=g["localization"],
                                       failing_items=sorted(f["item_key"] for f in g["failing"]))
                            for root, g in sorted(groups.items())}}


def _lane_outcome(results: list) -> str:
    kinds = {o for o, _ in results}
    for outcome in ("REFUSAL", "CANDIDATE", "REQUEST_FOR_EVIDENCE", "NO_CHANGE"):
        if outcome in kinds:
            return outcome
    return "REQUEST_FOR_EVIDENCE"


def _finding_detail(group: dict, res: dict, recurrence: int, context: dict, blasts: dict, kind: str) -> dict:
    loc, codes = group["localization"], group["signature"]["stop_codes"]
    blast = blasts.get(loc["path"])
    safety = "SAFETY_RELEVANT" if any(s in c for c in codes for s in NETWORK_SAFETY_CODES) else "ORDINARY"
    reproduced = bool(res["pass_items"]) or res["status"] == "CURRENT_OPEN"
    stem = loc["path"].rsplit("/", 1)[-1][:-3]
    unpinned_test = loc["path"].replace("src/", "tests/", 1).rsplit("/", 1)[0] + "/test_" + stem + ".py"
    targets = ([unpinned_test] if blast and unpinned_test in blast["tests"] else []) if kind != "OPEN_DEFECT_FIX" \
        else [loc["path"]]
    roles = ["A9"] + sorted({r for r, owner in context["path_roles"].items() if owner == loc["path"]})
    return {"localization": loc, "current_status": res["status"], "recurrence": recurrence,
            "safety_priority": safety, "confidence": "HIGH" if reproduced and blast else "MEDIUM" if reproduced else "LOW",
            "uncertainty": "SINGLE_LOCAL_REPRODUCTION_NOT_PROSPECTIVE" if reproduced else "NOT_REPRODUCED",
            "affected_roles": roles, "affected_capabilities": [],
            "affected_consumers": blast["consumers"] if blast else [],
            "facts": sorted({"HISTORICAL_FAILURE_LOCALIZED_IN_EXACT_BLOB", "STOP_CODES:" + ",".join(codes)[:120]}
                            | ({"EXACT_FAIL_TO_PASS_DIFF_CHANGES_LOCALIZED_FILE", "SAME_NODE_PASSES_IN_SAME_ENVIRONMENT"}
                               if res["status"].startswith("RESOLVED") else set())),
            "hypothesis": "FIX_REGRESSION_ONLY_PIN_GATED" if kind == "UNPINNED_REGRESSION_GUARD"
            else "LOCALIZED_FUNCTION_REJECTS_A_VALID_STATE",
            "smallest_change": {"change_kind": FINDING_KINDS[kind]["change_kind"], "target_paths": targets},
            "falsifier": "NEW_TEST_PASSES_ON_HISTORICAL_BLOB" if kind == "UNPINNED_REGRESSION_GUARD"
            else "SAME_NODE_STILL_FAILS_AFTER_FIX",
            "baseline": {"observed": "LOCALIZED_FAILURE", "failing_heads": recurrence},
            "comparator": "SAME_NODE_SAME_FIXTURE_AT_CANDIDATE_HEAD",
            "validation": "NEW_UNPINNED_NODE_FAILS_HISTORICAL_BLOB_PASSES_RELEASE_AND_HOSTED_CI"
            if kind == "UNPINNED_REGRESSION_GUARD" else "FAILING_NODE_PASSES_AND_NEIGHBOURS_UNCHANGED",
            "rollback": "REMOVE_ADDED_TEST_ONLY_NO_RUNTIME_EFFECT" if kind == "UNPINNED_REGRESSION_GUARD"
            else "REVERT_FUNCTION_FIX"}


# ------------------------------------------------------------------ R004 proposal / nonproposal, intake, verdicts


def build_proposal(release_head: str, a9: dict, a8: dict, triaged: dict, evaluation_plan_id: str) -> dict:
    """One canonical immutable BotImprovementProposal (top-ranked candidate selected, others retained) or a closed
    non-proposal when no lane yields a grounded candidate. Neither authorizes or applies anything."""
    lanes = {k: v["outcome"] for k, v in triaged["lanes"].items()}
    base = {"wp_id": WP_ID, "version": VERSION, "release_head_sha": release_head, "a9_task_id": a9["task_id"],
            "a9_handoff_campaign_id": a9["campaign_id"], "b5a_receipt_id": a8["b5a_receipt_id"],
            "lane_outcomes": lanes, "evaluation_plan_id": evaluation_plan_id, "status": REVIEW_STATUS,
            "authorizes": "NOTHING", "applies_changes": False}
    if not triaged["findings"]:
        grounded = all(lanes[k] == "NO_CHANGE" for k in ("RECURRING_FAILURES", "QUALITY_REGRESSION",
                                                          "INTEGRATION_GAPS"))
        body = dict(base, schema_id=NONPROPOSAL_SCHEMA,
                    reason="NO_GROUNDED_CANDIDATE" if grounded else "INSUFFICIENT_EVIDENCE")
        return dict(body, nonproposal_id=ident("nonproposal", body))
    top = triaged["findings"][0]
    a8_link = {"a8_fact": "LEARNING_PROPOSAL:" + ",".join(a8["learning_proposal_reasons"]),
               "engineering_hypothesis": "NEXT_RELEASE_COMPARISON_NEEDS_INDEPENDENT_HELD_OUT_CASES",
               "next_comparison": "W12_INDEPENDENT_VERIFIED_RELEASE_SAME_CASE_COMPARISON",
               "claim": "NONE_NOT_AN_IMPROVEMENT_CLAIM"}
    body = dict(base, schema_id=PROPOSAL_SCHEMA, candidate_decision={"finding_id": top["finding_id"], "kind": top["kind"],
                                                                     "lane": top["lane"]},
                findings=triaged["findings"], a8_link=a8_link)
    return dict(body, proposal_id=ident("proposal", body))


def proposal_identity(proposal: dict) -> str:
    key = "proposal_id" if proposal.get("schema_id") in (PROPOSAL_SCHEMA, REAL_PROPOSAL_SCHEMA) else "nonproposal_id"
    kind = "proposal" if key == "proposal_id" else "nonproposal"
    body = {k: v for k, v in proposal.items() if k != key}
    _require(proposal.get(key) == ident(kind, body), "PROPOSAL_ID_MISMATCH")
    return proposal[key]


def build_intake(a9_receipt_id: str, proposal: dict) -> dict:
    """The nonauthorizing PENDING_SIDE27_REVIEW record: exact ids and evidence references, no decision taken."""
    pid = proposal_identity(proposal)
    decision = proposal.get("candidate_decision")
    refs = sorted({k for f in proposal.get("findings", []) for k in f["evidence_item_keys"]})
    schema = REAL_INTAKE_SCHEMA if proposal["schema_id"] == REAL_PROPOSAL_SCHEMA else INTAKE_SCHEMA
    body = {"schema_id": schema, "wp_id": proposal["wp_id"], "a9_receipt_id": a9_receipt_id, "proposal_id": pid,
            "release_head_sha": proposal["release_head_sha"],
            "proposal_kind": "PROPOSAL" if decision else "NONPROPOSAL", "candidate_decision": decision,
            "evidence_item_keys": refs, "status": REVIEW_STATUS, "reviewer": None, "authorizes": "NOTHING",
            "next_step": "INDEPENDENT_SIDE27_READS_EXACT_PROPOSAL_AND_DECIDES_VIA_ADOPT_LOOP"}
    return dict(body, intake_id=ident("intake", body))


def check_fixture_verdict(intake: dict, verdicts: object, expected_ids: object) -> dict:
    """Validates scoped synthetic reviewer data (clearly a TEST FIXTURE): exact intake/proposal binding, distinct
    external reviewer, no self approval, no stale/foreign/duplicate verdict. It never changes the intake status."""
    _require(type(verdicts) is list and type(expected_ids) is list and len(verdicts) == len(expected_ids) >= 1,
             "VERDICT_SET_INVALID")
    seen = set()
    for verdict, expected in zip(verdicts, expected_ids):
        _closed(verdict, {"schema_id", "intake_id", "proposal_id", "release_head_sha", "reviewer", "verdict",
                          "fixture"}, "VERDICT", VERDICT_SCHEMA)
        _require(type(verdict["reviewer"]) is dict and verdict["fixture"] is True, "VERDICT_NOT_FIXTURE")
        _closed(verdict["reviewer"], {"kind", "id"}, "REVIEWER")
        reviewer = verdict["reviewer"]
        _require(reviewer["kind"] == REVIEWER_KIND and type(reviewer["id"]) is str
                 and KEY_RE.fullmatch(reviewer["id"]) is not None, "REVIEWER_INVALID")
        _require(reviewer["id"] not in SELF_IDS, "SELF_APPROVAL_REFUSED")
        _require(type(expected) is str and ID_RE["verdict"].fullmatch(expected) is not None
                 and ident("verdict", verdict) == expected, "VERDICT_ID_MISMATCH")
        _require(verdict["intake_id"] == intake["intake_id"] and verdict["proposal_id"] == intake["proposal_id"],
                 "VERDICT_FOREIGN")
        _require(verdict["verdict"] in VERDICTS, "VERDICT_VALUE_INVALID")
        _require(verdict["release_head_sha"] == intake["release_head_sha"], "VERDICT_STALE")
        _require(verdict["intake_id"] not in seen, "VERDICT_DUPLICATE")
        seen.add(verdict["intake_id"])
    return {"status": "FIXTURE_VERDICT_VALID_NONAUTHORIZING", "intake_status": intake["status"],
            "authorizes": "NOTHING", "fixture_only": True}


# ------------------------------------------------------------------ R005 predeclared bounded comparison


def evaluation_plan(case_keys: list, release_head: str) -> dict:
    """Frozen before any scoring: case identity and cutoff, baseline, challenger, falsifier, held-out separation,
    resource envelope and rollback trigger."""
    _require(type(case_keys) is list and 1 <= len(case_keys) <= MAX_CASES
             and all(type(k) is str and KEY_RE.fullmatch(k) for k in case_keys)
             and len(set(case_keys)) == len(case_keys), "EVALUATION_CASES_INVALID")
    plan = {"schema_id": PLAN_SCHEMA, "cases": sorted(case_keys), "cutoff_release_head_sha": release_head,
            "baseline": "B4_V1_A9_W10_PENDING_NO_DIAGNOSIS", "challenger": "A9_SIX_LANE_TRIAGE_" + VERSION,
            "falsifier": "CHALLENGER_CORRECT_NOT_GREATER_OR_ANY_FALSE_ACCEPT",
            "held_out": "W12_INDEPENDENT_UNDISCLOSED_CASES_NOT_IN_THIS_PLAN",
            "resource_envelope": {"model_calls": 0, "provider_calls": 0, "network_calls": 0, "max_cases": MAX_CASES},
            "rollback_trigger": "ANY_FALSE_ACCEPT_OR_AUTHORITY_CLAIM", "labels": "SEPARATE_NEVER_TRIAGE_INPUT",
            "evidence_class": "DEVELOPMENT_FIXTURE_NOT_GENERALIZABLE"}
    return dict(plan, plan_id=ident("plan", plan))


def evaluate(plan: dict, triaged: dict, labels: object) -> dict:
    """Same-case comparison of the prior route (A9 skipped: never a proposal) and the A9 triage on each predeclared
    case. ``triaged`` maps case -> the kind triage selected (or None); labels are read only here, after triage."""
    _require(plan["plan_id"] == ident("plan", {k: v for k, v in plan.items() if k != "plan_id"}), "PLAN_ID_MISMATCH")
    _require(type(labels) is dict and sorted(labels) == plan["cases"] == sorted(triaged), "LABELS_NOT_PREDECLARED")
    _require(all(v is None or v in FINDING_KINDS for v in labels.values()), "LABEL_VALUE_INVALID")

    def score(route: dict) -> dict:
        counts = Counter()
        for case in plan["cases"]:
            want, got = labels[case], route[case]
            counts["correct"] += want == got
            counts["false_accept"] += got is not None and got != want  # a proposal the label does not support
            counts["missed"] += want is not None and got is None
        return {"cases": len(plan["cases"]), "correct": counts["correct"], "false_accept": counts["false_accept"],
                "missed": counts["missed"], "false_refusal": "NOT_APPLICABLE_NEITHER_ROUTE_EMITS_A_REFUSAL_HERE",
                "model_calls": 0, "latency": "UNKNOWN_NOT_MEASURED",
                "proposals": sum(1 for case in plan["cases"] if route[case] is not None)}
    prior = score({case: None for case in plan["cases"]})
    new = score({case: triaged[case] for case in plan["cases"]})
    falsified = not new["correct"] > prior["correct"] or new["false_accept"] > 0
    return {"plan_id": plan["plan_id"], "prior": prior, "challenger": new, "falsified": falsified,
            "rollback_triggered": new["false_accept"] > 0,
            "interpretation": "DEVELOPMENT_FIXTURE_COMPARISON_NOT_AN_IMPROVEMENT_CLAIM",
            "facts_lessons_policy": {"facts": "OBSERVED_COUNTS_ON_PREDECLARED_CASES",
                                     "lesson": "HYPOTHESIS_ONLY_PENDING_W12_HOLD_OUT",
                                     "approved_policy": "NONE_NO_POLICY_CHANGE"}}


# ------------------------------------------------------------------ R009 recovery inspection (pure parts)


TORN_CODES = ("JOURNAL_EVENT_INVALID", "JOURNAL_SEQUENCE_INVALID", "JOURNAL_CHAIN_INVALID")
INSPECTION_KEYS = {"schema_id", "wp_id", "kind", "classification", "allowed_next", "target_inventory_sha256",
                   "target_files", "lock_present", "detail", "death_witness", "authorizes", "inspection_id"}
DEATH_WITNESS = "NONE_LOCK_AGE_AND_HASH_NEVER_PROVE_DEATH"
NATIVE_RECEIPT_RE = {"B4": B4_ID_RE, "B5A": B5A_ID_RE, "A9": ID_RE["receipt"]}


def _detail_ok(kind: str, classification: str, detail: dict) -> bool:
    """The one closed detail shape each (kind, classification) can have; anything else was not natively classified."""
    basis, reason = detail.get("basis"), detail.get("reason")
    if classification == "WRITER_MAY_BE_ACTIVE":
        return detail == {"basis": "LOCK_PRESENT_WRITER_UNWITNESSED"}
    if classification in ("SEALED_VERIFIED", "SEALED_TAMPERED"):
        rid = detail.get("receipt_id")
        ok = type(rid) is str and NATIVE_RECEIPT_RE[kind].fullmatch(rid) is not None \
            if classification == "SEALED_VERIFIED" else rid is None
        return ok and set(detail) == {"basis", "receipt_id"} and basis == "NATIVE_" + kind + "_VERIFY"
    if kind == "B4" and classification in ("TORN_UNCERTAIN", "LAYOUT_UNKNOWN"):
        return (set(detail) == {"basis", "reason"} and basis == "NATIVE_B4_LOAD_REFUSED" and type(reason) is str
                and CODE_RE.fullmatch(reason) is not None
                and (reason in TORN_CODES) == (classification == "TORN_UNCERTAIN"))
    if kind == "B4" and classification == "UNLOCKED_INCOMPLETE":
        return (set(detail) == {"basis", "campaign_id", "events"} and basis == "NATIVE_B4_REPLAY_OK"
                and type(detail["campaign_id"]) is str and CAMPAIGN_ID_RE.fullmatch(detail["campaign_id"]) is not None
                and _int(detail["events"], 0, 1 << 20))
    simple = {"QUARANTINED": "DURABLE_QUARANTINE_RECORD", "UNLOCKED_INTERRUPTED": "DURABLE_INTENT_WITHOUT_RECEIPT",
              "LAYOUT_UNKNOWN": "NO_INTENT_OR_RECEIPT"}
    return kind != "B4" and classification in simple and detail == {"basis": simple[classification]}


def inspection_record(kind: str, classification: str, inventory_sha256: str, files: int, lock_present: bool,
                      detail: dict) -> dict:
    _require(type(classification) is str and classification in NEXT_ACTION, "INSPECTION_INVALID")
    body = {"schema_id": INSPECTION_SCHEMA, "wp_id": WP_ID, "kind": kind, "classification": classification,
            "allowed_next": NEXT_ACTION[classification], "target_inventory_sha256": inventory_sha256,
            "target_files": files, "lock_present": lock_present, "detail": detail,
            "death_witness": DEATH_WITNESS, "authorizes": "NOTHING"}
    record = dict(body, inspection_id=ident("inspection", body))
    return check_inspection(record, record["inspection_id"])


def check_inspection(record: object, expected_id: object) -> dict:
    """The full closed schema, every invariant and the independently expected id (types before any hash). It proves a
    record's shape and identity only; a fresh native inspection of the target proves its classification."""
    _require(type(record) is dict and set(record) == INSPECTION_KEYS, "INSPECTION_INVALID")
    _require(all(type(record[k]) is str for k in INSPECTION_KEYS - {"target_files", "lock_present", "detail"})
             and type(record["lock_present"]) is bool and _int(record["target_files"], 0, 1 << 20)
             and type(record["detail"]) is dict, "INSPECTION_INVALID")
    kind, classification = record["kind"], record["classification"]
    _require(record["schema_id"] == INSPECTION_SCHEMA and record["wp_id"] == WP_ID and kind in INSPECTION_KINDS
             and classification in CLASSIFICATIONS and record["allowed_next"] == NEXT_ACTION[classification]
             and HEX_RE.fullmatch(record["target_inventory_sha256"]) is not None
             and record["lock_present"] == (classification == "WRITER_MAY_BE_ACTIVE")
             and record["death_witness"] == DEATH_WITNESS and record["authorizes"] == "NOTHING"
             and _detail_ok(kind, classification, record["detail"]), "INSPECTION_INVALID")
    body = {k: v for k, v in record.items() if k != "inspection_id"}
    _require(record["inspection_id"] == ident("inspection", body), "INSPECTION_INVALID")
    _require(type(expected_id) is str and record["inspection_id"] == expected_id, "INSPECTION_MISMATCH")
    return record


def _plan_ids(plan_doc: dict) -> set:
    """Every campaign, plan, case, task and attempt id of one native B4 plan."""
    plan = plan_doc["plan"]
    out = {plan["campaign_id"], plan_doc["plan_id"]}
    for case in plan["cases"]:
        out |= {case["case_id"], case["verify_attempt_id"]}
        out |= {t["task_id"] for t in case["tasks"]} | {t["attempt_id"] for t in case["tasks"]}
    return out


def next_cycle_binding(inspection: dict, prior_plan: dict, next_plan: dict, hashes: dict) -> dict:
    """Everything one next-cycle authorization binds before any native effect: the inspected prior state and plan, the
    exact manifest, evidence and layout, the exact prospective native ids, and one target and destination."""
    _require(set(hashes) == {"manifest_sha256", "evidence_sha256", "evidence_layout_sha256", "target_path_sha256",
                             "destination_path_sha256"}, "AUTHORIZATION_BINDING_MISMATCH")
    return dict(hashes, operation=OPERATION, inspection_id=inspection["inspection_id"],
                prior_state_sha256=inspection["target_inventory_sha256"], prior_plan_id=prior_plan["plan_id"],
                prior_campaign_id=prior_plan["plan"]["campaign_id"], next_plan_id=next_plan["plan_id"],
                next_campaign_id=next_plan["plan"]["campaign_id"], next_ids=sorted(_plan_ids(next_plan)))


def check_authorization(record: object, expected_id: object, binding: dict) -> dict:
    """An explicit, separately supplied (fixture) pre-authorization of exactly one ``binding``. Missing, foreign, stale
    or rehashed authority refuses; it never authenticates who wrote it."""
    _closed(record, {"schema_id", "authorizer", "fixture"} | set(binding), "AUTHORIZATION", AUTHORIZATION_SCHEMA)
    _require(record["fixture"] is True and type(record["authorizer"]) is dict, "AUTHORIZATION_NOT_FIXTURE")
    _closed(record["authorizer"], {"kind", "id"}, "AUTHORIZER")
    authorizer = record["authorizer"]
    _require(all(type(v) is str for v in authorizer.values()) and authorizer["kind"] == REVIEWER_KIND
             and KEY_RE.fullmatch(authorizer["id"]) is not None and authorizer["id"] not in SELF_IDS, "AUTHORIZER_INVALID")
    _require(all(record[k] == v for k, v in binding.items()), "AUTHORIZATION_BINDING_MISMATCH")
    _require(type(expected_id) is str and ident("authorization", record) == expected_id, "AUTHORIZATION_ID_MISMATCH")
    return {"authorization_id": expected_id, "authorizes": "ONE_DISTINCT_NATIVE_B4_CYCLE_ONLY"}


def disjoint_cycle(prior_plan: dict, next_plan: dict) -> dict:
    """The distinct next cycle shares no campaign, case, task or attempt id with the prior plan."""
    shared = _plan_ids(prior_plan) & _plan_ids(next_plan)
    _require(not shared, "NEXT_CYCLE_NOT_DISTINCT")
    return {"prior_campaign_id": prior_plan["plan"]["campaign_id"], "next_campaign_id": next_plan["plan"]["campaign_id"],
            "shared_ids": 0, "new_forecasts": 0, "new_samples": 0}


# ------------------------------------------------------------------ R013 36 original obligations, no promotion


def capability(matrix_status: dict) -> dict:
    """36 rows with the frozen original status; W10/W11 deltas are annotations only (never a status change)."""
    _require(sorted(matrix_status) == sorted(CAPABILITY_IDS) and len(matrix_status) == 36, "CAPABILITY_ROWS_INVALID")
    rows = {}
    for cid in CAPABILITY_IDS:
        row = {"original_status": matrix_status[cid], "status_change": "NONE", "upstream_invoked": False}
        if cid in OWNER_PENDING:
            row.update(delta="CONCEPT_ONLY_TAXONOMY_INSPIRATION_NO_RUNTIME_INTEGRATION", owner_disposition="PENDING",
                       recommendation="KEEP", inspection=TAXONOMY[cid])
        elif cid == "R3-25":
            row.update(delta="EXACT_PIN_STATIC_SOURCE_INSPECTED_RECORDED_STATUS_ONLY", owner_disposition="PENDING",
                       recommendation="ADAPT", inspection=R3_25)
        else:
            row.update(delta="UNCHANGED_BY_W10_W11", owner_disposition="UNCHANGED", recommendation="DEFER")
        rows[cid] = row
    return {"rows": rows, "total": len(rows), "status_changes": 0, "w07_source_rights": "OPEN",
            "lane_b": "SEPARATELY_OWNED_UNTOUCHED", "pr_268": "SEPARATE_UNTOUCHED",
            "cockpit_sse_is_provider_currentness": False}


# ------------------------------------------------------------------ receipt core


def build_core(*, code_identity: str, inputs: dict, intent_id: str, a9: dict, a8: dict, roles: dict, items: list,
               triaged: dict, proposal: dict, plan: dict, capability_rows: dict, sealed_inventory: dict) -> dict:
    core = {"schema_id": RECEIPT_SCHEMA, "wp_id": WP_ID, "version": VERSION, "evidence_class": EVIDENCE_CLASS,
            "code_identity": code_identity, "inputs": inputs, "intent_id": intent_id, "a9_handoff": a9,
            "a8_return": a8, "role_context": roles,
            "evidence": [{k: i[k] for k in ("item_key", "kind", "command", "head_sha", "origin", "environment",
                                            "run_id", "job_id", "raw_sha256", "raw_bytes", "exit_code", "subject",
                                            "range_base_sha", "facts")} for i in items],
            "triage": triaged, "proposal": proposal, "evaluation_plan": plan, "capability": capability_rows,
            "new_activity": {"provider_calls": 0, "model_calls": 0, "hermes_dispatches": 0, "network_calls": 0,
                             "orders": 0, "capital_usd": 0, "code_edits": 0},
            "sealed_inventory": sealed_inventory, "authority": AUTHORITY, "claims": CLAIMS,
            "deferrals": list(DEFERRALS)}
    return json.loads(SG.canonical_bytes(core))


def finalize(core: dict) -> dict:
    return {"schema_id": RECEIPT_SCHEMA, "receipt_id": ident("receipt", core), "core": core}


# ------------------------------------------------------------------ R007/R008 operations projection


def _role_state(task: dict) -> str:
    return {"COMPLETED_CONSUMED": "CONSUMED", "SKIPPED": "SKIPPED", "REFUSED": "REFUSED", "FAILED": "FAILED",
            "QUARANTINED": "QUARANTINED"}.get(task["status"], "UNKNOWN")


def b4_cases(b4_receipt: dict, overlays: dict) -> list:
    """Each original B4 case with its exact nine-slot denominator; A8/A9 successor overlays linked, never recounted."""
    out = []
    for case in b4_receipt["core"]["cases"]:
        roles = []
        for task in case["tasks"]:
            projection = task["projection"] or {}
            overlay = overlays.get((b4_receipt["receipt_id"], case["slot"], task["role"]))
            roles.append({"role": task["role"], "requested": task["requested"], "state": _role_state(task),
                          "reason": task["reason"] if task["reason"] is None or CODE_RE.fullmatch(task["reason"]) else
                          "UNKNOWN", "native_status": task["native_status"] if task["native_status"] is None
                          or TOKEN_RE.fullmatch(str(task["native_status"])) else "UNKNOWN",
                          "attempted": task["attempt_id"] is not None,
                          "api_calls": projection.get("api_calls") if type(projection.get("api_calls")) is int else None,
                          "cost_status": projection.get("cost_status") or "UNKNOWN_NOT_OBSERVED",
                          "latency_status": "UNKNOWN_NOT_OBSERVED",
                          "overlay": overlay or {"kind": "NONE", "receipt_id": None, "status": None}})
        counts = Counter(r["state"] for r in roles)
        out.append({"b4_receipt_id": b4_receipt["receipt_id"], "campaign_id": b4_receipt["core"]["campaign_id"],
                    "slot": case["slot"], "case_id": case["case_id"], "source_kind": case["source_kind"],
                    "route": case["route"], "verify_status": case["verify"]["status"],
                    "verify_reason": case["verify"]["reason"], "roles": roles,
                    "denominator": {"slots": len(roles), "requested": sum(r["requested"] for r in roles),
                                    **{s.lower(): counts.get(s, 0) for s in ROLE_STATES if s != "REQUESTED"}}})
    return out


def build_projection(*, release_head: str, b4_receipts: list, b5a: dict | None, a9_receipt: dict | None,
                     intake: dict | None, inspections: list, evidence_as_of: str | None,
                     operations: dict | None = None, economic_review: dict | None = None) -> dict:
    """The closed immutable operations projection: ids, closed codes and counts only (no raw text, paths or
    secrets); recorded offline verification, never live host/provider currentness or author authentication."""
    _require(1 <= len(b4_receipts) <= MAX_B4 and len(inspections) <= MAX_INSPECTIONS, "PROJECTION_INPUTS_INVALID")
    overlays = {}
    if b5a is not None:
        ret = b5a["core"]["a8_return"]
        overlays[(ret["b4_receipt_id"], ret["slot"], "A8")] = {"kind": "A8_SUCCESSOR_B5A", "receipt_id": b5a["receipt_id"],
                                                               "status": "DELIVERED_VERIFIED_ADVISORY_COMPUTATION"}
    proposal = None
    if a9_receipt is not None:
        a9 = a9_receipt["core"]["a9_handoff"]
        prop = a9_receipt["core"]["proposal"]
        overlays[(a9["b4_receipt_id"], a9["slot"], "A9")] = {"kind": "A9_SUCCESSOR_W10",
                                                             "receipt_id": a9_receipt["receipt_id"],
                                                             "status": prop["status"]}
        decision = prop.get("candidate_decision")
        proposal = {"a9_receipt_id": a9_receipt["receipt_id"], "proposal_id": proposal_identity(prop),
                    "proposal_kind": "PROPOSAL" if decision else "NONPROPOSAL",
                    "candidate_kind": decision["kind"] if decision else None,
                    "candidate_lane": decision["lane"] if decision else None,
                    "lane_outcomes": prop["lane_outcomes"], "findings": len(prop.get("findings", [])),
                    "status": prop["status"], "intake_id": intake["intake_id"] if intake else None,
                    "intake_status": intake["status"] if intake else "NOT_SUPPLIED"}
    cases = [c for r in b4_receipts for c in b4_cases(r, overlays)]
    ids = [(c["b4_receipt_id"], c["slot"]) for c in cases]
    _require(len(set(ids)) == len(ids) and len({r["receipt_id"] for r in b4_receipts}) == len(b4_receipts),
             "PROJECTION_DUPLICATE_CASE")
    linked = {k for k in overlays}
    _require(all(any((c["b4_receipt_id"], c["slot"]) == k[:2] for c in cases) for k in linked),
             "PROJECTION_OVERLAY_UNLINKED")
    roles = {}
    for role in NR.ROLES:
        cells = [r for c in cases for r in c["roles"] if r["role"] == role]
        roles[role] = {"name": NR.ROLE_NAMES[role], "slots": len(cells),
                       **{s.lower(): sum(1 for r in cells if r["state"] == s) for s in ROLE_STATES if s != "REQUESTED"},
                       "requested": sum(r["requested"] for r in cells),
                       "usage_observed": sum(1 for r in cells if r["api_calls"] is not None),
                       "usage_unknown": sum(1 for r in cells if r["api_calls"] is None),
                       "latency_unknown": len(cells)}
    body = {"schema_id": PROJECTION_SCHEMA, "wp_id": WP_ID, "version": VERSION, "release_head_sha": release_head,
            "verification_basis": "OFFLINE_NATIVE_COLD_VERIFY_BEFORE_EXPORT",
            "currentness": "RECORDED_OFFLINE_NOT_A_FRESH_HOST_PROVIDER_OR_ACCOUNT_CHECK",
            "authorship": "NOT_AUTHENTICATED_PIN_BINDS_BYTES_ONLY", "evidence_as_of": evidence_as_of,
            "lineage": {"b4_receipt_ids": [r["receipt_id"] for r in b4_receipts],
                        "b5a_receipt_id": b5a["receipt_id"] if b5a else None,
                        "a9_receipt_id": a9_receipt["receipt_id"] if a9_receipt else None,
                        "intake_id": intake["intake_id"] if intake else None},
            "cases": cases, "roles": roles, "proposal": proposal,
            "recovery": [{"inspection_id": i["inspection_id"], "kind": i["kind"], "classification": i["classification"],
                          "allowed_next": i["allowed_next"], "lock_present": i["lock_present"]} for i in inspections],
            "economics": {"status": "UNKNOWN_NOT_EVALUATED", "authority": "NONE"},
            "evidence_classes": {"synthetic": "B5A_LATER_OUTCOME_SANITIZED_SYNTHETIC",
                                 "prior_scripted": "W01_OFFLINE_SCRIPTED_HARNESS_RECORDED",
                                 "current_actual": "OFFLINE_NATIVE_VERIFIERS_THIS_EXPORT",
                                 "engineered_vs_operational": "ENGINEERED_OFFLINE_NOT_OPERATIONAL"},
            "authority": {"read_only": True, "economic": "NONE", "execution": "NONE", "provider": "NONE",
                          "alpha": "NONE", "approval": "NONE"}}
    if operations is not None:  # absent: exactly the historical projection
        body["operations"] = operations
    if economic_review is not None:
        body["economic_review"] = ER.section(economic_review)
    body = json.loads(SG.canonical_bytes(body))
    return dict(body, projection_id=ident("projection", body))


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01 C9: the real improvement lane


def improvement_facts(items: list, learning: dict) -> dict:
    """What an improvement reader may see: closed engineering outcomes and the learning verdict. Nothing failed, nothing to ask."""
    logs = {i["item_key"]: i["facts"]["outcome"] + " " + (",".join(i["facts"]["stop_codes"]) or "no stop code") + " at "
            + ("the release" if i["at_release"] else "an earlier head") for i in items if i["kind"] == "VALIDATION_LOG"}
    if not any(text.startswith("FAILED") for text in logs.values()):
        return {}
    return {**logs, "learning": f"{learning['decision']} {','.join(learning['reasons']) or 'no blocker'}"}


def learning_return(receipt: dict) -> dict:
    """The closed C8 facts an improvement proposal may lean on. They are a scientific result, never an engineering policy."""
    core = receipt["core"]
    _require(core["schema_id"] == LR.REAL_SCHEMA and receipt["receipt_id"] == LR.finalize_real(core)["receipt_id"], "LEARNING_RECEIPT_INVALID")
    compared = core["comparison"]
    return {"learning_receipt_id": receipt["receipt_id"], "evidence_origin": core["evidence_origin"], "decision": compared["decision"],
            "reasons": compared["reasons"], "counts": compared["counts"], "cost_per_event_usd": compared["cost_per_event_usd"],
            "policy_sha256": core["policies"]["current_sha256"], "rollback_policy_sha256": core["rollback"] and sha_json(core["rollback"])}


def build_real_proposal(release_head: str, learning: dict, triaged: dict, evaluation_plan_id: str, roles: list | None) -> dict:
    """One proposal or one explicit no-change, always pending independent review.

    Native triage alone selects the finding. A model finding is attached only where it cites that finding's own evidence, and
    the challenger can only take the proposal away."""
    top = triaged["findings"][0] if triaged["findings"] else None
    blockers, note = [] if top else ["NO_GROUNDED_CANDIDATE"], None
    if roles is not None:
        finding, review = (r["output"] if r["status"] == "ACCEPTED" else None for r in roles)
        note = {"finding": finding, "grounded_in_selected_finding": bool(top and finding and set(finding["evidence_ids"])
                                                                         & set(top["evidence_item_keys"])),
                "challenge": review, "refusals": [r["reason"] for r in roles if r["status"] != "ACCEPTED"]}
        if review is None:
            blockers.append("INDEPENDENT_CHALLENGE_MISSING")
        elif review["verdict"] != "NO_OBJECTION":
            blockers.append("INDEPENDENT_CHALLENGE_" + review["verdict"])
    body = {"schema_id": REAL_PROPOSAL_SCHEMA, "wp_id": PS.WP_ID, "version": VERSION, "release_head_sha": release_head,
            "evidence_origin": learning["evidence_origin"], "evidence_ceiling": PS.CEILING[learning["evidence_origin"]],
            "learning_receipt_id": learning["learning_receipt_id"], "lane_outcomes": {k: v["outcome"] for k, v in triaged["lanes"].items()},
            "evaluation_plan_id": evaluation_plan_id, "outcome": "NO_CHANGE" if blockers else "PROPOSAL", "blockers": blockers,
            "candidate_decision": None if blockers else {k: top[k] for k in ("finding_id", "kind", "lane")},
            "findings": triaged["findings"], "model_note": note, "status": REVIEW_STATUS, "independent_review_required": True,
            "authorizes": "NOTHING", "applies_changes": False}
    return dict(body, proposal_id=ident("proposal", body))


def build_real(*, code_identity: str, learning: dict, items: list, triaged: dict, plan: dict, proposal: dict, inputs: dict,
               role_receipt_id: str | None) -> dict:
    return {"schema_id": REAL_SCHEMA, "wp_id": PS.WP_ID, "evidence_class": "LOCAL_REAL_PIT", "evidence_origin": learning["evidence_origin"],
            "evidence_ceiling": proposal["evidence_ceiling"], "code_identity": code_identity, "learning": learning,
            "engineering": [{k: i[k] for k in ("item_key", "kind", "head_sha", "origin", "environment", "raw_sha256", "facts")} for i in items],
            "triage": triaged, "evaluation_plan": plan, "proposal": proposal, "role_receipt_id": role_receipt_id, "inputs": inputs,
            "authority": AUTHORITY, "claims": CLAIMS}


def finalize_real(core: dict) -> dict:
    core = json.loads(SG.canonical_bytes(core))
    return {"schema_id": REAL_SCHEMA, "receipt_id": f"{REAL_SCHEMA}:sha256:{sha_json(core)}", "core": core}


def operations_section(*, generated_at: str, receipts: list, improvement: dict, paper: dict | None, kill_state: str) -> dict:
    """What an operator needs beside the recorded cases: which receipts, from when, in which mode, at what cost, and what blocks."""
    learning = improvement["learning"]
    blockers = {*learning["reasons"], *improvement["proposal"]["blockers"], "INTEGRATION_INCOMPLETE"}
    if paper is not None:
        blockers |= set(paper["live_preflight"]["reason_codes"])
    if kill_state != "CLEAR":
        blockers.add("KILL_SWITCH_" + kill_state)
    return {"schema_id": OPERATIONS_SCHEMA, "generated_at": generated_at, "mode": "OFFLINE" if paper is None else "PAPER",
            "evidence_origin": improvement["evidence_origin"], "evidence_ceiling": improvement["evidence_ceiling"],
            "receipts": sorted(receipts, key=lambda r: (r["kind"], r["receipt_id"])),
            "cost_per_event_usd": learning["cost_per_event_usd"]["challenger"], "blockers": sorted(blockers), "kill_state": kill_state,
            "live_orders": 0, "capital_usd": 0}
