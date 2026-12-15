"""S10-CAP-LEARNING-ROUTING-01 R001-R005/R007-R010/R012: the B5-A operator over real sealed native receipts.

The pinned parts need a real B4 v1 FULL_SHARED_CASE campaign over a real B2 case whose B1-A spine needs the exact
pinned Hermes checkout (``POLYMARKET_HERMES_PIN_ROOT``, existing approved OFFLINE scripted W01 harness, used here in
fixture setup only); without it they skip with a reason (hosted CI: D001) and every unpinned guard still runs. The
fixture is a fresh test-only pre-outcome world (outcome null, original scoring cutoff after the decision and before
the later synthetic label is available); the B4 campaign is sealed before the later outcomes packet exists.
"""
# ruff: noqa: F811 - pytest fixtures imported from the native forecast / methods / learning tests are re-used
from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sys
import subprocess
import tempfile

import pytest

from src.data_layer.analytical_research import forecast_evaluation as FE
from src.data_layer.analytical_research import learning_feedback as LF
from src.data_layer.analytical_research import learning_routing as LR
from src.data_layer.analytical_research import nine_role_coordination as NR
from tests.data_layer.analytical_research import test_relation_wallet_spine as T
from tests.data_layer.analytical_research import test_source_forecast_spine as B1
from tests.data_layer.analytical_research.test_forecast_methods_integration import bound_forecast  # noqa: F401
from tests.tools.alpha import test_run_relation_wallet_spine as B2T
from tests.tools.alpha.test_forecast_evaluation import baseline, world  # noqa: F401
from tests.tools.alpha.test_forecast_wp170_binding import full_registry, grounding, legacy, legacy_v2, nm  # noqa: F401
from tests.tools.alpha.test_learning_feedback import legacy_learn  # noqa: F401
from tests.tools.alpha.test_run_forecast_methods_integration import methods_run  # noqa: F401
from tools.alpha import run_forecast_evaluation as FCLI
from tools.alpha import run_forecast_methods_integration as FMICLI
from tools.alpha import run_hermes_delegated_specialists as W01
from tools.alpha import run_learning_feedback as LCLI
from tools.alpha import run_learning_routing as CLI
from tools.alpha import run_nine_role_coordination as B4
from tools.alpha import run_relation_wallet_spine as B2
from tools.alpha import run_source_forecast_spine as B1A
from tools.alpha import run_source_grounding as SGCLI

PIN = os.environ.get("POLYMARKET_HERMES_PIN_ROOT")
REPO_ROOT = Path(__file__).resolve().parents[3]
BASE_COMMIT = "b352df50b7c5a1e5dfa8a6c68f011de22963f33d"  # merged PR #287 main; this WP edits no native file
# native code identities at merged main b352df5 (each recomputes its own files; none is edited here)
NATIVE_AT_BASE = {
    "B4": (B4, "code:sha256:2b2c657c0be39cfa016a11ad400afb5e7fb90de255da17642f8e722662f7a116"),
    "LEARN": (LCLI, "code:sha256:1703e168af84d89276e1db9679a1ecb9f9d9e96e7e6bfb5b4f3ad1956b394771"),
    "FE": (FCLI, "code:sha256:f10c9d2abd400f6bc14803e94b32dc0431639cdd3b3a55eaffc86af697570dc7"),
    "FMI": (FMICLI, "code:sha256:7f372f11762d3300ee05e63c8e98b0f6dcab778787e8e6f98295731bcafde205"),
    "B1A": (B1A, "code:sha256:5d6a525f7e1741f00e458552551ff10dc618c6227aa9572a3e0af074b6d2e1d6"),
    "B2": (B2, "code:sha256:9ccd7b6c003293fb74b3bcb4d88c90cdf3f38770e09d49cb8428630486fade0a"),
    "SRC": (SGCLI, "code:sha256:79ab2243eb9f86d9dbcf07ed117b2701848b9cfb0a2318a78feeb7d1b3bd364d"),
}
NATIVE_FILES = ("nine_role_coordination", "learning_feedback", "forecast_evaluation", "forecast_methods_integration",
                "source_forecast_spine", "relation_wallet_spine", "source_grounding")
NATIVE_TOOLS = ("run_nine_role_coordination", "run_learning_feedback", "run_forecast_evaluation",
                "run_forecast_methods_integration", "run_source_forecast_spine", "run_relation_wallet_spine",
                "run_source_grounding")
WP_PATHS = {
    "src/data_layer/analytical_research/learning_routing.py", "tools/alpha/run_learning_routing.py",
    "tests/data_layer/analytical_research/test_learning_routing.py", "tests/tools/alpha/test_run_learning_routing.py",
    "docs/learning_routing_contract.md", "docs/deferred_items_log.md", "docs/project_status.md",
    "docs/repo_truth_index.md", "docs/status_entries/S10-CAP-LEARNING-ROUTING-01.md",
    "docs/wp_specs/S10-CAP-LEARNING-ROUTING-01/wp_prompt.txt", "docs/wp_specs/S10-CAP-LEARNING-ROUTING-01/wp_spec.json"}
# synthetic fixture clocks (never real Polymarket observations): decision < original cutoff < known <= learning cutoff
ORIGINAL_CUTOFF = "2026-07-01T00:00:00Z"
RESOLVED, KNOWN, LEARNING_CUTOFF = "2026-09-16T00:00:00Z", "2026-09-17T00:00:00Z", "2026-10-01T00:00:00Z"
REVIEWER = {"kind": LR.REVIEWER_KIND, "id": "fixture-reviewer-01"}
WINDOW = {"valid_from": "2026-09-30T00:00:00Z", "valid_until": "2026-10-31T00:00:00Z"}
FAKE_B4 = "b4receipt:sha256:" + "a" * 64
FAKE_B2 = "b2research:sha256:" + "b" * 64
_FIXTURE: dict = {}
_POSITIVE: dict = {}


class _Interrupt(BaseException):
    """A clean interruption (like KeyboardInterrupt): escapes every closed handler, unwinds the writer lock."""


def _need_pin():
    if not PIN:
        pytest.skip("POLYMARKET_HERMES_PIN_ROOT not set: exact pinned Hermes checkout absent (pinned part only, D001)")


def _tree(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


def _jread(path: Path):
    return json.loads(Path(path).read_bytes())


def _jwrite(path: Path, value) -> Path:
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(value).encode("utf-8"))
    return path


def _args(**kw):
    return type("Args", (), kw)()


def _forecast_dir(b4: Path, slot: str = "case-01") -> Path:
    return b4 / "inputs" / slot / "inputs" / B2.LAYOUT["spine"] / "forecast"


# ------------------------------------------------------------------ the test-only pre-outcome fixture and reviewer


def sealed_world(prefix: str, **target_override) -> dict:
    """World -> real B1-A spine through the exact pin -> real B2 -> real sealed B4 v1 FULL_SHARED_CASE campaign
    (existing builders, unmodified native operators); the original scoring cutoff is the fixture's ORIGINAL_CUTOFF."""
    base = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    world_ = T.build_b2_world(base / "world")
    g = world_["world"]
    registry = (base / "registry.sqlite3").resolve()
    shutil.copyfile(g["registry"], registry)
    spine_case = _jwrite(base / "spine.json", B1.spine_case(g))
    cases = B1.forecast_cases(g, **target_override)
    cases["scoring_cutoff"] = ORIGINAL_CUTOFF
    made = B1A.run(spine_case, g["grounding"], _jwrite(base / "fc.json", cases), registry, base / "spine", Path(PIN))
    assert made["status"] == "RUN_COMPLETE"
    led = world_["ledger"]
    case = _jwrite(led["base"] / "b5a-b2-case.json", T.b2_case(made["receipt_id"], world_["rel"]["receipt_id"], led))
    got = B2.run(base / "spine", registry, world_["rel_scratch"], led["path"], case, base / "ev" / "case-01")
    assert got["status"] == "RUN_COMPLETE"
    manifest = _jwrite(base / "b4-manifest.json", {"schema_id": NR.MANIFEST_SCHEMA, "cases": [
        {"source_kind": "B2", "receipt_id": got["receipt_id"], "route": "FULL_SHARED_CASE"}]})
    sealed = B4.run(manifest, base / "ev", base / "b4")
    assert sealed["status"] == "RUN_COMPLETE"  # sealed before any later outcome packet is supplied
    forecast = _jread(_forecast_dir(base / "b4") / "receipt.json")
    return {"base": base, "b4": base / "b4", "b4_receipt_id": sealed["receipt_id"], "b2_receipt_id": got["receipt_id"],
            "forecast": forecast, "b4_tree": _tree(base / "b4"), "ev": base / "ev"}


def fixture() -> dict | None:
    """The fresh pre-outcome world (outcome null: nothing to score at the original cutoff; cached). Only then the
    later packet."""
    if not PIN:
        return None
    if not _FIXTURE:
        _FIXTURE.update(sealed_world("b5a-fixture-", outcome=None))
        base, forecast = _FIXTURE["base"], _FIXTURE["forecast"]
        _FIXTURE["packet"] = packet(forecast)
        _FIXTURE["packet_path"] = _jwrite(base / "later" / "outcomes.json", _FIXTURE["packet"])
    return _FIXTURE


def _row(forecast: dict) -> dict:
    return next(r for r in forecast["core"]["targets"] if r["status"] == "SELECTED")


def record(forecast: dict, **over) -> dict:
    row = _row(forecast)
    value = {"case_id": row["case_id"], "market_id": row["market_id"], "event_group": row["event_group"],
             "yes_label": row["yes_label"], "rule_content_sha256": row["rule_content_sha256"], "outcome_label": "No",
             "resolved_time": RESOLVED, "known_time": KNOWN, "local_first_seen_time": None,
             "source_content_sha256": None, "evidence_class": "SANITIZED_SYNTHETIC"}
    value.update(over)
    return value


def packet(forecast: dict, records=None, **over) -> dict:
    value = {"schema_id": LF.OUTCOMES_SCHEMA, "packet_label": "b5a-later-synthetic",
             "forecast_receipt_id": forecast["receipt_id"], "learning_cutoff": LEARNING_CUTOFF,
             "records": [record(forecast)] if records is None else records}
    value.update(over)
    return value


def reviewer_learning(ev: dict, packet_path: Path) -> dict:
    """The explicit external test-fixture reviewer reads the native LEARN-01 result on its own copy first."""
    scratch = Path(tempfile.mkdtemp(prefix="b5a-reviewer-")).resolve() / "learn"
    assert LCLI.run(_forecast_dir(ev["b4"]), packet_path, scratch)["status"] == "RUN_COMPLETE"
    return _jread(scratch / "receipt.json")


def routing_doc(ev: dict, learn: dict, *, versions: int = 3, keys=("next-forecast-01", "next-rollback-01"),
                binding_over=None, review_over=None) -> tuple[dict, list]:
    b4r = _jread(ev["b4"] / "receipt.json")
    case = b4r["core"]["cases"][0]
    row, proposal = _row(ev["forecast"]), learn["core"]["proposals"][0]
    base = {"schema_id": LR.POLICY_SCHEMA, "scope": LR.SCOPE, "proposer": LR.PROPOSER}
    v1 = dict(base, version=1, prior_policy_id=None, kind="CHAMPION", route="SOURCE_REVIEW")
    binding = {"b4_receipt_id": ev["b4_receipt_id"], "handoff_task_id": case["handoffs"]["A8"]["task_id"],
               "forecast_receipt_id": ev["forecast"]["receipt_id"], "case_id": row["case_id"],
               "target_market_id": row["market_id"], "category": row["category"],
               "learning_receipt_id": learn["receipt_id"], "learning_cutoff": learn["core"]["outcomes"]["learning_cutoff"],
               "proposal_id": proposal["proposal_id"], "proposal_reasons": proposal["reasons"]}
    binding.update(binding_over or {})
    v2 = dict(base, version=2, prior_policy_id=LR.ident("policy", v1), kind="CANDIDATE", route="FORECAST_REVIEW",
              binding=binding)
    v3 = dict(base, version=3, prior_policy_id=LR.ident("policy", v2), kind="ROLLBACK", route="SOURCE_REVIEW",
              restores_policy_id=LR.ident("policy", v1))
    policies = [v1, v2, v3][:versions]
    reviews = []
    for policy, key in zip(policies[1:], keys):
        review = {"schema_id": LR.REVIEW_SCHEMA, "policy_id": LR.ident("policy", policy),
                  "policy_version": policy["version"], "prior_policy_id": policy["prior_policy_id"],
                  "outcome": LR.OUTCOME_OF[policy["version"]], "reviewer": dict(REVIEWER), "next_decision_key": key,
                  **WINDOW}
        review.update((review_over or {}).get(policy["version"], {}))
        reviews.append(review)
    selection = {"b4_receipt_id": ev["b4_receipt_id"], "case_slot": "case-01", "b2_receipt_id": ev["b2_receipt_id"]}
    return ({"schema_id": LR.ROUTING_SCHEMA, "selection": selection, "policies": policies, "reviews": reviews},
            [LR.ident("review", r) for r in reviews])


