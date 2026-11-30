"""S10-CAP-FULL-INTEGRATION-ACCEPT-01 (B7/W12) R001-R010: one bounded offline rehearsal of the merged native chain.

Everything here calls unmodified native producers, consumers and verifiers through the existing test builders. The
pinned parts need ``POLYMARKET_HERMES_PIN_ROOT`` (the approved OFFLINE scripted W01 harness) and skip with a reason
without it (D001); every scope, integrity, denominator, authority and refusal part runs unpinned. The release
binding is external: ``W12_RELEASE_BASE`` (predecessor commit) and ``W12_EVIDENCE_DIR`` (a new directory outside the
repository) are read only when the operator sets them, so no HEAD value is asserted in ordinary CI.

Nothing here accepts a capability, promotes a status or grants authority. The strongest label this module can emit
is an acceptance *candidate* that still needs independent review; today it emits ``INTEGRATION_INCOMPLETE``.
"""
# ruff: noqa: F811 - pytest fixtures imported from the native forecast / methods / learning tests are re-used
from __future__ import annotations

import copy
import csv
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time
import zipfile

import pytest

from src.data_layer.analytical_research import bot_improvement as BI
from src.data_layer.analytical_research import learning_routing as LR
from src.data_layer.analytical_research import nine_role_coordination as NR
from src.data_layer.analytical_research import alpha_factory_registry as AFR
from tests import test_operator_cockpit_ops as OPST
from tests.data_layer.analytical_research import test_execution_economics_spine as X
from tests.data_layer.analytical_research import test_relation_wallet_spine as T
from tests.data_layer.analytical_research.test_forecast_methods_integration import bound_forecast  # noqa: F401
from tests.tools.alpha import test_run_bot_improvement as A9T
from tests.tools.alpha import test_run_learning_routing as LRT
from tests.tools.alpha import test_run_nine_role_coordination as B4T
from tests.tools.alpha.test_forecast_evaluation import baseline, world  # noqa: F401
from tests.tools.alpha.test_forecast_wp170_binding import full_registry, grounding, legacy, legacy_v2, nm  # noqa: F401
from tests.tools.alpha.test_learning_feedback import legacy_learn  # noqa: F401
from tests.tools.alpha.test_run_forecast_methods_integration import methods_run  # noqa: F401
from tools.alpha import run_bot_improvement as A9
from tools.alpha import run_execution_economics_spine as B3
from tools.alpha import run_forecast_methods_integration as FMI
from tools.alpha import run_learning_routing as B5A
from tools.alpha import run_nine_role_coordination as B4
from tools.alpha import run_relation_wallet_spine as B2
from tools.alpha import run_source_forecast_spine as B1A

WP_ID = "S10-CAP-FULL-INTEGRATION-ACCEPT-01"
REPO_ROOT = Path(__file__).resolve().parents[3]
MATRIX = "docs/roadmaps/nine_agent_capability_first_20261117/03_FULL_36_CAPABILITY_ADOPTION_MATRIX.csv"
MATRIX_SHA256 = "ecea9023e74f7b97f0c6386ef00d9fc0ec57ef4919f70f3df432d2f5e529dedd"
SPEC_DIR = "docs/wp_specs/" + WP_ID + "/"
WP_PATHS = frozenset({
    "tests/tools/alpha/test_full_system_integration_acceptance.py", "docs/full_system_integration_acceptance_contract.md",
    "docs/status_entries/" + WP_ID + ".md", "docs/project_status.md", "docs/repo_truth_index.md",
    "docs/deferred_items_log.md", SPEC_DIR + "wp_prompt.txt", SPEC_DIR + "wp_spec.json"})
EVIDENCE_CLASSES = ("PRESENT_CODE", "ENGINEERED_OFFLINE", "PROVIDER_WITNESSED_RUNTIME_PROVEN", "FULL_SYSTEM_OPERATIONAL",
                    "PROSPECTIVE_ECONOMIC")
_CHAIN: dict = {}


class AcceptanceStop(Exception):
    """One closed refusal code of the test-only decision helpers."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise AcceptanceStop(code)


def _stop(fn, *args, **kwargs) -> str:
    with pytest.raises(AcceptanceStop) as excinfo:
        fn(*args, **kwargs)
    return str(excinfo.value)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _jread(path) -> dict:
    return json.loads(Path(path).read_bytes())


def _canon(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, check=True, timeout=300).stdout


def _blob(path: str) -> bytes:
    """The exact committed bytes, independent of the checkout's line endings."""
    return _git("cat-file", "blob", "HEAD:" + path)


def _cmd(module, **kw) -> dict:
    return module.run_safe(type("Args", (), kw)())


def _witness(root: Path) -> dict:
    """Every file by hash and every directory, empty ones included."""
    root = Path(root)
    entries = sorted(root.rglob("*"))
    assert not any(p.is_symlink() for p in entries)
    return {"files": {p.relative_to(root).as_posix(): [p.stat().st_size, _sha(p.read_bytes())] for p in entries if p.is_file()},
            "dirs": [p.relative_to(root).as_posix() for p in entries if p.is_dir()]}


def _verdict(check, path) -> dict:
    """A native verifier either returns a status or raises its own closed stop; a test bug is never read as a refusal."""
    try:
        return check(path)
    except Exception as refusal:
        if not type(refusal).__name__.endswith("Stop") and not isinstance(refusal, OSError):
            raise
        return {"status": "REFUSED", "code": type(refusal).__name__ + ":" + str(refusal)[:80]}


def _record(name: str, value) -> None:
    """Append one ledger to the operator's external evidence directory (never inside the repository)."""
    target = os.environ.get("W12_EVIDENCE_DIR")
    if target:
        base = Path(target).resolve()
        assert REPO_ROOT not in (base, *base.parents)
        (base / "ledgers").mkdir(parents=True, exist_ok=True)
        (base / "ledgers" / (name + ".json")).write_bytes(json.dumps(value, indent=1, sort_keys=True).encode("utf-8"))


# ------------------------------------------------------------------ the one shared native chain


def _replay_available() -> str | None:
    """None when the approved local environment can load the native replay libraries, else the exact reason."""
    try:
        X.replay_deps()
    except pytest.skip.Exception as reason:
        return str(reason)
    return None


def chain(request) -> dict:
    """One spine, one shared PIT case: A1-A7, two B4 campaigns, B5-A over the first, A9 over that B5-A (cached).

    ``LRT.sealed_world`` is the existing pre-outcome builder; only its world *builder* is exchanged for the existing
    B3 world builder (the same B2 world plus a B2 core), so the B3 and B5-A/A9 lanes share one real B2 receipt.
    """
    B4T._need_pin()
    if _CHAIN:
        return _CHAIN
    methods, worlds, clock, timing = request.getfixturevalue("methods_run"), [], time.perf_counter(), {}
    real_build = T.build_b2_world

    def build(base):
        T.build_b2_world = real_build
        worlds.append(X.build_b3_world(base))
        return worlds[0]

    def lap(name):
        nonlocal clock
        timing[name], clock = round(time.perf_counter() - clock, 3), time.perf_counter()
    try:
        T.build_b2_world = build
        ev = LRT.sealed_world("w12-chain-", outcome=None)  # B1-A, B2 and B4 sealed before any later outcome exists
    finally:
        T.build_b2_world = real_build
    base, world_, ledger = ev["base"], worlds[0], worlds[0]["ledger"]
    lap("spine_b2_b4")
    # the natively refused A6 (a foreign wallet) over the same spine
    case = LRT._jwrite(ledger["base"] / "w12-b2-refused.json", T.b2_case(
        _jread(ev["b4"] / "inputs/case-01/inputs/spine/receipt.json")["receipt_id"], world_["rel"]["receipt_id"], ledger,
        target_wallet=T.OTHER_WALLET))
    refused = B2.run(base / "spine", base / "registry.sqlite3", world_["rel_scratch"], ledger["path"], case, base / "b2-refused")
    assert refused["status"] == "RUN_COMPLETE"
    lap("b2_refused")
    # B3 over exactly the admitted B2: the point-only run, and the full replay run when the libraries load
    b2_dir, b3w = ev["ev"] / "case-01", dict(world_, core=_jread(ev["ev"] / "case-01" / "receipt.json")["core"])
    probe = X.probe_case(b3w, b2_receipt_id=ev["b2_receipt_id"])
    point = _cmd(B3, command="run", b2_scratch=b2_dir, case=LRT._jwrite(base / "b3-point.json", probe), replay_file=None,
                 scratch_dir=base / "b3-point")
    assert point["status"] == "RUN_COMPLETE", point
    blocker, b3, nested, real_verify = _replay_available(), dict(point, dir=base / "b3-point"), [], B2.verify
    if blocker is None:
        replay, parquet = X.replay_case(b3w, base / "replay")
        B2.verify = lambda d: (nested.append(real_verify(d)), nested[-1])[1]  # a pass-through witness, never a stub
        try:
            b3 = _cmd(B3, command="run", b2_scratch=b2_dir, case=LRT._jwrite(base / "b3-full.json", dict(probe, replay=replay)),
                      replay_file=parquet, scratch_dir=base / "b3-full")
        finally:
            B2.verify = real_verify
        assert b3["status"] == "RUN_COMPLETE", b3
        b3["dir"] = base / "b3-full"
    lap("b3")
    manifest, root, second = B4T._campaign(base / "second", [
        (base / "b2-refused", "B2", refused["receipt_id"], "FULL_SHARED_CASE"),
        (b3["dir"], "B3", b3["receipt_id"], "FULL_SHARED_CASE")])
    ran = B4T._run(manifest, root, second)
    assert ran["status"] == "RUN_COMPLETE", ran
    lap("b4_second")
    ev["packet_path"] = LRT._jwrite(base / "later" / "outcomes.json", LRT.packet(ev["forecast"]))  # only now
    learn = LRT.reviewer_learning(ev, ev["packet_path"])
    routing, expected = LRT.routing_doc(ev, learn)
    b5a, b5a_dir = LRT.b5(base / "b5a-run", ev, methods[0], routing, expected)
    assert b5a["status"] == "RUN_COMPLETE", b5a
    lap("b5a")
    a9, a9_dir = A9T.a9_run(base / "a9-run", {"scratch": b5a_dir}, A9T.packet(base / "a9-run" / "eng"))
    assert a9["status"] == "RUN_COMPLETE", a9
    lap("a9")
    dirs = {"spine": base / "spine", "b2-admitted": b2_dir, "b2-refused": base / "b2-refused", "b3-point": base / "b3-point",
            "b3": b3["dir"], "b4-first": ev["b4"], "b4-second": second, "b5a": b5a_dir, "a9": a9_dir, "methods": methods[0]}
    _CHAIN.update(base=base, world=world_, ev=ev, dirs=dirs, b3=b3, point=point, nested=nested, replay_blocker=blocker,
                  routing=routing, expected=expected, learn=learn, b5a=b5a, a9=a9, timing=timing,
                  registry=base / "registry.sqlite3", witness={k: _witness(v) for k, v in dirs.items()})
    target = os.environ.get("W12_EVIDENCE_DIR")
    if target:
        for name, tree in dirs.items():
            shutil.copytree(tree, Path(target).resolve() / "trees" / name)
        shutil.copyfile(_CHAIN["registry"], Path(target).resolve() / "trees" / "registry.sqlite3")
        _record("chain_witness", _CHAIN["witness"])
        _record("timing_seconds", timing)
    return _CHAIN


def _core(c: dict, name: str) -> dict:
    return _jread(c["dirs"][name] / "receipt.json")["core"]


def _verifiers(c: dict) -> dict:
    """The native cold verifier of every tree (each re-verifies its own nested producers)."""
    return {"spine": lambda p: _cmd(B1A, command="verify", scratch_dir=p, registry=c["registry"]),
            "b2-admitted": lambda p: B2.verify(p), "b2-refused": lambda p: B2.verify(p),
            "b3-point": lambda p: _cmd(B3, command="verify", scratch_dir=p), "b3": lambda p: _cmd(B3, command="verify", scratch_dir=p),
            "b4-first": B4T._verify, "b4-second": B4T._verify, "b5a": LRT._verify,
            "a9": lambda p: _cmd(A9, command="verify", scratch_dir=p),
            "methods": lambda p: FMI.verify(p)}


def _frozen(c: dict, *names: str) -> None:
    for name in names or c["dirs"]:
        assert _witness(c["dirs"][name]) == c["witness"][name], name


# ------------------------------------------------------------------ test-only decision helpers


def release_delta(paths) -> None:
    """The release under test may differ from its predecessor in exactly the eight acceptance-only paths."""
    paths = list(paths)
    _require(len(paths) == len(set(paths)), "RELEASE_PATH_DUPLICATE")
    _require(set(paths) <= WP_PATHS, "RELEASE_PATH_OUT_OF_SCOPE")
    _require(set(paths) == WP_PATHS, "RELEASE_PATH_MISSING")


def check_claim(claim: dict, observed: dict) -> None:
    """A claim names a role, an evidence class, a head and one receipt id; it is never stronger than the observation."""
    _require(type(claim) is dict and set(claim) == {"role", "evidence_class", "head", "receipt_id"}, "CLAIM_SHAPE_INVALID")
    _require(claim["role"] in NR.ROLES, "ROLE_UNKNOWN")
    _require(claim["evidence_class"] in EVIDENCE_CLASSES, "EVIDENCE_CLASS_UNKNOWN")
    _require(claim["head"] == observed["head"], "HEAD_STALE")
    row = observed["roles"].get(claim["role"])
    _require(row is not None, "ROLE_NOT_OBSERVED")
    _require(claim["receipt_id"] in row, "RECEIPT_FOREIGN_OR_MISSING")
    _require(EVIDENCE_CLASSES.index(claim["evidence_class"]) <= EVIDENCE_CLASSES.index("ENGINEERED_OFFLINE"),
             "EVIDENCE_PROMOTION_REFUSED")


# ------------------------------------------------------------------ R001


def _native_identities() -> dict:
    """The current native code identities, recomputed by each native module itself."""
    out = {name: module.code_identity() for name, (module, _) in LRT.NATIVE_AT_BASE.items()}
    out.update(B3=B3.code_identity(), B5A=B5A.code_identity(), A9=A9.code_identity())
    return out


