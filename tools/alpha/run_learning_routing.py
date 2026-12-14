"""B5-A offline A8 learning return and reviewed next-task routing operator (S10-CAP-LEARNING-ROUTING-01).

  run    --b4-scratch DIR --methods-scratch DIR --outcomes FILE --routing FILE [--expected-review ID]...
         --scratch-dir DIR
  resume --scratch-dir DIR
  verify --scratch-dir DIR
  run-real    --study DIR [--champion-study DIR] --capture DIR... --acceptance FILE --expected-acceptance ID
              [--prior FILE]... [--review DIR --review-registry FILE] --scratch-dir DIR
  verify-real --scratch-dir DIR [--capture DIR]...

One finite, manual, offline pass over caller-named sealed native trees: a sealed B4 v1 campaign scratch, a sealed
B1-B methods scratch, a LEARN-01 outcomes packet and a closed routing file (selection + v1/v2/v3 route policies +
fixture reviews); each review must hash to the separately supplied ``--expected-review`` trust anchor. ``run``
checks layouts and lstat caps, freezes copies, cold-verifies them with the unmodified native B4 / forecast /
B1-B verifiers, binds the A8 ``W09_PENDING`` handoff and frozen forecast, writes one durable intent, then calls the
unmodified LEARN-01 ``run`` once, verifies it strictly, plans every decision with the native B4 planner and runs the
approved candidate once through the unmodified B4 ``run`` (rollback is planning only), and seals one write-once
receipt. Any failure after the intent quarantines; ``resume`` never repeats an attempt (it only quarantines or
verifies) and ``verify`` is read-only. Every socket entry point is blocked; caller files are never written.

``run-real`` is the separate real lane: one finished prospective study against the market price, or against a second
study of the same cases. Every settlement is derived again from the archived capture bytes, repeated events earn no
credit, and the result is a PENDING proposal or no change. ``verify-real`` recomputes the sealed receipt.

Exit codes: 0 RUN_COMPLETE / SEALED_VERIFIED / VERIFIED, 1 refusal, quarantine or tamper, 2 usage error.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import learning_feedback as LF  # noqa: E402
from src.data_layer.analytical_research import learning_routing as LR  # noqa: E402
from src.data_layer.analytical_research import nine_role_coordination as NR  # noqa: E402
from src.data_layer.analytical_research import prospective_study as PS  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from tools.alpha import run_execution_economics_spine as B3  # noqa: E402
from tools.alpha import run_forecast_evaluation as FCLI  # noqa: E402
from tools.alpha import run_forecast_methods_integration as FMICLI  # noqa: E402
from tools.alpha import run_learning_feedback as LCLI  # noqa: E402
from tools.alpha import run_nine_role_coordination as B4  # noqa: E402
from tools.alpha import run_operational_completion as OPS  # noqa: E402
from tools.alpha import run_related_market_alpha as REL  # noqa: E402
from tools.alpha import run_relation_wallet_spine as B2  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402

MAX_JSON_BYTES = 1 << 20
MAX_RECEIPT_BYTES = 16 << 20
MAX_SCRATCH_BYTES = 6 << 30  # derived bound: B4 tree + methods tree + 3 case copies + JSON, checked before any copy
OK_STATUSES = ("RUN_COMPLETE", "SEALED_VERIFIED", "VERIFIED")
STOPS = (LR.RoutingStop, PS.StudyStop) + B4.STOPS
CHANGED = STOPS + (KeyError, TypeError, AttributeError, OSError, ValueError)
SHAPE = (KeyError, TypeError, AttributeError, IndexError)
LOCK, INTENT, QUARANTINE, RECEIPT = "active.lock", "intent.json", "quarantine.json", "receipt.json"
INPUT_TOP = {"b4": True, "methods": True, "outcomes.json": False, "routing.json": False, "expected_reviews.json": False}
SEALED_TOP = {"inputs": True, INTENT: False, "learn": True, "next": True, RECEIPT: False}
B4_TOP = {"inputs": True, "plan.json": False, "journal": True, "receipt.json": False}
METHODS_TOP = {"inputs": True, "receipt.json": False}
LEARN_TOP = {"inputs": True, "receipt.json": False}
LEARN_INPUTS = {"forecast": True, "outcomes.json": False}  # B5-A never supplies the optional Alpha registry
DIR = "DIR"  # a directory's witness value (never a sha256 hex); stripped before the sealed inventory


def code_identity() -> str:
    digest = hashlib.sha256()
    for path in (Path(__file__), Path(LR.__file__)):
        digest.update(path.resolve().read_bytes())
    return "code:sha256:" + digest.hexdigest()


# ------------------------------------------------------------------ R009 bounded reads, trees, layout


def _strict(raw: bytes, code: str):
    value = SGCLI._strict_json(raw, code)
    LR._require(SG.SECRET_RE.search(raw.decode("utf-8", "replace")) is None, "SECRET_MATERIAL_REJECTED")
    return value


def _json(path: Path, limit: int, code: str):
    return SGCLI._strict_json(B4._read(path, limit, code), code)


def _hash_tree(root: Path) -> tuple[dict, int]:
    """lstat-only walk under B3's caps (links, reparse points, hardlinks, sidecars refused), then the hashes."""
    files = B3._walk(root)
    return {rel: B2._sha(path) for rel, path in sorted(files.items())}, sum(os.lstat(p).st_size for p in files.values())


def _copy(source: Path, target: Path) -> None:
    shutil.copytree(source, target, copy_function=shutil.copyfile)  # keeps empty native directories, no metadata


