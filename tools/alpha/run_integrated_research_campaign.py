"""Integrated research campaign operator (S10-CAP-INTEGRATED-RESEARCH-QUAL-01).

  run       --inputs DIR --pin-root DIR --scratch-dir DIR
  learn     --campaign DIR --methods DIR --outcomes FILE --routing FILE --expected-review ID... --engineering DIR --scratch-dir DIR
  qualify   --campaign DIR --protocol FILE [--opportunity DIR] --scratch-dir DIR
  intake    --campaign DIR --specialist DIR --specialist-registry FILE --release SHA [--acceptance FILE --expected-acceptance ID] --scratch-dir DIR
  readiness --learn DIR --qualify DIR [--intake DIR] --scratch-dir DIR
  research  --campaign DIR --economics DIR --specialist DIR --specialist-registry FILE --release SHA --acceptance FILE
            --expected-acceptance ID [--market-notes DIR --market-registry FILE] [--relation-notes DIR --relation-registry FILE] --scratch-dir DIR
  account   --readiness DIR [--research DIR] [--study DIR] [--learning DIR] [--improvement DIR] [--paper DIR] --scratch-dir DIR
  verify    --scratch-dir DIR

One finite, manual, offline pass per command over local copies. ``run`` takes one closed input package, lets the native
discovery choose the market, and then calls the unmodified native operators: B1-A (A1-A4), B2 (A5/A6), B3 (A7) and the
B4 coordinator. ``learn`` adds the later outcome (A8) and the engineering proposal (A9). ``qualify`` states the economic
evidence and its blockers. ``intake`` joins one specialist receipt. ``readiness`` accounts for 36 capabilities and 12 gates.
``research`` is the real lane: one accepted specialist probability, scored natively and priced by one real economics receipt for
the same market. ``account`` links the real-lane receipts to the same 36 capabilities and 12 gates without accepting any.

Every scratch is written once and carries its own frozen inputs. A refused or interrupted run leaves no receipt and is
never resumed or retried here: start a new scratch. ``verify`` only reads: it checks the exact file and directory set and
recomputes the whole receipt through the native verifiers. Sockets are blocked, caller files are never written, and no
command can reach a provider, a credential, a risk engine, an order path or an approval.

Exit codes: 0 RUN_COMPLETE / VERIFIED, 1 refusal or tamper, 2 usage error.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import alpha_discovery as AD  # noqa: E402
from src.data_layer.analytical_research import alpha_discovery_registry as ADR  # noqa: E402
from src.data_layer.analytical_research import integrated_research_campaign as IC  # noqa: E402
from src.data_layer.analytical_research import nine_role_coordination as NR  # noqa: E402
from src.data_layer.analytical_research import source_forecast_spine as SP  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from tools.alpha import run_bot_improvement as A9  # noqa: E402
from tools.alpha import run_execution_economics_spine as B3  # noqa: E402
from tools.alpha import run_learning_routing as B5A  # noqa: E402
from tools.alpha import run_nine_role_coordination as B4  # noqa: E402
from tools.alpha import run_related_market_alpha as REL  # noqa: E402
from tools.alpha import run_relation_wallet_spine as B2  # noqa: E402
from tools.alpha import run_source_forecast_spine as B1A  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402

MAX_JSON_BYTES = 4 << 20
MAX_RECEIPT_BYTES = 16 << 20
RECEIPT = "receipt.json"
OK_STATUSES = ("RUN_COMPLETE", "VERIFIED")
STOPS = (IC.CampaignStop,) + A9.STOPS
SHAPE = (KeyError, TypeError, AttributeError, IndexError, ValueError, OSError)
PACKAGE_REQUIRED = {"campaign.json": False, "grounding": True, "registry.sqlite3": False, "spine.json": False,
                    "forecast.json": False, "rel": True, "wallet": True, "b2.json": False}
PACKAGE_OPTIONAL = {"b3.json": False, "replay.parquet": False, "wp170.sqlite3": False, "identity_vectors.json": False}
LEDGER = "ledger.sqlite3"
A9_INTAKE = "a9_intake.json"


def code_identity() -> str:
    digest = hashlib.sha256()
    for path in (Path(__file__), Path(IC.__file__)):
        digest.update(path.resolve().read_bytes())
    return "code:sha256:" + digest.hexdigest()


# ------------------------------------------------------------------ bounded files, write-once scratch, exact witness


def _json(path: Path, code: str, limit: int = MAX_JSON_BYTES):
    IC._require(not REL._unsafe_entry(path, directory=False) and 0 < os.lstat(path).st_size <= limit, code)
    return SGCLI._strict_json(path.read_bytes(), code)


def _write(path: Path, value: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as handle:
        handle.write(SG.canonical_bytes(value))
    return path


def _tree(root: Path) -> dict:
    """Every file hash and every directory, empty ones included; links, sidecars and secret directories refuse."""
    files = {rel: B2._sha(path) for rel, path in sorted(B3._walk(root).items())}
    return {"files": files, "dirs": sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir())}


def _copy(source: object, target: Path, scratch: Path, code: str) -> tuple:
    """Freeze one caller file or tree; returns a re-check that the caller's bytes stayed the same."""
    path = Path(str(source))
    directory = path.is_dir()
    path = REL._caller_path(str(source), directory=directory, scratch=scratch)
    IC._require(path is not None, code)
    target.parent.mkdir(parents=True, exist_ok=True)
    if directory:
        before = _tree(path)
        shutil.copytree(path, target)
        IC._require(_tree(target) == before, "INPUT_CHANGED_DURING_FREEZE")
        return lambda: _tree(path) == before
    IC._require(0 < os.lstat(path).st_size <= B3.MAX_PARQUET_BYTES, code)
    digest = B2._sha(path)
    shutil.copyfile(path, target)
    IC._require(B2._sha(target) == digest, "INPUT_CHANGED_DURING_FREEZE")
    return lambda: B2._sha(path) == digest


