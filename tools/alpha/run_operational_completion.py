"""Operational completion operator (S10-CAP-INTEGRATED-LIVE-OPS-01).

  capture  --plan FILE --approval FILE --scratch-dir DIR [--allow-network]
  study    --step STEP --study-dir DIR [--input FILE] [--research DIR] [--economics DIR] [--capture DIR ...]
  cycle    --economics DIR --limits FILE --scratch-dir DIR
  verify   --scratch-dir DIR | --study-dir DIR

``capture`` is default-off. It needs a plan, a separate approval record and the record digest typed at an interactive
terminal, then one durable attempt marker, and only then makes one native bounded public read-only run.
``study`` appends one step to a write-once journal: freeze, enrol, forecast, execution, capture-failure, close, release,
evaluate. Enrolment, a research forecast, an execution and the settlement read only verified receipts, and the study
keeps a copy of each under ``evidence/`` so that ``verify`` can derive every entry again from those bytes alone. ``cycle`` replays one admitted WP173 binding through the native paper engine on its own new journal, asks the
existing non-executing live preflight, and stops: it has no client and no order call. ``verify`` only reads and recomputes.

Nothing here grants an approval, accepts a study or adds an edge. A digest shows which bytes were approved, not who
approved them; a person with full control of this host can defeat that check.

Exit codes: 0 done, 1 refusal or tamper, 2 usage error.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import prospective_study as PS  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from src.data_layer.polymarket import market_truth as MT  # noqa: E402
from src.data_layer.polymarket import market_truth_data_api as API  # noqa: E402
from src.data_layer.polymarket import market_truth_runtime as RT  # noqa: E402
from src.data_layer.polymarket.market_truth_store import MarketTruthStore  # noqa: E402
from tools.alpha import run_execution_economics_spine as B3  # noqa: E402
from tools.alpha import run_related_market_alpha as REL  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402

CAPTURE_SCHEMA = "s10-real-capture-receipt-v1"
CYCLE_SCHEMA = "s10-paper-cycle-receipt-v1"
STUDY_SCHEMA = "s10-prospective-study-receipt-v1"
MAX_JSON_BYTES = 4 << 20
OK_STATUSES = ("RUN_COMPLETE", "VERIFIED", "STEP_RECORDED")
STOPS = (PS.StudyStop,) + B3.STOPS
STORE = "market_truth.sqlite3"
REGISTRY = "registry.sqlite3"
BATCH = 8  # native bound of one cold raw lookup at the default retry limit


def code_identity() -> str:
    data = b"".join(Path(p).resolve().read_bytes() for p in (__file__, PS.__file__))
    return "code:sha256:" + hashlib.sha256(data).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _release() -> str:
    """The exact checked-out release; a changed tracked file is not that release."""
    try:
        dirty, head = (subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True, timeout=30).stdout
                       for args in (("status", "--porcelain", "--untracked-files=no"), ("rev-parse", "HEAD")))
    except (OSError, subprocess.SubprocessError):
        raise PS.StudyStop("RELEASE_UNREADABLE") from None
    PS.require(not dirty.strip(), "RELEASE_TREE_CHANGED")
    return head.strip()


def _bytes(path: Path, code: str) -> bytes:
    PS.require(not REL._unsafe_entry(path, directory=False) and 0 < os.lstat(path).st_size <= MAX_JSON_BYTES, code)
    return path.read_bytes()


def _json(path: Path, code: str) -> object:
    return SGCLI._strict_json(_bytes(path, code), code)


def _seal(path: Path, value: object) -> None:
    """Create once and make durable; a second writer fails."""
    from tools.alpha.run_nine_role_coordination import _fsync_dir
    with open(path, "xb") as handle:
        handle.write(SG.canonical_bytes(value))
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_dir(path.parent)


def _tree(root: Path) -> dict:
    return {rel: B3.B2._sha(path) for rel, path in sorted(B3._walk(root).items()) if rel != "receipt.json"}


def _new(directory: object) -> Path:
    root = B3._scratch(directory)
    PS.require(not (root.exists() and any(root.iterdir())), "SCRATCH_NOT_EMPTY")  # write once, no hidden rerun
    return root


def _receipt(schema: str, core: dict, root: Path) -> dict:
    body = {"schema_id": schema, "core": core, "witness": _tree(root)}
    receipt = {**body, "receipt_id": f"{schema}:sha256:{PS.digest(body)}"}
    _seal(root / "receipt.json", receipt)
    return receipt


def _read_receipt(schema: str, root: Path) -> dict:
    raw = _bytes(root / "receipt.json", "RECEIPT_INVALID")
    receipt = SGCLI._strict_json(raw, "RECEIPT_INVALID")
    PS.require(type(receipt) is dict and set(receipt) == {"schema_id", "core", "witness", "receipt_id"}
               and receipt["schema_id"] == schema and type(receipt["core"]) is dict and raw == SG.canonical_bytes(receipt), "RECEIPT_INVALID")
    body = {k: receipt[k] for k in ("schema_id", "core", "witness")}
    PS.require(receipt["receipt_id"] == f"{schema}:sha256:{PS.digest(body)}" and receipt["witness"] == _tree(root), "RECEIPT_INVALID")
    return receipt


# ------------------------------------------------------------------ capture: admission before any store or connection


def _typed_digest() -> str:
    """Only an interactive terminal can supply the digest. There is no flag, variable or file for it."""
    PS.require(sys.stdin is not None and sys.stdin.isatty(), "OPERATOR_TERMINAL_REQUIRED")
    print("Type the SHA-256 of the approval record: ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline(200).strip()


def _state_root(value: str, others: tuple) -> Path:
    root = Path(value)
    PS.require(root.is_absolute() and not REL._unsafe_entry(root, directory=True)
               and os.path.normcase(str(root.resolve())) == os.path.normcase(os.path.abspath(root))
               and not any(REL._inside(root, o) or REL._inside(o, root) for o in others), "CAPTURE_STATE_ROOT_INVALID")
    return root


def _consume(root: Path, record: dict, record_sha256: str) -> dict:
    """Under one exclusive lock: re-read every earlier attempt, reserve the full ceilings and make that durable."""
    try:
        import fcntl
    except ImportError:
        raise PS.StudyStop("CAPTURE_PLATFORM_UNSUPPORTED") from None
    with open(root / "attempts.lock", "ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PS.StudyStop("CAPTURE_LEDGER_BUSY") from None
        earlier = [_json(path, "CAPTURE_LEDGER_INVALID") for path in sorted(root.glob("attempt-*.json"))]
        marker = PS.reserve(record, record_sha256, earlier, _now())
        _seal(root / f"attempt-{record['plan_sha256']}-{record_sha256}.json", marker)
    return marker


def _limits(plan: dict, used_calls: int = 0) -> MT.AcquisitionLimits:
    values = {native: plan["ceilings"][name] for name, native in PS.CEILINGS.items()}
    values["max_network_calls"] -= used_calls
    try:
        return MT.AcquisitionLimits(**values)
    except (MT.MarketTruthError, ValueError, TypeError):
        raise PS.StudyStop("CAPTURE_CEILING_ABOVE_NATIVE") from None


def admit(plan_path: Path, approval_path: Path, scratch: Path, allow_network: bool) -> tuple[dict, dict, int]:
    """Every check that must hold before a store or a connection exists. Returns (plan, marker, seconds)."""
    PS.require(all(Path(p).is_absolute() and not REL._unsafe_entry(Path(p), directory=False) for p in (plan_path, approval_path)),
               "CAPTURE_INPUT_INVALID")
    plan_file, record_file = Path(plan_path).resolve(), Path(approval_path).resolve()
    apart = (REPO_ROOT, plan_file.parent, scratch)
    PS.require(not any(REL._inside(record_file, o) for o in apart), "CAPTURE_APPROVAL_NOT_SEPARATE")
    plan_raw, record_raw = _bytes(plan_file, "CAPTURE_PLAN_INVALID"), _bytes(record_file, "CAPTURE_APPROVAL_INVALID")
    plan = PS.validate_plan(SGCLI._strict_json(plan_raw, "CAPTURE_PLAN_INVALID"))
    record = PS.validate_approval(SGCLI._strict_json(record_raw, "CAPTURE_APPROVAL_INVALID"))
    plan_sha256, record_sha256 = (hashlib.sha256(raw).hexdigest() for raw in (plan_raw, record_raw))
    seconds = PS.admit(plan, plan_sha256, record, record_sha256, _typed_digest(), _release(), PS.when(_now()))
    _limits(plan)  # a ceiling above a native limit refuses here
    PS.require(allow_network is True, "NETWORK_NOT_ALLOWED")
    root = _state_root(record["state_root"], (*apart, record_file.parent))
    return plan, _consume(root, record, record_sha256), seconds


def capture(plan_path: Path, approval_path: Path, scratch_dir: Path, allow_network: bool, transports: dict | None = None) -> dict:
    """One admitted native run. Supplying a transport makes a fixture by this code path, whatever the files say."""
    scratch = _new(scratch_dir)
    plan, marker, seconds = admit(plan_path, approval_path, scratch, allow_network)
    started = datetime.now(timezone.utc)
    scratch.mkdir(parents=True, exist_ok=True)
    _seal(scratch / "plan.json", plan)
    _seal(scratch / "attempt.json", marker)
    origin, seams = (PS.CAPTURED, {}) if transports is None else (PS.FIXTURE, transports)
    market, limits = plan["markets"][0], _limits(plan)
    # First the market page itself: identity, outcome order, fee schedule and, once closed, the payout.
    client = API.PublicMarketDataClient(limits, transport=seams.get("data_transport"), clock=seams.get("clock"))
    client._rate_limiter = RT.RateLimiter(limits)  # the same private seam the native runtime uses: one counted budget
    with MarketTruthStore(scratch / STORE, limits) as store:
        native = API.collect_public_page(client, store, "market-by-id", {"id": market["market_id"]})
    calls = client._rate_limiter.network_calls
    left = seconds - int((datetime.now(timezone.utc) - started).total_seconds())
    if native.status == "OK" and calls < plan["ceilings"]["requests"] and left >= 1:
        config = RT.MarketTruthRuntimeConfig(output_db=scratch / STORE, asset_ids=tuple(market["token_ids"]), duration_seconds=left,
                                             condition_id=market["condition_id"])
        rest = _limits(plan, calls)
        native = asyncio.run(RT.run_market_truth_runtime(config, asyncio.Event(), limits=rest) if transports is None
                             else RT._run_market_truth_runtime(config, asyncio.Event(), limits=rest, **seams))
    core = _capture_core(scratch, origin, {"status": native.status, "error_codes": list(native.error_codes),
                                           "stop_reason": native.stop_reason})
    receipt = _receipt(CAPTURE_SCHEMA, core, scratch)
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "evidence_origin": origin, "native": core["native"],
            "counts": core["counts"]}


def _query(store: Path, sql: str, args: tuple = ()) -> list:
    connection = sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return connection.execute(sql, args).fetchall()
    except sqlite3.Error:
        raise PS.StudyStop("CAPTURE_STORE_INVALID") from None
    finally:
        connection.close()


def _capture_core(scratch: Path, origin: str, native: dict) -> dict:
    """Recomputed from the sealed plan, marker and store; only the native end state is taken as reported."""
    plan = PS.validate_plan(_json(scratch / "plan.json", "CAPTURE_PLAN_INVALID"))
    marker, store = _json(scratch / "attempt.json", "CAPTURE_LEDGER_INVALID"), scratch / STORE
    counts = {"raw": _query(store, "SELECT COUNT(*) FROM raw_occurrences")[0][0],
              "accepted": _query(store, "SELECT COUNT(*) FROM normalized_occurrences WHERE status='ACCEPTED'")[0][0],
              "quarantined": _query(store, "SELECT COUNT(*) FROM normalized_occurrences WHERE status<>'ACCEPTED'")[0][0],
              "gaps": _query(store, "SELECT COUNT(*) FROM gap_events")[0][0]}
    first, last = _query(store, "SELECT MIN(received_at), MAX(received_at) FROM raw_occurrences")[0]
    return {"wp_id": PS.WP_ID, "code_identity": code_identity(), "corpus_class": PS.CORPUS_CLASS, "evidence_origin": origin,
            "evidence_ceiling": PS.CEILING[origin], "release": plan["release"], "plan_sha256": marker["plan_sha256"],
            "approval_record_sha256": marker["record_sha256"], "market": plan["markets"][0], "rights_sha256": PS.digest(plan["rights"]),
            "hosts": plan["hosts"], "reserved": marker["reserved"], "store_sha256": B3.B2._sha(store), "counts": counts,
            "first_received_at": first, "last_received_at": last, "native": native, "identity_proof": False, "paid_sources": 0}


def open_capture(directory: Path) -> tuple[dict, str]:
    """Cold check of one capture folder; returns (core, receipt id). Every consumer of captured bytes starts here."""
    directory = Path(directory)
    PS.require(set(B3._walk(directory)) == {"plan.json", "attempt.json", STORE, "receipt.json"}, "CAPTURE_LAYOUT_INVALID")
    receipt = _read_receipt(CAPTURE_SCHEMA, directory)
    core = receipt["core"]
    PS.require(core.get("evidence_origin") in PS.CEILING, "RECEIPT_INVALID")
    PS.require(core == _capture_core(directory, core["evidence_origin"], core.get("native")), "RECEIPT_CORE_MISMATCH")
    return core, receipt["receipt_id"]


def raw_rows(directory: Path, kind: str = "GAMMA", containing: str = "") -> list[dict]:
    """Archived rows of one source, each read back through the native cold raw validator."""
    store = Path(directory) / STORE
    ids = [row[0] for row in _query(store, "SELECT occurrence_id FROM raw_occurrences WHERE source_kind=? AND instr(raw_bytes, "
                                           "CAST(? AS BLOB)) > 0 ORDER BY received_at, occurrence_id", (kind, containing or "{"))]
    out = []
    for start in range(0, len(ids), BATCH):
        try:
            found = MarketTruthStore._read_raw_occurrences(store, ids[start:start + BATCH])
        except MT.MarketTruthError:
            raise PS.StudyStop("CAPTURE_STORE_INVALID") from None
        out += [{"occurrence_id": r.occurrence_id, "source_kind": r.source_kind, "received_at": r.received_at,
                 "body": bytes(r.raw_bytes)} for r in found]
    return out


def native_window(directory: Path, token_id: str, start: str, end: str):
    """The unmodified native continuity proof, over a private copy so the sealed store is never opened for writing."""
    from src.research_runtime import executable_edge as EE
    start, end = (PS.when(t).strftime("%Y-%m-%dT%H:%M:%S.%fZ") for t in (start, end))  # the native fixed-width spelling
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder).resolve() / STORE
        shutil.copyfile(Path(directory) / STORE, copy)
        try:
            with MarketTruthStore(copy) as store:
                return EE.build_native_market_truth_window(store, asset_id=token_id, start_received_at=start, end_received_at=end,
                                                           context=EE.NativeMarketTruthContext(token_id + ".POLYMARKET"))
        except (EE.ExecutableEdgeError, MT.MarketTruthError):
            raise PS.StudyStop("CAPTURE_WINDOW_INVALID") from None


def settlement(captures: dict, market: dict, committed_at: str, due=None, terms: str | None = None) -> dict:
    """The outcome of one market from every archived settlement row of these captures ({receipt id: folder}); with
    ``terms`` only under the enrolled resolution terms."""
    rows = [row for path in captures.values() for kind, text in (("WS", "market_resolved"), ("GAMMA", ""))
            for row in raw_rows(path, kind, text)]
    return dict(PS.settle(market, rows, committed_at, due, terms), captures=sorted(captures))


# ------------------------------------------------------------------ study: write-once journal, one registry look

STEPS = {"freeze": "FREEZE", "enrol": "ENROL", "forecast": "FORECAST", "execution": "EXECUTION",
         "capture-failure": "CAPTURE_FAILURE", "close": "CLOSE", "release": "RELEASE", "evaluate": "RESULT"}
FROM_FILE = ("freeze", "forecast", "capture-failure")
EVIDENCE = ("enrolment", "research", "economics", "settlement")


def _load_study(root: Path) -> tuple[dict, list[dict]]:
    """Re-read the whole chain: any missing, changed, reordered or inserted entry stops the study."""
    state, entries, previous = PS.new_state(), [], None
    for index, path in enumerate(sorted((root / "journal").iterdir())):
        PS.require(path.name == f"{index:05d}.json", "STUDY_JOURNAL_INVALID")
        entry = _json(path, "STUDY_JOURNAL_INVALID")
        PS.require(type(entry) is dict and set(entry) == {"schema_id", "sequence", "previous", "kind", "body", "at"}
                   and entry["schema_id"] == PS.JOURNAL_SCHEMA and entry["sequence"] == index and entry["previous"] == previous,
                   "STUDY_JOURNAL_INVALID")
        state = PS.apply(state, entry["kind"], entry["body"], entry["at"])
        previous = PS.digest(entry)
        entries.append(entry)
    return state, entries


def _append(root: Path, entries: list, kind: str, body: dict, at: str) -> str:
    entry = {"schema_id": PS.JOURNAL_SCHEMA, "sequence": len(entries), "previous": PS.digest(entries[-1]) if entries else None,
             "kind": kind, "body": body, "at": at}
    _seal(root / "journal" / f"{len(entries):05d}.json", entry)  # exclusive create: two writers cannot both take one number
    return PS.digest(entry)


def _valid(result, code: str):
    PS.require(result.is_valid, code)
    return result


def _register(root: Path, state: dict, at: str) -> None:
    """Put the frozen cohort into a new native WP170 registry; no outcome is known here and none is written."""
    from src.data_layer import analytical_research as AR
    from src.data_layer import point_in_time_market_research as PIT
    p, code = state["protocol"], "WP170_REGISTRATION_REFUSED"
    due, version = PS.evaluation_at(p).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "commit:" + p["release"]
    # One native sample per role: WP170 holds at most 256 ids per list, fewer than a powered cohort needs. Each sample names
    # the digest of its complete membership; the protocol already refuses an event group or market in two roles.
    selection, samples = PS.when(p["split"]["selection_start"]), []
    early, late = ([e for e in p["development"] if (PS.when(e["decided_at"]) < selection) is first] for first in (True, False))
    cohort_rows = [{"event_group": g, "market_id": e["market"]["market_id"], "decided_at": e["enrolled_at"],
                    "known_at": e["horizon_ends_at"]} for g, e in sorted(state["events"].items())]
    for role, rows in (("formation", early), ("selection", late), ("holdout", cohort_rows)):
        members = PS.digest([role, rows])
        decided, known = min(r["decided_at"] for r in rows), max(r["known_at"] for r in rows)
        samples.append({"source_record_version_ids": ["record:sha256:" + members], "market_id": "cohort:" + members,
                        "related_group_id": None, "leakage_group_id": "cohort:" + members, "decision_time": decided,
                        "feature_availability_time": decided, "target_time": known,
                        "label_availability_time": due if role == "holdout" else known})
    ids = sorted(s["source_record_version_ids"][0] for s in samples)
    reference = {"schema_id": PIT.DATASET_REFERENCE_SCHEMA_ID, "schema_version": PIT.DATASET_REFERENCE_SCHEMA_VERSION,
                 "derivation_mode": "VALIDATED_RECORD_BATCH", "validated_batch_sha256": PS.digest(ids),
                 "ordinary_record_version_ids": ids, "review_conflict_record_version_ids": [], "query_spec_sha256": None,
                 "query_result_sha256": None, "cutoff_mode": None, "cutoff_time": None, "result_view": None, "query_engine_version": None,
                 "validator_version": PS.WP_ID, "parameter_set_id": PS.PROTOCOL_SCHEMA, "human_review_required": False,
                 "advisory_only": True, "no_execution_authority": True}
    reference["dataset_snapshot_reference_id"] = "datasetref:sha256:" + PS.digest(reference)
    reference["created_from_manifest_entry_id"] = None
    reference = _valid(PIT.build_dataset_snapshot_reference(reference), code).reference
    binding = _valid(AR.build_dataset_binding(reference, None, version), code).record
    features = [_valid(AR.build_feature_definition({
        "feature_name": "committed_probability_and_price", "feature_version": "1.0.0", "description": "Committed before the outcome.",
        "source_dependencies": ["market_observation.best_bid", "market_observation.best_ask"], "parameters": {"method_sha256": p["method"]["method_sha256"]},
        "lookback_rule": "TRAILING_3600_SECONDS", "availability_rule": "SOURCE_AVAILABILITY_TIME", "missing_data_policy": "COUNT_AS_REFUSED",
        "transformation_version": version, "no_future_information_rule": "FEATURE_AVAILABLE_AT_OR_BEFORE_DECISION_TIME"}), code).record]
    label = _valid(AR.build_label_definition({
        "label_name": "resolved_binary_outcome", "label_version": "1.0.0", "prediction_target": "binary resolution",
        "horizon_rule": "MARKET_RESOLUTION_TIME", "target_time_rule": "TARGET_EVENT_TIME", "outcome_source_rule": "ARCHIVED_RAW_SETTLEMENT",
        "availability_time_rule": "FIXED_EVALUATION_TIME", "censoring_rule": "UNRESOLVED_PAYS_ZERO", "parameters": {"positive": "YES"},
        "code_version": version}), code).record
    manifest = _valid(AR.build_research_dataset_manifest(binding, features, label, samples, "EXCLUSIVE"), code).record
    split = _valid(AR.build_temporal_split_manifest(manifest, {
        "split_plan_version": "1.0.0", "formation_start": p["split"]["development_start"], "selection_start": p["split"]["selection_start"],
        "oos_start": p["split"]["development_end"], "end_time": p["window"]["ends_at"],
        "purge_rule": "PURGE_LABEL_AVAILABILITY_AT_OR_AFTER_NEXT_BOUNDARY", "embargo_seconds": p["split"]["embargo_seconds"],
        "group_policy": "EXCLUSIVE", "inclusion_policy": "DECISION_TIME_HALF_OPEN", "min_samples_per_role": 1}), code).record
    PS.require(len(split.oos_sample_ids) == 1 and not split.purged_sample_ids and not split.embargoed_sample_ids, code)
    cohort, target, by = "s10 prospective study", "binary resolution", "study journal " + p["study_label"]
    hypothesis = _valid(AR.build_alpha_hypothesis({
        "hypothesis_name": "positive_net_return_per_intended_share", "hypothesis_version": "1.0.0",
        "predecessor_candidate_ids": ["method:" + p["method"]["method_id"]],
        "falsifiable_claim": "The method earns a positive net return per intended share.", "proposed_mechanism": "Independent forecast.",
        "cohort": cohort, "horizon": "to resolution", "target": target, "falsification_condition": "The lower bound is below the hurdle.",
        "human_review_state": "REVIEWED", "review_assertion": "Reviewed for research only.", "code_version": version,
        "creation_provenance": by}), code).record
    metric = _valid(AR.build_metric_definition({"metric_name": PS.MEASURE, "metric_version": "1.0.0", "direction": "HIGHER_IS_BETTER",
                                                "parameters": {"bound": "one_sided_95_lower"}, "code_version": version}), code).record
    baseline = _valid(AR.build_baseline_definition({
        "baseline_name": "no_trade", "baseline_version": "1.0.0", "method_rule": "Never trade.", "parameters": {"return": "0"},
        "same_partition_required": True, "acceptance_rule": "CANDIDATE_GTE_BASELINE", "code_version": version}), code).record
    family = _valid(AR.build_experiment_family({"research_program": "s10-operational-completion", "cohort": cohort, "target": target,
                                                "metric_family": "net return", "correction_policy": "FAMILY_TRIAL_COUNT",
                                                "predecessor_family_id": None}), code).record
    experiment = _valid(AR.build_preregistered_experiment(hypothesis, binding, features, label, split, metric, [], baseline, family, {
        "trial_number": 1, "inclusion_exclusion_rules": "Every enrolled event group once.",
        "acceptance_thresholds": {"primary_metric_operator": "GTE", "primary_metric_threshold": str(PS.HURDLE)}, "search_space": {},
        "parameters": _parameters(state), "random_seeds": [0], "cost_model_reference": p["cost_model_id"],
        "stop_failure_rules": "One evaluation at the fixed time.", "code_version": version,
        "creation_provenance": by, "preregistered_at": state["frozen_at"]}), code).record
    receipts = []
    for action in AR.LIFECYCLE_ACTIONS[:4]:
        receipts.append(_valid(AR.build_lifecycle_receipt(experiment, receipts, action, at, by, ()), code).record)
    draft = root / ("draft-" + REGISTRY)
    draft.unlink(missing_ok=True)  # an interrupted registration that nothing ever referred to
    _valid(AR.initialize_experiment_registry(draft), code)
    _valid(AR.append_experiment_records(draft, (binding, *features, label, manifest, split, hypothesis, metric, baseline, family,
                                                experiment, *receipts)), code)
    os.replace(draft, root / REGISTRY)


def _parameters(state: dict) -> dict:
    return {"protocol_sha256": PS.digest(state["protocol"]), "membership_sha256": PS.membership_sha256(state)}


def _registered(root: Path, state: dict) -> dict:
    """The one native experiment of this exact protocol and cohort, with its split, lifecycle and evidence."""
    from src.data_layer import analytical_research as AR
    loaded = _valid(AR.load_and_verify_experiment_registry(root / REGISTRY), "WP170_REGISTRY_INVALID")
    records = [e.record for e in loaded.snapshot.entries]
    experiment, split, lifecycle, evidence = ([r for r in records if type(r) is kind] for kind in (
        AR.PreregisteredExperiment, AR.TemporalSplitManifest, AR.LifecycleReceipt, AR.RunEvidenceReceipt))
    PS.require(len(experiment) == len(split) == 1 and json.loads(experiment[0].parameters_json) == _parameters(state), "WP170_REGISTRY_INVALID")
    PS.require(state["closed"] is None or state["closed"]["experiment_id"] == experiment[0].experiment_id, "WP170_REGISTRY_INVALID")
    return {"experiment": experiment[0], "split": split[0], "lifecycle": lifecycle, "evidence": evidence}


def _release_holdout(root: Path, state: dict, at: str) -> None:
    """Open the native holdout once; a crash between this and the journal entry resumes here without a second release."""
    from src.data_layer import analytical_research as AR
    found = _registered(root, state)
    if len(found["lifecycle"]) == 4:
        receipt = _valid(AR.build_lifecycle_receipt(found["experiment"], found["lifecycle"], "RELEASE_OOS", at, "study journal", ()),
                         "WP170_RELEASE_REFUSED").record
        _valid(AR.append_experiment_records(root / REGISTRY, (receipt,)), "WP170_RELEASE_REFUSED")


def _record_evidence(root: Path, state: dict, evaluation: dict) -> str:
    """One native evidence receipt. The same bytes are idempotent; any other second look is refused here."""
    from src.data_layer import analytical_research as AR
    found = _registered(root, state)
    membership = AR.membership_hash(found["split"], "OUT_OF_SAMPLE")
    value = PS.Decimal(evaluation["statistic"] or "0")
    only_hurdle = evaluation["blockers"] in ([], ["STATISTIC_BELOW_HURDLE"])
    result = AR.record_experiment_evidence(root / REGISTRY, found["experiment"].experiment_id, {
        "metric_results": {"primary_metric_value": format(value.normalize(), "f"), "secondary_metric_values": {}},
        "baseline_results": {"baseline_metric_value": "0", "membership_hash": membership}, "baseline_membership_hash": membership,
        "candidate_criterion_met": value >= PS.HURDLE, "baseline_criterion_met": value >= 0,
        # a missed gate that this one metric cannot express (quality, depth, coverage, cost) is never recorded as met
        "uncertainty_state": "NONE" if only_hurdle else "INCONCLUSIVE",
        "created_at": max(r.occurred_at for r in found["lifecycle"]), "creation_provenance": "study journal"})
    _valid(result, "WP170_EVIDENCE_REFUSED")
    receipts = _registered(root, state)["evidence"]
    PS.require(len(receipts) == 1 and receipts[0].oos_exposure_ordinal == 1, "STUDY_HOLDOUT_ALREADY_USED")
    return receipts[0].run_evidence_receipt_id


def _captures(paths: list | None, origin: str) -> dict:
    out = {}
    for value in paths or []:
        path = REL._caller_path(str(value), directory=True, scratch=None)
        PS.require(path is not None, "INPUT_PATH_UNUSABLE")
        core, receipt_id = open_capture(path)
        PS.require(core["evidence_origin"] == origin, "MIXED_EVIDENCE_ORIGIN")
        out[receipt_id] = (path, core)
    return out


# ------------------------------------------------------------------ study evidence: copies, derivations, cold re-derivation


def _held(root: Path, kind: str, receipt_id: str) -> Path:
    """The study's own copy of one receipt folder, named by the digest in its id: a relative, portable locator."""
    name = receipt_id.rsplit(":", 1)[-1]
    PS.require(kind in EVIDENCE and PS._SHA_RE.fullmatch(name) is not None, "STUDY_EVIDENCE_INVALID")
    return root / "evidence" / kind / name