def _paths(scratch: Path, slot: str) -> dict:
    inputs, nxt = scratch / "inputs", scratch / "next"
    case = inputs / "b4" / "inputs" / slot
    return {"inputs": inputs, "b4": inputs / "b4", "methods": inputs / "methods", "case": case,
            "forecast": case / "inputs" / B2.LAYOUT["spine"] / "forecast", "learn": scratch / "learn", "next": nxt,
            "evidence": nxt / "evidence", "manifest": nxt / "candidate_manifest.json", "candidate": nxt / "candidate_b4"}


def _seal_inventory(scratch: Path) -> dict:
    files = B3._walk(scratch)
    return {rel: B2._sha(path) for rel, path in sorted(files.items()) if rel not in (RECEIPT, LOCK)}


def _under(root: Path, inventory: dict, scratch: Path) -> dict:
    """The tree's hashes keyed relative to the scratch: one flat witness of exactly the bytes consumed."""
    prefix = root.relative_to(scratch).as_posix() + "/"
    return {prefix + rel: sha for rel, sha in inventory.items()}


def _sub(witness: dict, root: Path, scratch: Path) -> dict:
    prefix = root.relative_to(scratch).as_posix() + "/"
    return {rel[len(prefix):]: sha for rel, sha in witness.items() if rel.startswith(prefix)}


def _witnessed(witness: dict, scratch: Path, path: Path, code: str):
    """A bounded read of a receipt a native verifier just accepted: exactly the bytes captured before the call."""
    raw = B4._read(path, MAX_RECEIPT_BYTES, code)
    LR._require(witness.get(path.relative_to(scratch).as_posix()) == hashlib.sha256(raw).hexdigest(),
                "EVIDENCE_CHANGED_AFTER_CAPTURE")
    return SGCLI._strict_json(raw, code)


def _dirs(root: Path, scratch: Path) -> dict:
    """Every directory below root (each lstat-checked by the B3 walk that precedes this call), under the same file cap:
    the layout commitment a file-only witness cannot carry, since an empty directory has no file to hash."""
    out = {}
    for dirpath, dirnames, _ in os.walk(root, followlinks=False):
        out.update({(Path(dirpath) / name).relative_to(scratch).as_posix() + "/": DIR for name in dirnames})
        LR._require(len(out) <= B3.MAX_TOTAL_FILES, "INPUT_TOO_LARGE")
    return out


def _files(witness: dict) -> dict:
    return {rel: sha for rel, sha in witness.items() if sha != DIR}


def _snapshot(root: Path, scratch: Path) -> dict:
    """The tree's file hashes and its exact directory set (root included), scratch-relative."""
    files = _under(root, _hash_tree(root)[0], scratch)
    return {**files, root.relative_to(scratch).as_posix() + "/": DIR, **_dirs(root, scratch)}


def _full(scratch: Path) -> dict:
    """The whole bounded scratch: file hashes (receipt and lock excluded) and every directory."""
    return {**_seal_inventory(scratch), **_dirs(scratch, scratch)}


def _same(fn, expected, code: str) -> None:
    try:
        same = fn() == expected
    except CHANGED:
        same = False
    LR._require(same, code)


def _inputs(scratch: Path) -> dict:
    """Exact frozen input layouts by lstat, then the B4 and methods trees as a scratch-relative witness."""
    inputs = scratch / "inputs"
    B4._entries(inputs, INPUT_TOP, {}, "INPUT_LAYOUT_INVALID")
    B4._entries(inputs / "b4", B4_TOP, {}, "INPUT_LAYOUT_INVALID")
    B4._entries(inputs / "methods", METHODS_TOP, {}, "INPUT_LAYOUT_INVALID")
    return {**_snapshot(inputs / "b4", scratch), **_snapshot(inputs / "methods", scratch)}


def _receipt_bytes(receipt: dict) -> bytes:
    return json.dumps(receipt, sort_keys=True, indent=1, ensure_ascii=False).encode("utf-8")


def _shape(fn, *args):
    try:
        return fn(*args)
    except SHAPE:
        raise LR.RoutingStop("NATIVE_FIELD_SHAPE_INVALID") from None


def _code(error: BaseException) -> str:
    code = str(error) if isinstance(error, (LR.RoutingStop, NR.CoordinationStop)) else str(error).split(":")[0]
    return code if NR.CODE_RE.fullmatch(code) else "NATIVE_REFUSAL"


@contextmanager
def _writer(scratch: Path):
    """The one writer: O_EXCL lock, released only by its owner on unwinding; never stolen or aged out."""
    try:
        B4._write_new(scratch / LOCK, SG.canonical_bytes({"schema_id": "b5a-learning-routing-lock-v1", "wp_id": LR.WP_ID}))
    except FileExistsError:
        raise LR.RoutingStop("WRITER_LOCK_PRESENT") from None
    try:
        yield
    finally:
        os.unlink(scratch / LOCK)


# ------------------------------------------------------------------ R001/R002/R005 frozen inputs, native cold verification


def _frozen(scratch: Path) -> dict:
    inputs = scratch / "inputs"
    trees = _inputs(scratch)
    raw = {name: B4._read(inputs / name, limit, "INPUT_UNREADABLE")
           for name, limit in (("routing.json", MAX_JSON_BYTES), ("outcomes.json", LCLI.MAX_OUTCOMES_BYTES),
                               ("expected_reviews.json", MAX_JSON_BYTES))}
    routing = _strict(raw["routing.json"], "ROUTING_JSON_INVALID")
    _shape(LR.validate_routing, routing)
    expected = _strict(raw["expected_reviews.json"], "EXPECTED_REVIEW_ID_INVALID")
    LR.check_expected(routing, expected)
    LR._require(raw["expected_reviews.json"] == SG.canonical_bytes(expected), "EXPECTED_REVIEW_ID_INVALID")
    _strict(raw["outcomes.json"], "OUTCOMES_JSON_INVALID")
    witness = dict(trees, **{"inputs/" + name: hashlib.sha256(data).hexdigest() for name, data in raw.items()})
    summary = {"routing_sha256": witness["inputs/routing.json"], "outcomes_sha256": witness["inputs/outcomes.json"],
               "expected_review_ids": expected, "b4_tree_sha256": LR.sha_json(_files(_sub(trees, inputs / "b4", scratch))),
               "methods_tree_sha256": LR.sha_json(_files(_sub(trees, inputs / "methods", scratch)))}
    return {"routing": routing, "expected": expected, "summary": summary, "scratch": scratch, "trees": trees,
            "witness": witness, "paths": _paths(scratch, routing["selection"]["case_slot"])}