def _same(code: str, *pairs: tuple) -> None:
    """A second copy counts only while it is byte-identical to the one a native stage consumed or verified."""
    for copy, native in pairs:
        IC._require((_tree(copy) == _tree(native)) if native.is_dir() else (B2._sha(copy) == B2._sha(native)), code)


def _ok(result: dict, *statuses: str) -> dict:
    """A native operator either reports one of the expected statuses or stops this operation."""
    IC._require(result.get("status") in statuses, "NATIVE_STAGE_REFUSED:" + str(result.get("reason_code") or result.get("status")))
    return result


def _core(scratch: Path) -> dict:
    receipt = _json(scratch / RECEIPT, "NESTED_RECEIPT_UNREADABLE", MAX_RECEIPT_BYTES)
    IC._require(type(receipt) is dict and type(receipt.get("core")) is dict, "NESTED_RECEIPT_UNREADABLE")
    return receipt


def _operate(kind: str, scratch_dir: object, sources: dict, stages) -> dict:
    """freeze -> native stages -> derive the receipt core from the sealed bytes -> write the receipt once."""
    scratch = B3._scratch(scratch_dir)
    IC._require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")
    started = time.perf_counter()
    with B4._guarded() as blocked:
        unchanged = [_copy(path, scratch / "inputs" / name, scratch, "INPUT_PATH_UNUSABLE:" + name.split(".")[0])
                     for name, path in sources.items() if path is not None]
        measured = stages(scratch) or {}
        core = DERIVE[kind](scratch)
        IC._require(all(check() for check in unchanged), "INPUT_CHANGED_DURING_RUN")
        IC._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
        measured["total_seconds"] = round(time.perf_counter() - started, 3)
        body = {"kind": kind, "core": core, "measured": measured, "witness": _tree(scratch)}
        receipt = {"schema_id": SCHEMA[kind], "receipt_id": PREFIX[kind] + IC.sha_json(body), **body}
        data = SG.canonical_bytes(receipt)
        IC._require(len(data) <= MAX_RECEIPT_BYTES, "RECEIPT_TOO_LARGE")
        with open(scratch / RECEIPT, "xb") as handle:
            handle.write(data)
    return {"status": "RUN_COMPLETE", "kind": kind, "receipt_id": receipt["receipt_id"], "network_attempts": 0,
            **SUMMARY[kind](core)}


def verify(scratch_dir: object, *, kind: str | None = None) -> dict:
    """Cold and read-only: exact file and directory witness, then the whole core recomputed through native verifiers."""
    scratch = B3._scratch(scratch_dir)
    IC._require(scratch.is_dir(), "SCRATCH_INVALID")
    IC._require((scratch / RECEIPT).is_file(), "RUN_NOT_SEALED")  # interrupted or refused: uncertain, never resumed
    failures = []
    with B4._guarded() as blocked:
        raw = (scratch / RECEIPT).read_bytes()
        receipt = _json(scratch / RECEIPT, "RECEIPT_UNREADABLE", MAX_RECEIPT_BYTES)
        found = receipt.get("kind") if type(receipt) is dict else None
        IC._require(type(found) is str and found in DERIVE and kind in (None, found), "RECEIPT_KIND_INVALID")
        try:
            before = _tree(scratch)
            sealed = {"files": {k: v for k, v in before["files"].items() if k != RECEIPT}, "dirs": before["dirs"]}
            if receipt["witness"] != sealed:
                failures.append("WITNESS_MISMATCH")
            body = {k: receipt[k] for k in ("kind", "core", "measured", "witness")}
            if receipt["schema_id"] != SCHEMA[found] or receipt["receipt_id"] != PREFIX[found] + IC.sha_json(body) \
                    or set(receipt) != set(body) | {"schema_id", "receipt_id"} or raw != SG.canonical_bytes(receipt):
                failures.append("RECEIPT_ID_MISMATCH")
            if not failures and SG.canonical_bytes(DERIVE[found](scratch)) != SG.canonical_bytes(receipt["core"]):
                failures.append("CORE_MISMATCH")
            if _tree(scratch) != before:
                failures.append("SCRATCH_CHANGED_DURING_VERIFY")
        except STOPS as stop:
            failures.append("RECOMPUTE_REFUSED:" + str(stop).split(":")[0])
        except SHAPE:
            failures.append("RECEIPT_FIELDS_INVALID")
    IC._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
    return {"status": "TAMPER_DETECTED" if failures else "VERIFIED", "kind": found, "failures": failures,
            "receipt_id": None if failures else receipt["receipt_id"], "network_attempts": 0}


# ------------------------------------------------------------------ discovery -> nine-role campaign


def _discover(inputs: Path, discovery: dict, policy: dict, as_of: str) -> dict:
    """The unmodified ALPHA-02 universe, comparison, triage and queue of the 03A operator."""
    from tools.alpha import run_discovery_learning_proof as PROOF  # lazy: needs the replay libraries of the Linux profile
    try:
        return PROOF.derive_discovery(inputs, dict(discovery, policy=policy, as_of=as_of), PROOF._iso_ns(as_of))
    except PROOF.ProofStop as stop:
        raise IC.CampaignStop(str(stop)) from None


def _discovery_records(inputs: Path, discovery: dict, policy: dict, found: dict) -> list:
    """The exact native records of this discovery pass, for its append-only registry."""
    frozen = AD.build_alpha_discovery_policy(policy).record
    records = [frozen, found["universe"], *found["decisions"], found["queue"]]
    if discovery["prior_as_of"] is not None:
        prior = AD.build_alpha_universe_snapshot(inputs / "pit_store.sqlite3", frozen, discovery["prior_as_of"]).record
        records += [prior, *AD.compare_alpha_universes(prior, found["universe"], frozen).records]
    return records


