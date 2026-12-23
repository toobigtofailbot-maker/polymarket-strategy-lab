"""B5-B/W10 A9 governed engineering improvement and B6/W11 recovery / operations export (S10-CAP-BOT-IMPROVEMENT-01).

  run     --b5a-scratch DIR --engineering DIR --expected-b5a-receipt ID --expected-b4-receipt ID --case-slot SLOT
          --scratch-dir DIR
  resume  --scratch-dir DIR
  verify  --scratch-dir DIR
  intake  --a9-scratch DIR --expected-receipt ID --expected-proposal ID --out FILE
  inspect --target DIR --kind B4|B5A|A9 --out FILE
  recover --target DIR --kind B4|B5A|A9 --inspection FILE --expected-inspection ID
          [--manifest FILE --evidence DIR --authorization FILE --expected-authorization ID --next-scratch DIR]
  export  --b4-scratch DIR --expected-b4-receipt ID [both repeated]... [--a9-scratch DIR --expected-a9-receipt ID]
          [--intake FILE --expected-intake ID]
          [--inspection FILE --expected-inspection ID --inspection-target DIR [all three repeated]...]
          [--improvement DIR --expected-improvement ID [--paper DIR] [--state-root DIR]]
          --release-head SHA --out FILE
  run-real    --learning DIR --expected-learning ID --engineering DIR [--finding DIR --finding-registry FILE] --scratch-dir DIR
  verify-real --scratch-dir DIR
  intake-real --a9-scratch DIR --expected-receipt ID --expected-proposal ID --out FILE

The three ``-real`` commands are the separate C9 lane: a verified C8 learning receipt plus the same engineering packet through
the same native six-lane triage, giving one PENDING proposal or one explicit no-change. ``--improvement`` adds the operations
section (receipt times, mode, cost, blockers, kill state) to the projection; without it the projection is the historical one.

One finite, manual, offline pass. ``run`` freezes a sealed B5-A scratch (which nests the sealed B4 v1 campaign) and a
caller engineering packet (provenance-pinned captures of native WP30 / WP32-input / WP34 / WP36 / exact-blob output),
cold-verifies them with the unmodified native B5-A and B4 verifiers against the separately supplied expected ids,
binds the A9 ``W10_PENDING`` handoff and the A8 return, derives closed facts (the native WP32 ``build_summary`` runs
in-process on each captured log; source blobs are parsed with ``ast``, never executed), writes one durable intent,
triages six lanes and seals one write-once receipt holding the proposal or non-proposal. Nothing is edited, applied,
dispatched or approved. ``intake`` writes a nonauthorizing PENDING_SIDE27_REVIEW record after a cold verify;
``inspect`` classifies a B4 / B5-A / A9 scratch read-only and seals a separate inspection record; ``recover`` acts
only as the native tool permits (native resume, or one explicitly pre-authorized, claimed-once next native B4 cycle);
``export`` cold-verifies and writes the immutable operations projection the read-only cockpit serves by digest.
Every socket entry point is blocked; caller files are never written.

Exit codes: 0 success / verified, 1 refusal, quarantine or tamper, 2 usage error.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import contextmanager
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import operator_cockpit_agent_ops as AGENT_OPS  # noqa: E402
from src.data_layer.analytical_research import bot_improvement as BI  # noqa: E402
from src.data_layer.analytical_research import learning_routing as LR  # noqa: E402
from src.data_layer.analytical_research import nine_role_coordination as NR  # noqa: E402
from src.data_layer.analytical_research import prospective_study as PS  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from tools.alpha import run_execution_economics_spine as B3  # noqa: E402
from tools.alpha import run_learning_routing as LRCLI  # noqa: E402
from tools.alpha import run_nine_role_coordination as B4  # noqa: E402
from tools.alpha import run_operational_completion as OPS  # noqa: E402
from tools.alpha import run_related_market_alpha as REL  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402
from tools.validation import validation_output_summary as VOS  # noqa: E402

MAX_JSON_BYTES = 1 << 20
MAX_RECEIPT_BYTES = 16 << 20
MAX_SCRATCH_BYTES = 8 << 30
MATRIX = REPO_ROOT / "docs" / "roadmaps" / "nine_agent_capability_first_20261117" / "03_FULL_36_CAPABILITY_ADOPTION_MATRIX.csv"
MATRIX_SHA256 = "ecea9023e74f7b97f0c6386ef00d9fc0ec57ef4919f70f3df432d2f5e529dedd"
OK_STATUSES = ("RUN_COMPLETE", "SEALED_VERIFIED", "VERIFIED", "INTAKE_RECORDED", "INSPECTION_RECORDED",
               "RECOVERED", "EXPORTED")
STOPS = (BI.ImprovementStop,) + LRCLI.STOPS
CHANGED = STOPS + (KeyError, TypeError, AttributeError, OSError, ValueError)
SHAPE = (KeyError, TypeError, AttributeError, IndexError)
CLAIM_SUFFIX = ".a9-next-cycle-claim.json"
LOCK, INTENT, QUARANTINE, RECEIPT = "active.lock", "intent.json", "quarantine.json", "receipt.json"
INPUT_TOP = {"b5a": True, "engineering": True, "selection.json": False}
ENGINEERING_TOP = {"packet.json": False, "raw": True}
SEALED_TOP = {"inputs": True, INTENT: False, RECEIPT: False}
DIR = LRCLI.DIR


def code_identity() -> str:
    digest = hashlib.sha256()
    for path in (Path(__file__), Path(BI.__file__), Path(AGENT_OPS.__file__)):
        digest.update(path.resolve().read_bytes())
    return "code:sha256:" + digest.hexdigest()


# ------------------------------------------------------------------ R006 bounded reads, layout, writer


def _strict(raw: bytes, code: str):
    value = SGCLI._strict_json(raw, code)
    BI._require(SG.SECRET_RE.search(raw.decode("utf-8", "replace")) is None, "SECRET_MATERIAL_REJECTED")
    return value


def _json(path: Path, limit: int, code: str):
    return _strict(B4._read(path, limit, code), code)


def _shape(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except SHAPE:
        raise BI.ImprovementStop("NATIVE_FIELD_SHAPE_INVALID") from None


def _code(error: BaseException) -> str:
    code = str(error) if isinstance(error, (BI.ImprovementStop, LR.RoutingStop, NR.CoordinationStop, PS.StudyStop)) \
        else str(error).split(":")[0]
    return code if NR.CODE_RE.fullmatch(code) else "NATIVE_REFUSAL"


def _id(receipt) -> object:
    return receipt.get("receipt_id") if isinstance(receipt, dict) else None


def _receipt_bytes(receipt: dict) -> bytes:
    return json.dumps(receipt, sort_keys=True, indent=1, ensure_ascii=False).encode("utf-8")


@contextmanager
def _writer(scratch: Path):
    """The one writer: O_EXCL lock, released only by its owner on unwinding; never stolen or aged out."""
    try:
        B4._write_new(scratch / LOCK, SG.canonical_bytes({"schema_id": "a9-bot-improvement-lock-v1", "wp_id": BI.WP_ID}))
    except FileExistsError:
        raise BI.ImprovementStop("WRITER_LOCK_PRESENT") from None
    try:
        yield
    finally:
        os.unlink(scratch / LOCK)


def _guarded_call(fn, *args):
    """The nested sticky native guard for one whole operation; a caught socket attempt never reaches success."""
    with B4._guarded() as blocked:
        try:
            result = fn(*args, blocked=blocked)
        except STOPS:
            if blocked():
                raise BI.ImprovementStop("NETWORK_ATTEMPT_BLOCKED") from None
            raise
    BI._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
    return result


def _caller(value, *, directory: bool, scratch: Path, code: str = "INPUT_PATH_UNUSABLE") -> Path:
    path = REL._caller_path(str(value), directory=directory, scratch=scratch)
    BI._require(path is not None, code)
    return path


def _out_file(value) -> Path:
    """A new absolute output file in an existing safe directory outside the repository; never overwritten."""
    path = Path(str(value))
    BI._require(path.is_absolute() and ".." not in path.parts, "OUTPUT_PATH_UNUSABLE")
    parent = REL._caller_path(str(path.parent), directory=True, scratch=None)
    BI._require(parent is not None and not REL._inside(parent, REPO_ROOT) and not REL._inside(REPO_ROOT, parent)
                and not os.path.lexists(path), "OUTPUT_PATH_UNUSABLE")
    return parent / path.name


def _snapshot(root: Path, scratch: Path) -> dict:
    return LRCLI._snapshot(root, scratch)


def _full(scratch: Path) -> dict:
    return LRCLI._full(scratch)


# ------------------------------------------------------------------ R001 frozen inputs and native cold verification


def _matrix() -> dict:
    raw = B4._read(MATRIX, MAX_JSON_BYTES, "CAPABILITY_MATRIX_UNREADABLE")
    BI._require(hashlib.sha256(raw).hexdigest() == MATRIX_SHA256, "CAPABILITY_MATRIX_CHANGED")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
    return {r["capability_id"]: r["capability_status_at_plan"] for r in rows}


def _layout(scratch: Path, packet: dict) -> None:
    inputs = scratch / "inputs"
    B4._entries(inputs, INPUT_TOP, {}, "INPUT_LAYOUT_INVALID")
    B4._entries(inputs / "b5a", LRCLI.SEALED_TOP, {}, "INPUT_LAYOUT_INVALID")
    B4._entries(inputs / "engineering", ENGINEERING_TOP, {}, "INPUT_LAYOUT_INVALID")
    B4._entries(inputs / "engineering" / "raw", {i["item_key"] + ".txt": False for i in packet["items"]}, {},
                "INPUT_LAYOUT_INVALID")


def _frozen(scratch: Path) -> dict:
    inputs = scratch / "inputs"
    selection_raw = B4._read(inputs / "selection.json", MAX_JSON_BYTES, "SELECTION_UNREADABLE")
    selection = _strict(selection_raw, "SELECTION_JSON_INVALID")
    BI.validate_selection(selection)
    BI._require(selection_raw == SG.canonical_bytes(selection), "SELECTION_JSON_INVALID")
    packet_raw = B4._read(inputs / "engineering" / "packet.json", MAX_JSON_BYTES, "PACKET_UNREADABLE")
    packet = _strict(packet_raw, "PACKET_JSON_INVALID")
    BI.validate_packet(packet)
    _layout(scratch, packet)
    witness = {**_snapshot(inputs / "b5a", scratch), **_snapshot(inputs / "engineering", scratch),
               "inputs/selection.json": hashlib.sha256(selection_raw).hexdigest(), "inputs/": DIR}
    raw = {}
    for item in packet["items"]:
        rel = "inputs/engineering/raw/" + item["item_key"] + ".txt"
        data = B4._read(scratch / rel, BI.MAX_RAW_BYTES, "EVIDENCE_UNREADABLE")
        digest = hashlib.sha256(data).hexdigest()
        BI._require(digest == item["raw_sha256"] == witness[rel] and len(data) == item["raw_bytes"],
                    "EVIDENCE_DIGEST_MISMATCH")
        raw[item["item_key"]] = data
    summary = {"selection": selection, "packet_sha256": witness["inputs/engineering/packet.json"],
               "release_head_sha": packet["release_head_sha"],
               "b5a_tree_sha256": LR.sha_json(LRCLI._files(LRCLI._sub(witness, inputs / "b5a", scratch))),
               "items": len(packet["items"])}
    return {"scratch": scratch, "selection": selection, "packet": packet, "raw": raw, "witness": witness,
            "summary": summary}


def _verified(frozen: dict) -> tuple[dict, dict, dict, dict]:
    """Unmodified native B5-A verify (it re-verifies B4, the forecast, methods and LEARN) and B4 verify on the frozen
    copies; every receipt then used is exactly the byte witnessed before the call."""
    scratch, witness, selection = frozen["scratch"], frozen["witness"], frozen["selection"]
    b5a, b4 = scratch / "inputs" / "b5a", scratch / "inputs" / "b5a" / "inputs" / "b4"
    checked = LRCLI.verify(b5a)
    BI._require(checked["status"] == "VERIFIED", "B5A_VERIFY_REFUSED")
    BI._require(checked["receipt_id"] == selection["b5a_receipt_id"], "B5A_RECEIPT_ID_MISMATCH")
    b5a_receipt = LRCLI._witnessed(witness, scratch, b5a / RECEIPT, "B5A_RECEIPT_UNREADABLE")
    BI._require(_id(b5a_receipt) == checked["receipt_id"], "B5A_RECEIPT_ID_MISMATCH")
    checked = B4.verify(b4)
    BI._require(checked["status"] == "VERIFIED", "B4_VERIFY_REFUSED")
    BI._require(checked["receipt_id"] == selection["b4_receipt_id"], "B4_RECEIPT_ID_MISMATCH")
    b4_receipt = LRCLI._witnessed(witness, scratch, b4 / RECEIPT, "B4_RECEIPT_UNREADABLE")
    plan_doc = LRCLI._witnessed(witness, scratch, b4 / "plan.json", "B4_PLAN_UNREADABLE")
    BI._require(_id(b4_receipt) == checked["receipt_id"], "B4_RECEIPT_ID_MISMATCH")
    a9 = _shape(BI.select_a9_handoff, b4_receipt, plan_doc, selection)
    a8 = _shape(BI.a8_return, b5a_receipt, a9)
    roles = _shape(BI.role_context, b4_receipt, selection["case_slot"])
    LRCLI._same(lambda: _inputs_now(frozen), witness, "EVIDENCE_CHANGED_AFTER_CAPTURE")
    return a9, a8, roles, b4_receipt


def _inputs_now(frozen: dict) -> dict:
    scratch = frozen["scratch"]
    _layout(scratch, frozen["packet"])
    inputs = scratch / "inputs"
    raw = B4._read(inputs / "selection.json", MAX_JSON_BYTES, "SELECTION_UNREADABLE")
    return {**_snapshot(inputs / "b5a", scratch), **_snapshot(inputs / "engineering", scratch),
            "inputs/selection.json": hashlib.sha256(raw).hexdigest(), "inputs/": DIR}


# ------------------------------------------------------------------ R002 native engineering derivatives


def _functions(text: str) -> list:
    """Function spans and closed string codes of one exact blob, from the syntax tree only (never executed)."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        raise BI.ImprovementStop("SOURCE_SNAPSHOT_UNPARSEABLE") from None
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            codes = sorted({c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and type(c.value) is str
                            and NR.CODE_RE.fullmatch(c.value)})[:BI.MAX_STOP_CODES * 8]
            out.append({"name": node.name, "start": node.lineno, "end": node.end_lineno, "codes": codes})
            BI._require(len(out) <= BI.MAX_FUNCTIONS, "SOURCE_SNAPSHOT_TOO_LARGE")
    return sorted(out, key=lambda f: (f["start"], f["name"]))