def b5(base: Path, ev: dict, methods_scratch: Path, routing: dict, expected: list, *, packet_path=None,
       name="b5", b4=None) -> tuple[dict, Path]:
    base.mkdir(parents=True, exist_ok=True)
    scratch = (base / name).resolve()
    args = _args(command="run", b4_scratch=Path(b4 or ev["b4"]), methods_scratch=Path(methods_scratch),
                 outcomes=Path(packet_path or ev["packet_path"]), routing=_jwrite(base / (name + "-routing.json"), routing),
                 expected_review=list(expected), scratch_dir=scratch)
    return CLI.run_safe(args), scratch


def _verify(scratch: Path) -> dict:
    return CLI.run_safe(_args(command="verify", scratch_dir=scratch))


def _resume(scratch: Path) -> dict:
    return CLI.run_safe(_args(command="resume", scratch_dir=scratch))


def _receipt(scratch: Path) -> dict:
    return _jread(scratch / "receipt.json")


def positive(methods_scratch: Path) -> dict:
    """One genuine sealed B5-A run (v1 -> v2 candidate executed -> v3 rollback planned), cached."""
    ev = fixture()
    if not _POSITIVE:
        learn = reviewer_learning(ev, ev["packet_path"])
        routing, expected = routing_doc(ev, learn)
        base = Path(tempfile.mkdtemp(prefix="b5a-positive-")).resolve()
        calls = []
        real = B4.run
        B4.run = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
        try:
            result, scratch = b5(base, ev, methods_scratch, routing, expected)
        finally:
            B4.run = real
        assert result["status"] == "RUN_COMPLETE", result
        _POSITIVE.update(result=result, scratch=scratch, routing=routing, expected=expected, learn=learn,
                         b4_runs=len(calls), tree=_tree(scratch))
    return _POSITIVE


def _no_dispatch(monkeypatch) -> list:
    """Any fresh W01/Hermes delegation or B1-A/B2 producer run during B5 is recorded (and refused)."""
    calls = []
    for module, name in ((W01, "run"), (W01, "produce"), (B1A, "run"), (B2, "run")):
        monkeypatch.setattr(module, name, lambda *a, _n=name, **k: (calls.append(_n), (_ for _ in ()).throw(AssertionError(_n))))
    return calls


def _nested_leak(seen: list, real):
    """Wrap a native call: nest the real SGCLI.no_network, attempt a socket, swallow the denial, then call through."""
    def wrapped(*args, **kwargs):
        with SGCLI.no_network() as inner:
            try:
                socket.create_connection(("192.0.2.1", 443))
            except Exception as error:  # noqa: BLE001 - the denial itself, swallowed as a careless native might
                seen.append((type(error).__name__, len(inner)))
        return real(*args, **kwargs)
    return wrapped


def _rewrite(path: Path) -> None:
    """Different bytes, identical parse (the claimed receipt id is retained)."""
    path = Path(path)
    path.write_bytes(json.dumps(json.loads(path.read_bytes()), sort_keys=True).encode())


def _after(monkeypatch, module, name, mutate, when=lambda *a: True, caller=None) -> list:
    """Real native call-through; then, once, the mutation (deterministic, never a mocked success). ``caller`` limits it
    to the call B5-A itself makes (native verifiers also re-enter each other on the same copies)."""
    real, done = getattr(module, name), []

    def wrapped(*args, **kwargs):
        got = real(*args, **kwargs)
        if not done and when(*args) and (caller is None or sys._getframe(1).f_code.co_name == caller):
            done.append(1)
            mutate(*args)
        return got
    monkeypatch.setattr(module, name, wrapped)
    return done


def _no_join(frozen: dict):
    """The pre-correction LEARN use (no cross-boundary join), only to forge a self-consistent outer receipt."""
    learn = frozen["paths"]["learn"]
    return CLI.verified_learning(learn, CLI._hash_tree(learn)[0]), CLI._snapshot(learn, frozen["scratch"])


def _reseal(scratch: Path) -> None:
    """Recompute every outer derived field, the inventory and the id over what is now on disk; write the receipt."""
    frozen = CLI._frozen(scratch)
    intent = CLI._intent(frozen)
    selected, binding, methods = CLI._verified(frozen)
    learn_receipt, learned = CLI._learned(frozen)
    learning = LR.learning_facts(learn_receipt, binding)
    routed, decisions, routed_witness = CLI._route(frozen, selected, binding, learning, execute=False)
    witness = CLI._witness(frozen, intent, learned, routed_witness)
    core = CLI._core(scratch, frozen, intent, selected, binding, learning, methods, routed, decisions, witness)
    (scratch / "receipt.json").write_bytes(CLI._receipt_bytes(LR.finalize(core)))


# ------------------------------------------------------------------ R001


def test_b5a_exact_b4_handoff(tmp_path, methods_run, capsys):
    good = {"b4_receipt_id": FAKE_B4, "case_slot": "case-01", "b2_receipt_id": FAKE_B2}
    routing = {"schema_id": LR.ROUTING_SCHEMA, "selection": good, "policies": [
        {"schema_id": LR.POLICY_SCHEMA, "version": 1, "prior_policy_id": None, "kind": "CHAMPION",
         "route": "SOURCE_REVIEW", "scope": LR.SCOPE, "proposer": LR.PROPOSER}], "reviews": []}
    LR.validate_routing(routing)
    for selection, code in ((dict(good, b4_receipt_id=FAKE_B4.upper()), "SELECTION_FIELD_VALUE_INVALID"),
                            (dict(good, b4_receipt_id=FAKE_B2), "SELECTION_FIELD_VALUE_INVALID"),
                            (dict(good, case_slot="case-03"), "SELECTION_FIELD_VALUE_INVALID"),
                            (dict(good, b2_receipt_id="b3research:sha256:" + "c" * 64), "SELECTION_FIELD_VALUE_INVALID"),
                            (dict(good, case_slot=1), "SELECTION_FIELD_TYPE_INVALID"),
                            (dict(good, extra="x"), "SELECTION_UNKNOWN_FIELD"),
                            ({"b4_receipt_id": FAKE_B4}, "SELECTION_FIELD_MISSING")):
        with pytest.raises(LR.RoutingStop) as excinfo:
            LR.validate_routing(dict(routing, selection=selection))
        assert str(excinfo.value) == code, selection
    # unusable or overlapping inputs refuse before any read, copy or native verifier; nothing is echoed
    methods_scratch, _ = methods_run
    out = _jwrite(tmp_path / "o.json", {"x": 1})
    rpath = _jwrite(tmp_path / "r.json", routing)
    fake_b4 = tmp_path / "fake-b4"
    for name in ("inputs", "journal"):
        (fake_b4 / name).mkdir(parents=True)
    (fake_b4 / "plan.json").write_text("{}")
    (fake_b4 / "receipt.json").write_text("{}")
    cases = {"relative": dict(b4_scratch=Path("b4")), "inside-repo": dict(b4_scratch=REPO_ROOT / "docs"),
             "overlap": dict(outcomes=fake_b4 / "receipt.json"), "missing": dict(routing=tmp_path / "nope.json")}
    for label, over in cases.items():
        args = dict(command="run", b4_scratch=fake_b4, methods_scratch=methods_scratch, outcomes=out, routing=rpath,
                    expected_review=[], scratch_dir=(tmp_path / ("s-" + label)).resolve())
        args.update(over)
        result = CLI.run_safe(_args(**args))
        assert result["status"] == "STOPPED" and result["reason_code"] in ("INPUT_PATH_UNUSABLE", "INPUT_PATHS_OVERLAP"), label
        assert not (tmp_path / ("s-" + label)).exists()
    # a layout-valid B4-shaped tree with no B4 proof: the real native B4 verifier refuses it (no intent, no LEARN)
    args = dict(command="run", b4_scratch=fake_b4, methods_scratch=methods_scratch, outcomes=out, routing=rpath,
                expected_review=[], scratch_dir=(tmp_path / "s-empty").resolve())
    assert CLI.run_safe(_args(**args)) == {"status": "STOPPED", "reason_code": "SELECTION_CASE_INVALID"}
    (fake_b4 / "inputs" / "case-01").mkdir()
    (fake_b4 / "inputs" / "case-01" / "receipt.json").write_text("{}")
    args = dict(command="run", b4_scratch=fake_b4, methods_scratch=methods_scratch, outcomes=out, routing=rpath,
                expected_review=[], scratch_dir=(tmp_path / "s-fake").resolve())
    assert CLI.run_safe(_args(**args)) == {"status": "STOPPED", "reason_code": "B4_VERIFY_REFUSED"}
    assert not (tmp_path / "s-fake" / "intent.json").exists() and not (tmp_path / "s-fake" / "learn").exists()
    assert str(tmp_path) not in capsys.readouterr().out
    _need_pin()
    ev, pos = fixture(), positive(methods_scratch)
    b4r = _jread(ev["b4"] / "receipt.json")
    core = _receipt(pos["scratch"])["core"]
    a8 = core["a8_return"]
    native = b4r["core"]["cases"][0]
    assert a8["handoff"] == native["handoffs"]["A8"] and a8["handoff"]["authorizes"] == "NOTHING"
    assert a8["handoff"]["dependency"] == "W09_PENDING" and a8["handoff"]["version"] == NR.VERSION
    assert a8["handoff"]["task_id"] == native["tasks"][7]["task_id"] and a8["handoff"]["campaign_id"] == b4r["core"]["campaign_id"]
    assert a8["b4_receipt_id"] == ev["b4_receipt_id"] and a8["handoff_is_approval"] is False
    assert a8["lineage_sha256"] == LR.sha_json(native["lineage"]) and a8["route"] == "FULL_SHARED_CASE"
    assert B4.verify(ev["b4"])["status"] == "VERIFIED" and _tree(ev["b4"]) == ev["b4_tree"]  # B4 never mutated
    learn = pos["learn"]
    # wrong source / case / receipt id, forged rehashed core and a changed tree all refuse before the intent
    bad_sel = {"b4_receipt_id": "b4receipt:sha256:" + "0" * 64, "case_slot": "case-02"}
    for label, over in (("receipt", {"b4_receipt_id": bad_sel["b4_receipt_id"]}), ("slot", {"case_slot": "case-02"}),
                        ("source", {"b2_receipt_id": FAKE_B2})):
        routing, expected = routing_doc(ev, learn, versions=1)
        routing["selection"].update(over)
        result, scratch = b5(tmp_path / label, ev, methods_scratch, routing, expected)
        assert result["reason_code"] == {"receipt": "B4_RECEIPT_ID_MISMATCH", "slot": "SELECTION_CASE_INVALID",
                                         "source": "SELECTION_SOURCE_MISMATCH"}[label], (label, result)
        assert not (scratch / "intent.json").exists()
    forged = (tmp_path / "forged-b4").resolve()
    shutil.copytree(ev["b4"], forged)
    value = _jread(forged / "receipt.json")
    value["core"]["cases"][0]["tasks"][7]["reason"] = "NOT_REQUESTED"  # an A8 slot edited and rehashed by a forger
    value = NR.finalize(value["core"])
    (forged / "receipt.json").write_bytes(json.dumps(value, sort_keys=True, indent=1).encode())
    routing, expected = routing_doc(ev, learn, versions=1)
    routing["selection"]["b4_receipt_id"] = value["receipt_id"]
    assert b5(tmp_path / "forged", ev, methods_scratch, routing, expected, b4=forged)[0]["reason_code"] == "B4_VERIFY_REFUSED"
    changed = (tmp_path / "changed-b4").resolve()
    shutil.copytree(ev["b4"], changed)
    (changed / "inputs" / "case-01" / "inputs" / "case.json").write_bytes(b'{"mutated":true}')
    routing, expected = routing_doc(ev, learn, versions=1)
    assert b5(tmp_path / "changed", ev, methods_scratch, routing, expected, b4=changed)[0]["reason_code"] == "B4_VERIFY_REFUSED"
    # refused / missing prerequisites: a genuine SOURCE_REVIEW B4 campaign never consumed A3/A4
    manifest = _jwrite(tmp_path / "src-manifest.json", {"schema_id": NR.MANIFEST_SCHEMA, "cases": [
        {"source_kind": "B2", "receipt_id": ev["b2_receipt_id"], "route": "SOURCE_REVIEW"}]})
    src = B4.run(manifest, ev["ev"], (tmp_path / "src-b4").resolve())
    routing, expected = routing_doc(ev, learn, versions=1)
    routing["selection"]["b4_receipt_id"] = src["receipt_id"]
    result = b5(tmp_path / "src", ev, methods_scratch, routing, expected, b4=(tmp_path / "src-b4").resolve())[0]
    assert result == {"status": "STOPPED", "reason_code": "PREREQUISITES_NOT_CONSUMED"}
    # an approval bound to another (older) handoff never replays here; a sealed scratch is never re-run
    routing, expected = routing_doc(ev, learn, binding_over={"handoff_task_id": src_task(tmp_path / "src-b4")})
    assert b5(tmp_path / "replay", ev, methods_scratch, routing, expected)[0]["reason_code"] == "APPROVAL_BINDING_MISMATCH"
    assert (tmp_path / "replay" / "b5" / "quarantine.json").exists() and not (tmp_path / "replay" / "b5" / "receipt.json").exists()
    again = CLI.run_safe(_args(command="run", b4_scratch=ev["b4"], methods_scratch=methods_scratch,
                               outcomes=ev["packet_path"], routing=_jwrite(tmp_path / "again.json", pos["routing"]),
                               expected_review=pos["expected"], scratch_dir=pos["scratch"]))
    assert again == {"status": "STOPPED", "reason_code": "SCRATCH_NOT_EMPTY"} and _tree(pos["scratch"]) == pos["tree"]