def _package(inputs: Path) -> dict:
    B4._entries(inputs, PACKAGE_REQUIRED, PACKAGE_OPTIONAL, "INPUT_PACKAGE_LAYOUT_INVALID")
    out = {name[:-5]: _json(inputs / name, "INPUT_PACKAGE_JSON_INVALID") if (inputs / name).exists() else None
           for name in ("campaign.json", "spine.json", "forecast.json", "b2.json", "b3.json", "identity_vectors.json")}
    IC.validate_campaign(out["campaign"])
    IC.require_prospective(out["forecast"], out["campaign"]["rights"])
    IC._require(out["b3"] is not None or not (inputs / "replay.parquet").exists(), "REPLAY_WITHOUT_B3_CASE")
    for name, filled in (("spine", {"target_market_id"}), ("b2", {"target_market_id", "spine_receipt_id"}), ("b3", {"b2_receipt_id"})):
        IC._require(out[name] is None or (type(out[name]) is dict and not filled & set(out[name])), "CASE_TEMPLATE_PREFILLED")
    IC._require(type(out["spine"].get("hypothesis_family_id")) is str, "CASE_TEMPLATE_INVALID")
    return out


def _chosen(scratch: Path, package: dict, grounding: dict) -> tuple:
    inputs, policy = scratch / "stages" / "discovery", grounding["frozen"]["policy"]
    discovery = package["campaign"]["discovery"]
    found = _discover(inputs, discovery, policy, grounding["as_of"])
    selected = IC.select_target(found, grounding, package["spine"]["hypothesis_family_id"])
    identity = IC.cross_check_identity(package["identity_vectors"], grounding, selected["target"]["market_id"])
    return found, selected, identity, _discovery_records(inputs, discovery, policy, found)


def _run_stages(pin_root: Path):
    def stages(scratch: Path) -> dict:
        inputs, work, seconds, clock = scratch / "inputs", scratch / "stages", {}, time.perf_counter()

        def lap(name: str) -> None:
            nonlocal clock
            seconds[name + "_seconds"], clock = round(time.perf_counter() - clock, 3), time.perf_counter()
        package = _package(inputs)
        grounding = SP.load_grounding(inputs / "grounding")
        (work / "discovery").mkdir(parents=True)
        shutil.copyfile(grounding["inputs"] / "pit.sqlite3", work / "discovery" / "pit_store.sqlite3")
        shutil.copyfile(inputs / "registry.sqlite3", work / "discovery" / "alpha_registry.sqlite3")
        _, selected, _, records = _chosen(scratch, package, grounding)
        registry = work / "discovery" / "discovery_registry.sqlite3"
        IC._require(ADR.initialize_alpha_discovery_registry(registry).is_valid
                    and ADR.append_alpha_discovery_records(registry, records).status == "REGISTRY_APPEND_COMMITTED",
                    "DISCOVERY_REGISTRY_APPEND_REFUSED")
        lap("discovery")
        market_id, cases = selected["target"]["market_id"], work / "cases"
        forecast = dict(package["forecast"])
        if forecast.get("wp170") is not None:
            forecast["wp170"] = dict(forecast["wp170"], registry_file=str((inputs / "wp170.sqlite3").resolve()))
        alpha = work / "alpha_registry.sqlite3"
        shutil.copyfile(inputs / "registry.sqlite3", alpha)  # the specialist episode is appended to this copy only
        spine = _ok(B1A.run(_write(cases / "spine.json", dict(package["spine"], target_market_id=market_id)),
                            inputs / "grounding", _write(cases / "forecast.json", forecast), alpha, work / "spine",
                            pin_root), "RUN_COMPLETE")
        lap("a1_a4")
        shutil.copytree(inputs / "wallet", work / "wallet")
        case = _write(work / "wallet" / "b2.json", dict(package["b2"], target_market_id=market_id, spine_receipt_id=spine["receipt_id"]))
        b2 = _ok(B2.run(work / "spine", alpha, inputs / "rel", work / "wallet" / LEDGER, case, work / "evidence" / "case-01"),
                 "RUN_COMPLETE")
        lap("a5_a6")
        rows = [{"source_kind": "B2", "receipt_id": b2["receipt_id"], "route": package["campaign"]["route"]}]
        if package["b3"] is not None:
            replay = inputs / "replay.parquet"
            b3 = _ok(B3.run(work / "evidence" / "case-01", _write(cases / "b3.json", dict(package["b3"], b2_receipt_id=b2["receipt_id"])),
                            replay if replay.exists() else None, work / "evidence" / "case-02"), "RUN_COMPLETE")
            rows.append({"source_kind": "B3", "receipt_id": b3["receipt_id"], "route": package["campaign"]["route"]})
            lap("a7")
        _ok(B4.run(_write(cases / "b4.json", {"schema_id": NR.MANIFEST_SCHEMA, "cases": rows}), work / "evidence", work / "b4"),
            "RUN_COMPLETE")
        lap("coordination")
        return seconds
    return stages