def test_w12_frozen_release_and_authority(tmp_path, request):
    # roster: exactly A1..A9; the deterministic coordinator is not a tenth specialist
    assert tuple(NR.ROLES) == tuple("A%d" % i for i in range(1, 10)) and set(NR.PREREQUISITES) <= set(NR.ROLES)
    # the merged predecessors' own identity pins still hold (no native edit hides behind this WP)
    ids = _native_identities()
    for name, (_, pinned) in LRT.NATIVE_AT_BASE.items():
        assert ids[name] == pinned, name
    assert ids["B2"] == B4T.B2_CODE_IDENTITY_AT_BASE and ids["B3"] == B4T.B3_CODE_IDENTITY_AT_BASE
    assert {m.code_identity() for m in A9T.NATIVE_IDS} == set(A9T.NATIVE_IDS.values())
    # the immutable matrix and the closed scope, on committed bytes
    assert _sha(_blob(MATRIX)) == MATRIX_SHA256
    spec = json.loads((REPO_ROOT / SPEC_DIR / "wp_spec.json").read_bytes())
    assert frozenset(spec["scope"]["required_changed_files"]) == WP_PATHS == frozenset(spec["scope"]["allowed_changed_files"])
    assert {k for k, v in spec["authority"].items() if v} == {"canonical_evidence_policy", "docs", "tests"}
    assert spec["identity"]["capital_at_risk_usd"] == 0
    good = sorted(WP_PATHS)
    release_delta(good)
    for bad, code in ((good[:-1], "RELEASE_PATH_MISSING"), (good + [good[0]], "RELEASE_PATH_DUPLICATE"),
                      (good + ["src/x.py"], "RELEASE_PATH_OUT_OF_SCOPE"), (good + [".gitleaksignore"], "RELEASE_PATH_OUT_OF_SCOPE"),
                      (good[:-1] + ["requirements.txt"], "RELEASE_PATH_OUT_OF_SCOPE"), ([], "RELEASE_PATH_MISSING")):
        assert _stop(release_delta, bad) == code
    # claims: never stronger than the observation, never foreign, stale, missing or for a tenth role
    observed = {"head": "a" * 40, "roles": {"A3": ["r1"]}}
    claim = {"role": "A3", "evidence_class": "ENGINEERED_OFFLINE", "head": "a" * 40, "receipt_id": "r1"}
    check_claim(claim, observed)
    for over, code in (({"role": "A10"}, "ROLE_UNKNOWN"), ({"role": "COORDINATOR"}, "ROLE_UNKNOWN"),
                       ({"role": "A4"}, "ROLE_NOT_OBSERVED"), ({"head": "b" * 40}, "HEAD_STALE"),
                       ({"receipt_id": "r2"}, "RECEIPT_FOREIGN_OR_MISSING"), ({"receipt_id": ""}, "RECEIPT_FOREIGN_OR_MISSING"),
                       ({"evidence_class": "ACCEPTED"}, "EVIDENCE_CLASS_UNKNOWN"),
                       *(({"evidence_class": e}, "EVIDENCE_PROMOTION_REFUSED") for e in EVIDENCE_CLASSES[2:])):
        assert _stop(check_claim, dict(claim, **over), observed) == code
    for bad in ({k: v for k, v in claim.items() if k != "head"}, dict(claim, approved=True), None):
        assert _stop(check_claim, bad, observed) == "CLAIM_SHAPE_INVALID"
    # the release envelope is an operator input, never a constant in this file
    release = os.environ.get("W12_RELEASE_BASE")
    if release:
        assert _git("status", "--porcelain").strip() == b"", "the tested release must be a clean commit"
        release_delta(_git("diff", "--name-only", release, "HEAD").decode().split())
        assert _git("merge-base", release, "HEAD").decode().strip() == release
    c = chain(request)
    # every sealed receipt names exactly the code that is committed here, the exact pin, and no authority
    assert _core(c, "spine")["code_identity"] == ids["B1A"] and _core(c, "b2-admitted")["code_identity"] == ids["B2"]
    assert _core(c, "b3")["code_identity"] == ids["B3"] and _core(c, "b5a")["code_identity"] == ids["B5A"]
    assert _core(c, "a9")["code_identity"] == ids["A9"] and _core(c, "methods")["code_identity"] == ids["FMI"]
    assert _core(c, "b4-first")["cases"][0]["lineage"]["b2_code_identity"] == ids["B2"]
    w01 = _jread(c["dirs"]["spine"] / "w01" / "receipt.json")["core"]
    pin = subprocess.run(["git", "-C", B4T.PIN, "rev-parse", "HEAD"], capture_output=True, check=True, text=True).stdout.strip()
    assert w01["witness_body"]["pin_commit"] == w01["delegation_receipt"]["pin_commit"] == pin
    assert w01["provider_invocations"] == "ZERO_REAL_PROVIDER_INVOCATIONS"
    for name in c["dirs"]:
        for key, value in _core(c, name)["authority"].items():
            if key not in ("advisory_only", "human_review_required", "research_only", "offline_only", "diagnostic_only",
                           "diagnostic_routing_only", "synthetic_test_only"):
                assert value in (False, 0, "0", None) or key == "model_spend", (name, key, value)
    assert _core(c, "spine")["authority"]["model_spend"] == "UNKNOWN_NOT_INCURRED_SCRIPTED_BOUNDARY"
    # rehashed or missing evidence is never promoted: the native verifier refuses a fresh tampered copy
    for name, mutate in (("missing", lambda p: (p / "receipt.json").unlink()),
                         ("widened", lambda p: A9T._widen(next((p / "inputs").rglob("case.json"))))):
        copy_dir = (tmp_path / name).resolve()
        shutil.copytree(c["dirs"]["b2-admitted"], copy_dir)
        mutate(copy_dir)
        assert _verdict(B2.verify, copy_dir)["status"] != "VERIFIED", name
    _frozen(c)
    _record("r001_release", {
        "head": _git("rev-parse", "HEAD").decode().strip(), "release_base": release, "pin_commit": pin, "native_code_ids": ids,
        "python": sys.version, "packages": {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()},
        "lock_and_gate_sha256": {p: _sha(_blob(p)) for p in _git("ls-files").decode().splitlines() if p.endswith(
            (".lock", "package-lock.json", "pyproject.toml", ".gitleaks.toml", ".gitleaksignore"))
            or p.startswith((".github/workflows/", "requirements"))}, "file_sha256": {p: _sha(_blob(p)) for p in sorted(WP_PATHS)} if release else None,
        "matrix_blob_sha256": MATRIX_SHA256, "matrix_checkout_sha256": _sha((REPO_ROOT / MATRIX).read_bytes()),
        "evidence_class": "ENGINEERED_OFFLINE"})


# ------------------------------------------------------------------ R002


def check_children(body: dict) -> None:
    """Host-written parent/child witness invariants, restated independently of the native pair consumer."""
    kids = body["children"]
    _require([k["role"] for k in kids] == ["FORECASTER", "FALSIFIER"] and [k["task_index"] for k in kids] == [0, 1],
             "CHILD_ROLE_OR_ORDER")
    ids = [k["session_id"] for k in kids] + [k["subagent_id"] for k in kids] + [body["parent_session_id"]]
    _require(len(set(ids)) == 5 and {k["parent_session_id"] for k in kids} == {body["parent_session_id"]}, "CHILD_IDENTITY")
    _require(all(k["effective_tools"] == ["web_extract", "web_search"] for k in kids), "CHILD_TOOLS")
    _require(all(k["depth"] == 1 and k["delegate_role"] == "leaf" and k["status"] == "completed" for k in kids), "CHILD_STATE")
    _require(all(k["summary_sha256"] == _sha(k["summary"].encode("utf-8")) for k in kids), "CHILD_COMMITMENT")
    _require(all(type(k["api_calls"]) is int and k["cost"] == "UNKNOWN" and set(k["tokens"]) == {"input", "output"}
                 for k in kids), "CHILD_USAGE")


def test_w12_pinned_source_to_specialists(tmp_path, request, monkeypatch):
    # unpinned: the witness invariants refuse every swap, expansion and missing-usage variant of a host record
    kid = lambda i, role: {"role": role, "task_index": i, "session_id": "s%d" % i, "subagent_id": "a%d" % i,  # noqa: E731
                           "parent_session_id": "p", "effective_tools": ["web_extract", "web_search"], "depth": 1,
                           "delegate_role": "leaf", "status": "completed", "summary": "t%d" % i,
                           "summary_sha256": _sha(b"t%d" % i), "api_calls": 1, "cost": "UNKNOWN",
                           "tokens": {"input": 1, "output": 1}}
    good = {"parent_session_id": "p", "children": [kid(0, "FORECASTER"), kid(1, "FALSIFIER")]}
    variants = (
        (lambda b: b["children"].reverse(), "CHILD_ROLE_OR_ORDER"), (lambda b: b["children"].pop(), "CHILD_ROLE_OR_ORDER"),
        (lambda b: b["children"][1].update(session_id=b["children"][0]["session_id"]), "CHILD_IDENTITY"),
        (lambda b: b["children"][1].update(subagent_id=b["children"][0]["subagent_id"]), "CHILD_IDENTITY"),
        (lambda b: b["children"][0].update(parent_session_id="q"), "CHILD_IDENTITY"),
        (lambda b: b["children"][0]["effective_tools"].append("terminal"), "CHILD_TOOLS"),
        (lambda b: b["children"][0].update(depth=2), "CHILD_STATE"),
        (lambda b: b["children"][0].update(delegate_role="orchestrator"), "CHILD_STATE"),
        (lambda b: b["children"][0].update(status="failed"), "CHILD_STATE"),
        (lambda b: b["children"][0].update(summary="edited after the fact"), "CHILD_COMMITMENT"),
        (lambda b: b["children"][1].update(cost="0"), "CHILD_USAGE"),
        (lambda b: b["children"][1].update(api_calls=None), "CHILD_USAGE"),
        (lambda b: b["children"][1].update(tokens={}), "CHILD_USAGE"))
    check_children(good)

    def refused(body):
        for mutate, code in variants:
            bad = copy.deepcopy(body)
            mutate(bad)
            assert _stop(check_children, bad) == code
    refused(good)
    c = chain(request)
    spine, root = _core(c, "spine"), c["dirs"]["spine"]
    w01 = _jread(root / "w01" / "receipt.json")["core"]
    body = w01["witness_body"]
    check_children(body)  # the actual host-written record, then the same refusals over it
    refused(body)
    assert body["upstream_calls_observed"] == {"_build_child_agent": 2, "_run_single_child": 2, "delegate_task": 1}
    assert body["transport"] == "OFFLINE_SCRIPTED_PROVIDER_BOUNDARY" and body["knobs"]["max_spawn_depth"] == 1
    assert w01["acceptance_status"].endswith("REAL_PROVIDER_ACCEPTANCE_PENDING")  # D001/D003 stay open
    # A1/A2: exact market identity, as-of cutoff and source admission with its post-cutoff refusal
    a1, a2 = spine["a1_scout"], spine["a2_research"]
    assert a1["status"] == a2["status"] == "ADMITTED" and a1["denominators"]["examined"] == 6
    assert a1["denominators"]["identity_valid"] + a1["denominators"]["identity_abstained"] == 6
    assert a2["denominators"]["target_sources_refused"] == {"SOURCE_INGESTED_AFTER_CUTOFF": 1}
    assert a2["metaculus"]["invocations"]["quality.evaluate"] == 2 and a2["sdk"]["real_network_requests"] == 0
    assert a2["sdk"]["mock_transport_requests"] == 1
    assert all(clock["ingestion_time"] <= a1["as_of"] for clock in a2["reference_clocks"].values())
    # W01 consumed exactly the A1/A2 identities and appended exactly one immutable advisory episode
    question = _jread(root / "w01" / "inputs" / "case.json")["question"]
    assert (question["market_id"], question["rule_sha256"], question["source_allowlist"], question["source_cutoff"]) == (
        a1["target"]["market_id"], a1["target"]["rule_sha256"], a2["source_allowlist"], a1["as_of"])
    assert w01["grounding_receipt_id"] == a1["grounding_receipt_id"] == spine["w01"]["grounding_receipt_id"]
    cold = AFR.load_and_verify_alpha_factory_registry(c["registry"])
    mine = [e for e in cold.snapshot.entries if e.record_id == w01["episode_id"]]
    assert cold.is_valid and len(mine) == 1 and mine[0] == cold.snapshot.entries[-1]
    assert (mine[0].record.result_state, mine[0].record.producer_type) == ("DATA_INSUFFICIENT", "OTHER_VALIDATED_ADVISORY")
    assert w01["registry_head_before"] != w01["registry_head_after"] and w01["append_status"] == "REGISTRY_APPEND_COMMITTED"
    # A3 text is never a numeric forecast; the frozen forecast is a separate independent consumer
    assert spine["forecast_diagnostic"]["is_a3_child_forecast"] is False and "p_yes" not in json.dumps(w01)
    assert spine["forecast_diagnostic"]["receipt_id"] == _jread(root / "forecast" / "receipt.json")["receipt_id"]
    assert w01["cooperation"]["cooperation"]["semantic_fact_verification"] == "NOT_AUTOMATICALLY_VERIFIED"
    assert w01["cooperation"]["cooperation"]["source_origin"] == "SOURCE_ORIGIN_UNVERIFIED"
    # native cold verify; a repeat run is idempotent and appends nothing; tampered copies refuse
    verify = _verifiers(c)["spine"]
    assert verify(root)["status"] == "VERIFIED"
    rows = cold.snapshot.total_rows
    repeat = B1A.run  # kept before the guard, which then records any fresh W01 delegation or nested producer run
    dispatched = B4T._no_dispatch(monkeypatch)
    again = repeat(c["base"] / "spine.json", c["world"]["world"]["grounding"], c["base"] / "fc.json", c["registry"], root,
                    Path(B4T.PIN))
    assert again["status"] == "IDEMPOTENT_VERIFIED" and dispatched == []
    assert AFR.load_and_verify_alpha_factory_registry(c["registry"]).snapshot.total_rows == rows  # no duplicate append

    def swap(p):
        receipt = _jread(p / "w01" / "receipt.json")
        receipt["core"]["witness_body"]["children"].reverse()
        (p / "w01" / "receipt.json").write_bytes(json.dumps(receipt).encode("utf-8"))
    refusals = {}
    for name, mutate in (("child-swap", swap),
                         ("source-bytes", lambda p: A9T._widen(p / "w01/inputs/grounding/inputs/sources/000.bin")),
                         ("cutoff", lambda p: (p / "w01/inputs/case.json").write_bytes(
                             (p / "w01/inputs/case.json").read_bytes().replace(a1["as_of"].encode(), b"2026-06-01T13:00:00Z"))),
                         ("forecast", lambda p: (p / "forecast/receipt.json").write_bytes((p / "forecast/receipt.json").read_bytes().replace(
                             b"CUTOFF_SAFE", b"CUTOFF_OPEN").replace(spine["forecast_diagnostic"]["receipt_id"].encode(),
                                                                     b"fcsteval:sha256:" + b"0" * 64)))):
        copy_dir = (tmp_path / name).resolve()
        shutil.copytree(root, copy_dir)
        mutate(copy_dir)
        got = _verdict(verify, copy_dir)
        assert got["status"] != "VERIFIED", name
        refusals[name] = got
    # observation, not a claim: the nested forecast receipt is compared as JSON, so whitespace alone is native-tolerated.
    # Raw bytes are bound by the portable envelope (R010) and by every sealed-input hash, not by this comparison.
    copy_dir = (tmp_path / "whitespace").resolve()
    shutil.copytree(root, copy_dir)
    A9T._widen(copy_dir / "forecast/receipt.json")
    whitespace = _verdict(verify, copy_dir)
    empty = (tmp_path / "empty-registry.sqlite3").resolve()
    shutil.copyfile(c["world"]["world"]["registry"], empty)  # the seeded registry without this episode
    missing = _cmd(B1A, command="verify", scratch_dir=root, registry=empty)
    assert missing["status"] != "VERIFIED"
    _frozen(c, "spine")
    _record("r002_specialists", {"witness_body": {k: v for k, v in body.items() if k != "children"},
                                 "children": [{k: v for k, v in kid_.items() if k != "summary"} for kid_ in body["children"]],
                                 "episode_id": w01["episode_id"], "a1": a1, "a2_denominators": a2["denominators"],
                                 "refusals": refusals, "missing_episode": missing,
                                 "whitespace_only_receipt_edit_observed": whitespace,
                                 "commitment_note": "HOST_RECORDED_SUMMARY_HASHES_NO_SEPARATE_PRE_REVEAL_COMMIT_PROTOCOL"})


# ------------------------------------------------------------------ R003