def _full_tree(root: Path) -> dict:
    return {rel: B3.B2._sha(path) for rel, path in sorted(B3._walk(root).items())}


def _keep(root: Path, kind: str, receipt_id: str, source: Path) -> Path:
    """Copy once; the same receipt again must be byte-identical. A torn copy from a crash is replaced, never trusted."""
    target, before = _held(root, kind, receipt_id), _full_tree(source)
    if target.exists():
        PS.require(_full_tree(target) == before, "STUDY_EVIDENCE_CHANGED")
        return target
    draft = target.with_name(target.name + ".part")
    shutil.rmtree(draft, ignore_errors=True)
    shutil.copytree(source, draft)
    PS.require(_full_tree(draft) == before, "STUDY_EVIDENCE_CHANGED")
    os.replace(draft, target)
    return target


def _referenced(entries: list) -> set:
    """Every evidence folder the journal names."""
    out = set()
    for entry in entries:
        body, kind = entry["body"], entry["kind"]
        if kind == "ENROL":
            out |= {("enrolment", c) for c in body["captures"]}
        elif kind == "FORECAST" and body["producer"]["kind"] == "RESEARCH":
            out.add(("research", body["producer"]["receipt_id"]))
        elif kind == "EXECUTION":
            out.add(("economics", body["economics_receipt_id"]))
        elif kind == "RELEASE":
            out |= {("settlement", c) for c in body["captures"]}
    return out