def src_task(b4: Path) -> str:
    return _jread(b4 / "receipt.json")["core"]["cases"][0]["handoffs"]["A8"]["task_id"]


# ------------------------------------------------------------------ R002


def test_b5a_frozen_forecast_binding(tmp_path, methods_run, bound_forecast):
    _need_pin()
    ev, pos = fixture(), positive(methods_run[0])
    core = _receipt(pos["scratch"])["core"]
    b = core["forecast_binding"]
    case_dir = ev["b4"] / "inputs" / "case-01"
    spine = _jread(case_dir / "inputs" / "spine" / "receipt.json")
    forecast = ev["forecast"]
    sc, fc, row = spine["core"], forecast["core"], _row(forecast)
    target = sc["a1_scout"]["target"]
    assert b["spine_receipt_id"] == spine["receipt_id"] and b["forecast_receipt_id"] == forecast["receipt_id"]
    assert b["w01_receipt_id"] == sc["w01"]["receipt_id"] and b["witness_id"] == sc["w01"]["witness_id"]
    assert b["forecast_code_identity"] == fc["code_identity"] and b["cohort_membership_sha256"] == fc["cohort"]["membership_sha256"]
    assert (b["market_id"], b["event_id"], b["condition_id"], b["question_sha256"], b["rule_sha256"]) == (
        target["market_id"], target["event_id"], target["condition_id"], target["question_sha256"], target["rule_sha256"])
    assert b["yes_label"] == row["yes_label"] == "Yes" and b["decision_time"] == row["decision_time"] == B1.DECISION
    assert b["grounding_receipt_id"] == fc["source_grounding"]["receipt_id"] == sc["a1_scout"]["grounding_receipt_id"]
    assert b["source_reference_ids"] == sorted(sc["a2_research"]["raw_evidence_reference_ids"])
    assert b["methods"] == {m: {"status": fc["forecasts"][row["case_id"]]["methods"][m]["status"],
                                "p_yes": fc["forecasts"][row["case_id"]]["methods"][m]["p_yes"],
                                "lineage": FE.LINEAGE[m]} for m in FE.METHODS}
    assert b["is_a3_child_forecast"] is False and b["wang_is_exogenous"] is False and b["corpus_class"] == "SANITIZED_SYNTHETIC"
    b4r = _jread(ev["b4"] / "receipt.json")
    selected = LR.select_handoff(b4r, pos["routing"]["selection"])
    assert LR.bind_forecast(spine, forecast, selected) == b

    def refused(mutate, which="forecast"):
        s, f, sel = copy.deepcopy(spine), copy.deepcopy(forecast), copy.deepcopy(selected)
        mutate({"spine": s, "forecast": f, "selected": sel}[which])
        with pytest.raises(Exception) as excinfo:  # a closed stop (ours or the native binder's), never a binding
            LR.bind_forecast(s, f, sel)
        return str(excinfo.value)
    foreign = _jread(bound_forecast[0] / "receipt.json")  # a real, verified forecast of another (B1-B) cohort
    assert refused(lambda f: f.update(foreign)) == "FORECAST_FOREIGN"
    assert refused(lambda f: f["core"].update(corpus_class="LOCAL_REAL_PIT")) == "FORECAST_NOT_SYNTHETIC"
    assert refused(lambda s: s["core"]["forecast_diagnostic"].update(is_a3_child_forecast=True), "spine") in (
        "A3_DIAGNOSTIC_LINEAGE_INVALID", "FORECAST_BINDING_MISMATCH")
    assert refused(lambda sel: sel["a3_forecast"].update(is_a3_child_forecast=True), "selected") == "A3_DIAGNOSTIC_LINEAGE_INVALID"
    assert refused(lambda s: s["core"]["a1_scout"]["target"].update(rule_sha256="0" * 64), "spine") in (
        "FORECAST_TARGET_SCOPE_MISMATCH", "FORECAST_BINDING_MISMATCH")
    assert refused(lambda s: s["core"]["a2_research"].update(raw_evidence_reference_ids=["x"]), "spine") in (
        "FORECAST_SOURCE_REFERENCE_MISMATCH", "FORECAST_BINDING_MISMATCH")
    assert refused(lambda s: s.update(receipt_id="b1spine:sha256:" + "0" * 64), "spine") == "NESTED_SPINE_MISMATCH"
    assert refused(lambda sel: sel["lineage"].update(target_market_id="0x" + "0" * 64), "selected") == "FORECAST_TARGET_MISMATCH"
    assert refused(lambda sel: sel["lineage"].update(grounding_receipt_id="srcground:sha256:" + "0" * 64), "selected") \
        == "FORECAST_GROUNDING_MISMATCH"
    two = lambda f: f["core"]["targets"].append(dict(_row(f), case_id="t-other"))  # noqa: E731
    assert refused(two) == "FORECAST_TARGET_NOT_SELECTED"  # the native SP binder refuses a second selected row
    # a changed nested forecast is refused by the unmodified native FE verifier inside the B4 verified tree
    changed = (tmp_path / "b4-fc").resolve()
    shutil.copytree(ev["b4"], changed)
    fc_receipt = _forecast_dir(changed) / "receipt.json"
    value = _jread(fc_receipt)
    value["core"]["forecasts"][row["case_id"]]["methods"][FE.MARKET]["p_yes"] = "0.5"
    fc_receipt.write_bytes(json.dumps(FE.finalize_receipt(value["core"]), sort_keys=True, indent=1).encode())
    assert FCLI.verify(_forecast_dir(changed))["status"] == "TAMPER_DETECTED"
    routing, expected = routing_doc(ev, pos["learn"], versions=1)
    assert b5(tmp_path / "fc", ev, methods_run[0], routing, expected, b4=changed)[0]["reason_code"] == "B4_VERIFY_REFUSED"


# ------------------------------------------------------------------ R003


def _learn_variant(ev: dict, tmp: Path, name: str, value: dict) -> dict:
    return reviewer_learning(ev, _jwrite(tmp / (name + ".json"), value))