def test_w12_forecast_and_methods_parity(tmp_path, request, methods_run, bound_forecast):
    scratch, receipt = methods_run
    core, forecast = receipt["core"], bound_forecast[1]
    assert FMI.verify(scratch)["status"] == "VERIFIED"
    # exact native binding: the method fixture consumes one cold-verified forecast receipt with the WP170 membership
    bound = core["forecast_receipt"]
    assert bound["receipt_id"] == forecast["receipt_id"] and bound["verify_status"] == "VERIFIED"
    assert bound["wp170_status"] == "WP170_REFERENCES_VERIFIED_READ_ONLY_MEMBERSHIP_MAPPED"
    assert core["sampler"]["wp170"]["oos_release"] == "NOT_RELEASED" and core["inputs"]["outcomes_read_in_method_phase"] is False
    # denominators close: selected = scorable + not scorable; paired <= every side; missing is counted, not dropped
    score, native = core["scoring"]["denominators"], forecast["core"]["scoring"]["denominators"]
    assert (score["selected"], score["scorable"]) == (33, 32) == (native["selected"], native["scorable"])
    assert native["not_scorable"] == 1 and native["not_scorable_by_reason"] == {"UNRESOLVED": 1}
    assert score["candidate_available"] + score["candidate_missing"] == score["scorable"]
    paired = core["paired_comparison"]
    assert paired["n_paired"] == score["paired_with_all_native"] == 29 and paired["value_claim"] is False
    assert paired["lift_status"] == "INCONCLUSIVE_SYNTHETIC_LABELS_NOT_VALUE"
    # no sample is created by replaying the same frozen cases, and no outcome reached the method phase
    assert len(core["scoring"]["per_case"]) <= score["scorable"]
    # selected method origin per id: executed pinned callables, ports and blocked dependencies stay separate
    register = {r["capability"]: r for r in core["capability_register"]}
    executed = {k for k, r in register.items() if r["method_class"].startswith("UPSTREAM_CALLABLE_EXECUTED_LOCALLY")}
    ports = {k for k, r in register.items() if r["method_class"] == "SOURCE_PORT_UPSTREAM_NOT_EXECUTED"}
    blocked = {k for k, r in register.items() if r["method_class"] == "NOT_IMPLEMENTED_ZERO_FORECASTS"}
    assert executed == {"R3-12", "R3-12-SAMPLER", "R3-20", "R3-22"} and ports == {"R3-06", "R3-10-WANG"}
    assert blocked == {"R3-01", "R3-10", "R3-18"} and len(register) == 9
    assert all(register[k]["forecasts_contributed"] == 0 for k in blocked | executed)
    assert register["R3-10-WANG"]["forecasts_contributed"] == score["candidate_available"]
    assert all(r["license"] for r in register.values()) and register["R3-18"]["license"] == "NONE_DECLARED"
    # the candidate does not beat the market reference on this fixture: reported as measured, never as lift
    delta = paired["candidate_minus_market_reference_price_v1_brier"]
    assert delta["n"] == 29 and delta["significance_claim"] is False
    # wrong identity, post-outcome bytes and any byte change refuse on fresh copies
    refusals = {}
    for name, mutate in (("methods", lambda p: A9T._widen(p / "inputs" / "methods.json")),
                         ("cases", lambda p: A9T._widen(p / "inputs" / "forecast" / "frozen_cases.json")),
                         ("wp170", lambda p: A9T._widen(p / "inputs" / "forecast" / "inputs" / "wp170.sqlite3")),
                         ("score", lambda p: (p / "receipt.json").write_bytes(
                             (p / "receipt.json").read_bytes().replace(b'"n_paired": 29', b'"n_paired": 30')))):
        copy_dir = (tmp_path / name).resolve()
        shutil.copytree(scratch, copy_dir)
        mutate(copy_dir)
        assert (copy_dir / "receipt.json").read_bytes() != (scratch / "receipt.json").read_bytes() or name != "score"
        got = _verdict(FMI.verify, copy_dir)
        assert got["status"] != "VERIFIED", name
        refusals[name] = got
    foreign = json.loads((scratch / "inputs" / "methods.json").read_bytes())
    foreign["forecast_receipt_id"] = "fcsteval:sha256:" + "0" * 64
    doc = (tmp_path / "foreign.json").resolve()
    doc.write_bytes(json.dumps(foreign).encode("utf-8"))
    with pytest.raises(Exception) as excinfo:
        FMI.run(scratch / "inputs" / "forecast", doc, (tmp_path / "foreign-run").resolve())
    refusals["foreign-forecast"] = str(excinfo.value)
    assert not (tmp_path / "foreign-run" / "receipt.json").exists()
    _record("r003_methods", {"receipt_id": receipt["receipt_id"], "scoring": core["scoring"]["denominators"],
                             "forecast_denominators": native, "paired": paired, "register": core["capability_register"],
                             "refusals": refusals, "units": "BRIER_AND_LOG_LOSS_PER_CASE", "cost": "UNKNOWN_NOT_MEASURED"})
    c = chain(request)
    # the B4 forecast is another frozen forecast: the methods fixture is never joined to it
    b5a = _core(c, "b5a")
    assert b5a["forecast_binding"]["forecast_receipt_id"] != receipt["receipt_id"]
    assert b5a["forecast_binding"]["forecast_receipt_id"] == c["ev"]["forecast"]["receipt_id"] != forecast["receipt_id"]
    assert _core(c, "a9")["a8_return"]["methods_binding"] == "SEPARATE_FIXTURE_NOT_BOUND"
    target = c["ev"]["forecast"]["core"]["forecasts"]["t-cpi"]["methods"]
    assert target["independent_stratum_prior_v1"]["reason"] == "ABSTAIN_NO_TRAINING"
    assert b5a["forecast_binding"]["original_forecasts_sha256"] and b5a["accounting"]["samples"]["new_independent_samples"] == 0


# ------------------------------------------------------------------ R004


def test_w12_relations_wallet_economics_chain(tmp_path, request, monkeypatch):
    # unpinned: the point assessment refuses a wrong leg and an unbound token with no replay library involved
    world_ = X.build_b3_world(tmp_path / "unpinned-world")
    case = X.probe_case(world_)
    selected, bound = X.bind(world_, case)
    assert B3.XE.assess_point(case, bound["snapshot"], X.DECISION_NS)[2]
    assert X.stop_code(X.bind, world_, dict(case, model_id="b2-foreign"))
    assert X.stop_code(X.bind, world_, dict(case, basket_id="YES_A_YES_B"))
    absent = B3.XE.not_supplied()
    assert absent["status"] == "NOT_SUPPLIED" and set(absent.values()) == {None, "NOT_SUPPLIED"}  # never a full replay
    c = chain(request)
    b2, refused, b3 = _core(c, "b2-admitted"), _core(c, "b2-refused"), _core(c, "b3")
    # A5: real vendored constraint calls; refused, rejected and admitted all counted
    d5 = b2["a5_relations"]["denominators"]
    assert (d5["requested"], d5["selected"], d5["admitted"], d5["refused"], d5["rejected"]) == (9, 8, 2, 6, 1)
    assert d5["admitted"] + d5["refused"] == d5["selected"] and d5["selected"] + d5["rejected"] == d5["requested"]
    assert d5["check_constraint_invocations"] == 2 and d5["parity_counts"]["tradable"] == 0
    # A6: the frozen public ledger is admitted; a foreign wallet is natively refused on the same spine
    assert b2["a6_wallet"]["status"] == "ADMITTED" and refused["a6_wallet"]["status"] == "REFUSED"
    assert refused["a6_wallet"]["reason"] and refused["b1a_lineage"] == b2["b1a_lineage"]
    assert b2["a6_wallet"]["profile"]["sample_strength"]["effective_sample_size_groups"] == 0  # no skill is claimed
    # A7: exactly that B2, its admitted model, target and venue leg
    lineage, selected = b3["b2_lineage"], b3["b2_lineage"]["selected"]
    assert lineage["b2_receipt_id"] == c["ev"]["b2_receipt_id"] and lineage["target"] == b2["b1a_lineage"]["a1_target"]
    legs = [leg for p in b2["a7_pointer"] if p["model_id"] == selected["model_id"] for b in p["baskets"]
            if b["basket_id"] == selected["basket_id"] for leg in b["legs"]]
    assert selected["leg"] in legs and selected["leg"]["market_id"] == lineage["target"]["market_id"]
    role, den = b3["a7_role"], b3["a7_role"]["denominators"]
    assert role["point_mechanics_status"] == "FEASIBLE" and role["overall"] == "PARTIAL"
    assert role["economics_supported"] is False and b3["authority"]["fills_claimed"] is False
    assert b3["authority"]["paper_binding_created"] is False and den["terminal_dispositions"] == 1
    if c["replay_blocker"] is None:
        # the integrated witness: unmodified nested B2 verify, real WP167/168/172 replay, the WP173 binding refusal
        assert [n["status"] for n in c["nested"]] and all(
            n["status"] == "VERIFIED" and n["receipt_id"] == c["ev"]["b2_receipt_id"] for n in c["nested"])
        assert b3["trace"] == ["B2 cold verify", "A5 admitted model + A7 pointer leg", "REL native _venue_snapshots",
                               "execution_feasibility assess", "WP167 describe", "WP168/172 market truth",
                               "WP172 assess_executable_edge", "WP173 binding refusal"]
        replay = b3["replay_diagnostic"]
        assert replay["status"] == role["replay_status"] == "DIAGNOSTIC_ONLY_NATIVE"
        assert replay["window"]["continuity_complete"] is False and replay["source"]["provider_history"] is False
        assert replay["assessment"]["fee_cost_known"] is False and replay["assessment"]["wp173_evaluation_eligible"] is False
        assert (den["replay_attempted"], den["replay_evaluated"], den["paper_admission_refused"]) == (1, 1, 1)
        assert {"WP173_ADMISSION_REFUSED", "REPLAY_DIAGNOSTIC_ONLY_CONTINUITY_INCOMPLETE"} <= set(role["reasons"])
        assert set(b3["input_sha256"]) == {"b2", "case", "replay"}
        edge = "INTEGRATED_WITNESS_CANDIDATE_FOR_SIDE27"
        # a sealed replay file or its declared fee cannot be exchanged afterwards
        for name, member in (("replay", "inputs/replay.parquet"), ("case", "inputs/case.json")):
            copy_dir = (tmp_path / name).resolve()
            shutil.copytree(c["dirs"]["b3"], copy_dir)
            A9T._widen(copy_dir / member)
            assert _cmd(B3, command="verify", scratch_dir=copy_dir)["status"] != "VERIFIED", name
        # fabricated continuity on the same file is refused by the native replay boundary
        b3w = dict(c["world"], core=b2)
        gap_free, parquet = X.replay_case(b3w, tmp_path / "gap-free", policy="COMPLETE")
        got = _cmd(B3, command="run", b2_scratch=c["dirs"]["b2-admitted"], case=LRT._jwrite(
            tmp_path / "gap-free.json", dict(X.probe_case(b3w, b2_receipt_id=c["ev"]["b2_receipt_id"]), replay=gap_free)),
            replay_file=parquet, scratch_dir=(tmp_path / "gap-free-run").resolve())
        assert got["status"] == "STOPPED", got
    else:
        assert role["replay_status"] == "NOT_SUPPLIED" and den["replay_attempted"] == 0 and c["nested"] == []
        edge = "INCONCLUSIVE_ENVIRONMENT:" + c["replay_blocker"]
    # the wrong B2 for this case refuses: B3 never accepts a foreign receipt
    foreign = _cmd(B3, command="run", b2_scratch=c["dirs"]["b2-refused"], case=c["base"] / "b3-point.json", replay_file=None,
                   scratch_dir=(tmp_path / "foreign").resolve())
    assert foreign["status"] == "STOPPED" and not (tmp_path / "foreign" / "receipt.json").exists()
    assert _cmd(B3, command="verify", scratch_dir=c["dirs"]["b3"])["status"] == "VERIFIED"
    assert _cmd(B3, command="verify", scratch_dir=c["dirs"]["b3-point"])["status"] == "VERIFIED"
    # B4's typed A7 consumer consumed exactly this B3; without a B3 it is skipped, never invented
    second, first = _core(c, "b4-second"), _core(c, "b4-first")
    a7 = {t["role"]: t for t in second["cases"][1]["tasks"]}["A7"]
    assert (a7["status"], a7["native_status"], a7["source"]["receipt_id"]) == ("COMPLETED_CONSUMED", "PARTIAL", c["b3"]["receipt_id"])
    assert a7["projection"]["replay_status"] == role["replay_status"]
    for case_ in (first["cases"][0], second["cases"][0]):
        assert {t["role"]: t["reason"] for t in case_["tasks"]}["A7"] == "B3_NOT_SUPPLIED"
    assert second["cases"][1]["lineage"]["b2_receipt_id"] == first["cases"][0]["lineage"]["b2_receipt_id"]  # one shared PIT case
    _frozen(c, "b2-admitted", "b2-refused", "b3", "b3-point", "b4-second")
    _record("r004_economics", {"edge": edge, "b3": {k: v for k, v in c["b3"].items() if k != "dir"}, "a7_role": role,
                               "trace": b3["trace"], "a5": d5, "a6_refusal": refused["a6_wallet"]["reason"], "foreign_b2": foreign,
                               "nested_b2_verify": c["nested"], "open": ["FEE_CURRENTNESS", "BOOK_CONTINUITY", "W07_RIGHTS", "LANE_B"]})


# ------------------------------------------------------------------ R005


def role_totals(core: dict) -> dict:
    """Recount a sealed B4 receipt from its task rows; nothing is read from its own summary."""
    rows = [t for case in core["cases"] for t in case["tasks"]]
    count = lambda s: sum(t["status"] == s for t in rows)  # noqa: E731
    return {"planned_slots": len(rows), "completed_consumed": count("COMPLETED_CONSUMED"), "skipped": count("SKIPPED"),
            "refused": count("REFUSED"), "failed": count("FAILED"), "quarantined": count("QUARANTINED")}


def linked_rows(first: dict, b5a: dict, a9: dict) -> dict:
    """The nine rows of the B5-A/A9 case: original native status plus linked overlays that never add to the count."""
    case = first["cases"][0]
    rows = {t["role"]: {"task_id": t["task_id"], "status": t["status"], "reason": t["reason"], "consumer_id": t.get("consumer_id"),
                        "native_status": t.get("native_status"), "overlay": None} for t in case["tasks"]}
    _require(tuple(rows) == tuple(NR.ROLES) and len(case["tasks"]) == 9, "ROLE_ROWS_INVALID")
    ret, hand = b5a["a8_return"], a9["a9_handoff"]
    _require(ret["b4_receipt_id"] == hand["b4_receipt_id"] == a9["a8_return"]["b4_receipt_id"], "OVERLAY_B4_FOREIGN")
    _require(ret["case_id"] == hand["case_id"] == case["case_id"], "OVERLAY_CASE_FOREIGN")
    _require(ret["handoff"]["task_id"] == rows["A8"]["task_id"] and hand["task_id"] == rows["A9"]["task_id"], "OVERLAY_ROLE_SWAP")
    _require(ret["handoff"]["authorizes"] == hand["handoff"]["authorizes"] == "NOTHING", "OVERLAY_AUTHORITY")
    _require((rows["A8"]["status"], rows["A9"]["status"]) == ("SKIPPED", "SKIPPED"), "OVERLAY_DOUBLE_COUNT")
    rows["A8"]["overlay"], rows["A9"]["overlay"] = "LINKED_B5A_RETURN", "LINKED_A9_HANDOFF"
    return rows


