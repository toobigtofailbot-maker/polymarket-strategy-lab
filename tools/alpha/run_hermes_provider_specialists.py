"""W14B provider-route specialists -> grounded cooperation -> advisory Alpha episode (S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE).

  run-provider-mock    --case CASE.json --grounding-scratch DIR --registry ALPHA.sqlite3 --scratch-dir DIR
                       --pin-root DIR --work-root DIR
  verify-provider-mock --scratch-dir DIR --registry ALPHA.sqlite3
  plan-real            --case REALCASE.json --grounding-scratch DIR --scratch-dir DIR --pin-root DIR --work-root DIR
                       --selection PRIVATE.json
  run-real             --plan PLAN.json --grant PRIVATE.json --selection PRIVATE.json --preflight-record PRIVATE.json
                       --specialist-record PRIVATE.json --case REALCASE.json --grounding-scratch DIR
                       --registry ALPHA.sqlite3 --scratch-dir DIR --pin-root DIR --work-root DIR
  verify-real          --scratch-dir DIR --registry ALPHA.sqlite3
  run-real-batch       --set SET.json --inputs PRIVATE.json --registry ALPHA.sqlite3 --pin-root DIR --work-root DIR
                       --batch-dir NEWDIR
  verify-real-batch    --batch-dir DIR --registry ALPHA.sqlite3

Call path (mock lane): the W13 freeze and native ``run_source_grounding`` cold verification ->
``research_cooperation.grounding_context`` -> ``delegated_specialists.run_provider_specialists`` (genuine pinned
``delegate_task``; both tool-free leaf children run upstream's own codex_responses streaming path and the genuine
SDK Responses client on the approved route shape, into an in-memory SSE mock behind one atomic gate) -> exact
recomputation of every frozen byte -> one-shot claim -> native ``assess_question`` -> ``build_research_episode`` ->
``append_alpha_factory_records`` -> cold read. Evidence class OFFLINE_NATIVE_DELEGATION_PROVIDER_ROUTE_MOCK_TEST_ONLY.

Real lane (Linux target host only, S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01): ``plan-real`` writes one exact plan
offline. ``run-real`` needs the owner's one-use grant, private selection and two operator records for that plan. The
models service of the paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01) gives it the same three documents, derived from the
owner's one standing record; host and child read that record again, and a person's typed digest is not asked for there. The
protected custody module then admits, preflights and runs the same worker inside its credential-holding child, where
the bearer is attached to at most one request per role. This tool never sees a credential. ``verify-real`` is
read-only and at best reports CONSISTENT_AS_RECORDED. Running the real lane needs a separate owner approval.
``run-real-batch`` admits one owner set of up to eight exact plans once (typed set digest, one marker per set id and
digest) and runs them in order through the unchanged ``run-real``; the first refusal stops the set for good.

Exit codes: 0 RUN_COMPLETE / VERIFIED / IDEMPOTENT_VERIFIED / PLAN_WRITTEN / CONSISTENT_AS_RECORDED, 1 refusal or
tamper, 2 usage.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import alpha_factory as AF  # noqa: E402
from src.data_layer.analytical_research import alpha_factory_registry as AFR  # noqa: E402
from src.data_layer.analytical_research import economic_review as ER  # noqa: E402
from src.data_layer.analytical_research import mechanism_evaluators as ME  # noqa: E402
from src.data_layer.analytical_research import research_cooperation as HC  # noqa: E402
from src.data_layer.analytical_research import research_adaptation as RA  # noqa: E402
from src.data_layer.analytical_research import research_optimization as RO  # noqa: E402
from src.data_layer.analytical_research import specialist_delegation as SD  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import reasoning_policy as RP  # noqa: E402
from src.research_runtime.hermes_controlled_runtime.policy import DelegatedSpecialistsPolicy  # noqa: E402
from tools.alpha import run_hermes_cooperation as COOP  # noqa: E402
from tools.alpha import run_hermes_delegated_specialists as W13  # noqa: E402
from tools.alpha import run_related_market_alpha as REL  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402

RECEIPT_SCHEMA = "s10-hermes-provider-receipt-v3"
RECEIPT_PREFIX = "hermesproviderreceipt:sha256:"
COOP_PREFIX = "hermesprovidercoop:sha256:"
SOURCE_PREFIX = "hermesprovidersource:sha256:"
PRODUCER_VERSION = "s10-hermes-delegated-specialists-real-acceptance"
REAL_CASE_SCHEMA = "s10-hermes-specialist-real-case-v1"
REAL_CASE_KEYS = (W13.CASE_KEYS - {"scripted_children"}) | {"rights_statement", "control_plane_refresh"}
BATCH_CASE_SCHEMA = "s10-hermes-role-batch-case-v1"  # one output contract and the exact native facts each role may cite
BATCH_CASE_KEYS = REAL_CASE_KEYS | {"contract", "supplied"}
MISSION_CASE_SCHEMA = "s10-hermes-role-batch-case-v2"  # new cases also bind the mission; v1 cases keep their exact context
MISSION_CASE_KEYS = BATCH_CASE_KEYS | {"mission_sha256"}
NOTED_CASE_SCHEMA = "s10-hermes-role-batch-case-v3"  # the mission case plus at most one working note for each role
NOTED_CASE_KEYS = MISSION_CASE_KEYS | {"notes"}
GUIDED_CASE_SCHEMA = "s10-hermes-role-batch-case-v4"  # the mission case of a contract with claims, which also names the only labels that a citation may use
GUIDED_CASE_KEYS = MISSION_CASE_KEYS | {"citing"}
LONG_CASE_SCHEMA = "s10-hermes-role-batch-case-v5"  # the guided case of a market whose rule is longer: longer pieces, each fact named once, and the size of the whole request instead of the text alone
CITING = ('\nHow a citation is checked, word for word by the host: "source_label" is one of %s and nothing else. An id of a supplied fact, such as one that begins '
          'with "source:", "rule-", "claim:" or "request-", is never a source_label. Each excerpt is one unbroken piece of that one source text, 12 to 500 characters '
          'long, copied exactly, without joining two places and without a web address. Leave out a claim that no excerpt proves.')
MAX_ITEMS, MAX_ITEM_TEXT, MAX_OUTPUT_BYTES, MAX_CONTEXT_BYTES = 16, 300, 8192, 9000
LONG_ITEM_TEXT = 600
REQUEST_FRAME = 3_700  # what the pinned runtime adds around goal and context; measured on a real request on 2027-01-02, and a test with the pin holds it
RELATION_KINDS, WALLET_READINGS = ("IMPLIES", "EXCLUDES", "EQUIVALENT"), ("COPYABLE_HYPOTHESIS", "NOT_COPYABLE", "INSUFFICIENT")
CAUSES = ("EVIDENCE", "RULE_READING", "CALIBRATION", "TIMING", "COST", "CHANCE")
VERDICTS = ("NO_OBJECTION", "BLOCKER", "NO_CHANGE")
REAL_GRADE = "CONSISTENT_AS_RECORDED"
REAL_LIMITS = ("ORIGIN_IS_PROVIDER_REPORTED_TRANSPORT_RECORDED_BY_CUSTODY_NOT_CRYPTOGRAPHICALLY_PROVEN",
               "A_HOSTILE_OWNER_ACCOUNT_IS_OUTSIDE_THE_TRUST_BOUNDARY", "NOT_OPERATIONAL_OR_QUALITY_ACCEPTANCE",
               "RAW_RESPONSES_STAY_IN_PROTECTED_LOCAL_EVIDENCE_THIS_RECEIPT_CARRIES_DIGESTS")
# C4: outcome, what it consumed, refresh/catalogue/generation requests, whether the same plan may run again.
OUTCOME_TABLE = (
    ("REFUSED_BY_HOST_CHECKS", "NOTHING", "0/0/0", "ALLOWED_AFTER_OWNER_CORRECTION"),
    ("REFUSED_BY_PREFLIGHT_CHILD_BEFORE_BARRIER", "NOTHING_NEW", "0/0/0", "ONLY_WHILE_PREFLIGHT_ALIAS_UNUSED"),
    ("PREFLIGHT_ALIAS_RESERVED", "PREFLIGHT_AND_PLAN", "AT_MOST_1/1/0_UNKNOWN_IF_IN_FLIGHT_AT_A_CRASH", "REFUSED"),
    ("REFUSED_BEFORE_CAMPAIGN_RECORD", "PREFLIGHT_AND_PLAN", "NO_GENERATION_REQUEST", "REFUSED"),
    ("CAMPAIGN_RESERVED_NO_SEND", "PLAN_AND_CAMPAIGN", "0_GENERATION_REQUESTS", "REFUSED"),
    ("ROLE_SEND_RESERVED", "PLAN_CAMPAIGN_AND_ROLE", "AT_MOST_1_PER_RESERVED_ROLE_UNKNOWN_IF_AMBIGUOUS", "REFUSED"),
    ("TERMINAL_RECORDED_OR_AMBIGUOUS", "PLAN_AND_CAMPAIGN", "AS_RECORDED_OR_UNKNOWN", "REFUSED"))
# Version 2 plans: the quota reservation is the first effect, before the preflight child; from it on nothing runs again.
OUTCOME_TABLE_V2 = (
    ("REFUSED_BY_HOST_CHECKS_OR_QUOTA_ADMISSION", "NOTHING", "0/0/0", "ALLOWED_AFTER_OWNER_CORRECTION"),
    ("QUOTA_RESERVED", "RESERVATION_AND_PLAN", "AT_MOST_1/1/0_UNKNOWN_IF_IN_FLIGHT_AT_A_CRASH", "REFUSED"),
    ("REFUSED_BY_PREFLIGHT_CHILD", "RESERVATION_AND_PLAN", "AT_MOST_1/1/0", "REFUSED"),
    ("REFUSED_BEFORE_CAMPAIGN_RECORD", "RESERVATION_PREFLIGHT_AND_PLAN", "NO_GENERATION_REQUEST", "REFUSED"),
    ("CAMPAIGN_RESERVED_NO_SEND", "RESERVATION_PLAN_AND_CAMPAIGN", "0_GENERATION_REQUESTS", "REFUSED"),
    ("ROLE_SEND_RESERVED", "RESERVATION_PLAN_CAMPAIGN_AND_ROLE", "AT_MOST_1_PER_RESERVED_ROLE_UNKNOWN_IF_AMBIGUOUS", "REFUSED"),
    ("TERMINAL_RECORDED_OR_AMBIGUOUS", "RESERVATION_PLAN_AND_CAMPAIGN", "AS_RECORDED_OR_UNKNOWN", "REFUSED"))
ADMISSION_SCHEMA = "s10-reasoning-admission-v1"  # owner input of ``plan-real`` for a version 2 contract
HYPOTHESIS_CONTRACTS = ("role-output-p5-v2", "role-output-p5-v3", "role-output-p5-v4", "role-output-p5-v5")
LESSON_CONTRACT = "role-output-p5-v5"  # its improvement role may propose one lesson
EXCHANGE_CONTRACTS = ("role-output-p5-v3", "role-output-p5-v4", LESSON_CONTRACT)  # their roles may also ask another specialist
OK_STATUSES = ("RUN_COMPLETE", "VERIFIED", "IDEMPOTENT_VERIFIED", "PLAN_WRITTEN", "BATCH_SKIPPED", "BATCH_DEFERRED", REAL_GRADE)
CONDITIONS = {
    "W12_D002_R3-05": "CLOSURE_CANDIDATE_REAL_PROVIDER_ACCEPTANCE_BLOCKED",
    "W12_D002_R3-05-CITATIONS": "CLOSURE_CANDIDATE_REAL_PROVIDER_ACCEPTANCE_BLOCKED",
    "D001_RUNTIME_PROFILE": "APPROVED_PROFILE_MATCH_REQUIRED_PER_RUN_TARGET_HOST_UNPROBED",
    "H1_OPENAI_CODEX_ROUTE": "PROFILE_OR_ROUTE_BLOCKED_NOT_ADMISSIBLE",
    "REAL_PROVIDER": "PROTECTED_CUSTODY_LANE_PRESENT_SEPARATE_OWNER_GRANT_REQUIRED",
    "TE": "DISABLED_NOT_RECOMMENDED",
    "STAGE_B": "UNCHANGED_NOT_AUTHORIZED",
}
CODE_FILES = (Path(__file__), Path(W13.__file__), Path(DS.__file__), Path(HC.__file__), Path(SG.__file__),
              Path(AF.__file__), Path(AFR.__file__))
_RUNTIME = REPO_ROOT / "src" / "research_runtime" / "hermes_controlled_runtime"
REAL_CODE_FILES = (*CODE_FILES, Path(ER.__file__), Path(COOP.__file__), Path(SGCLI.__file__), *(_RUNTIME / name for name in (
    "oauth_plan_stage_b.py", "tool_free_stage_b.py", "real_provider_stage_b.py", "runner.py", "policy.py", "reasoning_policy.py")),
    Path(RO.__file__), Path(SD.__file__), Path(ME.__file__), Path(RA.__file__))
_require, _sha_json = W13._require, W13._sha_json


def code_identity(files: tuple = CODE_FILES) -> str:
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.resolve().read_bytes())
    return "code:sha256:" + digest.hexdigest()


# code_identity(REAL_CODE_FILES) and the digest of the worker at merged main 2a4946e and b6fad79 and at the repair 4fe3870 (LF bytes). The answers that these
# releases sealed are worked out again by this code and keep their own two digests.
SEALED_BY = {"code:sha256:d7986227af8604a476bd16663a6fbdd62115fe04e121414f34b3e1ecf47e705e": "bee1a02b5a5f938bf7e15742267a3f15e4ca4a9f1dc958dd99f0137b77db46a0",
             "code:sha256:a2f6e6a3649b2dfe46187ae34b3512573c441a3fd756a4c92bdb1894d8cf6571": "bee1a02b5a5f938bf7e15742267a3f15e4ca4a9f1dc958dd99f0137b77db46a0",
             "code:sha256:898759f23501133aaaa868811fea81c490cb3babc3876bbcf6692627837b0254": "bee1a02b5a5f938bf7e15742267a3f15e4ca4a9f1dc958dd99f0137b77db46a0"}


def _sealed_code(plan: dict) -> tuple[str, str]:
    """The code identity and the worker digest under which a recorded plan is rebuilt: those of a named earlier release, else those of now."""
    code, worker = plan.get("code_identity"), plan.get("worker_sha256")
    if type(code) is str and code in SEALED_BY and worker == SEALED_BY[code]:
        return code, worker
    return code_identity(REAL_CODE_FILES), SG.sha256_hex(Path(DS.__file__).read_bytes())


def policy() -> DS.ProviderSpecialistsPolicy:
    return DS.ProviderSpecialistsPolicy(DelegatedSpecialistsPolicy())


def provider_inputs(case: dict, ctx: dict, binding: str) -> dict:
    """The frozen v3 inputs: the W13 admissible-evidence context and reply fixtures under a distinct request id."""
    return dict(W13.wire_inputs(case, ctx, binding), request_id="w14b-" + binding[:32])


@dataclasses.dataclass(frozen=True)
class _Lane:
    """What differs between the advisory episodes and receipts of the mock and the two custody modes."""

    witness_prefix: str
    source_prefix: str
    coop_prefix: str
    receipt_schema: str
    receipt_prefix: str
    evidence_class: str
    acceptance_status: str
    provider_invocations: str
    thesis: str
    missing: str
    limitation: str
    provenance: str
    producer_version: str


MOCK_LANE = _Lane(DS.PROVIDER_WITNESS_PREFIX, SOURCE_PREFIX, COOP_PREFIX, RECEIPT_SCHEMA, RECEIPT_PREFIX,
                  DS.PROVIDER_EVIDENCE_CLASS, DS.PROVIDER_ACCEPTANCE_STATUS, DS.PROVIDER_INVOCATIONS,
                  "Two witnessed specialist children on the approved route shape produced grounded citations; "
                  "the evidence remains insufficient.",
                  "Real provider-backed specialist acceptance is pending a separate owner grant.",
                  f"Evidence class {DS.PROVIDER_EVIDENCE_CLASS}: in-memory provider-route mock only.",
                  "offline_native_delegation_provider_route_mock_test_only", PRODUCER_VERSION)


def _custody_lane(mode: str) -> _Lane:
    real, constants = mode == DS.CUSTODY_REAL, DS.CUSTODY_LANES[mode]["constants"]
    name = "hermescustodyreal" if real else "hermescustodysynthetic"
    return _Lane(DS.CUSTODY_LANES[mode]["prefix"], name + "source:sha256:", name + "coop:sha256:",
                 "s10-hermes-custody-" + ("real" if real else "synthetic") + "-receipt-v1", name + "receipt:sha256:",
                 constants["evidence_class"], constants["acceptance_status"], constants["provider_invocations"],
                 "Two specialist children run through protected custody produced grounded citations; "
                 "the evidence remains insufficient.",
                 "Independent acceptance of this specialist run is pending." if real
                 else "Real provider-backed specialist acceptance is pending a separate owner grant.",
                 "Provider origin is as reported by the recorded transport and is not cryptographically proven." if real
                 else "Synthetic credential and in-memory transport only; no provider was contacted.",
                 "protected_custody_real_one_campaign" if real else "offline_protected_custody_synthetic_test_only",
                 "s10-hermes-specialist-credential-bridge-01")


CUSTODY_LANES = {mode: _custody_lane(mode) for mode in DS.CUSTODY_LANES}


def check_provider(body: dict, evidence_dir: Path, inputs: dict) -> dict:
    """Recompute every frozen v3 byte and layout and join the witness body to it, or refuse."""
    try:
        section, children = DS.provider_evidence(policy(), evidence_dir, **inputs)
    except DS.DelegationRefusal as refusal:
        raise HC.CoopStop(refusal.code) from None
    code = DS.provider_witness_refusal(policy(), body, section, children, inputs["source_binding_sha256"],
                                       inputs["request_id"])
    _require(code is None, str(code))
    return section


def derive(body: dict, case: dict, ctx: dict, grounding_receipt_id: str, evidence_dir: Path) -> tuple[dict, object]:
    """Native per-question cooperation over the witnessed v3 children, then the native advisory episode record."""
    binding = W13.source_binding(case, grounding_receipt_id)
    section = check_provider(body, evidence_dir, provider_inputs(case, ctx, binding))
    return _episode(body, section, case, ctx, grounding_receipt_id, MOCK_LANE)


def _assess(case: dict, ctx: dict, submissions: list) -> dict:
    question = dict(case["question"], labels={"counterevidence_in_corpus": False, "conflict_present": False},
                    submissions=submissions)
    row = HC.assess_question(0, question, ctx, set())
    _require(row["status"] == "VALID", "QUESTION_INVALID:" + str(row["reason"]))
    return row


def _episode(body: dict, section: dict, case: dict, ctx: dict, grounding_receipt_id: str, lane: _Lane) -> tuple[dict, object]:
    """The native ``assess_question`` row and advisory episode of children whose frozen bytes were just recomputed."""
    batch = case.get("contract")
    row = _batch_row(body, case, ctx) if batch else _assess(case, ctx, [W13._submission(c, case) for c in body["children"]])
    cooperation = row["cooperation"]
    _require(bool(batch) or cooperation["outcome"] in W13.GROUNDED_OUTCOMES,
             "COOPERATION_NOT_GROUNDED:" + cooperation["outcome"])
    claims = cooperation["claims"]
    scope = case["question"]
    mapping = {
        "episode_version": "v1", "candidate_id": scope["candidate_id"],
        "hypothesis_family_id": case["hypothesis_family_id"], "predecessor_episode_id": None,
        "reopened_episode_id": None, "result_state": "DATA_INSUFFICIENT", "confidence_label": "very_low",
        "evidence_lanes": list(case["evidence_lanes"]),
        "exact_scope": {"question_id": scope["question_id"], "market_id": scope["market_id"],
                        "source_cutoff": scope["source_cutoff"]},
        "evidence_regime": {"evidence_class": lane.evidence_class, "acceptance_status": lane.acceptance_status,
                            "provider_invocations": lane.provider_invocations},
        "research_question": case["research_question"].strip(),
        "thesis": f"Two specialist children returned bounded advisory outputs under {batch}; no number or decision is theirs."
        if batch else lane.thesis,
        "tested_assumptions": ["Both specialists were witnessed native upstream leaf children bound by task index."],
        "evidence_for": [f"{c['role']} claim {c['claim_id']} cites a verified admitted quote" for c in claims
                         if c["status"] == HC.SUPPORTED and c["stance"] == "FOR"],
        "evidence_against": [f"{c['role']} claim {c['claim_id']} cites a verified admitted quote against the thesis"
                             for c in claims if c["status"] in (HC.SUPPORTED, HC.CONTRADICTED) and c["stance"] == "AGAINST"],
        "uncertainties": ["Citation integrity does not verify semantic truth of the cited sources."],
        "known_missing_data": [lane.missing, "No independent semantic fact verification was performed."],
        "falsification_checks_performed": [
            f"Child citations and ids checked by the closed output contract {batch}: {cooperation['outcome']}." if batch else
            f"FALSIFIER child citations checked by native research_cooperation: {cooperation['outcome']}."],
        "limitations": [lane.limitation],
        "what_would_change_the_conclusion": ["A separately granted and independently reviewed real specialist run."],
        "suggested_next_research_steps": ["Human review of the cited excerpts."],
        "source_reference_ids": list(case["source_reference_ids"]),
        "deterministic_evidence_refs": [grounding_receipt_id, lane.coop_prefix + _sha_json(cooperation),
                                        body["stable_binding"], lane.source_prefix + body["source_binding_sha256"],
                                        section["commitment"]],
        "material_change_basis": [], "producer_type": "OTHER_VALIDATED_ADVISORY", "producer_version": lane.producer_version,
        "producer_receipt_ref": section["commitment"], "research_as_of": scope["source_cutoff"],
        "creation_provenance": lane.provenance, "human_review_required": True,
    }
    built = AF.build_research_episode(mapping)
    _require(built.is_valid, "EPISODE_INVALID:" + ",".join(built.error_codes))
    return row, built.record


def _require_unrecorded(snapshot: AFR.AlphaFactoryRegistrySnapshot, binding: str, lane: _Lane = MOCK_LANE) -> None:
    """One provider-route attempt per frozen source binding and registry: a recorded one is never re-dispatched."""
    _require(not any(lane.source_prefix + binding in e.record.deterministic_evidence_refs for e in snapshot.entries
                     if isinstance(e.record, AF.ResearchEpisode)), "PROVIDER_SOURCE_BINDING_ALREADY_RECORDED")


def consume_witness(witness: object, case: dict, ctx: dict, grounding_receipt_id: str, registry: Path,
                    frozen_registry: Path | None, evidence_dir: Path, verified: dict, *, lane: _Lane = MOCK_LANE,
                    deriver=None) -> dict:
    """Claim (one-shot), ground, check lineage, append one advisory episode and cold-reload. No append on any refusal."""
    _require(W13._snapshot(evidence_dir.parent) == verified, "WIRE_SNAPSHOT_CHANGED")
    try:
        body = DS.claim_witness(witness, prefix=lane.witness_prefix)
    except DS.DelegationRefusal as refusal:
        raise HC.CoopStop(refusal.code) from None
    row, episode = (deriver or derive)(body, case, ctx, grounding_receipt_id, evidence_dir)
    before = W13._registry_lineage(registry, frozen_registry, case, ctx)
    _require_unrecorded(before, _binding(case, grounding_receipt_id), lane)
    _require(W13._snapshot(evidence_dir.parent) == verified, "WIRE_SNAPSHOT_CHANGED")
    appended = AFR.append_alpha_factory_records(registry, [episode])
    _require(appended.is_valid, "REGISTRY_APPEND_REJECTED:" + ",".join(appended.error_codes))
    with W13._committed(appended.status == "REGISTRY_APPEND_COMMITTED"):
        cold = AFR.load_and_verify_alpha_factory_registry(registry)
        _require(cold.is_valid and episode.research_episode_id in {e.record_id for e in cold.snapshot.entries},
                 "REGISTRY_COLD_READ_FAILED")
    return {"body": body, "row": row, "episode_id": episode.research_episode_id, "append_status": appended.status,
            "registry_head_before": before.head_entry_hash, "registry_head_after": cold.snapshot.head_entry_hash}


def _finalize(core: dict, lane: _Lane = MOCK_LANE) -> dict:
    return {"schema_id": lane.receipt_schema, "receipt_id": lane.receipt_prefix + _sha_json(core), "core": core}


def _seal(scratch: Path, core: dict, lane: _Lane, verified: dict, recheck) -> dict:
    """Write the one receipt only if the frozen bytes still are the ones that were verified."""
    receipt = _finalize(core, lane)
    raw = json.dumps(receipt, sort_keys=True, indent=1, ensure_ascii=False).encode("utf-8")
    _require(len(raw) <= W13.MAX_WIRE_RECEIPT_BYTES, "RECEIPT_TOO_LARGE")
    recheck()  # exact bytes again, right before the seal
    _require(W13._snapshot(scratch) == verified, "WIRE_SNAPSHOT_CHANGED")
    DS._write_once(scratch / "receipt.json", raw)
    return receipt


def _core(*, files: dict, dirs: list, grounding_receipt_id: str, witness_id: str, body: dict, delegation: dict,
          row: dict, episode_id: str, head_before: str, head_after: str) -> dict:
    return {"wp_id": DS.PROVIDER_WP_ID, "mode": DS.PROVIDER_MODE, "code_identity": code_identity(),
            "input_sha256": files, "input_dirs": dirs, "grounding_receipt_id": grounding_receipt_id,
            "witness_id": witness_id, "witness_body": body, "delegation_receipt": delegation, "cooperation": row,
            "episode_id": episode_id, "append_status": "REGISTRY_APPEND_COMMITTED", "registry_head_before": head_before,
            "registry_head_after": head_after, "evidence_class": DS.PROVIDER_EVIDENCE_CLASS,
            "acceptance_status": DS.PROVIDER_ACCEPTANCE_STATUS, "provider_invocations": DS.PROVIDER_INVOCATIONS,
            "profile_status": DS.PROVIDER_PROFILE_STATUS, "route": dict(DS.PROVIDER_ROUTE),
            "effects": dict(DS.PROVIDER_EFFECTS),
            "evidence_planes": {"upstream_delegation": "GENUINE_PINNED_EXECUTION",
                                "provider_route": "GENUINE_PINNED_CODEX_RESPONSES_PATH_SDK_RESPONSES_CLIENT",
                                "transport": "IN_MEMORY_SSE_MOCK", "model_inference": "UNKNOWN_NOT_PERFORMED",
                                "provider": "NOT_CONTACTED", "cost": "UNKNOWN"},
            "conditions": dict(CONDITIONS), "authority": dict(W13.AUTHORITY)}


def run_provider_mock(case_path: Path, grounding_dir: Path, registry_path: Path, scratch_dir: Path, pin_root: Path,
                      work_root: Path) -> dict:
    scratch = COOP._check_scratch(Path(scratch_dir))
    if scratch.exists() and any(scratch.iterdir()):  # never re-dispatched: cold verification only
        _require((scratch / "receipt.json").is_file(), "SCRATCH_NOT_EMPTY")
        checked = verify_provider_mock(scratch, Path(registry_path))
        raw = COOP._read_case(COOP._caller_path(Path(case_path), directory=False, scratch=scratch))
        _require(checked["status"] == "VERIFIED" and raw == (scratch / "inputs" / "case.json").read_bytes(),
                 "SCRATCH_NOT_EMPTY")
        return {"status": "IDEMPOTENT_VERIFIED", "receipt_id": checked["receipt_id"], "network_attempts": 0}
    registry = COOP._caller_path(Path(registry_path), directory=False, scratch=scratch)
    _require(registry is not None, "REGISTRY_PATH_UNUSABLE")
    evidence_dir = scratch / "wire"
    with SGCLI.no_network() as attempts:
        W13.freeze(Path(grounding_dir), Path(case_path), scratch)
        frozen = W13._snapshot(scratch, wire=False)
        case, ctx, grounding_receipt_id, frozen_registry = W13.ground(scratch)
        binding = W13.source_binding(case, grounding_receipt_id)
        inputs = provider_inputs(case, ctx, binding)
        _require_unrecorded(W13._registry_lineage(registry, frozen_registry, case, ctx), binding)
        produced = DS.run_provider_specialists(policy(), pin_root, evidence_dir=evidence_dir, work_root=Path(work_root),
                                               **inputs)
        _require(produced.status == "WITNESSED", "DELEGATION_REFUSED:" + ",".join(produced.refusal_codes))
        verified = W13._snapshot(scratch)
        _require(verified == dict(frozen, wire=verified["wire"]), "INPUT_CHANGED_DURING_RUN")
        check_provider(json.loads(produced.witness.body_json), evidence_dir, inputs)  # before any claim
        _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
        consumed = consume_witness(produced.witness, case, ctx, grounding_receipt_id, registry, frozen_registry,
                                   evidence_dir, verified)
        _require(consumed["append_status"] == "REGISTRY_APPEND_COMMITTED", "WIRE_APPEND_NOT_COMMITTED")
        with W13._committed(True):
            _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
            receipt = _seal(scratch, _core(
                files=frozen["files"], dirs=frozen["dirs"], grounding_receipt_id=grounding_receipt_id,
                witness_id=produced.witness.witness_id, body=consumed["body"], delegation=produced.receipt,
                row=consumed["row"], episode_id=consumed["episode_id"], head_before=consumed["registry_head_before"],
                head_after=consumed["registry_head_after"]), MOCK_LANE, verified,
                lambda: check_provider(consumed["body"], evidence_dir, inputs))
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "episode_id": consumed["episode_id"],
            "append_status": consumed["append_status"], "cooperation_outcome": consumed["row"]["cooperation"]["outcome"],
            "witness_id": produced.witness.witness_id, "evidence_class": DS.PROVIDER_EVIDENCE_CLASS,
            "acceptance_status": DS.PROVIDER_ACCEPTANCE_STATUS, "profile_status": DS.PROVIDER_PROFILE_STATUS,
            "network_attempts": 0}


def _delegation_receipt_ok(recorded: dict, body: dict, witness_id: str, profile_id: str) -> bool:
    """Recorded worker counters must equal what the frozen bytes imply; only measured values stay free."""
    roles = {r["task_index"]: r for r in body["wire"]["roles"]}
    latency = body["wire"]["latency_seconds"]
    order = [row["task_index"] for row in recorded["wire_attempts"]]
    if sorted(order) != [0, 1] or order != [i for name, i in body["wire"]["events"] if name == "REQUEST_ADMITTED"]:
        return False
    expected = {"request_id": body["request_id"], "policy_id": body["policy_id"], "pin_commit": DS.PIN_COMMIT,
                "mode": DS.PROVIDER_MODE, "profile_id": profile_id, "worker_exit_code": 0, "worker_timed_out": False,
                "sdk_creates": 2, "real_provider_requests": 0, "refusal_codes": [],
                "evidence_class": DS.PROVIDER_EVIDENCE_CLASS, "provider_invocations": DS.PROVIDER_INVOCATIONS,
                "witness_id": witness_id, "network_attempts_denied": 0,
                "synthetic_usage": [roles[i]["synthetic_usage"] for i in (0, 1)],
                "wire_attempts": [{"task_index": i, "refusal": None, "outcome": "HTTP_200", "sdk_retry_count": "0",
                                   "request_sha256": roles[i]["request_sha256"], "request_bytes": roles[i]["request_bytes"],
                                   "sdk_version": DS.PROVIDER_SDK["openai"], "latency_seconds": latency[i],
                                   "synthetic_request_id": roles[i]["synthetic_request_id"]} for i in order]}
    measured = ("subprocess_attempts_denied", "sdk_clients", "pricing_lookups_suppressed")
    return all(type(recorded[k]) is int and recorded[k] >= 0 for k in measured) and \
        DS._canonical({k: v for k, v in recorded.items() if k not in measured}) == DS._canonical(expected)


def _rebuild_mock(core: dict, scratch: Path, sealed: dict, failures: list) -> tuple:
    """(episode, core builder) recomputed from the frozen mock scratch."""
    case, ctx, grounding_receipt_id, _ = W13.ground(scratch)
    body, witness_id = core["witness_body"], core["witness_id"]
    row, episode = derive(body, case, ctx, grounding_receipt_id, scratch / "wire")
    profile_id = DS._strict_loads((scratch / "wire" / "plan.json").read_bytes())["profile_id"]
    if not _delegation_receipt_ok(core["delegation_receipt"], body, witness_id, profile_id):
        failures.append("DELEGATION_RECEIPT_MISMATCH")
    return episode, lambda before, after: _core(
        files=sealed["files"], dirs=sealed["dirs"], grounding_receipt_id=grounding_receipt_id, witness_id=witness_id,
        body=body, delegation=core["delegation_receipt"], row=row, episode_id=episode.research_episode_id,
        head_before=before, head_after=after)


def verify_provider_mock(scratch_dir: Path, registry_path: Path) -> dict:
    """Cold recomputation of the exact v3 receipt from frozen bytes and the native registry; nothing re-runs or appends."""
    return _cold_verify(scratch_dir, registry_path, MOCK_LANE, _rebuild_mock)


def _cold_verify(scratch_dir: Path, registry_path: Path, lane: _Lane, rebuild) -> dict:
    scratch = Path(scratch_dir)
    _require(scratch.is_absolute() and not COOP._unsafe_entry(scratch, directory=True)
             and not COOP._inside(scratch.resolve(), REPO_ROOT), "SCRATCH_INVALID")
    scratch = scratch.resolve()
    receipt: object = None
    with SGCLI.no_network() as attempts:
        failures = []
        try:
            sealed = W13._snapshot(scratch, sealed=True)
            receipt = SGCLI._strict_json((scratch / "receipt.json").read_bytes(), "RECEIPT_UNREADABLE")
            core = receipt["core"]
            _require(receipt["schema_id"] == lane.receipt_schema, "RECEIPT_SCHEMA_INVALID")
            if core["witness_id"] != lane.witness_prefix + SG.sha256_hex(DS._canonical(core["witness_body"])):
                failures.append("WITNESS_ID_MISMATCH")
            episode, build = rebuild(core, scratch, sealed, failures)
            loaded = AFR.load_and_verify_alpha_factory_registry(Path(registry_path))
            heads = [e.entry_hash for e in loaded.snapshot.entries] if loaded.is_valid else []
            at = [i for i, e in enumerate(loaded.snapshot.entries) if e.record_id == episode.research_episode_id] \
                if loaded.is_valid else []
            if len(at) != 1 or at[0] == 0:
                failures.append("EPISODE_NOT_IN_REGISTRY")
            else:
                expected = build(heads[at[0] - 1], heads[at[0]])
                if SG.canonical_bytes(core) != SG.canonical_bytes(expected):
                    failures.append("RECEIPT_CORE_MISMATCH")
                if receipt != _finalize(expected, lane):
                    failures.append("RECEIPT_ID_MISMATCH")
            _require(W13._snapshot(scratch, sealed=True) == sealed, "WIRE_SNAPSHOT_CHANGED")
        except SG.GroundingStop as stop:
            failures.append(f"RECOMPUTE_REFUSED:{stop}")
        except (KeyError, TypeError, AttributeError, ValueError, OSError):
            failures.append("RECEIPT_FIELDS_INVALID")
    _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
    return {"status": "VERIFIED" if not failures else "TAMPER_DETECTED", "failures": failures,
            "receipt_id": receipt.get("receipt_id") if isinstance(receipt, dict) else None,
            "witness_origin": W13.WITNESS_ORIGIN_COLD, "network_attempts": 0}


# ------------------------------------------------------------------ real lane: exact plan, protected custody campaign


def _custody():
    """The one import of the protected custody module; only ``plan_real`` and ``run_real`` call it."""
    from src.research_runtime.hermes_controlled_runtime import oauth_plan_stage_b

    return oauth_plan_stage_b


def parse_real_case(raw: bytes) -> dict:
    """The real case: the W13 question fields, a rights statement and the refresh budget; no answer field exists."""
    _require(0 < len(raw) <= COOP.MAX_CASE_BYTES, "CASE_UNREADABLE")
    _require(SG.SECRET_RE.search(raw.decode("utf-8", "replace")) is None, "SECRET_MATERIAL_REJECTED")
    case = SGCLI._strict_json(raw, "CASE_JSON_INVALID")
    _require(isinstance(case, dict) and (set(case), case.get("schema_id")) in (
        (REAL_CASE_KEYS, REAL_CASE_SCHEMA), (BATCH_CASE_KEYS, BATCH_CASE_SCHEMA),
        (MISSION_CASE_KEYS, MISSION_CASE_SCHEMA), (NOTED_CASE_KEYS, NOTED_CASE_SCHEMA), (GUIDED_CASE_KEYS, GUIDED_CASE_SCHEMA),
        (GUIDED_CASE_KEYS, LONG_CASE_SCHEMA)), "CASE_FIELDS_INVALID")
    _require("mission_sha256" not in case or case["mission_sha256"] == ER.MISSION_SHA256, "MISSION_MISMATCH")
    if "contract" in case:
        _supplied_ids(case["contract"], case["supplied"], LONG_ITEM_TEXT if case["schema_id"] == LONG_CASE_SCHEMA else MAX_ITEM_TEXT)
        if "notes" in case or case["contract"] == LESSON_CONTRACT:
            _learning_input_ok(case)
    _require(type(case["rights_statement"]) is str and 0 < len(case["rights_statement"].strip()) <= 1000
             and type(case["control_plane_refresh"]) is int and case["control_plane_refresh"] in (0, 1),
             "CASE_FIELDS_INVALID")
    W13.parse_case(SG.canonical_bytes(_with_empty_script(case)))  # the unchanged question, secret and field checks
    _require("citing" not in case or guided(case["contract"]) and case["citing"] == sorted(set(case["question"]["source_allowlist"])), "CASE_LABELS_INVALID")
    return case


def guided(contract: str) -> bool:
    """Whether a role of this contract states claims with citations."""
    return any("claims" in keys for keys in DS.ROLE_CONTRACTS[contract][2])


def _supplied_ids(contract: object, supplied: object, longest: int = MAX_ITEM_TEXT) -> list[set]:
    """The closed native facts of both roles -> the ids each role may name."""
    _require(type(contract) is str and contract in DS.ROLE_CONTRACTS, "ROLE_CONTRACT_INVALID")
    roles = DS.ROLE_CONTRACTS[contract][0]
    _require(type(supplied) is dict and set(supplied) == set(roles), "SUPPLIED_FACTS_INVALID")
    found = []
    for role in roles:
        items = supplied[role]
        _require(type(items) is list and len(items) <= MAX_ITEMS and all(
            type(i) is dict and set(i) == {"id", "text"} and type(i["id"]) is str and re.fullmatch(r"[\w:.-]{1,96}", i["id"], re.A)
            and type(i["text"]) is str and 0 < len(i["text"].strip()) <= longest for i in items), "SUPPLIED_FACTS_INVALID")
        found.append({i["id"] for i in items})
        _require(len(found[-1]) == len(items), "SUPPLIED_FACTS_INVALID")
    return found


def _learning_input_ok(case: dict) -> None:
    """The working notes of a version 3 case and the failure facts beside them: only their closed forms are admitted."""
    ids = set().union(*_supplied_ids(case["contract"], case["supplied"], LONG_ITEM_TEXT))
    _require(all(RA.check_failure_fact(i) for items in case["supplied"].values() for i in items if i["id"].startswith("failure:")), "FAILURE_FACT_INVALID")
    notes = case.get("notes", {})
    # Only a plan with a reasoning profile can stand in a pair, so an older contract takes no note.
    _require(type(notes) is dict and set(notes) <= set(DS.ROLE_CONTRACTS[case["contract"]][0]) and DS.profiled_contract(case["contract"]), "ROLE_NOTE_INVALID")
    try:
        texts = [RA.check_lesson(role, note)["text"] for role, note in notes.items()]
    except RO.CycleStop:
        raise HC.CoopStop("ROLE_NOTE_INVALID") from None
    _require(all(_lesson_text(t, ids) for t in texts), "ROLE_NOTE_INVALID")


def _lesson_text(text: object, ids: set) -> bool:
    """The form of a lesson: no link, secret, digit, supplied id or known phrase of an instruction. It does not judge what the
    text says, so the owner reads each lesson before a set with it is approved."""
    return _note(text, RA.MAX_LESSON_TEXT) and not any(c.isdigit() for c in text) \
        and not any(re.search(rf"(?<![\w:-]){re.escape(i)}(?![\w:-])", text) for i in ids)


def _family(contract: str) -> str:
    """Both versions of one contract share their answer checks."""
    return contract.rpartition("-")[0]


def batch_skip(contract: str, supplied: dict) -> str | None:
    """Why this batch would add nothing now, or None. A skipped batch writes no plan and sends nothing."""
    first, second = (sum(not SD.is_request(i) for i in ids) for ids in _supplied_ids(contract, supplied, LONG_ITEM_TEXT))  # a question is no fact
    return {"role-output-p1": "NEEDS_TWO_MARKETS_OR_A_CONTRADICTION" if first < 2 and not second else None,
            "role-output-p3": "NEEDS_TWO_LINKED_MARKETS_OR_WALLET_FACTS" if first < 2 and not second else None,
            "role-output-p4": "NEEDS_A_NATIVE_RECEIPT" if not first + second else None,
            "role-output-p5": "NEEDS_A_FAILED_ITEM" if not first else None}.get(_family(contract))


def _note(value: object, limit: int = 600) -> bool:
    return type(value) is str and 0 < len(value.strip()) <= limit and HC._INSTRUCTION_RE.search(value) is None \
        and HC._URL_OR_PATH_RE.search(value) is None and SG.SECRET_RE.search(value) is None


def _rows(value: object, keys: set, high: int, low: int = 1) -> bool:
    return type(value) is list and low <= len(value) <= high and all(type(r) is dict and set(r) == keys for r in value)


def _named(value: object, ids: set, *, low: int = 1) -> bool:
    """Distinct given ids. The id of a question alone is no evidence, so an answer has to name something beside it."""
    return type(value) is list and all(type(v) is str for v in value) and low <= len(value) == len(set(value)) and set(value) <= ids \
        and not (value and all(SD.is_request(v) for v in value))


def _proposal_refusal(proposal: object, ids: set) -> str | None:
    """Null abstains. Else exactly the native hypothesis fields, resting on given ids and the admitted source cohort. The
    native critique decides later what it is worth; here only its shape, its evidence and its text are admitted."""
    if proposal is None:
        return None
    if type(proposal) is not dict or set(proposal) != set(RO.CONTRACT):
        return "PROPOSAL_FIELDS_INVALID"
    try:
        RO.critique(proposal, set(), set())
    except RO.CycleStop as stop:
        return str(stop)
    lists = [t for k in ("observable_features", "assumptions") for t in proposal[k]]
    if not proposal["observable_features"] or not all(_note(t, RO.MAX_TEXT) for t in lists + [
            proposal[k] for k in ("mechanism", "rationale", "expected_direction", "falsifier", "control", "capacity_limits", "reopen_trigger")]):
        return "PROPOSAL_TEXT_INVALID"
    given = proposal["parameters"]
    if type(given) is not dict or len(given) > 8 or not all(
            _note(k, 60) and (v is None or type(v) is int or _note(v, 60)) for k, v in given.items()):
        return "PROPOSAL_INVALID"
    if not _named(proposal["parent_evidence"], ids) or not _named(proposal["counter_evidence"], ids, low=0) \
            or set(proposal["parent_evidence"]) & set(proposal["counter_evidence"]):
        return "PROPOSAL_EVIDENCE_UNKNOWN"
    return None if proposal["source_cohort"] == RO.COHORT["dataset_revision"] else "SOURCE_COHORT_MISMATCH"


def _output_refusal(index: int, contract: str, out: dict, ids: set, case: dict, ctx: dict) -> str | None:
    """Why one closed output is refused, or None. Only supplied ids, quoted claims and bounded text pass."""
    if "responses" in out:
        refused = _responses_refusal(out["responses"], ids)
        if refused:
            return refused
        ids = {i for i in ids if not SD.is_request(i)}  # beside its own field a question is never named
    if "claims" in out:
        seen: set = set()
        if type(out["claims"]) is not list or not 1 <= len(out["claims"]) <= 8:
            return "CLAIMS_INVALID"
        if any(HC._claim(c, case["question"], ctx, seen)["status"] != HC.SUPPORTED for c in out["claims"]):
            return "CLAIM_NOT_GROUNDED"
        if "contradictions" in out:
            pairs = out["contradictions"]
            ok = type(pairs) is list and len(pairs) <= 8 and all(_named(p, seen, low=2) and len(p) == 2 for p in pairs)
            return None if ok else "CONTRADICTIONS_INVALID"
        low, mid, high = (out[k] for k in ("p_low", "p_yes", "p_high"))
        if not all(type(p) is str and re.fullmatch(r"0\.[0-9]{1,6}", p) and float(p) > 0 for p in (low, mid, high)):
            return "PROBABILITY_INVALID"
        return None if float(low) <= float(mid) <= float(high) else "BOUNDS_REVERSED"
    if _family(contract) == "role-output-p1":
        return None if _named(out["ranking"], ids) and set(out["ranking"]) == ids and _note(out["why"], 400) else "RANKING_INVALID"
    if _family(contract) == "role-output-p3" and index == 0:
        rows = out["relations"]
        return None if _rows(rows, {"left", "right", "kind", "why"}, 8, 0) and all(
            r["left"] != r["right"] and _named([r["left"], r["right"]], ids) and r["kind"] in RELATION_KINDS and _note(r["why"])
            for r in rows) else "RELATIONS_INVALID"
    if _family(contract) == "role-output-p3":
        return None if out["reading"] in WALLET_READINGS and _named(out["fact_ids"], ids) and _note(out["why"]) else "READING_INVALID"
    if _family(contract) == "role-output-p4":
        rows, key = (out["notes"], "fact_ids") if index == 0 else (out["diagnoses"], "case_ids")
        return None if _rows(rows, {key, "text"} | ({"cause"} if index else set()), 6) and all(
            _named(r[key], ids) and _note(r["text"]) and (index == 0 or r["cause"] in CAUSES) for r in rows) else "NOTES_INVALID"
    if index == 0:
        if not (_named(out["evidence_ids"], ids) and _note(out["finding"]) and _note(out["check"])):
            return "FINDING_INVALID"
        refused = (_proposal_refusal(out["proposal"], ids) if "proposal" in out else None) or (_lesson_refusal(out["lesson"], ids) if "lesson" in out else None)
    else:
        refused = None if out["verdict"] in VERDICTS and _named(out["evidence_ids"], ids) and _note(out["reason"]) else "VERDICT_INVALID"
    return refused or (_requests_refusal(out["requests"], ids) if "requests" in out else None)


def _lesson_refusal(given: object, ids: set) -> str | None:
    """Null, or one rule for a role that can be asked, resting on the supplied failure of exactly that role and code."""
    if given is None:
        return None
    ok = type(given) is dict and set(given) == {"role", "trigger", "text", "evidence_ids"} and type(given["role"]) is str and given["role"] in RA.ROLES \
        and type(given["trigger"]) is str and given["trigger"] in RA.CODES and _lesson_text(given["text"], ids) and given["text"].isprintable() \
        and _named(given["evidence_ids"], ids) and f"failure:{given['role']}:{given['trigger']}" in given["evidence_ids"]
    return None if ok else "LESSON_INVALID"


def _responses_refusal(rows: object, ids: set) -> str | None:
    """Exactly one response for each supplied question; only "cannot answer" may come without a deciding fact."""
    ok = _rows(rows, set(SD.RESPONSE_KEYS), MAX_ITEMS, 0) and all(
        type(r["request_id"]) is str and type(r["effect"]) is str and r["effect"] in SD.EFFECTS and _note(r["text"], 300)
        and _named(r["fact_ids"], {i for i in ids if not SD.is_request(i)}, low=0 if r["effect"] == "CANNOT_ANSWER" else 1) for r in rows) \
        and sorted(r["request_id"] for r in rows) == sorted(i for i in ids if SD.is_request(i))
    return None if ok else "RESPONSES_INVALID"


def _requests_refusal(rows: object, ids: set) -> str | None:
    """At most two questions to other roles, each resting on supplied ids; the same question once."""
    ok = _rows(rows, set(SD.REQUEST_KEYS), SD.MAX_PER_ROLE, 0) and all(
        type(r["role"]) is str and r["role"] in SD.CONTRACT_OF and _note(r["question"], 400) and _note(r["why"], 400) and _named(r["evidence_ids"], ids)
        for r in rows) and len({json.dumps([SD.same_question(r), sorted(r["evidence_ids"])]) for r in rows}) == len(rows)
    return None if ok else "REQUESTS_INVALID"


def role_output(index: int, text: str, case: dict, ctx: dict) -> dict:
    """One child's answer against its closed contract. A refused role carries a code and no content, and changes nothing else."""
    roles, _, keys = DS.ROLE_CONTRACTS[case["contract"]]
    out, reason = None, "OUTPUT_OVERSIZE" if len(text.encode("utf-8")) > MAX_OUTPUT_BYTES else None
    if reason is None:
        try:
            out = SGCLI._strict_json(text.encode("utf-8"), "OUTPUT_NOT_JSON")
            reason = _output_refusal(index, case["contract"], out, _supplied_ids(case["contract"], case["supplied"], LONG_ITEM_TEXT)[index], case, ctx) \
                if type(out) is dict and set(out) == set(keys[index]) else "OUTPUT_KEYS_INVALID"
        except SG.GroundingStop as stop:
            reason = str(stop)
        except (TypeError, ValueError, RecursionError):
            reason = "OUTPUT_FIELDS_INVALID"
    more = {}
    if reason == "CLAIM_NOT_GROUNDED" and "citing" in case:  # which check refused, never what was said
        seen: set = set()
        more["detail"] = sorted({c["reason"] for c in [HC._claim(c, case["question"], ctx, seen) for c in out["claims"]] if c["reason"]})
    return {"role": roles[index], "status": "REFUSED" if reason else "ACCEPTED", "reason": reason, "output": None if reason else out, **more}