def test_b5a_native_later_scoring(tmp_path, methods_run, monkeypatch):
    # unconditional: the native clock gate the frozen forecast itself applies (no pin needed)
    row = {"outcome_labels": ["Yes", "No"], "yes_label": "Yes", "decision_time": B1.DECISION}
    outcome = {"label": "No", "resolved_time": RESOLVED, "known_time": KNOWN, "provenance": "SANITIZED_SYNTHETIC_LABEL"}
    assert FE.resolve_outcome(row, None, "SANITIZED_SYNTHETIC", ORIGINAL_CUTOFF) == (None, "UNRESOLVED")
    assert FE.resolve_outcome(row, outcome, "SANITIZED_SYNTHETIC", ORIGINAL_CUTOFF) == (None, "OUTCOME_AFTER_SCORING_CUTOFF")
    assert FE.resolve_outcome(row, outcome, "SANITIZED_SYNTHETIC", LEARNING_CUTOFF) == (0, None)
    # F3 unconditional: unscored is not pre-outcome (strictly null frozen outcome, one UNRESOLVED, decision < cutoff)
    nulls = {"targets": [{"case_id": "t-cpi", "outcome": None}]}
    pre = {"case_id": "t-cpi", "decision_time": B1.DECISION, "original_scoring_cutoff": ORIGINAL_CUTOFF,
           "original_scoring_denominators": {"selected": 1, "scorable": 0, "not_scorable_by_reason": {"UNRESOLVED": 1}}}
    LR.require_pre_outcome(nulls, pre)
    after = {"selected": 1, "scorable": 0, "not_scorable_by_reason": {"OUTCOME_AFTER_SCORING_CUTOFF": 1}}
    for label, cases_, over in (
            ("known", {"targets": [{"case_id": "t-cpi", "outcome": outcome}]}, {}),
            ("after-cutoff", nulls, {"original_scoring_denominators": after}),
            ("absent", {"targets": [{"case_id": "t-cpi"}]}, {}), ("duplicate", {"targets": nulls["targets"] * 2}, {}),
            ("foreign", {"targets": [{"case_id": "t-other", "outcome": None}]}, {}),
            ("scored", nulls, {"original_scoring_denominators": dict(pre["original_scoring_denominators"], scorable=1)}),
            ("cutoff", nulls, {"original_scoring_cutoff": B1.DECISION})):
        with pytest.raises(LR.RoutingStop) as excinfo:
            LR.require_pre_outcome(cases_, dict(pre, **over))
        assert str(excinfo.value) == "ORIGINAL_NOT_PRE_OUTCOME", label
    _need_pin()
    ev = fixture()
    # F3 world, built (fixture setup, existing pinned harness) before B5 dispatch is guarded: the original B1-A
    # builder's non-null matching label, known 2026-09-17, after the original cutoff
    known = sealed_world("b5a-known-")
    dispatched = _no_dispatch(monkeypatch)
    pos = positive(methods_run[0])
    assert dispatched == []
    core = _receipt(pos["scratch"])["core"]
    learning, binding = core["learning"], core["forecast_binding"]
    native = _jread(pos["scratch"] / "learn" / "receipt.json")
    assert learning["learning_receipt_id"] == native["receipt_id"] == pos["learn"]["receipt_id"]
    assert learning["learning_code_identity"] == LCLI.code_identity()
    c = learning["clocks"]
    assert (c["decision_time"], c["original_scoring_cutoff"], c["known_time"], c["available_time"], c["learning_cutoff"]) == (
        B1.DECISION, ORIGINAL_CUTOFF, KNOWN, KNOWN, LEARNING_CUTOFF) and c["resolved_time"] == RESOLVED
    assert c["clock_basis"] == "CALLER_ASSERTED_KNOWN_TIME"
    # the original n=1 case stays historically unscored; the later synthetic label makes it scorable = 1
    assert binding["original_scoring_denominators"]["scorable"] == 0
    assert binding["original_scoring_denominators"]["not_scorable_by_reason"] == {"UNRESOLVED": 1}
    assert learning["case_state"] == LF.SCORABLE and learning["y"] == 0
    assert learning["outcome_denominators"]["scorable"] == 1 == learning["scoring_denominators"]["scorable"]
    fc = ev["forecast"]["core"]
    assert native["core"]["upstream"]["original_forecasts_sha256"] == LF._sha(fc["forecasts"])  # p unchanged
    assert native["core"]["upstream"]["original_scoring_snapshot_sha256"] == LF._sha(fc["scoring"])
    for m, per in learning["per_case"][binding["case_id"]].items():
        got = FE.score_one(FE.Decimal(binding["methods"][m]["p_yes"]), 0)
        assert per == {"brier": FE._q(got["brier"]), "log_loss": FE._q(got["log_loss"])}, m
    assert _jread(_forecast_dir(ev["b4"]) / "receipt.json") == ev["forecast"] and _tree(ev["b4"]) == ev["b4_tree"]
    # native semantics for every later-record defect; each is explicit non-promotion (never a candidate)
    f = ev["forecast"]
    later = "2026-11-01T00:00:00Z"
    variants = {
        "missing": (packet(f, records=[record(f, case_id="t-foreign")]), LF.MISSING, "NO_OUTCOME_RECORD"),
        "late": (packet(f, records=[record(f, known_time=later)]), LF.LATE, "AVAILABLE_AFTER_LEARNING_CUTOFF"),
        "duplicate": (packet(f, records=[record(f), record(f)]), LF.DISPUTED, "DUPLICATE_OUTCOME"),
        "disputed": (packet(f, records=[record(f), record(f, outcome_label="Yes")]), LF.DISPUTED, "CONFLICTING_OUTCOME"),
        "clock": (packet(f, records=[record(f, known_time="2026-09-15T00:00:00Z")]), LF.EXCLUDED, "CLOCK_INCONSISTENT"),
        "label": (packet(f, records=[record(f, outcome_label="Maybe")]), LF.EXCLUDED, "OUTCOME_LABEL_UNKNOWN"),
        "before": (packet(f, records=[record(f, resolved_time="2026-06-01T00:00:00Z", known_time="2026-06-01T00:00:00Z")]),
                   LF.EXCLUDED, "RESOLVED_BEFORE_DECISION"),
        "foreign-class": (packet(f, records=[record(f, evidence_class="CALLER_IMPORTED_UNVERIFIED")]), LF.EXCLUDED,
                          "EVIDENCE_CLASS_MISMATCH"),
        "correction": (packet(f, records=[record(f), record(f, known_time=later, outcome_label="Yes")]), LF.SCORABLE, None),
    }
    b4r = _jread(ev["b4"] / "receipt.json")
    selected = LR.select_handoff(b4r, pos["routing"]["selection"])
    for name, (value, state, reason) in variants.items():
        learn = _learn_variant(ev, tmp_path, name, value)
        facts = LR.learning_facts(learn, binding)
        assert (facts["case_state"], facts["case_reason"]) == (state, reason), name
        routing, expected = routing_doc(ev, learn, versions=2)
        rf = LR.route_facts(selected, binding, facts)
        if state != LF.SCORABLE:
            with pytest.raises(LR.RoutingStop) as excinfo:  # even an exactly bound approval cannot route unscored data
                LR.decide_routes(routing, expected, rf)
            assert str(excinfo.value) == "CANDIDATE_NOT_ELIGIBLE", name
        v1, e1 = routing_doc(ev, learn, versions=1)
        assert LR.decide_routes(v1, e1, rf)["outcome"] == "NO_CHANGE_NO_APPROVED_CANDIDATE", name
        if name == "correction":
            assert [k["status"] for k in facts["corrections"]] == ["CORRECTION_AFTER_CUTOFF_LABEL_CHANGED"]
    with pytest.raises(FE.EvaluationStop):  # a foreign forecast receipt is a whole-packet native refusal
        _learn_variant(ev, tmp_path, "foreign", packet(f, forecast_receipt_id="fcsteval:sha256:" + "0" * 64))
    # one full sealed NO_CHANGE run on a missing outcome: no candidate run, champion planned only
    missing = _jwrite(tmp_path / "missing-run.json", variants["missing"][0])
    learn = reviewer_learning(ev, missing)
    routing, expected = routing_doc(ev, learn, versions=1)
    result, scratch = b5(tmp_path / "nochange", ev, methods_run[0], routing, expected, packet_path=missing)
    assert result["status"] == "RUN_COMPLETE" and result["outcome"] == "NO_CHANGE_NO_APPROVED_CANDIDATE"
    assert [d["execution"] for d in result["decisions"]] == ["PLANNED_ONLY"]
    assert sorted(p.name for p in (scratch / "next").iterdir()) == ["evidence"] and _verify(scratch)["status"] == "VERIFIED"
    # F1: two distinct valid outcome packets for the same genuine pre-outcome forecast, each native-VERIFIED
    alt = (tmp_path / "alt-learn").resolve()
    assert LCLI.run(_forecast_dir(ev["b4"]), ev["packet_path"], alt)["status"] == "RUN_COMPLETE"
    assert LCLI.verify(alt)["status"] == "VERIFIED" == LCLI.verify(scratch / "learn")["status"]
    forged = (tmp_path / "f1-forged").resolve()
    shutil.copytree(scratch, forged)
    shutil.rmtree(forged / "learn")
    shutil.copytree(alt, forged / "learn")  # outer outcomes and intent stay committed to the missing packet
    with monkeypatch.context() as m:
        m.setattr(CLI, "_learned", _no_join)
        _reseal(forged)  # every outer derived field, inventory and id recomputed: self-consistent without the join
        assert _verify(forged)["status"] == "VERIFIED"  # the old-head acceptance (no stale hash is left to catch it)
    assert (forged / "inputs" / "outcomes.json").read_bytes() == missing.read_bytes()
    kept = _tree(forged)
    assert _verify(forged) == {"status": "TAMPER_DETECTED", "failures": ["RECOMPUTE_REFUSED:LEARNING_INPUT_MISMATCH"],
                               "receipt_id": None, "network_attempts": 0} and _tree(forged) == kept
    # F1 at the post-intent LEARN boundary: the real native run consumes another valid packet -> quarantine, no seal
    real_learn, runs = LCLI.run, []
    with monkeypatch.context() as m:
        m.setattr(LCLI, "run", lambda fc, out, sc, *a, **k: real_learn(fc, ev["packet_path"], sc))
        m.setattr(B4, "run", lambda *a, **k: runs.append(1))
        result, sub_scratch = b5(tmp_path / "f1-run", ev, methods_run[0], routing, expected, packet_path=missing)
    assert result == {"status": "STOPPED", "reason_code": "LEARNING_INPUT_MISMATCH"} and runs == []
    assert _jread(sub_scratch / "quarantine.json")["reason"] == "LEARNING_INPUT_MISMATCH"
    assert not (sub_scratch / "receipt.json").exists() and not (sub_scratch / "next").exists()
    assert LCLI.verify(sub_scratch / "learn")["status"] == "VERIFIED"  # preserved native diagnostic, never retried
    # F3: original matching outcome already frozen but known after the original cutoff -> unscored, not pre-outcome
    denominators = known["forecast"]["core"]["scoring"]["denominators"]
    assert (denominators["selected"], denominators["scorable"], denominators["not_scorable_by_reason"]) == (
        1, 0, {"OUTCOME_AFTER_SCORING_CUTOFF": 1})
    later = _jwrite(tmp_path / "known-later.json", packet(known["forecast"]))
    known_learn = reviewer_learning(known, later)
    routing3, expected3 = routing_doc(known, known_learn)
    calls = []
    with monkeypatch.context() as m:
        m.setattr(LCLI, "run", lambda *a, **k: calls.append(1))
        m.setattr(B4, "run", lambda *a, **k: calls.append(1))
        result, known_scratch = b5(tmp_path / "f3", known, methods_run[0], routing3, expected3, packet_path=later)
    assert result == {"status": "STOPPED", "reason_code": "ORIGINAL_NOT_PRE_OUTCOME"} and calls == []
    assert not (known_scratch / "intent.json").exists() and not (known_scratch / "receipt.json").exists()
    # the original known-outcome shape (label already frozen before the original cutoff) is never "newly learned"
    early = copy.deepcopy(binding)
    early["original_scoring_cutoff"] = "2026-12-31T00:00:00Z"
    early_learn = copy.deepcopy(native)
    early_learn["core"]["upstream"]["original_scoring_cutoff"] = early["original_scoring_cutoff"]
    with pytest.raises(LR.RoutingStop) as excinfo:
        LR.learning_facts(early_learn, early)
    assert str(excinfo.value) == "LEARNING_CLOCK_INVALID"
    scored = copy.deepcopy(binding)
    scored["original_scoring_denominators"]["scorable"] = 1
    with pytest.raises(LR.RoutingStop) as excinfo:
        LR.learning_facts(native, scored)
    assert str(excinfo.value) == "ORIGINAL_ALREADY_SCORED"


# ------------------------------------------------------------------ R004


def test_b5a_native_proposal_denominators(tmp_path, methods_run):
    _need_pin()
    pos = positive(methods_run[0])
    core = _receipt(pos["scratch"])["core"]
    native = _jread(pos["scratch"] / "learn" / "receipt.json")["core"]
    learning = core["learning"]
    assert learning["proposal"] == native["proposals"][0]  # the native proposal, byte-for-byte, never re-derived
    p = learning["proposal"]
    assert p["kind"] == "FUTURE_RESEARCH_PROPOSAL" and p["evidence_group"] == {"dimension": "category", "value": "economics"}
    assert p["reasons"] == ["FORECAST_ABSTENTION", "INSUFFICIENT_SAMPLE"] and p["source_forecast_receipt_id"] == \
        core["forecast_binding"]["forecast_receipt_id"]
    assert p["authority"].startswith("ADVISORY_ONLY") and p["alpha_link"]["status"] == LF.ALPHA_UNVERIFIED
    assert learning["outcome_denominators"] == native["outcomes"]["denominators"]
    assert learning["scoring_denominators"] == native["scoring"]["denominators"]
    assert learning["method_denominators"] == {m: v["denominators"] for m, v in native["scoring"]["methods"].items()}
    assert learning["corrections"] == native["outcomes"]["corrections"] == []
    assert learning["record_ledger"] == [{"index": 0, "status": "ADMITTED", "reason": None}]
    assert learning["group"] == {"selected": 1, "scorable": 1, "paired": 0, "sample_status": "INSUFFICIENT_SAMPLE",
                                 "min_group_n": LF.MIN_GROUP_N} and LF.MIN_GROUP_N == 5
    ind = learning["method_denominators"][FE.INDEPENDENT]
    assert (ind["eligible"], ind["abstained"], ind["scored"]) == (1, 1, 0)  # the native abstention is counted, not hidden
    assert learning["scoring_denominators"]["paired_intersection"] == 0 and learning["lift_status"] == "NO_PAIRED_CASES"
    assert learning["automatic_change"] == "NONE_ADVISORY_ONLY" and learning["native_authority"]["refit"] is False
    assert core["accounting"]["a8_successor"]["meaning"] == "VERIFIED_ADVISORY_COMPUTATION_NOT_FORECAST_IMPROVEMENT"
    # unsafe or unbound proposals refuse; a missing approval is explicit NO_CHANGE
    binding = core["forecast_binding"]
    full = _jread(pos["scratch"] / "learn" / "receipt.json")
    for label, mutate in (("two", lambda c: c["proposals"].append(dict(c["proposals"][0], evidence_group={
                              "dimension": "category", "value": "other"}))),
                          ("foreign", lambda c: c["proposals"][0].update(source_forecast_receipt_id="fcsteval:sha256:" + "0" * 64)),
                          ("kind", lambda c: c["proposals"][0].update(kind="QUEUE_ENTRY")),
                          ("id", lambda c: c["proposals"][0].update(proposal_id="learnprop:sha256:" + "Z" * 64))):
        bad = copy.deepcopy(full)
        mutate(bad["core"])
        with pytest.raises(LR.RoutingStop) as excinfo:
            LR.learning_facts(bad, binding)
        assert str(excinfo.value) == "PROPOSAL_NOT_BOUND", label


# ------------------------------------------------------------------ R005


def test_b5a_methods_provenance(tmp_path, methods_run, bound_forecast, monkeypatch):
    mscratch, mreceipt = methods_run
    calls = []
    real = FMICLI.verify
    monkeypatch.setattr(FMICLI, "verify", lambda d: calls.append(Path(d)) or real(d))
    assert FMICLI.verify(mscratch)["status"] == "VERIFIED" and calls == [mscratch]  # native cold verify, no rerun
    monkeypatch.undo()
    out = LR.methods_provenance(mreceipt, "fcsteval:sha256:" + "0" * 64)
    assert out["binding_status"] == "SEPARATE_FIXTURE_NOT_BOUND" and out["methods_receipt_id"] == mreceipt["receipt_id"]
    assert out["fixture_forecast_receipt_id"] == bound_forecast[1]["receipt_id"] == mreceipt["core"]["forecast_receipt"]["receipt_id"]
    assert {c: (v["n"], v["counts"]) for c, v in out["parity"].items()} == {c: (29, {"MATCH": 29}) for c in LR.W09_ANNOTATED}
    assert out["parity"]["R3-06"]["method_class"] == "SOURCE_PORT_UPSTREAM_NOT_EXECUTED" and out["parity"]["R3-06"]["disposition"] == "BLOCKED"
    assert {out["parity"][c]["disposition"] for c in ("R3-20", "R3-22")} == {"ENG_OFFLINE"}
    assert out["upstream_rerun"] is False and out["new_invocation"] is False and out["rights_or_value_claim"] is False
    assert out["score_convention"] == "forecast_evaluation.score_one"

    def refused(mutate, bound="fcsteval:sha256:" + "0" * 64):
        bad = copy.deepcopy(mreceipt)
        mutate(bad["core"])
        with pytest.raises(LR.RoutingStop) as excinfo:
            LR.methods_provenance(bad, bound)
        return str(excinfo.value)
    r306 = next(i for i, e in enumerate(mreceipt["core"]["capability_register"]) if e["capability"] == "R3-06")
    invoked = lambda c: c["capability_register"][r306].update(method_class=FMICLI.FMI.EXECUTED)  # noqa: E731
    assert refused(invoked) == "METHODS_INVOCATION_CLAIM_INVALID"  # a fake R3-06 invocation claim
    assert refused(lambda c: c["capability_register"][r306].update(disposition="ENG_OFFLINE")) == "METHODS_INVOCATION_CLAIM_INVALID"
    assert refused(lambda c: c["metric_parity"]["R3-20"]["counts"].update(MISMATCH=1)) == "METHODS_PARITY_NOT_EXACT"
    assert refused(lambda c: c.update(schema_id="x")) == "METHODS_RECEIPT_UNSUPPORTED"
    # the B1-B corpus is never attached to the B4 one-target fixture: an identical forecast id refuses
    assert refused(lambda c: None, bound=mreceipt["core"]["forecast_receipt"]["receipt_id"]) == "METHODS_FIXTURE_UNEXPECTEDLY_BOUND"
    _need_pin()
    pos = positive(mscratch)
    core = _receipt(pos["scratch"])["core"]
    assert core["methods"] == LR.methods_provenance(mreceipt, core["forecast_binding"]["forecast_receipt_id"])
    assert core["methods"]["fixture_forecast_receipt_id"] != core["forecast_binding"]["forecast_receipt_id"]
    assert _tree(pos["scratch"] / "inputs" / "methods") == _tree(mscratch)