def _prune(root: Path, entries: list) -> None:
    """Before a new step: drop a copy that a crash left without its journal entry."""
    keep = {_held(root, kind, rid) for kind, rid in _referenced(entries)}
    for kind in EVIDENCE:
        for path in sorted((root / "evidence" / kind).glob("*")) if (root / "evidence" / kind).is_dir() else []:
            if path not in keep:
                shutil.rmtree(path)


def _gamma_event(path: Path, market: dict, at: str, longest: int) -> tuple:
    """(refusal reason, None) or (None, enrolled event) from the latest archived Gamma row of this exact market."""
    rows = [r for r in raw_rows(path, "GAMMA", market["condition_id"]) if PS.when(r["received_at"]) <= PS.when(at)]
    try:
        documents = [d for d in (PS._loads(r["body"]) for r in rows) if type(d) is dict
                     and d.get("conditionId") == market["condition_id"] and str(d.get("id")) == market["market_id"]]
        if not documents:
            return "GAMMA_ROW_MISSING", None
        document = documents[-1]
        tokens, labels = [str(t) for t in PS._listed(document.get("clobTokenIds"))], PS._listed(document.get("outcomes"))
    except PS.StudyStop:
        return "GAMMA_ROW_INVALID", None
    events, question = document.get("events"), document.get("question")
    if sorted(tokens) != sorted(market["token_ids"]):
        return "TOKENS_MISMATCH", None
    if sorted(labels) != ["No", "Yes"]:
        return "NOT_A_YES_NO_MARKET", None
    if document.get("closed") is not False or document.get("active") is not True:
        return "MARKET_NOT_OPEN", None
    event_id = events[0].get("id") if type(events) is list and len(events) == 1 and type(events[0]) is dict else None
    if event_id in (None, "") or PS._NAME_RE.fullmatch("event:" + str(event_id)) is None:
        return "EVENT_ID_MISSING", None
    if type(question) is not str or not question:
        return "QUESTION_MISSING", None
    terms = PS.rule_terms(document)
    if terms is None:
        return "RULE_TEXT_MISSING", None  # a market without stated terms cannot be matched to its research or settlement
    try:
        ends = PS.when(document.get("endDate"))
    except PS.StudyStop:
        return "HORIZON_UNKNOWN", None
    if not PS.when(at) < ends <= PS.when(at) + PS.timedelta(seconds=longest):
        return "HORIZON_OUTSIDE_PROTOCOL", None
    return None, {"event_group": "event:" + str(event_id), "market": market, "yes_token_id": tokens[labels.index("Yes")],
                  "horizon_ends_at": document["endDate"], "question_sha256": hashlib.sha256(question.encode("utf-8")).hexdigest(),
                  **terms}


