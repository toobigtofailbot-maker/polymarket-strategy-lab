"""W14B provider-route specialists -> grounded cooperation -> advisory Alpha episode (S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE).

  run-provider-mock    --case CASE.json --grounding-scratch DIR --registry ALPHA.sqlite3 --scratch-dir DIR
                       --pin-root DIR --work-root DIR
  verify-provider-mock --scratch-dir DIR --registry ALPHA.sqlite3
  plan-real            --case CASE.json --grounding-scratch DIR --scratch-dir DIR --pin-root DIR --work-root DIR
  run-real             --plan PLAN.json --grant GRANT.json --ledger-dir DIR --pin-root DIR

Call path (mock lane): the W13 freeze and native ``run_source_grounding`` cold verification ->
``research_cooperation.grounding_context`` -> ``delegated_specialists.run_provider_specialists`` (genuine pinned
``delegate_task``; both tool-free leaf children run upstream's own codex_responses streaming path and the genuine
SDK Responses client on the approved route shape, into an in-memory SSE mock behind one atomic gate) -> exact
recomputation of every frozen byte -> one-shot claim -> native ``assess_question`` -> ``build_research_episode`` ->
``append_alpha_factory_records`` -> cold read. Evidence class OFFLINE_NATIVE_DELEGATION_PROVIDER_ROUTE_MOCK_TEST_ONLY.

Real lane: ``plan-real`` writes the exact offline operator plan; ``run-real`` checks a one-use owner grant against it
(absent, malformed, expired, replayed or mismatched grants refuse first), durably records the attempt, and then
refuses with REAL_CREDENTIAL_BRIDGE_NOT_AUTHORIZED: delegated children inherit the parent's credential, and no
credential bridge from the PROTECTED OAuth custody path exists or is authorized. No worker is launched, nothing is
sent and no credential is read on any path of this tool.

Exit codes: 0 RUN_COMPLETE / VERIFIED / IDEMPOTENT_VERIFIED / PLAN_WRITTEN, 1 refusal, tamper or BLOCKED, 2 usage.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import alpha_factory as AF  # noqa: E402
from src.data_layer.analytical_research import alpha_factory_registry as AFR  # noqa: E402
from src.data_layer.analytical_research import research_cooperation as HC  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS  # noqa: E402
from src.research_runtime.hermes_controlled_runtime.policy import DelegatedSpecialistsPolicy  # noqa: E402
from tools.alpha import run_hermes_cooperation as COOP  # noqa: E402
from tools.alpha import run_hermes_delegated_specialists as W13  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402

RECEIPT_SCHEMA = "s10-hermes-provider-receipt-v3"
RECEIPT_PREFIX = "hermesproviderreceipt:sha256:"
COOP_PREFIX = "hermesprovidercoop:sha256:"
SOURCE_PREFIX = "hermesprovidersource:sha256:"
PRODUCER_VERSION = "s10-hermes-delegated-specialists-real-acceptance"
OPERATOR_PLAN_SCHEMA = "s10-hermes-w14b-operator-plan-v1"
GRANT_SCHEMA = "s10-hermes-w14b-provider-grant-v1"
GRANT_FIELDS = {"schema_id", "grant_id", "issued_by", "issued_at", "expires_at", "plan_sha256", "code_identity",
                "profile_id", "route", "bounds", "max_attempts", "rubric_commitment"}
MAX_GRANT_BYTES = 16 << 10
MAX_GRANT_SECONDS = 24 * 3600
REAL_BLOCKER = "PROTECTED_CREDENTIAL_BRIDGE_AMENDMENT_REQUIRED"
OK_STATUSES = ("RUN_COMPLETE", "VERIFIED", "IDEMPOTENT_VERIFIED", "PLAN_WRITTEN")
CONDITIONS = {
    "W12_D002_R3-05": "CLOSURE_CANDIDATE_REAL_PROVIDER_ACCEPTANCE_BLOCKED",
    "W12_D002_R3-05-CITATIONS": "CLOSURE_CANDIDATE_REAL_PROVIDER_ACCEPTANCE_BLOCKED",
    "D001_RUNTIME_PROFILE": "APPROVED_WINDOWS_PROFILE_MATCH_LINUX_PROFILE_UNPROBED",
    "H1_OPENAI_CODEX_ROUTE": "PROFILE_OR_ROUTE_BLOCKED_NOT_ADMISSIBLE",
    "REAL_PROVIDER": "BLOCKED_" + REAL_BLOCKER,
    "TE": "DISABLED_NOT_RECOMMENDED",
    "STAGE_B": "UNCHANGED_NOT_AUTHORIZED",
}
CODE_FILES = (Path(__file__), Path(W13.__file__), Path(DS.__file__), Path(HC.__file__), Path(SG.__file__),
              Path(AF.__file__), Path(AFR.__file__))
_HEX64 = re.compile(r"[0-9a-f]{64}")
_require, _sha_json = W13._require, W13._sha_json


def code_identity() -> str:
    digest = hashlib.sha256()
    for path in CODE_FILES:
        digest.update(path.resolve().read_bytes())
    return "code:sha256:" + digest.hexdigest()


def policy() -> DS.ProviderSpecialistsPolicy:
    return DS.ProviderSpecialistsPolicy(DelegatedSpecialistsPolicy())


def provider_inputs(case: dict, ctx: dict, binding: str) -> dict:
    """The frozen v3 inputs: the W13 admissible-evidence context and reply fixtures under a distinct request id."""
    return dict(W13.wire_inputs(case, ctx, binding), request_id="w14b-" + binding[:32])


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
    question = dict(case["question"], labels={"counterevidence_in_corpus": False, "conflict_present": False},
                    submissions=[W13._submission(c, case) for c in body["children"]])
    row = HC.assess_question(0, question, ctx, set())
    _require(row["status"] == "VALID", "QUESTION_INVALID:" + str(row["reason"]))
    cooperation = row["cooperation"]
    _require(cooperation["outcome"] in W13.GROUNDED_OUTCOMES, "COOPERATION_NOT_GROUNDED:" + cooperation["outcome"])
    claims = cooperation["claims"]
    scope = case["question"]
    mapping = {
        "episode_version": "v1", "candidate_id": scope["candidate_id"],
        "hypothesis_family_id": case["hypothesis_family_id"], "predecessor_episode_id": None,
        "reopened_episode_id": None, "result_state": "DATA_INSUFFICIENT", "confidence_label": "very_low",
        "evidence_lanes": list(case["evidence_lanes"]),
        "exact_scope": {"question_id": scope["question_id"], "market_id": scope["market_id"],
                        "source_cutoff": scope["source_cutoff"]},
        "evidence_regime": {"evidence_class": DS.PROVIDER_EVIDENCE_CLASS,
                            "acceptance_status": DS.PROVIDER_ACCEPTANCE_STATUS,
                            "provider_invocations": DS.PROVIDER_INVOCATIONS},
        "research_question": case["research_question"].strip(),
        "thesis": "Two witnessed specialist children on the approved route shape produced grounded citations; "
                  "the evidence remains insufficient.",
        "tested_assumptions": ["Both specialists were witnessed native upstream leaf children bound by task index."],
        "evidence_for": [f"{c['role']} claim {c['claim_id']} cites a verified admitted quote" for c in claims
                         if c["status"] == HC.SUPPORTED and c["stance"] == "FOR"],
        "evidence_against": [f"{c['role']} claim {c['claim_id']} cites a verified admitted quote against the thesis"
                             for c in claims if c["status"] in (HC.SUPPORTED, HC.CONTRADICTED) and c["stance"] == "AGAINST"],
        "uncertainties": ["Citation integrity does not verify semantic truth of the cited sources."],
        "known_missing_data": ["Real provider-backed specialist acceptance is blocked on a PROTECTED credential bridge.",
                               "No independent semantic fact verification was performed."],
        "falsification_checks_performed": [
            f"FALSIFIER child citations checked by native research_cooperation: {cooperation['outcome']}."],
        "limitations": [f"Evidence class {DS.PROVIDER_EVIDENCE_CLASS}: in-memory provider-route mock only."],
        "what_would_change_the_conclusion": ["A separately granted and independently reviewed real specialist run."],
        "suggested_next_research_steps": ["Human review of the cited excerpts."],
        "source_reference_ids": list(case["source_reference_ids"]),
        "deterministic_evidence_refs": [grounding_receipt_id, COOP_PREFIX + _sha_json(cooperation),
                                        body["stable_binding"], SOURCE_PREFIX + binding, section["commitment"]],
        "material_change_basis": [], "producer_type": "OTHER_VALIDATED_ADVISORY", "producer_version": PRODUCER_VERSION,
        "producer_receipt_ref": section["commitment"], "research_as_of": scope["source_cutoff"],
        "creation_provenance": "offline_native_delegation_provider_route_mock_test_only", "human_review_required": True,
    }
    built = AF.build_research_episode(mapping)
    _require(built.is_valid, "EPISODE_INVALID:" + ",".join(built.error_codes))
    return row, built.record


def _require_unrecorded(snapshot: AFR.AlphaFactoryRegistrySnapshot, binding: str) -> None:
    """One provider-route attempt per frozen source binding and registry: a recorded one is never re-dispatched."""
    _require(not any(SOURCE_PREFIX + binding in e.record.deterministic_evidence_refs for e in snapshot.entries
                     if isinstance(e.record, AF.ResearchEpisode)), "PROVIDER_SOURCE_BINDING_ALREADY_RECORDED")


def consume_witness(witness: object, case: dict, ctx: dict, grounding_receipt_id: str, registry: Path,
                    frozen_registry: Path | None, evidence_dir: Path, verified: dict) -> dict:
    """Claim (one-shot), ground, check lineage, append one advisory episode and cold-reload. No append on any refusal."""
    _require(W13._snapshot(evidence_dir.parent) == verified, "WIRE_SNAPSHOT_CHANGED")
    try:
        body = DS.claim_witness(witness, prefix=DS.PROVIDER_WITNESS_PREFIX)
    except DS.DelegationRefusal as refusal:
        raise HC.CoopStop(refusal.code) from None
    row, episode = derive(body, case, ctx, grounding_receipt_id, evidence_dir)
    before = W13._registry_lineage(registry, frozen_registry, case, ctx)
    _require_unrecorded(before, W13.source_binding(case, grounding_receipt_id))
    _require(W13._snapshot(evidence_dir.parent) == verified, "WIRE_SNAPSHOT_CHANGED")
    appended = AFR.append_alpha_factory_records(registry, [episode])
    _require(appended.is_valid, "REGISTRY_APPEND_REJECTED:" + ",".join(appended.error_codes))
    with W13._committed(appended.status == "REGISTRY_APPEND_COMMITTED"):
        cold = AFR.load_and_verify_alpha_factory_registry(registry)
        _require(cold.is_valid and episode.research_episode_id in {e.record_id for e in cold.snapshot.entries},
                 "REGISTRY_COLD_READ_FAILED")
    return {"body": body, "row": row, "episode_id": episode.research_episode_id, "append_status": appended.status,
            "registry_head_before": before.head_entry_hash, "registry_head_after": cold.snapshot.head_entry_hash}


def _finalize(core: dict) -> dict:
    return {"schema_id": RECEIPT_SCHEMA, "receipt_id": RECEIPT_PREFIX + _sha_json(core), "core": core}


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
            receipt = _finalize(_core(
                files=frozen["files"], dirs=frozen["dirs"], grounding_receipt_id=grounding_receipt_id,
                witness_id=produced.witness.witness_id, body=consumed["body"], delegation=produced.receipt,
                row=consumed["row"], episode_id=consumed["episode_id"], head_before=consumed["registry_head_before"],
                head_after=consumed["registry_head_after"]))
            raw = json.dumps(receipt, sort_keys=True, indent=1, ensure_ascii=False).encode("utf-8")
            _require(len(raw) <= W13.MAX_WIRE_RECEIPT_BYTES, "RECEIPT_TOO_LARGE")
            check_provider(consumed["body"], evidence_dir, inputs)  # exact bytes again, right before the seal
            _require(W13._snapshot(scratch) == verified, "WIRE_SNAPSHOT_CHANGED")
            DS._write_once(scratch / "receipt.json", raw)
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


def verify_provider_mock(scratch_dir: Path, registry_path: Path) -> dict:
    """Cold recomputation of the exact v3 receipt from frozen bytes and the native registry; nothing re-runs or appends."""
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
            _require(receipt["schema_id"] == RECEIPT_SCHEMA, "RECEIPT_SCHEMA_INVALID")
            case, ctx, grounding_receipt_id, _ = W13.ground(scratch)
            body, witness_id = core["witness_body"], core["witness_id"]
            if witness_id != DS.PROVIDER_WITNESS_PREFIX + SG.sha256_hex(DS._canonical(body)):
                failures.append("WITNESS_ID_MISMATCH")
            row, episode = derive(body, case, ctx, grounding_receipt_id, scratch / "wire")
            profile_id = DS._strict_loads((scratch / "wire" / "plan.json").read_bytes())["profile_id"]
            if not _delegation_receipt_ok(core["delegation_receipt"], body, witness_id, profile_id):
                failures.append("DELEGATION_RECEIPT_MISMATCH")
            loaded = AFR.load_and_verify_alpha_factory_registry(Path(registry_path))
            heads = [e.entry_hash for e in loaded.snapshot.entries] if loaded.is_valid else []
            at = [i for i, e in enumerate(loaded.snapshot.entries) if e.record_id == episode.research_episode_id] \
                if loaded.is_valid else []
            if len(at) != 1 or at[0] == 0:
                failures.append("EPISODE_NOT_IN_REGISTRY")
            else:
                expected = _core(files=sealed["files"], dirs=sealed["dirs"], grounding_receipt_id=grounding_receipt_id,
                                 witness_id=witness_id, body=body, delegation=core["delegation_receipt"], row=row,
                                 episode_id=episode.research_episode_id, head_before=heads[at[0] - 1],
                                 head_after=heads[at[0]])
                if SG.canonical_bytes(core) != SG.canonical_bytes(expected):
                    failures.append("RECEIPT_CORE_MISMATCH")
                if receipt != _finalize(expected):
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


# ------------------------------------------------------------------ real lane: exact plan and one-use grant gate


def real_bounds() -> dict:
    """The real campaign envelope a grant must restate exactly: one attempt, two sends, no retry, no tools."""
    return dict(DS.PROVIDER_BOUNDS, max_attempts=1, automatic_retry=False, child_tools=[],
                output_token_cap="UNENFORCEABLE_IN_BODY",
                cost_cap="UNENFORCEABLE_SUBSCRIPTION_QUOTA_UNKNOWN")


def plan_real(case_path: Path, grounding_dir: Path, scratch_dir: Path, pin_root: Path, work_root: Path) -> dict:
    """Offline: freeze and ground the case and write the exact operator plan a separate grant must bind. Sends nothing."""
    scratch = COOP._check_scratch(Path(scratch_dir))
    _require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")
    with SGCLI.no_network() as attempts:
        W13.freeze(Path(grounding_dir), Path(case_path), scratch)
        case, ctx, grounding_receipt_id, _ = W13.ground(scratch)
        binding = W13.source_binding(case, grounding_receipt_id)
        inputs = provider_inputs(case, ctx, binding)
        profile_id, profile_status = DS.provider_profile(pin_root)
        _require(profile_id is not None, "PROFILE_OR_ROUTE_BLOCKED:" + profile_status)
        _require(DS.work_root_refusal(work_root, DS.private_canaries()) is None, "PROVIDER_WORK_ROOT_NOT_NEUTRAL")
    _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
    plan = {"schema_id": OPERATOR_PLAN_SCHEMA, "wp_id": DS.PROVIDER_WP_ID, "code_identity": code_identity(),
            "pin_commit": DS.PIN_COMMIT, "profile_id": profile_id, "policy_id": policy().policy_id,
            "route": dict(DS.PROVIDER_ROUTE), "url": DS.PROVIDER_URL, "body": dict(DS.PROVIDER_BODY),
            "bounds": real_bounds(), "case_sha256": SG.sha256_hex((scratch / "inputs" / "case.json").read_bytes()),
            "grounding_receipt_id": grounding_receipt_id, "source_binding_sha256": binding,
            "request_id": "w14b-real-" + binding[:32], "goals": list(inputs["goals"]),
            "context_sha256": SG.sha256_hex(inputs["context"].encode("utf-8")),
            "credential_custody": "EXISTING_PROTECTED_OAUTH_CUSTODY_ONLY_BRIDGE_NOT_IMPLEMENTED",
            "software_terminal_state": "BLOCKED", "blocker": REAL_BLOCKER, "authority": dict(W13.AUTHORITY)}
    DS._write_once(scratch / "operator_plan.json", json.dumps(plan, sort_keys=True, indent=1).encode("utf-8"))
    return {"status": "PLAN_WRITTEN", "plan_sha256": SG.sha256_hex((scratch / "operator_plan.json").read_bytes()),
            "software_terminal_state": "BLOCKED", "blocker": REAL_BLOCKER, "network_attempts": 0}


def _utc(value: object) -> datetime.datetime:
    _require(type(value) is str and value.endswith("Z"), "GRANT_INVALID")
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        raise HC.CoopStop("GRANT_INVALID") from None


def grant_refusal(grant_bytes: bytes | None, plan: dict, plan_sha256: str, ledger: Path, *, profile_id: str | None,
                  now: datetime.datetime) -> str | None:
    """Closed refusal for a one-use owner grant; None only for an exact, unexpired, unconsumed grant of this plan."""
    if grant_bytes is None:
        return "GRANT_ABSENT"
    try:
        _require(0 < len(grant_bytes) <= MAX_GRANT_BYTES, "GRANT_INVALID")
        _require(SG.SECRET_RE.search(grant_bytes.decode("utf-8", "replace")) is None, "GRANT_SECRET_MATERIAL")
        grant = SGCLI._strict_json(grant_bytes, "GRANT_INVALID")
        _require(isinstance(grant, dict) and set(grant) == GRANT_FIELDS and grant["schema_id"] == GRANT_SCHEMA
                 and type(grant["grant_id"]) is str and re.fullmatch(r"[a-z0-9-]{8,64}", grant["grant_id"])
                 and grant["issued_by"] == "Karl" and grant["max_attempts"] == 1, "GRANT_INVALID")
        issued, expires = _utc(grant["issued_at"]), _utc(grant["expires_at"])
        _require(issued < expires and (expires - issued).total_seconds() <= MAX_GRANT_SECONDS, "GRANT_INVALID")
        _require(issued <= now < expires, "GRANT_EXPIRED")
        _require(grant["plan_sha256"] == plan_sha256, "GRANT_PLAN_MISMATCH")
        _require(grant["code_identity"] == plan["code_identity"] == code_identity(), "GRANT_RELEASE_MISMATCH")
        _require(grant["profile_id"] == plan["profile_id"] == profile_id, "GRANT_PROFILE_MISMATCH")
        _require(grant["route"] == plan["route"] == DS.PROVIDER_ROUTE, "GRANT_ROUTE_MISMATCH")
        _require(grant["bounds"] == plan["bounds"] == real_bounds(), "GRANT_BUDGET_MISMATCH")
        _require(type(grant["rubric_commitment"]) is str and grant["rubric_commitment"].startswith("sha256:")
                 and _HEX64.fullmatch(grant["rubric_commitment"][7:]), "GRANT_RUBRIC_COMMITMENT_MISSING")
        _require(not (ledger / (grant["grant_id"] + ".attempt.json")).exists(), "GRANT_REPLAYED")
    except SG.GroundingStop as stop:
        return str(stop)
    return None


def run_real(plan_path: Path, grant_path: Path, ledger_dir: Path, pin_root: Path) -> dict:
    """The separately gated real lane: grant first, durable attempt record, then the credential-bridge blocker.

    No branch of this function launches a worker, opens a socket or reads a credential."""
    with SGCLI.no_network() as attempts:
        raw_plan = Path(plan_path).read_bytes() if Path(plan_path).is_file() else b""
        plan = SGCLI._strict_json(raw_plan, "PLAN_UNREADABLE")
        _require(isinstance(plan, dict) and plan.get("schema_id") == OPERATOR_PLAN_SCHEMA, "PLAN_INVALID")
        ledger = Path(ledger_dir)
        _require(ledger.is_absolute() and ledger.is_dir() and not COOP._inside(ledger.resolve(), REPO_ROOT),
                 "LEDGER_INVALID")
        grant_bytes = Path(grant_path).read_bytes() if Path(grant_path).is_file() else None
        profile_id, _ = DS.provider_profile(pin_root)
        code = grant_refusal(grant_bytes, plan, SG.sha256_hex(raw_plan), ledger, profile_id=profile_id,
                             now=datetime.datetime.now(datetime.timezone.utc))
        _require(code is None, str(code))
        grant = json.loads(grant_bytes)
        record = {"grant_id": grant["grant_id"], "plan_sha256": SG.sha256_hex(raw_plan), "attempted": 1, "sent": 0,
                  "completed": 0, "worker_launches": 0, "credential_reads": 0, "outcome": "BLOCKED_" + REAL_BLOCKER}
        DS._write_once(ledger / (grant["grant_id"] + ".attempt.json"), DS._canonical(record))  # the grant is consumed
    _require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
    return {"status": "BLOCKED", "reason_code": "REAL_CREDENTIAL_BRIDGE_NOT_AUTHORIZED", "blocker": REAL_BLOCKER,
            "grant_consumed": True, "worker_launches": 0, "real_provider_requests": 0, "credential_reads": 0}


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
            return plan_real(args.case, args.grounding_scratch, args.scratch_dir, args.pin_root, args.work_root)
        return run_real(args.plan, args.grant, args.ledger_dir, args.pin_root)
    except SG.GroundingStop as stop:
        known = {"committed_native_appends": 1, "sealed": False} if str(stop).startswith(W13.UNSEALED_PREFIX) else {}
        return {"status": "STOPPED", "reason_code": str(stop), **known}
    except FileExistsError:
        return {"status": "STOPPED", "reason_code": "WRITE_ONCE_CONFLICT"}
    except Exception:  # noqa: BLE001 - sanitized: no exception text or path is echoed
        return {"status": "STOPPED", "reason_code": "INTERNAL_REFUSAL"}


def main(argv: list[str] | None = None) -> int:
    parser = W13._Parser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=W13._Parser)
    flags = {"run-provider-mock": ("--case", "--grounding-scratch", "--registry", "--scratch-dir", "--pin-root",
                                   "--work-root"),
             "verify-provider-mock": ("--scratch-dir", "--registry"),
             "plan-real": ("--case", "--grounding-scratch", "--scratch-dir", "--pin-root", "--work-root"),
             "run-real": ("--plan", "--grant", "--ledger-dir", "--pin-root")}
    for command, names in flags.items():
        command_parser = sub.add_parser(command)
        for flag in names:
            command_parser.add_argument(flag, required=True, type=Path)
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