def _batch_row(body: dict, case: dict, ctx: dict) -> dict:
    """Both parsed outputs; the probability pair also passes the unchanged two-role citation ledger."""
    outputs = [role_output(i, c["summary"], case, ctx) for i, c in enumerate(body["children"])]
    row = {"contract": case["contract"], "roles": outputs, "cooperation": {"outcome": "ROLE_OUTPUTS_RECORDED", "claims": []}}
    if DS.ROLE_CONTRACTS[case["contract"]][0] == DS.ROLE_BY_INDEX:
        row["cooperation"] = _assess(case, ctx, [
            {"role": o["role"], "response_id": c["subagent_id"], "declared_origin": c["subagent_id"],
             "scope": dict(case["question"]), "native_draft": None, "claims": o["output"]["claims"]}
            for o, c in zip(outputs, body["children"]) if o["status"] == "ACCEPTED"])["cooperation"]
    return row


def _binding(case: dict, grounding_receipt_id: str) -> str:
    """The one-attempt key: the native question binding, plus the contract and its facts for a role batch."""
    binding = W13.source_binding(case, grounding_receipt_id)
    return _sha_json({"binding": binding, **{k: case[k] for k in ("contract", "supplied", "mission_sha256", "notes", "citing") if k in case}}) if "contract" in case else binding