def _id(receipt) -> object:
    return receipt.get("receipt_id") if isinstance(receipt, dict) else None


def _verified(frozen: dict) -> tuple[dict, dict, dict]:
    """Unmodified native verifiers on the frozen copies; each receipt then used is exactly the byte witnessed before
    the call and carries the id the verifier returned; afterwards the frozen inputs are still exactly the witness."""
    paths, selection, scratch, witness = frozen["paths"], frozen["routing"]["selection"], frozen["scratch"], frozen["witness"]

    def read(path: Path, code: str):
        return _witnessed(witness, scratch, path, code)
    checked = B4.verify(paths["b4"])
    LR._require(checked["status"] == "VERIFIED", "B4_VERIFY_REFUSED")
    LR._require(checked["receipt_id"] == selection["b4_receipt_id"], "B4_RECEIPT_ID_MISMATCH")
    b4_receipt = read(paths["b4"] / "receipt.json", "B4_RECEIPT_UNREADABLE")
    LR._require(_id(b4_receipt) == checked["receipt_id"], "B4_RECEIPT_ID_MISMATCH")
    selected = _shape(LR.select_handoff, b4_receipt, selection)
    case, spine = paths["case"], paths["case"] / "inputs" / B2.LAYOUT["spine"]
    view = {"source_kind": "B2", "receipt_id": selection["b2_receipt_id"], "b3": None,
            "b2": read(case / "receipt.json", "NATIVE_RECEIPT_UNREADABLE"),
            "spine": read(spine / "receipt.json", "NATIVE_RECEIPT_UNREADABLE"),
            "w01": read(spine / "w01" / "receipt.json", "NATIVE_RECEIPT_UNREADABLE")}
    LR._require(B4._lineage(view) == selected["lineage"], "NESTED_LINEAGE_MISMATCH")
    checked = FCLI.verify(paths["forecast"])
    LR._require(checked["status"] == "VERIFIED", "FORECAST_VERIFY_FAILED")
    forecast = read(paths["forecast"] / "receipt.json", "FORECAST_RECEIPT_UNREADABLE")
    LR._require(_id(forecast) == checked["receipt_id"], "FORECAST_RECEIPT_ID_MISMATCH")
    binding = _shape(LR.bind_forecast, view["spine"], forecast, selected)
    _shape(LR.require_pre_outcome, read(paths["forecast"] / "frozen_cases.json", "FORECAST_RECEIPT_UNREADABLE"), binding)
    checked = FMICLI.verify(paths["methods"])
    LR._require(checked["status"] == "VERIFIED", "METHODS_VERIFY_FAILED")
    receipt = read(paths["methods"] / "receipt.json", "METHODS_RECEIPT_UNREADABLE")
    LR._require(_id(receipt) == checked["receipt_id"], "METHODS_RECEIPT_ID_MISMATCH")
    methods = _shape(LR.methods_provenance, receipt, binding["forecast_receipt_id"])
    _same(lambda: _inputs(scratch), frozen["trees"], "EVIDENCE_CHANGED_AFTER_CAPTURE")
    return selected, binding, methods


def verified_learning(learn: Path, inventory: dict | None = None) -> dict:
    """Native LEARN verify, then the strict seam it leaves open (Python equality accepts a rehashed False -> 0):
    recompute with the native evaluator under the verified claimed identity and compare exact canonical and
    serialized bytes. The receipt is the byte witnessed before the call; the tree is unchanged afterwards."""
    inventory = _hash_tree(learn)[0] if inventory is None else inventory
    checked = LCLI.verify(learn)
    LR._require(checked["status"] == "VERIFIED", "LEARNING_VERIFY_FAILED")
    raw = B4._read(learn / "receipt.json", MAX_RECEIPT_BYTES, "LEARNING_RECEIPT_UNREADABLE")
    LR._require(inventory.get("receipt.json") == hashlib.sha256(raw).hexdigest(), "EVIDENCE_CHANGED_AFTER_CAPTURE")
    receipt = SGCLI._strict_json(raw, "LEARNING_RECEIPT_UNREADABLE")
    LR._require(_id(receipt) == checked["receipt_id"], "LEARNING_RECEIPT_ID_MISMATCH")
    claimed = receipt["core"]["code_identity"]
    LR._require(claimed == LCLI.code_identity(), "LEARNING_CODE_IDENTITY_NOT_CURRENT")  # no legacy downgrade here
    expected = LF.finalize_receipt(LCLI._evaluate(learn, claimed))
    LR._require(SG.canonical_bytes(receipt) == SG.canonical_bytes(expected), "LEARNING_RECEIPT_NONCANONICAL")
    LR._require(raw == _receipt_bytes(expected), "LEARNING_RECEIPT_BYTES_NONCANONICAL")
    _same(lambda: _hash_tree(learn)[0], inventory, "EVIDENCE_CHANGED_AFTER_CAPTURE")
    return receipt