def _facts(item: dict, data: bytes) -> dict:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise BI.ImprovementStop("EVIDENCE_NOT_UTF8") from None
    BI._require(SG.SECRET_RE.search(text) is None, "SECRET_MATERIAL_REJECTED")
    BI._require(BI.INJECTION_RE.search(text) is None, "EVIDENCE_INJECTION_REJECTED")
    kind = item["kind"]
    if kind == "VALIDATION_LOG":  # the native WP32 summarizer, in-process on the captured text
        native = VOS.build_summary(BI.COMMAND_OF[kind], "focused-pytest", item["exit_code"], text, {}, 20, False,
                                   True, False)
        return _shape(BI.validation_facts, item, text, native)
    if kind == "SOURCE_SNAPSHOT":
        return BI.source_facts(_functions(text))
    native = _strict(data, "EVIDENCE_JSON_INVALID")
    BI._require(type(native) is dict, "EVIDENCE_JSON_INVALID")
    fn = {"DIFF_SCOPE": BI.diff_facts, "BLAST_RADIUS": BI.blast_facts, "STATUS_SNAPSHOT": BI.status_facts}[kind]
    return _shape(fn, item, native)


def _derive(frozen: dict, a9: dict, a8: dict, roles: dict) -> tuple[list, dict, dict, dict, dict]:
    items = [dict(item, facts=_facts(item, frozen["raw"][item["item_key"]])) for item in frozen["packet"]["items"]]
    release = frozen["packet"]["release_head_sha"]
    path_roles = {"A" + str(i + 1): None for i in range(9)}
    context = {"verified_wp_ids": [NR.WP_ID, LR.WP_ID], "a8_connected": a8["b4_receipt_id"] == a9["b4_receipt_id"],
               "roles": roles, "path_roles": path_roles}
    triaged = _shape(BI.triage, release, items, context)
    plan = BI.evaluation_plan([a9["slot"]], release)
    proposal = _shape(BI.build_proposal, release, a9, a8, triaged, plan["plan_id"])
    capability = BI.capability(_matrix())
    return items, triaged, plan, proposal, capability