def _enrolment(state: dict, found: dict, at: str) -> dict:
    """The selection from the captured markets alone: event group, orientation, question, rule and horizon come from the
    archived Gamma bytes; a market that cannot be enrolled is refused with its reason and stays in the denominator.
    The journal refuses a capture of a market that the frozen policy does not name."""
    p, events, refused, seen = state["protocol"], [], [], []
    groups = {e["event_group"] for e in p["development"]} | set(state["events"])
    markets = {e["market_id"] for e in p["development"]} | {e["market"]["market_id"] for e in state["events"].values()}
    for receipt_id, (path, core) in sorted(found.items(), key=lambda item: (int(item[1][1]["market"]["market_id"]), item[0])):
        PS.require(core["last_received_at"] is not None and PS.when(core["last_received_at"]) <= PS.when(at),
                   "STUDY_ENROLMENT_CAPTURE_NOT_COMPLETE")  # nothing seen after the enrolment can have chosen it
        seen.append(PS.when(core["last_received_at"]))
        market = core["market"]
        reason, event = _gamma_event(path, market, at, p["window"]["longest_horizon_seconds"])
        if reason is None and market["market_id"] in markets:
            reason = "MARKET_REPEATED"
        if reason is None and event["event_group"] in groups:
            reason = "EVENT_GROUP_REPEATED"  # one market per event group: the first captured market in id order
        if reason is not None:
            refused.append({"capture_receipt_id": receipt_id, "market_id": market["market_id"], "reason": reason})
            continue
        groups.add(event["event_group"])
        markets.add(market["market_id"])
        events.append(dict(event, capture_receipt_id=receipt_id))
    chosen = {"captures": sorted(found), "events": events, "refused": refused}
    return {"as_of": max(seen).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "discovery_policy_sha256": p["discovery_policy_sha256"],
            "selection_sha256": PS.digest(chosen), **chosen}