# ------------------------------------------------------------------ R007


def test_b5a_actual_next_consumer(tmp_path, methods_run):
    _need_pin()
    ev, pos = fixture(), positive(methods_run[0])
    assert pos["b4_runs"] == 1  # exactly one native candidate consumer run
    scratch = pos["scratch"]
    core = _receipt(scratch)["core"]
    by = {d["kind"]: d for d in core["decisions"]}
    assert list(by) == ["CHAMPION", "CANDIDATE", "ROLLBACK"] and core["policy"]["outcome"] == "ROLLED_BACK_TO_CHAMPION"
    champion, candidate = by["CHAMPION"], by["CANDIDATE"]
    # the plans are the real native planner over the same verified B2 tree + exact manifest bytes
    evidence = scratch / "next" / "evidence"
    for d in core["decisions"]:
        raw = LR.manifest_bytes(d["route"], ev["b2_receipt_id"])
        summary, _ = B4._inventory(evidence, json.loads(raw))
        plan_doc = NR.build_plan(json.loads(raw), B4._bound(summary, raw))
        assert d["plan"]["plan_id"] == plan_doc["plan_id"] and d["plan"]["campaign_id"] == plan_doc["plan"]["campaign_id"]
        assert d["plan"]["task_ids"] == {t["role"]: t["task_id"] for t in plan_doc["plan"]["cases"][0]["tasks"]}
    assert champion["plan"]["requested_roles"] == ["A1", "A2"] and champion["execution"] == "PLANNED_ONLY"
    assert candidate["plan"]["requested_roles"] == ["A1", "A2", "A3", "A4"] and candidate["execution"] == "EXECUTED_NATIVE_B4"
    assert core["comparison"]["retained_roles"] == ["A1", "A2"] and core["comparison"]["added_roles"] == ["A3", "A4"]
    prior = _jread(ev["b4"] / "receipt.json")["core"]
    assert len({prior["campaign_id"], champion["plan"]["campaign_id"], candidate["plan"]["campaign_id"]}) == 3
    # the actual candidate B4 receipt: cold verified, exactly the planned ids, A1-A4 consumed, A5-A7 not requested
    cand = scratch / "next" / "candidate_b4"
    assert B4.verify(cand)["status"] == "VERIFIED"
    native = _jread(cand / "receipt.json")
    assert native["receipt_id"] == candidate["candidate"]["b4_receipt_id"] and native["core"]["plan_id"] == candidate["plan"]["plan_id"]
    rows = {t["role"]: t for t in native["core"]["cases"][0]["tasks"]}
    assert [r for r in NR.ROLES if rows[r]["status"] == "COMPLETED_CONSUMED"] == ["A1", "A2", "A3", "A4"]
    assert all((rows[r]["status"], rows[r]["reason"]) == ("SKIPPED", "NOT_REQUESTED") for r in ("A5", "A6", "A7"))
    assert (rows["A8"]["reason"], rows["A9"]["reason"]) == ("W09_PENDING", "W10_PENDING")
    assert candidate["candidate"]["consumer_ids"] == {r: rows[r]["consumer_id"] for r in ("A1", "A2", "A3", "A4")}
    assert rows["A4"]["dependencies"] == [rows[r]["consumer_id"] for r in ("A1", "A2", "A3")]  # paired dependency
    assert rows["A3"]["projection"]["forecast"]["receipt_id"] == core["forecast_binding"]["forecast_receipt_id"]
    assert rows["A3"]["projection"]["new_dispatches"] == 0 and native["core"]["new_activity"]["hermes_dispatches"] == 0
    assert _jread(scratch / "next" / "candidate_manifest.json")["cases"][0]["route"] == "FORECAST_REVIEW"
    # the route the native run consumed is the one the approved v2 policy selected (bound to the exact proposal)
    v2 = pos["routing"]["policies"][1]
    assert candidate["policy_id"] == LR.ident("policy", v2) and v2["binding"]["proposal_id"] == core["learning"]["proposal"]["proposal_id"]
    assert candidate["review_id"] == pos["expected"][0]
    # no fake downstream proof: an edited candidate projection is refused by native recomputation and by B5
    target = (tmp_path / "forged-candidate").resolve()
    shutil.copytree(scratch, target)
    value = _jread(target / "next" / "candidate_b4" / "receipt.json")
    value["core"]["cases"][0]["tasks"][2]["native_status"] = "ADMITTED"
    (target / "next" / "candidate_b4" / "receipt.json").write_bytes(
        json.dumps(NR.finalize(value["core"]), sort_keys=True, indent=1).encode())
    result = _verify(target)
    assert result["status"] == "TAMPER_DETECTED" and result["failures"][0] == "RECOMPUTE_REFUSED:CANDIDATE_VERIFY_REFUSED"


# ------------------------------------------------------------------ R008