def _derive_campaign(scratch: Path) -> dict:
    inputs, work = scratch / "inputs", scratch / "stages"
    package, grounding = _package(inputs), SP.load_grounding(inputs / "grounding")
    _same("DISCOVERY_COPY_MISMATCH", (work / "discovery" / "pit_store.sqlite3", grounding["inputs"] / "pit.sqlite3"),
          (work / "discovery" / "alpha_registry.sqlite3", inputs / "registry.sqlite3"))
    found, selected, identity, records = _chosen(scratch, package, grounding)
    stored = ADR.load_and_verify_alpha_discovery_registry(work / "discovery" / "discovery_registry.sqlite3")
    IC._require(stored.is_valid, "DISCOVERY_REGISTRY_INVALID")
    expected = {ADR._serialize(record)[1]: ADR._serialize(record)[3] for record in records}
    IC._require({e.record_id: e.payload_sha256 for e in stored.snapshot.entries} == expected, "DISCOVERY_REGISTRY_MISMATCH")
    alpha = work / "alpha_registry.sqlite3"
    _ok(B1A.verify(work / "spine", alpha), "VERIFIED")
    b4 = _ok(B4.verify(work / "b4"), "VERIFIED")  # cold-verifies its own frozen B2 and B3 copies
    sealed = _core(work / "b4")["core"]
    plan = _json(work / "b4" / "plan.json", "PLAN_UNREADABLE")["plan"]
    views = {case["slot"]: B4.native_view(work / "b4", case) for case in plan["cases"]}
    IC._require({slot: _tree(work / "b4" / "inputs" / slot) for slot in views}
                == {slot: _tree(work / "evidence" / slot) for slot in views}, "EVIDENCE_COPY_MISMATCH")
    first = views["case-01"]
    spine, b3 = first["spine"]["core"], views["case-02"]["b3"] if "case-02" in views else None
    IC._require(_core(work / "spine")["receipt_id"] == first["spine"]["receipt_id"], "SPINE_MISMATCH")
    IC._require(all(view["b2"]["receipt_id"] == first["b2"]["receipt_id"] for view in views.values()), "B3_NESTED_B2_MISMATCH")
    target = {k: selected["target"][k] for k in spine["a1_scout"]["target"]}
    IC._require(spine["a1_scout"]["target"] == target and spine["a1_scout"]["grounding_receipt_id"] == grounding["receipt_id"]
                and spine["a1_scout"]["alpha_universe_snapshot_id"] == found["summary"]["universe_id"], "DISCOVERED_TARGET_NOT_CONSUMED")
    forecast = _core(work / "spine" / "forecast")["core"]
    return {"schema_id": SCHEMA["campaign"], "wp_id": IC.WP_ID, "code_identity": code_identity(),
            "evidence_class": IC.EVIDENCE_CLASS, "authority": IC.AUTHORITY,
            "campaign_label": package["campaign"]["campaign_label"], "rights": package["campaign"]["rights"],
            "route": package["campaign"]["route"], "grounding_receipt_id": grounding["receipt_id"], "as_of": grounding["as_of"],
            "discovery": dict(selected, summary=found["summary"], identity=identity, registry={
                "head_entry_hash": stored.snapshot.head_entry_hash, "records": stored.snapshot.total_rows}),
            "forecast": {"receipt_id": spine["forecast_diagnostic"]["receipt_id"], "case_id": spine["forecast_diagnostic"]["case_id"],
                         "score_status": forecast["score_status"], "wp170_status": forecast["wp170"]["status"],
                         "scorable": forecast["scoring"]["denominators"]["scorable"]},
            "receipts": {"spine": first["spine"]["receipt_id"], "w01": first["w01"]["receipt_id"], "b2": first["b2"]["receipt_id"],
                         "b3": b3["receipt_id"] if b3 else None, "b4": b4["receipt_id"]},
            "episode_id": spine["w01"]["episode_id"], "b4": {k: sealed[k] for k in ("campaign_id", "plan_id", "totals", "new_activity")},
            "roles": {case["slot"]: IC.role_contexts(views[case["slot"]], recorded)
                      for case, recorded in zip(plan["cases"], sealed["cases"])},
            "specialist": IC.SPECIALIST_PENDING}


def run(inputs: object, pin_root: object, scratch_dir: object) -> dict:
    """``inputs`` is the closed package directory; it is frozen member by member before anything reads it."""
    root = REL._caller_path(str(inputs), directory=True, scratch=B3._scratch(scratch_dir))
    IC._require(root is not None, "INPUT_PATH_UNUSABLE:inputs")
    B4._entries(root, PACKAGE_REQUIRED, PACKAGE_OPTIONAL, "INPUT_PACKAGE_LAYOUT_INVALID")
    return _operate("campaign", scratch_dir, {p.name: p for p in sorted(root.iterdir())}, _run_stages(Path(str(pin_root))))


# ------------------------------------------------------------------ A8 and A9: the later outcome and the proposal


def _nested_campaign(scratch: Path) -> dict:
    """The frozen campaign copy, cold-verified in full every time it is used."""
    _ok(verify(scratch / "inputs" / "campaign", kind="campaign"), "VERIFIED")
    return _core(scratch / "inputs" / "campaign")


def learn(campaign, methods, outcomes, routing, expected_reviews, engineering, scratch_dir) -> dict:
    def stages(scratch: Path) -> dict:
        inputs, work = scratch / "inputs", scratch / "stages"
        source = _nested_campaign(scratch)
        b4 = inputs / "campaign" / "stages" / "b4"
        work.mkdir()
        b5a = _ok(B5A.run(b4, inputs / "methods", inputs / "outcomes.json", inputs / "routing.json", list(expected_reviews),
                          work / "b5a"), "RUN_COMPLETE")
        b4_id = source["core"]["receipts"]["b4"]
        a9 = _ok(A9.run(work / "b5a", inputs / "engineering", b5a["receipt_id"], b4_id, "case-01", work / "a9"), "RUN_COMPLETE")
        proposal = _core(work / "a9")["core"]["proposal"]
        taken = _ok(A9.intake(work / "a9", a9["receipt_id"], proposal["proposal_id"], work / A9_INTAKE), "INTAKE_RECORDED")
        _ok(A9.export([b4], [b4_id], work / "a9", a9["receipt_id"], work / A9_INTAKE, taken["intake_id"], [], [], [],
                      proposal["release_head_sha"], work / "control_center.json"), "EXPORTED")
        return {}
    return _operate("learning", scratch_dir, {"campaign": campaign, "methods": methods, "outcomes.json": outcomes,
                                              "routing.json": routing, "engineering": engineering}, stages)