def _learned(frozen: dict) -> tuple[dict, dict]:
    """F1 join before any LEARN fact is used: the nested native LEARN consumed exactly B5-A's witnessed frozen forecast
    copy and committed outcomes bytes (the layout this contract generates; no registry, nothing foreign), and its own
    receipt names exactly those input hashes."""
    scratch, learn = frozen["scratch"], frozen["paths"]["learn"]
    B4._entries(learn, LEARN_TOP, {}, "LEARNING_LAYOUT_INVALID")
    B4._entries(learn / "inputs", LEARN_INPUTS, {}, "LEARNING_LAYOUT_INVALID")
    learned = _snapshot(learn, scratch)
    inventory = _files(_sub(learned, learn, scratch))
    forecast = _files(_sub(frozen["witness"], frozen["paths"]["forecast"], scratch))
    consumed = {"outcomes.json": frozen["witness"]["inputs/outcomes.json"],
                **{"forecast/" + rel: sha for rel, sha in forecast.items()}}
    LR._require({rel: sha for rel, sha in inventory.items() if rel != "receipt.json"}
                == {"inputs/" + rel: sha for rel, sha in consumed.items()}, "LEARNING_INPUT_MISMATCH")
    receipt = verified_learning(learn, inventory)
    LR._require(_shape(lambda: receipt["core"]["inputs"]["file_sha256"]) == consumed, "LEARNING_INPUT_MISMATCH")
    _same(lambda: _snapshot(learn, scratch), learned, "EVIDENCE_CHANGED_AFTER_CAPTURE")  # directories too
    return receipt, learned


def _intent(frozen: dict) -> dict:
    planned = ["LEARN_01_RUN"] + (["B4_CANDIDATE_RUN"] if len(frozen["routing"]["policies"]) > 1 else [])
    intent = {"schema_id": LR.INTENT_SCHEMA, "wp_id": LR.WP_ID, "version": LR.VERSION, "inputs": frozen["summary"],
              "selection": frozen["routing"]["selection"], "planned_native_runs": planned, "max_attempts": 1,
              "automatic_retry": False}
    return {"intent_id": LR.ident("intent", intent), "intent": intent}


# ------------------------------------------------------------------ R006-R008 native planning and the one candidate run


def _next_layout(paths: dict, candidate: bool) -> None:
    B4._entries(paths["next"], {"evidence": True, **({"candidate_manifest.json": False, "candidate_b4": True}
                                                     if candidate else {})}, {}, "NEXT_LAYOUT_INVALID")
    B4._entries(paths["evidence"], {"case-01": True}, {}, "NEXT_LAYOUT_INVALID")


def _route(frozen: dict, selected: dict, binding: dict, learning: dict, *, execute: bool) -> tuple[dict, list, dict]:
    paths, scratch = frozen["paths"], frozen["scratch"]
    routed = _shape(LR.decide_routes, frozen["routing"], frozen["expected"], LR.route_facts(selected, binding, learning))
    has_candidate = any(d["kind"] == LR.CANDIDATE for d in routed["decisions"])
    if execute:
        paths["next"].mkdir()
        _copy(paths["case"], paths["evidence"] / "case-01")
    _next_layout(paths, has_candidate and not execute)
    case = _sub(frozen["witness"], paths["case"], scratch)  # the witnessed frozen case, never a fresh reread
    b2_id = selected["b2_receipt_id"]
    manifest = json.loads(LR.manifest_bytes(LR.ROUTE_OF[1], b2_id))
    B4._cases_layout(paths["evidence"], manifest)  # the native closed case layout, champion-only included
    summary, hashes = B4._inventory(paths["evidence"], manifest)
    LR._require(hashes["case-01"] == _files(case), "NEXT_EVIDENCE_MISMATCH")  # every native plan binds exactly that copy
    witness = _under(paths["evidence"] / "case-01", case, scratch)  # files and the frozen case's directory set
    decisions = []
    for decision in routed["decisions"]:
        raw = LR.manifest_bytes(decision["route"], b2_id)
        plan = LR.native_plan(raw, B4._bound(summary, raw))  # native ids from native inputs only
        decision = dict(decision, plan=plan)
        if decision["kind"] == LR.CANDIDATE:
            got = None
            if execute:
                B4._write_new(paths["manifest"], raw)
                got = B4.run(paths["manifest"], paths["evidence"], paths["candidate"])  # the one native consumer run
                LR._require(got["status"] == "RUN_COMPLETE", "CANDIDATE_RUN_INCOMPLETE")
            LR._require(B4._read(paths["manifest"], MAX_JSON_BYTES, "CANDIDATE_MANIFEST_MISMATCH") == raw,
                        "CANDIDATE_MANIFEST_MISMATCH")
            witness["next/candidate_manifest.json"] = hashlib.sha256(raw).hexdigest()
            snapshot = _snapshot(paths["candidate"], scratch)
            checked = B4.verify(paths["candidate"])
            receipt = _witnessed(snapshot, scratch, paths["candidate"] / "receipt.json", "CANDIDATE_RECEIPT_UNREADABLE")
            LR._require(checked["status"] == "VERIFIED" and checked["receipt_id"] == _id(receipt)
                        and (got is None or got["receipt_id"] == checked["receipt_id"]), "CANDIDATE_VERIFY_REFUSED")
            _same(lambda: _snapshot(paths["candidate"], scratch), snapshot, "EVIDENCE_CHANGED_AFTER_CAPTURE")
            witness.update(snapshot)
            decision["candidate"] = _shape(LR.check_candidate, receipt, plan)
        decision["decision_id"] = LR.decision_id(decision, plan)
        decisions.append(decision)
    if execute:
        _next_layout(paths, has_candidate)
    return routed, decisions, witness