def _intent(frozen: dict) -> dict:
    intent = {"schema_id": BI.INTENT_SCHEMA, "wp_id": BI.WP_ID, "version": BI.VERSION, "inputs": frozen["summary"],
              "planned": ["A9_SIX_LANE_TRIAGE_AND_SEAL"], "native_runs": 0, "max_attempts": 1,
              "automatic_retry": False}
    return {"intent_id": BI.ident("intent", intent), "intent": intent}


def _core(frozen, intent, a9, a8, roles, items, triaged, plan, proposal, capability, witness) -> dict:
    return _shape(lambda: BI.build_core(
        code_identity=code_identity(), inputs=frozen["summary"], intent_id=intent["intent_id"], a9=a9, a8=a8,
        roles=roles, items=items, triaged=triaged, proposal=proposal, plan=plan, capability_rows=capability,
        sealed_inventory=LRCLI._files(witness)))


def _quarantine(scratch: Path, intent_id: str, reason: str) -> None:
    try:
        B4._write_new(scratch / QUARANTINE, SG.canonical_bytes({"schema_id": BI.QUARANTINE_SCHEMA, "wp_id": BI.WP_ID,
                                                                "intent_id": intent_id, "reason": reason}))
    except OSError:
        pass


# ------------------------------------------------------------------ run / resume / verify


def run(b5a_scratch, engineering, expected_b5a, expected_b4, case_slot, scratch_dir) -> dict:
    scratch = B3._scratch(scratch_dir)
    return _guarded_call(_run, b5a_scratch, engineering, expected_b5a, expected_b4, case_slot, scratch)


def _run(b5a_scratch, engineering, expected_b5a, expected_b4, case_slot, scratch: Path, *, blocked) -> dict:
    selection = {"schema_id": BI.SELECTION_SCHEMA, "b5a_receipt_id": str(expected_b5a),
                 "b4_receipt_id": str(expected_b4), "case_slot": str(case_slot)}
    BI.validate_selection(selection)
    caller = {"b5a": _caller(b5a_scratch, directory=True, scratch=scratch),
              "engineering": _caller(engineering, directory=True, scratch=scratch)}
    BI._require(not REL._inside(caller["b5a"], caller["engineering"]) and not REL._inside(caller["engineering"],
                                                                                         caller["b5a"]),
                "INPUT_PATHS_OVERLAP")
    BI._require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")
    B4._entries(caller["b5a"], LRCLI.SEALED_TOP, {}, "B5A_SCRATCH_LAYOUT_INVALID")
    B4._entries(caller["engineering"], ENGINEERING_TOP, {}, "ENGINEERING_LAYOUT_INVALID")
    trees = {k: LRCLI._hash_tree(caller[k]) for k in caller}  # lstat caps first, then hashes
    BI._require(sum(t[1] for t in trees.values()) <= MAX_SCRATCH_BYTES, "SCRATCH_CAP_EXCEEDED")
    scratch.mkdir(parents=True, exist_ok=True)
    with _writer(scratch):
        inputs = scratch / "inputs"
        inputs.mkdir()
        for key in caller:
            LRCLI._copy(caller[key], inputs / key)
        B4._write_new(inputs / "selection.json", SG.canonical_bytes(selection))
        BI._require({k: LRCLI._hash_tree(inputs / k)[0] for k in caller} == {k: v[0] for k, v in trees.items()},
                    "INPUT_CHANGED_DURING_FREEZE")
        frozen = _frozen(scratch)
        a9, a8, roles, _ = _verified(frozen)
        BI._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
        intent = _intent(frozen)
        B4._write_new(scratch / INTENT, SG.canonical_bytes(intent))  # durable before any derivation is sealed
        try:
            items, triaged, plan, proposal, capability = _derive(frozen, a9, a8, roles)
            try:
                same = {k: LRCLI._hash_tree(caller[k])[0] for k in caller} == {k: v[0] for k, v in trees.items()}
            except CHANGED:
                same = False
            BI._require(same, "INPUT_CHANGED_DURING_RUN")
            witness = {**frozen["witness"], INTENT: hashlib.sha256(SG.canonical_bytes(intent)).hexdigest()}
            B4._entries(scratch, {"inputs": True, INTENT: False}, {LOCK: False}, "SCRATCH_LAYOUT_INVALID")
            LRCLI._same(lambda: _full(scratch), witness, "SCRATCH_CHANGED_BEFORE_SEAL")
            BI._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
            receipt = BI.finalize(_core(frozen, intent, a9, a8, roles, items, triaged, plan, proposal, capability,
                                        witness))
            data = _receipt_bytes(receipt)
            BI._require(len(data) <= MAX_RECEIPT_BYTES, "RECEIPT_TOO_LARGE")
            B4._write_new(scratch / RECEIPT, data)
        except BaseException as error:  # noqa: BLE001 - after the intent every failure is one durable quarantine
            reason = ("NETWORK_ATTEMPT_BLOCKED" if blocked() else _code(error) if isinstance(error, STOPS)
                      else "NATIVE_EXCEPTION" if isinstance(error, Exception) else NR.QUARANTINE_REASON)
            _quarantine(scratch, intent["intent_id"], reason)
            raise
    decision = proposal.get("candidate_decision")
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "proposal_id": BI.proposal_identity(proposal),
            "proposal_kind": "PROPOSAL" if decision else "NONPROPOSAL",
            "candidate_kind": decision["kind"] if decision else None, "network_attempts": 0}


def resume(scratch_dir) -> dict:
    """Never a second attempt: a sealed scratch is verified; an interrupted one is quarantined (or already is)."""
    scratch = B3._scratch(scratch_dir)
    BI._require(scratch.is_dir(), "SCRATCH_INVALID")
    if os.path.lexists(scratch / RECEIPT):
        checked = verify(scratch)
        return dict(checked, status="SEALED_VERIFIED") if checked["status"] == "VERIFIED" else checked
    BI._require(not os.path.lexists(scratch / LOCK), "WRITER_LOCK_PRESENT")
    if os.path.lexists(scratch / QUARANTINE):
        return {"status": "QUARANTINED", "reason_code": _quarantine_reason(scratch), "network_attempts": 0}
    intent = _json(scratch / INTENT, MAX_JSON_BYTES, "NOTHING_IN_FLIGHT")
    BI._require(type(intent) is dict and BI.ID_RE["intent"].fullmatch(str(intent.get("intent_id"))) is not None,
                "INTENT_INVALID")
    with _writer(scratch):
        _quarantine(scratch, intent["intent_id"], NR.QUARANTINE_REASON)
    return {"status": "QUARANTINED", "reason_code": NR.QUARANTINE_REASON, "network_attempts": 0}