def _derive_learning(scratch: Path) -> dict:
    inputs, work, source = scratch / "inputs", scratch / "stages", _nested_campaign(scratch)
    consumed = work / "b5a" / "inputs"  # what A8 froze, verified and used; the outer copies are never a second source
    _same("LEARNING_COPY_MISMATCH", *((inputs / name, consumed / name) for name in ("methods", "outcomes.json", "routing.json")),
          (inputs / "engineering", work / "a9" / "inputs" / "engineering"))
    _ok(B5A.verify(work / "b5a"), "VERIFIED")
    _ok(A9.verify(work / "a9"), "VERIFIED")
    replayed = {name: _ok(module.resume(work / name), "SEALED_VERIFIED")["status"] for name, module in (("b5a", B5A), ("a9", A9))}
    b5a, a9 = _core(work / "b5a"), _core(work / "a9")
    proposal, selection = a9["core"]["proposal"], a9["core"]["inputs"]["selection"]
    IC._require(proposal["b5a_receipt_id"] == selection["b5a_receipt_id"] == b5a["receipt_id"]
                and selection["b4_receipt_id"] == source["core"]["receipts"]["b4"] == b5a["core"]["a8_return"]["b4_receipt_id"],
                "LEARNING_LINEAGE_MISMATCH")
    decisions = [{"kind": d["kind"], "route": d["route"], "execution": d["execution"], "campaign_id": d["plan"]["campaign_id"],
                  "b4_receipt_id": (d.get("candidate") or {}).get("b4_receipt_id")} for d in b5a["core"]["decisions"]]
    cycles = [{"cycle": 1, "campaign_id": source["core"]["b4"]["campaign_id"], "b4_receipt_id": source["core"]["receipts"]["b4"]}]
    cycles += [{"cycle": 2, "campaign_id": d["campaign_id"], "b4_receipt_id": d["b4_receipt_id"]}
               for d in decisions if d["execution"] == "EXECUTED_NATIVE_B4"]
    IC._require(len({c["campaign_id"] for c in cycles}) == len(cycles) == 2, "LEARNING_CYCLES_NOT_DISTINCT")
    stated = _json(work / A9_INTAKE, "A9_INTAKE_UNREADABLE")
    taken = A9._intake_record(work / A9_INTAKE, stated.get("intake_id"), a9)  # native: the exact bytes for this A9 receipt
    projection = A9.BI.build_projection(
        release_head=proposal["release_head_sha"], b4_receipts=[_core(inputs / "campaign" / "stages" / "b4")], b5a=b5a,
        a9_receipt=a9, intake=taken, inspections=[], evidence_as_of=source["core"]["as_of"])
    exported = (work / "control_center.json").read_bytes()
    IC._require(exported == SG.canonical_bytes(projection), "PROJECTION_NOT_FROM_THIS_EVIDENCE")
    A9.AGENT_OPS.validate_projection(exported)  # the cockpit's own closed schema
    plan = a9["core"]["evaluation_plan"]
    return {"schema_id": SCHEMA["learning"], "wp_id": IC.WP_ID, "code_identity": code_identity(), "authority": IC.AUTHORITY,
            "evidence_class": IC.EVIDENCE_CLASS, "campaign_receipt_id": source["receipt_id"],
            "receipts": {"b5a": b5a["receipt_id"], "a9": a9["receipt_id"],
                         "methods": b5a["core"]["methods"]["methods_receipt_id"],
                         "learning": b5a["core"]["learning"]["learning_receipt_id"]},
            "cycles": cycles, "decisions": decisions, "routing_outcome": b5a["core"]["policy"]["outcome"],
            "samples": b5a["core"]["accounting"]["samples"], "unknown": b5a["core"]["accounting"]["unknown"],
            "a9": {"proposal_id": proposal["proposal_id"], "status": proposal["status"], "applies_changes": proposal["applies_changes"],
                   "authorizes": proposal["authorizes"], "evaluation": {k: plan[k] for k in (
                       "plan_id", "baseline", "challenger", "held_out", "falsifier", "rollback_trigger")},
                   "intake": {k: taken[k] for k in ("intake_id", "status", "reviewer", "authorizes")},
                   "role_context": a9["core"]["role_context"]},
            "replay": dict(replayed, new_dispatches=0, new_samples=0), "improvement_demonstrated": False,
            "control_center": {"projection_id": projection["projection_id"], "read_only": True}}


# ------------------------------------------------------------------ economic evidence and its blockers


def qualify(campaign, protocol, opportunity, scratch_dir) -> dict:
    return _operate("qualification", scratch_dir, {"campaign": campaign, "protocol.json": protocol, "opportunity": opportunity},
                    lambda scratch: None)


def _opportunity(root: Path) -> dict | None:
    """An optional 03A proof: its sealed decisions are non-executable previews, never an admission."""
    if not root.exists():
        return None
    from tools.alpha import run_discovery_learning_proof as PROOF  # lazy: needs the replay libraries of the Linux profile
    checked = PROOF.verify(root)
    IC._require(checked["status"] == "VERIFIED", "OPPORTUNITY_PROOF_NOT_VERIFIED")
    manifest = _json(root / "manifest.json", "OPPORTUNITY_PROOF_NOT_VERIFIED")
    return {"manifest_id": checked["manifest_id"], "conclusion": checked["conclusion"], "denominators": checked["denominators"],
            "occurrences": manifest["occurrences"], "linked_to_this_campaign": False, "executable": False}


def _derive_qualification(scratch: Path) -> dict:
    source = _nested_campaign(scratch)
    spine = scratch / "inputs" / "campaign" / "stages" / "spine"
    b3 = scratch / "inputs" / "campaign" / "stages" / "evidence" / "case-02"
    protocol = IC.validate_protocol(_json(scratch / "inputs" / "protocol.json", "PROTOCOL_JSON_INVALID"), source["core"])
    result = IC.economics(source["core"], _core(spine / "forecast")["core"], _core(b3)["core"] if b3.is_dir() else None, protocol)
    return {"schema_id": SCHEMA["qualification"], "wp_id": IC.WP_ID, "code_identity": code_identity(), "authority": IC.AUTHORITY,
            "evidence_class": IC.EVIDENCE_CLASS, "campaign_receipt_id": source["receipt_id"],
            "protocol_sha256": IC.sha_json(protocol), "economics": result,
            "opportunity_preview": _opportunity(scratch / "inputs" / "opportunity")}


# ------------------------------------------------------------------ advisory specialist evidence


def intake(campaign, specialist, specialist_registry, release, acceptance, expected_acceptance, scratch_dir, *,
           mode: str | None = None) -> dict:
    """Join one W14B receipt. ``mode`` exists only for synthetic tests; the command line always reads real evidence."""
    from tools.alpha import run_hermes_provider_specialists as W14B
    mode = mode or W14B.DS.CUSTODY_REAL

    def stages(scratch: Path) -> None:
        _write(scratch / "inputs" / "intake.json", {"mode": mode, "release": release, "expected_acceptance": expected_acceptance})
        shutil.copytree(scratch / "inputs" / "campaign" / "stages" / "discovery", scratch / "stages" / "discovery")
        # the next discovery pass reads the registry that carries the specialist episode
        shutil.copyfile(scratch / "inputs" / "specialist_registry.sqlite3", scratch / "stages" / "discovery" / "alpha_registry.sqlite3")
    return _operate("intake", scratch_dir, {"campaign": campaign, "specialist": specialist, "acceptance.json": acceptance,
                                            "specialist_registry.sqlite3": specialist_registry}, stages)