def _now(frozen: dict, *, sealed: bool, candidate: bool) -> dict:
    """Exact layouts again, then the whole bounded scratch: file hashes (receipt and lock excluded) and directories."""
    scratch, paths = frozen["scratch"], frozen["paths"]
    top = SEALED_TOP if sealed else {k: v for k, v in SEALED_TOP.items() if k != RECEIPT}
    B4._entries(scratch, top, {} if sealed else {LOCK: False}, "SCRATCH_LAYOUT_INVALID")
    _inputs(scratch)
    B4._entries(paths["learn"], LEARN_TOP, {}, "LEARNING_LAYOUT_INVALID")
    B4._entries(paths["learn"] / "inputs", LEARN_INPUTS, {}, "LEARNING_LAYOUT_INVALID")
    _next_layout(paths, candidate)
    return _full(scratch)


def _witness(frozen: dict, intent: dict, learned: dict, routed_witness: dict) -> dict:
    """Exactly what was consumed: frozen inputs, the intent, the verified LEARN tree and the next evidence, each with
    its directory set, plus the fixed skeleton directories the exact layouts require."""
    return {**frozen["witness"], INTENT: hashlib.sha256(SG.canonical_bytes(intent)).hexdigest(), **learned,
            **routed_witness, **dict.fromkeys(("inputs/", "next/", "next/evidence/"), DIR)}


def _core(scratch: Path, frozen: dict, intent: dict, selected: dict, binding: dict, learning: dict, methods: dict,
          routed: dict, decisions: list, sealed_inventory: dict) -> dict:
    return _shape(lambda: LR.build_core(
        code_identity=code_identity(), inputs=frozen["summary"], intent_id=intent["intent_id"], selected=selected,
        binding=binding, learning=learning, methods=methods, routing=frozen["routing"], expected=frozen["expected"],
        routed=routed, decisions=decisions, sealed_inventory=_files(sealed_inventory)))


def _quarantine(scratch: Path, intent_id: str, reason: str) -> None:
    try:  # closed, durable, never a second attempt; nothing else in the scratch is touched
        B4._write_new(scratch / QUARANTINE, SG.canonical_bytes({"schema_id": LR.QUARANTINE_SCHEMA, "wp_id": LR.WP_ID,
                                                                "intent_id": intent_id, "reason": reason}))
    except OSError:
        pass


# ------------------------------------------------------------------ commands


def run(b4_scratch, methods_scratch, outcomes, routing, expected_reviews, scratch_dir) -> dict:
    scratch = B3._scratch(scratch_dir)
    with B4._guarded() as blocked:
        try:
            result = _run(b4_scratch, methods_scratch, outcomes, routing, expected_reviews, scratch, blocked)
        except STOPS:
            if blocked():
                raise LR.RoutingStop("NETWORK_ATTEMPT_BLOCKED") from None
            raise
    LR._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
    return result


def _run(b4_scratch, methods_scratch, outcomes, routing, expected_reviews, scratch: Path, blocked) -> dict:
    caller = {name: REL._caller_path(str(value), directory=directory, scratch=scratch)
              for name, value, directory in (("b4", b4_scratch, True), ("methods", methods_scratch, True),
                                             ("outcomes", outcomes, False), ("routing", routing, False))}
    LR._require(all(v is not None for v in caller.values()), "INPUT_PATH_UNUSABLE")
    LR._require(not any(REL._inside(a, b) for a in caller.values() for b in caller.values() if a != b),
                "INPUT_PATHS_OVERLAP")
    LR._require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")  # write once, no hidden rerun
    raw = {"routing": B4._read(caller["routing"], MAX_JSON_BYTES, "ROUTING_UNREADABLE"),
           "outcomes": B4._read(caller["outcomes"], LCLI.MAX_OUTCOMES_BYTES, "OUTCOMES_UNREADABLE")}
    plan_routing = _strict(raw["routing"], "ROUTING_JSON_INVALID")
    _shape(LR.validate_routing, plan_routing)
    _strict(raw["outcomes"], "OUTCOMES_JSON_INVALID")
    expected = list(expected_reviews or [])
    LR.check_expected(plan_routing, expected)
    raw["expected"] = SG.canonical_bytes(expected)
    B4._entries(caller["b4"], B4_TOP, {}, "B4_SCRATCH_LAYOUT_INVALID")
    B4._entries(caller["methods"], METHODS_TOP, {}, "METHODS_SCRATCH_LAYOUT_INVALID")
    trees = {k: _hash_tree(caller[k]) for k in ("b4", "methods")}  # caps by lstat first, then hashes
    prefix = "inputs/" + plan_routing["selection"]["case_slot"] + "/"
    case_bytes = sum(os.lstat(caller["b4"] / rel).st_size for rel in trees["b4"][0] if rel.startswith(prefix))
    LR._require(case_bytes > 0, "SELECTION_CASE_INVALID")
    LR._require(trees["b4"][1] + trees["methods"][1] + 3 * case_bytes + sum(map(len, raw.values())) <= MAX_SCRATCH_BYTES,
                "SCRATCH_CAP_EXCEEDED")
    scratch.mkdir(parents=True, exist_ok=True)
    with _writer(scratch):
        inputs = scratch / "inputs"
        inputs.mkdir()
        for key in trees:
            _copy(caller[key], inputs / key)
        for name, key in (("routing.json", "routing"), ("outcomes.json", "outcomes"), ("expected_reviews.json", "expected")):
            B4._write_new(inputs / name, raw[key])
        LR._require({k: _hash_tree(inputs / k)[0] for k in trees} == {k: v[0] for k, v in trees.items()},
                    "INPUT_CHANGED_DURING_FREEZE")
        frozen = _frozen(scratch)
        selected, binding, methods = _verified(frozen)
        LR._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
        intent = _intent(frozen)
        B4._write_new(scratch / INTENT, SG.canonical_bytes(intent))  # durable before the first native run
        try:
            paths = frozen["paths"]
            got = LCLI.run(paths["forecast"], inputs / "outcomes.json", paths["learn"])
            LR._require(got["status"] == "RUN_COMPLETE" and not blocked(), "LEARNING_RUN_INCOMPLETE")
            learn_receipt, learned = _learned(frozen)
            LR._require(got["receipt_id"] == learn_receipt["receipt_id"], "LEARNING_RECEIPT_ID_MISMATCH")
            learning = _shape(LR.learning_facts, learn_receipt, binding)
            routed, decisions, routed_witness = _route(frozen, selected, binding, learning, execute=True)
            LR._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
            try:  # the caller trees and files are still exactly the captured bytes
                same = {k: _hash_tree(caller[k])[0] for k in trees} == {k: v[0] for k, v in trees.items()} and all(
                    B4._read(caller[k], len(raw[k]), "INPUT_CHANGED") == raw[k] for k in ("routing", "outcomes"))
            except CHANGED:
                same = False
            LR._require(same, "INPUT_CHANGED_DURING_RUN")
            witness = _witness(frozen, intent, learned, routed_witness)
            candidate = any(d["kind"] == LR.CANDIDATE for d in decisions)
            # never adopt changed bytes by hashing them anew: the sealed inventory is the consumed witness, exactly
            _same(lambda: _now(frozen, sealed=False, candidate=candidate), witness, "SCRATCH_CHANGED_BEFORE_SEAL")
            core = _core(scratch, frozen, intent, selected, binding, learning, methods, routed, decisions, witness)
            receipt = LR.finalize(core)
            data = _receipt_bytes(receipt)
            LR._require(len(data) <= MAX_RECEIPT_BYTES, "RECEIPT_TOO_LARGE")
            B4._write_new(scratch / RECEIPT, data)
        except BaseException as error:  # noqa: BLE001 - after the intent every failure is one durable quarantine
            reason = ("NETWORK_ATTEMPT_BLOCKED" if blocked() else _code(error) if isinstance(error, STOPS)
                      else "NATIVE_EXCEPTION" if isinstance(error, Exception) else NR.QUARANTINE_REASON)
            _quarantine(scratch, intent["intent_id"], reason)
            raise
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "outcome": routed["outcome"],
            "decisions": [{"kind": d["kind"], "plan_id": d["plan"]["plan_id"], "execution": d["execution"]}
                          for d in decisions], "network_attempts": 0}