def _quarantine_reason(scratch: Path) -> str:
    record = _json(scratch / QUARANTINE, MAX_JSON_BYTES, "QUARANTINE_INVALID")
    BI._require(type(record) is dict and set(record) == {"schema_id", "wp_id", "intent_id", "reason"}
                and record["schema_id"] == BI.QUARANTINE_SCHEMA and type(record["reason"]) is str
                and NR.CODE_RE.fullmatch(record["reason"]) is not None, "QUARANTINE_INVALID")
    return record["reason"]


def verify(scratch_dir) -> dict:
    """Cold and read-only: native verifiers again, every fact and the triage recomputed from the frozen bytes, the
    whole core compared as exact canonical bytes; the sealed tree unchanged before and after."""
    scratch = B3._scratch(scratch_dir)
    BI._require(scratch.is_dir(), "SCRATCH_INVALID")
    BI._require(not os.path.lexists(scratch / LOCK), "ACTIVE_WRITER_PRESENT")
    return _guarded_call(_verify, scratch)


def _verify(scratch: Path, *, blocked) -> dict:
    failures = []
    B4._entries(scratch, SEALED_TOP, {}, "SCRATCH_LAYOUT_INVALID")
    raw = B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "RECEIPT_UNREADABLE")
    receipt = SGCLI._strict_json(raw, "RECEIPT_UNREADABLE")
    before = _full(scratch)
    try:
        frozen = _frozen(scratch)
        intent = _intent(frozen)
        BI._require(B4._read(scratch / INTENT, MAX_JSON_BYTES, "INTENT_INVALID") == SG.canonical_bytes(intent),
                    "INTENT_MISMATCH")
        a9, a8, roles, _ = _verified(frozen)
        items, triaged, plan, proposal, capability = _derive(frozen, a9, a8, roles)
        witness = {**frozen["witness"], INTENT: hashlib.sha256(SG.canonical_bytes(intent)).hexdigest()}
        BI._require(witness == before, "SEALED_INVENTORY_MISMATCH")
        core = _core(frozen, intent, a9, a8, roles, items, triaged, plan, proposal, capability, witness)
        if not isinstance(receipt, dict) or set(receipt) != {"schema_id", "receipt_id", "core"}:
            failures.append("RECEIPT_SHAPE_INVALID")
        elif receipt["schema_id"] != BI.RECEIPT_SCHEMA:
            failures.append("RECEIPT_SCHEMA_INVALID")
        else:
            if SG.canonical_bytes(receipt["core"]) != SG.canonical_bytes(core):
                failures.append("CORE_MISMATCH")
            if receipt["receipt_id"] != BI.finalize(core)["receipt_id"]:
                failures.append("RECEIPT_ID_MISMATCH")
            if raw != _receipt_bytes(receipt):
                failures.append("RECEIPT_BYTES_NONCANONICAL")
    except STOPS as stop:
        failures.append("RECOMPUTE_REFUSED:" + _code(stop))
    except CHANGED[len(STOPS):]:
        failures.append("RECEIPT_FIELDS_INVALID")
    try:
        B4._entries(scratch, SEALED_TOP, {}, "SCRATCH_LAYOUT_INVALID")  # no lock or other member appeared meanwhile
        same = _full(scratch) == before and B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "X") == raw
    except CHANGED:
        same = False
    if not same:
        failures.append("SCRATCH_CHANGED_DURING_VERIFY")
    return {"status": "VERIFIED" if not failures else "TAMPER_DETECTED", "failures": failures,
            "receipt_id": receipt.get("receipt_id") if isinstance(receipt, dict) and not failures else None,
            "network_attempts": 0}


def _captured(scratch: Path, code: str) -> dict:
    """The consumption witness of one sealed scratch, taken before its native verifier runs: the native full file and
    directory snapshot plus the root receipt bytes and lock absence the seal inventory leaves out."""
    BI._require(scratch.is_dir(), "SCRATCH_INVALID")
    raw = B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, code)
    BI._require(not os.path.lexists(scratch / LOCK), "ACTIVE_WRITER_PRESENT")
    witness = {**_full(scratch), RECEIPT: hashlib.sha256(raw).hexdigest(), LOCK: "ABSENT"}
    return {"scratch": scratch, "raw": raw, "witness": witness, "code": code}


def _unchanged(cap: dict) -> None:
    LRCLI._same(lambda: _captured(cap["scratch"], cap["code"])["witness"], cap["witness"],
                "EVIDENCE_CHANGED_AFTER_CAPTURE")


def _consumed(raw: bytes, finalize, checked_id, expected, code: str) -> dict:
    """Exactly the captured bytes: the id the native verifier returned and the caller expected, recomputed from this
    very core, in the native canonical byte form. A receipt that only claims the id never gets here."""
    receipt = SGCLI._strict_json(raw, code + "_UNREADABLE")
    BI._require(type(receipt) is dict and type(receipt.get("core")) is dict, code + "_ID_MISMATCH")
    want = finalize(receipt["core"])
    BI._require(raw == _receipt_bytes(want) and want["receipt_id"] == checked_id == expected, code + "_ID_MISMATCH")
    return receipt


def _verified_a9(a9_scratch, expected: str) -> dict:
    """A cold-verified A9 receipt and its nested B5-A receipt, each the bytes witnessed before the native verify."""
    cap = _captured(B3._scratch(a9_scratch), "A9_RECEIPT_UNREADABLE")
    b5a_raw = B4._read(cap["scratch"] / "inputs" / "b5a" / RECEIPT, MAX_RECEIPT_BYTES, "B5A_RECEIPT_UNREADABLE")
    BI._require(cap["witness"].get("inputs/b5a/" + RECEIPT) == hashlib.sha256(b5a_raw).hexdigest(),
                "EVIDENCE_CHANGED_AFTER_CAPTURE")
    checked = verify(cap["scratch"])
    BI._require(checked["status"] == "VERIFIED", "A9_VERIFY_REFUSED")
    _unchanged(cap)
    receipt = _consumed(cap["raw"], BI.finalize, checked["receipt_id"], expected, "A9_RECEIPT")
    b5a_id = receipt["core"]["a8_return"]["b5a_receipt_id"]
    return {"receipt": receipt, "b5a": _consumed(b5a_raw, LR.finalize, b5a_id, b5a_id, "B5A_RECEIPT"), "cap": cap}


def _verified_b4(b4_scratch, expected: str) -> tuple[dict, dict]:
    cap = _captured(B3._scratch(b4_scratch), "B4_RECEIPT_UNREADABLE")
    checked = B4.verify(cap["scratch"])
    BI._require(checked["status"] == "VERIFIED", "B4_VERIFY_REFUSED")
    _unchanged(cap)
    return _consumed(cap["raw"], NR.finalize, checked["receipt_id"], expected, "B4_RECEIPT"), cap


# ------------------------------------------------------------------ R004 intake


def intake(a9_scratch, expected_receipt, expected_proposal, out) -> dict:
    target = _out_file(out)

    def build(blocked):
        got = _verified_a9(a9_scratch, str(expected_receipt))
        BI._require(not REL._inside(target, got["cap"]["scratch"]), "OUTPUT_PATH_UNUSABLE")
        proposal = got["receipt"]["core"]["proposal"]
        BI._require(_shape(BI.proposal_identity, proposal) == str(expected_proposal), "PROPOSAL_ID_MISMATCH")
        record = BI.build_intake(got["receipt"]["receipt_id"], proposal)
        BI._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
        _unchanged(got["cap"])  # final checkpoint, directly before the write-once record
        return record
    record = _guarded_call(build)
    B4._write_new(target, SG.canonical_bytes(record))
    return {"status": "INTAKE_RECORDED", "intake_id": record["intake_id"], "review_status": record["status"],
            "authorizes": "NOTHING", "network_attempts": 0}