def _derive_intake(scratch: Path) -> dict:
    from tools.alpha import run_hermes_provider_specialists as W14B
    inputs, source = scratch / "inputs", _nested_campaign(scratch)
    asked, root = _json(inputs / "intake.json", "INTAKE_INVALID"), inputs / "specialist"
    discovery = scratch / "stages" / "discovery"
    _same("DISCOVERY_COPY_MISMATCH", (discovery / "alpha_registry.sqlite3", inputs / "specialist_registry.sqlite3"),
          (discovery / "pit_store.sqlite3", inputs / "campaign" / "stages" / "discovery" / "pit_store.sqlite3"))
    IC._require(asked["mode"] in (W14B.DS.CUSTODY_REAL, W14B.DS.CUSTODY_SYNTHETIC), "INTAKE_INVALID")
    checked = W14B.verify_real(root, inputs / "specialist_registry.sqlite3", mode=asked["mode"])
    acceptance = inputs / "acceptance.json"
    joined = IC.join_specialist(
        checked, _core(root), _json(root / "inputs" / "case.json", "SPECIALIST_CASE_UNREADABLE"),
        _json(root / "wire" / "plan.json", "SPECIALIST_PLAN_UNREADABLE"), source["core"],
        real=asked["mode"] == W14B.DS.CUSTODY_REAL, release=asked["release"],
        acceptance=_json(acceptance, "ACCEPTANCE_INVALID") if acceptance.exists() else None,
        acceptance_id=asked["expected_acceptance"])
    nested = inputs / "campaign" / "inputs"
    package, grounding = _package(nested), SP.load_grounding(nested / "grounding")
    found = _discover(discovery, package["campaign"]["discovery"], grounding["frozen"]["policy"], grounding["as_of"])
    return {"schema_id": SCHEMA["intake"], "wp_id": IC.WP_ID, "code_identity": code_identity(), "authority": IC.AUTHORITY,
            "evidence_class": IC.EVIDENCE_CLASS, "campaign_receipt_id": source["receipt_id"], "specialist": joined,
            "consumed_by": IC.next_triage(found, source["core"]["discovery"]["target"]["market_id"], joined["episode_id"])}


# ------------------------------------------------------------------ 36 capabilities and 12 gates


def readiness(learning, qualification, specialist, scratch_dir) -> dict:
    return _operate("readiness", scratch_dir, {"learning": learning, "qualification": qualification, "intake": specialist},
                    lambda scratch: None)


def _matrix() -> list:
    raw = A9.MATRIX.read_bytes()
    IC._require(hashlib.sha256(raw).hexdigest() == A9.MATRIX_SHA256, "CAPABILITY_MATRIX_CHANGED")
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"), newline="")))


def _derive_readiness(scratch: Path) -> dict:
    inputs, ids = scratch / "inputs", {}
    for kind in ("learning", "qualification", "intake"):
        if kind != "intake" or (inputs / kind).exists():
            ids[kind] = _ok(verify(inputs / kind, kind=kind), "VERIFIED")["receipt_id"]
    cores = {kind: _core(inputs / kind)["core"] for kind in ids}
    IC._require(len({core["campaign_receipt_id"] for core in cores.values()}) == 1, "READINESS_CAMPAIGN_MISMATCH")
    work, campaign = inputs / "learning" / "inputs" / "campaign" / "stages", _core(inputs / "learning" / "inputs" / "campaign")["core"]
    b3, economic = work / "evidence" / "case-02", cores["qualification"]["economics"]
    observed = IC.observe(
        spine=_core(work / "spine")["core"], w01=_core(work / "spine" / "w01")["core"], b2=_core(work / "evidence" / "case-01")["core"],
        b3=_core(b3)["core"] if b3.is_dir() else None, identity=campaign["discovery"]["identity"],
        methods=_core(inputs / "learning" / "stages" / "b5a" / "inputs" / "methods")["core"], a9=_core(inputs / "learning" / "stages" / "a9")["core"])
    rows = IC.dispositions(_matrix(), observed)
    consumed = {r["role"] for case in campaign["roles"].values() for r in case if r["status"] == "COMPLETED_CONSUMED"}
    specialist = cores["intake"]["specialist"]["independent_acceptance"] if "intake" in cores else IC.SPECIALIST_PENDING
    execution, learning = economic["execution"] or {}, cores["learning"]
    ledger = IC.gate_ledger(
        roles=len(consumed | {"A8", "A9"}), wp170=economic["wp170"]["membership"] is not None,
        wp172=execution.get("wp172_status") is not None, wp173=execution.get("wp173_refusal") is not None,
        cycles=len(learning["cycles"]), proposal=learning["a9"]["intake"]["status"] == "PENDING_SIDE27_REVIEW",
        recovery={learning["replay"][k] for k in ("b5a", "a9")} == {"SEALED_VERIFIED"}, specialist=specialist,
        corpus_class=campaign["rights"]["corpus_class"], unlinked=rows["unlinked"])
    return {"schema_id": SCHEMA["readiness"], "wp_id": IC.WP_ID, "code_identity": code_identity(), "authority": IC.AUTHORITY,
            "evidence_class": IC.EVIDENCE_CLASS, "campaign_receipt_id": learning["campaign_receipt_id"], "receipts": ids,
            "roles_consumed": sorted(consumed | {"A8", "A9"}), "specialist": specialist,
            "a9_intake": learning["a9"]["intake"], "capabilities": rows, "gates": ledger,
            "qualification": economic["decision"], "full_system_state": IC.decide(ledger, rows["rows"], [])}


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01: the real research lane