def resume(scratch_dir) -> dict:
    """Never a second attempt: a sealed scratch is verified; an interrupted one is quarantined (or already is)."""
    scratch = B3._scratch(scratch_dir)
    LR._require(scratch.is_dir(), "SCRATCH_INVALID")
    if os.path.lexists(scratch / RECEIPT):
        checked = verify(scratch)
        return dict(checked, status="SEALED_VERIFIED") if checked["status"] == "VERIFIED" else checked
    LR._require(not os.path.lexists(scratch / LOCK), "WRITER_LOCK_PRESENT")
    if os.path.lexists(scratch / QUARANTINE):
        record = _json(scratch / QUARANTINE, MAX_JSON_BYTES, "QUARANTINE_INVALID")
        LR._require(type(record) is dict and set(record) == {"schema_id", "wp_id", "intent_id", "reason"}
                    and record["schema_id"] == LR.QUARANTINE_SCHEMA and type(record["reason"]) is str
                    and NR.CODE_RE.fullmatch(record["reason"]) is not None, "QUARANTINE_INVALID")
        return {"status": "QUARANTINED", "reason_code": record["reason"], "network_attempts": 0}
    intent = _json(scratch / INTENT, MAX_JSON_BYTES, "NOTHING_IN_FLIGHT")
    LR._require(type(intent) is dict and LR.ID_RE["intent"].fullmatch(str(intent.get("intent_id"))) is not None,
                "INTENT_INVALID")
    with _writer(scratch):
        _quarantine(scratch, intent["intent_id"], NR.QUARANTINE_REASON)
    return {"status": "QUARANTINED", "reason_code": NR.QUARANTINE_REASON, "network_attempts": 0}


def verify(scratch_dir) -> dict:
    """Cold and read-only: every native verifier again, the strict LEARN seam, the policy chain and native plans
    recomputed; the whole core compared as exact canonical bytes; the sealed tree unchanged before and after."""
    scratch = B3._scratch(scratch_dir)
    LR._require(scratch.is_dir(), "SCRATCH_INVALID")
    LR._require(not os.path.lexists(scratch / LOCK), "ACTIVE_WRITER_PRESENT")
    failures = []
    with B4._guarded() as blocked:
        B4._entries(scratch, SEALED_TOP, {}, "SCRATCH_LAYOUT_INVALID")
        raw = B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "RECEIPT_UNREADABLE")
        receipt = SGCLI._strict_json(raw, "RECEIPT_UNREADABLE")
        before = _full(scratch)
        final = lambda: _full(scratch)  # noqa: E731 - until the layouts are known
        try:
            frozen = _frozen(scratch)
            intent = _intent(frozen)
            LR._require(B4._read(scratch / INTENT, MAX_JSON_BYTES, "INTENT_INVALID") == SG.canonical_bytes(intent),
                        "INTENT_MISMATCH")
            selected, binding, methods = _verified(frozen)
            learn_receipt, learned = _learned(frozen)
            learning = _shape(LR.learning_facts, learn_receipt, binding)
            routed, decisions, routed_witness = _route(frozen, selected, binding, learning, execute=False)
            witness = _witness(frozen, intent, learned, routed_witness)
            candidate = any(d["kind"] == LR.CANDIDATE for d in decisions)
            final = lambda: _now(frozen, sealed=True, candidate=candidate)  # noqa: E731
            LR._require(witness == before, "SEALED_INVENTORY_MISMATCH")  # nothing on disk beyond the consumed witness
            core = _core(scratch, frozen, intent, selected, binding, learning, methods, routed, decisions, witness)
            if not isinstance(receipt, dict) or set(receipt) != {"schema_id", "receipt_id", "core"}:
                failures.append("RECEIPT_SHAPE_INVALID")
            elif receipt["schema_id"] != LR.RECEIPT_SCHEMA:
                failures.append("RECEIPT_SCHEMA_INVALID")
            else:  # exact canonical bytes: no bool/int/float or null/absent conflation; id from the recomputed core
                if SG.canonical_bytes(receipt["core"]) != SG.canonical_bytes(core):
                    failures.append("CORE_MISMATCH")
                if receipt["receipt_id"] != LR.finalize(core)["receipt_id"]:
                    failures.append("RECEIPT_ID_MISMATCH")
                if raw != _receipt_bytes(receipt):
                    failures.append("RECEIPT_BYTES_NONCANONICAL")
        except STOPS as stop:
            failures.append("RECOMPUTE_REFUSED:" + _code(stop))
        except CHANGED[len(STOPS):]:
            failures.append("RECEIPT_FIELDS_INVALID")
        try:
            same = final() == before and B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "X") == raw
        except CHANGED:
            same = False
        if not same:
            failures.append("SCRATCH_CHANGED_DURING_VERIFY")
    LR._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
    return {"status": "VERIFIED" if not failures else "TAMPER_DETECTED", "failures": failures,
            "receipt_id": receipt.get("receipt_id") if isinstance(receipt, dict) and not failures else None,
            "network_attempts": 0}