def _event_of(state: dict, market: dict) -> str:
    groups = [g for g, e in state["events"].items() if e["market"] == market]
    PS.require(len(groups) == 1, "STUDY_EVENT_NOT_ENROLLED")
    return groups[0]


def _researched(state: dict, path: Path) -> dict:
    """A forecast whose producer is one cold-verified integrated research receipt: the accepted P2 hand-off, its method,
    pipeline, market and question, its cutoff, and the native B3 receipt it priced, with the book's own baseline."""
    from tools.alpha import run_integrated_research_campaign as IRC  # lazy: that command imports this one
    try:
        checked = IRC.verify(path, kind="research")
        PS.require(checked["status"] == "VERIFIED", "STUDY_PRODUCER_UNVERIFIED")
        core = IRC._core(path)["core"]
    except IRC.STOPS:
        raise PS.StudyStop("STUDY_PRODUCER_UNVERIFIED") from None
    economics, economics_id, _ = B3.admitted_binding(path / "inputs" / "economics")
    PS.require(economics_id == core["economics"]["receipt_id"], "STUDY_PRODUCER_UNVERIFIED")
    group, target, forecast = _event_of(state, economics["market"]), core["target"], core["forecast"]
    market = state["events"][group]["market"]
    PS.require((target["market_id"].rsplit(":", 1)[-1], target["condition_id"], sorted(t.rsplit(":", 1)[-1] for t in target["token_ids"]))
               == (market["market_id"], market["condition_id"], sorted(market["token_ids"])), "STUDY_PRODUCER_MARKET_MISMATCH")
    decision, event, p = economics["decision"], state["events"][group], state["protocol"]
    # the decision is the frozen rule's over the verified probability and the book; the B3 receipt must have priced exactly it
    rule = PS.decide(p, forecast["p_yes"], economics["market_p_yes_at_decision"])
    token = None if rule["side"] is None else event["yes_token_id"] if rule["side"] == "YES" \
        else next(t for t in market["token_ids"] if t != event["yes_token_id"])
    if rule["decision"] == "TRADE":
        PS.require(economics["token_id"] == token and PS.Decimal(decision["limit_price"]) == PS.Decimal(rule["limit_price"])
                   and PS.Decimal(decision["shares"]) == p["size"]["shares"], "STUDY_DECISION_RULE_MISMATCH")
    return {"event_group": group, "decision": rule["decision"], "reason": rule["reason"], "p_yes": forecast["p_yes"],
            "market_p_yes": economics["market_p_yes_at_decision"], "cutoff": core["as_of"], "decided_at": decision["decided_at"],
            "token_id": token, "limit_price": decision["limit_price"] if token else None, "method_sha256": forecast["method_sha256"],
            "cost_usd": economics["event_cost_usd"],
            "producer": {"kind": "RESEARCH", "receipt_id": checked["receipt_id"], "economics_receipt_id": economics_id,
                         "source_receipt_id": economics["forecast"]["source_receipt_id"],
                         "acceptance": core["specialist"]["forecast_acceptance"], "evidence_origin": core["evidence_origin"],
                         "pipeline_sha256": core["code_identity"].rsplit(":", 1)[-1], "question_sha256": target["question_sha256"],
                         "rule_sha256": target["rule_sha256"], "terms_sha256": _decision_terms(path / "inputs" / "economics", economics),
                         "decision_rule_sha256": PS.digest(p["decision_rule"])}}