NOTES = {"market_notes": "role-output-p1-v1", "relation_notes": "role-output-p3-v1"}


def research(campaign, economics, specialist, specialist_registry, release, acceptance, expected_acceptance, scratch_dir, *,
             market_notes=None, market_registry=None, relation_notes=None, relation_registry=None) -> dict:
    pairs = {"market_notes": (market_notes, market_registry), "relation_notes": (relation_notes, relation_registry)}
    IC._require(all((notes is None) == (registry is None) for notes, registry in pairs.values()), "INPUT_PATH_UNUSABLE:notes")
    sources = {"campaign": campaign, "economics": economics, "specialist": specialist, "specialist_registry.sqlite3": specialist_registry,
               "acceptance.json": acceptance, **{n: notes for n, (notes, _) in pairs.items()},
               **{n + "_registry.sqlite3": registry for n, (_, registry) in pairs.items()}}

    def stages(scratch: Path) -> None:
        _write(scratch / "inputs" / "research.json", {"release": release, "expected_acceptance": expected_acceptance})
    return _operate("research", scratch_dir, sources, stages)


def _derive_research(scratch: Path) -> dict:
    """Discovery to A7 for one market over one forecast. Every number comes from a native receipt; notes are joined last."""
    from tools.alpha import run_hermes_provider_specialists as W14B
    inputs, source = scratch / "inputs", _nested_campaign(scratch)
    core, asked, stages = source["core"], _json(inputs / "research.json", "RESEARCH_INVALID"), inputs / "campaign" / "stages"
    IC._require(core["rights"]["corpus_class"] == "LOCAL_REAL_PIT", "RESEARCH_NEEDS_REAL_CLASS_EVIDENCE")
    economics, economics_id, _ = B3.admitted_binding(inputs / "economics")
    origin, accepted = economics["evidence_origin"], inputs / "acceptance.json"
    batch = W14B.read_batch(inputs / "specialist", inputs / "specialist_registry.sqlite3", "role-output-p2-v1", origin)
    joined = IC.accept_specialist(batch, core, origin=origin, release=asked["release"], acceptance_id=asked["expected_acceptance"],
                                  acceptance=_json(accepted, "ACCEPTANCE_INVALID") if accepted.exists() else None)
    handed = IC.forecast_handoff(batch, core, _json(stages / "spine" / "forecast" / "frozen_cases.json", "FORECAST_CASES_INVALID"),
                                 _core(stages / "spine" / "forecast")["core"], economics)
    b2 = _core(stages / "evidence" / "case-01")["core"]
    rel, notes = _core(inputs / "campaign" / "inputs" / "rel")["core"], {}
    for name, contract in NOTES.items():
        if not (inputs / name).exists():
            notes[name] = {"status": "NOT_SUPPLIED"}
            continue
        read = W14B.read_batch(inputs / name, inputs / (name + "_registry.sqlite3"), contract, origin)
        IC._require(read["plan"]["source_commit"] == asked["release"] and read["case"]["question"] == batch["case"]["question"],
                    "NOTES_NOT_FROM_THIS_CASE")
        if name == "market_notes":
            nested = inputs / "campaign" / "inputs"
            package, grounding = _package(nested), SP.load_grounding(nested / "grounding")
            rows = IC.triage_rows(_chosen(inputs / "campaign", package, grounding)[0])
            facts, note = (IC.triage_facts(rows), {}), lambda: IC.market_notes(rows, read)
        else:
            universe = SP.load_grounding(inputs / "campaign" / "inputs" / "grounding")["universe"]
            facts, note = IC.relation_facts(universe, rel, b2["a6_wallet"]), lambda: IC.relation_notes(read, rel, b2["a5_relations"], b2["a6_wallet"])
        IC._require(list(read["case"]["supplied"].values()) == [W14B.native_items(f) for f in facts], "NOTES_FACTS_MISMATCH")
        notes[name] = note()
    return {"schema_id": SCHEMA["research"], "wp_id": IC.LIVE_OPS_WP_ID, "code_identity": code_identity(), "authority": IC.AUTHORITY,
            "corpus_class": "LOCAL_REAL_PIT", "evidence_origin": origin, "evidence_ceiling": IC.CEILINGS[origin],
            "campaign_receipt_id": source["receipt_id"], "target": core["discovery"]["target"], "as_of": core["as_of"],
            "grounding_receipt_id": core["grounding_receipt_id"], "specialist": joined, "forecast": handed,
            "relations": [{k: s[k] for k in ("model_id", "reason")} for s in b2["a5_relations"]["selected"]],
            "wallet": {k: b2["a6_wallet"][k] for k in ("status", "reason")},
            "economics": {"receipt_id": economics_id, **{k: economics[k] for k in (
                "capture_receipt_id", "verdict", "reasons", "net_edge_per_share_by_adverse", "wp173_binding_id")}},
            "notes": notes, "decision": "ADVISORY_RESEARCH_ONLY", "tradable": False}


def account(readiness_dir, scratch_dir, **receipts) -> dict:
    return _operate("account", scratch_dir, {"readiness": readiness_dir, **receipts}, lambda scratch: None)