# ------------------------------------------------------------------ the real cohort lane (C8)

REAL_LAYOUT = {"study": True, "acceptance.json": False, "expected_acceptance.json": False}
REAL_OPTIONAL = {"champion": True, "prior": True, "review": True, "review_registry.sqlite3": False}


def _study(root: Path, captures: dict | None) -> tuple[dict, dict]:
    """One natively verified finished study; given its captures, every settlement is derived again from archived bytes."""
    LR._require(OPS.verify_study(root)["phase"] == "COMPLETE", "STUDY_NOT_COMPLETE")
    state, _ = OPS._load_study(root)
    if captures is not None:
        LR._require(sorted(captures) == state["released"]["captures"], "SETTLEMENT_CAPTURES_DIFFER")
        again = OPS._settlements(state, list(captures.values()))
        LR._require(again == state["result"]["settlements"], "SETTLEMENT_ORIGIN_UNVERIFIED")
    method = {k: state["protocol"]["method"][k] for k in ("method_id", "method_sha256")}
    sealed = PS.digest(_json(root / "study_receipt.json", MAX_RECEIPT_BYTES, "STUDY_RECEIPT_INVALID"))
    return state, {"study_receipt_sha256": sealed, "captures": state["released"]["captures"], **method}


def _real_core(scratch: Path, captures: list | None) -> dict:
    inputs = scratch / "inputs"
    names = {e.name for e in os.scandir(inputs)}
    reviewed = "review" in names
    B4._entries(inputs, {**REAL_LAYOUT, **{k: REAL_OPTIONAL[k] for k in names & set(REAL_OPTIONAL)}}, {}, "INPUT_LAYOUT_INVALID")
    before = _hash_tree(inputs)[0]
    state, study = _study(inputs / "study", None if captures is None else OPS._captures(captures, _origin(inputs / "study")))
    origin, studies, champion, other = state["protocol"]["evidence_origin"], [study], LR.BASELINE, None
    if "champion" in names:
        old, found = _study(inputs / "champion", None if captures is None else OPS._captures(captures, origin))
        LR._require(old["protocol"]["evidence_origin"] == origin, "MIXED_EVIDENCE_ORIGIN")
        LR._require(found["method_sha256"] != study["method_sha256"], "CHAMPION_IS_CHALLENGER")
        studies.append(found)
        champion, other = {k: found[k] for k in LR.BASELINE}, LR.study_rows(old)
    document = _strict(B4._read(inputs / "acceptance.json", MAX_JSON_BYTES, "ACCEPTANCE_INVALID"), "ACCEPTANCE_INVALID")
    accepted = LR.check_acceptance(document, _json(inputs / "expected_acceptance.json", MAX_JSON_BYTES, "ACCEPTANCE_INVALID"), origin,
                                   [s["study_receipt_sha256"] for s in studies])
    seen, prior = set(), []
    for path in sorted((inputs / "prior").iterdir()) if "prior" in names else []:
        receipt = _json(path, MAX_RECEIPT_BYTES, "PRIOR_RECEIPT_INVALID")
        LR._require(type(receipt) is dict and receipt.get("schema_id") == LR.REAL_SCHEMA and LR.finalize_real(receipt["core"]) == receipt
                    and receipt["core"]["evidence_origin"] == origin, "PRIOR_RECEIPT_INVALID")
        prior.append(receipt["receipt_id"])
        seen |= {c[k] for c in receipt["core"]["comparison"]["cases"] for k in ("event_group", "market_id")}
    LR._require(len(set(prior)) == len(prior), "PRIOR_RECEIPT_REPEATED")
    core = LR.build_real(code_identity=code_identity(), origin=origin, studies=studies, acceptance=accepted, champion=champion,
                         challenger={k: study[k] for k in LR.BASELINE}, compared=LR.compare(LR.study_rows(state), other, seen), prior=sorted(prior),
                         inputs={k: v for k, v in before.items() if not k.startswith("review")})
    if reviewed:  # joined to the finished core: no number above can depend on it
        core["diagnosis"] = _diagnosis(inputs, core)
    _same(lambda: _hash_tree(inputs)[0], before, "EVIDENCE_CHANGED_AFTER_CAPTURE")
    return core


def _origin(study: Path) -> str:
    return OPS._load_study(study)[0]["protocol"]["evidence_origin"]