def test_w12_multicycle_learning_improvement(tmp_path, request, monkeypatch):
    # unpinned: a real sealed campaign whose case never verified delivers nothing, and no overlay can be attached
    manifest, root, scratch = B4T._campaign(tmp_path / "refused", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    assert B4T._run(manifest, root, scratch)["status"] == "RUN_COMPLETE"
    core = B4T._receipt(scratch)["core"]
    assert role_totals(core) == {"planned_slots": 9, "completed_consumed": 0, "skipped": 9, "refused": 0, "failed": 0,
                                 "quarantined": 0}
    empty = {"b4_receipt_id": "x", "case_id": core["cases"][0]["case_id"], "handoff": {"task_id": "t", "authorizes": "NOTHING"}}
    assert _stop(linked_rows, core, {"a8_return": empty}, {"a9_handoff": dict(empty, task_id="t"),
                                                          "a8_return": {"b4_receipt_id": "y"}}) == "OVERLAY_B4_FOREIGN"
    c = chain(request)
    first, second, b5a, a9 = (_core(c, n) for n in ("b4-first", "b4-second", "b5a", "a9"))
    candidate = _jread(c["dirs"]["b5a"] / "next" / "candidate_b4" / "receipt.json")["core"]
    for core, want in ((first, (9, 6, 3)), (second, (18, 13, 5)), (candidate, (9, 4, 5))):
        got = role_totals(core)
        assert (got["planned_slots"], got["completed_consumed"], got["skipped"]) == want
        assert got["refused"] == got["failed"] == got["quarantined"] == 0
        assert {k: core["totals"][k] for k in got} == got and set(core["new_activity"].values()) == {0}
        assert core["totals"]["attempted"] == got["completed_consumed"]
    # two distinct completed native campaigns (and a third): different plan, campaign, case, task and attempt ids
    plans = [_jread(c["dirs"][n] / p / "plan.json") if p else _jread(c["dirs"][n] / "plan.json")
             for n, p in (("b4-first", ""), ("b4-second", ""), ("b5a", "next/candidate_b4"))]
    ids = [BI._plan_ids(p) for p in plans]
    assert all(len(i) >= 22 for i in ids) and not (ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2])
    # the joined DAG: exact ids, one spine, one B2, one forecast; B3 is never a B5-A input
    spine_id = _jread(c["dirs"]["spine"] / "receipt.json")["receipt_id"]
    lineages = [case["lineage"] for core in (first, second, candidate) for case in core["cases"]]
    assert {v["spine_receipt_id"] for v in lineages} == {spine_id}
    assert [v["b3_receipt_id"] for v in lineages] == [None, None, c["b3"]["receipt_id"], None]
    assert b5a["a8_return"]["b2_receipt_id"] == c["ev"]["b2_receipt_id"] == lineages[0]["receipt_id"]
    assert b5a["a8_return"]["b4_receipt_id"] == c["ev"]["b4_receipt_id"] == a9["a9_handoff"]["b4_receipt_id"]
    assert a9["a8_return"]["b5a_receipt_id"] == c["b5a"]["receipt_id"]
    rows = linked_rows(first, b5a, a9)
    assert {r: v["status"] for r, v in rows.items()} == dict(
        {"A%d" % i: "COMPLETED_CONSUMED" for i in range(1, 7)}, A7="SKIPPED", A8="SKIPPED", A9="SKIPPED")
    assert [r for r in rows if rows[r]["overlay"]] == ["A8", "A9"]
    assert (rows["A8"]["reason"], rows["A9"]["reason"]) == ("W09_PENDING", "W10_PENDING")  # history is not rewritten
    for mutate, code in (
            (lambda f, b, a: b["a8_return"].update(b4_receipt_id=LRT.FAKE_B4), "OVERLAY_B4_FOREIGN"),
            (lambda f, b, a: a["a9_handoff"].update(case_id="x"), "OVERLAY_CASE_FOREIGN"),
            (lambda f, b, a: a["a9_handoff"].update(task_id=rows["A8"]["task_id"]), "OVERLAY_ROLE_SWAP"),
            (lambda f, b, a: a["a9_handoff"]["handoff"].update(authorizes="RELEASE"), "OVERLAY_AUTHORITY"),
            (lambda f, b, a: f["cases"][0]["tasks"][8].update(status="COMPLETED_CONSUMED"), "OVERLAY_DOUBLE_COUNT"),
            (lambda f, b, a: f["cases"][0]["tasks"].pop(), "ROLE_ROWS_INVALID")):
        args = copy.deepcopy([first, b5a, a9])
        mutate(*args)
        assert _stop(linked_rows, *args) == code
    # prerequisites: each consumed task depends on consumers of this very case
    for core in (first, second, candidate):
        for case in core["cases"]:
            known = {t["consumer_id"] for t in case["tasks"] if t["status"] == "COMPLETED_CONSUMED"}
            assert all(set(t["dependencies"]) <= known for t in case["tasks"] if t["status"] == "COMPLETED_CONSUMED")
    # A8: forecasts frozen before the later synthetic outcome; reviewed v1/v2/v3; only the candidate is executed
    champion, cand, rollback = b5a["decisions"]
    assert [d["execution"] for d in b5a["decisions"]] == ["PLANNED_ONLY", "EXECUTED_NATIVE_B4", "PLANNED_ONLY"]
    assert champion["plan"] == rollback["plan"] != cand["plan"] and len({d["decision_id"] for d in b5a["decisions"]}) == 3
    assert b5a["comparison"]["rollback_restores_champion_plan"] is True and cand["plan"]["plan_id"] == candidate["plan_id"]
    assert c["routing"]["policies"][2]["restores_policy_id"] == LR.ident("policy", c["routing"]["policies"][0])
    samples = b5a["accounting"]["samples"]
    assert (samples["selected"], samples["scorable"], samples["paired"]) == (1, 1, 0)
    assert samples["new_forecasts"] == samples["new_independent_samples"] == 0
    assert b5a["claims"]["forecast_improved"] is False and b5a["accounting"]["prior_b4"]["status"] == "UNCHANGED_HISTORICAL_DENOMINATOR"
    # A9: the actual engineering packet, six lanes, one advisory candidate, pending intake authorizing nothing
    proposal = a9["proposal"]
    assert len(proposal["lane_outcomes"]) == 6 and list(proposal["lane_outcomes"].values()).count("CANDIDATE") == 1
    assert {"NO_CHANGE", "REQUEST_FOR_EVIDENCE"} <= set(proposal["lane_outcomes"].values())
    assert (proposal["authorizes"], proposal["applies_changes"], proposal["status"]) == ("NOTHING", False, "PENDING_SIDE27_REVIEW")
    assert proposal["candidate_decision"]["kind"] == "UNPINNED_REGRESSION_GUARD"
    out = (tmp_path / "intake.json").resolve()
    got = _cmd(A9, command="intake", a9_scratch=c["dirs"]["a9"], expected_receipt=c["a9"]["receipt_id"],
               expected_proposal=c["a9"]["proposal_id"], out=out)
    assert (got["status"], got["review_status"], got["authorizes"]) == ("INTAKE_RECORDED", "PENDING_SIDE27_REVIEW", "NOTHING")
    assert _cmd(A9, command="intake", a9_scratch=c["dirs"]["a9"], expected_receipt=c["a9"]["receipt_id"],
                expected_proposal="a9proposal:sha256:" + "0" * 64, out=(tmp_path / "bad.json").resolve())["status"] == "STOPPED"
    # a foreign reviewer or policy, a duplicated key or an unreviewed decision refuses before any successor runs
    dispatched = B4T._no_dispatch(monkeypatch)
    for name, change in (
            ("reviewer", lambda r: r["reviews"][0].update(reviewer={"kind": LR.REVIEWER_KIND, "id": "claude"})),
            ("self", lambda r: r["reviews"][0]["reviewer"].update(kind="SELF")),
            ("policy", lambda r: r["policies"][1].update(prior_policy_id="b5apolicy:sha256:" + "0" * 64)),
            ("rollback", lambda r: r["policies"][2].update(restores_policy_id=LR.ident("policy", c["routing"]["policies"][1]))),
            ("same-key", lambda r: r["reviews"][1].update(next_decision_key=r["reviews"][0]["next_decision_key"]))):
        bad = copy.deepcopy(c["routing"])
        change(bad)
        result, where = LRT.b5(tmp_path / name, c["ev"], c["dirs"]["methods"], bad, c["expected"])
        assert result["status"] == "STOPPED" and not (where / "receipt.json").exists(), name
    result, _ = LRT.b5(tmp_path / "unexpected", c["ev"], c["dirs"]["methods"], c["routing"], c["expected"][:1])
    assert result["status"] == "STOPPED"
    # cold verification of every tree: zero new dispatch, forecast or sample, and no byte or directory changes
    cold = {name: check(c["dirs"][name]) for name, check in _verifiers(c).items()}
    assert {v["status"] for v in cold.values()} == {"VERIFIED"} and dispatched == []
    assert all(v.get("network_attempts", 0) == 0 for v in cold.values())
    _frozen(c)
    tasks = {name: [{"slot": case["slot"] if "slot" in case else i, "case_id": case["case_id"], "role": t["role"],
                     "task_id": t["task_id"], "status": t["status"], "reason": t["reason"], "native_status": t.get("native_status"),
                     "consumer_id": t.get("consumer_id"), "attempt_id": t.get("attempt_id"), "source": t.get("source")}
                    for i, case in enumerate(core["cases"]) for t in case["tasks"]]
             for name, core in (("b4-first", first), ("b4-second", second), ("b5a-candidate", candidate))}
    _record("r005_roles", {"tasks": tasks, "totals": {"b4-first": role_totals(first), "b4-second": role_totals(second),
                                                     "b5a-candidate": role_totals(candidate)},
                           "linked": rows, "lineages": lineages, "decisions": b5a["decisions"], "samples": samples,
                           "lanes": proposal["lane_outcomes"], "intake": _jread(out), "cold_verify": cold, "a9": c["a9"],
                           "b5a": c["b5a"]})


# ------------------------------------------------------------------ R006