def _derive_account(scratch: Path) -> dict:
    """Each supplied receipt passes its own cold verifier first; only its kind, id and origin reach the accounting."""
    inputs, OPS, studied, learned = scratch / "inputs", A9.OPS, None, None
    _ok(verify(inputs / "readiness", kind="readiness"), "VERIFIED")
    sealed, found = _core(inputs / "readiness"), []

    def link(kind: str, receipt_id: str, origin: str) -> None:
        found.append({"kind": kind, "receipt_id": receipt_id, "evidence_origin": origin})
    if (inputs / "research").exists():
        _ok(verify(inputs / "research", kind="research"), "VERIFIED")
        receipt = _core(inputs / "research")
        link("RESEARCH", receipt["receipt_id"], receipt["core"]["evidence_origin"])
        link("ECONOMICS", receipt["core"]["economics"]["receipt_id"], receipt["core"]["evidence_origin"])
    if (inputs / "study").exists():
        _ok(OPS.verify_study(inputs / "study"), "VERIFIED")
        final = _json(inputs / "study" / "study_receipt.json", "NESTED_RECEIPT_UNREADABLE")
        studied = IC.sha_json(final)
        link("STUDY", "study:sha256:" + final["journal_head_sha256"], final["evidence_origin"])
    for name, checked in (("learning", B5A.verify_real), ("improvement", A9.verify_real), ("paper", OPS.verify)):
        if (inputs / name).exists():
            IC._require(_ok(checked(inputs / name), "VERIFIED").get("kind", name) in (name, "cycle"), "RECEIPT_KIND_INVALID")
            receipt = _core(inputs / name)
            core = receipt["core"]
            if name == "learning":
                learned = receipt["receipt_id"]
                IC._require(studied is None or studied in [s["study_receipt_sha256"] for s in core["studies"]], "RECEIPTS_NOT_ONE_CHAIN")
            if name == "improvement":
                IC._require(learned is None or learned == core["learning"]["learning_receipt_id"], "RECEIPTS_NOT_ONE_CHAIN")
            link(name.upper(), receipt["receipt_id"], core["evidence_origin"])
    return {"schema_id": SCHEMA["account"], "wp_id": IC.LIVE_OPS_WP_ID, "code_identity": code_identity(), "authority": IC.AUTHORITY,
            "readiness_receipt_id": sealed["receipt_id"], "receipts": found, **IC.account(_matrix(), sealed["core"], found)}


# ------------------------------------------------------------------ operator

KINDS = ("campaign", "learning", "qualification", "intake", "readiness", "research", "account")
SCHEMA = {kind: "integrated-research-" + kind + "-receipt-v1" for kind in KINDS}
PREFIX = {kind: "integrated" + kind + ":sha256:" for kind in KINDS}
DERIVE = {"campaign": _derive_campaign, "learning": _derive_learning, "qualification": _derive_qualification,
          "intake": _derive_intake, "readiness": _derive_readiness, "research": _derive_research, "account": _derive_account}
SUMMARY = {
    "campaign": lambda c: {"target_market_id": c["discovery"]["target"]["market_id"], "denominators": c["discovery"]["denominators"],
                           "specialist": c["specialist"]},
    "learning": lambda c: {"cycles": len(c["cycles"]), "routing_outcome": c["routing_outcome"], "proposal_status": c["a9"]["status"]},
    "qualification": lambda c: {"decision": c["economics"]["decision"], "blockers": c["economics"]["blockers"]},
    "intake": lambda c: {"independent_acceptance": c["specialist"]["independent_acceptance"], "grade": c["specialist"]["grade"]},
    "readiness": lambda c: {"full_system_state": c["full_system_state"], "change_counts": c["capabilities"]["change_counts"]},
    "research": lambda c: {"evidence_origin": c["evidence_origin"], "acceptance": c["specialist"]["forecast_acceptance"],
                           "economics_verdict": c["economics"]["verdict"]},
    "account": lambda c: {k: c[k] for k in ("full_system_state", "evidence_origin", "real_evidence", "accepted")}}


def run_safe(args) -> dict:
    """Closed result for every outcome; never echoes input text, paths, ids or tracebacks."""
    try:
        if args.command == "run":
            return run(args.inputs, args.pin_root, args.scratch_dir)
        if args.command == "learn":
            return learn(args.campaign, args.methods, args.outcomes, args.routing, args.expected_review, args.engineering, args.scratch_dir)
        if args.command == "qualify":
            return qualify(args.campaign, args.protocol, args.opportunity, args.scratch_dir)
        if args.command == "intake":
            return intake(args.campaign, args.specialist, args.specialist_registry, args.release, args.acceptance,
                          args.expected_acceptance, args.scratch_dir)
        if args.command == "readiness":
            return readiness(args.learn, args.qualify, args.intake, args.scratch_dir)
        if args.command == "research":
            return research(args.campaign, args.economics, args.specialist, args.specialist_registry, args.release, args.acceptance,
                            args.expected_acceptance, args.scratch_dir, market_notes=args.market_notes, market_registry=args.market_registry,
                            relation_notes=args.relation_notes, relation_registry=args.relation_registry)
        if args.command == "account":
            return account(args.readiness, args.scratch_dir, **{k: getattr(args, k) for k in COMMANDS["account"][1]})
        return verify(args.scratch_dir)
    except STOPS as stop:
        return {"status": "STOPPED", "reason_code": str(stop)}
    except FileExistsError:
        return {"status": "STOPPED", "reason_code": "WRITE_ONCE_CONFLICT"}
    except Exception:  # noqa: BLE001 - sanitized
        return {"status": "STOPPED", "reason_code": "INTERNAL_REFUSAL"}


# command: (required flags, optional flags)
COMMANDS = {"run": (("inputs", "pin-root"), ()),
            "learn": (("campaign", "methods", "outcomes", "routing", "engineering"), ()),
            "qualify": (("campaign", "protocol"), ("opportunity",)),
            "intake": (("campaign", "specialist", "specialist-registry"), ("acceptance",)),
            "readiness": (("learn", "qualify"), ("intake",)),
            "research": (("campaign", "economics", "specialist", "specialist-registry", "acceptance"),
                         ("market-notes", "market-registry", "relation-notes", "relation-registry")),
            "account": (("readiness",), ("research", "study", "learning", "improvement", "paper")),
            "verify": ((), ())}


def main(argv: list[str] | None = None) -> int:
    parser = B3._Parser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=B3._Parser)
    for name, (required, optional) in COMMANDS.items():
        command: argparse.ArgumentParser = sub.add_parser(name)
        for flag in required + ("scratch-dir",):
            command.add_argument("--" + flag, required=True, type=Path)
        for flag in optional:
            command.add_argument("--" + flag, type=Path, default=None)
        if name == "learn":
            command.add_argument("--expected-review", required=True, action="append")
        if name in ("intake", "research"):
            command.add_argument("--release", required=True)
            command.add_argument("--expected-acceptance", required=name == "research", default=None)
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