def _decision_terms(folder: Path, economics: dict) -> str:
    """The resolution terms of the exact Gamma row the B3 receipt read at decision time."""
    rows = [r for r in raw_rows(folder / "inputs" / "capture", "GAMMA") if r["occurrence_id"] == economics["market_facts"]["raw_occurrence_id"]]
    PS.require(len(rows) == 1, "STUDY_RULE_MISMATCH")
    terms = PS.rule_terms(PS._loads(rows[0]["body"]))
    PS.require(terms is not None, "STUDY_RULE_MISMATCH")
    return terms["rule_sha256"]


def _declared(body: object) -> dict:
    """A typed forecast file: kept as a diagnostic, recorded as DECLARED, and never able to qualify."""
    PS.require(type(body) is dict and "producer" not in body and "source_receipt_id" in body, "STUDY_INPUT_INVALID")
    rest = {k: v for k, v in body.items() if k != "source_receipt_id"}
    return dict(rest, producer={"kind": "DECLARED", "source_receipt_id": body["source_receipt_id"]})


def _executed(state: dict, path: Path) -> dict:
    body = B3.study_execution(path)
    body["event_group"] = _event_of(state, body["market"])
    return body


def _rederive(root: Path, state: dict, entry: dict) -> None:
    """Cold: the entry again from the study's own evidence copies, or a refusal."""
    kind, body, at = entry["kind"], entry["body"], entry["at"]
    if kind == "ENROL":
        found = {}
        for receipt_id in body["captures"]:
            core, opened = open_capture(_held(root, "enrolment", receipt_id))
            PS.require(opened == receipt_id and core["evidence_origin"] == state["protocol"]["evidence_origin"], "STUDY_EVIDENCE_MISMATCH")
            found[receipt_id] = (_held(root, "enrolment", receipt_id), core)
        PS.require(_enrolment(state, found, at) == body, "STUDY_EVIDENCE_MISMATCH")
    elif kind == "FORECAST" and body["producer"]["kind"] == "RESEARCH":
        PS.require(_researched(state, _held(root, "research", body["producer"]["receipt_id"])) == body, "STUDY_EVIDENCE_MISMATCH")
    elif kind == "EXECUTION":
        PS.require(_executed(state, _held(root, "economics", body["economics_receipt_id"])) == body, "STUDY_EVIDENCE_MISMATCH")
    elif kind == "RELEASE":
        for receipt_id in body["captures"]:
            core, opened = open_capture(_held(root, "settlement", receipt_id))
            PS.require(opened == receipt_id and core["evidence_origin"] == state["protocol"]["evidence_origin"], "STUDY_EVIDENCE_MISMATCH")
    elif kind == "RESULT":
        held = {c: (_held(root, "settlement", c), open_capture(_held(root, "settlement", c))[0]) for c in state["released"]["captures"]}
        PS.require(_settlements(state, held) == body["settlements"], "STUDY_EVIDENCE_MISMATCH")


def _source(value: object) -> Path:
    path = REL._caller_path(str(value), directory=True, scratch=None)
    PS.require(path is not None, "INPUT_PATH_UNUSABLE")
    return path