def _intake_record(path, expected, a9_receipt: dict) -> dict:
    raw = B4._read(_caller(path, directory=False, scratch=None), MAX_JSON_BYTES, "INTAKE_UNREADABLE")
    record = _strict(raw, "INTAKE_JSON_INVALID")
    want = BI.build_intake(a9_receipt["receipt_id"], a9_receipt["core"]["proposal"])
    BI._require(raw == SG.canonical_bytes(want) and record == want and want["intake_id"] == str(expected),
                "INTAKE_MISMATCH")
    return want


# ------------------------------------------------------------------ R009 inspect / recover


def _classify(target: Path, kind: str) -> dict:
    """Read-only classification. A lock is never evidence of death or of life: it always refuses continuation."""
    if os.path.lexists(target / LOCK):
        return {"classification": "WRITER_MAY_BE_ACTIVE", "detail": {"basis": "LOCK_PRESENT_WRITER_UNWITNESSED"}}
    receipt = os.path.lexists(target / RECEIPT)
    if kind == "B4":
        if receipt:
            checked = B4.verify(target)
            return {"classification": "SEALED_VERIFIED" if checked["status"] == "VERIFIED" else "SEALED_TAMPERED",
                    "detail": {"basis": "NATIVE_B4_VERIFY", "receipt_id": checked.get("receipt_id")}}
        try:
            B4._layout(target, sealed=False, lock=False)
            plan_doc, events, _ = B4._load(target)
        except STOPS as stop:
            code = _code(stop)
            return {"classification": "TORN_UNCERTAIN" if code in BI.TORN_CODES else "LAYOUT_UNKNOWN",
                    "detail": {"basis": "NATIVE_B4_LOAD_REFUSED", "reason": code}}
        return {"classification": "UNLOCKED_INCOMPLETE",
                "detail": {"basis": "NATIVE_B4_REPLAY_OK", "campaign_id": plan_doc["plan"]["campaign_id"],
                           "events": len(events)}}
    native = LRCLI if kind == "B5A" else sys.modules[__name__]
    if receipt:
        checked = native.verify(target)
        return {"classification": "SEALED_VERIFIED" if checked["status"] == "VERIFIED" else "SEALED_TAMPERED",
                "detail": {"basis": "NATIVE_" + kind + "_VERIFY", "receipt_id": checked.get("receipt_id")}}
    if os.path.lexists(target / QUARANTINE):
        return {"classification": "QUARANTINED", "detail": {"basis": "DURABLE_QUARANTINE_RECORD"}}
    if os.path.lexists(target / INTENT):
        return {"classification": "UNLOCKED_INTERRUPTED", "detail": {"basis": "DURABLE_INTENT_WITHOUT_RECEIPT"}}
    return {"classification": "LAYOUT_UNKNOWN", "detail": {"basis": "NO_INTENT_OR_RECEIPT"}}


def _inventory(target: Path) -> dict:
    """Every file's hash and every directory (an empty one included) of the bounded target."""
    files = {rel: LRCLI.B2._sha(path) for rel, path in sorted(B3._walk(target).items())}
    return {**files, **LRCLI._dirs(target, target)}


def _inspection(target: Path, kind: str, *, blocked=None) -> dict:
    BI._require(kind in BI.INSPECTION_KINDS, "INSPECTION_KIND_INVALID")
    inventory = _inventory(target)
    found = _classify(target, kind)
    LRCLI._same(lambda: _inventory(target), inventory, "TARGET_CHANGED_DURING_INSPECTION")
    return BI.inspection_record(kind, found["classification"], LR.sha_json(inventory), len(LRCLI._files(inventory)),
                                LOCK in inventory, found["detail"])


def _stored_inspection(path, expected) -> dict:
    """One stored record: the exact canonical bytes, full closed schema and independently expected id."""
    raw = B4._read(_caller(path, directory=False, scratch=None), MAX_JSON_BYTES, "INSPECTION_UNREADABLE")
    record = BI.check_inspection(_strict(raw, "INSPECTION_JSON_INVALID"), str(expected))
    BI._require(raw == SG.canonical_bytes(record), "INSPECTION_MISMATCH")
    return record


def inspect(target, kind, out) -> dict:
    out_path = _out_file(out)
    target_dir = _caller(target, directory=True, scratch=None)
    BI._require(not REL._inside(out_path.parent, target_dir), "OUTPUT_PATH_UNUSABLE")
    record = _guarded_call(_inspection, target_dir, str(kind))
    B4._write_new(out_path, SG.canonical_bytes(record))
    return {"status": "INSPECTION_RECORDED", "inspection_id": record["inspection_id"],
            "classification": record["classification"], "allowed_next": record["allowed_next"], "network_attempts": 0}


def _planned(raw: bytes, root: Path, extra: dict | None = None) -> tuple[dict, dict, dict]:
    """The unmodified native parse, layout, inventory, bound and plan of one manifest and evidence tree (read-only)."""
    manifest = B4.parse_manifest(raw)
    B4._cases_layout(root, manifest, extra)
    summary, hashes = B4._inventory(root, manifest)
    return manifest, NR.build_plan(manifest, B4._bound(summary, raw)), hashes


def _prior_plan(target: Path) -> tuple[dict, dict]:
    """The prior campaign's plan, only when it is exactly the plan its own frozen inputs rebuild."""
    raw = B4._read(target / "inputs" / "manifest.json", B4.MAX_MANIFEST_BYTES, "MANIFEST_UNREADABLE")
    manifest, plan_doc, _ = _planned(raw, target / "inputs", {"manifest.json": False})
    BI._require(B4._read(target / "plan.json", B4.MAX_PLAN_BYTES, "PLAN_UNREADABLE") == SG.canonical_bytes(plan_doc),
                "NEXT_CYCLE_PRIOR_PLAN_INVALID")
    return manifest, plan_doc


def _path_sha(path: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(path)).encode("utf-8")).hexdigest()


def _tree(root: Path) -> dict:
    return {**LRCLI._hash_tree(root)[0], **LRCLI._dirs(root, root)}


def next_cycle(target: Path, record: dict, raw: bytes, evidence: Path, destination: Path) -> tuple[dict, dict]:
    """The exact binding a next-cycle authorization must carry and the exact native plan it permits (no effect). The
    next cycle is proven distinct from the valid prior plan here, before anything native runs."""
    prior_manifest, prior = _prior_plan(target)
    manifest, plan_doc, hashes = _planned(raw, evidence)
    BI._require(manifest != prior_manifest, "NEXT_CYCLE_NOT_DISTINCT")  # a reformatted manifest is the same effect
    BI.disjoint_cycle(prior, plan_doc)
    return BI.next_cycle_binding(record, prior, plan_doc, {
        "manifest_sha256": hashlib.sha256(raw).hexdigest(), "evidence_sha256": LR.sha_json(hashes),
        "evidence_layout_sha256": LR.sha_json(_tree(evidence)), "target_path_sha256": _path_sha(target),
        "destination_path_sha256": _path_sha(destination)}), plan_doc


def _claim_path(target: Path) -> Path:
    """Beside the prior target, so every destination and every grant for that target meets the same claim; never inside
    another native scratch, whose sealed layout it would change."""
    BI._require(not any(os.path.lexists(p / n) for p in target.parents for n in (INTENT, RECEIPT, "plan.json")),
                "TARGET_NESTED_IN_NATIVE_SCRATCH")
    return target.parent / (target.name + CLAIM_SUFFIX)


