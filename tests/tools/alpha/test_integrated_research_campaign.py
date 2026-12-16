"""R002-R006 and R008: the integrated campaign operator over the real native producers.

Source-only assertions come first in every node. The positives need the pinned Hermes runtime (and the approved Linux
profile for the specialist custody seam); without it a node states that reason in its skip instead of faking a result.
Fixtures are the existing native builders; no test reaches a network, a credential, a risk engine or an order path.
"""
# ruff: noqa: F811 - pytest fixtures imported from the native operator tests are re-used as parameters
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import pytest

from src.data_layer.analytical_research import alpha_discovery_registry as ADR
from src.data_layer.analytical_research import forecast_evaluation as FE
from src.data_layer.analytical_research import integrated_research_campaign as IC
from src.data_layer.analytical_research import nine_role_coordination as NR
from src.data_layer.analytical_research import source_forecast_spine as SP
from tests.data_layer.analytical_research import test_execution_economics_spine as X
from tests.data_layer.analytical_research import test_integrated_research_campaign as ICT
from tests.data_layer.analytical_research import test_relation_wallet_spine as T
from tests.data_layer.analytical_research import test_source_forecast_spine as B1
from tests.data_layer.analytical_research.test_forecast_methods_integration import bound_forecast  # noqa: F401
from tests.tools.alpha import test_discovery_learning_proof as D3
from tests.tools.alpha import test_forecast_wp170_binding as WPT
from tests.tools.alpha import test_hermes_provider_specialists as W14
from tests.tools.alpha import test_run_bot_improvement as A9T
from tests.tools.alpha import test_run_forecast_methods_integration as MR
from tests.tools.alpha import test_run_learning_routing as LRT
from tests.tools.alpha import test_run_nine_role_coordination as B4T
from tests.tools.alpha.test_forecast_evaluation import baseline, world  # noqa: F401
from tests.tools.alpha.test_forecast_wp170_binding import full_registry, grounding, legacy, legacy_v2, nm  # noqa: F401
from tests.tools.alpha.test_full_system_integration_acceptance import _replay_available
from tests.tools.alpha.test_run_forecast_methods_integration import methods_run  # noqa: F401
from tools.alpha import run_integrated_research_campaign as CLI

PIN = os.environ.get("POLYMARKET_HERMES_PIN_ROOT")
TARGET_MID = B1._mid(B1.TARGET)
_STATE: dict = {}


def pytest_generate_tests(metafunc):
    """Both frozen campaign test files share one basename; releasing the collected name lets pytest import the other."""
    sys.modules.pop(metafunc.module.__name__, None)


def _jread(path: Path):
    return json.loads(Path(path).read_bytes())


def _core(scratch: Path) -> dict:
    return _jread(scratch / "receipt.json")["core"]


def _cli(command: str, **kw) -> dict:
    return CLI.run_safe(A9T._args(command=command, **kw))


def _stop(result: dict) -> str:
    assert result["status"] == "STOPPED" and set(result) == {"status", "reason_code"}, result
    return result["reason_code"]


def _edit(package: Path, name: str, change) -> None:
    value = _jread(package / name)
    (package / name).write_text(json.dumps(change(value) or value), encoding="utf-8")


def vectors(target: dict, **over) -> dict:
    """One recorded CCXT-prediction shaped public market row for the target; identity only, no price."""
    market = {"id": target["market_id"].rsplit(":", 1)[1], "conditionId": target["condition_id"], "outcomes": json.dumps(["Yes", "No"]),
              "clobTokenIds": json.dumps([t.rsplit(":", 1)[1] for t in target["token_ids"]]), "active": True, "closed": False}
    market.update(over)
    return {"schema_id": IC.VECTORS_SCHEMA, "rights_statement": "Synthetic vector written for this test.",
            "vectors": [{"vector_id": "v-target", "venue_product": "prediction", "market": market}]}