def _diagnosis(inputs: Path, base: dict) -> dict:
    """The A8 consumer: a verified P4 batch over exactly the worst cases of this receipt without any diagnosis."""
    from tools.alpha import run_hermes_provider_specialists as W14B
    base_id = LR.finalize_real(base)["receipt_id"]
    batch = W14B.read_batch(inputs / "review", inputs / "review_registry.sqlite3", "role-output-p4-v1", base["evidence_origin"])
    LR._require(batch["case"]["supplied"]["LEARNING"] == W14B.native_items(LR.diagnosis_facts(base, base_id)), "DIAGNOSIS_FACTS_MISMATCH")
    role = batch["roles"][1]
    return {"base_receipt_id": base_id, "role_receipt_id": batch["receipt_id"], "status": role["status"], "reason": role["reason"],
            "diagnoses": role["output"]["diagnoses"] if role["output"] else [], "advisory_only": True, "numbers_changed": False}


def run_real(study: Path, captures: list, acceptance: Path, expected_acceptance: str, scratch_dir: Path, champion: Path | None = None,
             prior: list | None = None, review: Path | None = None, review_registry: Path | None = None) -> dict:
    scratch = B3._scratch(scratch_dir)
    LR._require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")
    LR._require(bool(captures), "SETTLEMENT_CAPTURES_MISSING")
    given = [(study, True, "study"), (acceptance, False, "acceptance.json"), (champion, True, "champion"), (review, True, "review"),
             (review_registry, False, "review_registry.sqlite3"),
             *((p, False, f"prior/{i:03d}.json") for i, p in enumerate(prior or []))]
    LR._require((review is None) == (review_registry is None), "INPUT_PATH_UNUSABLE")
    with SGCLI.no_network() as attempts:
        paths = [(REL._caller_path(str(p), directory=d, scratch=scratch), d, name) for p, d, name in given if p is not None]
        LR._require(all(p is not None for p, _, _ in paths), "INPUT_PATH_UNUSABLE")
        (scratch / "inputs").mkdir(parents=True)
        for path, directory, name in paths:
            target = scratch / "inputs" / name
            target.parent.mkdir(exist_ok=True)
            if directory:
                B3._walk(path)
                _copy(path, target)
            else:
                shutil.copyfile(path, target)
        (scratch / "inputs" / "expected_acceptance.json").write_text(json.dumps(expected_acceptance), encoding="utf-8")
        receipt = LR.finalize_real(_real_core(scratch, captures))
        LR._require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
    OPS._seal(scratch / RECEIPT, receipt)
    core = receipt["core"]
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "evidence_origin": core["evidence_origin"],
            "decision": core["comparison"]["decision"], "reasons": core["comparison"]["reasons"], "network_attempts": 0}


def verify_real(scratch_dir: Path, captures: list | None = None) -> dict:
    """Recompute from the sealed inputs; settlements are re-derived only when their captures are supplied again."""
    scratch = B3._scratch(scratch_dir)
    B4._entries(scratch, {"inputs": True, RECEIPT: False}, {}, "SCRATCH_LAYOUT_INVALID")
    raw = B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "RECEIPT_INVALID")
    with SGCLI.no_network() as attempts:
        receipt = json.loads(json.dumps(LR.finalize_real(_real_core(scratch, captures or None))))
        LR._require(SGCLI._strict_json(raw, "RECEIPT_INVALID") == receipt and not attempts, "RECEIPT_CORE_MISMATCH")
    return {"status": "VERIFIED", "receipt_id": receipt["receipt_id"], "core": receipt["core"], "network_attempts": 0,
            "settlement_bytes": "RECHECKED" if captures else "NOT_SUPPLIED"}


def run_safe(args) -> dict:
    """Closed result for every outcome; never echoes input text, paths, ids or tracebacks."""
    try:
        if args.command == "run":
            return run(args.b4_scratch, args.methods_scratch, args.outcomes, args.routing, args.expected_review,
                       args.scratch_dir)
        if args.command == "run-real":
            return run_real(args.study, args.capture, args.acceptance, args.expected_acceptance, args.scratch_dir, args.champion_study,
                            args.prior, args.review, args.review_registry)
        if args.command == "verify-real":
            return {k: v for k, v in verify_real(args.scratch_dir, args.capture).items() if k != "core"}
        if args.command == "resume":
            return resume(args.scratch_dir)
        return verify(args.scratch_dir)
    except STOPS as stop:
        return {"status": "STOPPED", "reason_code": _code(stop)}
    except FileExistsError:
        return {"status": "STOPPED", "reason_code": "WRITE_ONCE_CONFLICT"}
    except Exception:  # noqa: BLE001 - sanitized
        return {"status": "STOPPED", "reason_code": "INTERNAL_REFUSAL"}


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # never echo caller arguments
        print(json.dumps({"status": "USAGE_ERROR", "reason_code": "USAGE_INVALID"}, sort_keys=True))
        raise SystemExit(2)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    first = sub.add_parser("run")
    for flag in ("--b4-scratch", "--methods-scratch", "--outcomes", "--routing", "--scratch-dir"):
        first.add_argument(flag, required=True, type=Path)
    first.add_argument("--expected-review", action="append", default=[])
    for name in ("resume", "verify"):
        sub.add_parser(name).add_argument("--scratch-dir", required=True, type=Path)
    real = sub.add_parser("run-real")
    for flag, kind in (("--study", Path), ("--acceptance", Path), ("--expected-acceptance", str), ("--scratch-dir", Path)):
        real.add_argument(flag, required=True, type=kind)
    for flag in ("--champion-study", "--review", "--review-registry"):
        real.add_argument(flag, type=Path, default=None)
    real.add_argument("--prior", action="append", type=Path, default=[])
    check = sub.add_parser("verify-real")
    check.add_argument("--scratch-dir", required=True, type=Path)
    for one in (real, check):
        one.add_argument("--capture", action="append", type=Path, default=[])
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