def recover(target, kind, inspection, expected_inspection, manifest=None, evidence=None, authorization=None,
            expected_authorization=None, next_scratch=None) -> dict:
    target_dir = _caller(target, directory=True, scratch=None)
    record = _stored_inspection(inspection, expected_inspection)
    BI._require(record["kind"] == str(kind), "INSPECTION_MISMATCH")

    def still_inspected() -> None:  # the exact state the operator inspected, no writer included
        BI._require(_guarded_call(_inspection, target_dir, str(kind)) == record, "TARGET_CHANGED_SINCE_INSPECTION")
    still_inspected()
    action = record["allowed_next"]
    if action == "NATIVE_RESUME":
        native = {"B4": B4, "B5A": LRCLI}.get(record["kind"], sys.modules[__name__])
        got = _guarded_call(lambda blocked: native.resume(target_dir))
        checked = _guarded_call(lambda blocked: native.verify(target_dir)) \
            if got["status"] in ("RESUMED_COMPLETE", "SEALED_VERIFIED") else None
        BI._require(got["status"] in ("RESUMED_COMPLETE", "SEALED_VERIFIED", "QUARANTINED"), "NATIVE_RESUME_REFUSED")
        BI._require(checked is None or checked["status"] == "VERIFIED", "NATIVE_VERIFY_REFUSED")
        return {"status": "RECOVERED", "action": "NATIVE_RESUME", "native_status": got["status"],
                "receipt_id": checked["receipt_id"] if checked else None, "network_attempts": 0}
    BI._require(action == "DISTINCT_NEXT_CYCLE_ONLY", "RECOVERY_NOT_PERMITTED")
    BI._require(record["kind"] == "B4", "NEXT_CYCLE_B4_ONLY")
    BI._require(None not in (manifest, evidence, authorization, expected_authorization, next_scratch),
                "NEXT_PLAN_AUTHORITY_MISSING")
    return _next_cycle(target_dir, record, manifest, evidence, authorization, expected_authorization, next_scratch,
                       still_inspected)


def _next_cycle(target: Path, record: dict, manifest, evidence, authorization, expected_authorization, next_scratch,
                still_inspected) -> dict:
    """Bind, then claim, then run: the one authorized native B4 cycle consumes a private frozen copy of exactly the
    authorized bytes, after a durable exclusive claim that no later call removes, steals or retries. The claim guards
    this trusted local directory against reuse, concurrency and ambiguous interruption; it is not global replay
    resistance and not author authentication."""
    destination = B3._scratch(next_scratch)
    manifest_path = _caller(manifest, directory=False, scratch=destination)
    evidence_dir = _caller(evidence, directory=True, scratch=destination)
    BI._require(not REL._inside(manifest_path, evidence_dir) and not REL._inside(destination, target)
                and not REL._inside(target, destination), "INPUT_PATHS_OVERLAP")
    auth = _strict(B4._read(_caller(authorization, directory=False, scratch=None), MAX_JSON_BYTES,
                            "AUTHORIZATION_UNREADABLE"), "AUTHORIZATION_JSON_INVALID")
    claim = _claim_path(target)
    BI._require(not os.path.lexists(claim), "NEXT_CYCLE_ALREADY_CLAIMED")
    BI._require(not os.path.lexists(destination), "NEXT_SCRATCH_NOT_NEW")
    with tempfile.TemporaryDirectory(prefix="a9-next-cycle-") as private:
        frozen = Path(private).resolve() / "evidence"
        frozen_manifest = frozen.parent / "manifest.json"
        raw = B4._read(manifest_path, B4.MAX_MANIFEST_BYTES, "MANIFEST_UNREADABLE")
        tree = _tree(evidence_dir)
        B4._write_new(frozen_manifest, raw)
        LRCLI._copy(evidence_dir, frozen)
        binding, plan_doc = next_cycle(target, record, raw, frozen, destination)
        granted = BI.check_authorization(auth, expected_authorization, binding)

        def handoff() -> None:  # caller and frozen bytes and layout are still exactly the authorized ones
            for path, root in ((manifest_path, evidence_dir), (frozen_manifest, frozen)):
                LRCLI._same(lambda: (B4._read(path, B4.MAX_MANIFEST_BYTES, "MANIFEST_UNREADABLE"), _tree(root)),  # noqa: B023
                            (raw, tree), "NEXT_CYCLE_INPUT_CHANGED")
        handoff()
        still_inspected()  # at the point of use: prior state unchanged and no uncertain writer
        try:
            B4._write_new(claim, SG.canonical_bytes(dict(binding, schema_id=BI.CLAIM_SCHEMA, wp_id=BI.WP_ID,
                                                         authorization_id=granted["authorization_id"],
                                                         rule="CLAIMED_BEFORE_NATIVE_EFFECT_NEVER_RETRIED")))
        except FileExistsError:
            raise BI.ImprovementStop("NEXT_CYCLE_ALREADY_CLAIMED") from None
        BI._require(not os.path.lexists(destination), "NEXT_SCRATCH_NOT_NEW")
        handoff()
        still_inspected()  # again after the claim and the last input comparison: nothing native has run yet
        BI._require(not os.path.lexists(destination), "NEXT_SCRATCH_NOT_NEW")
        got = _guarded_call(lambda blocked: B4.run(frozen_manifest, frozen, destination))
        BI._require(got["status"] == "RUN_COMPLETE", "NEXT_CYCLE_INCOMPLETE")
        handoff()
    receipt, _ = _guarded_call(lambda blocked: _verified_b4(destination, got["receipt_id"]))
    _, sealed_plan = _prior_plan(destination)
    BI._require(SG.canonical_bytes(sealed_plan) == SG.canonical_bytes(plan_doc)
                and receipt["core"]["plan_id"] == binding["next_plan_id"]
                and receipt["core"]["campaign_id"] == binding["next_campaign_id"], "NEXT_CYCLE_PLAN_MISMATCH")
    still_inspected()
    _, prior = _prior_plan(target)
    return {"status": "RECOVERED", "action": "DISTINCT_NEXT_CYCLE", "authorization_id": granted["authorization_id"],
            "receipt_id": receipt["receipt_id"], "distinct": BI.disjoint_cycle(prior, sealed_plan),
            "network_attempts": 0}


# ------------------------------------------------------------------ R007 export


