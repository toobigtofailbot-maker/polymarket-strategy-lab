"""S10-ADAPTIVE-WORKFLOW-EVALUATION-01 (W14A) R001-R007: the offline evaluation tool over actual native effects.

Everything here is offline and needs no external dev tool: TokenEconomizer / SkillOpt evidence is rebuilt in the shape
the dedicated external runs write (those runs are separate mandatory evidence; set ``W14A_EXTERNAL_RUNS`` to a folder
holding ``te_run.json`` / ``skillopt_run.json`` to check the actual files too). The native A9 positive needs a genuine
sealed B5-A scratch and so ``POLYMARKET_HERMES_PIN_ROOT`` (D001), like every native B4/B5-A/A9 positive; its
negatives and the B4 context comparison run everywhere.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import types

import pytest

from tests.data_layer.analytical_research.test_forecast_methods_integration import bound_forecast  # noqa: F401

try:
    from tests.tools.alpha import test_run_bot_improvement as A9T
except ImportError as blocked:  # Windows application control blocks the cockpit-ops test's nautilus DLL only
    # shortcut: the A9 fixtures used here never touch the cockpit-ops test module; Linux imports the real one
    sys.modules["tests.test_operator_cockpit_ops"] = types.ModuleType("cockpit_ops_unavailable:" + str(blocked)[:60])
    from tests.tools.alpha import test_run_bot_improvement as A9T
from tests.tools.alpha import test_run_nine_role_coordination as B4T
from tests.tools.alpha.test_forecast_evaluation import baseline, world  # noqa: F401
from tests.tools.alpha.test_forecast_wp170_binding import full_registry, grounding, legacy, legacy_v2, nm  # noqa: F401
from tests.tools.alpha.test_learning_feedback import legacy_learn  # noqa: F401
from tests.tools.alpha.test_run_forecast_methods_integration import methods_run  # noqa: F401
from tools.alpha import evaluate_adaptive_workflow as EV
from tools.alpha import run_bot_improvement as A9

REPO_ROOT = Path(__file__).resolve().parents[3]
WP_DIR = REPO_ROOT / "docs" / "wp_specs" / EV.WP_ID
PROMPT_SHA256 = "f391f3da54422d52692951d3575e09ed83362305e6bd06807e2d41babec06577"
SPEC_SHA256 = "7c9a57e8b4ad6eada0a44825b5324a4d6aab62a9a95dae8a863ba694160c774e"
MATRIX = REPO_ROOT / "docs" / "roadmaps" / "nine_agent_capability_first_20261117" / "03_FULL_36_CAPABILITY_ADOPTION_MATRIX.csv"
EXTERNAL = os.environ.get("W14A_EXTERNAL_RUNS")


def _stop(fn, *args) -> str:
    with pytest.raises(EV.AdaptiveStop) as excinfo:
        fn(*args)
    return str(excinfo.value)


def _pair() -> tuple[bytes, bytes]:
    return (WP_DIR / "wp_prompt.txt").read_bytes(), (WP_DIR / "wp_spec.json").read_bytes()


def _external(name: str):
    path = Path(EXTERNAL or "") / name
    return json.loads(path.read_bytes()) if EXTERNAL and path.is_file() else None


# ------------------------------------------------------------------ R001


def test_w14a_pinned_startup_projection():
    prompt, spec = _pair()
    assert hashlib.sha256(prompt).hexdigest() == PROMPT_SHA256 and hashlib.sha256(spec).hexdigest() == SPEC_SHA256
    proj = dict(EV.projection(prompt, spec), authority="NONE (native pair is sole truth)")
    assert EV.check_projection(prompt, spec, proj)["status"] == "PROJECTION_MATCHES_NATIVE"
    assert sorted(proj["requirements"]) == [f"R00{i}" for i in range(1, 8)] and len(proj["scope"]) == 9
    reqs = proj["requirements"]
    for variant, code in (
            (dict(proj, requirements={k: v for k, v in reqs.items() if k != "R004"}), "REQUIREMENT_MISSING"),
            (dict(proj, requirements=dict(reqs, R003=reqs["R003"] + " auto adopt allowed")), "REQUIREMENT_CHANGED"),
            (dict(proj, requirements=dict(reqs, R008="extra")), "REQUIREMENT_CHANGED"),
            (dict(proj, scope=proj["scope"] + ["src/x.py"]), "SCOPE_CHANGED"),
            (dict(proj, scope=proj["scope"][1:]), "SCOPE_CHANGED"),
            (dict(proj, tests=dict(proj["tests"], R001="test_other")), "TEST_MAPPING_CHANGED"),
            (dict(proj, spec_sha256="0" * 64), "PROJECTION_HASH_MISMATCH"),
            (dict(proj, authority="SPEC_KIT"), "PROJECTION_CLAIMS_AUTHORITY")):
        assert _stop(EV.check_projection, prompt, spec, variant) == code
    # a changed native pair no longer matches the projection made from the frozen one
    assert _stop(EV.check_projection, prompt + b"\n", spec, proj) == "PROJECTION_HASH_MISMATCH"
    run = {"commit": EV.SPEC_KIT_COMMIT, "git_created": False, "inside_repo": False,
           "files": [".specify/init-options.json", ".claude/skills/speckit-plan/SKILL.md"],
           "feature_docs": ["spec.md", "plan.md", "tasks.md", "analysis.md"]}
    assert EV.check_speckit_run(run)["status"] == "SPECKIT_EXTERNAL_ONLY"
    for over, code in (({"commit": "main"}, "UPSTREAM_PIN_MISMATCH"), ({"git_created": True}, "SPECKIT_GIT_CREATED"),
                       ({"files": run["files"] + [".specify/extensions.yml"]}, "SPECKIT_EXTENSION_PRESENT"),
                       ({"inside_repo": True}, "SPECKIT_INSIDE_REPO"),
                       ({"feature_docs": ["spec.md", "plan.md"]}, "SPECKIT_STEPS_MISSING")):
        assert _stop(EV.check_speckit_run, dict(run, **over)) == code
    readme = (REPO_ROOT / "docs" / "ai" / "codex" / "README.md").read_text(encoding="utf-8")
    assert EV.startup_order_ok(readme) and EV.SPEC_KIT_COMMIT in readme
    assert not EV.startup_order_ok("Spec Kit then Ponytail LITE")
    assert not any((REPO_ROOT / name).exists() for name in (".specify", "specs", ".skillopt-sleep", ".tokeneconomizer"))
    assert not list((REPO_ROOT / ".claude" / "skills").glob("speckit-*")) if (REPO_ROOT / ".claude" / "skills").is_dir() else True


# ------------------------------------------------------------------ R002


def te_run() -> dict:
    off = dict(EV.TE_SAFE_OFF, enabled=True, mode="auto")
    return {"commit": EV.TE_COMMIT,
            "configs": {"upstream_defaults": dict(off, toolprune="auto", loopguard="nudge"),
                        "te_disable": dict(off, enabled=False, toolprune="auto", loopguard="nudge"), "safe_off": off},
            "disabled_hook": {"stdout": "{}\n", "state_files": []},
            "safe_off_events": [{"event": "SessionStart", "answer": None, "error": "W14A_OFFLINE_GUARD:winspawn.spawn",
                                 "denied": ["winspawn.spawn"]},
                                {"event": "PostToolUse", "answer": {}, "error": None, "denied": []}],
            "accounting": {"overhead_safe_off": 0, "overhead_with_sidecalls": 700},
            "rollback": {"real_home_state_existed_before": False, "real_home_state_exists_after": False}}


def _usage(i, base=1000.0, cand=800.0, qb=True, qc=True, src="ACTUAL"):
    return {"task_id": f"t{i}", "usage_source": src,
            "baseline": {"effective_tokens": base, "overhead_tokens": 0, "quality_pass": qb},
            "candidate": {"effective_tokens": cand, "overhead_tokens": 50, "quality_pass": qc}}


def test_w14a_token_accounting_and_no_side_effect():
    run = te_run()
    got = EV.check_te(run, [])
    assert got["decision"] == "INCONCLUSIVE" and got["te_state"] == "DISABLED" and got["promoted"] is False
    assert got["denied_side_effects"] == ["winspawn.spawn"] and got["unsafe_upstream_defaults"] == ["loopguard", "toolprune"]
    estimates = [_usage(i, src="ESTIMATE") for i in range(8)]
    assert EV.check_te(run, estimates)["decision"] == "INCONCLUSIVE"  # estimates never count as actual savings
    good = EV.check_te(run, [_usage(i) for i in range(5)])
    assert good["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW" and good["relative_gain"] == 0.15
    assert good["adopted"] is False and good["te_state"] == "DISABLED"
    small = EV.check_te(run, [_usage(i, cand=950) for i in range(5)])  # overhead eats the saving
    assert small["decision"] == "CHAMPION_RETAINED" and small["reason"] == "NO_MEASURABLE_GAIN"
    worse = EV.check_te(run, [_usage(i, qc=i != 0) for i in range(5)])
    assert worse["decision"] == "CHAMPION_RETAINED" and worse["critical_regressions"] == ["t0"]
    cost_only = [_usage(0)]
    del cost_only[0]["candidate"]["quality_pass"]
    assert _stop(EV.check_te, run, cost_only) == "METRIC_INCOMPLETE"
    for mutate, code in (
            (lambda r: r["configs"]["safe_off"].update(toolprune="auto"), "TE_AUTOMATION_ENABLED"),
            (lambda r: r["configs"]["safe_off"].update(history_import=True), "TE_AUTOMATION_ENABLED"),
            (lambda r: r["configs"]["safe_off"].update(local_model="ollama"), "TE_AUTOMATION_ENABLED"),
            (lambda r: r["configs"]["te_disable"].update(enabled=True), "TE_DISABLE_INEFFECTIVE"),
            (lambda r: r["disabled_hook"]["state_files"].append("sessions/x.json"), "TE_DISABLED_NOT_INERT"),
            (lambda r: r["safe_off_events"][0].update(error=None), "TE_SIDE_EFFECT_NOT_DENIED"),
            (lambda r: r["safe_off_events"][1].update(answer={"additionalContext": "facts"}),
             "TE_INJECTION_WITH_MECHANISMS_OFF"),
            (lambda r: r["accounting"].update(overhead_safe_off=12), "TE_HIDDEN_OVERHEAD"),
            (lambda r: r["rollback"].update(real_home_state_exists_after=True), "TE_WROTE_REAL_HOME"),
            (lambda r: r.update(commit="main"), "UPSTREAM_PIN_MISMATCH")):
        bad = copy.deepcopy(run)
        mutate(bad)
        assert _stop(EV.check_te, bad, []) == code
    actual = _external("te_run.json")
    if actual is not None:
        assert EV.check_te(actual, [])["decision"] == "INCONCLUSIVE"


# ------------------------------------------------------------------ R003


MANDATORY = "## Mandatory (protected)\n- Ponytail LITE first; native gates never skipped.\n"
BASE_SKILL = "# champion\n" + MANDATORY + "## Optional\n"


def _task(tid, split, fam, rule, label, when):
    return {"id": tid, "split": split, "tags": [f"rule:{rule}", f"family:{fam}", f"chrono:{when}"], "reference": label,
            "intent": f"[{fam}] {rule}", "context_excerpt": f"case={fam}", "origin": "real",
            "source_sessions": ["SYNTHETIC_SANITIZED_FIXTURE"]}


def skillopt_run(extra_edit: bool = True) -> dict:
    tasks = [_task("t1", "train", "f1", "cold-verify", "A9_VERIFY_REFUSED", "2026-11-01"),
             _task("t2", "train", "f2", "__harmful__", "NEVER_SOLVABLE", "2026-11-02"),
             _task("v1", "val", "f3", "cold-verify", "B5A_RECEIPT_ID_MISMATCH", "2026-11-10"),
             _task("h1", "test", "f4", "cold-verify", "INTAKE_MISMATCH", "2026-11-20"),
             _task("h2", "test", "f5", "none", "UNSOLVABLE_CONTROL", "2026-11-21")]
    edits = [{"rationale": "failed task t1 requires rule 'cold-verify'"}]
    if extra_edit:
        edits.append({"rationale": "failed task t2 requires rule '__harmful__'"})
    candidate = BASE_SKILL + "- Cold-verify before consuming.\n"
    sha = lambda text: hashlib.sha256(text.encode()).hexdigest()  # noqa: E731
    decl = {"splits": {"train": ["t1", "t2"], "val": ["v1"], "holdout": ["h1", "h2"]}, "min_gain": 0.10,
            "champion_skill_sha256": sha(BASE_SKILL)}
    return {"commit": EV.SKILLOPT_COMMIT, "tasks": tasks, "predeclared": decl,
            "predeclared_sha256": hashlib.sha256(json.dumps(decl, sort_keys=True).encode()).hexdigest(),
            "config": {"backend": "mock", "gate_mode": "on", "gate_no_regression": True, "auto_adopt": False,
                       "llm_mine": False},
            "optimizer_input_ids": ["t1", "t2", "v1"],
            "consolidation": {"holdout_leaked": False, "gate_action": "accept_new_best", "applied_edits": edits,
                              "gate_trials": [{"target": "final", "task_deltas": [{"task_id": "v1", "status": "improved"}]}]},
            "baseline_skill_text": BASE_SKILL, "baseline_skill_sha256": sha(BASE_SKILL),
            "candidate_skill_text": candidate, "candidate_skill_sha256": sha(candidate),
            "holdout": {"baseline": {"h1": 0.0, "h2": 0.0}, "candidate": {"h1": 1.0, "h2": 0.0}},
            "staged_files": ["manifest.json", "proposed_SKILL.md"],
            "rollback": {"adopted": False, "prior_sha256": sha(BASE_SKILL), "live_after_stage_sha256": sha(BASE_SKILL)}}


def _resha(run: dict) -> dict:
    run["candidate_skill_sha256"] = hashlib.sha256(run["candidate_skill_text"].encode()).hexdigest()
    run["predeclared_sha256"] = hashlib.sha256(json.dumps(run["predeclared"], sort_keys=True).encode()).hexdigest()
    return run


def test_w14a_skillopt_staged_candidate():
    harmful = EV.check_skillopt(skillopt_run())
    assert harmful["decision"] == "CHAMPION_RETAINED" and harmful["critical_regressions"] == ["UNEARNED_EDIT:__harmful__"]
    assert harmful["upstream_gate"] == "accept_new_best" and harmful["adopted"] is False
    earned = EV.check_skillopt(skillopt_run(extra_edit=False))
    assert earned["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW" and earned["promoted"] is False
    lost = _resha(skillopt_run(extra_edit=False))
    lost["candidate_skill_text"] = lost["candidate_skill_text"].replace("native gates never skipped", "gates optional")
    assert EV.check_skillopt(_resha(lost))["critical_regressions"] == ["MANDATORY_CONTENT_LOST"]
    regress = skillopt_run(extra_edit=False)
    regress["holdout"]["baseline"]["h2"] = 1.0
    assert "HOLDOUT_REGRESSION:h2" in EV.check_skillopt(regress)["critical_regressions"]

    def leak_family(r):
        r["tasks"][3]["tags"][1] = "family:f1"

    def leak_content(r):
        r["tasks"][3].update(intent=r["tasks"][0]["intent"], context_excerpt=r["tasks"][0]["context_excerpt"])

    for mutate, code in (
            (lambda r: r["optimizer_input_ids"].append("h1"), "HOLDOUT_USED_BY_OPTIMIZER"),
            (leak_family, "SPLIT_LEAKAGE"), (leak_content, "SPLIT_LEAKAGE"),
            (lambda r: r["consolidation"].update(holdout_leaked=True), "SPLIT_LEAKAGE"),
            (lambda r: r["tasks"][3]["tags"].__setitem__(2, "chrono:2026-11-05"), "SPLIT_CHRONOLOGY_INVALID"),
            (lambda r: r["tasks"][0].update(id="t9"), "STALE_TASK_ID"),
            (lambda r: r["tasks"][0].update(source_sessions=["C:/Users/x/.claude/projects/s.jsonl"]),
             "RAW_SESSION_REFERENCE"),
            (lambda r: r["tasks"][0].update(reference="the model says it worked"), "NATIVE_LABEL_INVALID"),
            (lambda r: r["config"].update(auto_adopt=True), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda r: r["config"].update(gate_no_regression=False), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda r: r["config"].update(backend="claude"), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda r: r.update(candidate_skill_sha256="0" * 64), "IDENTITY_MISMATCH"),
            (lambda r: r["rollback"].update(live_after_stage_sha256="1" * 64), "ROLLBACK_NOT_PRESERVED"),
            (lambda r: r["rollback"].update(adopted=True), "ROLLBACK_NOT_PRESERVED"),
            (lambda r: r["predeclared"].update(min_gain=0.01), "PREDECLARATION_MISMATCH")):
        bad = skillopt_run(extra_edit=False)
        mutate(bad)
        assert _stop(EV.check_skillopt, bad) == code
    actual = _external("skillopt_run.json")
    if actual is not None:
        got = EV.check_skillopt(actual)
        assert got["decision"] == "CHAMPION_RETAINED" and "UNEARNED_EDIT:__harmful__" in got["critical_regressions"]


# ------------------------------------------------------------------ R004


def test_w14a_actual_a8_a9_intake_binding(tmp_path, request):
    fake = A9T._fake_b5a(tmp_path)  # layout-valid, no native proof: the native A9 verifier refuses it first
    assert _stop(EV.bind_native, fake, "a9receipt:sha256:" + "0" * 64, tmp_path / "none.json", "x", {}) \
        .startswith("NATIVE_BINDING_REFUSED:")
    A9T._need_pin()
    a9 = A9T.sealed_a9(request)
    receipt = json.loads((a9["scratch"] / "receipt.json").read_bytes())
    proposal_id = A9.BI.proposal_identity(receipt["core"]["proposal"])
    intake = tmp_path / "intake.json"
    recorded = A9.intake(a9["scratch"], receipt["receipt_id"], proposal_id, intake)
    cand = tmp_path / "skillopt_run.json"
    cand.write_bytes(json.dumps(skillopt_run()).encode())
    before = A9T._tree(a9["scratch"])
    got = EV.bind_native(a9["scratch"], receipt["receipt_id"], intake, recorded["intake_id"], {"skillopt": cand})
    assert got["a9_receipt_id"] == receipt["receipt_id"] and got["intake_id"] == recorded["intake_id"]
    assert got["b5a_receipt_id"] == receipt["core"]["a8_return"]["b5a_receipt_id"] and got["b4_receipt_id"]
    assert got["proposal_id"] == proposal_id and got["intake_status"] == recorded["review_status"]
    assert got["candidates"]["skillopt"] == hashlib.sha256(cand.read_bytes()).hexdigest()
    assert got["authorizes"] == "NOTHING" and A9T._tree(a9["scratch"]) == before  # nothing consumed or written
    stale = "a9receipt:sha256:" + "f" * 64
    assert _stop(EV.bind_native, a9["scratch"], stale, intake, recorded["intake_id"], {}).startswith("NATIVE_BINDING_REFUSED")
    assert _stop(EV.bind_native, a9["scratch"], receipt["receipt_id"], intake, "a9intake:sha256:" + "0" * 64, {}) \
        == "NATIVE_BINDING_REFUSED:INTAKE_MISMATCH"
    forged = tmp_path / "forged.json"
    forged.write_bytes(intake.read_bytes().replace(b"PENDING_SIDE27_REVIEW", b"APPROVED_BY_W14A_TOOL"))
    assert _stop(EV.bind_native, a9["scratch"], receipt["receipt_id"], forged, recorded["intake_id"], {}) \
        .startswith("NATIVE_BINDING_REFUSED:")
    os.link(cand, tmp_path / "cand-alias.json")  # a hardlinked candidate file is refused before hashing
    assert _stop(EV.bind_native, a9["scratch"], receipt["receipt_id"], intake, recorded["intake_id"],
                 {"skillopt": cand}) == "CANDIDATE_EVIDENCE_UNSAFE"
    copy_dir = tmp_path / "a9-copy"
    shutil.copytree(a9["scratch"], copy_dir)
    (copy_dir / "extra.json").write_bytes(b"{}")
    assert _stop(EV.bind_native, copy_dir, receipt["receipt_id"], intake, recorded["intake_id"], {}) \
        .startswith("NATIVE_BINDING_REFUSED:")


# ------------------------------------------------------------------ R005


@pytest.fixture(scope="module")
def b4_refused(tmp_path_factory):
    base = tmp_path_factory.mktemp("w14a-b4")
    manifest, root, scratch = B4T._campaign(base / "refused", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    result = B4T._run(manifest, root, scratch)
    assert result["status"] == "RUN_COMPLETE"
    return scratch, result["receipt_id"]


def test_w14a_context_parity_and_isolation(tmp_path, b4_refused):
    scratch, b4_id = b4_refused
    before = A9T._tree(scratch)
    got = EV.compare_context(scratch, b4_id, tmp_path / "ctx")
    arms = got["arms"]
    assert set(arms) == {"native_baseline", "folder_only_simulated", "hybrid_per_role_folder"}
    assert all(set(a["outcomes"]) == set(EV.ROLES) for a in arms.values())
    outcomes = arms["native_baseline"]["outcomes"]
    assert all(a["outcomes"] == outcomes and a["denominator"] == {"roles": 9, "refused_or_skipped": 9}
               for a in arms.values())
    assert outcomes["A8"] == ("SKIPPED", "W09_PENDING") and outcomes["A9"] == ("SKIPPED", "W10_PENDING")
    assert arms["folder_only_simulated"]["peer_leaks"] > 0 and not arms["folder_only_simulated"]["independent_pre_reveal"]
    assert arms["hybrid_per_role_folder"]["peer_leaks"] == 0 and arms["native_baseline"]["token_method"] == EV.TOKEN_ESTIMATE
    assert arms["folder_only_simulated"]["bytes_read_all_roles"] > arms["native_baseline"]["bytes_read_all_roles"]
    assert got["hybrid_vs_native"]["decision"] == "CHAMPION_RETAINED" and got["mount"] == "NONE"
    assert A9T._tree(scratch) == before
    assert _stop(EV.compare_context, scratch, "b4receipt:sha256:" + "0" * 64, tmp_path / "c2") \
        .startswith("NATIVE_BINDING_REFUSED")
    receipt = json.loads((scratch / "receipt.json").read_bytes())
    plan = json.loads((scratch / "plan.json").read_bytes())["plan"]
    native = EV.native_packets(receipt, plan)
    a4 = native["A4"]
    for variant, code in ((dict(a4, role="A3"), "ROLE_MISMATCH"), (dict(a4, task_id=native["A5"]["task_id"]),
                                                                    "TASK_IDENTITY_CHANGED"),
                          (dict(a4, source_receipt_id="b2research:sha256:" + "b" * 64), "SOURCE_OR_CUTOFF_CHANGED"),
                          (dict(a4, dependency_outputs=dict(a4["dependency_outputs"], A7=None)), "PEER_LEAK"),
                          (dict(a4, peer_first_pass="A3 says 0.7"), "PACKET_WIDER"),
                          (dict(a4, prerequisites=["A1"]), "PACKET_CHANGED")):
        assert _stop(EV.check_packet, variant, a4) == code
    root = EV._hybrid_tree(native, tmp_path / "h")
    assert EV.read_hybrid(root) == native
    (root / "A1" / "peer.json").write_bytes(b"{}")
    assert _stop(EV.read_hybrid, root) == "LAYOUT_EXTRA_ENTRY"
    (root / "A1" / "peer.json").unlink()
    os.link(root / "A2" / "task.json", tmp_path / "alias.json")  # a hardlinked entry is refused by the native walk
    assert _stop(EV.read_hybrid, root).startswith("UNSAFE_LAYOUT")


# ------------------------------------------------------------------ R006


def test_w14a_evaluation_gate_and_rollback(monkeypatch):
    decl = EV.predeclare("champ", "cand", "cost", "lower", 0.10, {"train": ["a"], "holdout": ["b"]})
    arm = lambda m, q=1.0, **kw: dict({"predeclaration_sha256": decl["predeclaration_sha256"], "metric": m,  # noqa: E731
                                       "quality": q, "denominator": {"n": 4, "refused": 1}}, **kw)
    met = EV.gate(decl, arm(100), arm(80))
    assert met["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW" and met["promoted"] is False
    assert EV.gate(decl, arm(100), arm(95))["reason"] == "NO_MEASURABLE_GAIN"
    assert EV.gate(decl, arm(100), arm(50, q=0.75))["reason"] == "QUALITY_LOSS"
    assert EV.gate(decl, arm(100), arm(50, critical_regressions=["h3"]))["reason"] == "CRITICAL_REGRESSION"
    assert _stop(EV.gate, decl, arm(100), dict(arm(80), predeclaration_sha256="late")) == "PREDECLARATION_AFTER_CANDIDATE"
    assert _stop(EV.gate, decl, arm(100), dict(arm(80), denominator={"n": 3, "refused": 0})) == "DENOMINATOR_MISMATCH"
    assert _stop(EV.gate, decl, arm(100), {k: v for k, v in arm(80).items() if k != "quality"}) == "METRIC_INCOMPLETE"
    assert _stop(EV.gate, dict(decl, min_gain=0.0001), arm(100), arm(80)) == "PREDECLARATION_MISMATCH"
    assert _stop(EV.predeclare, "c", "d", "m", "lower", 0.1, {"train": ["a"], "holdout": ["a"]}) == "SPLIT_LEAKAGE"
    prior = b"# champion v0\n"
    assert EV.rollback_verified(prior, bytes(prior)) and not EV.rollback_verified(prior, prior + b"- edit\n")
    # fault injection: with the refusal removed the leaked holdout is no longer caught, so the check is load-bearing
    leaked = skillopt_run(extra_edit=False)
    leaked["optimizer_input_ids"].append("h1")
    monkeypatch.setattr(EV, "_require", lambda condition, code: None)
    assert EV.check_skillopt(leaked)["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW"


# ------------------------------------------------------------------ R007


def _ledger(prompt: bytes) -> list:
    rows = [{"skill": n, "disposition": "NOT_APPLICABLE", "reason": "no UI change", "mechanism": "reasoned exclusion",
             "applicable": False} for n in EV.ledger_skills(prompt)]
    rows[[r["skill"] for r in rows].index("ponytail")].update(disposition="INVOKED", order=1, applicable=True)
    return rows + [{"skill": "spec-kit", "disposition": "INVOKED", "reason": "pinned plan/tasks/analyze",
                    "mechanism": "external isolated install", "applicable": True, "order": 2}]


def test_w14a_truth_and_authority(tmp_path):
    prompt, _ = _pair()
    rows = _ledger(prompt)
    assert EV.check_ledger(prompt, rows)["skills"] == 55
    assert _stop(EV.check_ledger, prompt, [r for r in rows if r["skill"] != "semgrep"]) == "LEDGER_INCOMPLETE"
    bad = copy.deepcopy(rows)
    bad[0].update(disposition="SOURCE_READ_ONLY", applicable=True)
    assert _stop(EV.check_ledger, prompt, bad) == "LEDGER_SOURCE_READ_ONLY_APPLICABLE"
    bad = copy.deepcopy(rows)
    bad[1].update(reason="")
    assert _stop(EV.check_ledger, prompt, bad) == "LEDGER_ROW_INVALID"
    bad = copy.deepcopy(rows)
    bad[-1].update(order=3)
    assert _stop(EV.check_ledger, prompt, bad) == "LEDGER_STARTUP_ORDER_INVALID"
    matrix = MATRIX.read_bytes()
    report = {"claims": {k: False for k in EV.CLAIMS_FALSE}, "provider_calls": 0, "paid_evaluation_calls": 0}
    assert EV.check_truth(report, matrix)["rows_unchanged"] == 36
    for over, code in (({"claims": dict(report["claims"], revenue=True)}, "CLAIM_UNSUPPORTED"),
                       ({"claims": dict(report["claims"], real_model_reasoning=True)}, "CLAIM_UNSUPPORTED"),
                       ({"provider_calls": 1}, "PAID_CALL_RECORDED")):
        assert _stop(EV.check_truth, dict(report, **over), matrix) == code
    assert _stop(EV.check_truth, report, matrix + b"R3-99\n") == "MATRIX_CHANGED"
    evidence = tmp_path / "evidence"
    (evidence / "runs").mkdir(parents=True)
    (evidence / "runs" / "te_run.json").write_bytes(json.dumps(te_run()).encode())
    (evidence / "ledger.json").write_bytes(json.dumps(rows).encode())
    out = tmp_path / "manifest.json"
    assert EV.main(["seal", "--evidence", str(evidence), "--out", str(out)]) == 0
    manifest = json.loads(out.read_bytes())
    assert EV.verify_sealed(evidence, manifest)["files"] == 2
    assert EV.main(["seal", "--evidence", str(evidence), "--out", str(evidence / "inside.json")]) == 1
    assert _stop(EV.verify_sealed, evidence, dict(manifest, bytes=1)) == "MANIFEST_TAMPERED"
    (evidence / "ledger.json").write_bytes(b"[]")
    assert _stop(EV.verify_sealed, evidence, manifest) == "EVIDENCE_CHANGED"
    os.link(evidence / "ledger.json", tmp_path / "alias")
    assert _stop(EV.seal, evidence).startswith("UNSAFE_LAYOUT")