def package() -> dict:
    """One closed synthetic input package from the existing B1/B2/B3/WP170 builders (cached); templates carry no target."""
    if "package" not in _STATE:
        base = Path(tempfile.mkdtemp(prefix="w15-package-")).resolve()
        w = X.build_b3_world(base / "world")
        g, ledger, root = w["world"], w["ledger"], base / "package"
        shutil.copytree(g["grounding"], root / "grounding")
        shutil.copytree(w["rel_scratch"], root / "rel")
        shutil.copyfile(g["registry"], root / "registry.sqlite3")
        (root / "wallet").mkdir()
        for path in ledger["base"].iterdir():
            shutil.copyfile(path, root / "wallet" / (CLI.LEDGER if path == Path(ledger["path"]) else path.name))
        native = SP.load_grounding(root / "grounding")
        states = {m.market_id: m for m in native["universe"].markets}
        registry = WPT._registry(base / "wp170" / "registry.sqlite3", {}, [WPT._sample(states[TARGET_MID], decision=B1.DECISION)])
        shutil.copyfile(registry.path, root / "wp170.sqlite3")
        spine = B1.spine_case(g)
        # WP170 label clock (09-16T00:00Z) <= scoring cutoff < the later known time of the outcome (LRT.KNOWN)
        forecast = dict(B1.forecast_cases(g, outcome=None), scoring_cutoff="2026-09-16T12:00:00Z",
                        wp170={"registry_file": "wp170.sqlite3", "experiment_id": registry.experiment.experiment_id})
        b2 = T.b2_case("x", w["rel"]["receipt_id"], ledger)
        b3 = X.probe_case(w)
        for case, filled in ((spine, ("target_market_id",)), (b2, ("target_market_id", "spine_receipt_id")), (b3, ("b2_receipt_id",))):
            for key in filled:
                del case[key]
        blocker = _replay_available()
        if blocker is None:
            b3["replay"], parquet = X.replay_case(w, base / "replay")
            shutil.copyfile(parquet, root / "replay.parquet")
        target = SP.scout(native, TARGET_MID)["target"]
        for name, value in (("campaign", ICT.campaign_doc()), ("spine", spine), ("forecast", forecast), ("b2", b2), ("b3", b3),
                            ("identity_vectors", vectors(target))):
            (root / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")
        _STATE["package"] = {"base": base, "root": root, "world": w, "target": target, "replay_blocker": blocker, "grounding": native}
    return _STATE["package"]


def variant(tmp_path: Path, name: str, **edits) -> Path:
    root = (tmp_path / name).resolve()
    shutil.copytree(package()["root"], root)
    for member, change in edits.items():
        _edit(root, member + ".json", change)
    return root


def refused(tmp_path: Path, name: str, root: Path) -> str:
    """The stable code; a refused run leaves no receipt, cannot be verified, and cannot be retried in place."""
    scratch = (tmp_path / (name + "-scratch")).resolve()
    code = _stop(_cli("run", inputs=root, pin_root=Path(PIN or "/unused"), scratch_dir=scratch))
    assert not (scratch / "receipt.json").exists()
    if scratch.exists() and any(scratch.iterdir()):
        assert _stop(_cli("run", inputs=root, pin_root=Path(PIN or "/unused"), scratch_dir=scratch)) == "SCRATCH_NOT_EMPTY"
        assert _stop(_cli("verify", scratch_dir=scratch)) == "RUN_NOT_SEALED"
    return code


def campaign() -> dict:
    """The one positive campaign: discovery -> A1..A7 -> B4, sealed before any later outcome exists (cached)."""
    B4T._need_pin()
    if "campaign" not in _STATE:
        p = package()
        before = CLI._tree(p["root"])
        result = _cli("run", inputs=p["root"], pin_root=Path(PIN), scratch_dir=p["base"] / "campaign")
        assert result["status"] == "RUN_COMPLETE", result
        assert CLI._tree(p["root"]) == before  # the caller's package is untouched
        _STATE["campaign"] = {"result": result, "scratch": p["base"] / "campaign", "core": _core(p["base"] / "campaign"), "base": p["base"]}
    return _STATE["campaign"]


def learned(request) -> dict:
    """A8 then A9 over that campaign; the outcome packet is written only now."""
    c = campaign()
    if "learned" not in _STATE:
        methods, work = request.getfixturevalue("methods_run"), c["scratch"] / "stages"
        forecast = _jread(LRT._forecast_dir(work / "b4") / "receipt.json")
        ev = {"b4": work / "b4", "b4_receipt_id": c["core"]["receipts"]["b4"], "b2_receipt_id": c["core"]["receipts"]["b2"],
              "forecast": forecast}
        outcomes = LRT._jwrite(c["base"] / "later" / "outcomes.json", LRT.packet(forecast))
        routing, expected = LRT.routing_doc(ev, LRT.reviewer_learning(ev, outcomes))
        args = dict(campaign=c["scratch"], methods=methods[0], outcomes=outcomes, expected_review=expected,
                    routing=LRT._jwrite(c["base"] / "later" / "routing.json", routing), engineering=A9T.packet(c["base"] / "engineering"))
        result = _cli("learn", scratch_dir=c["base"] / "learning", **args)
        assert result["status"] == "RUN_COMPLETE", result
        _STATE["learned"] = {"result": result, "scratch": c["base"] / "learning", "core": _core(c["base"] / "learning"), "args": args}
    return _STATE["learned"]


def forge(source: Path, target: Path, change) -> dict:
    """The strongest outsider edit: change a sealed copy, then recompute its witness and its receipt id, and verify it cold."""
    shutil.copytree(source, target)
    receipt = _jread(target / "receipt.json")
    change(target, receipt["core"])
    tree = CLI._tree(target)
    del tree["files"]["receipt.json"]
    receipt["witness"] = tree
    body = {k: receipt[k] for k in ("kind", "core", "measured", "witness")}
    receipt["receipt_id"] = CLI.PREFIX[receipt["kind"]] + IC.sha_json(body)
    _put(target / "receipt.json", receipt)
    return _cli("verify", scratch_dir=target)


def _put(path: Path, value) -> None:
    path.write_bytes(CLI.SG.canonical_bytes(value))


def protocol(tmp_path: Path, **costs) -> Path:
    doc = ICT.protocol_doc(campaign()["core"]["discovery"]["target"])
    doc["costs"].update(costs)
    path = (tmp_path / ("protocol-%d.json" % len(list(tmp_path.glob("protocol-*"))))).resolve()
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


# ------------------------------------------------------------------ R002


def test_integrated_discovery_native_chain(tmp_path):
    p = package()
    native, family = p["grounding"], p["world"]["world"]["family"]
    work = tmp_path / "discovery"
    work.mkdir()
    shutil.copyfile(native["inputs"] / "pit.sqlite3", work / "pit_store.sqlite3")
    shutil.copyfile(p["root"] / "registry.sqlite3", work / "alpha_registry.sqlite3")
    asked, policy = ICT.campaign_doc()["discovery"], native["frozen"]["policy"]
    found = CLI._discover(work, asked, policy, native["as_of"])
    chosen = IC.select_target(found, native, family)
    # every observed market has one disposition, and the target is the exact native identity
    assert chosen["denominators"] == {"observed": 6, "eligible": 6, "selected": 4, "target": 1, "admitted_not_chosen": 0, "refused": 3,
                                      "deferred": 0, "skipped_capacity": 2, "skipped_ineligible": 0, "stale": 0}
    reasons = {r["market_id"].rsplit(":", 1)[1]: r["reason"] or r["disposition"] for r in chosen["rows"]}
    assert reasons == {"560001": "TARGET", "560002": "TARGET_CANDIDATE_MISSING", "560003": "TARGET_CANDIDATE_MISSING",
                       "560004": "TARGET_RULE_NOT_BOUND", "560005": "SKIPPED_CAPACITY", "560006": "SKIPPED_CAPACITY"}
    assert {k: chosen["target"][k] for k in p["target"]} == p["target"] and chosen["target"]["hypothesis_family_id"] == family
    assert found["summary"]["prior_universe_id"] and found["summary"]["material_change_count"] == 6  # a real PIT comparison
    # the discovery registry is append-only, cold-loadable and idempotent
    store, records = work / "registry.sqlite3", CLI._discovery_records(work, asked, policy, found)
    assert ADR.initialize_alpha_discovery_registry(store).is_valid
    assert ADR.append_alpha_discovery_records(store, records).status == "REGISTRY_APPEND_COMMITTED"
    head = ADR.load_and_verify_alpha_discovery_registry(store).snapshot.head_entry_hash
    assert ADR.append_alpha_discovery_records(store, records).status == "REGISTRY_APPEND_IDEMPOTENT"
    assert ADR.load_and_verify_alpha_discovery_registry(store).snapshot.head_entry_hash == head
    # a PIT store cannot be read past its own clock, an unrelated universe cannot be joined, a foreign family is refused
    assert ICT.stop_code(CLI._discover, work, dict(asked, prior_as_of=native["as_of"]), policy, native["as_of"]) == "PRIOR_NOT_BEFORE_CURRENT"
    early = CLI._discover(work, asked, policy, "2026-06-01T11:00:00Z")
    assert ICT.stop_code(IC.select_target, early, native, family) == "DISCOVERY_GROUNDING_UNIVERSE_MISMATCH"
    assert all(not r["market_id"].endswith(B1.TARGET) or r["disposition"] == "TARGET" for r in chosen["rows"])
    short = dict(found, summary=dict(found["summary"], observed_market_count=7))
    assert ICT.stop_code(IC.select_target, short, native, family) == "DISCOVERY_DENOMINATOR_INCOMPLETE"
    # R3-27: a consistent recorded vector is consumed; a conflicting one refuses the target; orientation stays unproven
    seen = IC.cross_check_identity(vectors(p["target"]), native, TARGET_MID)
    assert (seen["status"], seen["orientation"], seen["orientation_proven"], seen["tradable_sides_assigned"]) == (
        "IDENTITY_CONSISTENT", "UNPROVEN", 0, 0)
    assert IC.cross_check_identity(None, native, TARGET_MID)["status"] == "NOT_SUPPLIED"
    assert IC.cross_check_identity(vectors(p["target"], id="999"), native, TARGET_MID)["status"] == "TARGET_NOT_COVERED"
    for bad in ({"clobTokenIds": json.dumps(["1", "2"])}, {"conditionId": "0x" + "ab" * 32}):
        assert ICT.stop_code(IC.cross_check_identity, vectors(p["target"], **bad), native, TARGET_MID) == "TARGET_IDENTITY_CONFLICT"
    assert ICT.stop_code(IC.cross_check_identity, dict(vectors(p["target"]), rights_statement=""), native, TARGET_MID) == "IDENTITY_VECTORS_INVALID"
    # operator refusals before any specialist runs
    def rights(value):
        value["rights"]["statement"] = ""

    def outcome(value):
        value["targets"][0]["outcome"] = {"label": "No", "resolved_time": "2026-09-16T00:00:00Z", "known_time": "2026-09-17T00:00:00Z",
                                          "provenance": "SANITIZED_SYNTHETIC_LABEL"}
    cases = (("rights", {"campaign": rights}, "RIGHTS_NOT_CLEARED"), ("future", {"forecast": outcome}, "FUTURE_OUTCOME_IN_CAMPAIGN"),
             ("prefilled", {"spine": lambda v: dict(v, target_market_id=B1._mid("560002"))}, "CASE_TEMPLATE_PREFILLED"),
             ("corpus", {"forecast": lambda v: dict(v, corpus_class="LOCAL_REAL_PIT")}, "RIGHTS_CORPUS_MISMATCH"),
             ("conflict", {"identity_vectors": lambda v: vectors(p["target"], conditionId="0x" + "ab" * 32)}, "TARGET_IDENTITY_CONFLICT"))
    for name, edits, code in cases:
        assert refused(tmp_path, name, variant(tmp_path, name, **edits)) == code
    extra = variant(tmp_path, "extra")
    (extra / "notes.txt").write_text("x", encoding="utf-8")
    assert refused(tmp_path, "extra", extra) == "INPUT_PACKAGE_LAYOUT_INVALID"
    altered = variant(tmp_path, "altered-rule")  # a changed rule version under the same grounding receipt
    rule = sorted((altered / "grounding" / "inputs" / "rules").iterdir())[0]
    rule.write_bytes(rule.read_bytes() + b" changed")
    assert refused(tmp_path, "altered-rule", altered) == "GROUNDING_NOT_VERIFIED"
    B4T._need_pin()
    # the discovered identity is exactly what A1, A2, the forecast and the Alpha advisory consumed
    c = campaign()["core"]
    spine = _core(campaign()["scratch"] / "stages" / "spine")
    assert c["discovery"]["target"] == chosen["target"] and c["discovery"]["denominators"] == chosen["denominators"]
    assert spine["a1_scout"]["target"] == p["target"] and c["discovery"]["summary"]["universe_id"] == spine["a1_scout"]["alpha_universe_snapshot_id"]
    assert c["discovery"]["registry"]["records"] == len(records) and c["discovery"]["identity"]["status"] == "IDENTITY_CONSISTENT"
    # a forecast or wallet case for another market cannot ride on the discovered one
    other = variant(tmp_path, "other", forecast=lambda v: v["targets"][0].update(market_id=B1._mid("560002")))
    assert refused(tmp_path, "other", other).startswith("FORECAST_")
    changed = variant(tmp_path, "rules", forecast=lambda v: v["targets"][0].update(rule_content_sha256="0" * 64))
    assert refused(tmp_path, "rules", changed).startswith("FORECAST_")


# ------------------------------------------------------------------ R003


def test_integrated_nine_roles_and_independence(tmp_path, request, monkeypatch):
    # source-only: a context exists for exactly the roles with a native consumer, and no route is invented
    assert set(IC.CONTEXT) == set(NR.CONSUMERS) == set(NR.ROUTES["FULL_SHARED_CASE"])
    assert ICT.stop_code(IC.role_view, "A8", {}) == "ROLE_HAS_NO_CONTEXT"
    c = campaign()
    scratch, core = c["scratch"], c["core"]
    plan = _jread(scratch / "stages" / "b4" / "plan.json")["plan"]
    sealed = _core(scratch / "stages" / "b4")["cases"]
    assert core["b4"]["totals"]["cases"] == 2 and core["b4"]["totals"]["planned_slots"] == 18
    by_slot = {slot: {r["role"]: r for r in rows} for slot, rows in core["roles"].items()}
    assert [r["role"] for r in core["roles"]["case-02"]] == ["A%d" % i for i in range(1, 10)]
    assert {r for r, row in by_slot["case-02"].items() if row["status"] == "COMPLETED_CONSUMED"} == {"A%d" % i for i in range(1, 8)}
    assert by_slot["case-01"]["A7"]["reason"] == "B3_NOT_SUPPLIED"  # a conditional skip is reported, never filled
    assert (by_slot["case-02"]["A8"]["reason"], by_slot["case-02"]["A9"]["reason"]) == ("W09_PENDING", "W10_PENDING")
    # two distinct child identities under one parent, through the pinned delegate path
    view = CLI.B4.native_view(scratch / "stages" / "b4", plan["cases"][1])
    body = view["w01"]["core"]["witness_body"]
    a3, a4 = body["children"]
    assert len({a3["session_id"], a4["session_id"], body["parent_session_id"]}) == 3 and a3["subagent_id"] != a4["subagent_id"]
    assert view["w01"]["core"]["evidence_class"] == "OFFLINE_NATIVE_DELEGATION_TEST_ONLY" and core["specialist"] == IC.SPECIALIST_PENDING
    # canaries in every receipt a role must not see: the native consumer is called without them and returns the sealed projection
    marked = copy.deepcopy(view)
    secrets = {"spine": "CANARY-SPINE", "w01": "CANARY-W01", "b2": "CANARY-B2", "b3": "CANARY-B3"}
    for name, value in secrets.items():
        marked[name]["core"]["canary_unrelated"] = value
    for index, child in enumerate(marked["w01"]["core"]["witness_body"]["children"]):
        child["summary"] = "CANARY-ANSWER-%d" % index
    calls, real = {}, NR.consume

    def spy(role, context, deps):
        calls[role] = json.dumps([context, deps])
        return real(role, context, deps)
    monkeypatch.setattr(NR, "consume", spy)
    rows = IC.role_contexts(marked, sealed[1])
    assert set(calls) == set(IC.CONTEXT) and [r["context_sha256"] for r in rows] == [r["context_sha256"] for r in core["roles"]["case-02"]]
    for role, text in calls.items():
        assert "CANARY" not in text, role
        assert '"outcome"' not in text and "resolved_time" not in text
    assert a3["summary"] not in calls["A4"] and a4["summary"] not in calls["A3"]  # no peer answer before commitment
    assert "a6_wallet" not in calls["A5"] and "a5_relations" not in calls["A6"] and "a7_role" not in calls["A5"]
    assert {r["role"]: r["withheld_receipts"] for r in rows if r["withheld_receipts"]} == {
        "A1": ["b3", "w01"], "A2": ["b3", "w01"], "A3": ["b3"], "A4": ["b3"], "A5": ["b3", "spine", "w01"], "A6": ["b3", "spine", "w01"],
        "A7": ["spine", "w01"]}
    monkeypatch.undo()
    # a context that dropped a needed field, or a changed sealed projection, is a refusal and not a quiet difference
    tampered = copy.deepcopy(sealed[1])
    tampered["tasks"][0]["projection"]["target_market_id"] = "market:polymarket:1"
    assert ICT.stop_code(IC.role_contexts, view, tampered) == "ROLE_CONTEXT_PROJECTION_MISMATCH"
    missing = copy.deepcopy(view)
    missing["w01"]["core"]["witness_body"]["children"].pop()
    with pytest.raises(NR.RoleRefusal):
        IC.role_contexts(missing, sealed[1])
    # A8 and A9 complete the nine, each from its own sealed native receipt
    done = learned(request)["core"]
    assert done["a9"]["role_context"]["A3"]["api_calls"] == 1 and done["receipts"]["b5a"] and done["receipts"]["a9"]
    # a failed child is a native refusal of the whole run, not a partial success
    def failing(value):
        value["scripted_children"]["FALSIFIER"]["mode"] = "error"
    assert refused(tmp_path, "failed-child", variant(tmp_path, "failed-child", spine=failing))
    # A7 must have run on the very relation and wallet evidence A5 and A6 sealed, not on another valid native B2 run
    real_b3 = CLI.B3.run

    def other_b2(source, case, replay, target):
        work = Path(target).parents[1]
        changed = CLI._write(work / "wallet" / "other.json", dict(_jread(work / "wallet" / "b2.json"), delay_seconds=["1"]))
        b2 = CLI.B2.run(work / "spine", work / "alpha_registry.sqlite3", work.parent / "inputs" / "rel", work / "wallet" / CLI.LEDGER,
                        changed, tmp_path / "other-b2")
        assert b2["status"] == "RUN_COMPLETE" and b2["receipt_id"] != _jread(case)["b2_receipt_id"], b2
        return real_b3(tmp_path / "other-b2", CLI._write(work / "cases" / "other-b3.json", dict(_jread(case), b2_receipt_id=b2["receipt_id"])),
                       replay, target)
    monkeypatch.setattr(CLI.B3, "run", other_b2)
    assert refused(tmp_path, "other-b2-run", package()["root"]) == "B3_NESTED_B2_MISMATCH"
    monkeypatch.undo()


# ------------------------------------------------------------------ R004


@pytest.fixture(scope="module")
def specialist(tmp_path_factory):
    """The real W14B custody seam over this campaign's own grounding: synthetic credential, in-memory transport."""
    if sys.platform != "linux" or not (W14.APPROVED and W14.WORK and PIN):
        yield None
        return
    p, g = package(), package()["world"]["world"]
    question = dict(_jread(campaign()["scratch"] / "stages" / "spine" / "inputs" / "w01_case.json")["question"])
    case = {"schema_id": W14.OP.REAL_CASE_SCHEMA, "question": question, "research_question": "Does the admitted public briefing support it?",
            "hypothesis_family_id": g["family"], "source_reference_ids": [g["source"]], "evidence_lanes": ["FUNDAMENTAL"],
            "control_plane_refresh": 1, "rights_statement": "Synthetic briefing text written for this test; no third-party rights."}
    seeded = {"scratch": p["root"] / "grounding", "registry": p["root"] / "registry.sqlite3"}
    with W14.STAGE_B.siwc_posix_root() as directory, pytest.MonkeyPatch.context() as patch:
        assert W14.STAGE_B.specialist_fixture_hooks(patch, W14.APPROVED) == W14.STAGE_B.LINUX_PROFILE
        patch.setattr(W14, "_real_case", lambda *_: case)
        patch.setattr(W14, "ANSWERS", (W14._claims("f1", "p1", "FOR", "cpi-pro", B1.PRO), W14._claims("x1", "p2", "AGAINST", "cpi-con", B1.CON)))
        one = W14._Campaign(seeded, directory, tmp_path_factory.mktemp("w15_specialist"), life=60)
        plan, _ = one.plan()
        result, scratch = one.run(plan)
        assert result["status"] == "RUN_COMPLETE", result
    yield {"scratch": scratch, "registry": one.registry, "result": result, "plan": _jread(plan)}  # the seam is closed again here


def test_integrated_provider_receipt_handoff(tmp_path, specialist):
    # source-only: without a receipt the state is pending, and the command line cannot ask for the synthetic mode
    assert IC.SPECIALIST_PENDING == "REAL_SPECIALIST_ACCEPTANCE_PENDING"
    with pytest.raises(SystemExit):
        CLI.main(["intake", "--mode", "PROTECTED_CUSTODY_SYNTHETIC"])
    c = campaign()
    assert c["core"]["specialist"] == IC.SPECIALIST_PENDING
    if specialist is None:
        pytest.skip("the specialist custody seam needs the approved Linux profile")
    release = specialist["plan"]["source_commit"]
    args = dict(campaign=c["scratch"], specialist=specialist["scratch"], specialist_registry=specialist["registry"], release=release,
                acceptance=None, expected_acceptance=None)
    mode = W14.SYNTHETIC
    result = CLI.intake(**args, scratch_dir=tmp_path / "intake", mode=mode)
    assert result["status"] == "RUN_COMPLETE" and result["independent_acceptance"] == "SYNTHETIC_SEAM_ONLY"
    assert CLI.verify(tmp_path / "intake")["status"] == "VERIFIED"
    core = _core(tmp_path / "intake")
    assert core["specialist"]["grade"] == "CONSISTENT_AS_RECORDED" and core["specialist"]["specialist_receipt_id"] == specialist["result"]["receipt_id"]
    # a meaningful native consumer: the next discovery pass reads the specialist episode from Alpha memory and re-triages
    used = core["consumed_by"]
    assert used["matched_research_episode_ids"] == [specialist["result"]["episode_id"]]
    before = c["core"]["discovery"]["summary"]
    assert (used["queue_id"], used["alpha_registry_head"]) != (before["queue_id"], before["alpha_registry_head"])
    assert c["core"]["discovery"]["target"]["matched_research_episode_ids"] == []

    def unread_registry(root, _core_):  # the triage may only read the registry that came with the receipt
        shutil.copyfile(root / "inputs" / "campaign" / "inputs" / "registry.sqlite3", root / "stages" / "discovery" / "alpha_registry.sqlite3")
    assert forge(tmp_path / "intake", tmp_path / "forged-intake", unread_registry)["failures"] == ["RECOMPUTE_REFUSED:DISCOVERY_COPY_MISMATCH"]

    def bad(name: str, code: str, **over) -> None:
        real = over.pop("real", False)
        with pytest.raises(CLI.STOPS) as caught:
            CLI.intake(**dict(args, **over), scratch_dir=tmp_path / name, mode=None if real else mode)
        assert str(caught.value).split(":")[0] == code, (name, str(caught.value))
        assert not (tmp_path / name / "receipt.json").exists()
    bad("no-release", "EXPECTED_RELEASE_MISSING", release=None)
    bad("release", "SPECIALIST_RELEASE_MISMATCH", release="0" * 40)
    bad("wrong-registry", "SPECIALIST_RECEIPT_NOT_CONSISTENT", specialist_registry=package()["root"] / "registry.sqlite3")
    altered = tmp_path / "altered"
    shutil.copytree(specialist["scratch"], altered)
    receipt = _jread(altered / "receipt.json")
    receipt["core"]["best_cold_grade"] = "OPERATIONALLY_ACCEPTED"
    (altered / "receipt.json").write_text(json.dumps(receipt, sort_keys=True, indent=1), encoding="utf-8")
    bad("altered-grade", "SPECIALIST_RECEIPT_NOT_CONSISTENT", specialist=altered)
    with pytest.raises(CLI.STOPS):  # synthetic evidence can never be read through the real lane
        CLI.intake(**args, scratch_dir=tmp_path / "relabel")
    record = {"schema_id": IC.ACCEPTANCE_SCHEMA, "receipt_id": specialist["result"]["receipt_id"], "reviewer": "SIDE27",
              "decision": "ACCEPTED", "rubric_commitment": core["specialist"]["rubric_commitment"]}
    path = tmp_path / "acceptance.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    bad("accepted", "SYNTHETIC_CANNOT_BE_ACCEPTED", acceptance=path, expected_acceptance=IC.sha_json(record))


# ------------------------------------------------------------------ R005


def test_integrated_qualification_native_chain(tmp_path, monkeypatch):
    p = package()
    registry = FE.load_wp170(p["root"] / "wp170.sqlite3", _jread(p["root"] / "forecast.json")["wp170"]["experiment_id"])[0]
    assert registry["experiment_id"] and registry["split_assignment_id"]  # the native WP170 lineage loads read-only
    c = campaign()
    done = _cli("qualify", campaign=c["scratch"], protocol=protocol(tmp_path), opportunity=None, scratch_dir=tmp_path / "q1")
    assert done["status"] == "RUN_COMPLETE" and done["decision"] == "NOT_QUALIFIED"
    assert CLI.verify(tmp_path / "q1")["status"] == "VERIFIED"
    result = _core(tmp_path / "q1")["economics"]
    member = result["wp170"]["membership"]
    assert result["wp170"]["status"] == "WP170_REFERENCES_VERIFIED_READ_ONLY_MEMBERSHIP_MAPPED" and member["denominators"]["mapped"] == 1
    assert member["labels_read_for_mapping"] is False and member["oos_release"] == "NOT_RELEASED" and member["entries"][0]["role"] == "OUT_OF_SAMPLE"
    facts = result["execution"]["mechanics"]
    assert (facts["weighted_execution_price"], facts["fee_upper_bound_usd"], facts["slippage_per_share"]) == ("0.4", "0.048", "0")
    assert facts["price_bound_capacity_shares"] == "50" and result["execution"]["unknowns"]["adverse_selection_cost"] is None
    assert {"EVIDENCE_IS_SYNTHETIC", "SAMPLE_INSUFFICIENT", "OPERATING_COST_UNKNOWN", "SPREAD_UNKNOWN", "BOOK_CONTINUITY_UNPROVEN",
            "PROSPECTIVE_PROTOCOL_NOT_EXECUTED", "WP173_ADMISSION_ABSENT"} <= set(result["blockers"])
    assert "WP170_EXPERIMENT_UNBOUND" not in result["blockers"]
    assert {e["verdict"] for e in result["net_edge_per_share"].values()} == {"UNKNOWN_COST", "UNKNOWN_FORECAST_ABSTAINED"}
    if p["replay_blocker"] is None:
        assert (result["execution"]["wp172_status"], result["execution"]["wp173_refusal"]) == ("DIAGNOSTIC_ONLY", "WP172_BINDING_INVALID")
    # known costs: the only independent method falls below the frozen threshold once costs and slippage are charged
    priced = protocol(tmp_path, operating_usd_per_trade="0.10", provider_usd_per_decision="0.02")
    assert _cli("qualify", campaign=c["scratch"], protocol=priced, opportunity=None, scratch_dir=tmp_path / "q2")["decision"] == "NOT_QUALIFIED"
    edges = _core(tmp_path / "q2")["economics"]["net_edge_per_share"]
    assert edges[FE.BASE_RATE]["verdict"] == "NO_TRADE_ADVERSE_NET_EDGE" and edges[FE.BASE_RATE]["gross"] == "0.003225806452"
    assert edges[FE.MARKET]["independent_of_market"] is False and edges[FE.WANG]["independent_of_market"] is False
    # protocol refusals at the operator
    for name, path, new, code in (("market", "target.market_id", B1._mid("560002"), "PROTOCOL_TARGET_MISMATCH"),
                                  ("split", "split.embargo_seconds", 0, "PROTOCOL_SPLIT_INVALID"),
                                  ("cohort", "cohort.min_independent_events", 1, "PROTOCOL_COHORT_INVALID")):
        file = tmp_path / (name + ".json")
        file.write_text(json.dumps(ICT.changed(_jread(priced), path, new)), encoding="utf-8")
        assert _stop(_cli("qualify", campaign=c["scratch"], protocol=file, opportunity=None, scratch_dir=tmp_path / name)) == code
    # no risk, order, permit or capital module is ever imported by this operator's own code
    for module in (CLI, IC):
        text = Path(module.__file__).read_text(encoding="utf-8")
        for name in ("risk_engine", "execution_gateway", "exploratory_gate_c", "strategy_lifecycle", "paper_trading", "order_management"):
            assert name not in text
    # the optional opportunity lane: a real 03A proof stays a non-executable preview, unlinked to this campaign
    proof, proof_scratch, *_ = D3.prepared_run(tmp_path)
    assert proof["conclusion"] in ("PLUMBING_ONLY", "VERIFIED_OUTCOME_FEEDBACK_OBSERVED")
    assert _cli("qualify", campaign=c["scratch"], protocol=priced, opportunity=proof_scratch, scratch_dir=tmp_path / "q3")["decision"] == "NOT_QUALIFIED"
    preview = _core(tmp_path / "q3")["opportunity_preview"]
    assert preview["manifest_id"] == proof["manifest_id"] and preview["executable"] is False and preview["linked_to_this_campaign"] is False
    manifest = _jread(proof_scratch / "manifest.json")
    manifest["conclusion"] = "BLOCKED"
    broken = tmp_path / "broken-proof"
    shutil.copytree(proof_scratch, broken)
    (broken / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert _stop(_cli("qualify", campaign=c["scratch"], protocol=priced, opportunity=broken,
                      scratch_dir=tmp_path / "q4")) == "OPPORTUNITY_PROOF_NOT_VERIFIED"


# ------------------------------------------------------------------ R006


def test_integrated_learning_and_recovery(tmp_path, request, monkeypatch):
    # source-only: an unsealed scratch is uncertain evidence; it is never verified, resumed or retried
    torn = tmp_path / "torn"
    (torn / "stages").mkdir(parents=True)
    assert _stop(_cli("verify", scratch_dir=torn)) == "RUN_NOT_SEALED"
    assert _stop(_cli("run", inputs=package()["root"], pin_root=Path(PIN or "/unused"), scratch_dir=torn)) == "SCRATCH_NOT_EMPTY"
    c, done = campaign(), learned(request)
    core = done["core"]
    # two distinct finite cycles; the second was chosen by a reviewed route and both evidence chains are exact
    assert [x["cycle"] for x in core["cycles"]] == [1, 2] and len({x["campaign_id"] for x in core["cycles"]}) == 2
    assert len({x["b4_receipt_id"] for x in core["cycles"]}) == 2 and core["cycles"][0]["b4_receipt_id"] == c["core"]["receipts"]["b4"]
    assert [(d["kind"], d["execution"]) for d in core["decisions"]] == [
        ("CHAMPION", "PLANNED_ONLY"), ("CANDIDATE", "EXECUTED_NATIVE_B4"), ("ROLLBACK", "PLANNED_ONLY")]
    assert core["decisions"][0]["campaign_id"] == core["decisions"][2]["campaign_id"]  # rollback restores the champion
    assert core["routing_outcome"] == "ROLLED_BACK_TO_CHAMPION" and core["improvement_demonstrated"] is False
    assert core["samples"]["new_independent_samples"] == 0 and core["unknown"] == {"cost": "UNKNOWN_NOT_MEASURED", "elapsed": "UNKNOWN_NOT_MEASURED"}
    plan = core["a9"]["evaluation"]
    assert all(plan[k] for k in ("baseline", "challenger", "held_out", "falsifier", "rollback_trigger"))
    assert (core["a9"]["status"], core["a9"]["applies_changes"], core["a9"]["authorizes"]) == ("PENDING_SIDE27_REVIEW", False, "NOTHING")
    # replay: native recovery re-verifies the sealed cycle, dispatches nothing and changes no byte
    sealed = CLI._tree(done["scratch"])
    dispatched = LRT._no_dispatch(monkeypatch)
    assert CLI.verify(done["scratch"])["status"] == "VERIFIED" and dispatched == [] and CLI._tree(done["scratch"]) == sealed
    monkeypatch.undo()
    assert core["replay"] == {"b5a": "SEALED_VERIFIED", "a9": "SEALED_VERIFIED", "new_dispatches": 0, "new_samples": 0}
    # the Control Center reads the sealed evidence through its own closed schema, and only reads
    projection = CLI.A9.AGENT_OPS.validate_projection((done["scratch"] / "stages" / "control_center.json").read_bytes())
    assert projection["projection_id"] == core["control_center"]["projection_id"]
    # A9's proposal has one native intake record; it decides nothing, and the cockpit shows that exact record
    work, taken = done["scratch"] / "stages", core["a9"]["intake"]
    record, a9 = _jread(work / CLI.A9_INTAKE), _jread(work / "a9" / "receipt.json")
    assert (record["a9_receipt_id"], record["proposal_id"]) == (core["receipts"]["a9"], core["a9"]["proposal_id"])
    assert taken == {"intake_id": record["intake_id"], "status": "PENDING_SIDE27_REVIEW", "reviewer": None, "authorizes": "NOTHING"}
    assert (projection["proposal"]["intake_id"], projection["proposal"]["intake_status"]) == (taken["intake_id"], taken["status"])
    assert projection["lineage"]["a9_receipt_id"] == core["receipts"]["a9"] and not (work / "a9" / CLI.A9_INTAKE).exists()
    # the methods evidence is the copy A8 verified and used; nothing outside it can stand in for it, even fully re-hashed
    methods = "inputs/methods/receipt.json"
    assert core["receipts"]["methods"] == _jread(work / "b5a" / methods)["receipt_id"] == _core(work / "b5a")["methods"]["methods_receipt_id"]
    assert _core(work / "b5a")["methods"]["binding_status"] == "SEPARATE_FIXTURE_NOT_BOUND"
    forecast = request.getfixturevalue("bound_forecast")
    code, foreign_methods, foreign = MR._run(tmp_path, forecast[0], MR.methods_doc(forecast[1]["receipt_id"], case_label="foreign"))
    assert code == 0 and foreign["receipt_id"] != core["receipts"]["methods"]  # a valid native receipt, but not the consumed one

    def swap_id(root, sealed_core):
        _put(root / methods, dict(_jread(root / methods), receipt_id="fcstmeth:sha256:" + "0" * 64))
        sealed_core["receipts"]["methods"] = "fcstmeth:sha256:" + "0" * 64

    def same_id(root, _sealed):
        changed = _jread(root / methods)
        changed["core"]["capability"] = {}
        _put(root / methods, changed)

    def other_run(root, sealed_core):
        shutil.rmtree(root / "inputs" / "methods")
        shutil.copytree(foreign_methods, root / "inputs" / "methods")
        sealed_core["receipts"]["methods"] = foreign["receipt_id"]

    def outcomes(root, _sealed):
        _put(root / "inputs" / "outcomes.json", dict(_jread(root / "inputs" / "outcomes.json"), note="changed"))

    def project(root, sealed_core, taken_):
        built = CLI.A9.BI.build_projection(
            release_head=a9["core"]["proposal"]["release_head_sha"], b4_receipts=[_jread(c["scratch"] / "stages" / "b4" / "receipt.json")],
            b5a=_jread(work / "b5a" / "receipt.json"), a9_receipt=a9, intake=taken_, inspections=[], evidence_as_of=c["core"]["as_of"])
        _put(root / "stages" / "control_center.json", built)
        sealed_core["control_center"]["projection_id"] = built["projection_id"]

    def retaken(root, sealed_core, receipt_id=a9["receipt_id"], **over):
        changed = dict(CLI.A9.BI.build_intake(receipt_id, a9["core"]["proposal"]), **over)
        changed["intake_id"] = CLI.A9.BI.ident("intake", {k: v for k, v in changed.items() if k != "intake_id"})
        _put(root / "stages" / CLI.A9_INTAKE, changed)
        sealed_core["a9"]["intake"] = {k: changed[k] for k in taken}
        project(root, sealed_core, changed)
    cases = (("control", lambda *_: None, None), ("methods-id", swap_id, "LEARNING_COPY_MISMATCH"), ("methods-bytes", same_id, "LEARNING_COPY_MISMATCH"),
             ("methods-foreign", other_run, "LEARNING_COPY_MISMATCH"), ("outcomes", outcomes, "LEARNING_COPY_MISMATCH"),
             ("intake-missing", lambda root, _: (root / "stages" / CLI.A9_INTAKE).unlink(), "A9_INTAKE_UNREADABLE"),
             ("intake-approved", lambda *a: retaken(*a, status="APPROVED", reviewer="SIDE27"), "INTAKE_MISMATCH"),
             ("intake-foreign", lambda *a: retaken(*a, receipt_id="a9receipt:sha256:" + "0" * 64), "INTAKE_MISMATCH"),
             ("projection-without-intake", lambda *a: project(*a, None), "PROJECTION_NOT_FROM_THIS_EVIDENCE"))
    for name, change, code in cases:
        result = forge(done["scratch"], tmp_path / ("forged-" + name), change)
        assert result["failures"] == ([] if code is None else ["RECOMPUTE_REFUSED:" + code]), (name, result)
    # so a forged learning record cannot reach the capability accounting either
    assert _cli("qualify", campaign=c["scratch"], protocol=protocol(tmp_path), opportunity=None, scratch_dir=tmp_path / "q")["status"] == "RUN_COMPLETE"
    assert _stop(_cli("readiness", learn=tmp_path / "forged-methods-bytes", qualify=tmp_path / "q", intake=None,
                      scratch_dir=tmp_path / "forged-ready")) == "NATIVE_STAGE_REFUSED:TAMPER_DETECTED"
    # a run that dies inside a native stage leaves an unsealed scratch and an untouched prior cycle
    prior = CLI._tree(c["scratch"])

    def die(*_a, **_k):
        raise KeyboardInterrupt
    monkeypatch.setattr(CLI.A9, "run", die)
    with pytest.raises(KeyboardInterrupt):
        _cli("learn", scratch_dir=tmp_path / "killed", **done["args"])
    monkeypatch.undo()
    assert _stop(_cli("verify", scratch_dir=tmp_path / "killed")) == "RUN_NOT_SEALED"
    assert _stop(_cli("learn", scratch_dir=tmp_path / "killed", **done["args"])) == "SCRATCH_NOT_EMPTY"
    assert CLI._tree(c["scratch"]) == prior and CLI.verify(c["scratch"])["status"] == "VERIFIED"
    # a lookahead outcome is refused by the native learner, and a foreign review never routes
    early = _jread(done["args"]["outcomes"])
    early["records"][0]["known_time"] = early["records"][0]["resolved_time"] = "2026-06-01T00:00:00Z"
    path = LRT._jwrite(tmp_path / "early.json", early)
    assert _cli("learn", scratch_dir=tmp_path / "early-run", **dict(done["args"], outcomes=path))["status"] == "STOPPED"
    assert _cli("learn", scratch_dir=tmp_path / "foreign", **dict(done["args"], expected_review=["b5areview:sha256:" + "0" * 64] * 2))[
        "status"] == "STOPPED"


# ------------------------------------------------------------------ R008


def test_integrated_portable_readiness_and_authority(tmp_path, request, capsys):
    # source-only: closed usage errors, no approval flag, no path echo
    for argv in (["run"], ["readiness", "--approve"], ["deploy"]):
        with pytest.raises(SystemExit) as caught:
            CLI.main(argv)
        assert caught.value.code == 2 and json.loads(capsys.readouterr().out)["reason_code"] == "USAGE_INVALID"
    assert CLI.main(["verify", "--scratch-dir", str(tmp_path / "absent")]) == 1
    assert str(tmp_path) not in capsys.readouterr().out
    c, done = campaign(), learned(request)
    assert _cli("qualify", campaign=c["scratch"], protocol=protocol(tmp_path), opportunity=None, scratch_dir=tmp_path / "q")["status"] == "RUN_COMPLETE"
    ready = _cli("readiness", learn=done["scratch"], qualify=tmp_path / "q", intake=None, scratch_dir=tmp_path / "ready")
    assert ready["status"] == "RUN_COMPLETE" and ready["full_system_state"] == "INTEGRATION_INCOMPLETE"
    core = _core(tmp_path / "ready")
    assert core["a9_intake"] == done["core"]["a9"]["intake"] and core["a9_intake"]["authorizes"] == "NOTHING"
    assert core["roles_consumed"] == ["A%d" % i for i in range(1, 10)] and core["specialist"] == IC.SPECIALIST_PENDING
    rows = {r["capability_id"]: r for r in core["capabilities"]["rows"]}
    assert len(rows) == 36 and core["capabilities"]["change_counts"] == {"CONNECTED_BY_THIS_PACKAGE": 1, "REOBSERVED": 16, "UNCHANGED_OPEN": 19}
    assert rows["R3-27"]["observed_in"] == "DISCOVERY" and rows["R3-05"]["observed_in"] == "W01" and rows["R3-20"]["observed_in"] == "METHODS"
    assert {"R3-09", "R3-15", "R3-21"} <= {k for k, r in rows.items() if r["recorded_not_invoked"]}
    expected = {"FORECAST_WP170_INTERFACE", "LEARNING_AND_IMPROVEMENT", "COORDINATOR_RECOVERY"}
    if package()["replay_blocker"] is None:
        expected.add("WP172_WP173_READ_ECONOMICS")
    assert {k for k, g in core["gates"].items() if g["technical"] == "PASS"} == expected
    # portable: move the whole tree, verify it cold in a fresh process with no pin in the environment
    moved = tmp_path / "moved" / "elsewhere"
    shutil.copytree(tmp_path / "ready", moved)
    env = {k: v for k, v in os.environ.items() if "HERMES" not in k}
    cold = subprocess.run([sys.executable, "-B", str(Path(CLI.__file__)), "verify", "--scratch-dir", str(moved.resolve())],
                          capture_output=True, text=True, env=env, timeout=900, check=False)
    assert cold.returncode == 0 and json.loads(cold.stdout)["status"] == "VERIFIED", cold.stdout + cold.stderr
    if os.environ.get("W15_EVIDENCE_DIR"):
        out = Path(os.environ["W15_EVIDENCE_DIR"]).resolve()
        for name, tree in (("campaign", c["scratch"]), ("readiness", tmp_path / "ready")):
            shutil.copytree(tree, out / name)
        (out / "cold_verify.json").write_text(cold.stdout, encoding="utf-8")
    # every altered, missing, foreign, empty-directory or re-labelled member is detected on the campaign receipt
    def tamper(name: str, change, *, expect: str = "WITNESS_MISMATCH") -> None:
        copy_ = tmp_path / ("tamper-" + name)
        shutil.copytree(c["scratch"], copy_)
        change(copy_)
        result = CLI.run_safe(A9T._args(command="verify", scratch_dir=copy_))
        assert result["status"] == "TAMPER_DETECTED" and expect in result["failures"] and result["receipt_id"] is None, (name, result)

    def relabel(root: Path) -> None:
        receipt = _jread(root / "receipt.json")
        receipt["core"]["evidence_class"] = "OPERATIONAL"
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")

    def reseal(root: Path) -> None:  # a forged receipt with a consistent witness and a recomputed id still fails the recompute
        receipt = _jread(root / "receipt.json")
        receipt["core"]["discovery"]["denominators"]["refused"] = 0
        body = {k: receipt[k] for k in ("kind", "core", "measured", "witness")}
        receipt["receipt_id"] = CLI.PREFIX["campaign"] + IC.sha_json(body)
        (root / "receipt.json").write_bytes(CLI.SG.canonical_bytes(receipt))

    def discovery_row(root: Path) -> None:
        store = root / "stages" / "discovery" / "discovery_registry.sqlite3"
        connection = sqlite3.connect(store)
        connection.execute("PRAGMA user_version = 99")
        connection.commit()
        connection.close()
    tamper("file", lambda r: (r / "stages" / "cases" / "b4.json").write_bytes(b"{}"))
    tamper("missing", lambda r: (r / "stages" / "spine" / "receipt.json").unlink())
    tamper("foreign", lambda r: (r / "note.txt").write_bytes(b"x"))
    tamper("directory", lambda r: (r / "stages" / "empty").mkdir())
    tamper("registry", discovery_row)
    tamper("relabel", relabel, expect="RECEIPT_ID_MISMATCH")
    tamper("reseal", reseal, expect="CORE_MISMATCH")

    def other_memory(root: Path, sealed: dict) -> None:  # discovery redone consistently, but over Alpha memory that was not the input
        store = root / "stages" / "discovery"
        shutil.copyfile(root / "stages" / "alpha_registry.sqlite3", store / "alpha_registry.sqlite3")
        (store / "discovery_registry.sqlite3").unlink()
        records = CLI._chosen(root, CLI._package(root / "inputs"), SP.load_grounding(root / "inputs" / "grounding"))[3]
        assert ADR.initialize_alpha_discovery_registry(store / "discovery_registry.sqlite3").is_valid
        assert ADR.append_alpha_discovery_records(store / "discovery_registry.sqlite3", records).status == "REGISTRY_APPEND_COMMITTED"
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(CLI, "_same", lambda *_: None, raising=False)
            sealed.update(CLI._derive_campaign(root))
    assert forge(c["scratch"], tmp_path / "forged-memory", other_memory)["failures"] == ["RECOMPUTE_REFUSED:DISCOVERY_COPY_MISMATCH"]
    # receipts of different campaigns cannot be combined, kinds cannot be swapped, and a sealed scratch is never reused
    assert _stop(_cli("readiness", learn=tmp_path / "q", qualify=tmp_path / "q", intake=None, scratch_dir=tmp_path / "swap")) == "RECEIPT_KIND_INVALID"
    assert _stop(_cli("qualify", campaign=c["scratch"], protocol=protocol(tmp_path), opportunity=None, scratch_dir=tmp_path / "q")) == "SCRATCH_NOT_EMPTY"
    assert core["authority"] == IC.AUTHORITY and not any(core["authority"][k] for k in (
        "orders", "capital_usd", "live", "paper", "execution", "self_approval", "network_calls", "provider_calls"))


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01 R003: the real research hand-off


def real_package(base: Path) -> dict:
    """The native B1/B2 builders over the same markets, with the real class label; there is no synthetic-only B3 case."""
    requests, build = T.rel_request, B1.build_world
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(T, "rel_request", lambda *a, **k: dict(requests(*a, **k), corpus_class="LOCAL_REAL_PIT"))
        patch.setattr(B1, "build_world", lambda where, markets: W14.grounded_world(where, "LOCAL_REAL_PIT", build, markets=markets))
        w = T.build_b2_world(base / "world")
    g, ledger, root = w["world"], w["ledger"], base / "package"
    shutil.copytree(g["grounding"], root / "grounding")
    shutil.copytree(w["rel_scratch"], root / "rel")
    shutil.copyfile(g["registry"], root / "registry.sqlite3")
    (root / "wallet").mkdir()
    for path in ledger["base"].iterdir():
        shutil.copyfile(path, root / "wallet" / (CLI.LEDGER if path == Path(ledger["path"]) else path.name))
    spine, b2 = B1.spine_case(g), T.b2_case("x", w["rel"]["receipt_id"], ledger)
    for case, filled in ((spine, ("target_market_id",)), (b2, ("target_market_id", "spine_receipt_id"))):
        for key in filled:
            del case[key]
    rights = {"corpus_class": "LOCAL_REAL_PIT", "owner_grant_reference": "test text, no grant exists", "statement": "Fixture text only."}
    for name, value in (("campaign", ICT.campaign_doc(rights=rights)), ("spine", spine), ("b2", b2),
                        ("forecast", dict(B1.forecast_cases(g, outcome=None), corpus_class="LOCAL_REAL_PIT"))):
        (root / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")
    return {"root": root, "world": g}


# the capture clocks of the operational tests, moved to the minute after this grounding's cutoff
SAME_DAY = {"ENROL": "2026-06-01T12:00:10Z", "GAMMA_AT": "2026-06-01T12:00:20.000000Z", "BOOK_AT": "2026-06-01T12:00:30.000000Z",
            "DECIDED": "2026-06-01T12:00:30Z", "DELTA_AT": "2026-06-01T12:00:31.000000Z", "WINDOW_END": "2026-06-01T12:00:32Z"}


def test_operational_real_research_handoff(tmp_path, monkeypatch, request, specialist):
    """Discovery, grounding, A1-A7 and one accepted probability for one market; the same numbers reach scoring and execution."""
    from tests.tools.alpha import test_operational_completion as OC
    # source-only: the command line cannot relax anything, and no fixture acceptance can be read as an independent one
    with pytest.raises(SystemExit):
        CLI.main(["research", "--fixture"])
    assert IC.FIXTURE_ACCEPTANCE_SCHEMA != IC.ACCEPTANCE_SCHEMA and "REAL" not in IC.CEILINGS
    W14._need_custody()
    p = real_package(tmp_path / "built")
    scratch = tmp_path / "campaign"
    result = _cli("run", inputs=p["root"], pin_root=Path(PIN), scratch_dir=scratch)
    assert result["status"] == "RUN_COMPLETE", result
    core = _core(scratch)
    assert core["rights"]["corpus_class"] == "LOCAL_REAL_PIT" and core["receipts"]["b3"] is None
    a5 = _core(scratch / "stages" / "evidence" / "case-01")["a5_relations"]
    assert a5["selected"] and not any(s["reason"] is None for s in a5["selected"])

    claims = [json.loads(W14._claims("f1", "p1", "FOR", "cpi-pro", B1.PRO))["claims"], json.loads(W14._claims("x1", "p2", "AGAINST", "cpi-con", B1.CON))["claims"]]
    answers = (json.dumps({"claims": claims[0], "p_yes": "0.62", "p_low": "0.5", "p_high": "0.7"}),
               json.dumps({"claims": claims[1], "p_yes": "0.41", "p_low": "0.3", "p_high": "0.6"}))
    batch, registry, plan = W14.run_batch(p["world"], tmp_path / "p2", W14.P2, ((), ()), answers)
    read = W14.OP.read_batch(batch, registry, W14.P2, "CONTROLLED_FIXTURE")
    for name, value in SAME_DAY.items():
        monkeypatch.setattr(OC, name, value)
    (tmp_path / "ops").mkdir()
    world, found = OC.World(tmp_path / "ops", monkeypatch), p["world"]["market"]
    files = world.files(found, {"starts_at": "2026-06-01T00:00:00Z"}, {"valid_from": "2026-06-01T00:00:00Z"})
    grounded = SP.load_grounding(scratch / "inputs" / "grounding")
    native_id = next(m.market_id for m in grounded["universe"].markets if m.market_id.rsplit(":", 1)[-1] == found["market_id"])
    asked = next(m.question_text for m in grounded["universe"].markets if m.market_id == native_id)
    terms = {"question": asked, "description": grounded["rules"][native_id]["text"]}  # the archived page states the grounded rule
    capture = world.capture(found, OC.seams(found, OC.gamma(found, **terms), at=OC.GAMMA_AT, frames=OC.book(found)), files)
    given = {"source_receipt_id": read["receipt_id"], "method_sha256": IC.specialist_method(read), "p_yes": "0.62", "cutoff": core["as_of"]}
    economics, priced = world.economics(found, capture, forecast=given)
    assert priced["status"] == "RUN_COMPLETE" and priced["evidence_origin"] == "CONTROLLED_FIXTURE"
    record = {"schema_id": IC.FIXTURE_ACCEPTANCE_SCHEMA, "receipt_id": read["receipt_id"], "reviewer": "FIXTURE_ONLY", "decision": "ACCEPTED",
              "rubric_commitment": read["core"]["custody"]["rubric_commitment"]}

    def accept(name: str, value: dict) -> dict:
        path = tmp_path / (name + "-acceptance.json")
        path.write_text(json.dumps(value), encoding="utf-8")
        return {"acceptance": path, "expected_acceptance": IC.sha_json(value)}
    args = dict(campaign=scratch, economics=economics, specialist=batch, specialist_registry=registry, release=plan["source_commit"],
                market_notes=None, market_registry=None, relation_notes=None, relation_registry=None, **accept("good", record))
    done = _cli("research", scratch_dir=tmp_path / "bare", **args)
    assert (done["status"], done.get("acceptance")) == ("RUN_COMPLETE", "FIXTURE_ACCEPTANCE_NOT_INDEPENDENT"), done
    bare = _core(tmp_path / "bare")
    assert (bare["evidence_origin"], bare["evidence_ceiling"], bare["tradable"]) == ("CONTROLLED_FIXTURE", "TECHNICAL_ONLY", False)
    assert bare["forecast"]["p_yes"] == "0.62" and bare["forecast"]["falsifier"]["p_yes"] == "0.41" and bare["forecast"]["age_seconds"] == 30
    assert set(bare["forecast"]["score"]["methods"]) == set(FE.METHODS) | {IC.SPECIALIST_METHOD}
    assert bare["forecast"]["score"]["denominators"]["selected"] == 1 and bare["specialist"]["independent_acceptance"] == "SYNTHETIC_SEAM_ONLY"
    assert bare["relations"] and all(r["reason"] for r in bare["relations"])  # A5 abstains on every model and A6/A7 still report
    assert any("REAL_RULE_CONFIRMATION_ABSENT" in r["reason"] for r in bare["relations"]), bare["relations"]
    assert bare["wallet"]["status"] and bare["economics"]["receipt_id"] == priced["receipt_id"] and bare["economics"]["verdict"] == "NOT_QUALIFIED"

    # the accepted P2 hand-off is the one producer a study can bind a forecast to; the fixture ceiling keeps it from qualifying
    for name, value in (("FROZEN_AT", "2026-05-31T00:00:00Z"), ("ENROL_SEEN", "2026-06-01T12:00:05.000000Z"),
                        ("HORIZON", "2026-06-20T00:00:00Z"), ("COMMIT", "2026-06-01T12:01:00Z")):
        monkeypatch.setattr(OC, name, value)
    june = dict(method={"method_id": "p2-specialist", "method_sha256": IC.specialist_method(read)},
                pipeline_sha256=bare["code_identity"].rsplit(":", 1)[-1],
                window={"starts_at": "2026-06-01T00:00:00Z", "ends_at": "2026-07-01T00:00:00Z", "longest_horizon_seconds": 30 * 86400,
                        "grace_seconds": 86400})

    def opened(target: dict, name: str | None = None, page: dict | None = None, rule: dict | None = None) -> OC.Study:
        """A June study enrolled from one Gamma capture taken under a June plan."""
        one = OC.Study.__new__(OC.Study)
        one.world, one.found, one.dir = world, [target], world.root / f"study-{name or target['market_id']}"
        world.at(OC.FROZEN_AT)
        frozen = dict(june, universe=[target["market_id"]], **({} if rule is None else {"decision_rule": rule, "decision_rule_sha256": OC.PS.digest(rule)}))
        one.step("freeze", OC.protocol(**frozen))
        world.at(OC.ENROL)
        june_files = world.files(target, {"starts_at": "2026-06-01T00:00:00Z"}, {"valid_from": "2026-06-01T00:00:00Z"})
        page = page or (OC.gamma(target, **terms) if target == found else OC.gamma(target))  # the archived terms of this market
        one.step("enrol", captures=[world.capture(target, OC.seams(target, page, at=OC.ENROL_SEEN), june_files)])
        world.at(OC.COMMIT)
        return one
    study, stranger = opened(found), opened(OC.market(77))
    edited = tmp_path / "bare-edited"
    shutil.copytree(tmp_path / "bare", edited)
    (edited / "receipt.json").write_bytes((edited / "receipt.json").read_bytes().replace(b'"0.62"', b'"0.63"', 1))
    assert OC.stopped(study.step, "forecast", research=edited) == "STUDY_PRODUCER_UNVERIFIED"
    assert OC.stopped(study.step, "forecast", research=economics) == "STUDY_PRODUCER_UNVERIFIED"  # not a research receipt
    assert OC.stopped(stranger.step, "forecast", research=tmp_path / "bare") == "STUDY_EVENT_NOT_ENROLLED"
    study.step("forecast", research=tmp_path / "bare")
    state, _ = OC.OPS._load_study(study.dir)
    committed = next(iter(state["events"].values()))["forecast"]
    assert (committed["p_yes"], committed["market_p_yes"], committed["producer"]["kind"]) == ("0.62", "0.59", "RESEARCH")
    assert committed["producer"]["receipt_id"] == done["receipt_id"] and committed["producer"]["economics_receipt_id"] == priced["receipt_id"]
    assert OC.PS.qualification(state) == ["CONTROLLED_FIXTURE_ORIGIN", "FORECAST_NOT_INDEPENDENTLY_ACCEPTED"]
    dearer = world.economics(found, capture, forecast=dict(given, p_yes="0.63"))[0]
    assert OC.stopped(study.step, "execution", economics=dearer) == "STUDY_EXECUTION_MISMATCH"  # another probability, same market
    study.step("execution", economics=economics)
    assert OC.OPS.verify_study(study.dir)["status"] == "VERIFIED"
    assert committed["producer"]["decision_rule_sha256"] == OC.PS.digest(OC.DECISION_RULE)  # 0.62 against 0.59: Yes at 0.60
    assert (committed["decision"], committed["token_id"], committed["limit_price"]) == ("TRADE", found["token_ids"][0], "0.6")

    # F02: the frozen decision rule and the exact resolution terms decide what one research hand-off may commit
    amended = opened(found, "amended", page=OC.gamma(found, **dict(terms, description=terms["description"] + " Amended.")))
    assert OC.stopped(amended.step, "forecast", research=tmp_path / "bare") == "STUDY_RULE_MISMATCH"  # same id and question
    loose = opened(found, "loose", rule=dict(OC.DECISION_RULE, min_edge="0.01"))
    assert OC.stopped(loose.step, "forecast", research=tmp_path / "bare") == "STUDY_DECISION_RULE_MISMATCH"  # its rule buys at 0.61
    real = OC.OPS.B3.admitted_binding
    for name, change in (("side", lambda core: dict(core, token_id=found["token_ids"][1])),
                         ("size", lambda core: dict(core, decision=dict(core["decision"], shares="11")))):
        with monkeypatch.context() as patch:  # a B3 receipt that priced another side or size than the frozen rule chose
            patch.setattr(OC.OPS.B3, "admitted_binding", lambda path: (change(real(path)[0]), *real(path)[1:]))
            assert OC.stopped(opened(found, name).step, "forecast", research=tmp_path / "bare") == "STUDY_DECISION_RULE_MISMATCH", name
    with monkeypatch.context() as patch:  # the page B3 read at decision time states other terms than the enrolment
        patch.setattr(OC.OPS, "_decision_terms", lambda folder, economics: "e" * 64)
        assert OC.stopped(opened(found, "decision-terms").step, "forecast", research=tmp_path / "bare") == "STUDY_RULE_MISMATCH"
    strict = opened(found, "strict", rule=dict(OC.DECISION_RULE, min_edge="0.05"))
    strict.step("forecast", research=tmp_path / "bare")
    state, _ = OC.OPS._load_study(strict.dir)
    kept = next(iter(state["events"].values()))["forecast"]
    assert (kept["decision"], kept["reason"], kept["token_id"], kept["p_yes"], kept["cost_usd"]) == (
        "REFUSED", "EDGE_BELOW_RULE", None, "0.62", committed["cost_usd"])  # refused, still counted with its cost
    assert OC.stopped(strict.step, "execution", economics=economics) == "STUDY_EXECUTION_WITHOUT_DECISION"
    assert OC.OPS.verify_study(strict.dir)["status"] == "VERIFIED"
    again = opened(found, "again")
    again.step("forecast", research=tmp_path / "bare")
    forged = tmp_path / "forged-study"
    shutil.copytree(again.dir, forged)
    last = sorted((forged / "journal").iterdir())[-1]
    entry = json.loads(last.read_text())
    entry["body"] = dict(entry["body"], p_yes="0.7", limit_price="0.68")  # obeys the rule, but no evidence ever produced it
    last.write_bytes(OC.SG.canonical_bytes(entry))
    assert OC.OPS._load_study(forged)[0]["events"] and OC.stopped(OC.OPS.verify_study, forged) == "STUDY_EVIDENCE_MISMATCH"

    # P1 and P3 over exactly the native facts of this campaign: they add a reading and change no number
    package_, native = CLI._package(scratch / "inputs"), SP.load_grounding(scratch / "inputs" / "grounding")
    rows = IC.triage_rows(CLI._chosen(scratch, package_, native)[0])
    rel, b2 = _core(scratch / "inputs" / "rel"), _core(scratch / "stages" / "evidence" / "case-01")

    def items(*facts):
        return tuple(tuple((i["id"], i["text"]) for i in W14.OP.native_items(f)) for f in facts)
    ranking = list(reversed(IC.triage_facts(rows)))
    first = (json.dumps({"ranking": ranking, "why": "The later markets have the less clear rules."}), json.dumps({"claims": claims[0], "contradictions": []}))
    p1, p1_registry, _ = W14.run_batch(p["world"], tmp_path / "p1", W14.P1, items(IC.triage_facts(rows), {}), first)
    facts = IC.relation_facts(native["universe"], rel, b2["a6_wallet"])
    assert b2["a6_wallet"]["status"] == "ADMITTED" and len(facts[0]) >= 2 and facts[1]
    implied = next(r for r in rel["results"] if r["relation"] == "IMPLICATION" and r["disposition"] == "COUNTEREXAMPLE")
    left, right = (m.rsplit(":", 1)[1] for m in implied["market_ids"])
    second = (json.dumps({"relations": [{"left": left, "right": right, "kind": k, "why": "The rules look nested."} for k in ("IMPLIES", "EQUIVALENT")]}),
              json.dumps({"reading": "INSUFFICIENT", "fact_ids": ["target_events"], "why": "One event is not a sample."}))
    p3, p3_registry, _ = W14.run_batch(p["world"], tmp_path / "p3", W14.P3, items(*facts), second)
    full = dict(args, market_notes=p1, market_registry=p1_registry, relation_notes=p3, relation_registry=p3_registry)
    assert _cli("research", scratch_dir=tmp_path / "full", **full)["status"] == "RUN_COMPLETE"
    noted = _core(tmp_path / "full")
    market_notes, relation_notes = noted["notes"]["market_notes"], noted["notes"]["relation_notes"]
    assert {k: v for k, v in noted.items() if k != "notes"} == {k: v for k, v in bare.items() if k != "notes"}
    assert sorted(market_notes["native_order"]) == sorted(market_notes["order_for_attention"]) and market_notes["claims"] == claims[0]
    assert [r["status"] for r in relation_notes["relations"]["rows"]] == ["NOT_SUPPORTED_BY_NATIVE_MODEL", "NO_NATIVE_MODEL"]
    assert CLI.verify(tmp_path / "full")["status"] == "VERIFIED" and CLI.verify(tmp_path / "bare")["status"] == "VERIFIED"

    def edited(_, sealed: dict) -> None:
        sealed["forecast"]["p_yes"] = "0.70"
    assert forge(tmp_path / "bare", tmp_path / "forged", edited)["failures"] == ["CORE_MISMATCH"]

    def refuse(name: str, code: str, **over) -> None:
        out = tmp_path / ("no-" + name)
        assert _stop(_cli("research", scratch_dir=out, **dict(args, **over))).split(":")[0] == code, name
        assert not (out / "receipt.json").exists()
    other, _ = world.economics(found, capture, forecast=dict(given, p_yes="0.63"))
    late = world.economics(found, capture, forecast=dict(given, cutoff="2026-06-01T11:00:00Z"))[0]
    refuse("unaccepted", "SPECIALIST_NOT_ACCEPTED", acceptance=None)
    refuse("forged", "FIXTURE_ACCEPTANCE_INVALID", **accept("forged", dict(record, schema_id=IC.ACCEPTANCE_SCHEMA, reviewer="SIDE27")))
    refuse("rejected", "FIXTURE_ACCEPTANCE_INVALID", **accept("rejected", dict(record, decision="REJECTED")))
    refuse("rubric", "FIXTURE_ACCEPTANCE_INVALID", **accept("rubric", dict(record, rubric_commitment="sha256:" + "0" * 64)))
    refuse("anchor", "FIXTURE_ACCEPTANCE_INVALID", expected_acceptance="0" * 64)
    refuse("release", "SPECIALIST_RELEASE_MISMATCH", release="0" * 40)
    refuse("probability", "ECONOMICS_FORECAST_MISMATCH", economics=other)
    refuse("cutoff", "ECONOMICS_FORECAST_MISMATCH", economics=late)
    refuse("synthetic", "RESEARCH_NEEDS_REAL_CLASS_EVIDENCE", campaign=campaign()["scratch"])
    refuse("claims-only", "CLAIMS_ONLY_RECEIPT", specialist=specialist["scratch"], specialist_registry=specialist["registry"])
    refuse("half", "INPUT_PATH_UNUSABLE", market_notes=p1)
    refuse("swapped", "ROLE_CONTRACT_INVALID", market_notes=p3, market_registry=p3_registry)
    foreign, foreign_registry, _ = W14.run_batch(p["world"], tmp_path / "p1x", W14.P1, items({"1": "a", "2": "b"}, {}), (
        json.dumps({"ranking": ["2", "1"], "why": "A guess."}), first[1]))
    refuse("foreign-facts", "NOTES_FACTS_MISMATCH", market_notes=foreign, market_registry=foreign_registry)
    with monkeypatch.context() as patch:  # the same folder read as a recorded capture: a synthetic run can never join it
        real = CLI.B3.admitted_binding
        patch.setattr(CLI.B3, "admitted_binding", lambda d: (dict(real(d)[0], evidence_origin="RECORDED_CAPTURE"), *real(d)[1:]))
        refuse("origin", "EVIDENCE_ORIGIN_MIXED")

    # the accounting over the sealed historical readiness and these receipts: linked, never promoted
    learned_ = learned(request)
    assert _cli("qualify", campaign=campaign()["scratch"], protocol=protocol(tmp_path), opportunity=None, scratch_dir=tmp_path / "q")["status"] == "RUN_COMPLETE"
    assert _cli("readiness", learn=learned_["scratch"], qualify=tmp_path / "q", intake=None, scratch_dir=tmp_path / "ready")["status"] == "RUN_COMPLETE"
    optional = dict.fromkeys(("study", "learning", "improvement", "paper"))
    asked = dict(readiness=tmp_path / "ready", research=tmp_path / "full", **optional)
    counted = _cli("account", scratch_dir=tmp_path / "account", **asked)
    assert counted["status"] == "RUN_COMPLETE", counted
    assert (counted["status"], counted["full_system_state"], counted["real_evidence"], counted["accepted"]) == ("RUN_COMPLETE", "INTEGRATION_INCOMPLETE", 0, 0), counted
    table = {r["capability_id"]: r for r in _core(tmp_path / "account")["rows"]}
    assert table["R3-05"]["technical_receipts"] == [_jread(tmp_path / "full" / "receipt.json")["receipt_id"]]
    assert table["R3-03-FEES"]["technical_receipts"] == [priced["receipt_id"]] and table["R3-07"]["technical_receipts"] == []
    assert CLI.verify(tmp_path / "account")["status"] == "VERIFIED"
    assert _stop(_cli("account", scratch_dir=tmp_path / "no-paper", **dict(asked, paper=capture))) == "RECEIPT_KIND_INVALID"