def export(b4_scratches, expected_b4, a9_scratch, expected_a9, intake_path, expected_intake, inspections,
           expected_inspections, targets, release_head, out, improvement=None, expected_improvement=None, paper=None,
           state_root=None, economic_review=None, expected_economic_review=None) -> dict:
    target = _out_file(out)
    BI._require(type(release_head) is str and BI.SHA1_RE.fullmatch(release_head) is not None, "RELEASE_HEAD_INVALID")
    BI._require(len(b4_scratches) == len(expected_b4) and (a9_scratch is None) == (expected_a9 is None)
                and len(inspections) == len(expected_inspections) == len(targets) <= BI.MAX_INSPECTIONS
                and 1 <= len(b4_scratches) <= BI.MAX_B4 and (improvement is None) == (expected_improvement is None)
                and (improvement is not None or paper is state_root is None)
                and (economic_review is None) == (expected_economic_review is None), "EXPORT_EXPECTATION_MISSING")

    def build(blocked):
        b4s = [_verified_b4(scratch, str(expected)) for scratch, expected in zip(b4_scratches, expected_b4)]
        caps = [cap for _, cap in b4s]
        receipts = [receipt for receipt, _ in b4s]
        a9 = _verified_a9(a9_scratch, str(expected_a9)) if a9_scratch is not None else None
        if a9 is not None:
            caps.append(a9["cap"])
            nested = a9["cap"]["witness"].get("inputs/b5a/inputs/b4/" + RECEIPT)
            BI._require((a9["receipt"]["core"]["a9_handoff"]["b4_receipt_id"], nested)
                        in {(r["receipt_id"], cap["witness"][RECEIPT]) for r, cap in b4s}, "A9_B4_NOT_EXPORTED")
            BI._require(a9["receipt"]["core"]["evidence"] and release_head == a9["receipt"]["core"]["proposal"][
                "release_head_sha"], "RELEASE_HEAD_MISMATCH")
        record = None
        if intake_path is not None:
            BI._require(a9 is not None and expected_intake is not None, "INTAKE_WITHOUT_A9")
            record = _intake_record(intake_path, expected_intake, a9["receipt"])
        records = []
        for path, expected, root in zip(inspections, expected_inspections, targets):
            item = _stored_inspection(path, expected)
            where = _caller(root, directory=True, scratch=None)
            BI._require(_inspection(where, item["kind"]) == item, "TARGET_CHANGED_SINCE_INSPECTION")
            records.append((item, where))
        as_of = sorted({t["projection"]["as_of"] for r in receipts for c in r["core"]["cases"] for t in c["tasks"]
                        if isinstance(t["projection"], dict) and type(t["projection"].get("as_of")) is str})
        operations = None if improvement is None else _operations(improvement, str(expected_improvement), paper, state_root)
        review = None if economic_review is None else _economic_review(economic_review, str(expected_economic_review))
        projection = _shape(BI.build_projection, operations=operations, economic_review=review, release_head=release_head, b4_receipts=receipts,
                            b5a=a9["b5a"] if a9 else None, a9_receipt=a9["receipt"] if a9 else None, intake=record,
                            inspections=[i for i, _ in records], evidence_as_of=as_of[-1] if as_of else None)
        BI._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
        BI._require(not any(REL._inside(target, root) for root in [c["scratch"] for c in caps] + [w for _, w in records]),
                    "OUTPUT_PATH_UNUSABLE")
        for cap in caps:  # final checkpoint, directly before the write-once projection
            _unchanged(cap)
        for item, where in records:
            LRCLI._same(lambda: LR.sha_json(_inventory(where)), item["target_inventory_sha256"],  # noqa: B023
                        "TARGET_CHANGED_SINCE_INSPECTION")
        return projection
    projection = _guarded_call(build)
    data = SG.canonical_bytes(projection)
    try:
        AGENT_OPS.validate_projection(data)  # the cockpit's own closed schema is the single source of truth
    except AGENT_OPS.AgentOpsUnavailable:
        raise BI.ImprovementStop("PROJECTION_SCHEMA_REFUSED") from None
    B4._write_new(target, data)
    return {"status": "EXPORTED", "projection_id": projection["projection_id"],
            "projection_sha256": hashlib.sha256(data).hexdigest(), "network_attempts": 0}


def _economic_review(path, expected: str) -> dict:
    """The research cycle's own review file, named by its exact digest; an edited or foreign one refuses."""
    raw = B4._read(_caller(path, directory=False, scratch=None), MAX_JSON_BYTES, "ECONOMIC_REVIEW_UNREADABLE")
    BI._require(hashlib.sha256(raw).hexdigest() == expected, "ECONOMIC_REVIEW_DIGEST_MISMATCH")
    review = _strict(raw, "ECONOMIC_REVIEW_UNREADABLE")
    try:
        _shape(BI.ER.section, review)
    except BI.ER.CycleStop as stop:
        raise BI.ImprovementStop(str(stop)) from None
    return review


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01 C9: the real lane


def _real_core(scratch: Path) -> dict:
    inputs = scratch / "inputs"
    reviewed = (inputs / "finding").exists()
    B4._entries(inputs, {"learning": True, "engineering": True, **({"finding": True, "finding_registry.sqlite3": False} if reviewed else {})},
                {}, "INPUT_LAYOUT_INVALID")
    before = LRCLI._hash_tree(inputs)[0]
    checked = LRCLI.verify_real(inputs / "learning")
    learning = _shape(BI.learning_return, {"receipt_id": checked["receipt_id"], "core": checked["core"]})
    packet = _json(inputs / "engineering" / "packet.json", MAX_JSON_BYTES, "PACKET_UNREADABLE")
    BI.validate_packet(packet)
    B4._entries(inputs / "engineering", ENGINEERING_TOP, {}, "INPUT_LAYOUT_INVALID")
    B4._entries(inputs / "engineering" / "raw", {i["item_key"] + ".txt": False for i in packet["items"]}, {}, "INPUT_LAYOUT_INVALID")
    release, items = packet["release_head_sha"], []
    for item in packet["items"]:
        data = B4._read(inputs / "engineering" / "raw" / (item["item_key"] + ".txt"), BI.MAX_RAW_BYTES, "EVIDENCE_UNREADABLE")
        BI._require((hashlib.sha256(data).hexdigest(), len(data)) == (item["raw_sha256"], item["raw_bytes"]), "EVIDENCE_DIGEST_MISMATCH")
        items.append(dict(item, facts=_facts(item, data), at_release=item["head_sha"] == release))
    unseen = {"api_calls": None, "latency": "UNKNOWN_NOT_OBSERVED"}
    context = {"verified_wp_ids": [PS.WP_ID], "a8_connected": True, "roles": dict.fromkeys(NR.ROLES, unseen),
               "path_roles": dict.fromkeys(NR.ROLES)}
    triaged = _shape(BI.triage, release, items, context)
    batch = None
    if reviewed:
        from tools.alpha import run_hermes_provider_specialists as W14B
        batch = W14B.read_batch(inputs / "finding", inputs / "finding_registry.sqlite3", "role-output-p5-v1", learning["evidence_origin"])
        facts = W14B.native_items(BI.improvement_facts(items, learning))
        BI._require(facts and all(v == facts for v in batch["case"]["supplied"].values()), "FINDING_FACTS_MISMATCH")
    plan = BI.evaluation_plan(["release-under-diagnosis"], release)
    proposal = _shape(BI.build_real_proposal, release, learning, triaged, plan["plan_id"], batch and batch["roles"])
    LRCLI._same(lambda: LRCLI._hash_tree(inputs)[0], before, "EVIDENCE_CHANGED_AFTER_CAPTURE")
    return BI.build_real(code_identity=code_identity(), learning=learning, items=items, triaged=triaged, plan=plan, proposal=proposal,
                         inputs=before, role_receipt_id=batch and batch["receipt_id"])


def run_real(learning, expected_learning, engineering, scratch_dir, finding=None, finding_registry=None) -> dict:
    scratch = B3._scratch(scratch_dir)
    BI._require(not (scratch.exists() and any(scratch.iterdir())), "SCRATCH_NOT_EMPTY")
    BI._require((finding is None) == (finding_registry is None), "INPUT_PATH_UNUSABLE")
    given = [(learning, True, "learning"), (engineering, True, "engineering"), (finding, True, "finding"),
             (finding_registry, False, "finding_registry.sqlite3")]

    def build(blocked):
        paths = [(_caller(p, directory=d, scratch=scratch), d, name) for p, d, name in given if p is not None]
        (scratch / "inputs").mkdir(parents=True)
        for path, directory, name in paths:
            if directory:
                B3._walk(path)
                LRCLI._copy(path, scratch / "inputs" / name)
            else:
                (scratch / "inputs" / name).write_bytes(path.read_bytes())
        receipt = BI.finalize_real(_real_core(scratch))
        BI._require(receipt["core"]["learning"]["learning_receipt_id"] == str(expected_learning), "LEARNING_RECEIPT_ID_MISMATCH")
        BI._require(not blocked(), "NETWORK_ATTEMPT_BLOCKED")
        return receipt
    receipt = _guarded_call(build)
    OPS._seal(scratch / RECEIPT, receipt)
    proposal = receipt["core"]["proposal"]
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "proposal_id": proposal["proposal_id"],
            "outcome": proposal["outcome"], "blockers": proposal["blockers"], "evidence_origin": proposal["evidence_origin"],
            "network_attempts": 0}


