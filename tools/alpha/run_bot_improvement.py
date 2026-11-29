"""B5-B/W10 A9 governed engineering improvement and B6/W11 recovery / operations export (S10-CAP-BOT-IMPROVEMENT-01).

  run     --b5a-scratch DIR --engineering DIR --expected-b5a-receipt ID --expected-b4-receipt ID --case-slot SLOT
          --scratch-dir DIR
  resume  --scratch-dir DIR
  verify  --scratch-dir DIR
  intake  --a9-scratch DIR --expected-receipt ID --expected-proposal ID --out FILE
  inspect --target DIR --kind B4|B5A|A9 --out FILE
  recover --target DIR --kind B4|B5A|A9 --inspection FILE --expected-inspection ID
          [--manifest FILE --evidence DIR --authorization FILE --expected-authorization ID --next-scratch DIR]
  export  --b4-scratch DIR [--b4-scratch DIR]... [--a9-scratch DIR] [--intake FILE --expected-intake ID]
          [--inspection FILE]... --release-head SHA --out FILE

One finite, manual, offline pass. ``run`` freezes a sealed B5-A scratch (which nests the sealed B4 v1 campaign) and a
caller engineering packet (provenance-pinned captures of native WP30 / WP32-input / WP34 / WP36 / exact-blob output),
cold-verifies them with the unmodified native B5-A and B4 verifiers against the separately supplied expected ids,
binds the A9 ``W10_PENDING`` handoff and the A8 return, derives closed facts (the native WP32 ``build_summary`` runs
in-process on each captured log; source blobs are parsed with ``ast``, never executed), writes one durable intent,
triages six lanes and seals one write-once receipt holding the proposal or non-proposal. Nothing is edited, applied,
dispatched or approved. ``intake`` writes a nonauthorizing PENDING_SIDE27_REVIEW record after a cold verify;
``inspect`` classifies a B4 / B5-A / A9 scratch read-only and seals a separate inspection record; ``recover`` acts
only as the native tool permits (native resume, or one explicitly pre-authorized distinct next native B4 cycle);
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

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import operator_cockpit_agent_ops as AGENT_OPS  # noqa: E402
from src.data_layer.analytical_research import bot_improvement as BI  # noqa: E402
from src.data_layer.analytical_research import learning_routing as LR  # noqa: E402
from src.data_layer.analytical_research import nine_role_coordination as NR  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from tools.alpha import run_execution_economics_spine as B3  # noqa: E402
from tools.alpha import run_learning_routing as LRCLI  # noqa: E402
from tools.alpha import run_nine_role_coordination as B4  # noqa: E402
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
STOPS = (BI.ImprovementStop, LR.RoutingStop) + B4.STOPS
CHANGED = STOPS + (KeyError, TypeError, AttributeError, OSError, ValueError)
SHAPE = (KeyError, TypeError, AttributeError, IndexError)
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
    code = str(error) if isinstance(error, (BI.ImprovementStop, LR.RoutingStop, NR.CoordinationStop)) \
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
        same = _full(scratch) == before and B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "X") == raw
    except CHANGED:
        same = False
    if not same:
        failures.append("SCRATCH_CHANGED_DURING_VERIFY")
    return {"status": "VERIFIED" if not failures else "TAMPER_DETECTED", "failures": failures,
            "receipt_id": receipt.get("receipt_id") if isinstance(receipt, dict) and not failures else None,
            "network_attempts": 0}


def _verified_a9(a9_scratch, expected: str | None = None) -> dict:
    """A cold-verified A9 receipt (which re-verifies B5-A and B4), read as the witnessed sealed bytes."""
    scratch = B3._scratch(a9_scratch)
    snapshot = _full(scratch)
    checked = verify(scratch)
    BI._require(checked["status"] == "VERIFIED", "A9_VERIFY_REFUSED")
    raw = B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "A9_RECEIPT_UNREADABLE")
    receipt = SGCLI._strict_json(raw, "A9_RECEIPT_UNREADABLE")
    BI._require(_id(receipt) == checked["receipt_id"] and (expected is None or expected == checked["receipt_id"]),
                "A9_RECEIPT_ID_MISMATCH")
    BI._require(_full(scratch) == snapshot, "EVIDENCE_CHANGED_AFTER_CAPTURE")
    b5a = SGCLI._strict_json(B4._read(scratch / "inputs" / "b5a" / RECEIPT, MAX_RECEIPT_BYTES, "B5A_RECEIPT_UNREADABLE"),
                             "B5A_RECEIPT_UNREADABLE")
    BI._require(_id(b5a) == receipt["core"]["a8_return"]["b5a_receipt_id"], "B5A_RECEIPT_ID_MISMATCH")
    return {"receipt": receipt, "b5a": b5a, "scratch": scratch}


# ------------------------------------------------------------------ R004 intake


def intake(a9_scratch, expected_receipt, expected_proposal, out) -> dict:
    target = _out_file(out)
    got = _guarded_call(lambda blocked: _verified_a9(a9_scratch, str(expected_receipt)))
    proposal = got["receipt"]["core"]["proposal"]
    BI._require(_shape(BI.proposal_identity, proposal) == str(expected_proposal), "PROPOSAL_ID_MISMATCH")
    record = BI.build_intake(got["receipt"]["receipt_id"], proposal)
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
            torn = code in ("JOURNAL_EVENT_INVALID", "JOURNAL_SEQUENCE_INVALID", "JOURNAL_CHAIN_INVALID")
            return {"classification": "TORN_UNCERTAIN" if torn else "LAYOUT_UNKNOWN",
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


def _inspection(target: Path, kind: str, *, blocked=None) -> dict:
    BI._require(kind in BI.INSPECTION_KINDS, "INSPECTION_KIND_INVALID")
    files = B3._walk(target)
    inventory = {rel: hashlib.sha256(B4._read(p, MAX_RECEIPT_BYTES << 4, "TARGET_UNREADABLE")).hexdigest()
                 if os.lstat(p).st_size else "EMPTY" for rel, p in sorted(files.items())}
    found = _classify(target, kind)
    after = {rel: hashlib.sha256(B4._read(p, MAX_RECEIPT_BYTES << 4, "TARGET_UNREADABLE")).hexdigest()
             if os.lstat(p).st_size else "EMPTY" for rel, p in sorted(B3._walk(target).items())}
    BI._require(after == inventory, "TARGET_CHANGED_DURING_INSPECTION")
    return BI.inspection_record(kind, found["classification"], LR.sha_json(inventory), len(inventory),
                                LOCK in inventory, found["detail"])


def inspect(target, kind, out) -> dict:
    out_path = _out_file(out)
    target_dir = _caller(target, directory=True, scratch=None)
    BI._require(not REL._inside(out_path.parent, target_dir), "OUTPUT_PATH_UNUSABLE")
    record = _guarded_call(_inspection, target_dir, str(kind))
    B4._write_new(out_path, SG.canonical_bytes(record))
    return {"status": "INSPECTION_RECORDED", "inspection_id": record["inspection_id"],
            "classification": record["classification"], "allowed_next": record["allowed_next"], "network_attempts": 0}


def _plan(scratch: Path) -> dict:
    return _json(scratch / "plan.json", B4.MAX_PLAN_BYTES, "PLAN_UNREADABLE")


def recover(target, kind, inspection, expected_inspection, manifest=None, evidence=None, authorization=None,
            expected_authorization=None, next_scratch=None) -> dict:
    target_dir = _caller(target, directory=True, scratch=None)
    stored = B4._read(_caller(inspection, directory=False, scratch=None), MAX_JSON_BYTES, "INSPECTION_UNREADABLE")
    record = BI.check_inspection(_strict(stored, "INSPECTION_JSON_INVALID"))
    BI._require(record["inspection_id"] == str(expected_inspection) and stored == SG.canonical_bytes(record)
                and record["kind"] == str(kind), "INSPECTION_MISMATCH")
    now = _guarded_call(_inspection, target_dir, str(kind))
    BI._require(now == record, "TARGET_CHANGED_SINCE_INSPECTION")  # the exact state the operator inspected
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
    manifest_path = _caller(manifest, directory=False, scratch=None)
    raw = B4._read(manifest_path, B4.MAX_MANIFEST_BYTES, "MANIFEST_UNREADABLE")
    auth = _strict(B4._read(_caller(authorization, directory=False, scratch=None), MAX_JSON_BYTES,
                            "AUTHORIZATION_UNREADABLE"), "AUTHORIZATION_JSON_INVALID")
    prior = _plan(target_dir)
    BI._require(raw != B4._read(target_dir / "inputs" / "manifest.json", B4.MAX_MANIFEST_BYTES, "MANIFEST_UNREADABLE"),
                "NEXT_CYCLE_NOT_DISTINCT")  # refused before any run: a same-manifest cycle would repeat the effect
    granted = BI.check_authorization(auth, str(expected_authorization), record, hashlib.sha256(raw).hexdigest(),
                                     prior["plan"]["campaign_id"])
    got = _guarded_call(lambda blocked: B4.run(manifest_path, evidence, next_scratch))
    BI._require(got["status"] == "RUN_COMPLETE", "NEXT_CYCLE_INCOMPLETE")
    nxt = B3._scratch(next_scratch)
    checked = _guarded_call(lambda blocked: B4.verify(nxt))
    BI._require(checked["status"] == "VERIFIED" and checked["receipt_id"] == got["receipt_id"], "NEXT_CYCLE_VERIFY_REFUSED")
    distinct = BI.disjoint_cycle(prior, _plan(nxt))
    return {"status": "RECOVERED", "action": "DISTINCT_NEXT_CYCLE", "authorization_id": granted["authorization_id"],
            "receipt_id": checked["receipt_id"], "distinct": distinct, "network_attempts": 0}


# ------------------------------------------------------------------ R007 export


def export(b4_scratches, a9_scratch, intake_path, expected_intake, inspections, release_head, out) -> dict:
    target = _out_file(out)
    BI._require(type(release_head) is str and BI.SHA1_RE.fullmatch(release_head) is not None, "RELEASE_HEAD_INVALID")

    def build(blocked):
        b4s = []
        for value in b4_scratches or []:
            scratch = B3._scratch(value)
            snap = _full(scratch)
            checked = B4.verify(scratch)
            BI._require(checked["status"] == "VERIFIED", "B4_VERIFY_REFUSED")
            receipt = SGCLI._strict_json(B4._read(scratch / RECEIPT, MAX_RECEIPT_BYTES, "B4_RECEIPT_UNREADABLE"),
                                         "B4_RECEIPT_UNREADABLE")
            BI._require(_id(receipt) == checked["receipt_id"] and _full(scratch) == snap, "B4_RECEIPT_ID_MISMATCH")
            b4s.append(receipt)
        a9 = _verified_a9(a9_scratch) if a9_scratch is not None else None
        if a9 is not None:
            nested = a9["receipt"]["core"]["a9_handoff"]["b4_receipt_id"]
            BI._require(nested in {r["receipt_id"] for r in b4s}, "A9_B4_NOT_EXPORTED")
            BI._require(a9["receipt"]["core"]["evidence"] and release_head == a9["receipt"]["core"]["proposal"][
                "release_head_sha"], "RELEASE_HEAD_MISMATCH")
        record = None
        if intake_path is not None:
            BI._require(a9 is not None and expected_intake is not None, "INTAKE_WITHOUT_A9")
            record = _intake_record(intake_path, expected_intake, a9["receipt"])
        checked_inspections = []
        for value in inspections or []:
            raw = B4._read(_caller(value, directory=False, scratch=None), MAX_JSON_BYTES, "INSPECTION_UNREADABLE")
            item = BI.check_inspection(_strict(raw, "INSPECTION_JSON_INVALID"))
            BI._require(raw == SG.canonical_bytes(item), "INSPECTION_MISMATCH")
            checked_inspections.append(item)
        as_of = sorted({t["projection"]["as_of"] for r in b4s for c in r["core"]["cases"] for t in c["tasks"]
                        if isinstance(t["projection"], dict) and type(t["projection"].get("as_of")) is str})
        return _shape(BI.build_projection, release_head=release_head, b4_receipts=b4s,
                      b5a=a9["b5a"] if a9 else None, a9_receipt=a9["receipt"] if a9 else None, intake=record,
                      inspections=checked_inspections, evidence_as_of=as_of[-1] if as_of else None)
    projection = _guarded_call(build)
    data = SG.canonical_bytes(projection)
    try:
        AGENT_OPS.validate_projection(data)  # the cockpit's own closed schema is the single source of truth
    except AGENT_OPS.AgentOpsUnavailable:
        raise BI.ImprovementStop("PROJECTION_SCHEMA_REFUSED") from None
    B4._write_new(target, data)
    return {"status": "EXPORTED", "projection_id": projection["projection_id"],
            "projection_sha256": hashlib.sha256(data).hexdigest(), "network_attempts": 0}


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
        return export(args.b4_scratch, args.a9_scratch, args.intake, args.expected_intake, args.inspection,
                      args.release_head, args.out)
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
    for name in ("resume", "verify"):
        sub.add_parser(name).add_argument("--scratch-dir", required=True, type=Path)
    take = sub.add_parser("intake")
    take.add_argument("--a9-scratch", required=True, type=Path)
    take.add_argument("--expected-receipt", required=True)
    take.add_argument("--expected-proposal", required=True)
    take.add_argument("--out", required=True, type=Path)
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
    out.add_argument("--a9-scratch", type=Path)
    out.add_argument("--intake", type=Path)
    out.add_argument("--expected-intake")
    out.add_argument("--inspection", action="append", default=[], type=Path)
    out.add_argument("--release-head", required=True)
    out.add_argument("--out", required=True, type=Path)
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