def study(step: str, study_dir: Path, input_path: Path | None = None, economics: Path | None = None, captures: list | None = None,
          research: Path | None = None) -> dict:
    """Append exactly one step. Time comes from this host's clock, never from an input."""
    PS.require(((input_path is not None) + (research is not None) == 1 if step == "forecast" else
                (input_path is not None) == (step in FROM_FILE) and research is None)
               and (economics is not None) == (step == "execution")
               and (bool(captures) if step == "enrol" else not captures or step in ("release", "evaluate")), "STUDY_INPUT_INVALID")
    if step == "freeze":
        root = _new(study_dir)
        body = {"protocol": PS.validate_protocol(_json(Path(input_path), "STUDY_INPUT_INVALID"))}
        PS.require(body["protocol"]["release"] == _release(), "STUDY_RELEASE_MISMATCH")
        (root / "journal").mkdir(parents=True)
    root = B3._scratch(study_dir)
    PS.require((root / "journal").is_dir(), "STUDY_NOT_FOUND")
    state, entries = _load_study(root)
    kind, at, protocol = STEPS[step], _now(), state["protocol"]
    if step == "evaluate" and state["phase"] == "COMPLETE" and not (root / "study_receipt.json").exists():
        return _finish(root, state, entries)  # a crash came after the last entry: only its two derived files are missing
    _prune(root, entries)
    if step == "freeze":
        pass
    elif step == "enrol":
        PS.require(state["phase"] == "OPEN", "STUDY_ORDER_INVALID")
        found = _captures(captures, protocol["evidence_origin"])
        body = _enrolment(state, found, at)
        PS.apply(state, kind, body, at)
        for receipt_id, (path, _) in found.items():
            _keep(root, "enrolment", receipt_id, path)
    elif step == "forecast" and research is not None:
        source = _source(research)
        body = _researched(state, source)
        PS.apply(state, kind, body, at)
        _keep(root, "research", body["producer"]["receipt_id"], source)
    elif input_path is not None:
        body = _json(Path(input_path), "STUDY_INPUT_INVALID")
        if step == "forecast":
            body = _declared(body)
    elif step == "execution":
        source = _source(economics)
        body = _executed(state, source)
        PS.apply(state, kind, body, at)
        _keep(root, "economics", body["economics_receipt_id"], source)
    elif step == "close":
        body = {"experiment_id": None, "membership_sha256": PS.membership_sha256(state)}
        PS.apply(state, kind, body, at)  # the journal must allow it before a registry exists
        if not (root / REGISTRY).exists():  # otherwise a crash came after registration: use that same cohort
            _register(root, state, at)
        body["experiment_id"] = _registered(root, state)["experiment"].experiment_id
    elif step == "release":
        PS.require(state["phase"] == "CLOSED", "STUDY_ORDER_INVALID")
        found = _captures(captures, protocol["evidence_origin"])
        body = {"experiment_id": state["closed"]["experiment_id"], "captures": sorted(found)}
        PS.apply(state, kind, body, at)
        for receipt_id, (path, _) in found.items():  # the outcome evidence is fixed here, before the holdout opens
            _keep(root, "settlement", receipt_id, path)
        _release_holdout(root, state, at)
    else:
        PS.require(state["phase"] == "RELEASED", "STUDY_ORDER_INVALID")
        if captures:
            PS.require(sorted(_captures(captures, protocol["evidence_origin"])) == state["released"]["captures"],
                       "STUDY_SETTLEMENT_INPUT_CHANGED")  # fixed at release
        held = {}
        for receipt_id in state["released"]["captures"]:  # only the study's own copies: a recovery reads the same bytes
            core, opened = open_capture(_held(root, "settlement", receipt_id))
            PS.require(opened == receipt_id, "STUDY_EVIDENCE_MISMATCH")
            held[receipt_id] = (_held(root, "settlement", receipt_id), core)
        body = _result(root, state, held)
    state = PS.apply(state, kind, body, at)
    head = _append(root, entries, kind, body, at)
    if kind == "RESULT":
        return _finish(root, *_load_study(root))
    return {"status": "STEP_RECORDED", "step": step, "entries": len(entries) + 1, "phase": state["phase"], "head_sha256": head}


def _finish(root: Path, state: dict, entries: list) -> dict:
    head, found = PS.digest(entries[-1]), state["result"]["evaluation"]
    final, planned = _study_receipt(state, head)
    (root / "proposal.json").unlink(missing_ok=True)  # without a receipt nothing referred to it
    if planned is not None:
        _seal(root / "proposal.json", planned)
    _seal(root / "study_receipt.json", final)
    return {"status": "STEP_RECORDED", "step": "evaluate", "entries": len(entries), "phase": state["phase"], "head_sha256": head,
            "result": found["status"], "blockers": found["blockers"], "proposal": planned is not None,
            "qualification_blockers": final["qualification_blockers"]}


def _settlements(state: dict, captures: dict) -> dict:
    """Every outcome as of the due time from the named captures ({receipt id: (folder, core)})."""
    outcomes, due = {}, PS.evaluation_at(state["protocol"])
    for group, event in state["events"].items():
        committed = event["forecast"]["at"] if event["forecast"] else event["enrolled_at"]
        mine = {rid: path for rid, (path, core) in captures.items() if core["market"] == event["market"]}
        outcomes[group] = settlement(mine, event["market"], committed, due, event["rule_sha256"])
    return outcomes


def _result(root: Path, state: dict, captures: dict) -> dict:
    outcomes = _settlements(state, captures)
    evaluation = PS.evaluate(state["protocol"], PS.study_events(state, outcomes), state["failures"])
    return {"settlements": outcomes, "evaluation": evaluation, "evidence_receipt_id": _record_evidence(root, state, evaluation)}


def _study_receipt(state: dict, head: str) -> tuple[dict, dict | None]:
    p, result = state["protocol"], state["result"]
    final = {"schema_id": STUDY_SCHEMA, "journal_head_sha256": head, "protocol_sha256": PS.digest(p), "evidence_origin": p["evidence_origin"],
             "evidence_ceiling": PS.CEILING[p["evidence_origin"]], "evaluation": result["evaluation"],
             "evidence_receipt_id": result["evidence_receipt_id"], "enrolment": PS.enrolment(state),
             "qualification_blockers": PS.qualification(state), "code_identity": code_identity(), "accepted": False}
    return final, PS.proposal(p, result["evaluation"], PS.digest(final), final["qualification_blockers"])


def verify_study(study_dir: Path) -> dict:
    """Cold and portable: the journal chain, then every entry derived again from the study's own evidence copies, the
    one registry look, and the receipt. A missing, changed, extra or foreign copy refuses."""
    root = B3._scratch(study_dir)
    PS.require((root / "journal").is_dir(), "STUDY_NOT_FOUND")
    state, entries = _load_study(root)
    wanted = {_held(root, kind, rid) for kind, rid in _referenced(entries)}
    present = {path for path in (root / "evidence").glob("*/*")} if (root / "evidence").is_dir() else set()
    PS.require(present == wanted and all(p.is_dir() for p in present)
               and (not (root / "evidence").is_dir() or {p.name for p in (root / "evidence").iterdir()} <= set(EVIDENCE)),
               "STUDY_EVIDENCE_EXTRA_OR_MISSING")
    replay = PS.new_state()
    for entry in entries:
        _rederive(root, replay, entry)
        replay = PS.apply(replay, entry["kind"], entry["body"], entry["at"])
    if state["closed"] is not None:
        found = _registered(root, state)
        PS.require([r.run_evidence_receipt_id for r in found["evidence"]] == ([state["result"]["evidence_receipt_id"]] if state["result"] else [])
                   or state["phase"] == "RELEASED", "STUDY_RECEIPT_INVALID")
    if state["result"] is not None:
        final, planned = _study_receipt(state, PS.digest(entries[-1]))
        PS.require(_json(root / "study_receipt.json", "STUDY_RECEIPT_INVALID") == final
                   and (root / "proposal.json").exists() == (planned is not None)
                   and (planned is None or _json(root / "proposal.json", "STUDY_RECEIPT_INVALID") == planned), "STUDY_RECEIPT_INVALID")
    return {"status": "VERIFIED", "kind": "study", "phase": state["phase"], "entries": len(entries),
            "result": state["result"] and state["result"]["evaluation"]["status"], "network_attempts": 0}