def verify_real(scratch_dir) -> dict:
    scratch = B3._scratch(scratch_dir)
    B4._entries(scratch, {"inputs": True, RECEIPT: False}, {}, "SCRATCH_LAYOUT_INVALID")
    raw = B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "RECEIPT_INVALID")
    receipt = _guarded_call(lambda blocked: BI.finalize_real(_real_core(scratch)))
    BI._require(raw == SG.canonical_bytes(receipt), "RECEIPT_CORE_MISMATCH")
    return {"status": "VERIFIED", "receipt_id": receipt["receipt_id"], "core": receipt["core"], "network_attempts": 0}


def intake_real(a9_scratch, expected_receipt, expected_proposal, out) -> dict:
    """The one intake record of one verified proposal: written once, pending, and nothing more."""
    target, checked = _out_file(out), verify_real(a9_scratch)
    BI._require(checked["receipt_id"] == str(expected_receipt), "A9_RECEIPT_ID_MISMATCH")
    proposal = checked["core"]["proposal"]
    BI._require(BI.proposal_identity(proposal) == str(expected_proposal), "PROPOSAL_ID_MISMATCH")
    BI._require(not REL._inside(target, B3._scratch(a9_scratch)), "OUTPUT_PATH_UNUSABLE")
    record = BI.build_intake(checked["receipt_id"], proposal)
    B4._write_new(target, SG.canonical_bytes(record))
    return {"status": "INTAKE_RECORDED", "intake_id": record["intake_id"], "review_status": record["status"],
            "authorizes": "NOTHING", "network_attempts": 0}


def _operations(improvement, expected: str, paper, state_root) -> dict:
    """Receipt ids and their own recorded times; a time or a switch that was not observed is reported as unknown."""
    checked = verify_real(improvement)
    BI._require(checked["receipt_id"] == expected, "A9_RECEIPT_ID_MISMATCH")
    core, studies = checked["core"], B3._scratch(improvement) / "inputs" / "learning" / "inputs"
    origin, paper_core = core["evidence_origin"], None
    receipts = [{"kind": "IMPROVEMENT", "receipt_id": checked["receipt_id"], "recorded_at": None},
                {"kind": "LEARNING", "receipt_id": core["learning"]["learning_receipt_id"], "recorded_at": None}]
    state, entries = OPS._load_study(studies / "study")
    receipts.append({"kind": "STUDY", "receipt_id": "study:sha256:" + PS.digest(entries[-1]), "recorded_at": state["result"]["at"][:19] + "Z"})
    if paper is not None:
        found = OPS.verify(_caller(paper, directory=True, scratch=None))
        BI._require(found["kind"] == "cycle", "PAPER_RECEIPT_INVALID")
        paper_core = _json(Path(str(paper)) / RECEIPT, MAX_RECEIPT_BYTES, "PAPER_RECEIPT_INVALID")["core"]
        BI._require(paper_core["evidence_origin"] == origin, "EVIDENCE_ORIGIN_MIXED")
        receipts.append({"kind": "PAPER", "receipt_id": found["receipt_id"], "recorded_at": None})
    kill = "UNKNOWN"
    if state_root is not None:
        kill = "ENGAGED" if os.path.lexists(_caller(state_root, directory=True, scratch=None) / "PILOT_KILL") else "CLEAR"
    return _shape(BI.operations_section, generated_at=OPS._now()[:19] + "Z", receipts=receipts, improvement=core, paper=paper_core, kill_state=kill)


# ------------------------------------------------------------------ CLI


def run_safe(args) -> dict:
    """Closed result for every outcome; never echoes input text, paths, ids or tracebacks."""
    try:
        c = args.command
        if c == "run":
            return run(args.b5a_scratch, args.engineering, args.expected_b5a_receipt, args.expected_b4_receipt,
                       args.case_slot, args.scratch_dir)
        if c == "resume":
            return resume(args.scratch_dir)
        if c == "verify":
            return verify(args.scratch_dir)
        if c == "intake":
            return intake(args.a9_scratch, args.expected_receipt, args.expected_proposal, args.out)
        if c == "inspect":
            return inspect(args.target, args.kind, args.out)
        if c == "recover":
            return recover(args.target, args.kind, args.inspection, args.expected_inspection, args.manifest,
                           args.evidence, args.authorization, args.expected_authorization, args.next_scratch)
        if c == "run-real":
            return run_real(args.learning, args.expected_learning, args.engineering, args.scratch_dir, args.finding, args.finding_registry)
        if c == "verify-real":
            return {k: v for k, v in verify_real(args.scratch_dir).items() if k != "core"}
        if c == "intake-real":
            return intake_real(args.a9_scratch, args.expected_receipt, args.expected_proposal, args.out)
        extra = {k: getattr(args, k, None) for k in ("improvement", "expected_improvement", "paper", "state_root", "economic_review",
                                                        "expected_economic_review")}
        return export(args.b4_scratch, args.expected_b4_receipt, args.a9_scratch, args.expected_a9_receipt,
                      args.intake, args.expected_intake, args.inspection, args.expected_inspection,
                      args.inspection_target, args.release_head, args.out, **extra)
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
    for flag in ("--b5a-scratch", "--engineering", "--scratch-dir"):
        first.add_argument(flag, required=True, type=Path)
    for flag in ("--expected-b5a-receipt", "--expected-b4-receipt", "--case-slot"):
        first.add_argument(flag, required=True)
    for name in ("resume", "verify", "verify-real"):
        sub.add_parser(name).add_argument("--scratch-dir", required=True, type=Path)
    for name in ("intake", "intake-real"):
        take = sub.add_parser(name)
        take.add_argument("--a9-scratch", required=True, type=Path)
        take.add_argument("--expected-receipt", required=True)
        take.add_argument("--expected-proposal", required=True)
        take.add_argument("--out", required=True, type=Path)
    real = sub.add_parser("run-real")
    for flag, kind in (("--learning", Path), ("--expected-learning", str), ("--engineering", Path), ("--scratch-dir", Path)):
        real.add_argument(flag, required=True, type=kind)
    for flag in ("--finding", "--finding-registry"):
        real.add_argument(flag, type=Path)
    look = sub.add_parser("inspect")
    look.add_argument("--target", required=True, type=Path)
    look.add_argument("--kind", required=True, choices=BI.INSPECTION_KINDS)
    look.add_argument("--out", required=True, type=Path)
    back = sub.add_parser("recover")
    back.add_argument("--target", required=True, type=Path)
    back.add_argument("--kind", required=True, choices=BI.INSPECTION_KINDS)
    back.add_argument("--inspection", required=True, type=Path)
    back.add_argument("--expected-inspection", required=True)
    for flag in ("--manifest", "--evidence", "--authorization", "--next-scratch"):
        back.add_argument(flag, type=Path)
    back.add_argument("--expected-authorization")
    out = sub.add_parser("export")
    out.add_argument("--b4-scratch", action="append", required=True, type=Path)
    out.add_argument("--expected-b4-receipt", action="append", required=True)
    out.add_argument("--a9-scratch", type=Path)
    out.add_argument("--expected-a9-receipt")
    out.add_argument("--intake", type=Path)
    out.add_argument("--expected-intake")
    out.add_argument("--inspection", action="append", default=[], type=Path)
    out.add_argument("--expected-inspection", action="append", default=[])
    out.add_argument("--inspection-target", action="append", default=[], type=Path)
    out.add_argument("--release-head", required=True)
    out.add_argument("--expected-improvement")
    out.add_argument("--expected-economic-review")
    for flag in ("--improvement", "--paper", "--state-root", "--economic-review"):
        out.add_argument(flag, type=Path)
    out.add_argument("--out", required=True, type=Path)
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