def test_w12_interruption_and_effect_boundary(tmp_path, request, monkeypatch):
    out, ledger = (tmp_path / "out").resolve(), {}
    out.mkdir()
    # a real child process is killed at the persistence seam: the writer lock stays, nothing is inferred or stolen
    manifest, root, locked = B4T._campaign(tmp_path / "locked", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    assert A9T._kill("after", 1, manifest, root, locked) == 9
    before = _witness(locked)
    got, record = A9T._inspect(locked, "B4", out / "locked.json")
    assert record["classification"] == "WRITER_MAY_BE_ACTIVE"
    assert record["death_witness"] == "NONE_LOCK_AGE_AND_HASH_NEVER_PROVE_DEATH"
    assert A9T._recover(locked, "B4", out / "locked.json", got)["reason_code"] == "RECOVERY_NOT_PERMITTED"
    assert B4T._resume(locked)["reason_code"] == "WRITER_LOCK_PRESENT" and _witness(locked) == before
    ledger["locked"] = record
    os.unlink(locked / B4.LOCK)  # the operator's act, never the tool's
    got, record = A9T._inspect(locked, "B4", out / "unlocked.json")
    done = A9T._recover(locked, "B4", out / "unlocked.json", got)
    assert (done["status"], done["native_status"]) == ("RECOVERED", "RESUMED_COMPLETE")
    core = B4T._receipt(locked)["core"]
    assert core["cases"][0]["verify"]["status"] == "QUARANTINED"  # the unknown attempt is quarantined, never retried
    assert [t[0] for t in B4T._types(locked)].count("CASE_VERIFY_STARTED") == 1
    assert role_totals(core)["completed_consumed"] == 0 and B4T._verify(locked)["status"] == "VERIFIED"
    ledger["resumed"] = done
    # torn: only one explicit fixture grant, bound to exact bytes, layout, plan and destination, may continue distinctly
    manifest, root, torn = B4T._campaign(tmp_path / "torn", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    assert A9T._kill("torn", 2, manifest, root, torn) == 9
    os.unlink(torn / B4.LOCK)
    before = _witness(torn)
    got, record = A9T._inspect(torn, "B4", out / "torn.json")
    assert (record["classification"], record["allowed_next"]) == ("TORN_UNCERTAIN", "DISTINCT_NEXT_CYCLE_ONLY")
    assert A9T._recover(torn, "B4", out / "torn.json", got)["reason_code"] == "NEXT_PLAN_AUTHORITY_MISSING"
    nxt = (tmp_path / "next.json").resolve()
    nxt.write_bytes(json.dumps({"schema_id": NR.MANIFEST_SCHEMA, "cases": [
        {"source_kind": "B2", "receipt_id": B4T.FAKE_B2, "route": "SOURCE_REVIEW"}]}).encode("utf-8"))
    dest, claim = (tmp_path / "next").resolve(), torn.parent / (torn.name + A9.CLAIM_SUFFIX)
    auth, auth_id = A9T._authorization(tmp_path, record, torn, nxt, root, dest)
    runs, real_run, real_write = [], B4.run, B4._write_new
    monkeypatch.setattr(B4, "run", lambda *a: (runs.append(a), real_run(*a))[1])
    go = lambda **kw: A9T._recover(torn, "B4", out / "torn.json", got, **dict(dict(  # noqa: E731
        manifest=nxt, evidence=root, authorization=auth, expected_authorization=auth_id, next_scratch=dest), **kw))
    for name, over in (("foreign", {"authorizer": {"kind": BI.REVIEWER_KIND, "id": "claude"}}),
                       ("stale", {"prior_state_sha256": "0" * 64}), ("layout", {"evidence_layout_sha256": "0" * 64}),
                       ("other-dest", {"destination_path_sha256": "0" * 64})):
        bad, bad_id = A9T._authorization(tmp_path, record, torn, nxt, root, dest, **over)
        assert go(authorization=bad, expected_authorization=bad_id)["status"] == "STOPPED", name
    assert go(authorization=None)["reason_code"] == "NEXT_PLAN_AUTHORITY_MISSING"
    assert runs == [] and not claim.exists() and not dest.exists() and _witness(torn) == before
    res = go()
    assert (res["status"], res["action"]) == ("RECOVERED", "DISTINCT_NEXT_CYCLE") and len(runs) == 1
    assert res["distinct"]["shared_ids"] == res["distinct"]["new_forecasts"] == res["distinct"]["new_samples"] == 0
    assert B4T._verify(dest)["receipt_id"] == res["receipt_id"]
    claimed, sealed = claim.read_bytes(), _witness(dest)
    for where in (dest, (tmp_path / "elsewhere").resolve()):
        assert go(next_scratch=where)["reason_code"] == "NEXT_CYCLE_ALREADY_CLAIMED"
    assert len(runs) == 1 and claim.read_bytes() == claimed and _witness(dest) == sealed and _witness(torn) == before
    assert not BI._plan_ids(_jread(torn / "plan.json")) & BI._plan_ids(_jread(dest / "plan.json"))
    ledger["continuation"] = {k: v for k, v in res.items()}
    # the F03 boundary (a late writer after the durable claim): zero native calls and the claim stays consumed. The
    # full 2x4 matrix is the existing native node; this is one link between it and this run's own bytes.
    manifest, root, late = B4T._campaign(tmp_path / "late", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    assert A9T._kill("torn", 2, manifest, root, late) == 9
    os.unlink(late / B4.LOCK)
    kept = _witness(late)
    got, record = A9T._inspect(late, "B4", out / "late.json")
    late_claim, late_dest = late.parent / (late.name + A9.CLAIM_SUFFIX), (tmp_path / "late" / "next").resolve()
    auth, auth_id = A9T._authorization(tmp_path / "late", record, late, nxt, root, late_dest)
    runs.clear()

    def write_then_lock(path, data):
        result = real_write(path, data)
        if Path(path) == late_claim:
            (late / B4.LOCK).write_bytes(b"late writer")
        return result
    monkeypatch.setattr(B4, "_write_new", write_then_lock)
    args = dict(manifest=nxt, evidence=root, authorization=auth, expected_authorization=auth_id, next_scratch=late_dest)
    refused = A9T._recover(late, "B4", out / "late.json", got, **args)
    monkeypatch.setattr(B4, "_write_new", real_write)
    assert refused["status"] == "STOPPED" and runs == [] and late_claim.exists() and not late_dest.exists()
    (late / B4.LOCK).unlink()
    assert A9T._recover(late, "B4", out / "late.json", got, **args)["reason_code"] == "NEXT_CYCLE_ALREADY_CLAIMED"
    assert runs == [] and _witness(late) == kept
    ledger["late_writer"] = refused
    monkeypatch.undo()
    _record("r006_recovery_unpinned", ledger)
    target = os.environ.get("W12_EVIDENCE_DIR")
    if target and B4T.PIN:
        for name in ("locked", "torn", "late", "next", "out"):
            shutil.copytree(tmp_path / name, Path(target).resolve() / "recovery" / name)
        shutil.copyfile(claim, Path(target).resolve() / "recovery" / claim.name)
    c = chain(request)
    # the same kill inside a real case: the in-flight role is quarantined and only independent work continues
    manifest, root, real = B4T._campaign(tmp_path / "real", [(c["dirs"]["b2-admitted"], "B2", c["ev"]["b2_receipt_id"],
                                                             "FULL_SHARED_CASE")])
    dispatched = B4T._no_dispatch(monkeypatch)
    assert A9T._kill("after", 3, manifest, root, real, pin=True) == 9
    journal = {p.name: p.read_bytes() for p in (real / "journal").iterdir()}
    assert len(journal) == 3 and B4T._types(real)[-1][0] == "ROLE_STARTED"
    os.unlink(real / B4.LOCK)
    assert B4T._resume(real)["status"] == "RESUMED_COMPLETE" and dispatched == []
    core = B4T._receipt(real)["core"]
    states = {t["role"]: t["status"] for t in core["cases"][0]["tasks"]}
    assert states["A1"] == "QUARANTINED" and "COMPLETED_CONSUMED" not in {states[r] for r in NR.ROLES
                                                                           if "A1" in NR.PREREQUISITES[r]}
    assert role_totals(core)["quarantined"] == 1 and sum(role_totals(core)[k] for k in (
        "completed_consumed", "skipped", "refused", "failed", "quarantined")) == 9
    assert all((real / "journal" / name).read_bytes() == data for name, data in journal.items())
    assert B4T._verify(real)["status"] == "VERIFIED"
    # sealed evidence inspects as sealed and is only read
    got, record = A9T._inspect(c["dirs"]["b4-first"], "B4", out / "sealed.json")
    assert record["classification"] == "SEALED_VERIFIED"
    _frozen(c, "b4-first", "b5a", "a9", "b2-admitted")
    _record("r006_recovery_pinned", {"states": states, "totals": role_totals(core), "sealed": record})
    if target:
        shutil.copytree(real, Path(target).resolve() / "recovery" / "real-killed")


# ------------------------------------------------------------------ R007

# existing deterministic fixture nodes of the protected interfaces (no account, credential, order or network effect)
PROTECTED_NODES = (
    "tests/execution_gateway/test_gateway.py::test_mutation_attempt_idempotency_and_no_blind_retry",
    "tests/execution_gateway/test_gateway.py::test_ambiguous_mutation_stream_gap_and_foreign_state_reconcile_or_block",
    "tests/execution_gateway/test_store_recovery.py::test_store_restart_hash_chain_and_disabled_state_fail_closed",
    "tests/execution_gateway/test_gate_b.py::test_gate_c_permit_is_unconstructable",
    "tests/execution_gateway/test_gate_b.py::test_restart_never_resends_started_without_result",
    "tests/execution_gateway/test_gate_c.py::test_every_live_risk_cap_and_reduce_only_boundary",
    "tests/execution_gateway/test_gate_c.py::test_arm_is_single_use_head_bound_and_restart_disabled",
    "tests/execution_gateway/test_gate_c.py::test_authoritative_reconciliation_and_restart_blocking",
    "tests/execution_gateway/test_live_orch.py::test_hard_risk_guards_independently_fail_closed",
    "tests/execution_gateway/test_live_orch.py::test_passive_partial_fill_then_cancel_keeps_matched_fill",
    "tests/paper_trading/test_engine.py::test_pause_and_kill_controls_fail_closed_and_kill_is_terminal",
    "tests/paper_trading/test_engine.py::test_order_lifecycle_idempotency_partial_fill_cancel_and_expiry",
    "tests/paper_trading/test_models.py::test_binding_requires_exact_eligible_wp172_assessment",
    "tests/paper_trading/test_risk_accounting.py::test_every_paper_risk_limit_denies_before_open",
    "tests/paper_trading/test_store_recovery.py::test_restart_replays_exact_state_and_corruption_blocks_reconciliation",
    "tests/research_runtime/executable_edge/test_evaluator.py::test_aggressive_depth_fee_latency_and_partial_fill",
    "tests/research_runtime/executable_edge/test_evaluator.py::test_positive_gross_edge_overwhelmed_by_cost_or_threshold_fails",
    "tests/research_runtime/executable_edge/test_wp170_integration.py::test_reused_null_mismatch_and_unknown_fee_never_promote",
)


def test_w12_readside_and_protected_interfaces(tmp_path, request):
    # protected interfaces: separately passing fixture nodes, run unmodified in one child without the pin
    proc = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rA", "--tb=short",
                           "--basetemp=" + str((tmp_path / "nodes").resolve()), *PROTECTED_NODES],
                          cwd=REPO_ROOT, env=A9T._env(), capture_output=True, timeout=1800)
    text = proc.stdout.decode("utf-8", "replace")
    passed = {line.split()[1] for line in text.splitlines() if line.startswith("PASSED ")}
    assert proc.returncode == 0 and set(PROTECTED_NODES) <= passed, text[-3000:]
    _record("r007_protected_nodes", {"nodes": list(PROTECTED_NODES), "exit": proc.returncode, "passed": len(PROTECTED_NODES),
                                     "summary": text.strip().splitlines()[-1], "skipped": 0,
                                     "link": "SEPARATELY_PROVEN_NOT_CONNECTED_TO_THE_RESEARCH_CHAIN"})
    # the read side, unpinned: no configuration means no route; an invalid pin is the closed 503
    default = OPST._agent_app(None, None)
    assert OPST._get(default, OPST.AGENT_ROUTE)[0] == 404 and len(OPST._domain(default)) == 31
    bogus, digest = OPST._agent_file(tmp_path, "bogus.json", b"{}")
    assert OPST._get(OPST._agent_app(bogus, digest), OPST.AGENT_ROUTE) == OPST.UNAVAILABLE
    c = chain(request)
    eng, d = A9T.engineering(), c["dirs"]
    intake = (tmp_path / "intake.json").resolve()
    got = _cmd(A9, command="intake", a9_scratch=d["a9"], expected_receipt=c["a9"]["receipt_id"],
               expected_proposal=c["a9"]["proposal_id"], out=intake)
    manifest, root, torn = B4T._campaign(tmp_path / "torn", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    assert A9T._kill("torn", 2, manifest, root, torn) == 9
    os.unlink(torn / B4.LOCK)
    ins, record = A9T._inspect(torn, "B4", (tmp_path / "torn.json").resolve())
    out = (tmp_path / "proj.json").resolve()
    values = dict(command="export", b4_scratch=[d["b4-first"], d["b4-second"]], expected_b4_receipt=[
        _jread(d[n] / "receipt.json")["receipt_id"] for n in ("b4-first", "b4-second")], a9_scratch=d["a9"],
        expected_a9_receipt=c["a9"]["receipt_id"], intake=intake, expected_intake=got["intake_id"],
        inspection=[(tmp_path / "torn.json").resolve()], expected_inspection=[ins["inspection_id"]], inspection_target=[torn],
        release_head=eng["release"], out=out)
    exported = _cmd(A9, **values)
    assert exported["status"] == "EXPORTED", exported
    data = out.read_bytes()
    app = OPST._agent_app(out, exported["projection_sha256"])
    status, body = OPST._get(app, OPST.AGENT_ROUTE)
    projection = json.loads(data)
    assert status == 200 and body["projection"] == projection and _sha(data) == exported["projection_sha256"]
    # the served denominators equal a recount of the native receipts: 27 slots, 19 consumed, overlays never added
    receipts = [_core(c, n) for n in ("b4-first", "b4-second")]
    total = {k: sum(role_totals(r)[k] for r in receipts) for k in role_totals(receipts[0])}
    assert len(projection["cases"]) == 3 and (total["planned_slots"], total["completed_consumed"], total["skipped"]) == (27, 19, 8)
    flat = json.dumps(projection)
    for receipt_id in (*values["expected_b4_receipt"], c["a9"]["receipt_id"], c["b5a"]["receipt_id"], got["intake_id"],
                       ins["inspection_id"]):
        assert receipt_id in flat, receipt_id
    assert [r["classification"] for r in projection["recovery"]] == ["TORN_UNCERTAIN"]
    assert set(projection["authority"].values()) <= {True, False, 0, "NONE"} and "NONE" in projection["authority"].values()
    assert "UNKNOWN" in flat and str(tmp_path) not in flat and "Synthetic research claim." not in flat
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert OPST._method(app, OPST.AGENT_ROUTE, method) == 405
    assert OPST._get(app, OPST.AGENT_ROUTE + "?sha256=" + "0" * 64)[0] == 400
    assert set(OPST._domain(app)) - set(OPST._domain(default)) == {OPST.AGENT_ROUTE}
    # wrong pin, changed bytes, a forged counter (rehashed under the true pin) and a missing file are all unavailable
    assert OPST._get(OPST._agent_app(out, "0" * 64), OPST.AGENT_ROUTE) == OPST.UNAVAILABLE
    forged = copy.deepcopy(projection)
    forged["cases"] = forged["cases"][:2]
    for name, raw, pin in (("bytes", data + b" ", exported["projection_sha256"]),
                           ("forged-own-pin", OPST._rehash(forged), None),
                           ("forged-true-pin", OPST._rehash(forged), exported["projection_sha256"])):
        path, own = OPST._agent_file(tmp_path, name + ".json", raw)
        result = OPST._get(OPST._agent_app(path, pin or own), OPST.AGENT_ROUTE)
        assert result == OPST.UNAVAILABLE, name
    # a missing nested link refuses to export at all
    for name, over in (("foreign-a9", {"expected_a9_receipt": "a9receipt:sha256:" + "0" * 64}),
                       ("unlinked-b4", {"b4_scratch": [d["b4-second"]], "expected_b4_receipt": values["expected_b4_receipt"][1:]}),
                       ("stale-head", {"release_head": "0" * 40}),
                       ("foreign-inspection", {"expected_inspection": ["a9inspection:sha256:" + "0" * 64]})):
        bad = _cmd(A9, **dict(values, out=(tmp_path / (name + ".json")).resolve(), **over))
        assert bad["status"] == "STOPPED" and not (tmp_path / (name + ".json")).exists(), name
    _frozen(c)
    _record("r007_readside", {"export": exported, "totals": total, "recovery": projection["recovery"], "intake": got})
    target = os.environ.get("W12_EVIDENCE_DIR")
    if target:
        for path in (out, intake, tmp_path / "torn.json"):
            (Path(target).resolve() / "readside").mkdir(exist_ok=True)
            shutil.copyfile(path, Path(target).resolve() / "readside" / path.name)


# ------------------------------------------------------------------ R008

GRADES = ("UPSTREAM_CALLABLE_EXECUTED_OFFLINE", "UPSTREAM_LOCAL_EXECUTION_GOLDEN_PINNED", "NATIVE_ONLY_CONSUMED_OFFLINE",
          "NATIVE_SEPARATE_NOT_LINKED", "CONCEPT_OR_STATIC_ONLY", "PROVIDER_OR_RIGHTS_BLOCKED", "LANE_B_SEPARATE")
_UP, _GOLD, _NATIVE, _SEP, _CONCEPT, _BLOCKED, _LANE_B = GRADES
_AR = "src/data_layer/analytical_research/"
_B1, _B2N = _AR + "source_forecast_spine.py", _AR + "relation_wallet_spine.py"
_FMI, _B4N = _AR + "forecast_methods_integration.py", _AR + "nine_role_coordination.py"
_T = "tests/tools/alpha/test_run_"
_TB1, _TB2, _TFM = (_T + "source_forecast_spine.py::test_bound_a1_a2_packet_consumed_by_existing_w01",
                    _T + "relation_wallet_spine.py::test_b2_real_rel_oracle_native_consumption",
                    _T + "forecast_methods_integration.py::test_native_evaluator_consumes_method_probability_opt_in")
# id: (grade, native producer, actual consumer, test node, ADOPT LOOP recommendation, exact missing proof, closure candidate)
DISPOSITIONS = {
    "R3-01": (_BLOCKED, None, None, None, "DEFER", "ForecastBot dependency closure and a bounded model grant",
              "run the pinned ForecastBot producer once under an approved provider grant"),
    "R3-01-SOURCE_ARCHIVE": (_UP, _B1 + "::research", _B4N + "::consume(A2)", _TB1, "KEEP",
                             "real archived source bytes with rights; capture_url network path never run",
                             "one rights-cleared source captured and replayed through the same leaf"),
    "R3-02": (_NATIVE, _AR + "source_grounding.py::rank_markets", _B4N + "::consume(A1)", _TB1, "ADAPT",
              "at least 30 valid labeled cases; original Chroma retrieval never executed",
              "owner equivalence decision on the BM25 adaptation, or a labeled benchmark"),
    "R3-03": (_UP, _B2N + "::relations", _AR + "execution_economics_spine.py::select_leg", _TB2, "KEEP",
              "real-world verified relation (0 today); formal resolver", "one resolver-backed relation case"),
    "R3-03-FEES": (_UP, _B2N + "::relations", _AR + "execution_economics_spine.py::assess_point", _TB2, "KEEP",
                   "current venue fee schedule witness", "one dated public fee schedule snapshot under an approved grant"),
    "R3-04": (_NATIVE, _AR + "related_market.py", _B2N + "::relations", _TB2, "DEFER",
              "Kairos settlement source and rights; upstream comparator not executed", "owner non-adoption or rights decision"),
    "R3-05": (_UP, "tools/alpha/run_hermes_delegated_specialists.py::run", _B4N + "::consume(A3,A4)", _TB1, "CONNECT",
              "real provider profile and model-driven children (scripted boundary only)",
              "S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE, separately granted"),
    "R3-05-CITATIONS": (_NATIVE, "tools/alpha/run_hermes_delegated_specialists.py::derive", _B4N + "::consume(A4)", _TB1, "ADAPT",
                        "semantic truth of citations; genuine child origin under a provider", "same real W01 acceptance run"),
    "R3-06": (_NATIVE, _FMI, _AR + "forecast_evaluation.py::score_one", _TFM, "ADAPT",
              "upstream Benchmarker never executed (source port, LGPL-3.0)", "owner equivalence decision on the port"),
    "R3-07": (_BLOCKED, None, None, None, "DEFER", "PMXT source rights, version and caps", "owner rights decision"),
    "R3-07-ROUTER": (_BLOCKED, None, None, None, "DEFER", "PMXT Router call grant", "owner rights decision"),
    "R3-08": (_BLOCKED, None, None, None, "DEFER", "Agent-Reach channel, retention and rate rights", "owner rights decision"),
    "R3-09": (_BLOCKED, None, None, None, "DEFER", "Synpath history rights and real coverage (W07)", "owner W07 decision"),
    "R3-09-BOOK_GAPS": (_BLOCKED, None, None, None, "DEFER", "Synpath continuity rights; upstream BookGap never invoked",
                        "owner W07 decision"),
    "R3-10": (_BLOCKED, None, None, None, "DEFER", "odds vendor access and data", "owner vendor decision or non-adoption"),
    "R3-10-WANG": (_NATIVE, _FMI, _AR + "forecast_evaluation.py::score_diagnostic_candidate", _TFM, "ADAPT",
                   "upstream estimate_mle needs an absent dependency; port parity only, separate fixture",
                   "owner equivalence decision on the port"),
    "R3-11": (_NATIVE, _AR + "related_market.py", _B2N + "::relations", _TB2, "DEFER",
              "upstream implication extractor (model calls) not executed", "owner equivalence or a bounded model grant"),
    "R3-12": (_GOLD, _FMI, "src/data_layer/analytical_research/experiment_os.py::TemporalSplitManifest", _TFM, "KEEP",
              "real cohort; separate fixture, not the B4 forecast", "bind the sampler to one real frozen cohort"),
    "R3-12-SAMPLER": (_GOLD, _FMI, "src/data_layer/analytical_research/experiment_os.py::TemporalSplitManifest", _TFM, "KEEP",
                      "real cohort; separate fixture, not the B4 forecast", "bind the sampler to one real frozen cohort"),
    "R3-13": (_BLOCKED, None, None, None, "DEFER", "LSE macro license, schema and rate", "owner rights decision"),
    "R3-14": (_BLOCKED, None, None, None, "DEFER", "historical trades dataset license and retention (schema read only)",
              "owner rights decision"),
    "R3-15": (_LANE_B, None, None, None, "DEFER", "an accepted Lane B fill-calibration artifact", "Lane B owner handoff"),
    "R3-16": (_LANE_B, None, None, None, "DEFER", "an accepted Lane B maker-fill artifact", "Lane B owner handoff"),
    "R3-17": (_LANE_B, None, None, None, "DEFER", "an accepted Lane B quoting artifact", "Lane B owner handoff"),
    "R3-18": (_BLOCKED, None, None, None, "DEFER", "no declared license; provider dependencies", "owner non-adoption decision"),
    "R3-19": (_NATIVE, _AR + "related_market.py", _B2N + "::relations", _TB2, "DEFER",
              "upstream tri-state matcher not executed", "owner equivalence decision on the native tri-state"),
    "R3-20": (_GOLD, _FMI, _AR + "forecast_evaluation.py::score_one", _TFM, "KEEP",
              "owner acceptance of the metric parity (unused upstream imports stubbed)", "owner parity decision"),
    "R3-21": (_CONCEPT, None, None, None, "KEEP", "upstream server never installed or invoked", "owner concept-only decision"),
    "R3-22": (_GOLD, _FMI, _AR + "forecast_evaluation.py::score_one", _TFM, "KEEP",
              "owner acceptance of the metric parity (GPL-3.0, never vendored)", "owner parity and license decision"),
    "R3-23": (_UP, _B1 + "::research", _B4N + "::consume(A2)", _TB1, "KEEP",
              "public network response (mock transport only)", "one approved public read with the same typed page"),
    "R3-24": (_CONCEPT, None, None, None, "DEFER", "TypeScript SDK never executed; need not established",
              "owner non-adoption decision"),
    "R3-25": (_CONCEPT, None, None, None, "ADAPT", "no stream client; static inspection only", "owner vocabulary-only decision"),
    "R3-26": (_LANE_B, None, None, None, "DEFER", "an accepted Lane B replay artifact", "Lane B owner handoff"),
    "R3-27": (_SEP, _AR + "public_market_contract_parity.py", None,
              "tests/tools/alpha/test_public_market_contract_parity.py", "CONNECT",
              "identity vectors exist natively but no consumer reads them in this chain", "a read-only A1 consumer of the vectors"),
    "R3-28": (_BLOCKED, None, None, None, "DEFER", "Kalshi terms and source", "owner rights decision"),
    "R3-29": (_CONCEPT, None, None, None, "KEEP", "upstream enum never imported; native closed states only",
              "owner concept-only decision"),
}


def observed_calls(c: dict) -> dict:
    """Per id, the value a sealed receipt of this run records for the original method (never a source import)."""
    spine, b2, b3, m = _core(c, "spine"), _core(c, "b2-admitted"), _core(c, "b3"), _core(c, "methods")
    body = _jread(c["dirs"]["spine"] / "w01" / "receipt.json")["core"]
    out = {"R3-01-SOURCE_ARCHIVE": {"quality.evaluate": spine["a2_research"]["metaculus"]["invocations"]["quality.evaluate"]},
           "R3-02": {"native_rank": spine["capability_touched"]["R3-02"]},
           "R3-05": body["witness_body"]["upstream_calls_observed"],
           "R3-05-CITATIONS": {"claims": body["cooperation"]["cooperation"]["claim_status_counts"]},
           "R3-23": {"PublicClient.search": spine["a2_research"]["sdk"]["mock_transport_requests"]}}
    for key, row in b2["capability"]["touched"].items():
        out[key] = {"call": row["call"], "status": row["status"], "license": row["license"]}
    for key, row in b3["capability_ledger"]["touched"].items():
        out.setdefault(key, {"call": row["call"], "status": row["status"]})
    for row in m["capability_register"]:
        out[row["capability"]] = {"method_class": row["method_class"], "license": row["license"], "cause": row["cause"]}
    for key, row in _core(c, "a9")["capability"]["rows"].items():
        if "upstream_invoked" in row:
            out.setdefault(key, {"upstream_invoked": row["upstream_invoked"]})
    return out


def check_row(row: dict, matrix: dict, observed: dict) -> None:
    """One disposition row: frozen status kept, grade supported by a recorded call, and no acceptance by the executor."""
    _require(row["status_at_plan"] == matrix["capability_status_at_plan"] and row["pinned_commit"] == matrix["pinned_commit"]
             and row["original_repo"] == matrix["original_repo"], "FROZEN_STATUS_MISMATCH")
    _require(row["grade"] in GRADES and row["recommendation"] in ("KEEP", "CONNECT", "ADAPT", "DEFER", "REJECT"), "ROW_ENUM")
    _require(row["owner_disposition"] == "PENDING" or bool(row["owner_reference"]), "OWNER_EXCEPTION_WITHOUT_REFERENCE")
    _require(row["owner_disposition"] == "PENDING" and row["operational_status"] == "NOT_OPERATIONALLY_ACCEPTED"
             and row["independent_review"] == "PENDING_SIDE27", "UNSUPPORTED_UPGRADE")
    _require(bool(row["missing_proof"]) and bool(row["closure_candidate"]), "OPEN_ROW_WITHOUT_NEED")
    seen = observed.get(row["capability_id"])
    linked = row["grade"] in (_UP, _GOLD, _NATIVE)
    _require(linked == bool(row["producer"] and row["consumer"] and row["test"]), "LINK_INCOMPLETE_OR_INVENTED")
    if row["grade"] == _UP:
        counts = [v for v in (seen or {}).values() if type(v) is int]
        _require(bool(counts) and all(v > 0 for v in counts) or (seen or {}).get("call") == "TRUE_VENDORED_UPSTREAM_CALL",
                 "METHOD_NOT_INVOKED")
    elif row["grade"] == _GOLD:
        _require(str((seen or {}).get("method_class")).startswith("UPSTREAM_CALLABLE_EXECUTED_LOCALLY"), "METHOD_NOT_INVOKED")
    elif row["grade"] == _NATIVE:
        _require(bool(seen), "NATIVE_CONSUMPTION_NOT_OBSERVED")
    elif seen:
        _require(not any(type(v) is int and v is not False and v > 0 for v in seen.values())
                 and seen.get("call") != "TRUE_VENDORED_UPSTREAM_CALL", "OBSERVED_CALL_UNDERSTATED")


def build_ledger(matrix: list, dispositions: dict) -> list:
    ids = [r["capability_id"] for r in matrix]
    _require(len(ids) == len(set(ids)) == 36, "CAPABILITY_ID_DUPLICATE_OR_MISSING")
    _require(set(ids) == set(dispositions), "DISPOSITION_ID_MISMATCH")
    keys = ("grade", "producer", "consumer", "test", "recommendation", "missing_proof", "closure_candidate")
    return [dict(zip(keys, dispositions[r["capability_id"]]), capability_id=r["capability_id"], original_repo=r["original_repo"],
                 pinned_commit=r["pinned_commit"], original_method=r["selected_original_upstream_function"],
                 status_at_plan=r["capability_status_at_plan"], implementation_class=r["historical_implementation_class"],
                 role_owner=r["primary_agent_or_deterministic_owner"], rights=r["upstream_API_license_security_check"],
                 owner_permission=r["owner_provider_permission"], owner_disposition="PENDING", owner_reference=None,
                 operational_status="NOT_OPERATIONALLY_ACCEPTED", independent_review="PENDING_SIDE27") for r in matrix]


def _matrix() -> list:
    return list(csv.DictReader(io.StringIO(_blob(MATRIX).decode("utf-8"), newline="")))


def test_w12_exact_36_capability_dispositions(request):
    matrix = _matrix()
    assert _sha(_blob(MATRIX)) == MATRIX_SHA256 == A9.MATRIX_SHA256 and [r["capability_id"] for r in matrix] and len(matrix) == 36
    counts: dict = {}
    for row in matrix:
        counts[row["capability_status_at_plan"]] = counts.get(row["capability_status_at_plan"], 0) + 1
    assert sorted(counts.values()) == [5, 9, 9, 13] and sum(len(r["capability_id"].split("-")) == 2 for r in matrix) == 29
    assert set(DISPOSITIONS) == set(LR.CAPABILITY_IDS)
    rows = build_ledger(matrix, DISPOSITIONS)
    grades = {g: sum(r["grade"] == g for r in rows) for g in GRADES}
    assert list(grades.values()) == [5, 4, 7, 1, 4, 11, 4]
    # every named source and test path exists in the committed tree (a path is a pointer, never an invocation proof)
    for row in rows:
        for ref in (row["producer"], row["consumer"], row["test"]):
            assert ref is None or (REPO_ROOT / ref.split("::")[0]).is_file(), ref
    # unpinned negatives: missing, duplicate and foreign ids; changed status; unsupported upgrade; unreferenced exception
    assert _stop(build_ledger, matrix[:-1], DISPOSITIONS) == "CAPABILITY_ID_DUPLICATE_OR_MISSING"
    assert _stop(build_ledger, matrix[:-1] + [matrix[0]], DISPOSITIONS) == "CAPABILITY_ID_DUPLICATE_OR_MISSING"
    assert _stop(build_ledger, matrix, {k: v for k, v in DISPOSITIONS.items() if k != "R3-28"}) == "DISPOSITION_ID_MISMATCH"
    by_id, frozen = {r["capability_id"]: r for r in rows}, {r["capability_id"]: r for r in matrix}
    seen = {"R3-03": {"call": "TRUE_VENDORED_UPSTREAM_CALL"}}
    check_row(by_id["R3-03"], frozen["R3-03"], seen)
    for over, code in (({"status_at_plan": "ACCEPTED"}, "FROZEN_STATUS_MISMATCH"), ({"pinned_commit": "0" * 40}, "FROZEN_STATUS_MISMATCH"),
                       ({"grade": "OPERATIONAL"}, "ROW_ENUM"), ({"recommendation": "SHIP"}, "ROW_ENUM"),
                       ({"owner_disposition": "ACCEPTED"}, "OWNER_EXCEPTION_WITHOUT_REFERENCE"),
                       ({"owner_disposition": "ACCEPTED", "owner_reference": "self"}, "UNSUPPORTED_UPGRADE"),
                       ({"operational_status": "FULL_SYSTEM_OPERATIONAL"}, "UNSUPPORTED_UPGRADE"),
                       ({"independent_review": "PASS"}, "UNSUPPORTED_UPGRADE"), ({"missing_proof": ""}, "OPEN_ROW_WITHOUT_NEED"),
                       ({"consumer": None}, "LINK_INCOMPLETE_OR_INVENTED")):
        assert _stop(check_row, dict(by_id["R3-03"], **over), frozen["R3-03"], seen) == code, over
    check_row(by_id["R3-07"], frozen["R3-07"], {})
    for key, calls, code in (("R3-03", {}, "METHOD_NOT_INVOKED"), ("R3-03", {"R3-03": {"call": "NATIVE_ONLY"}}, "METHOD_NOT_INVOKED"),
                             ("R3-23", {"R3-23": {"PublicClient.search": 0}}, "METHOD_NOT_INVOKED"),
                             ("R3-12", {"R3-12": {"method_class": "SOURCE_PORT_UPSTREAM_NOT_EXECUTED"}}, "METHOD_NOT_INVOKED"),
                             ("R3-11", {}, "NATIVE_CONSUMPTION_NOT_OBSERVED"),
                             ("R3-07", {"R3-07": {"call": "TRUE_VENDORED_UPSTREAM_CALL"}}, "OBSERVED_CALL_UNDERSTATED")):
        assert _stop(check_row, by_id[key], frozen[key], calls) == code
    assert _stop(check_row, dict(by_id["R3-07"], producer="a", consumer="b", test="c"), frozen["R3-07"], {}) == "LINK_INCOMPLETE_OR_INVENTED"
    c = chain(request)
    observed = observed_calls(c)
    for row in rows:
        check_row(row, frozen[row["capability_id"]], observed)
        row["observed_in_this_run"] = observed.get(row["capability_id"])
    # the native ledgers agree that nothing changed status and that Lane B, W07 and the concept rows stay open
    assert _core(c, "a9")["capability"]["status_changes"] == _core(c, "b5a")["capability"]["status_changes"] == 0
    assert _core(c, "a9")["capability"]["w07_source_rights"] == "OPEN"
    assert all(observed[k]["call"] == "NOT_INVOKED" for k in ("R3-09", "R3-09-BOOK_GAPS", "R3-15", "R3-16", "R3-17", "R3-26"))
    assert all(observed[k]["upstream_invoked"] is False for k in ("R3-21", "R3-25", "R3-29"))
    receipts = {"spine": "R3-01-SOURCE_ARCHIVE R3-02 R3-05 R3-05-CITATIONS R3-23", "b2-admitted": "R3-03 R3-03-FEES R3-04 R3-11 R3-19",
                "methods": "R3-06 R3-10-WANG R3-12 R3-12-SAMPLER R3-20 R3-22"}
    source = {k: _jread(c["dirs"][n] / "receipt.json")["receipt_id"] for n, ks in receipts.items() for k in ks.split()}
    for row in rows:
        row["producer_receipt_id"] = source.get(row["capability_id"])
        assert bool(row["producer_receipt_id"]) == (row["grade"] in (_UP, _GOLD, _NATIVE)), row["capability_id"]
    _record("r008_capabilities", {"matrix_blob_sha256": MATRIX_SHA256, "rows": rows, "grades": grades, "status_at_plan": counts,
                                  "owner_accepted": 0, "open": 36})


# ------------------------------------------------------------------ R009

# Frozen before any evaluation in this file runs; its digest is recorded first. The holdout is predeclared by the
# executor, so it is not independent: Side27 can add variants of the same shape after this freeze.
PROTOCOL = {
    "schema": "w12-evaluation-protocol-v1",
    "routing": {"hypothesis": "FORECAST_REVIEW delivers A3 and A4 consumer rows that SOURCE_REVIEW does not, on one sealed B2",
                "baseline": "SOURCE_REVIEW", "challenger": "FORECAST_REVIEW", "cases": 1,
                "eligible": "the one natively verified B2 receipt", "excluded": "every other receipt",
                "metrics": ["requested", "consumed", "skipped", "refused", "quarantined", "elapsed_seconds"],
                "falsifier": "a baseline row is lost, or any challenger row is refused, failed or quarantined",
                "rollback": "B5-A v3 restores the champion plan", "quality_claim": "NONE_DIFFERENT_TASKS"},
    "regression_guard": {
        "hypothesis": "an unpinned check separates the historical defect from the release",
        "historical": A9T.FAIL_HEAD, "function": "_check_terminal",
        "development": [["ROLE_QUARANTINED", "NETWORK_QUARANTINE_REASON", "REFUSES", "ACCEPTS"]],
        "holdout": [["CASE_VERIFY_QUARANTINED", "NETWORK_QUARANTINE_REASON", "ACCEPTS", "ACCEPTS"],
                    ["CASE_VERIFY_QUARANTINED", "INVALID", "REFUSES", "REFUSES"],
                    ["ROLE_QUARANTINED", "INVALID", "REFUSES", "REFUSES"],
                    ["ROLE_QUARANTINED", "QUARANTINE_REASON", "ACCEPTS", "ACCEPTS"]],
        "falsifier": "the development row accepts historically, or any holdout row differs from its frozen expectation",
        "rollback": "remove the added check; no runtime effect"},
    "new_independent_samples": 0, "tokens": "UNKNOWN_NOT_OBSERVED", "api_cost": "UNKNOWN_NOT_OBSERVED"}
PROTOCOL_SHA256 = _sha(_canon(PROTOCOL))
_VARIANT_CHILD = r"""
import json, sys
from src.data_layer.analytical_research import nine_role_coordination as NR
out = []
for kind, reason in json.loads(sys.argv[1]):
    value = getattr(NR, reason) if reason != "INVALID" else "MADE_UP_REASON"
    try:
        NR._check_terminal(kind, {"reason": value}, {}, {})
        out.append("ACCEPTS")
    except NR.CoordinationStop as stop:
        out.append("REFUSES" if str(stop) == "JOURNAL_PAYLOAD_INVALID" else "OTHER:" + str(stop))
print(json.dumps(out))
"""


def judge(expected: list, observed: list, column: int) -> bool:
    _require(len(expected) == len(observed) and all(o in ("ACCEPTS", "REFUSES") for o in observed), "OBSERVATION_INVALID")
    return all(row[column] == o for row, o in zip(expected, observed))


def test_w12_predeclared_improvement_evaluation(tmp_path, request, monkeypatch):
    _record("r009_protocol", {"protocol": PROTOCOL, "sha256": PROTOCOL_SHA256})  # recorded before anything is evaluated
    guard = PROTOCOL["regression_guard"]
    dev, holdout = guard["development"], guard["holdout"]
    assert not {tuple(r[:2]) for r in dev} & {tuple(r[:2]) for r in holdout}  # no development case leaks into the holdout

    def variants(cwd, rows):
        proc = subprocess.run([sys.executable, "-B", "-c", _VARIANT_CHILD, json.dumps([r[:2] for r in rows])], cwd=cwd,
                              env=A9T._env(), capture_output=True, timeout=300)
        assert proc.returncode == 0, proc.stderr[-1500:]
        return json.loads(proc.stdout)
    # the exact committed historical tree (git archive) and the release, through the same unmodified native function
    rc, log = A9T._probe(A9T.FAIL_HEAD, tmp_path)
    historical = tmp_path / ("probe-" + A9T.FAIL_HEAD[:12])
    assert rc == 1 and b"JOURNAL_PAYLOAD_INVALID" in log
    results = {"historical": {"development": variants(historical, dev), "holdout": variants(historical, holdout)},
               "release": {"development": variants(REPO_ROOT, dev), "holdout": variants(REPO_ROOT, holdout)}}
    for column, name in ((2, "historical"), (3, "release")):
        assert judge(dev, results[name]["development"], column) and judge(holdout, results[name]["holdout"], column), results
    # the guard is falsifiable: on the historical tree the release expectation fails, and only on the development row
    assert not judge(dev, results["historical"]["development"], 3) and judge(holdout, results["historical"]["holdout"], 3)
    assert judge(dev, ["REFUSES"], 3) is False and _stop(judge, dev, [], 3) == "OBSERVATION_INVALID"
    assert _stop(judge, dev, ["OTHER:x"], 3) == "OBSERVATION_INVALID"
    # holdout leakage: no holdout observation is in what the proposing agent reads. The event names themselves are: the
    # packet's source blobs are the whole native file, so the holdout is unseen as an observation, not as a vocabulary.
    packet = A9T.engineering()["rows"]
    logs = b"".join(data for item, data in packet if item["kind"] == "VALIDATION_LOG")
    assert logs and b"CASE_VERIFY_QUARANTINED" not in logs and b"MADE_UP_REASON" not in b"".join(d for _, d in packet)
    vocabulary = sorted({item["kind"] for item, data in packet if b"CASE_VERIFY_QUARANTINED" in data})
    _record("r009_regression_guard", {"protocol_sha256": PROTOCOL_SHA256, "results": results, "historical_probe_exit": rc,
                                      "value": "REGRESSION_GUARD_ONLY_NO_FORECAST_POLICY_OR_PROFIT_LIFT",
                                      "holdout_independence": "PREDECLARED_BY_EXECUTOR_NOT_INDEPENDENT",
                                      "holdout_event_name_visible_in_packet_kinds": vocabulary})
    c = chain(request)
    # the same sealed B2: the baseline route executed once in a fresh test scratch, the challenger is B5-A's own run
    dispatched = B4T._no_dispatch(monkeypatch)
    manifest, root, scratch = B4T._campaign(tmp_path / "baseline", [(c["dirs"]["b2-admitted"], "B2", c["ev"]["b2_receipt_id"],
                                                                    PROTOCOL["routing"]["baseline"])])
    start = time.perf_counter()
    assert B4T._run(manifest, root, scratch)["status"] == "RUN_COMPLETE" and dispatched == []
    elapsed = round(time.perf_counter() - start, 3)
    base, challenger = B4T._receipt(scratch)["core"], _jread(c["dirs"]["b5a"] / "next" / "candidate_b4" / "receipt.json")["core"]
    assert B4T._verify(scratch)["status"] == "VERIFIED"
    assert base["cases"][0]["lineage"]["receipt_id"] == challenger["cases"][0]["lineage"]["receipt_id"] == c["ev"]["b2_receipt_id"]
    consumed = lambda core: {t["role"] for t in core["cases"][0]["tasks"] if t["status"] == "COMPLETED_CONSUMED"}  # noqa: E731
    assert consumed(base) == {"A1", "A2"} and consumed(challenger) == {"A1", "A2", "A3", "A4"}
    lost = consumed(base) - consumed(challenger)
    bad = sum(role_totals(challenger)[k] for k in ("refused", "failed", "quarantined"))
    assert not lost and bad == 0  # the frozen falsifier did not fire
    champion = _core(c, "b5a")["decisions"][0]
    assert champion["execution"] == "PLANNED_ONLY" and champion["plan"]["requested_roles"] == sorted(consumed(base))
    assert set(base["new_activity"].values()) == set(challenger["new_activity"].values()) == {0}  # no new forecast or sample
    rows = {t["role"]: t for t in challenger["cases"][0]["tasks"]}
    per_role = {r: {"status": t["status"], "native_status": t.get("native_status"), "reason": t["reason"]} for r, t in rows.items()}
    learning = c["learn"]["core"]
    _record("r009_routing", {
        "protocol_sha256": PROTOCOL_SHA256, "baseline": role_totals(base), "challenger": role_totals(challenger),
        "added_rows": sorted(consumed(challenger) - consumed(base)), "lost_rows": sorted(lost), "per_role": per_role,
        "baseline_elapsed_seconds_n1": elapsed, "chain_elapsed_seconds": c["timing"],
        "useful_rows_per_second_baseline_n1": round(len(consumed(base)) / elapsed, 4) if elapsed else None,
        "abstentions": learning["proposals"][0]["reasons"], "samples": _core(c, "b5a")["accounting"]["samples"],
        "tokens": PROTOCOL["tokens"], "api_cost": PROTOCOL["api_cost"], "repeated_tasks": 0,
        "conclusion": "COVERAGE_DIFFERENCE_BY_CONSTRUCTION_NOT_QUALITY_LIFT", "improvement_beyond_fixture": "INCONCLUSIVE"})
    _frozen(c, "b5a", "b2-admitted")
    target = os.environ.get("W12_EVIDENCE_DIR")
    if target:
        shutil.copytree(scratch, Path(target).resolve() / "trees" / "r009-baseline")


# ------------------------------------------------------------------ R010

GATES = ("NINE_REAL_ROLES", "HERMES_A3_A4", "MARKET_SOURCE_PIT", "MULTI_SOURCE_SPECIALISTS", "FORECAST_WP170_INTERFACE",
         "WP172_WP173_READ_ECONOMICS", "RISK_OMS_RECONCILIATION", "LEARNING_AND_IMPROVEMENT", "COORDINATOR_RECOVERY",
         "CONTROL_CENTER_HOST", "SOURCE_RIGHTS", "INDEPENDENT_GOVERNANCE")
# gate: (CC technical observation, evidence class, exact blocker or limit)
GATE_OBSERVATIONS = {
    "NINE_REAL_ROLES": ("INCONCLUSIVE", "ENGINEERED_OFFLINE", "A3/A4 are scripted children; A1/A2/A5-A9 are deterministic consumers"),
    "HERMES_A3_A4": ("INCONCLUSIVE", "ENGINEERED_OFFLINE", "no real provider profile; host hashes, no separate pre-reveal commitment"),
    "MARKET_SOURCE_PIT": ("INCONCLUSIVE", "ENGINEERED_OFFLINE", "sanitized synthetic corpus; source rights and V2 currentness absent"),
    "MULTI_SOURCE_SPECIALISTS": ("FAIL", "ENGINEERED_OFFLINE", "20 of 36 rows have no linked producer, consumer and call"),
    "FORECAST_WP170_INTERFACE": ("PASS", "ENGINEERED_OFFLINE", "fixture cohort only; nothing qualifies"),
    "WP172_WP173_READ_ECONOMICS": ("PASS", "ENGINEERED_OFFLINE", "diagnostic replay; fee currentness and book continuity open"),
    "RISK_OMS_RECONCILIATION": ("INCONCLUSIVE", "ENGINEERED_OFFLINE", "fixture nodes pass separately; no admitted intent reaches them"),
    "LEARNING_AND_IMPROVEMENT": ("PASS", "ENGINEERED_OFFLINE", "one synthetic outcome; no improvement demonstrated"),
    "COORDINATOR_RECOVERY": ("PASS", "ENGINEERED_OFFLINE", "trusted local storage; no death witness"),
    "CONTROL_CENTER_HOST": ("INCONCLUSIVE", "ENGINEERED_OFFLINE", "recorded projection only; no deployed-host currentness observed"),
    "SOURCE_RIGHTS": ("FAIL", "ENGINEERED_OFFLINE", "provider and rights rows have neither a witness nor an owner substitute"),
    "INDEPENDENT_GOVERNANCE": ("INCONCLUSIVE", "PRESENT_CODE", "independent stage review and merge record are still pending"),
}


def decide(gates: dict, rows: list, approvals: list) -> str:
    """The only labels this package can produce. Acceptance is never among them and approvals cannot be supplied here."""
    _require(approvals == [], "EXECUTOR_APPROVAL_REFUSED")
    _require(tuple(gates) == GATES and all(g[0] in ("PASS", "FAIL", "INCONCLUSIVE") and g[1] in EVIDENCE_CLASSES and g[2]
                                           for g in gates.values()), "GATE_LEDGER_INVALID")
    _require(all(EVIDENCE_CLASSES.index(g[1]) <= EVIDENCE_CLASSES.index("ENGINEERED_OFFLINE") for g in gates.values()),
             "EVIDENCE_PROMOTION_REFUSED")
    _require(len(rows) == 36 and len({r["capability_id"] for r in rows}) == 36, "ROW_LEDGER_INVALID")
    complete = all(g[0] == "PASS" for g in gates.values()) and all(r["owner_disposition"] == "ACCEPTED" for r in rows)
    return "CLAIMED_COMPLETE_PENDING_INDEPENDENT_REVIEW" if complete else "INTEGRATION_INCOMPLETE"


def derive_gates(proofs: dict) -> dict:
    """The ledger above is an upper bound: a PASS survives only while every observation it rests on is actually true."""
    _require(set(proofs) == {k for k, v in GATE_OBSERVATIONS.items() if v[0] == "PASS"}, "GATE_PROOF_SET_INVALID")
    out = dict(GATE_OBSERVATIONS)
    for gate, proof in proofs.items():
        _require(bool(proof) and all(type(v) is bool for v in proof.values()), "GATE_PROOF_INVALID")
        missing = sorted(k for k, v in proof.items() if not v)
        if missing:
            out[gate] = ("INCONCLUSIVE", out[gate][1], "not observed in this run: " + ", ".join(missing))
    return out


def pack(root: Path, archive: Path, meta: dict) -> str:
    """A bounded envelope: every file by raw hash, every directory explicit (empty ones too); the digest stays outside."""
    manifest = dict(meta, schema="w12-evidence-manifest-v1", **_witness(root))
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("MANIFEST.json", _canon(manifest))
        for name in manifest["dirs"]:
            zf.writestr("data/" + name + "/", b"")
        for name in manifest["files"]:
            zf.write(Path(root) / name, "data/" + name)
    return _sha(archive.read_bytes())


def unpack(archive: Path, out: Path, *, digest: str, head: str, roles: list, ids: list) -> dict:
    """Safe extraction into a new directory, then recomputation against expectations held outside the archive."""
    _require(_sha(archive.read_bytes()) == digest, "ARCHIVE_DIGEST_MISMATCH")
    with zipfile.ZipFile(archive) as zf:
        names = [i.filename for i in zf.infolist()]
        _require(len(names) == len(set(names)), "ARCHIVE_DUPLICATE_MEMBER")
        for info in zf.infolist():
            parts = PurePosixPath(info.filename).parts
            _require((info.filename == "MANIFEST.json" or parts[:1] == ("data",)) and ".." not in parts
                     and ":" not in info.filename and "\\" not in info.orig_filename
                     and (info.external_attr >> 16) & 0o170000 != 0o120000, "ARCHIVE_MEMBER_UNSAFE")
        _require(sum(i.file_size for i in zf.infolist()) <= 1 << 30, "ARCHIVE_TOO_LARGE")
        out.mkdir()
        zf.extractall(out)
    manifest = _jread(out / "MANIFEST.json")
    seen = _witness(out / "data")
    _require(manifest["files"] == seen["files"], "FILE_SET_OR_HASH_MISMATCH")
    _require(manifest["dirs"] == seen["dirs"], "DIRECTORY_LAYOUT_MISMATCH")
    _require(manifest["head"] == head, "HEAD_STALE")
    _require(manifest["roles"] == roles and len(set(roles)) == 9, "ROLE_LEDGER_MISMATCH")
    _require(manifest["capability_ids"] == ids and len(set(ids)) == 36, "ROW_LEDGER_MISMATCH")
    _require(manifest["decision"] == "INTEGRATION_INCOMPLETE" and manifest["approvals"] == [], "PROMOTION_REFUSED")
    return manifest


def _repack(archive: Path, target: Path, change) -> str:
    """A forger's archive: members edited, then zipped again (the digest of the new bytes is what a forger would publish)."""
    with zipfile.ZipFile(archive) as zf:
        members = [(i.filename, zf.read(i)) for i in zf.infolist()]
    members = change(members)
    with zipfile.ZipFile(target, "x") as zf:
        for name, data in members:
            zf.writestr(name, data)
    return _sha(target.read_bytes())


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_w12_portable_evidence_and_decision_gate(tmp_path, request):
    rows = build_ledger(_matrix(), DISPOSITIONS)
    assert decide(GATE_OBSERVATIONS, rows, []) == "INTEGRATION_INCOMPLETE"
    statuses = [g[0] for g in GATE_OBSERVATIONS.values()]
    assert len(statuses) == 12 and (statuses.count("PASS"), statuses.count("FAIL"), statuses.count("INCONCLUSIVE")) == (4, 2, 6)
    assert sum(r["grade"] not in (_UP, _GOLD, _NATIVE) for r in rows) == 20  # the number the fourth gate names
    # no single improvement flips the decision: every gate and every row must be met, and even then review is pending
    passing = {k: ("PASS",) + v[1:] for k, v in GATE_OBSERVATIONS.items()}
    accepted = [dict(r, owner_disposition="ACCEPTED") for r in rows]
    assert decide(passing, rows, []) == decide(GATE_OBSERVATIONS, accepted, []) == "INTEGRATION_INCOMPLETE"
    for index in range(36):
        assert decide(passing, accepted[:index] + [rows[index]] + accepted[index + 1:], []) == "INTEGRATION_INCOMPLETE"
    for gate in GATES:
        assert decide(dict(passing, **{gate: ("INCONCLUSIVE",) + passing[gate][1:]}), accepted,
                      []) == "INTEGRATION_INCOMPLETE"
    assert decide(passing, accepted, []) == "CLAIMED_COMPLETE_PENDING_INDEPENDENT_REVIEW"
    for gates, ledger, approvals, code in (
            (GATE_OBSERVATIONS, rows, ["KARL"], "EXECUTOR_APPROVAL_REFUSED"),
            ({k: v for k, v in GATE_OBSERVATIONS.items() if k != "SOURCE_RIGHTS"}, rows, [], "GATE_LEDGER_INVALID"),
            (dict(GATE_OBSERVATIONS, SOURCE_RIGHTS=("WAIVED", "ENGINEERED_OFFLINE", "x")), rows, [], "GATE_LEDGER_INVALID"),
            (dict(GATE_OBSERVATIONS, SOURCE_RIGHTS=("PASS", "FULL_SYSTEM_OPERATIONAL", "x")), rows, [], "EVIDENCE_PROMOTION_REFUSED"),
            (GATE_OBSERVATIONS, rows[:-1], [], "ROW_LEDGER_INVALID"),
            (GATE_OBSERVATIONS, rows[:-1] + rows[:1], [], "ROW_LEDGER_INVALID")):
        assert _stop(decide, gates, ledger, approvals) == code
    held = {k: {"observed": True} for k, v in GATE_OBSERVATIONS.items() if v[0] == "PASS"}
    assert derive_gates(held) == GATE_OBSERVATIONS
    for gate in held:  # no observation, no PASS
        assert derive_gates(dict(held, **{gate: {"observed": False}}))[gate][0] == "INCONCLUSIVE"
    for bad, code in ((dict(held, SOURCE_RIGHTS={"x": True}), "GATE_PROOF_SET_INVALID"), ({}, "GATE_PROOF_SET_INVALID"),
                      (dict(held, COORDINATOR_RECOVERY={}), "GATE_PROOF_INVALID"),
                      (dict(held, COORDINATOR_RECOVERY={"x": "VERIFIED"}), "GATE_PROOF_INVALID")):
        assert _stop(derive_gates, bad) == code
    # a real sealed (refused) native campaign is the unpinned payload; with the pin, the whole chain is
    manifest, root, scratch = B4T._campaign(tmp_path / "payload", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    assert B4T._run(manifest, root, scratch)["status"] == "RUN_COMPLETE"
    (scratch.parent / "empty" / "nested").mkdir(parents=True)  # an explicit empty directory
    expect = dict(head="h" * 40, roles=list(NR.ROLES), ids=[r["capability_id"] for r in rows])
    meta = dict(head=expect["head"], roles=expect["roles"], capability_ids=expect["ids"],
                decision=decide(GATE_OBSERVATIONS, rows, []), approvals=[])
    archive = tmp_path / "envelope.zip"
    digest = pack(scratch.parent, archive, meta)
    unpack(archive, tmp_path / "fresh", digest=digest, **expect)
    assert (tmp_path / "fresh" / "data" / "empty" / "nested").is_dir()
    assert B4T._verify((tmp_path / "fresh" / "data" / "scratch").resolve())["status"] == "VERIFIED"  # cold, from the archive
    core = _jread(tmp_path / "fresh/data/scratch/receipt.json")

    def edit(over):
        return lambda ms: [(n, _canon(dict(json.loads(d), **over)) if n == "MANIFEST.json" else d) for n, d in ms]
    member = "data/scratch/receipt.json"
    attacks = {
        "changed": (lambda ms: [(n, d + b" " if n == member else d) for n, d in ms], "FILE_SET_OR_HASH_MISMATCH"),
        "missing": (lambda ms: [m for m in ms if m[0] != member], "FILE_SET_OR_HASH_MISMATCH"),
        "extra": (lambda ms: ms + [("data/extra.txt", b"x")], "FILE_SET_OR_HASH_MISMATCH"),
        "duplicate": (lambda ms: ms + [(member, b"{}")], "ARCHIVE_DUPLICATE_MEMBER"),
        "missing-dir": (lambda ms: [m for m in ms if m[0] != "data/empty/nested/"], "DIRECTORY_LAYOUT_MISMATCH"),
        "extra-dir": (lambda ms: ms + [("data/late/", b"")], "DIRECTORY_LAYOUT_MISMATCH"),
        "traversal": (lambda ms: ms + [("data/../x", b"x")], "ARCHIVE_MEMBER_UNSAFE"),
        "absolute": (lambda ms: ms + [("/x", b"x")], "ARCHIVE_MEMBER_UNSAFE"),
        "outside": (lambda ms: ms + [("other/x", b"x")], "ARCHIVE_MEMBER_UNSAFE"),
        "stale-head": (edit({"head": "0" * 40}), "HEAD_STALE"),
        "role-missing": (edit({"roles": list(NR.ROLES)[:8]}), "ROLE_LEDGER_MISMATCH"),
        "row-missing": (edit({"capability_ids": expect["ids"][:35]}), "ROW_LEDGER_MISMATCH"),
        "promotion": (edit({"decision": "CLAIMED_COMPLETE_PENDING_INDEPENDENT_REVIEW"}), "PROMOTION_REFUSED"),
        "accepted": (edit({"decision": "ACCEPTED"}), "PROMOTION_REFUSED"),
        "approval": (edit({"approvals": ["side27"]}), "PROMOTION_REFUSED")}
    for name, (change, code) in attacks.items():
        forged = tmp_path / (name + ".zip")
        own = _repack(archive, forged, change)
        assert _stop(unpack, forged, tmp_path / ("x-" + name), digest=own, **expect) == code, name  # under the forger's own digest
        assert _stop(unpack, forged, tmp_path / ("y-" + name), digest=digest, **expect) == "ARCHIVE_DIGEST_MISMATCH", name
    for name in ("traversal", "absolute", "outside", "duplicate"):  # refused before anything is extracted
        assert not (tmp_path / ("x-" + name)).exists() and not (tmp_path / "x").exists()
    # a forger who also rewrites the manifest hash still meets the native verifier and the expected native id
    forged = tmp_path / "rehashed.zip"

    def rehash(ms):
        swapped = [(n, _canon(json.loads(d)).replace(b'"skipped":9', b'"skipped":8') if n == member else d) for n, d in ms]
        body = dict(swapped)
        man = json.loads(body["MANIFEST.json"])
        man["files"]["scratch/receipt.json"] = [len(body[member]), _sha(body[member])]
        return [(n, _canon(man) if n == "MANIFEST.json" else d) for n, d in swapped]
    unpack(forged, tmp_path / "rehashed", digest=_repack(archive, forged, rehash), **expect)
    assert B4T._verify((tmp_path / "rehashed" / "data" / "scratch").resolve())["status"] != "VERIFIED"
    _record("r010_decision", {"decision": meta["decision"],
                              "attacks": {k: v[1] for k, v in attacks.items()}, "unpinned_receipt": core["receipt_id"]})
    c = chain(request)
    # the whole chain: packed, freshly extracted, recomputed and cold-verified by every native verifier from the copy
    stage = tmp_path / "stage"
    for name, tree in c["dirs"].items():
        shutil.copytree(tree, stage / name)
    archive = tmp_path / "chain.zip"
    digest = pack(stage, archive, meta)
    fresh = (tmp_path / "f").resolve()
    unpack(archive, fresh, digest=digest, **expect)
    out = fresh / "data"
    verified = {}
    for name, check in _verifiers(c).items():
        assert _witness(out / name) == c["witness"][name], name
        got = check(out / name)
        assert got["status"] == "VERIFIED" and got["receipt_id"] == _jread(c["dirs"][name] / "receipt.json")["receipt_id"], (name, got)
        verified[name] = got
    # canonical ids recomputed here with the plain rule (stdlib canonical JSON of the core), not with the native finalizer
    prefix = {"spine": "b1spine:sha256:", "b2-admitted": "b2research:sha256:", "b2-refused": "b2research:sha256:",
              "b3-point": "b3research:sha256:", "b3": "b3research:sha256:"}
    for name, head in prefix.items():
        receipt = _jread(out / name / "receipt.json")
        assert receipt["receipt_id"] == head + _sha(_canon(receipt["core"])), name
    # each role's own receipt: the delivered consumers, the B3-bound A7, and the linked A8/A9 returns - never one for all
    consumed = {n: {t["role"] for case in _core(c, n)["cases"] for t in case["tasks"] if t["status"] == "COMPLETED_CONSUMED"}
                for n in ("b4-first", "b4-second")}
    assert "A7" not in consumed["b4-first"] and not {"A8", "A9"} & (consumed["b4-first"] | consumed["b4-second"])
    owner = dict({r: "b4-first" for r in consumed["b4-first"]}, A7="b4-second", A8="b5a", A9="a9")
    seen = {"head": expect["head"], "roles": {r: [verified[n]["receipt_id"]] for r, n in owner.items()}}
    assert set(owner) == set(NR.ROLES) and "A7" in consumed["b4-second"]
    for role in NR.ROLES:
        claim = {"role": role, "evidence_class": "ENGINEERED_OFFLINE", "head": expect["head"],
                 "receipt_id": seen["roles"][role][0]}
        check_claim(claim, seen)
        assert _stop(check_claim, dict(claim, evidence_class="FULL_SYSTEM_OPERATIONAL"), seen) == "EVIDENCE_PROMOTION_REFUSED"
    assert _stop(check_claim, dict(claim, receipt_id=verified["b4-first"]["receipt_id"]), seen) == "RECEIPT_FOREIGN_OR_MISSING"
    # every PASS rests on what this run observed; one real recovery and one real intake are repeated here for that reason
    got, inspected = A9T._inspect(c["dirs"]["b4-first"], "B4", (tmp_path / "inspection.json").resolve())
    intake = _cmd(A9, command="intake", a9_scratch=out / "a9", expected_receipt=c["a9"]["receipt_id"],
                  expected_proposal=c["a9"]["proposal_id"], out=(tmp_path / "intake.json").resolve())
    killed_manifest, killed_root, killed = B4T._campaign(tmp_path / "killed", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    assert A9T._kill("after", 1, killed_manifest, killed_root, killed) == 9
    locked = B4T._resume(killed)
    os.unlink(killed / B4.LOCK)
    resumed, b3, m = B4T._resume(killed), _core(c, "b3"), _core(c, "methods")
    role = b3["a7_role"]
    proofs = {
        "FORECAST_WP170_INTERFACE": {
            "cold_verified": verified["methods"]["status"] == "VERIFIED",
            "wp170_read_only": m["forecast_receipt"]["wp170_status"] == "WP170_REFERENCES_VERIFIED_READ_ONLY_MEMBERSHIP_MAPPED",
            "no_outcome_in_method_phase": m["inputs"]["outcomes_read_in_method_phase"] is False,
            "oos_not_released": m["sampler"]["wp170"]["oos_release"] == "NOT_RELEASED"},
        "WP172_WP173_READ_ECONOMICS": {
            "cold_verified": verified["b3"]["status"] == "VERIFIED", "point_feasible": role["point_mechanics_status"] == "FEASIBLE",
            "integrated_replay": role["replay_status"] == "DIAGNOSTIC_ONLY_NATIVE" and bool(c["nested"]),
            "wp173_refused": "WP173_ADMISSION_REFUSED" in role["reasons"], "no_fills": b3["authority"]["fills_claimed"] is False},
        "LEARNING_AND_IMPROVEMENT": {
            "cold_verified": verified["b5a"]["status"] == verified["a9"]["status"] == "VERIFIED",
            "rollback_restores_champion": _core(c, "b5a")["comparison"]["rollback_restores_champion_plan"] is True,
            "pending_intake": (intake.get("review_status"), intake.get("authorizes")) == ("PENDING_SIDE27_REVIEW", "NOTHING"),
            "no_new_samples": _core(c, "b5a")["accounting"]["samples"]["new_independent_samples"] == 0},
        "COORDINATOR_RECOVERY": {
            "locked_refused": locked.get("reason_code") == "WRITER_LOCK_PRESENT", "resumed": resumed["status"] == "RESUMED_COMPLETE",
            "quarantined_not_retried": B4T._receipt(killed)["core"]["cases"][0]["verify"]["status"] == "QUARANTINED",
            "sealed_inspection": inspected["classification"] == "SEALED_VERIFIED"}}
    gates = derive_gates(proofs)
    assert {v[0] for k, v in gates.items() if k in proofs and k != "WP172_WP173_READ_ECONOMICS"} == {"PASS"}, proofs
    assert (gates["WP172_WP173_READ_ECONOMICS"][0] == "PASS") is (c["replay_blocker"] is None), proofs
    assert decide(gates, rows, []) == "INTEGRATION_INCOMPLETE"
    _record("r010_gates", {"gates": {k: list(v) for k, v in gates.items()}, "proofs": proofs})
    _frozen(c)
    _record("r010_rehearsal", {"archive_sha256": digest, "files": sum(len(v["files"]) for v in c["witness"].values()),
                               "dirs": sum(len(v["dirs"]) for v in c["witness"].values()), "cold_verify": verified,
                               "decision": meta["decision"]})