# ------------------------------------------------------------------ cycle: admitted binding -> native paper -> preflight


def _paper(scratch: Path, work: Path) -> dict:
    """The unmodified native engine on a new journal; risk limits are the operator's file, checked natively."""
    from src.paper_trading.engine import PaperEngine
    from src.paper_trading.models import PaperRiskLimits, PaperTradingError
    from src.paper_trading.runtime import run_wp172_replay
    from src.paper_trading.store import PaperStore
    core, receipt_id, native = B3.admitted_binding(scratch / "inputs" / "economics")
    PS.require(native is not None, "NO_ADMITTED_BINDING")
    try:
        limits = PaperRiskLimits(**_json(scratch / "inputs" / "limits.json", "CYCLE_LIMITS_INVALID"))
        with PaperStore(work / "paper.sqlite3", create=True) as store:
            engine = PaperEngine.create(store, native["binding"], limits, assessment=native["assessment"], cost_model=native["cost_model"],
                                        session_label="S10_OPERATIONAL_CYCLE", created_time_ns=native["binding"].created_time_ns)
            run_wp172_replay(engine, market_truth=native["window"], decision_trace=native["trace"])
            orders = [{"status": o.status, "filled_quantity": o.filled_quantity, "fee_paid": o.fee_paid} for o in engine.state.orders]
    except (PaperTradingError, TypeError, ValueError):
        raise PS.StudyStop("PAPER_ENGINE_REFUSED") from None
    return {"wp_id": PS.WP_ID, "code_identity": code_identity(), "binding_id": native["binding"].binding_id,
            "economics_receipt_id": receipt_id, "evidence_origin": core["evidence_origin"], "evidence_ceiling": core["evidence_ceiling"],
            "paper_orders": orders, "live_orders": 0, "live": False, "capital_usd": 0, "retries": 0}


def cycle(economics: Path, limits_path: Path, scratch_dir: Path, oauth_result: object = None, preflight: dict | None = None) -> dict:
    """One finite pass. Any refusal or failure ends it; nothing is sent and nothing runs again by itself.

    The native preflight needs a witnessed provider choice that exists only in the memory of its own call. The command
    line has none, so there it records the native BLOCKED result and stops."""
    from src.research_runtime.live_preflight_bridge import run_live_preflight_bridge
    scratch = _new(scratch_dir)
    source = REL._caller_path(str(economics), directory=True, scratch=scratch)
    limits = REL._caller_path(str(limits_path), directory=False, scratch=scratch)
    PS.require(source is not None and limits is not None, "INPUT_PATH_UNUSABLE")
    B3._walk(source)
    (scratch / "inputs").mkdir(parents=True)
    shutil.copytree(source, scratch / "inputs" / "economics")
    shutil.copyfile(limits, scratch / "inputs" / "limits.json")
    core = _paper(scratch, scratch)
    absent = dict.fromkeys(("live_config", "alpha_registry_path", "candidate_menu", "menu_venue_snapshots", "evaluated_at_ns",
                            "information_cutoff_ns", "deadline_ns"))
    found = run_live_preflight_bridge(oauth_result, **(preflight or absent))
    core["live_preflight"] = {k: found[k] for k in ("status", "stage", "reason_codes", "evidence_class", "claim", "permit_id",
                                                    "strategy_version_id", "condition_id", "token_id", "calls")}
    receipt = _receipt(CYCLE_SCHEMA, core, scratch)
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "evidence_origin": core["evidence_origin"], "live_orders": 0,
            "live_preflight": found["status"]}


def _verify_cycle(scratch: Path) -> dict:
    receipt = _read_receipt(CYCLE_SCHEMA, scratch)
    recorded = dict(receipt["core"])
    preflight = recorded.pop("live_preflight", None)
    PS.require(type(preflight) is dict and preflight["calls"]["order"] == preflight["calls"]["canary"] == 0, "RECEIPT_INVALID")
    with tempfile.TemporaryDirectory() as folder:
        again = _paper(scratch, Path(folder).resolve())
    PS.require(json.loads(SG.canonical_bytes(again)) == recorded, "RECEIPT_CORE_MISMATCH")
    return {"status": "VERIFIED", "kind": "cycle", "receipt_id": receipt["receipt_id"], "network_attempts": 0}


def verify(scratch_dir: Path) -> dict:
    scratch = B3._scratch(scratch_dir)
    PS.require((scratch / "receipt.json").is_file(), "RUN_NOT_SEALED")  # refused or interrupted: uncertain, never resumed
    receipt = _json(scratch / "receipt.json", "RECEIPT_INVALID")
    PS.require(type(receipt) is dict and receipt.get("schema_id") in (CAPTURE_SCHEMA, CYCLE_SCHEMA), "RECEIPT_INVALID")
    if receipt["schema_id"] == CYCLE_SCHEMA:
        return _verify_cycle(scratch)
    core, receipt_id = open_capture(scratch)
    return {"status": "VERIFIED", "kind": "capture", "receipt_id": receipt_id, "evidence_origin": core["evidence_origin"], "network_attempts": 0}


def run_safe(args) -> dict:
    """Closed result for every outcome; never echoes input text, paths, ids or tracebacks."""
    try:
        if args.command == "capture":
            return capture(args.plan, args.approval, args.scratch_dir, args.allow_network)
        with SGCLI.no_network() as attempts:
            if args.command == "study":
                result = study(args.step, args.study_dir, args.input, args.economics, args.capture, args.research)
            elif args.command == "cycle":
                result = cycle(args.economics, args.limits, args.scratch_dir)
            else:
                result = verify(args.scratch_dir) if args.scratch_dir else verify_study(args.study_dir)
        PS.require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
        return result
    except STOPS as stop:
        return {"status": "STOPPED", "reason_code": str(stop)}
    except FileExistsError:
        return {"status": "STOPPED", "reason_code": "WRITE_ONCE_CONFLICT"}
    except Exception:  # noqa: BLE001 - sanitized
        return {"status": "STOPPED", "reason_code": "INTERNAL_REFUSAL"}


def main(argv: list[str] | None = None) -> int:
    parser = B3._Parser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=B3._Parser)
    one = sub.add_parser("capture")
    for flag in ("--plan", "--approval", "--scratch-dir"):
        one.add_argument(flag, required=True, type=Path)
    one.add_argument("--allow-network", action="store_true")
    one = sub.add_parser("study")
    one.add_argument("--step", required=True, choices=tuple(STEPS))
    one.add_argument("--study-dir", required=True, type=Path)
    for flag in ("--input", "--economics", "--research"):
        one.add_argument(flag, type=Path)
    one.add_argument("--capture", type=Path, action="append")
    one = sub.add_parser("cycle")
    for flag in ("--economics", "--limits", "--scratch-dir"):
        one.add_argument(flag, required=True, type=Path)
    which = sub.add_parser("verify").add_mutually_exclusive_group(required=True)
    which.add_argument("--scratch-dir", type=Path)
    which.add_argument("--study-dir", type=Path)
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