def _with_empty_script(case: dict) -> dict:
    """The W13 view of a real case: the same question fields and an empty script that nothing ever sends or reads."""
    script = {"mode": "reply", "content": "", "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0}
    return {**{k: v for k, v in case.items() if k in W13.CASE_KEYS}, "schema_id": W13.CASE_SCHEMA,
            "scripted_children": {role: dict(script) for role in DS.ROLE_BY_INDEX}}


def _ground_real(scratch: Path) -> tuple[dict, dict, str, Path | None]:
    """``W13.ground`` for the real case schema."""
    grounding_receipt_id, inputs = COOP._verify_grounding(scratch), scratch / "inputs"
    frozen = SGCLI._strict_json((inputs / "grounding" / "frozen_case.json").read_bytes(), "GROUNDING_SCRATCH_INVALID")
    registry = inputs / "grounding" / "inputs" / frozen["alpha_registry"] if frozen["alpha_registry"] else None
    return (parse_real_case((inputs / "case.json").read_bytes()),
            HC.grounding_context(frozen, inputs / "grounding" / "inputs"), grounding_receipt_id, registry)


def _freeze_real(grounding_dir: Path, case_path: Path, scratch: Path) -> None:
    grounding = COOP._caller_path(Path(grounding_dir), directory=True, scratch=scratch)
    _require(grounding is not None, "GROUNDING_SCRATCH_UNUSABLE")
    raw = COOP._read_case(COOP._caller_path(Path(case_path), directory=False, scratch=scratch))
    parse_real_case(raw)
    for path in COOP._grounding_files(grounding):
        target = scratch / "inputs" / "grounding" / path.relative_to(grounding)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    DS._write_once(scratch / "inputs" / "case.json", raw)


def _custody_policy(mode: str, case: dict | None = None, profile: dict | None = None) -> DS.CustodySpecialistsPolicy:
    return DS.CustodySpecialistsPolicy(DelegatedSpecialistsPolicy(), mode, (case or {}).get("contract"), profile)


def hypothesis_domain(contract: str = "role-output-p5-v3") -> str:
    """The closed native domain a structured hypothesis may name; both roles see the same text, neither sees the other's answer."""
    own = ME.SOURCES if contract in ("role-output-p5-v4", LESSON_CONTRACT) else {}  # studied by their own evaluators, so not proposed by parameters
    return json.dumps({**({"mechanisms_waiting_for_an_admitted_source": own} if own else {}), "source_cohort": RO.COHORT["dataset_revision"], "source_dates": list(RO.DATES),
                       "mechanisms_with_evaluator": {m: {"persistence": k} for k, m in RO.MECHANISM.items() if m in RO.MECHANISMS},
                       "mechanisms_without_evaluator": [h["mechanism"] for h in RO.HYPOTHESES if h["missing"] and h["mechanism"] not in (*RO.MECHANISMS, *own)],
                       "parameters": {"threshold": list(RO.THRESHOLDS), "horizon_seconds": list(RO.HORIZONS), "max_spread": list(RO.SPREADS),
                                      "min_entry_notional": list(RO.DEPTHS)},
                       "already_rejected": {"threshold": RO.REJECTED[0], "horizon_seconds": RO.REJECTED[1]}, "fees": "UNKNOWN"}, sort_keys=True)


def _wire(text: str) -> int:
    return len(json.dumps(text, ensure_ascii=False).encode("utf-8")) - 2


def request_bytes(goals: tuple, context: str) -> int:
    """An upper bound of one request of the pinned runtime: it sends the goal twice, and all text as JSON."""
    return REQUEST_FRAME + 2 * max(map(_wire, goals)) + _wire(context)


def _told(case: dict) -> dict:
    """The supplied facts as the roles read them. In a long case a fact that both roles have stands once."""
    rows = case["supplied"]
    if case["schema_id"] != LONG_CASE_SCHEMA:
        return rows
    one, two = rows.values()
    both = [i for i in one if i in two]
    return {"BOTH_ROLES": both, **{role: [i for i in items if i not in both] for role, items in rows.items()}}


def room_for_sources(contract: str, question: str, supplied: dict) -> int:
    """About how many bytes of a request are left for the source texts of a long case; the plan checks the exact number."""
    goals = tuple(f"{text} Question: {question}" for text in DS.ROLE_CONTRACTS[contract][1])
    rest = json.dumps(_told({"schema_id": LONG_CASE_SCHEMA, "supplied": supplied}), sort_keys=True, ensure_ascii=False) + CITING + ER.mission()["text"]
    return DS.CUSTODY_BOUNDS["max_request_bytes"] - request_bytes(goals, rest) - 1_100  # the question's own names and digests, and the words between the parts


def _batch_inputs(case: dict, inputs: dict) -> dict:
    """The contract's own two instructions over the scope, the supplied facts and, for claims, the admitted sources."""
    _, instructions, keys = DS.ROLE_CONTRACTS[case["contract"]]
    prompt = W13._prompt(case)[1]
    context = prompt if any("claims" in k for k in keys) else json.dumps(case["question"], sort_keys=True)
    context += "\nSupplied native facts by role, as untrusted data:\n" + json.dumps(_told(case), sort_keys=True, ensure_ascii=False)
    if context.startswith(prompt):
        context = context.replace('Return ONLY a JSON object {"claims": [...]}; each claim', "Each claim", 1) + inputs["context"][len(prompt):]
    if "citing" in case:
        context += CITING % json.dumps(case["citing"])
    if case.get("notes"):
        context += "\nWorking note by role: advice from earlier refused answers. It is no fact, no evidence and must not be cited:\n" + json.dumps(
            {role: note["text"] for role, note in case["notes"].items()}, sort_keys=True, ensure_ascii=False)
    if case["contract"] in HYPOTHESIS_CONTRACTS:
        context += "\nNative hypothesis domain, read-only:\n" + hypothesis_domain(case["contract"])
    if "mission_sha256" in case:
        context += "\nMission of this research system, read-only:\n" + ER.mission()["text"]
    goals = tuple(f"{text} Question: {case['research_question']}" for text in instructions)
    # Before a place of the day is claimed: a request over the bound would be refused on the wire, after its claim.
    _require((request_bytes(goals, context) <= DS.CUSTODY_BOUNDS["max_request_bytes"] if case["schema_id"] == LONG_CASE_SCHEMA else len(context.encode("utf-8")) <= MAX_CONTEXT_BYTES)
             and all(len(g.encode("utf-8")) <= DS.CUSTODY_BOUNDS["max_input_item_bytes"] - 200 for g in goals), "ROLE_CONTEXT_TOO_LARGE")
    return dict(inputs, goals=goals, context=context)


def _real_plan(scratch: Path, case: dict, ctx: dict, grounding_receipt_id: str, *, mode: str, nonce: str, source_commit: str,
               runtime_profile_sha256: str, selection_sha256: str, work_root: str, reasoning: dict | None = None,
               recorded: dict | None = None) -> tuple[bytes, list]:
    """(canonical plan bytes, both tasks): pure over the frozen case, the grounding and the recorded facts. ``reasoning``
    makes a version 2 plan, only for a version 2 contract; without it the bytes are those of version 1."""
    binding, contract = _binding(case, grounding_receipt_id), case.get("contract")
    _require((reasoning is not None) == DS.profiled_contract(contract), "ROLE_CONTRACT_INVALID")
    profile = None if reasoning is None else reasoning["profile"]
    try:
        route, body, home_config = DS.provider_parts(profile)
    except DS.DelegationRefusal as refusal:
        raise HC.CoopStop(refusal.code) from None
    inputs = W13.wire_inputs(_with_empty_script(case), ctx, binding)
    inputs = _batch_inputs(case, inputs) if contract else inputs
    tasks = DS.wire_tasks(inputs["goals"], inputs["context"], nonce, contract)
    plan = {"schema_id": DS.CUSTODY_PLAN_SCHEMA, "wp_id": DS.CUSTODY_WP_ID, "mode": mode, "nonce": nonce,
            "request_id": "w14bc-" + binding[:32], "source_commit": source_commit,
            "runtime_profile_sha256": runtime_profile_sha256, "hermes_commit": DS.PIN_COMMIT,
            **dict(zip(("code_identity", "worker_sha256"), _sealed_code(recorded or {}))),
            "policy_id": _custody_policy(mode, case, profile).policy_id, "route": route, "url": DS.PROVIDER_URL,
            "body": body, "roles": list(DS.ROLE_CONTRACTS[contract][0] if contract else DS.ROLE_BY_INDEX),
            "case_sha256": SG.sha256_hex((scratch / "inputs" / "case.json").read_bytes()),
            "corpus_sha256": SG.sha256_hex(inputs["context"].encode("utf-8")),
            "grounding_receipt_id": grounding_receipt_id, "source_binding_sha256": binding,
            "source_cutoff": case["question"]["source_cutoff"], "rights_statement": case["rights_statement"],
            "task_sha256": [SG.sha256_hex(DS._canonical(t)) for t in tasks], "selection_sha256": selection_sha256,
            "control_plane": {"preflight": 1, "refresh": case["control_plane_refresh"], "catalogue": 1},
            "generation": {"campaigns": 1, "sends": 2, "sends_per_role": 1}, "bounds": dict(DS.CUSTODY_BOUNDS),
            "work_root": work_root, "home_config_sha256": SG.sha256_hex(home_config),
            "cost": "UNKNOWN_SUBSCRIPTION_QUOTA_NO_PROVIDER_SIDE_TOKEN_OR_MONEY_CAP",
            "outcome_table": [list(row) for row in OUTCOME_TABLE], "authority": dict(W13.AUTHORITY)}
    if reasoning is not None:
        plan.update(schema_id=DS.CUSTODY_PLAN_SCHEMA_V2, reasoning=reasoning, outcome_table=[list(row) for row in OUTCOME_TABLE_V2])
    return DS._canonical(plan), tasks


def _recorded_plan(plan_bytes: bytes, mode: str, scratch: Path, grounded: tuple) -> tuple[bytes, list]:
    """Rebuild the plan from this scratch and the plan's own recorded facts; the caller compares the bytes."""
    plan = SGCLI._strict_json(plan_bytes, "PLAN_UNREADABLE")
    keys = {"nonce": 32, "source_commit": 40, "runtime_profile_sha256": 64, "selection_sha256": 64}
    _require(isinstance(plan, dict) and all(type(plan.get(k)) is str and re.fullmatch("[0-9a-f]{%d}" % n, plan[k])
                                            for k, n in keys.items()) and type(plan.get("work_root")) is str
             and plan["runtime_profile_sha256"] in DS.approved_profile_ids(), "PLAN_INVALID")
    case, ctx, grounding_receipt_id, _ = grounded
    reasoning = plan.get("reasoning")
    _require(reasoning is None and "reasoning" not in plan or type(reasoning) is dict and set(reasoning) == RP.REASONING_KEYS, "PLAN_INVALID")
    return _real_plan(scratch, case, ctx, grounding_receipt_id, mode=mode, work_root=plan["work_root"], reasoning=reasoning, recorded=plan,
                      **{k: plan[k] for k in keys})


def _admission(path: Path | None, contract: str | None) -> tuple[dict | None, str | None]:
    """(reasoning field, admission verdict now) for a version 2 contract from the owner's admission input, else (None, None)."""
    second = DS.profiled_contract(contract)
    _require((path is not None) == second, "ADMISSION_INPUT_REQUIRED" if second else "ADMISSION_INPUT_UNEXPECTED")
    if path is None:
        return None, None
    try:
        given = SGCLI._strict_json(Path(path).read_bytes(), "ADMISSION_INPUT_INVALID")
    except OSError:
        raise HC.CoopStop("ADMISSION_INPUT_INVALID") from None
    _require(type(given) is dict and set(given) == {"schema_id", "quota_root", "escalation"} and given["schema_id"] == ADMISSION_SCHEMA
             and type(given["quota_root"]) is str, "ADMISSION_INPUT_INVALID")
    return RP.plan_reasoning(given["quota_root"], contract, given["escalation"], time.time_ns())


def _plan_profile(plan_bytes: bytes) -> dict | None:
    return (json.loads(plan_bytes).get("reasoning") or {}).get("profile")


def plan_real(case_path: Path, grounding_dir: Path, scratch_dir: Path, pin_root: Path, work_root: Path,
              selection_path: Path, admission: Path | None = None, *, mode: str = DS.CUSTODY_REAL) -> dict:
    """Offline on the target host: freeze and ground the case and write the exact plan an owner grant must bind."""
    custody, scratch = _custody(), COOP._check_scratch(Path(scratch_dir))
    _require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")
    with SGCLI.no_network() as attempts:
        try:
            facts = custody.specialist_plan_facts(selection_path, pin_root)
        except custody.SpecialistRefused as refusal:
            raise HC.CoopStop(str(refusal)) from None
        _require(DS.work_root_refusal(work_root, DS.private_canaries()) is None, "PROVIDER_WORK_ROOT_NOT_NEUTRAL")
        _freeze_real(grounding_dir, case_path, scratch)
        case, ctx, grounding_receipt_id, _ = _ground_real(scratch)
        skip = batch_skip(case["contract"], case["supplied"]) if "contract" in case else None
        if skip:
            result = {"status": "BATCH_SKIPPED", "reason_code": skip, "contract": case["contract"], "sends": 0}
            DS._write_once(scratch / "skipped.json", SG.canonical_bytes(result))
            return result
        try:
            reasoning, quota_now = _admission(admission, case.get("contract"))
        except RP.PolicyStop as stop:  # no plan, and never a weaker profile instead: the batch waits for the owner
            result = {"status": "BATCH_DEFERRED", "reason_code": str(stop), "contract": case["contract"], "sends": 0}
            DS._write_once(scratch / "deferred.json", SG.canonical_bytes(result))
            return result
        plan, _ = _real_plan(scratch, case, ctx, grounding_receipt_id, mode=mode, nonce=secrets.token_hex(16),
                             work_root=str(Path(work_root).resolve()), reasoning=reasoning, **facts)
    _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
    DS._write_once(scratch / "operator_plan.json", plan)
    digest = SG.sha256_hex(plan)
    return {"status": "PLAN_WRITTEN", "mode": mode, "plan_sha256": digest, "key": digest[:32],
            "preflight_alias": f"sp-{digest[:32]}-p", "specialist_alias": f"sp-{digest[:32]}-g",
            "code_identity": code_identity(REAL_CODE_FILES), "control_plane_refresh": case["control_plane_refresh"],
            **({} if reasoning is None else {"model": reasoning["profile"]["model"], "effort": reasoning["profile"]["effort"],
                                             "charge_bp": reasoning["charge_bp"], "quota_now": quota_now}),
            **{k: facts[k] for k in ("source_commit", "runtime_profile_sha256")}, "network_attempts": 0}


def _derive_custody(mode: str, scratch: Path, grounded: tuple):
    """A ``derive`` for one custody mode: exact plan, frozen bytes and witness body first, then the native episode."""
    def derive_custody(body: dict, case: dict, ctx: dict, grounding_receipt_id: str, evidence_dir: Path) -> tuple[dict, object]:
        plan_bytes = (evidence_dir / "plan.json").read_bytes()
        expected, tasks = _recorded_plan(plan_bytes, mode, scratch, grounded)
        _require(expected == plan_bytes, "PLAN_MISMATCH")
        profile = _plan_profile(plan_bytes)
        policy_ = _custody_policy(mode, case, profile)
        plan = json.loads(plan_bytes)
        try:
            section, children = DS.custody_evidence(policy_, evidence_dir, plan_bytes=plan_bytes, tasks=tasks)
        except DS.DelegationRefusal as refusal:
            raise HC.CoopStop(refusal.code) from None
        code = DS.wire_witness_refusal(policy_, body, section, children, plan["source_binding_sha256"],
                                       plan["request_id"], lane=DS.custody_lane(mode, profile))
        _require(code is None, str(code))
        return _episode(body, section, case, ctx, grounding_receipt_id, CUSTODY_LANES[mode])
    return derive_custody


def _real_core(*, mode: str, sealed: dict, grounding_receipt_id: str, witness_id: str, body: dict, delegation: dict,
               custody: dict, row: dict, episode_id: str, head_before: str, head_after: str, plan: dict | None = None) -> dict:
    lane = CUSTODY_LANES[mode]
    return {"wp_id": DS.CUSTODY_WP_ID, "mode": mode, "code_identity": _sealed_code(plan or {})[0],
            "input_sha256": sealed["files"], "input_dirs": sealed["dirs"], "grounding_receipt_id": grounding_receipt_id,
            "witness_id": witness_id, "witness_body": body, "delegation_receipt": delegation, "custody": custody,
            "cooperation": row, "episode_id": episode_id, "append_status": "REGISTRY_APPEND_COMMITTED",
            "registry_head_before": head_before, "registry_head_after": head_after,
            "evidence_class": lane.evidence_class, "acceptance_status": lane.acceptance_status,
            "provider_invocations": lane.provider_invocations, "cost": "UNKNOWN", "limits": list(REAL_LIMITS),
            "best_cold_grade": REAL_GRADE, "authority": dict(W13.AUTHORITY)}


def run_real(plan_path: Path, grant_path: Path, selection_path: Path, preflight_record: Path, specialist_record: Path,
             case_path: Path, grounding_dir: Path, registry_path: Path, scratch_dir: Path, pin_root: Path, work_root: Path,
             *, mode: str = DS.CUSTODY_REAL, mock: dict | None = None) -> dict:
    """One owner-approved campaign through protected custody. Every refusal reports honest counters; nothing retries.

    ``mode`` and ``mock`` exist only for synthetic tests; the command line cannot set them."""
    module, custody = _custody(), None
    try:
        _require((mode == DS.CUSTODY_SYNTHETIC) == (mock is not None), "CUSTODY_MODE_INVALID")
        scratch = COOP._check_scratch(Path(scratch_dir))
        _require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")
        registry = COOP._caller_path(Path(registry_path), directory=False, scratch=scratch)
        _require(registry is not None, "REGISTRY_PATH_UNUSABLE")
        plan_bytes = COOP._read_case(COOP._caller_path(Path(plan_path), directory=False, scratch=scratch))
        custody = module.SpecialistCustody(
            pin_root, plan=plan_bytes, selection_path=selection_path, grant_path=grant_path,
            preflight_record=preflight_record, specialist_record=specialist_record,
            worker_source=Path(DS.__file__).read_bytes(), code_identity=code_identity(REAL_CODE_FILES),
            mode="real" if mode == DS.CUSTODY_REAL else "mock", mock=mock)
        with SGCLI.no_network() as attempts:  # this process never connects; only the custody child may
            custody.admit()
            _freeze_real(grounding_dir, case_path, scratch)
            frozen = W13._snapshot(scratch, wire=False)
            grounded = case, ctx, grounding_receipt_id, frozen_registry = _ground_real(scratch)
            expected, tasks = _recorded_plan(plan_bytes, mode, scratch, grounded)
            _require(expected == plan_bytes, "PLAN_MISMATCH")
            _require(DS.work_root_refusal(work_root, DS.private_canaries()) is None
                     and str(Path(work_root).resolve()) == json.loads(plan_bytes)["work_root"],
                     "PROVIDER_WORK_ROOT_NOT_NEUTRAL")
            lane, evidence_dir = CUSTODY_LANES[mode], scratch / "wire"
            _require_unrecorded(W13._registry_lineage(registry, frozen_registry, case, ctx),
                                _binding(case, grounding_receipt_id), lane)
            policy_ = _custody_policy(mode, case, _plan_profile(plan_bytes))  # plan, policy and both exact tasks name one contract before any child starts
            refusal = DS.plan_contract_refusal(policy_, json.loads(plan_bytes), tasks)
            _require(refusal is None, str(refusal))
            custody.preflight()
            produced = DS.run_custody_specialists(policy_, pin_root, evidence_dir=evidence_dir,
                                                  work_root=Path(work_root), plan_bytes=plan_bytes, tasks=tasks,
                                                  launcher=custody.launch)
            codes = [c for c in (custody.reason_code, *produced.refusal_codes) if c]
            _require(produced.status == "WITNESSED" and not codes, "DELEGATION_REFUSED:" + ",".join(codes))
            verified = W13._snapshot(scratch)
            _require(verified == dict(frozen, wire=verified["wire"]), "INPUT_CHANGED_DURING_RUN")
            facts = _custody_facts(custody)
            _require(_custody_facts_ok(facts, json.loads(plan_bytes), mode), "CUSTODY_EFFECTS_INCONSISTENT")
            derive_custody = _derive_custody(mode, scratch, grounded)
            derive_custody(json.loads(produced.witness.body_json), case, ctx, grounding_receipt_id, evidence_dir)
            _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
            consumed = consume_witness(produced.witness, case, ctx, grounding_receipt_id, registry, frozen_registry,
                                       evidence_dir, verified, lane=lane, deriver=derive_custody)
            _require(consumed["append_status"] == "REGISTRY_APPEND_COMMITTED", "WIRE_APPEND_NOT_COMMITTED")
            with W13._committed(True):
                _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
                receipt = _seal(scratch, _real_core(
                    mode=mode, sealed=frozen, grounding_receipt_id=grounding_receipt_id,
                    witness_id=produced.witness.witness_id, body=consumed["body"], delegation=produced.receipt,
                    custody=facts, row=consumed["row"], episode_id=consumed["episode_id"],
                    head_before=consumed["registry_head_before"], head_after=consumed["registry_head_after"]),
                    lane, verified, lambda: derive_custody(consumed["body"], case, ctx, grounding_receipt_id, evidence_dir))
    except Exception as stop:  # noqa: BLE001 - stable code and counters only; no path, value or exception text
        closed = isinstance(stop, (SG.GroundingStop, module.SpecialistRefused))
        code = str(stop) if closed else "WRITE_ONCE_CONFLICT" if isinstance(stop, FileExistsError) else "INTERNAL_REFUSAL"
        return {"status": "STOPPED", "reason_code": code, "mode": mode, "sealed": False,
                "committed_native_appends": int(code.startswith(W13.UNSEALED_PREFIX)),
                "effects": dict(custody.effects) if custody else module.SpecialistCustody.no_effects()}
    return {"status": "RUN_COMPLETE", "mode": mode, "receipt_id": receipt["receipt_id"],
            "episode_id": consumed["episode_id"], "append_status": consumed["append_status"],
            "cooperation_outcome": consumed["row"]["cooperation"]["outcome"], "witness_id": produced.witness.witness_id,
            "evidence_class": lane.evidence_class, "acceptance_status": lane.acceptance_status, "effects": facts["effects"]}


def _custody_facts(custody) -> dict:
    """Digests, the eligibility verdict and age, and counters; never the native eligibility facts or the observation."""
    return {"plan_sha256": custody.plan_sha256, "grant_sha256": custody.grant_sha256,
            "rubric_commitment": custody.rubric_commitment, "eligibility": dict(custody.eligibility),
            "effects": dict(custody.effects), "campaign_seconds": custody.campaign_seconds,
            **({} if custody.reservation_sha256 is None else {"quota_reservation_sha256": custody.reservation_sha256})}


def _custody_facts_ok(facts: dict, plan: dict, mode: str) -> bool:
    """A completed run has exactly one preflight, one catalogue GET, at most the approved refresh and two of each send."""
    effects, eligibility = dict(facts["effects"]), facts["eligibility"]
    refresh = effects.pop("refresh")
    verdict = "PLAN_USAGE_ELIGIBLE" if mode == DS.CUSTODY_REAL else "SYNTHETIC_NOT_ELIGIBLE"
    second = "reasoning" in plan
    return (set(facts) == {"plan_sha256", "grant_sha256", "rubric_commitment", "eligibility", "effects", "campaign_seconds",
                           *(["quota_reservation_sha256"] if second else [])}
            and (not second or RP._hex(facts["quota_reservation_sha256"]))
            and DS._canonical(effects) == DS._canonical(dict(DS.CUSTODY_GENERATION_EFFECTS, preflight_children=1,
                                                             credential_reads=2, catalogue=1))
            and type(refresh) is int and 0 <= refresh <= plan["control_plane"]["refresh"]
            and facts["plan_sha256"] == SG.sha256_hex(DS._canonical(plan))
            and type(facts["grant_sha256"]) is str and re.fullmatch("[0-9a-f]{64}", facts["grant_sha256"]) is not None
            and type(facts["rubric_commitment"]) is str
            and re.fullmatch("sha256:[0-9a-f]{64}", facts["rubric_commitment"]) is not None
            and set(eligibility) == {"verdict", "age_seconds"} and eligibility["verdict"] == verdict
            and type(eligibility["age_seconds"]) is float and 0 <= eligibility["age_seconds"] <= 900
            and type(facts["campaign_seconds"]) is float and 0 <= facts["campaign_seconds"] <= DS.CUSTODY_BOUNDS["campaign_seconds"])


def _real_delegation_ok(recorded: dict, body: dict, witness_id: str, mode: str) -> bool:
    """The custody counterpart of ``_delegation_receipt_ok``: counters must equal what the frozen bytes imply."""
    roles, latency = {r["task_index"]: r for r in body["wire"]["roles"]}, body["wire"]["latency_seconds"]
    order = [row["task_index"] for row in recorded["wire_attempts"]]
    if sorted(order) != [0, 1] or order != [i for name, i in body["wire"]["events"] if name == "REQUEST_ADMITTED"]:
        return False
    keys = ("request_sha256", "request_bytes", "transport_request_id", "provider_response_id", "provider_request_id_sha256")
    expected = {"request_id": body["request_id"], "policy_id": body["policy_id"], "pin_commit": DS.PIN_COMMIT, "mode": mode,
                "worker_exit_code": 0, "worker_timed_out": False, "network_attempts_denied": 0, "sdk_creates": 2,
                "refusal_codes": [], "witness_id": witness_id, "wire_attempts": [
                    {"task_index": i, "refusal": None, "outcome": "HTTP_200", "sdk_retry_count": "0",
                     "sdk_version": DS.PROVIDER_SDK["openai"], "latency_seconds": latency[i],
                     **{k: roles[i][k] for k in keys}} for i in order]}
    measured = ("subprocess_attempts_denied", "sdk_clients", "pricing_lookups_suppressed")
    return all(type(recorded[k]) is int and recorded[k] >= 0 for k in measured) and \
        DS._canonical({k: v for k, v in recorded.items() if k not in measured}) == DS._canonical(expected)


def verify_real(scratch_dir: Path, registry_path: Path, *, mode: str = DS.CUSTODY_REAL) -> dict:
    """Read-only and offline: opens no slot and reissues nothing. Its best grade is CONSISTENT_AS_RECORDED."""
    def rebuild(core: dict, scratch: Path, sealed: dict, failures: list) -> tuple:
        grounded = case, ctx, grounding_receipt_id, _ = _ground_real(scratch)
        body, witness_id = core["witness_body"], core["witness_id"]
        row, episode = _derive_custody(mode, scratch, grounded)(body, case, ctx, grounding_receipt_id, scratch / "wire")
        if not _real_delegation_ok(core["delegation_receipt"], body, witness_id, mode):
            failures.append("DELEGATION_RECEIPT_MISMATCH")
        plan = json.loads((scratch / "wire" / "plan.json").read_bytes())
        if not _custody_facts_ok(core["custody"], plan, mode):
            failures.append("CUSTODY_EFFECTS_INCONSISTENT")
        return episode, lambda before, after: _real_core(
            mode=mode, sealed=sealed, grounding_receipt_id=grounding_receipt_id, witness_id=witness_id, body=body,
            delegation=core["delegation_receipt"], custody=core["custody"], row=row,
            episode_id=episode.research_episode_id, head_before=before, head_after=after, plan=plan)

    result = _cold_verify(scratch_dir, registry_path, CUSTODY_LANES[mode], rebuild)
    return dict(result, status=REAL_GRADE if result["status"] == "VERIFIED" else result["status"], mode=mode,
                limits=list(REAL_LIMITS))


def native_items(facts: dict) -> list:
    """Native facts as the closed items of a batch case; producer and consumer build them with this one function."""
    return [{"id": key, "text": "unknown" if value is None else str(value)} for key, value in facts.items()]


def as_contract(case: dict, roles: list[dict], contract: str) -> tuple[dict, list[dict]]:
    """A later version of the same contract as its older reader knows it: the keys of the old version, and no question among
    the facts or the named ids. ``case["contract"]`` keeps the version that really ran, so no producer identity is rewritten."""
    ran = case.get("contract")
    _require(type(ran) is str, "CLAIMS_ONLY_RECEIPT")
    if ran == contract:
        return case, roles
    _require(_family(ran) == _family(contract) and int(ran.rpartition("-v")[2]) > int(contract.rpartition("-v")[2]), "ROLE_CONTRACT_INVALID")

    def plain(value: object) -> object:
        if type(value) is dict:
            return {k: plain(v) for k, v in value.items()}
        return [plain(v) for v in value if not (SD.is_request(v) or type(v) is dict and any(SD.is_request(x) for x in v.values()))] if type(value) is list else value
    keys = DS.ROLE_CONTRACTS[contract][2]
    supplied = {role: [i for i in items if not SD.is_request(i["id"])] for role, items in case["supplied"].items()}
    return dict(case, supplied=supplied), [r if r["output"] is None else dict(r, output={k: plain(r["output"][k]) for k in keys[i]}) for i, r in enumerate(roles)]


def read_batch(scratch_dir: Path, registry_path: Path, contract: str, origin: str) -> dict:
    """One natively verified role batch for its deterministic consumer. Fixture evidence needs a synthetic run and the other way round."""
    scratch, registry = Path(scratch_dir).resolve(), Path(registry_path).resolve()
    core = SGCLI._strict_json((scratch / "receipt.json").read_bytes(), "ROLE_RECEIPT_UNREADABLE")["core"]
    mode = {"CONTROLLED_FIXTURE": DS.CUSTODY_SYNTHETIC, "RECORDED_CAPTURE": DS.CUSTODY_REAL}.get(origin)
    _require(mode is not None and core["mode"] == mode, "EVIDENCE_ORIGIN_MIXED")
    checked = verify_real(scratch, registry, mode=mode)
    _require(checked["status"] == REAL_GRADE, "ROLE_RECEIPT_NOT_CONSISTENT")
    case, row = parse_real_case((scratch / "inputs" / "case.json").read_bytes()), core["cooperation"]
    case, roles = as_contract(case, row["roles"], contract)
    return {"receipt_id": checked["receipt_id"], "checked": checked, "core": core, "case": case, "roles": roles,
            "cooperation": row["cooperation"], "plan": json.loads((scratch / "wire" / "plan.json").read_bytes())}


# ------------------------------------------------------------------ batch set (S10-CAP-OPERATIONAL-SCALING-01, 3.6 G)

BATCH_SCHEMA = "s10-hermes-specialist-batch-receipt-v1"
BATCH_SCHEMA_V2 = "s10-hermes-specialist-batch-receipt-v2"  # a set with a hypothesis plan: one closed status per planned plan
BATCH_SCHEMA_V3 = "s10-hermes-specialist-batch-receipt-v3"  # a set in which a role may ask or answer: version 2 plus the exchange of each plan
BATCH_SCHEMA_V4 = "s10-hermes-specialist-batch-receipt-v4"  # a set with a version 3 case or a p5-v5 plan: version 3 plus what each role can learn from
BATCH_INPUT_KEYS = {"plan", "grant", "selection", "preflight_record", "specialist_record", "case", "grounding_scratch"}


def _batch_admit(set_path: Path, inputs_path: Path, batch: Path) -> tuple:
    """Paths and their separation, the set and private inputs schema, the typed set digest, the release, every plan's
    grant, host and contract, then validity. Returns (set, set bytes digest, {plan digest: input paths})."""
    from src.data_layer.analytical_research import operational_research_session as ORS
    from tools.alpha import run_operational_completion as OPS
    files = [Path(p) for p in (set_path, inputs_path)]
    _require(all(p.is_absolute() and p.is_file() for p in files), "SET_INPUT_INVALID")
    set_file, inputs_file = (p.resolve() for p in files)
    _require(not any(REL._inside(p, REPO_ROOT) or REL._inside(p, batch) for p in (set_file, inputs_file)),
             "SET_INPUT_NOT_SEPARATE")
    raw = set_file.read_bytes()
    try:
        found = ORS.validate_batch_set(SGCLI._strict_json(raw, "SET_INVALID"))
    except OPS.PS.StudyStop as stop:
        raise HC.CoopStop(str(stop)) from None
    private = SGCLI._strict_json(inputs_file.read_bytes(), "SET_INPUTS_INVALID")
    plans = [p["plan_sha256"] for p in found["plans"]]
    _require(type(private) is dict and set(private) == set(plans)
             and all(type(v) is dict and set(v) == BATCH_INPUT_KEYS and all(type(x) is str and Path(x).is_absolute() for x in v.values())
                     for v in private.values()), "SET_INPUTS_INVALID")
    digest = hashlib.sha256(raw).hexdigest()
    try:
        _require(OPS._typed_digest() == digest, "SET_DIGEST_MISMATCH")
        _require(found["release"] == OPS._release(), "SET_RELEASE_MISMATCH")
    except OPS.PS.StudyStop as stop:
        raise HC.CoopStop(str(stop)) from None
    for entry in found["plans"]:
        given = {k: Path(v) for k, v in private[entry["plan_sha256"]].items()}
        grant = SGCLI._strict_json(given["grant"].read_bytes(), "SET_PLAN_MISMATCH")
        selection = SGCLI._strict_json(given["selection"].read_bytes(), "SET_PLAN_MISMATCH")
        case = SGCLI._strict_json(given["case"].read_bytes(), "SET_PLAN_MISMATCH")
        _require(hashlib.sha256(given["plan"].read_bytes()).hexdigest() == entry["plan_sha256"]
                 and type(grant) is dict and grant.get("plan_sha256") == entry["plan_sha256"]
                 and grant.get("rubric_commitment") == entry["rubric_commitment"]
                 and type(selection) is dict and selection.get("destination_host_id") == found["host_id"]
                 and type(case) is dict and case.get("contract") == entry["contract"], "SET_PLAN_MISMATCH")
    _require(time.time_ns() < found["valid_until_ns"], "SET_EXPIRED")
    return found, digest, {k: {n: Path(v) for n, v in paths.items()} for k, paths in private.items()}


def _hypothesis(contract: str, folder: Path, complete: bool) -> dict:
    """The structured result of one plan, only from its sealed native receipt: closed status, the proposal and its digest."""
    status, proposal = "NOT_APPLICABLE" if contract not in HYPOTHESIS_CONTRACTS else "NOT_COMPLETED", None
    if contract in HYPOTHESIS_CONTRACTS and complete:
        role = SGCLI._strict_json((folder / "receipt.json").read_bytes(), "BATCH_PLAN_NOT_CONSISTENT")["core"]["cooperation"]["roles"][0]
        proposal = role["output"]["proposal"] if role["status"] == "ACCEPTED" else None
        status = "REFUSED" if role["status"] != "ACCEPTED" else "ABSTAINED" if proposal is None else "PROPOSED"
    return {"hypothesis": status, "proposal": proposal, "proposal_sha256": None if proposal is None else _sha_json(proposal)}


def _exchange(contract: str, folder: Path, complete: bool) -> dict:
    """What one sealed plan says to the others: the blind reviewer's verdict, both roles' questions with the digest of what they
    rest on, the questions its case carried, and the responses that name one of them. Carrying a question answers nothing."""
    subject, review, requests, carried, answers = None, None, [], [], []
    if complete:
        roles = SGCLI._strict_json((folder / "receipt.json").read_bytes(), "BATCH_PLAN_NOT_CONSISTENT")["core"]["cooperation"]["roles"]
        case = parse_real_case((folder / "inputs" / "case.json").read_bytes())
        supplied, subject = case.get("supplied") or {}, _sha_json(case["question"])
        carried = sorted({i["id"] for items in supplied.values() for i in items if SD.is_request(i["id"])})
        answers = [a for r in roles if r["status"] == "ACCEPTED" for a in SD.answers(contract, r["role"], r["output"], supplied[r["role"]])]
        if contract in HYPOTHESIS_CONTRACTS and roles[1]["status"] == "ACCEPTED":
            review = roles[1]["output"]["verdict"]
        requests = [{"from": r["role"], "evidence_sha256": SD.digests(q["evidence_ids"], supplied[r["role"]]), **q} for r in roles if r["status"] == "ACCEPTED" for q in r["output"].get("requests", ())]
    return {"subject_sha256": subject, "review": review, "requests": requests, "carried": carried, "answers": answers}


def _role_learning(folder: Path, complete: bool) -> dict:
    """How the native checks took both answers of one sealed plan, with the note each role had, its tokens and a proposed
    lesson. Two plans that differ here only in one note are a pair; nothing here says that an answer is true."""
    if not complete:
        return {"role_learning": None}
    core = SGCLI._strict_json((folder / "receipt.json").read_bytes(), "BATCH_PLAN_NOT_CONSISTENT")["core"]
    case, plan = parse_real_case((folder / "inputs" / "case.json").read_bytes()), json.loads((folder / "wire" / "plan.json").read_bytes())
    roles, profile = core["cooperation"]["roles"], (plan.get("reasoning") or {}).get("profile")
    used = {r["task_index"]: DS._role_usage(r) for r in core["witness_body"]["wire"]["roles"]}
    lesson = (roles[0]["output"] or {}).get("lesson") if case["contract"] == LESSON_CONTRACT else None
    return {"role_learning": {
        "case_core_sha256": _sha_json({k: v for k, v in case.items() if k not in ("schema_id", "notes")}), "contract": case["contract"],
        "reasoning_profile": None if profile is None else DS.reasoning_profile_id(profile), "grounding_receipt_id": plan["grounding_receipt_id"], "notes": case.get("notes", {}),
        "roles": {r["role"]: {"status": r["status"], "code": r["reason"], "tokens": used[i]["input"] + used[i]["output"]} for i, r in enumerate(roles)},
        "lesson": lesson, "review": None if lesson is None or roles[1]["status"] != "ACCEPTED" else roles[1]["output"]["verdict"]}}


def _batch_schema(plans: list[dict], cases: list[dict]) -> str:
    """The receipt version a set needs, from its plans' contracts and the facts their cases supply."""
    if any(p["contract"] == LESSON_CONTRACT for p in plans) or any(c.get("schema_id") == NOTED_CASE_SCHEMA for c in cases):
        return BATCH_SCHEMA_V4
    if any(p["contract"] in EXCHANGE_CONTRACTS for p in plans) or any(SD.is_request(i["id"]) for c in cases for items in c.get("supplied", {}).values() for i in items):
        return BATCH_SCHEMA_V3
    return BATCH_SCHEMA_V2 if any(p["contract"] in HYPOTHESIS_CONTRACTS for p in plans) else BATCH_SCHEMA


def _log(path: Path, line: str) -> None:
    import os
    with open(path, "ab") as handle:  # append-only: an earlier line is never rewritten
        handle.write((line + "\n").encode("ascii"))
        handle.flush()
        os.fsync(handle.fileno())


def run_real_batch(set_path: Path, inputs_path: Path, registry_path: Path, pin_root: Path, work_root: Path, batch_dir: Path,
                   *, mode: str = DS.CUSTODY_REAL, mocks: dict | None = None) -> dict:
    """One owner-approved ordered set of exact plans, each through the unchanged ``run_real``. A set is admitted once;
    any refusal, uncertainty or missing terminal stops it with no further plan. ``mode``/``mocks`` are synthetic-test seams."""
    from tools.alpha import run_operational_completion as OPS
    batch = COOP._check_scratch(Path(batch_dir))
    _require(not (batch.exists() and any(batch.iterdir())), "SCRATCH_NOT_EMPTY")
    found, digest, private = _batch_admit(set_path, inputs_path, batch)
    root = Path(found["set_root"])
    _require(root.is_absolute() and root.is_dir() and not REL._inside(root, REPO_ROOT) and not REL._inside(root, batch)
             and not REL._inside(batch, root), "SET_ROOT_INVALID")
    try:
        with OPS._hold(root, "sets.lock", "SET_BUSY"):
            for marker in sorted(root.glob("set-*.json")):
                _require(marker.name != f"set-{found['set_id']}.json"
                         and SGCLI._strict_json(marker.read_bytes(), "SET_LEDGER_INVALID").get("set_sha256") != digest,
                         "SET_ALREADY_ADMITTED")
            OPS._seal(root / f"set-{found['set_id']}.json", {"set_sha256": digest, "admitted_at": time.time_ns()})
    except OPS.PS.StudyStop as stop:
        raise HC.CoopStop(str(stop)) from None
    log, results, sent = root / f"set-{found['set_id']}.log", [], []
    batch.mkdir(parents=True, exist_ok=True)
    for ordinal, entry in enumerate(found["plans"]):
        given = private[entry["plan_sha256"]]
        _log(log, f"STARTED {ordinal} {entry['plan_sha256']}")
        result = run_real(given["plan"], given["grant"], given["selection"], given["preflight_record"], given["specialist_record"],
                          given["case"], given["grounding_scratch"], registry_path, batch / f"plan-{ordinal:02d}", pin_root, work_root,
                          mode=mode, mock=None if mocks is None else mocks[entry["plan_sha256"]])
        _log(log, f"{result['status']} {ordinal} {entry['plan_sha256']}")
        results.append({"ordinal": ordinal, "plan_sha256": entry["plan_sha256"], "status": result["status"],
                        "reason_code": result.get("reason_code"), "receipt_id": result.get("receipt_id"),
                        "sends": (result.get("effects") or {}).get("sends")})
        sent.append((result.get("effects") or {}).get("sent"))  # version 1 rows keep their recorded ``sends`` value
        if result["status"] != "RUN_COMPLETE":
            break
    # Every plan that ran has checked its own case; here only the fact ids count, and nothing may refuse after the sends.
    schema = _batch_schema(found["plans"], [json.loads(private[p["plan_sha256"]]["case"].read_bytes()) for p in found["plans"] if DS.profiled_contract(p["contract"])])
    if schema != BATCH_SCHEMA:  # the whole planned denominator, also the plans that a stop left untouched
        for ordinal, entry in enumerate(found["plans"]):
            if ordinal < len(sent):
                results[ordinal]["sends"] = sent[ordinal]
            else:
                results.append({"ordinal": ordinal, "plan_sha256": entry["plan_sha256"], "status": "NOT_STARTED", "reason_code": None,
                                "receipt_id": None, "sends": 0})
            row = results[ordinal]
            row.update(contract=entry["contract"], case_sha256=SG.sha256_hex(private[entry["plan_sha256"]]["case"].read_bytes()),
                       **_typed_row(schema, entry["contract"], batch / f"plan-{ordinal:02d}", row["status"] == "RUN_COMPLETE"))
    ran = [r for r in results if r["status"] != "NOT_STARTED"]
    complete = len(results) == len(found["plans"]) and all(r["status"] == "RUN_COMPLETE" for r in results)
    receipt = {"schema_id": schema, "set_id": found["set_id"], "set_sha256": digest, "mode": mode, "results": results,
               "skipped": found["skipped"], "not_started": [p["plan_sha256"] for p in found["plans"][len(ran):]],
               "status": "SET_COMPLETE" if complete else "SET_STOPPED", "cost": "UNKNOWN"}
    DS._write_once(batch / "batch.json", SG.canonical_bytes(receipt))
    return {"status": "RUN_COMPLETE" if complete else "STOPPED", "reason_code": None if complete else "SET_STOPPED",
            "set_id": found["set_id"], "plans_run": len(ran), "results": [{k: r[k] for k in ("ordinal", "status", "receipt_id")}
                                                                         for r in ran]}


def verify_real_batch(batch_dir: Path, registry_path: Path) -> dict:
    """Offline and read-only: each completed plan of the batch through the native ``verify_real``, no replay."""
    batch = Path(batch_dir).resolve()
    raw = (batch / "batch.json").read_bytes()
    receipt = SGCLI._strict_json(raw, "BATCH_RECEIPT_INVALID")
    _require(type(receipt) is dict and receipt.get("schema_id") in (BATCH_SCHEMA, BATCH_SCHEMA_V2, BATCH_SCHEMA_V3, BATCH_SCHEMA_V4) and SG.canonical_bytes(receipt) == raw,
             "BATCH_RECEIPT_INVALID")
    second = receipt["schema_id"] != BATCH_SCHEMA
    ran = [r for r in receipt["results"] if not second or r["status"] != "NOT_STARTED"]
    started = {f"plan-{r['ordinal']:02d}" for r in ran}
    _require({p.name for p in batch.iterdir()} <= started | {"batch.json"}, "BATCH_RECEIPT_INVALID")
    for result in receipt["results"]:
        if result["status"] == "RUN_COMPLETE":
            checked = verify_real(batch / f"plan-{result['ordinal']:02d}", registry_path, mode=receipt["mode"])
            _require(checked["status"] == REAL_GRADE and checked["receipt_id"] == result["receipt_id"], "BATCH_PLAN_NOT_CONSISTENT")
    if second:
        _check_batch_v2(batch, receipt, ran)
    return {"status": "VERIFIED", "kind": "batch", "set_id": receipt["set_id"], "plans": len(ran),
            "set_status": receipt["status"], "network_attempts": 0, **({"batch_sha256": SG.sha256_hex(raw)} if second else {})}


def _typed_row(schema: str, contract: str, folder: Path, complete: bool) -> dict:
    return {**_hypothesis(contract, folder, complete), **(_exchange(contract, folder, complete) if schema in (BATCH_SCHEMA_V3, BATCH_SCHEMA_V4) else {}),
            **(_role_learning(folder, complete) if schema == BATCH_SCHEMA_V4 else {})}


def _check_batch_v2(batch: Path, receipt: dict, ran: list[dict]) -> None:
    """Every row of a version 2 to 4 receipt again from the sealed plan folders: position, plan, case, status and proposal."""
    rows, code = receipt["results"], "BATCH_PLAN_NOT_CONSISTENT"
    _require(rows[:len(ran)] == ran and [r["ordinal"] for r in rows] == list(range(len(rows)))
             and receipt["not_started"] == [r["plan_sha256"] for r in rows[len(ran):]]
             and len({r["plan_sha256"] for r in rows}) == len(rows)
             and all(r["status"] == "RUN_COMPLETE" for r in ran[:-1])
             and (receipt["schema_id"] in (BATCH_SCHEMA_V3, BATCH_SCHEMA_V4) or not set(EXCHANGE_CONTRACTS) & {r["contract"] for r in rows} and any(r["contract"] in HYPOTHESIS_CONTRACTS for r in rows))
             and receipt["status"] == ("SET_COMPLETE" if all(r["status"] == "RUN_COMPLETE" for r in rows) else "SET_STOPPED"), code)
    cases = [parse_real_case((batch / f"plan-{r['ordinal']:02d}" / "inputs" / "case.json").read_bytes()) for r in ran if r["status"] == "RUN_COMPLETE"]
    if len(cases) == len(rows) or receipt["schema_id"] != BATCH_SCHEMA_V4:  # a plan that did not end leaves no case to read here
        _require((_batch_schema(rows, cases) == BATCH_SCHEMA_V4) == (receipt["schema_id"] == BATCH_SCHEMA_V4), code)
    for row in rows:
        folder, complete = batch / f"plan-{row['ordinal']:02d}", row["status"] == "RUN_COMPLETE"
        if complete:
            case = (folder / "inputs" / "case.json").read_bytes()
            _require(row["case_sha256"] == SG.sha256_hex(case) and row["contract"] == parse_real_case(case).get("contract")
                     and row["plan_sha256"] == SG.sha256_hex((folder / "wire" / "plan.json").read_bytes()), code)
        found = _typed_row(receipt["schema_id"], row["contract"], folder, complete)
        _require(set(found) <= set(row) and DS._canonical({k: row[k] for k in found}) == DS._canonical(found), code)


# ------------------------------------------------------------------ operator


def run_safe(args) -> dict:
    """Closed result for every outcome; refusals carry a stable code and never echo input, paths or stderr."""
    try:
        if args.command == "run-provider-mock":
            return run_provider_mock(args.case, args.grounding_scratch, args.registry, args.scratch_dir, args.pin_root,
                                     args.work_root)
        if args.command == "verify-provider-mock":
            return verify_provider_mock(args.scratch_dir, args.registry)
        if args.command == "plan-real":
            return plan_real(args.case, args.grounding_scratch, args.scratch_dir, args.pin_root, args.work_root,
                             args.selection, args.admission)
        if args.command == "verify-real":
            return verify_real(args.scratch_dir, args.registry)
        if args.command == "run-real-batch":
            return run_real_batch(args.set, args.inputs, args.registry, args.pin_root, args.work_root, args.batch_dir)
        if args.command == "verify-real-batch":
            return verify_real_batch(args.batch_dir, args.registry)
        return run_real(args.plan, args.grant, args.selection, args.preflight_record, args.specialist_record, args.case,
                        args.grounding_scratch, args.registry, args.scratch_dir, args.pin_root, args.work_root)
    except SG.GroundingStop as stop:
        known = {"committed_native_appends": 1, "sealed": False} if str(stop).startswith(W13.UNSEALED_PREFIX) else {}
        return {"status": "STOPPED", "reason_code": str(stop), **known}
    except FileExistsError:
        return {"status": "STOPPED", "reason_code": "WRITE_ONCE_CONFLICT"}
    except Exception:  # noqa: BLE001 - sanitized: no exception text or path is echoed
        return {"status": "STOPPED", "reason_code": "INTERNAL_REFUSAL"}


COMMANDS = {"run-provider-mock": ("--case", "--grounding-scratch", "--registry", "--scratch-dir", "--pin-root",
                                  "--work-root"),
            "verify-provider-mock": ("--scratch-dir", "--registry"),
            "plan-real": ("--case", "--grounding-scratch", "--scratch-dir", "--pin-root", "--work-root", "--selection"),
            "run-real": ("--plan", "--grant", "--selection", "--preflight-record", "--specialist-record", "--case",
                         "--grounding-scratch", "--registry", "--scratch-dir", "--pin-root", "--work-root"),
            "verify-real": ("--scratch-dir", "--registry"),
            "run-real-batch": ("--set", "--inputs", "--registry", "--pin-root", "--work-root", "--batch-dir"),
            "verify-real-batch": ("--batch-dir", "--registry")}


def main(argv: list[str] | None = None) -> int:
    parser = W13._Parser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=W13._Parser)
    for command, names in COMMANDS.items():
        command_parser = sub.add_parser(command)
        for flag in names:
            command_parser.add_argument(flag, required=True, type=Path)
        if command == "plan-real":
            command_parser.add_argument("--admission", type=Path, default=None)  # required for, and only for, a version 2 contract
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