def test_b5a_rollback_and_recovery(tmp_path, methods_run, monkeypatch):
    # unconditional: resume never steals a lock and never invents an attempt
    empty = (tmp_path / "empty").resolve()
    empty.mkdir()
    assert _resume(empty) == {"status": "STOPPED", "reason_code": "NOTHING_IN_FLIGHT"}
    (empty / "active.lock").write_text("{}")
    assert _resume(empty) == {"status": "STOPPED", "reason_code": "WRITER_LOCK_PRESENT"}
    assert _verify(empty) == {"status": "STOPPED", "reason_code": "ACTIVE_WRITER_PRESENT"}
    _need_pin()
    ev, pos = fixture(), positive(methods_run[0])
    core = _receipt(pos["scratch"])["core"]
    by = {d["kind"]: d for d in core["decisions"]}
    back, champion = by["ROLLBACK"], by["CHAMPION"]
    # identical native input legitimately yields the identical native plan; the logical decisions stay distinct
    assert back["plan"]["plan_id"] == champion["plan"]["plan_id"] and back["plan"]["requested_roles"] == ["A1", "A2"]
    assert back["execution"] == "PLANNED_ONLY" and back["restores_policy_id"] == champion["policy_id"]
    assert len({d["decision_id"] for d in core["decisions"]}) == 3 and core["comparison"]["rollback_restores_champion_plan"]
    assert back["next_decision_key"] == "next-rollback-01" != by["CANDIDATE"]["next_decision_key"]
    assert pos["b4_runs"] == 1  # rollback never re-runs a native campaign
    learn = pos["learn"]
    # unauthorized / downgraded / repeated rollback chains refuse before any write beyond the verified inputs
    for label, (kwargs, code) in {
            "repeat-key": ({"keys": ("same-key-01", "same-key-01")}, "NEXT_DECISION_REPEATED"),
            "self": ({"review_over": {3: {"reviewer": {"kind": LR.REVIEWER_KIND, "id": "b5a-a8-learning-return"}}}},
                     "SELF_APPROVAL_REFUSED"),
            "wrong-outcome": ({"review_over": {3: {"outcome": "APPROVED_DIAGNOSTIC_ONLY"}}}, "REVIEW_OUTCOME_INVALID")}.items():
        routing, expected = routing_doc(ev, learn, **kwargs)
        result, scratch = b5(tmp_path / label, ev, methods_run[0], routing, expected)
        assert result == {"status": "STOPPED", "reason_code": code}, label
        assert not scratch.exists()
    # interruption after the durable intent and before LEARN: quarantined once, never retried, never sealed
    routing, expected = routing_doc(ev, learn)
    real_learn = LCLI.run
    seen = []
    monkeypatch.setattr(LCLI, "run", lambda *a, **k: (seen.append(1), (_ for _ in ()).throw(_Interrupt()))[1])
    with pytest.raises(_Interrupt):
        CLI.run(ev["b4"], methods_run[0], ev["packet_path"], _jwrite(tmp_path / "i1.json", routing), expected,
                (tmp_path / "i1").resolve())
    monkeypatch.setattr(LCLI, "run", real_learn)
    s1 = (tmp_path / "i1").resolve()
    assert seen == [1] and (s1 / "intent.json").exists() and not (s1 / "receipt.json").exists()
    assert not (s1 / "active.lock").exists() and not (s1 / "learn").exists()
    assert _jread(s1 / "quarantine.json")["reason"] == "INTERRUPTED_IN_FLIGHT"
    before = _tree(s1)
    assert _resume(s1) == {"status": "QUARANTINED", "reason_code": "INTERRUPTED_IN_FLIGHT", "network_attempts": 0}
    assert _verify(s1) == {"status": "STOPPED", "reason_code": "SCRATCH_LAYOUT_INVALID"} and _tree(s1) == before
    rerun = CLI.run_safe(_args(command="run", b4_scratch=ev["b4"], methods_scratch=methods_run[0], outcomes=ev["packet_path"],
                               routing=_jwrite(tmp_path / "i1b.json", routing), expected_review=expected, scratch_dir=s1))
    assert rerun == {"status": "STOPPED", "reason_code": "SCRATCH_NOT_EMPTY"} and _tree(s1) == before
    # interruption after the nested candidate result: learn/ and candidate outputs preserved, no replay or retry
    real_run = B4.run
    runs = []
    monkeypatch.setattr(B4, "run", lambda *a, **k: (runs.append(1), real_run(*a, **k), (_ for _ in ()).throw(_Interrupt()))[1])
    with pytest.raises(_Interrupt):
        CLI.run(ev["b4"], methods_run[0], ev["packet_path"], _jwrite(tmp_path / "i2.json", routing), expected,
                (tmp_path / "i2").resolve())
    monkeypatch.setattr(B4, "run", real_run)
    s2 = (tmp_path / "i2").resolve()
    assert runs == [1] and (s2 / "learn" / "receipt.json").exists() and (s2 / "next" / "candidate_b4" / "receipt.json").exists()
    assert not (s2 / "receipt.json").exists() and _jread(s2 / "quarantine.json")["reason"] == "INTERRUPTED_IN_FLIGHT"
    kept = _tree(s2)
    assert _resume(s2)["status"] == "QUARANTINED" and _tree(s2) == kept
    # a hard stop that left only the intent (no quarantine record yet): resume records it, never re-runs
    os.unlink(s2 / "quarantine.json")
    calls = []
    monkeypatch.setattr(LCLI, "run", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(B4, "run", lambda *a, **k: calls.append(1))
    assert _resume(s2) == {"status": "QUARANTINED", "reason_code": "INTERRUPTED_IN_FLIGHT", "network_attempts": 0}
    assert calls == [] and _jread(s2 / "quarantine.json")["intent_id"] == _jread(s2 / "intent.json")["intent_id"]
    monkeypatch.undo()
    # a sealed scratch: resume only verifies (cold verify is not a new attempt) and nothing changes
    calls = []
    monkeypatch.setattr(LCLI, "run", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(B4, "run", lambda *a, **k: calls.append(1))
    assert _resume(pos["scratch"])["status"] == "SEALED_VERIFIED" and calls == [] and _tree(pos["scratch"]) == pos["tree"]


# ------------------------------------------------------------------ R009


def test_b5a_strict_safety_and_canonical(tmp_path, methods_run, monkeypatch, capsys):
    mscratch = methods_run[0]
    secret = "sk-" + "A1b2C3d4" * 5
    good = {"schema_id": LR.ROUTING_SCHEMA, "selection": {"b4_receipt_id": FAKE_B4, "case_slot": "case-01",
                                                          "b2_receipt_id": FAKE_B2},
            "policies": [{"schema_id": LR.POLICY_SCHEMA, "version": 1, "prior_policy_id": None, "kind": "CHAMPION",
                          "route": "SOURCE_REVIEW", "scope": LR.SCOPE, "proposer": LR.PROPOSER}], "reviews": []}
    fake_b4 = tmp_path / "fake-b4"
    for name in ("inputs", "journal"):
        (fake_b4 / name).mkdir(parents=True)
    (fake_b4 / "plan.json").write_text("{}")
    (fake_b4 / "receipt.json").write_text("{}")
    (fake_b4 / "inputs" / "case-01").mkdir()
    (fake_b4 / "inputs" / "case-01" / "receipt.json").write_text("{}")
    out = _jwrite(tmp_path / "o.json", {"x": 1})

    def stopped(raw: bytes, *, expected=(), name="s", b4=fake_b4, outcomes=out):
        path = (tmp_path / (name + "-routing.json")).resolve()
        path.write_bytes(raw)
        scratch = (tmp_path / name).resolve()
        result = CLI.run_safe(_args(command="run", b4_scratch=b4, methods_scratch=mscratch, outcomes=outcomes,
                                    routing=path, expected_review=list(expected), scratch_dir=scratch))
        assert not (scratch / "intent.json").exists()
        return result["reason_code"]
    assert stopped(b'{"schema_id":"a","schema_id":"b"}') == "ROUTING_JSON_INVALID"  # duplicate keys
    assert stopped(b'{"x":NaN}') == "ROUTING_JSON_INVALID" and stopped(b"\xff") == "ROUTING_JSON_INVALID"
    assert stopped(b" " * ((1 << 20) + 1)) == "ROUTING_UNREADABLE"
    leak = json.dumps(dict(good, selection=dict(good["selection"], case_slot=secret))).encode()
    assert stopped(leak) == "SECRET_MATERIAL_REJECTED" and secret not in capsys.readouterr().out
    bad_version = copy.deepcopy(good)
    bad_version["policies"][0]["version"] = True  # bool is never an int here
    assert stopped(json.dumps(bad_version).encode()) == "POLICY_FIELD_TYPE_INVALID"
    assert stopped(json.dumps(good).encode(), expected=["b5areview:sha256:" + "0" * 64]) == "EXPECTED_REVIEW_COUNT_MISMATCH"
    assert stopped(json.dumps(good).encode(), expected=["not-an-id"]) == "EXPECTED_REVIEW_ID_INVALID"
    # links, hardlinks and unsafe trees are refused by lstat before any copy (the scratch is never created)
    link = tmp_path / "link-b4"
    try:
        os.symlink(fake_b4, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        link = None
    if link is not None:
        assert stopped(json.dumps(good).encode(), b4=link, name="link") == "INPUT_PATH_UNUSABLE"
    hard, twin = tmp_path / "hard.json", _jwrite(tmp_path / "twin.json", {"x": 1})
    try:
        os.link(twin, hard)
        assert stopped(json.dumps(good).encode(), outcomes=hard, name="hard") == "INPUT_PATH_UNUSABLE"
    except OSError:
        pass
    # a caught nested socket attempt inside a native verifier is never hidden: the run stops with the network code
    seen = []
    monkeypatch.setattr(B4, "verify", _nested_leak(seen, B4.verify))
    assert stopped(json.dumps(good).encode(), name="net") == "NETWORK_ATTEMPT_BLOCKED"
    assert seen and seen[0][1] == 1
    monkeypatch.undo()
    _need_pin()
    ev, pos = fixture(), positive(mscratch)
    learn = pos["scratch"] / "learn"
    # R009 seam on the actual native LEARN receipt: False -> 0 rehashed passes native LCLI.verify, never B5
    target = (tmp_path / "seam").resolve()
    shutil.copytree(pos["scratch"], target)
    receipt = _jread(target / "learn" / "receipt.json")
    assert receipt["core"]["authority"]["paper"] is False
    receipt["core"]["authority"]["paper"] = 0
    forged = LF.finalize_receipt(receipt["core"])
    assert forged["receipt_id"] != _jread(learn / "receipt.json")["receipt_id"]  # canonical bytes do differ
    (target / "learn" / "receipt.json").write_bytes(json.dumps(forged, sort_keys=True, indent=1, ensure_ascii=False).encode())
    assert LCLI.verify(target / "learn")["status"] == "VERIFIED"  # the native Python-equality seam, reproduced end to end
    with pytest.raises(LR.RoutingStop) as excinfo:
        CLI.verified_learning(target / "learn")
    assert str(excinfo.value) == "LEARNING_RECEIPT_NONCANONICAL"
    before = _tree(target)
    result = _verify(target)
    assert result["status"] == "TAMPER_DETECTED" and result["failures"][0] == "RECOMPUTE_REFUSED:LEARNING_RECEIPT_NONCANONICAL"
    assert _tree(target) == before  # no mutation even on failure
    # non-canonical serialization of an otherwise genuine receipt is refused too
    raw = (learn / "receipt.json").read_bytes()
    alt = (tmp_path / "alt").resolve()
    shutil.copytree(pos["scratch"], alt)
    (alt / "learn" / "receipt.json").write_bytes(json.dumps(json.loads(raw), sort_keys=True).encode())
    with pytest.raises(LR.RoutingStop) as excinfo:
        CLI.verified_learning(alt / "learn")
    assert str(excinfo.value) == "LEARNING_RECEIPT_BYTES_NONCANONICAL"
    # the sealed B5 receipt: forged rehashed core, bool/int and non-canonical bytes refuse; verify is read-only
    assert _verify(pos["scratch"]) == _verify(pos["scratch"]) and _tree(pos["scratch"]) == pos["tree"]
    for label, mutate in (("bool", lambda c: c["authority"].update(paper=0)),
                          ("claim", lambda c: c["claims"].update(forecast_improved=True)),
                          ("plan", lambda c: c["decisions"][0]["plan"].update(requested_roles=["A1", "A2", "A3", "A4"]))):
        t = (tmp_path / ("sealed-" + label)).resolve()
        shutil.copytree(pos["scratch"], t)
        value = _receipt(t)
        mutate(value["core"])
        (t / "receipt.json").write_bytes(json.dumps(LR.finalize(value["core"]), sort_keys=True, indent=1,
                                                    ensure_ascii=False).encode())
        assert _verify(t)["failures"] == ["CORE_MISMATCH", "RECEIPT_ID_MISMATCH"], label  # id from the recomputed core
    t = (tmp_path / "sealed-bytes").resolve()
    shutil.copytree(pos["scratch"], t)
    (t / "receipt.json").write_bytes(json.dumps(_receipt(t), sort_keys=True).encode())
    assert _verify(t)["failures"] == ["RECEIPT_BYTES_NONCANONICAL"]
    t = (tmp_path / "sealed-extra").resolve()
    shutil.copytree(pos["scratch"], t)
    (t / "next" / "notes.txt").write_text("x")
    assert _verify(t) == {"status": "TAMPER_DETECTED", "failures": ["RECOMPUTE_REFUSED:NEXT_LAYOUT_INVALID"],
                          "receipt_id": None, "network_attempts": 0}
    # F2: every verified receipt is the byte captured before the call, and the seal is exactly the consumed witness
    routing, expected = routing_doc(ev, pos["learn"])
    scr = lambda frozen: frozen["scratch"]  # noqa: E731
    caller_b4 = _tree(ev["b4"])
    for label, (module, name, mutate, when, code, post, b4_runs, caller) in {
            "b4-handoff": (B4, "verify", lambda p: _rewrite(Path(p) / "receipt.json"), lambda p: Path(p).name == "b4",
                           "EVIDENCE_CHANGED_AFTER_CAPTURE", False, 0, "_verified"),
            "forecast": (FCLI, "verify", lambda p: _rewrite(Path(p) / "receipt.json"), lambda p: True,
                         "EVIDENCE_CHANGED_AFTER_CAPTURE", False, 0, "_verified"),
            "methods": (FMICLI, "verify", lambda p: _rewrite(Path(p) / "receipt.json"), lambda p: True,
                        "EVIDENCE_CHANGED_AFTER_CAPTURE", False, 0, "_verified"),
            "learn": (LCLI, "verify", lambda p: _rewrite(Path(p) / "receipt.json"), lambda p: True,
                      "EVIDENCE_CHANGED_AFTER_CAPTURE", True, 0, "verified_learning"),
            "candidate": (B4, "verify", lambda p: _rewrite(Path(p) / "receipt.json"),
                          lambda p: Path(p).name == "candidate_b4", "EVIDENCE_CHANGED_AFTER_CAPTURE", True, 1, "_route"),
            "b4-after-learn": (LCLI, "run", lambda fc, out, sc: _rewrite(Path(sc).parent / "inputs" / "b4" / "receipt.json"),
                               lambda *a: True, "SCRATCH_CHANGED_BEFORE_SEAL", True, 1, None),
            "registry": (LCLI, "run", lambda fc, out, sc: (Path(sc) / "inputs" / "alpha.sqlite3").write_bytes(b"x"),
                         lambda *a: True, "LEARNING_LAYOUT_INVALID", True, 0, None),
            "copied-forecast": (LCLI, "run", lambda fc, out, sc: _rewrite(Path(sc) / "inputs" / "forecast" / "frozen_cases.json"),
                                lambda *a: True, "LEARNING_INPUT_MISMATCH", True, 0, None),
            "next-evidence": (CLI, "_witness", lambda f, *a: _rewrite(scr(f) / "next" / "evidence" / "case-01" / "receipt.json"),
                              lambda *a: True, "SCRATCH_CHANGED_BEFORE_SEAL", True, 1, None),
            "next-extra": (CLI, "_witness", lambda f, *a: (scr(f) / "next" / "evidence" / "notes").mkdir(),
                           lambda *a: True, "SCRATCH_CHANGED_BEFORE_SEAL", True, 1, None),
            # Side27 follow-up 02: a directory-only change at a closed native layout (no file to hash)
            "candidate-root-dir": (B4, "verify", lambda p: (Path(p) / "side27_empty").mkdir(),
                                   lambda p: Path(p).name == "candidate_b4", "EVIDENCE_CHANGED_AFTER_CAPTURE", True, 1,
                                   "_route"),
            "prior-journal-dir": (LCLI, "run",
                                  lambda fc, out, sc: (Path(sc).parent / "inputs" / "b4" / "journal" / "side27_empty").mkdir(),
                                  lambda *a: True, "SCRATCH_CHANGED_BEFORE_SEAL", True, 1, None)}.items():
        runs = []
        with monkeypatch.context() as m:
            done = _after(m, module, name, mutate, when, caller)
            real_b4 = B4.run
            m.setattr(B4, "run", lambda *a, **k: (runs.append(1), real_b4(*a, **k))[1])
            result, scratch = b5(tmp_path / ("f2-" + label), ev, mscratch, routing, expected)
        assert done == [1] and result == {"status": "STOPPED", "reason_code": code}, (label, result)
        assert not (scratch / "receipt.json").exists() and len(runs) == b4_runs, label  # never a retry or extra B4 run
        if post:  # after the durable intent: one diagnostic quarantine, preserved; resume never re-executes
            assert _jread(scratch / "quarantine.json")["reason"] == code, label
            kept = _tree(scratch)
            assert _resume(scratch)["status"] == "QUARANTINED" and _tree(scratch) == kept, label
            # the caller tree and the selected frozen case are still exactly the captured bytes
            assert _tree(scratch / "inputs" / "b4" / "inputs" / "case-01") == _tree(ev["b4"] / "inputs" / "case-01"), label
        else:  # before the intent: nothing durable, LEARN never started
            assert not (scratch / "intent.json").exists() and not (scratch / "learn").exists(), label
    assert _tree(ev["b4"]) == caller_b4
    # follow-up 02, champion-only: the copied case keeps the native closed case layout (no candidate ever runs)
    champion, champion_expected = routing_doc(ev, pos["learn"], versions=1)
    for label, (module, name, mutate, when, code) in {
            "after-copy": (CLI, "_copy", lambda s, t: (Path(t) / "side27_empty").mkdir(), lambda s, t: Path(t).name == "case-01",
                           "CASE_LAYOUT_INVALID"),
            "before-seal": (CLI, "_witness", lambda f, *a: (scr(f) / "next" / "evidence" / "case-01" / "side27_empty").mkdir(),
                            lambda *a: True, "SCRATCH_CHANGED_BEFORE_SEAL")}.items():
        runs = []
        with monkeypatch.context() as m:
            done = _after(m, module, name, mutate, when)
            real_b4 = B4.run
            m.setattr(B4, "run", lambda *a, **k: (runs.append(1), real_b4(*a, **k))[1])
            result, scratch = b5(tmp_path / ("fu2-champion-" + label), ev, mscratch, champion, champion_expected)
        assert done == [1] and result == {"status": "STOPPED", "reason_code": code}, (label, result)
        assert not (scratch / "receipt.json").exists() and runs == [], label
        assert _jread(scratch / "quarantine.json")["reason"] == code and _resume(scratch)["status"] == "QUARANTINED", label
    result, sealed = b5(tmp_path / "fu2-champion", ev, mscratch, champion, champion_expected)
    assert result["status"] == "RUN_COMPLETE" and _verify(sealed)["status"] == "VERIFIED"
    # sealed trees whose files are byte-identical but whose closed layout gained one empty directory
    for label, source, rel, failures in (
            ("champion-case", sealed, "next/evidence/case-01/side27_empty", ["RECOMPUTE_REFUSED:CASE_LAYOUT_INVALID"]),
            ("candidate-root", pos["scratch"], "next/candidate_b4/side27_empty",
             ["RECOMPUTE_REFUSED:SCRATCH_LAYOUT_INVALID"])):
        t = (tmp_path / ("fu2-sealed-" + label)).resolve()
        shutil.copytree(source, t)
        (t / rel).mkdir()
        assert _tree(t) == _tree(source)  # the file witness alone cannot see it
        assert _verify(t) == {"status": "TAMPER_DETECTED", "failures": failures, "receipt_id": None,
                              "network_attempts": 0}, label
        assert _tree(t) == _tree(source) and (t / rel).is_dir(), label
    # ... and a directory added during cold verify, right after the candidate's own native verify, is refused
    t = (tmp_path / "fu2-during-verify").resolve()
    shutil.copytree(pos["scratch"], t)
    with monkeypatch.context() as m:
        done = _after(m, B4, "verify", lambda p: (Path(p) / "side27_empty").mkdir(),
                      lambda p: Path(p).name == "candidate_b4", "_route")
        result = _verify(t)
    assert done == [1] and result["failures"] == ["RECOMPUTE_REFUSED:EVIDENCE_CHANGED_AFTER_CAPTURE",
                                                  "SCRATCH_CHANGED_DURING_VERIFY"], result
    assert _tree(t) == pos["tree"]  # verify wrote nothing
    # a transient substitution seen only by the read itself (the disk is unchanged by any later recheck) refuses too:
    # the consumed bytes are bound to the witness, not merely re-sampled afterwards
    real_read, seen = B4._read, []

    def transient(path, limit, code):
        raw = real_read(path, limit, code)
        if not seen and Path(path).name == "receipt.json" and Path(path).parent.name == "forecast" \
                and sys._getframe(1).f_code.co_name == "_witnessed":
            seen.append(1)
            return json.dumps(json.loads(raw), sort_keys=True).encode()
        return raw
    with monkeypatch.context() as m:
        m.setattr(B4, "_read", transient)
        result, scratch = b5(tmp_path / "f2-transient", ev, mscratch, routing, expected)
    assert seen == [1] and result == {"status": "STOPPED", "reason_code": "EVIDENCE_CHANGED_AFTER_CAPTURE"}
    assert not (scratch / "intent.json").exists()
    # a layout substitution in the frozen copy before any native consumption refuses pre-intent
    with monkeypatch.context() as m:
        real_frozen = CLI._frozen
        m.setattr(CLI, "_frozen", lambda s: ((s / "inputs" / "b4" / "extra").mkdir(), real_frozen(s))[1])
        result, scratch = b5(tmp_path / "f2-layout", ev, mscratch, routing, expected)
    assert result == {"status": "STOPPED", "reason_code": "INPUT_LAYOUT_INVALID"} and not (scratch / "intent.json").exists()
    # sealed cold verify: a read-boundary change after a native verify is refused and verify itself writes nothing
    t = (tmp_path / "sealed-read").resolve()
    shutil.copytree(pos["scratch"], t)
    with monkeypatch.context() as m:
        _after(m, FMICLI, "verify", lambda p: _rewrite(Path(p) / "receipt.json"), caller="_verified")
        result = _verify(t)
    assert result["status"] == "TAMPER_DETECTED" and "RECOMPUTE_REFUSED:EVIDENCE_CHANGED_AFTER_CAPTURE" in result["failures"]
    assert sorted(_tree(t)) == sorted(pos["tree"])
    # a caught nested socket attempt inside the native LEARN run quarantines (never sealed, never retried)
    seen = []
    monkeypatch.setattr(LCLI, "run", _nested_leak(seen, LCLI.run))
    result, scratch = b5(tmp_path / "net-learn", ev, mscratch, routing, expected)
    monkeypatch.undo()
    assert result == {"status": "STOPPED", "reason_code": "NETWORK_ATTEMPT_BLOCKED"} and seen
    assert _jread(scratch / "quarantine.json")["reason"] == "NETWORK_ATTEMPT_BLOCKED" and not (scratch / "receipt.json").exists()
    # ... and inside the native candidate B4 run, even when the native code itself swallows the attempt
    seen = []
    monkeypatch.setattr(B4, "run", _nested_leak(seen, B4.run))
    result, scratch = b5(tmp_path / "net-b4", ev, mscratch, routing, expected)
    monkeypatch.undo()
    assert result["reason_code"] == "NETWORK_ATTEMPT_BLOCKED" and seen
    assert _jread(scratch / "quarantine.json")["reason"] == "NETWORK_ATTEMPT_BLOCKED"
    core = _receipt(pos["scratch"])["core"]
    assert core["authority"]["network_calls"] == 0 and core["accounting"]["new_activity"]["provider_calls"] == 0
    assert str(tmp_path) not in json.dumps(core) and "sk-" not in json.dumps(core)


# ------------------------------------------------------------------ R010


def test_b5a_legacy_compatibility(tmp_path, methods_run, legacy, legacy_v2, legacy_learn):
    for name, (module, identity) in NATIVE_AT_BASE.items():
        assert module.code_identity() == identity, name
    for name, (module, identity) in B2T.NATIVE_IDENTITIES.items():
        assert module.code_identity() == identity, name
    assert LCLI.LEGACY_V2_LEARN_CODE_IDENTITY == "code:sha256:4cd8eb0375816087c742b5f235be2cf2660ce804befec948f3c8858bff4982c9"
    for stem in NATIVE_FILES:  # native sources are byte-identical to merged main and never import B5
        rel = "src/data_layer/analytical_research/" + stem + ".py"
        assert (REPO_ROOT / rel).read_bytes() == _git_show(rel), rel
        assert "learning_routing" not in (REPO_ROOT / rel).read_text(encoding="utf-8"), rel
    for stem in NATIVE_TOOLS:
        rel = "tools/alpha/" + stem + ".py"
        assert (REPO_ROOT / rel).read_bytes() == _git_show(rel), rel
        assert "learning_routing" not in (REPO_ROOT / rel).read_text(encoding="utf-8"), rel
    # historical FE v1 / v2 and LEARN 0d5ddfa receipts still replay natively; B5 never accepts a LEARN downgrade
    for runs in (legacy, legacy_v2):
        for scratch in _scratches(runs):
            assert FCLI.verify(scratch)["status"] == "VERIFIED"
    forecast, learn_scratch, receipt_id, sealed_sha = legacy_learn
    assert LCLI.verify(learn_scratch)["status"] == "VERIFIED" and LCLI.verify(learn_scratch)["receipt_id"] == receipt_id
    with pytest.raises(LR.RoutingStop) as excinfo:
        CLI.verified_learning(learn_scratch)
    assert str(excinfo.value) == "LEARNING_CODE_IDENTITY_NOT_CURRENT"
    assert hashlib.sha256((learn_scratch / "receipt.json").read_bytes()).hexdigest() == sealed_sha
    mscratch, mreceipt = methods_run
    assert FMICLI.verify(mscratch)["receipt_id"] == mreceipt["receipt_id"]  # B1-B parity cold replay, unchanged
    _need_pin()
    ev, pos = fixture(), positive(mscratch)
    # the frozen prior B4 v1 campaign: same id, same tree, after every B5 run; a downgraded or type-conflated
    # B4 receipt is refused by the unmodified B4 verifier
    assert B4.verify(ev["b4"])["receipt_id"] == ev["b4_receipt_id"] and _tree(ev["b4"]) == ev["b4_tree"]
    assert _tree(pos["scratch"] / "inputs" / "b4") == ev["b4_tree"]
    for label, mutate in (("version", lambda c: c.update(version="b4-nine-role-coordination-v0")),
                          ("bool", lambda c: c["authority"].update(paper=0))):
        t = (tmp_path / ("b4-" + label)).resolve()
        shutil.copytree(ev["b4"], t)
        value = _jread(t / "receipt.json")
        mutate(value["core"])
        (t / "receipt.json").write_bytes(json.dumps(NR.finalize(value["core"]), sort_keys=True, indent=1,
                                                    ensure_ascii=False).encode())
        assert B4.verify(t)["status"] == "TAMPER_DETECTED", label
    downgraded = copy.deepcopy(_jread(ev["b4"] / "receipt.json"))
    downgraded["core"]["version"] = "b4-nine-role-coordination-v0"
    with pytest.raises(LR.RoutingStop) as excinfo:
        LR.select_handoff(downgraded, pos["routing"]["selection"])
    assert str(excinfo.value) == "B4_VERSION_UNSUPPORTED"


def _git_show(rel: str) -> bytes:
    raw = subprocess.run(["git", "-C", str(REPO_ROOT), "show", BASE_COMMIT + ":" + rel], capture_output=True,
                         check=True, timeout=60).stdout
    return raw


def _scratches(runs) -> list:
    values = runs.values() if isinstance(runs, dict) else runs
    out = []
    for value in values:
        for item in (value if isinstance(value, (list, tuple)) else [value]):
            if isinstance(item, Path) and (item / "receipt.json").is_file():
                out.append(item)
    assert out
    return out


# ------------------------------------------------------------------ R012


def test_b5a_scope_and_evidence(methods_run):
    spec = json.loads((REPO_ROOT / "docs" / "wp_specs" / LR.WP_ID / "wp_spec.json").read_text(encoding="utf-8"))
    paths = spec["scope"]["required_changed_files"]
    assert len(paths) == 11 == len(set(paths)) and set(paths) == WP_PATHS and paths == spec["scope"]["allowed_changed_files"]
    nodes = [i["command"].rsplit(" ", 1)[1] for i in spec["evidence_plan"]["items"]]
    assert [i["requirement_id"] for i in spec["evidence_plan"]["items"]] == ["R%03d" % n for n in range(1, 13)]
    for node in nodes:
        rel, name = node.split("::")
        assert re.search(r"^def " + name + r"\(", (REPO_ROOT / rel).read_text(encoding="utf-8"), re.M), node
    for name in ("test_learning_routing.py", "test_run_learning_routing.py"):
        assert len(list((REPO_ROOT / "tests").rglob(name))) == 1, name
    with open(REPO_ROOT / "docs" / "roadmaps" / "nine_agent_capability_first_20261117" /
              "03_FULL_36_CAPABILITY_ADOPTION_MATRIX.csv", encoding="utf-8") as handle:
        ids = [row["capability_id"] for row in csv.DictReader(handle)]
    cap = LR.capability()
    assert ids == list(LR.CAPABILITY_IDS) == list(cap["rows"]) and cap["total"] == 36 and cap["status_changes"] == 0
    assert sorted(k for k, v in cap["rows"].items() if v != "UNCHANGED") == ["R3-06", "R3-20", "R3-21", "R3-22", "R3-29"]
    assert cap["unchanged"] == 33
    fragment = (REPO_ROOT / "docs" / "status_entries" / (LR.WP_ID + ".md")).read_text(encoding="utf-8")
    contract = (REPO_ROOT / "docs" / "learning_routing_contract.md").read_text(encoding="utf-8")
    for text in (fragment, contract):
        assert LR.WP_ID in text and "W10" in text and "SEPARATE_FIXTURE_NOT_BOUND" in text
    for skill in SKILLS:
        assert "`" + skill + "`" in fragment, skill
    assert "Ponytail LITE" in fragment and "merge" in fragment.lower()
    for doc in ("project_status.md", "repo_truth_index.md", "deferred_items_log.md"):
        assert LR.WP_ID in (REPO_ROOT / "docs" / doc).read_text(encoding="utf-8"), doc
    if PIN:
        core = _receipt(positive(methods_run[0])["scratch"])["core"]
        assert core["capability"] == cap and core["claims"] == LR.CLAIMS and core["authority"] == LR.AUTHORITY
        assert all(v is False for v in core["claims"].values())


SKILLS = (
    "wp-predraft-inspector", "wp-minimum-test-plan", "wp-one-shot-review", "wp-readiness-preflight", "prompt-optimizer",
    "session-handoff-compact", "pr-evidence-reconcile", "verification-before-completion", "doc-coauthoring",
    "ponytail", "ponytail-audit", "ponytail-debt", "ponytail-gain", "ponytail-help", "ponytail-review",
    "code-simplifier", "modern-python", "post-patch-validation", "systematic-debugging", "property-based-testing",
    "mutation-testing", "find-bugs", "fp-check", "sharp-edges", "variant-analysis", "differential-review",
    "canonical-evidence-audit", "spec-to-code-compliance", "hermes-alpha-reuse-check", "cpw-migration-parity-review",
    "financial-invariant-check", "dimensional-analysis", "runtime-authority-boundary-review",
    "codeql", "gha-security-review", "insecure-defaults", "sarif-parsing", "second-opinion", "secret-serialization",
    "security-review", "semgrep", "supply-chain-risk-auditor", "trailmark",
    "apple-design", "awesome-design", "design-taste-frontend", "frontend-design", "high-end-visual-design",
    "image-to-code", "impeccable", "playwright-cli", "redesign-existing-projects", "ui-data-truth-check",
    "vercel-react-best-practices", "web-design-guidelines")
assert len(SKILLS) == 55 == len(set(SKILLS))


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01 R006: the real cohort lane


def _accept(path, studies, reviewer="EXTERNAL_TEST_FIXTURE", decision="ACCEPTED"):
    """A fixture acceptance: it exercises the path and is never an independent one."""
    from src.data_layer.analytical_research import prospective_study as PS
    document = {"schema_id": LR.REAL_ACCEPTANCE_SCHEMA, "reviewer": reviewer, "decision": decision,
                "study_receipt_sha256": [PS.digest(json.loads((s / "study_receipt.json").read_bytes())) for s in studies]}
    path.write_text(json.dumps(document), encoding="utf-8")
    return path, LR.sha_json(document)


_REAL: list = []


def real_learning(tmp_path_factory, monkeypatch) -> tuple:
    """One sealed real-lane learning receipt over the shared finished study: (study, folder, result)."""
    from tests.tools.alpha import test_operational_completion as OC
    study = OC.completed_study(tmp_path_factory)
    study.world.patch = monkeypatch
    monkeypatch.setattr(OC.OPS, "_release", lambda: OC.RELEASE)
    if not _REAL:
        base = tmp_path_factory.mktemp("learning").resolve()
        document, expected = _accept(base / "acceptance.json", [study.dir])
        _REAL.append((base / "run", CLI.run_real(study.dir, study.settled, document, expected, base / "run")))
    return study, *_REAL[0]


def _refused(*args, **kwargs):
    with pytest.raises(CLI.STOPS) as stop:
        CLI.run_real(*args, **kwargs)
    return str(stop.value)


def test_operational_real_learning_cohort(tmp_path_factory, tmp_path, monkeypatch):
    """Verified study -> settlements derived again -> paired comparison -> PENDING route, exact rollback, no repeated credit."""
    from tests.tools.alpha import test_hermes_provider_specialists as W14
    study, run, result = real_learning(tmp_path_factory, monkeypatch)
    document, expected = _accept(tmp_path / "acceptance.json", [study.dir])
    assert (result["decision"], result["reasons"], result["evidence_origin"]) == ("PROPOSE_CHALLENGER", [], "CONTROLLED_FIXTURE")
    receipt = json.loads((run / "receipt.json").read_bytes())
    core, compared = receipt["core"], receipt["core"]["comparison"]
    assert compared["counts"] == {"enrolled": 223, "repeated_without_credit": 0, "scored_for_both": 223, "refused": 0, "missing": 0,
                                  "unresolved": 0, "not_scored": 0, "required": 30}
    losses = sum(c["yes"] == 0 for c in compared["cases"])  # 0.9 against a market price of 0.59
    mean = ((223 - losses) * (0.1 ** 2 - 0.41 ** 2) + losses * (0.9 ** 2 - 0.59 ** 2)) / 223
    assert 0 < losses < 30 and float(compared["paired_brier_difference"]["mean"]) == pytest.approx(mean, abs=1e-9)
    assert float(compared["paired_brier_difference"]["high"]) < -0.005 and compared["cost_per_event_usd"]["champion"] == "0.000000000000"
    policies = core["policies"]
    assert policies["status"] == "PENDING_INDEPENDENT_REVIEW" and core["rollback"] == policies["current"]
    assert LR.sha_json(core["rollback"]) == policies["proposed"]["prior_policy_sha256"] == policies["current_sha256"]
    assert core["evidence_ceiling"] == "TECHNICAL_ONLY" and not core["acceptance"]["independent"] and not core["real_improvement_established"]
    assert CLI.verify_real(run)["settlement_bytes"] == "NOT_SUPPLIED" and CLI.verify_real(run, study.settled)["settlement_bytes"] == "RECHECKED"

    # the same outcomes again earn nothing and keep the champion
    again = CLI.run_real(study.dir, study.settled, document, expected, tmp_path / "again", prior=[run / "receipt.json"])
    assert again["decision"] == "KEEP_CHAMPION" and "TOO_FEW_INDEPENDENT_EVENTS" in again["reasons"]
    assert json.loads((tmp_path / "again" / "receipt.json").read_bytes())["core"]["comparison"]["counts"]["repeated_without_credit"] == 223

    # every missing proof refuses and leaves no receipt
    foreign = "0" * 64
    other, other_id = _accept(tmp_path / "other.json", [study.dir], reviewer="SIDE27")
    rejected, rejected_id = _accept(tmp_path / "rejected.json", [study.dir], decision="REJECTED")
    for name, args, reason in (
            ("unbound", (study.dir, study.settled, document, foreign), "ACCEPTANCE_NOT_BOUND"),
            ("pretended", (study.dir, study.settled, other, other_id), "ACCEPTANCE_REVIEWER_INVALID"),
            ("rejected", (study.dir, study.settled, rejected, rejected_id), "FORECASTS_NOT_ACCEPTED"),
            ("no captures", (study.dir, [], document, expected), "SETTLEMENT_CAPTURES_MISSING"),
            ("one capture less", (study.dir, study.settled[1:], document, expected), "SETTLEMENT_CAPTURES_DIFFER")):
        assert _refused(*args, tmp_path / name) == reason, name
        assert not (tmp_path / name / "receipt.json").exists()
    with monkeypatch.context() as patch:  # the archived bytes settle differently from the journal
        real = CLI.OPS._settlements  # the study's own copies still settle as journaled; only the caller's captures differ
        patch.setattr(CLI.OPS, "_settlements", lambda state, found: real(state, found) if all(
            "evidence" in Path(path).parts for path, _ in found.values()) else [])
        assert _refused(study.dir, study.settled, document, expected, tmp_path / "other outcome") == "SETTLEMENT_ORIGIN_UNVERIFIED"
    # a study whose own settlement copy was changed is no longer a verified study, so it cannot teach anything
    changed = tmp_path / "changed-study"
    shutil.copytree(study.dir, changed)
    store = sorted((changed / "evidence" / "settlement").iterdir())[0] / CLI.OPS.STORE
    store.write_bytes(store.read_bytes()[:-1] + bytes([store.read_bytes()[-1] ^ 1]))
    assert _refused(changed, study.settled, document, expected, tmp_path / "changed") and not (tmp_path / "changed" / "receipt.json").exists()
    altered = tmp_path / "altered"
    shutil.copytree(run, altered)
    raw = (altered / "receipt.json").read_bytes()
    (altered / "receipt.json").write_bytes(raw.replace(b'"real_improvement_established":false', b'"real_improvement_established":true'))
    with pytest.raises(CLI.STOPS):
        CLI.verify_real(altered)

    # F02: a market that settled under amended resolution terms stays unresolved here too; learning scores only enrolled terms
    from tests.tools.alpha import test_operational_completion as OC
    (tmp_path / "terms").mkdir()
    small = OC.small_study(OC.World(tmp_path / "terms", monkeypatch), 1, trades=1)
    one = small.found[0]
    small.world.at(OC.SETTLED_AT.replace(".000000", ""))
    amended = small.world.capture(one, OC.seams(one, OC.gamma(one, 0, description="Resolves Yes under amended terms."), at=OC.SETTLED_AT))
    small.world.at(OC.DUE)
    small.step("release", captures=[amended])
    small.step("evaluate")
    settled = OC.OPS._load_study(small.dir)[0]["result"]["settlements"]
    assert [(o["status"], o["reason"]) for o in settled.values()] == [("UNRESOLVED", "SETTLEMENT_RULE_CHANGED")]
    taught_document, taught_expected = _accept(tmp_path / "terms.json", [small.dir])
    taught = CLI.run_real(small.dir, [amended], taught_document, taught_expected, tmp_path / "terms-run")
    counts = json.loads((tmp_path / "terms-run" / "receipt.json").read_bytes())["core"]["comparison"]["counts"]
    assert (counts["unresolved"], counts["scored_for_both"], taught["decision"]) == (1, 0, "KEEP_CHAMPION")

    # an A8 reading joins exactly this receipt's worst cases and changes no number
    W14._need_custody()
    grounded = W14.grounded_world(tmp_path / "grounded")
    items = tuple((i["id"], i["text"]) for i in W14.OP.native_items(LR.diagnosis_facts(core, receipt["receipt_id"])))
    answers = (json.dumps({"notes": []}), json.dumps({"diagnoses": [{"case_ids": [items[1][0]], "cause": "CALIBRATION",
                                                                     "text": "A high chance was given to an event that failed."}]}))
    batch, registry, _ = W14.run_batch(grounded, tmp_path / "p4", W14.P4, ((), items), answers)
    noted = CLI.run_real(study.dir, study.settled, document, expected, tmp_path / "noted", review=batch, review_registry=registry)
    with_note = json.loads((tmp_path / "noted" / "receipt.json").read_bytes())["core"]
    diagnosis = with_note.pop("diagnosis")
    assert noted["decision"] == "PROPOSE_CHALLENGER" and with_note == core
    assert diagnosis["status"] == "ACCEPTED" and diagnosis["diagnoses"][0]["case_ids"] == [items[1][0]] and not diagnosis["numbers_changed"]
    assert _refused(study.dir, study.settled, document, expected, tmp_path / "foreign note", prior=[run / "receipt.json"], review=batch,
                    review_registry=registry) == "DIAGNOSIS_FACTS_MISMATCH"


def _cohort(count, p="0.9", market="0.59", cost="0.01", yes=lambda i: int(i % 10 != 0), **over):
    return {f"event-{i:03d}": {"market": {"market_id": str(i)}, "cutoff": "c", "decision": "TRADE", "p_yes": p, "market_p_yes": market,
                               "yes": yes(i), "cost_usd": cost, **over} for i in range(1, count + 1)}


COHORTS = {
    "thirty events": (_cohort(30), None, ()),
    "twenty nine events": (_cohort(29), None, ("TOO_FEW_INDEPENDENT_EVENTS",)),
    "unknown cost": (_cohort(60, cost=None), None, ("COST_UNKNOWN",)),
    "unknown champion cost": (_cohort(60), _cohort(60, p="0.5", cost=None), ("COST_UNKNOWN",)),
    "same forecasts": (_cohort(60), _cohort(60), ("IMPROVEMENT_NOT_ABOVE_MARGIN",)),
    "just inside the margin": (_cohort(60, p="0.705", yes=lambda i: 1), _cohort(60, p="0.7", yes=lambda i: 1), ("IMPROVEMENT_NOT_ABOVE_MARGIN",)),
    "just above the margin": (_cohort(60, p="0.71", yes=lambda i: 1), _cohort(60, p="0.7", yes=lambda i: 1), ()),
    "worse": (_cohort(60, p="0.1"), None, ("IMPROVEMENT_NOT_ABOVE_MARGIN",)),
    "unresolved": (_cohort(60, yes=lambda i: None), None, ("TOO_FEW_INDEPENDENT_EVENTS",)),
}


@pytest.mark.parametrize("name", COHORTS)
def test_real_cohort_keeps_the_champion_unless_everything_holds(name):
    challenger, champion, reasons = COHORTS[name]
    found = LR.compare(challenger, champion, set())
    assert tuple(found["reasons"]) == reasons and found["decision"] == ("KEEP_CHAMPION" if reasons else "PROPOSE_CHALLENGER")
    policies = LR.routed_policies({"method_id": "old", "method_sha256": "1" * 64}, {"method_id": "new", "method_sha256": "2" * 64}, found["decision"])
    if reasons:
        assert policies["proposed"] is None and policies["status"] == "NO_CHANGE"
        with pytest.raises(LR.RoutingStop, match="NOTHING_TO_ROLL_BACK"):
            LR.rollback_policy(policies)
    else:
        assert LR.rollback_policy(policies) == policies["current"]
        with pytest.raises(LR.RoutingStop, match="ROLLBACK_NOT_RESTORED"):
            LR.rollback_policy({**policies, "current": {**policies["current"], "method_id": "changed"}})


def test_real_cohort_needs_the_same_cases():
    rows = _cohort(40)
    for other in (_cohort(39), {g: {**r, "yes": 1 - r["yes"]} for g, r in rows.items()}, _cohort(40, cutoff="later"),
                  {g: {**r, "market": {"market_id": "9" + r["market"]["market_id"]}} for g, r in rows.items()}):
        with pytest.raises(LR.RoutingStop, match="COHORT_CASES_DIFFER"):
            LR.compare(rows, other, set())
    assert LR.compare(rows, None, {"event-001", "2"})["counts"]["repeated_without_credit"] == 2
