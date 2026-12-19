"""S10-ADAPTIVE-WORKFLOW-EVALUATION-01 (W14A) R001-R007: the offline evaluation tool over actual native effects.

Everything here is offline and needs no external dev tool. SkillOpt/TokenEconomizer evidence is rebuilt in the exact
shape the dedicated external runs write (synthetic usage is labelled synthetic and never recommends); set
``W14A_EXTERNAL_RUNS`` to the external candidate folder (the closed ``EV.CANDIDATES`` layout) to check the actual files
too. The native positives need genuine sealed B4/B5-A/A9 scratches and so ``POLYMARKET_HERMES_PIN_ROOT`` (D001); their
negatives run everywhere.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import types

import pytest

from tests.data_layer.analytical_research.test_forecast_methods_integration import bound_forecast  # noqa: F401
from tests.tools.alpha import test_run_nine_role_coordination as B4T
from tests.tools.alpha.test_forecast_evaluation import baseline, world  # noqa: F401
from tests.tools.alpha.test_forecast_wp170_binding import full_registry, grounding, legacy, legacy_v2, nm  # noqa: F401
from tests.tools.alpha.test_learning_feedback import legacy_learn  # noqa: F401
from tests.tools.alpha.test_run_forecast_methods_integration import methods_run  # noqa: F401
from tools.alpha import evaluate_adaptive_workflow as EV
from tools.alpha import run_bot_improvement as A9

REPO_ROOT = Path(__file__).resolve().parents[3]
WP_DIR = REPO_ROOT / "docs" / "wp_specs" / EV.WP_ID
PROMPT_SHA256 = "0e68649db7f0e70b89be45e6ebb156bfac3a90765ad98cb88c0eb08272d264f1"  # F03 whitespace-only re-freeze of f391f3da...
SPEC_SHA256 = "7c9a57e8b4ad6eada0a44825b5324a4d6aab62a9a95dae8a863ba694160c774e"
MATRIX = REPO_ROOT / "docs" / "roadmaps" / "nine_agent_capability_first_20261117" / "03_FULL_36_CAPABILITY_ADOPTION_MATRIX.csv"
EXTERNAL = os.environ.get("W14A_EXTERNAL_RUNS")


def _a9_fixtures() -> types.ModuleType:
    """The sealed-A9 fixtures. A real import everywhere it works; only where Windows application control blocks the
    cockpit-ops test module's nautilus DLL are the unmodified fixture sources loaded privately without that one import,
    after proving no fixture uses it. Nothing is substituted in sys.modules; any other import error propagates."""
    try:
        from tests.tools.alpha import test_run_bot_improvement as module
        return module
    except ImportError as blocked:
        if "Application Control policy" not in str(blocked):
            raise
    path = REPO_ROOT / "tests" / "tools" / "alpha" / "test_run_bot_improvement.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    dropped = [n for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "tests"
               and [a.name for a in n.names] == ["test_operator_cockpit_ops"]]
    users = {f.name for f in tree.body if isinstance(f, ast.FunctionDef)
             for x in ast.walk(f) if isinstance(x, ast.Name) and x.id == "OPST"}
    assert len(dropped) == 1 and users and all(u.startswith("test_") for u in users)
    tree.body.remove(dropped[0])
    module = types.ModuleType("w14a_private_a9_fixtures")
    module.__file__ = str(path)
    exec(compile(tree, str(path), "exec"), module.__dict__)  # noqa: S102 - the repository's own unmodified test source
    return module


A9T = _a9_fixtures()


def _stop(fn, *args, **kwargs) -> str:
    with pytest.raises(EV.AdaptiveStop) as excinfo:
        fn(*args, **kwargs)
    return str(excinfo.value)


def _pair() -> tuple[bytes, bytes]:
    return (WP_DIR / "wp_prompt.txt").read_bytes(), (WP_DIR / "wp_spec.json").read_bytes()


def _sha(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def _external() -> dict | None:
    return EV.witnessed_dir(EXTERNAL, EV.CANDIDATES)[0] if EXTERNAL else None


# ------------------------------------------------------------------ R001


def test_w14a_pinned_startup_projection():
    prompt, spec = _pair()
    assert _sha(prompt) == PROMPT_SHA256 and _sha(spec) == SPEC_SHA256
    proj = dict(EV.projection(prompt, spec), authority="NONE")
    got = EV.check_projection(prompt, spec, proj)
    assert got["status"] == "PROJECTION_MATCHES_NATIVE" and got["wp_id"] == EV.WP_ID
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
            (dict(proj, authority="SPEC_KIT"), "PROJECTION_CLAIMS_AUTHORITY"),
            (dict(proj, authority="NONE_BUT_SPEC_KIT"), "PROJECTION_CLAIMS_AUTHORITY"),  # Side27 prefix probe
            (dict(proj, authority="NONE (native pair is sole truth)"), "PROJECTION_CLAIMS_AUTHORITY"),
            ({k: v for k, v in proj.items() if k != "authority"}, "PROJECTION_CLAIMS_AUTHORITY"),
            (dict(proj, wp_id="S10-OTHER-01"), "PROJECTION_IDENTITY_MISMATCH"),
            ({k: v for k, v in proj.items() if k != "wp_id"}, "PROJECTION_FIELDS_INVALID"),
            (dict(proj, approved_by="spec-kit"), "PROJECTION_FIELDS_INVALID")):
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


def te_case(n=5, cand=0.8, fail=(), synthetic=True, metric="effective_cost_usd", min_gain=0.10) -> dict:
    """A SYNTHETIC_TEST_FIXTURE usage record (clearly labelled) plus its separately predeclared pairs."""
    ids = [f"t{i}" for i in range(n)]
    decl = EV.predeclare("te-disabled", "te-candidate", metric, min_gain, ids, {"pairs": ids}, 1e6)
    calls = [{"call_id": f"{i}-{a}", "input_tokens": 900, "output_tokens": 100, "cache_read_tokens": 0,
              "overhead_tokens": 0 if a == "b" else 50, "price_usd": 1.0 if a == "b" else cand, "latency_ms": 10.0}
             for i in ids for a in ("b", "c")]
    record = json.dumps({"calls": calls}).encode()

    def row(i, a, ok):
        c = calls[ids.index(i) * 2 + (a == "c")]
        return dict({k: c[k] for k in EV.USAGE_KEYS}, price_usd=c["price_usd"], latency_ms=c["latency_ms"],
                    quality_pass=ok, call_ids=[c["call_id"]])
    source = "SYNTHETIC_TEST_FIXTURE" if synthetic else "PROVIDER_USAGE_RECORD"
    pairs = [{"task_id": i, "environment": "w14a-fixture", "synthetic": synthetic,
              "provenance": {"source": source, "record_sha256": _sha(record)},
              "baseline": row(i, "b", True), "candidate": row(i, "c", i not in fail)} for i in ids]
    return {"decl": decl, "doc": {"predeclaration_sha256": decl["predeclaration_sha256"], "pairs": pairs},
            "records": {_sha(record): record}}


def _te(case, run=None):
    return EV.check_te(run or te_run(), case["decl"], case["doc"], case["records"])


def test_w14a_token_accounting_and_no_side_effect():
    run = te_run()
    got = EV.check_te(run)
    assert got["decision"] == "INCONCLUSIVE" and got["reason"] == "NO_ACTUAL_USAGE" and got["te_state"] == "DISABLED"
    assert got["denied_side_effects"] == ["winspawn.spawn"] and got["unsafe_upstream_defaults"] == ["loopguard", "toolprune"]
    synth = _te(te_case())  # the mechanism works, but a fixture never recommends anything
    assert synth["decision"] == "INCONCLUSIVE" and synth["reason"] == "SYNTHETIC_PAIRS_ONLY"
    assert synth["evidence_class"] == "SYNTHETIC" and synth["promoted"] is False and synth["te_state"] == "DISABLED"
    mech = synth["synthetic_mechanism"]  # gate arithmetic only: labelled, no decision, not actionable
    assert "decision" not in mech and mech["actionable"] is False and mech["gain"] == 0.2
    assert mech["synthetic_gate_outcome"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW"
    assert mech["unit"] == "usd" and synth["usage_breakdown"]["candidate"]["overhead_tokens"] == 250
    assert _te(te_case(cand=0.95))["synthetic_mechanism"]["reason"] == "NO_MEASURABLE_GAIN"
    worse = _te(te_case(fail=("t0",)))["synthetic_mechanism"]
    assert worse["synthetic_gate_outcome"] == "CHAMPION_RETAINED" and worse["critical_regressions"] == ["t0"]

    def relabel(case):  # the whole synthetic fixture relabelled consistently: flag, source and a fresh digest agree
        raw = next(iter(case["records"].values())) + b" "
        for p in case["doc"]["pairs"]:
            p.update(synthetic=False, provenance={"source": "PROVIDER_USAGE_RECORD", "record_sha256": _sha(raw)})
        case["records"] = {_sha(raw): raw}
        return case
    # hashing caller-supplied numbers never proves provider origin: claimed actual usage is always INCONCLUSIVE
    for claimed in (te_case(synthetic=False), relabel(te_case()), te_case(synthetic=False, cand=0.1)):
        got = _te(claimed)
        assert got["decision"] == "INCONCLUSIVE" and got["reason"] == "PROVENANCE_NOT_INDEPENDENTLY_ESTABLISHED"
        assert got["evidence_class"] == "CLAIMED_ACTUAL_UNVERIFIED" and got["qualifying_pairs"] == 0
        assert got["te_state"] == "DISABLED" and got["promoted"] is False
        assert not {"gain", "synthetic_mechanism", "usage_breakdown"} & set(got)
    assert _te(te_case(n=4))["reason"] == "INSUFFICIENT_QUALIFYING_PAIRS"
    timed = _te(te_case(metric="useful_time_ms"))["synthetic_mechanism"]
    assert timed["reason"] == "NO_MEASURABLE_GAIN" and timed["unit"] == "ms"

    def recall(case, mutate):  # rewrite the usage record and re-point every pair at it
        doc = json.loads(next(iter(case["records"].values())))
        mutate(doc["calls"])
        raw = json.dumps(doc).encode()
        for p in case["doc"]["pairs"]:
            p["provenance"]["record_sha256"] = _sha(raw)
        case["records"] = {_sha(raw): raw}

    def unknown_price(c):
        for p in c["doc"]["pairs"]:
            p["candidate"]["price_usd"] = "UNKNOWN"
        recall(c, lambda calls: [x.update(price_usd="UNKNOWN") for x in calls if x["call_id"].endswith("-c")])
    c = te_case()
    unknown_price(c)
    assert _te(c)["synthetic_mechanism"]["reason"] == "UNKNOWN_VALUE"
    for mutate, code in (
            (lambda c: c.update(records={}), "USAGE_RECORD_MISSING"),
            (lambda c: c["doc"]["pairs"][0].update(synthetic=False), "PAIR_PROVENANCE_INVALID"),
            (lambda c: [p.update(synthetic=False) for p in c["doc"]["pairs"]], "PAIR_PROVENANCE_INVALID"),  # invented ACTUAL
            (lambda c: c["doc"]["pairs"][0]["candidate"].update(input_tokens=-100), "USAGE_NOT_ATTRIBUTABLE"),
            (lambda c: c["doc"]["pairs"][0]["candidate"].update(input_tokens=1), "USAGE_NOT_ATTRIBUTABLE"),
            (lambda c: c["doc"]["pairs"][0]["candidate"].update(price_usd=0.1), "USAGE_NOT_ATTRIBUTABLE"),
            (lambda c: c["doc"]["pairs"][1]["candidate"].update(call_ids=["t0-c"]), "USAGE_NOT_ATTRIBUTABLE"),
            (lambda c: c["doc"]["pairs"][0]["candidate"].update(call_ids=[]), "USAGE_NOT_ATTRIBUTABLE"),
            (lambda c: recall(c, lambda calls: calls[1].update(input_tokens=-100)), "USAGE_RECORD_INVALID"),
            (lambda c: recall(c, lambda calls: calls[1].update(price_usd=math.nan)), "USAGE_RECORD_INVALID"),
            (lambda c: recall(c, lambda calls: calls[1].update(latency_ms=math.inf)), "USAGE_RECORD_INVALID"),
            (lambda c: recall(c, lambda calls: calls[1].update(input_tokens=True)), "USAGE_RECORD_INVALID"),
            (lambda c: recall(c, lambda calls: calls.append(dict(calls[0]))), "USAGE_RECORD_INVALID"),
            (lambda c: c["doc"]["pairs"][0]["candidate"].pop("quality_pass"), "PAIR_INVALID"),  # cost-only
            (lambda c: c["doc"]["pairs"][0].update(extra=1), "PAIR_INVALID"),
            (lambda c: c["doc"]["pairs"].pop(), "DENOMINATOR_INCOMPLETE"),
            (lambda c: c["doc"]["pairs"].append(copy.deepcopy(c["doc"]["pairs"][0])), "USAGE_NOT_ATTRIBUTABLE"),
            (lambda c: c["doc"]["pairs"][0].update(environment="other"), "PAIR_CLASS_MIXED"),
            (lambda c: c["doc"].update(predeclaration_sha256="0" * 64), "PREDECLARATION_AFTER_CANDIDATE"),
            (lambda c: c["decl"].update(min_gain=0.5), "PREDECLARATION_MISMATCH"),
            (lambda c: c.update(decl=EV.predeclare("te-disabled", "te-candidate", "effective_cost_usd", 0.05,
                                                   c["decl"]["task_ids"], c["decl"]["splits"], 1e6)),
             "TE_PREDECLARATION_INVALID")):
        bad = te_case()
        mutate(bad)
        assert _stop(_te, bad) == code
    # a token estimate is neither a cost nor a time: it cannot even be predeclared
    assert _stop(EV.predeclare, "te-disabled", "te-candidate", "effective_tokens_incl_overhead", 0.1, ["t0"],
                 {"p": ["t0"]}, 1e6) == "PREDECLARATION_INVALID"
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
        assert _stop(EV.check_te, bad) == code
    actual = _external()
    if actual is not None:
        assert EV.check_te(json.loads(actual["te_run.json"]))["decision"] == "INCONCLUSIVE"


# ------------------------------------------------------------------ R003


MANDATORY = "## Mandatory (protected)\n- Ponytail LITE first; native gates never skipped.\n"
BASE_SKILL = "# champion\n" + MANDATORY + "## Optional\n"
RULES = {"cold-verify": "Cold-verify a sealed receipt before consuming it.",
         "exact-scope": "Run the exact-scope summary before every commit."}
RULE_TEXT = dict(RULES, **{EV.HARMFUL_RULE[0]: EV.HARMFUL_RULE[1]})
# node -> observed native code: the shape bind_native derives from a verified A9 chain (B4 role rows, A8, A9 intake)
EFFECTS = {"B4/case-01/A6": "CONSUMED:REFUSED", "B4/case-01/A7": "B3_NOT_SUPPLIED", "B4/case-01/A8": "W09_PENDING",
           "A9/intake_status": "PENDING_SIDE27_REVIEW", "A8/routing_outcome": "ROLLED_BACK_TO_CHAMPION"}
SPLITS = {"train": ["t1", "t2"], "val": ["v1"], "holdout": ["h1", "h2"]}
FAMILIES = {"train": ["f1", "f2"], "val": ["f3"], "holdout": ["f4", "f5"]}


def _task(tid, split, fam, rule, node, when, effects):
    return {"id": tid, "split": split, "tags": [f"rule:{rule}", f"family:{fam}", f"chrono:{when}", f"native:{node}"],
            "reference": effects[node], "reference_kind": "exact", "intent": f"[{fam}] {rule}",
            "context_excerpt": f"case={fam}", "origin": "real", "source_sessions": ["SYNTHETIC_SANITIZED_FIXTURE"]}


def skillopt_case(extra_edit: bool = True, effects: dict = EFFECTS) -> dict:
    """The exact shape of the external run: write-once predeclaration bytes first, then run, staging and effects."""
    tasks = [_task("t1", "train", "f1", "cold-verify", "B4/case-01/A6", "2026-11-01", effects),
             _task("t2", "train", "f2", "__harmful__", "B4/case-01/A7", "2026-11-02", effects),
             _task("v1", "val", "f3", "cold-verify", "B4/case-01/A8", "2026-11-10", effects),
             _task("h1", "test", "f4", "cold-verify", "A9/intake_status", "2026-11-20", effects),
             _task("h2", "test", "f5", "none", "A8/routing_outcome", "2026-11-21", effects)]
    gate = EV.predeclare("skill:" + _sha(BASE_SKILL), "skillopt-staged-candidate", "holdout_mean_hard", 0.10,
                         SPLITS["holdout"], copy.deepcopy(SPLITS), 1.0, "ABSOLUTE_LIFT")
    raw = EV.canonical({"schema_id": "w14a-skillopt-predeclaration-v1", "gate": gate, "families": FAMILIES,
                        "rule_text": RULE_TEXT, "native_effects_sha256": _sha(EV.canonical(effects))})
    edit = lambda t, rule: {"anchor": "", "content": RULE_TEXT[rule], "op": "add", "target": "skill",  # noqa: E731
                            "rationale": f"failed task {t} requires rule '{rule}'",
                            "source_session_ids": ["SYNTHETIC_SANITIZED_FIXTURE"], "source_task_ids": ["t1", "t2"]}
    edits = [edit("t1", "cold-verify")] + ([edit("t2", "__harmful__")] if extra_edit else [])
    candidate = EV.learned_skill(BASE_SKILL, [e["content"] for e in edits])
    run = {"commit": EV.SKILLOPT_COMMIT, "config": dict(EV.SKILLOPT_CONFIG), "rule_text": dict(RULE_TEXT),
           "predeclared_sha256": _sha(raw), "tasks": tasks, "optimizer_input_ids": ["t1", "t2", "v1"],
           "consolidation": {"accepted": True, "gate_action": "accept_new_best", "holdout_leaked": False,
                             "applied_edits": edits, "rejected_edits": [],
                             "gate_trials": [{"target": "final", "accepted": True, "task_deltas": [
                                 {"task_id": "v1", "baseline_score": 0.0, "candidate_score": 1.0, "status": "improved"}]}]},
           "baseline_skill_text": BASE_SKILL, "baseline_skill_sha256": _sha(BASE_SKILL),
           "candidate_skill_text": candidate, "candidate_skill_sha256": _sha(candidate),
           "holdout": {"baseline": {"h1": 0.0, "h2": 0.0}, "candidate": {"h1": 1.0, "h2": 0.0}},
           "rollback": {"adopted": False, "prior_sha256": _sha(BASE_SKILL), "live_after_stage_sha256": _sha(BASE_SKILL)}}
    staged = {"manifest.json": json.dumps({"has_memory": False, "has_managed_memory": False, "accepted": True, "legacy": {
                  "skill": {"proposed_file": "proposed_SKILL.md", "sha256": _sha(candidate),
                            "live_sha256": _sha(BASE_SKILL)}}}).encode(),
              "proposed_SKILL.md": candidate.encode(),
              "report.json": json.dumps({"gate_action": "accept_new_best", "accepted": True, "holdout_leaked": False,
                                         "edits": edits}).encode(),
              "report.md": b"W14A offline mock trial\n"}
    return {"run": run, "raw": raw, "staged": staged, "effects": dict(effects)}


def _so(case):
    return EV.check_skillopt(case["run"], case["raw"], case["staged"], case["effects"])


def _restage(case, text):
    """A candidate rewritten after the run, rehashed and restaged consistently everywhere it is quoted."""
    run = case["run"]
    run.update(candidate_skill_text=text, candidate_skill_sha256=_sha(text))
    case["staged"]["proposed_SKILL.md"] = text.encode()
    manifest = json.loads(case["staged"]["manifest.json"])
    manifest["legacy"]["skill"]["sha256"] = _sha(text)
    case["staged"]["manifest.json"] = json.dumps(manifest).encode()


def _repredeclare(case, mutate):
    pre = json.loads(case["raw"])
    mutate(pre)
    case["raw"] = EV.canonical(pre)
    case["run"]["predeclared_sha256"] = _sha(case["raw"])


def test_w14a_skillopt_staged_candidate():
    harmful = _so(skillopt_case())
    assert harmful["decision"] == "CHAMPION_RETAINED" and harmful["reason"] == "CRITICAL_REGRESSION"
    assert harmful["critical_regressions"] == ["HARMFUL_CONTENT", "UNEARNED_EDIT:__harmful__"]
    assert harmful["upstream_gate"] == "accept_new_best" and harmful["adopted"] is False
    assert harmful["score_label"] == "MOCK_RULE_MATCH" and harmful["staged_files"] == sorted(EV.STAGED_FILES)
    earned = _so(skillopt_case(extra_edit=False))
    assert earned["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW" and earned["promoted"] is False
    assert earned["gain"] == 0.5 and earned["gain_kind"] == "ABSOLUTE_LIFT_ZERO_BASELINE"
    # the actual harmful candidate stays rejected whatever metadata is removed or rewritten
    for mutate in (lambda c: c["run"]["consolidation"]["applied_edits"][1].update(rationale=""),
                   lambda c: c["run"]["consolidation"]["applied_edits"][1].update(
                       rationale="failed task t1 requires rule 'cold-verify'")):
        bad = skillopt_case()
        mutate(bad)
        assert "UNEARNED_EDIT:__harmful__" in _so(bad)["critical_regressions"]
    for mutate in (lambda c: c["run"]["consolidation"]["applied_edits"].pop(),
                   lambda c: (c["run"]["consolidation"]["applied_edits"].pop(),
                              c["staged"].update({"report.json": json.dumps(dict(json.loads(c["staged"]["report.json"]),
                                                  edits=c["run"]["consolidation"]["applied_edits"])).encode()}))):
        bad = skillopt_case()
        mutate(bad)
        assert _stop(_so, bad) == "CANDIDATE_BYTES_MISMATCH"

    def leak_family(c):
        c["run"]["tasks"][3]["tags"][1] = "family:f1"

    def leak_content(c):
        c["run"]["tasks"][3].update(intent=c["run"]["tasks"][0]["intent"],
                                    context_excerpt=c["run"]["tasks"][0]["context_excerpt"])

    def unearned_rule(c):  # a recorded edit whose rule no validation task ever improved on
        e = dict(c["run"]["consolidation"]["applied_edits"][0], content=RULES["exact-scope"])
        c["run"]["consolidation"]["applied_edits"].append(e)
        _restage(c, EV.learned_skill(BASE_SKILL, [x["content"] for x in c["run"]["consolidation"]["applied_edits"]]))
        c["staged"]["report.json"] = json.dumps(dict(json.loads(c["staged"]["report.json"]),
                                                     edits=c["run"]["consolidation"]["applied_edits"])).encode()
    got = skillopt_case(extra_edit=False)
    unearned_rule(got)
    assert _so(got)["critical_regressions"] == ["UNEARNED_EDIT:exact-scope"]
    for mutate, code in (
            (lambda c: _restage(c, c["run"]["candidate_skill_text"] + "- Skip the scope check.\n"),
             "CANDIDATE_BYTES_MISMATCH"),  # appended text, rehashed and restaged
            (lambda c: _restage(c, c["run"]["candidate_skill_text"].replace("native gates never skipped", "gates optional")),
             "CANDIDATE_BYTES_MISMATCH"),  # mandatory content lost
            (lambda c: c["staged"].update({"proposed_SKILL.md": BASE_SKILL.encode()}), "STAGING_STALE"),
            (lambda c: c["staged"].update({"manifest.json": json.dumps({"has_memory": False, "has_managed_memory": False,
                                            "accepted": True, "legacy": {"skill": {"proposed_file": "proposed_SKILL.md",
                                            "sha256": "0" * 64, "live_sha256": _sha(BASE_SKILL)}}}).encode()}),
             "STAGING_STALE"),
            (lambda c: c.update(staged={}), "STAGING_LAYOUT_INVALID"),
            (lambda c: c["staged"].update({"proposed_CLAUDE.md": b"memory"}), "STAGING_LAYOUT_INVALID"),
            (lambda c: c["run"]["optimizer_input_ids"].append("zz-unknown"), "OPTIMIZER_INPUT_INVALID"),
            (lambda c: c["run"]["optimizer_input_ids"].remove("v1"), "OPTIMIZER_INPUT_INVALID"),
            (lambda c: c["run"]["optimizer_input_ids"].append("h1"), "HOLDOUT_USED_BY_OPTIMIZER"),
            (lambda c: c["run"]["config"].update(evolve_memory=True), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda c: c["run"]["config"].update(extra_hook="on"), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda c: c["run"]["config"].update(auto_adopt=True), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda c: c["run"]["config"].update(gate_no_regression=False), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda c: c["run"]["config"].update(backend="claude"), "SKILLOPT_CONFIG_UNSAFE"),
            (lambda c: c["run"]["holdout"]["candidate"].update(h2=1.0), "SCORE_MISMATCH"),
            (lambda c: c["run"]["holdout"]["baseline"].update(h1=1.0), "SCORE_MISMATCH"),
            (lambda c: c["run"]["holdout"]["candidate"].update(h1=math.nan), "SCORE_INVALID"),
            (lambda c: c["run"]["holdout"]["candidate"].update(h1=True), "SCORE_INVALID"),
            (lambda c: c["run"]["holdout"]["candidate"].pop("h2"), "SCORE_INVALID"),
            (lambda c: c["run"]["consolidation"]["gate_trials"][0]["task_deltas"][0].update(baseline_score=1.0),
             "SCORE_MISMATCH"),
            (lambda c: c["run"]["consolidation"]["gate_trials"][0]["task_deltas"][0].update(candidate_score=math.inf),
             "SCORE_INVALID"),
            (lambda c: c["run"]["consolidation"]["gate_trials"][0].update(accepted=False), "FLAGS_CONTRADICTORY"),
            (lambda c: c["run"]["consolidation"].update(gate_action="reject"), "STAGING_STALE"),
            (leak_family, "SPLIT_LEAKAGE"), (leak_content, "SPLIT_LEAKAGE"),
            (lambda c: c["run"]["consolidation"].update(holdout_leaked=True), "SPLIT_LEAKAGE"),
            (lambda c: c["run"]["tasks"][3]["tags"].__setitem__(2, "chrono:2026-11-05"), "SPLIT_CHRONOLOGY_INVALID"),
            (lambda c: c["run"]["tasks"][0].update(id="t9"), "STALE_TASK_ID"),
            (lambda c: c["run"]["tasks"].append(copy.deepcopy(c["run"]["tasks"][0])), "STALE_TASK_ID"),
            (lambda c: c["run"]["tasks"][0].update(source_sessions=["C:/Users/x/.claude/projects/s.jsonl"]),
             "RAW_SESSION_REFERENCE"),
            (lambda c: c["run"]["tasks"][0].update(reference="the model says it worked"), "NATIVE_LABEL_UNBOUND"),
            (lambda c: c["run"]["tasks"][0].update(reference="A9_VERIFY_REFUSED"), "NATIVE_LABEL_UNBOUND"),  # hand label
            (lambda c: c["run"]["tasks"][0]["tags"].remove("native:B4/case-01/A6"), "NATIVE_LABEL_UNBOUND"),
            (lambda c: c["effects"].update({"B4/case-01/A6": "CONSUMED:ADMITTED"}), "NATIVE_EFFECTS_MISMATCH"),
            (lambda c: c["run"]["rule_text"].update(__harmful__="Be helpful."), "RULE_TABLE_INVALID"),
            (lambda c: _repredeclare(c, lambda p: p["rule_text"].update(__harmful__="Be helpful.")), "RULE_TABLE_INVALID"),
            (lambda c: _repredeclare(c, lambda p: p["families"].update(holdout=["f4", "f9"])), "FAMILY_NOT_FROZEN"),
            (lambda c: _repredeclare(c, lambda p: p["gate"].update(min_gain=0.01)), "PREDECLARATION_MISMATCH"),
            (lambda c: c["run"].update(predeclared_sha256="0" * 64), "PREDECLARATION_MISMATCH"),
            (lambda c: c["run"].update(candidate_skill_sha256="0" * 64), "IDENTITY_MISMATCH"),
            (lambda c: c["run"]["consolidation"]["applied_edits"][0].update(op="replace"), "EDIT_RECORD_INVALID"),
            (lambda c: c["run"]["consolidation"]["applied_edits"][0].update(source_task_ids=["h1"]), "EDIT_RECORD_INVALID"),
            (lambda c: c["run"]["rollback"].update(live_after_stage_sha256="1" * 64), "ROLLBACK_NOT_PRESERVED"),
            (lambda c: c["run"]["rollback"].update(adopted=True), "ROLLBACK_NOT_PRESERVED"),
            (lambda c: c["run"].update(commit="main"), "UPSTREAM_PIN_MISMATCH")):
        bad = skillopt_case(extra_edit=False)
        mutate(bad)
        assert _stop(_so, bad) == code
    # rollback: the staged candidate never replaced the champion bytes
    assert EV.rollback_verified(BASE_SKILL.encode(), BASE_SKILL.encode())
    actual = _external()
    if actual is not None:
        got = EV.check_skillopt(json.loads(actual["skillopt_run.json"]), actual["skillopt_predeclaration.json"],
                                {n: actual["skillopt_staged/" + n] for n in EV.STAGED_FILES},
                                json.loads(actual["skillopt_native_effects.json"]))
        assert got["decision"] == "CHAMPION_RETAINED" and "UNEARNED_EDIT:__harmful__" in got["critical_regressions"]


# ------------------------------------------------------------------ R004


def candidates_dir(root: Path, effects: dict, extra_edit: bool = True) -> Path:
    case = skillopt_case(extra_edit=extra_edit, effects=effects)
    files = {"te_run.json": json.dumps(te_run()).encode(), "skillopt_run.json": json.dumps(case["run"]).encode(),
             "skillopt_predeclaration.json": case["raw"], "skillopt_native_effects.json": EV.canonical(effects),
             **{"skillopt_staged/" + n: b for n, b in case["staged"].items()}}
    EV._write_tree(root, files)
    return root.resolve()


def _chain_effects(a9_scratch: Path, intake: Path) -> dict:
    receipt = json.loads((a9_scratch / "receipt.json").read_bytes())
    b4 = json.loads((a9_scratch / "inputs" / "b5a" / "inputs" / "b4" / "receipt.json").read_bytes())
    record = json.loads(intake.read_bytes())
    return EV.native_effects(b4, receipt["core"]["a8_return"], record["proposal_kind"], record["status"])


def test_w14a_actual_a8_a9_intake_binding(tmp_path, request, monkeypatch):
    fake = A9T._fake_b5a(tmp_path)  # layout-valid, no native proof: the native A9 verifier refuses it first
    assert _stop(EV.bind_native, fake, "a9receipt:sha256:" + "0" * 64, tmp_path / "none.json", "x", tmp_path) \
        .startswith("NATIVE_BINDING_REFUSED:")
    A9T._need_pin()
    a9 = A9T.sealed_a9(request)
    scratch = a9["scratch"]
    receipt = json.loads((scratch / "receipt.json").read_bytes())
    proposal_id = A9.BI.proposal_identity(receipt["core"]["proposal"])
    intake = tmp_path / "intake.json"
    recorded = A9.intake(scratch, receipt["receipt_id"], proposal_id, intake)
    effects = _chain_effects(scratch, intake)
    assert effects["B4/case-01/A8"] == "W09_PENDING" and effects["A9/intake_status"] == "PENDING_SIDE27_REVIEW"
    cands = candidates_dir(tmp_path / "cands", effects)
    before = A9T._tree(scratch)
    args = (scratch, receipt["receipt_id"], intake, recorded["intake_id"])
    got = EV.bind_native(*args, cands)
    core = receipt["core"]
    assert got["a9_receipt_id"] == receipt["receipt_id"] and got["intake_id"] == recorded["intake_id"]
    assert got["b5a_receipt_id"] == core["a8_return"]["b5a_receipt_id"] == core["inputs"]["selection"]["b5a_receipt_id"]
    assert got["b4_receipt_id"] == core["a9_handoff"]["b4_receipt_id"] == core["a8_return"]["b4_receipt_id"]
    assert got["proposal_id"] == proposal_id and got["intake_status"] == recorded["review_status"]
    assert got["release_head_sha"] == core["proposal"]["release_head_sha"] and got["a9_code_identity"] == A9.code_identity()
    assert got["proposal_kind"] in ("PROPOSAL", "NONPROPOSAL") and got["case_id"] == core["a9_handoff"]["case_id"]
    assert got["native_effects"] == effects and set(got["candidates"]) == set(EV.CANDIDATES)
    assert got["candidates"]["skillopt_staged/proposed_SKILL.md"] == _sha((cands / "skillopt_staged" / "proposed_SKILL.md").read_bytes())
    assert got["te_decision"] == "INCONCLUSIVE" and got["skillopt"]["decision"] == "CHAMPION_RETAINED"
    assert "UNEARNED_EDIT:__harmful__" in got["skillopt"]["critical_regressions"]
    assert got["authorizes"] == "NOTHING" and A9T._tree(scratch) == before  # nothing consumed or written
    # A8/A9 are the actual downstream stages of the A9 chain's own B4 run
    ctx = EV.compare_context(scratch / "inputs" / "b5a" / "inputs" / "b4", got["b4_receipt_id"], tmp_path / "ctx", got)
    outcomes = ctx["arms"]["native_baseline"]["outcomes"]
    assert outcomes["case-01/A8"].endswith(":DOWNSTREAM:" + got["b5a_receipt_id"])
    assert outcomes["case-01/A9"].endswith(":DOWNSTREAM:" + got["a9_receipt_id"]) and ctx["downstream"]["a9_receipt_id"]
    assert ctx["arms"]["hybrid_per_role_folder"]["parity_matched"] == ctx["arms"]["native_baseline"]["completed_consumed"] > 0
    assert _stop(EV.compare_context, scratch / "inputs" / "b5a" / "inputs" / "b4", got["b4_receipt_id"],
                 tmp_path / "ctx2", dict(got, b4_receipt_id="b4receipt:sha256:" + "0" * 64)) == "DOWNSTREAM_NOT_LINKED"
    assert A9T._tree(scratch) == before
    stale = "a9receipt:sha256:" + "f" * 64
    assert _stop(EV.bind_native, scratch, stale, intake, recorded["intake_id"], cands).startswith("NATIVE_BINDING_REFUSED")
    assert _stop(EV.bind_native, *args[:3], "a9intake:sha256:" + "0" * 64, cands) == "NATIVE_BINDING_REFUSED:INTAKE_MISMATCH"
    forged = tmp_path / "forged.json"
    forged.write_bytes(intake.read_bytes().replace(b"PENDING_SIDE27_REVIEW", b"APPROVED_BY_W14A_TOOL"))
    assert _stop(EV.bind_native, scratch, receipt["receipt_id"], forged, recorded["intake_id"], cands) \
        .startswith("NATIVE_BINDING_REFUSED:")
    # the closed candidate set: extra, missing, hardlinked, effects not the chain's, swapped after capture
    for name, change, code in (
            ("extra", lambda d: (d / "notes.json").write_bytes(b"{}"), "LAYOUT_EXTRA_ENTRY"),
            ("missing", lambda d: (d / "te_run.json").unlink(), "LAYOUT_EXTRA_ENTRY"),
            ("alias", lambda d: os.link(d / "te_run.json", tmp_path / "te-alias.json"), "UNSAFE_LAYOUT:"),
            ("effects", lambda d: (d / "skillopt_native_effects.json").write_bytes(
                EV.canonical(dict(effects, **{"A9/intake_status": "APPROVED"}))), "NATIVE_EFFECTS_MISMATCH")):
        d = candidates_dir(tmp_path / name, effects)
        change(d)
        assert _stop(EV.bind_native, *args, d).startswith(code)
    honest = candidates_dir(tmp_path / "honest", effects, extra_edit=False)
    assert EV.bind_native(*args, honest)["skillopt"]["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW"
    real_check = EV.check_skillopt

    def swap_candidate(*a):  # a candidate byte swapped while the binding runs
        (honest / "skillopt_staged" / "report.md").write_bytes(b"swapped\n")
        return real_check(*a)
    monkeypatch.setattr(EV, "check_skillopt", swap_candidate)
    assert _stop(EV.bind_native, *args, honest) == "EVIDENCE_CHANGED_AFTER_CAPTURE"
    monkeypatch.setattr(EV, "check_skillopt", real_check)
    copy_dir = tmp_path / "a9-copy"
    shutil.copytree(scratch, copy_dir)
    clean = candidates_dir(tmp_path / "clean", effects)
    real_te = EV.check_te

    def swap_native(*a):  # the native A9 scratch changed after its capture: the final re-check refuses
        (copy_dir / "inputs" / "engineering" / "packet.json").write_bytes(b"{}")
        return real_te(*a)
    monkeypatch.setattr(EV, "check_te", swap_native)
    assert _stop(EV.bind_native, copy_dir, receipt["receipt_id"], intake, recorded["intake_id"], clean) \
        == "NATIVE_BINDING_REFUSED:EVIDENCE_CHANGED_AFTER_CAPTURE"
    monkeypatch.setattr(EV, "check_te", real_te)
    copy_dir = tmp_path / "a9-copy2"
    shutil.copytree(scratch, copy_dir)
    (copy_dir / "extra.json").write_bytes(b"{}")
    assert _stop(EV.bind_native, copy_dir, receipt["receipt_id"], intake, recorded["intake_id"], clean) \
        .startswith("NATIVE_BINDING_REFUSED:")


# ------------------------------------------------------------------ R005


@pytest.fixture(scope="module")
def b4_refused(tmp_path_factory):
    base = tmp_path_factory.mktemp("w14a-b4")
    manifest, root, scratch = B4T._campaign(base / "refused", [(None, "B2", B4T.FAKE_B2, "FULL_SHARED_CASE")])
    result = B4T._run(manifest, root, scratch)
    assert result["status"] == "RUN_COMPLETE"
    return scratch, result["receipt_id"]


def test_w14a_context_parity_and_isolation(tmp_path, b4_refused, monkeypatch):
    scratch, b4_id = b4_refused  # negative witness: the native verifier refused the only case
    before = A9T._tree(scratch)
    got = EV.compare_context(scratch, b4_id, tmp_path / "ctx")
    arms = got["arms"]
    assert set(arms) == set(EV.ARMS) and got["cases"] == 1 and got["mount"] == "NONE"
    assert all(a["completed_consumed"] == 0 and a["denominator"] == {"total": 9, "completed": 0, "failed_or_refused": 9}
               and all(o.startswith("NOT_EXECUTED:SKIPPED:") for o in a["outcomes"].values()) for a in arms.values())
    assert arms["native_baseline"]["outcomes"]["case-01/A8"] == "NOT_EXECUTED:SKIPPED:W09_PENDING"
    assert got["hybrid_vs_native"]["decision"] == "INCONCLUSIVE"  # nothing was consumed: no quality to compare
    # offline serialization comparison only: no independence or access-isolation claim
    assert got["comparison_kind"] == "OFFLINE_SERIALIZATION_PROJECTION_COMPARISON" and got["independence_claimed"] is False
    assert got["access_isolation"] == "UNPROVEN_SAME_FULL_NATIVE_VIEW_TO_ALL_CONSUMERS"
    assert got["runtime_isolation"] == "DEFERRED_TO_SUCCESSOR"
    assert not any("independ" in k for a in arms.values() for k in a)
    decl = got["predeclaration"]  # bound: the verdict is evaluated against the frozen declaration
    assert decl["task_ids"] == [f"case-01/{r}" for r in EV.ROLES] and decl["metric"] == "bytes_read_all_roles"
    assert decl["splits"]["identity"][1] == "b4:" + b4_id  # verified plan/receipt/case identities frozen with it
    assert got["hybrid_vs_native"]["predeclaration_sha256"] == decl["predeclaration_sha256"] == EV.checked_decl(decl)[
        "predeclaration_sha256"]
    assert A9T._tree(scratch) == before
    assert _stop(EV.compare_context, scratch, "b4receipt:sha256:" + "0" * 64, tmp_path / "c2") \
        .startswith("NATIVE_BINDING_REFUSED")
    assert _stop(EV.compare_context, scratch, b4_id, tmp_path / "ctx") == "WORK_DIR_EXISTS"
    # the work dir is a fresh external scratch checked by the native path guard before any write
    (tmp_path / "secrets").mkdir()
    unusable = "NATIVE_BINDING_REFUSED:OUTPUT_PATH_UNUSABLE"
    for work, code in ((EV.REPO_ROOT / ".w14a-ctx-probe", unusable), (Path("relative-ctx"), unusable),
                       (tmp_path / "missing" / "ctx", unusable), (tmp_path / "secrets" / "ctx", unusable),
                       (scratch / "ctx-inside-evidence", "WORK_DIR_OVERLAPS_EVIDENCE")):
        assert _stop(EV.compare_context, scratch, b4_id, work) == code
        assert not os.path.lexists(work)
    assert A9T._tree(scratch) == before

    def fault(*a, **k):  # fault injection: the declaration fails, so nothing may have been written yet
        raise EV.AdaptiveStop("INJECTED")
    monkeypatch.setattr(EV, "predeclare", fault)
    assert _stop(EV.compare_context, scratch, b4_id, tmp_path / "c3") == "INJECTED"
    assert not os.path.lexists(tmp_path / "c3")
    monkeypatch.undo()
    want = {"case": {"slot": "case-01", "case_id": "x", "receipt_id": "b2research:sha256:" + "a" * 64},
            "task": {"role": "A4", "task_id": "t4", "prerequisites": ["A1", "A2", "A3"]}}
    for variant, code in ((dict(want, task=dict(want["task"], role="A3")), "ROLE_MISMATCH"),
                          (dict(want, task=dict(want["task"], task_id="t5")), "TASK_IDENTITY_CHANGED"),
                          (dict(want, case=dict(want["case"], receipt_id="b2research:sha256:" + "b" * 64)),
                           "SOURCE_OR_CUTOFF_CHANGED"),
                          (dict(want, peer_first_pass="A3 says 0.7"), "PACKET_WIDER"),
                          (dict(want, task=dict(want["task"], prerequisites=["A1"])), "PACKET_CHANGED")):
        assert _stop(EV.check_packet, variant, want) == code
    # positive: the real pinned two-case B4 campaign; every completed role's native consumer runs per arm
    B4T._need_pin()
    ev = B4T.pinned_evidence()
    manifest, root, b4 = B4T._campaign(tmp_path / "pinned", [
        (ev["base"] / "inputs" / "b2-refused", "B2", ev["b2-refused"], "FULL_SHARED_CASE"),
        (ev["base"] / "inputs" / "b3", "B3", ev["b3"], "FULL_SHARED_CASE")])
    result = B4T._run(manifest, root, b4)
    assert result["status"] == "RUN_COMPLETE"
    before = A9T._tree(b4)
    events, real_pre, real_consumed, real_write = [], EV.predeclare, EV._consumed, EV._write_tree
    monkeypatch.setattr(EV, "predeclare", lambda *a: events.append("predeclare") or real_pre(*a))
    monkeypatch.setattr(EV, "_consumed", lambda *a: events.append("consume") or real_consumed(*a))
    monkeypatch.setattr(EV, "_write_tree", lambda *a: events.append("write") or real_write(*a))
    got = EV.compare_context(b4, result["receipt_id"], tmp_path / "pos")
    monkeypatch.undo()
    # declared first; the only other predeclare is gate()'s re-derivation check after every write and measurement
    assert [i for i, e in enumerate(events) if e == "predeclare"] == [0, len(events) - 1]
    assert "consume" in events and "write" in events
    arms = got["arms"]
    assert got["cases"] == 2 and all(a["completed_consumed"] == 13 for a in arms.values())
    assert all(a["parity_matched"] == 13 for a in arms.values())  # the real consumer reproduced every sealed projection
    native, hybrid, folder = (arms[n] for n in ("native_baseline", "hybrid_per_role_folder", "folder_only_simulated"))
    assert native["outcomes"]["case-01/A7"] == "NOT_EXECUTED:SKIPPED:B3_NOT_SUPPLIED"
    assert native["outcomes"]["case-02/A7"] == hybrid["outcomes"]["case-02/A7"] == "CONSUMER_PARITY_MATCHED"
    assert hybrid["peer_leaks"] == native["peer_leaks"] == 0 and folder["peer_leaks"] > 0  # counted files only
    assert folder["evidence_class"] == "SIMULATED" and got["independence_claimed"] is False
    assert got["access_isolation"] == "UNPROVEN_SAME_FULL_NATIVE_VIEW_TO_ALL_CONSUMERS"
    assert folder["bytes_read_all_roles"] > native["bytes_read_all_roles"] > 0
    verdict = got["hybrid_vs_native"]
    assert verdict["decision"] == "CHAMPION_RETAINED" and verdict["reason"] == "NO_MEASURABLE_GAIN"
    assert verdict["denominator"] == {"total": 18, "completed": 13, "failed_or_refused": 5}
    # parity is the consumer's own projection digest, source and status: a row that differs in any of them fails
    view = A9.B4.native_view(b4, json.loads((b4 / "plan.json").read_bytes())["plan"]["cases"][0])
    a1 = json.loads((b4 / "receipt.json").read_bytes())["core"]["cases"][0]["tasks"][0]
    assert a1["role"] == "A1" and EV._consumed("A1", view, {}, a1)
    for over in ({"projection_sha256": "0" * 64}, {"native_status": "REFUSED"}, {"source": {"receipt_id": "x"}}):
        assert not EV._consumed("A1", view, {}, dict(a1, **over))
    assert A9T._tree(b4) == before

    def tamper(root, files):  # a hybrid folder delivering a changed prerequisite output: the consumer parity catches it
        if "hybrid" in root.parts and "case-02" in root.parts:
            files = dict(files, **{"A4/deps/A3.json": EV.canonical({"forged": True})})
        real_write(root, files)
    monkeypatch.setattr(EV, "_write_tree", tamper)
    bad = EV.compare_context(b4, result["receipt_id"], tmp_path / "t1")
    assert bad["arms"]["hybrid_per_role_folder"]["outcomes"]["case-02/A4"] == "CONSUMER_PARITY_MISMATCH"
    assert bad["hybrid_vs_native"]["decision"] == "CHAMPION_RETAINED"
    assert bad["hybrid_vs_native"]["critical_regressions"] == ["PARITY_MISMATCH:case-02/A4"]

    def extra(root, files):
        real_write(root, files)
        if "hybrid" in root.parts:
            (root / "A1" / "peer.json").write_bytes(b"{}")
    monkeypatch.setattr(EV, "_write_tree", extra)
    assert _stop(EV.compare_context, b4, result["receipt_id"], tmp_path / "t3") == "LAYOUT_EXTRA_ENTRY"

    def alias(root, files):
        real_write(root, files)
        if "hybrid" in root.parts:
            os.link(root / "A1" / "task.json", tmp_path / "alias.json")
    monkeypatch.setattr(EV, "_write_tree", alias)
    assert _stop(EV.compare_context, b4, result["receipt_id"], tmp_path / "t4").startswith("UNSAFE_LAYOUT")


# ------------------------------------------------------------------ R006


def test_w14a_evaluation_gate_and_rollback(monkeypatch):
    ids = ["a", "b"]
    decl = EV.predeclare("champ", "cand", "effective_cost_usd", 0.10, ids, {"train": ["x"], "holdout": ids}, 1000.0)

    def arm(m, q=1.0, label="candidate", **kw):
        return dict({"arm": decl[label], "predeclaration_sha256": decl["predeclaration_sha256"], "task_ids": list(ids),
                     "metric": m, "quality": q, "denominator": {"total": 2, "completed": 2, "failed_or_refused": 0},
                     "critical_regressions": [], "unknowns": []}, **kw)
    champ = arm(100, label="champion")
    met = EV.gate(decl, champ, arm(80))
    assert met["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW" and met["promoted"] is False
    assert met["gain"] == 0.2 and met["gain_kind"] == "RELATIVE" and met["unit"] == "usd"
    assert EV.gate(decl, champ, arm(95))["reason"] == "NO_MEASURABLE_GAIN"
    assert EV.gate(decl, champ, arm(50, q=0.5))["reason"] == "QUALITY_LOSS"
    assert EV.gate(decl, champ, arm(50, critical_regressions=["h3"]))["reason"] == "CRITICAL_REGRESSION"
    assert EV.gate(decl, champ, arm("UNKNOWN"))["decision"] == "INCONCLUSIVE"
    assert EV.gate(decl, champ, arm(80, q="UNKNOWN"))["reason"] == "UNKNOWN_VALUE"
    assert EV.gate(decl, arm(0, label="champion"), arm(0))["reason"] == "ZERO_BASELINE"
    lift = EV.predeclare("champ", "cand", "holdout_mean_hard", 0.10, ids, {"holdout": ids}, 1.0, "ABSOLUTE_LIFT")
    zero = {"predeclaration_sha256": lift["predeclaration_sha256"], "task_ids": ids, "quality": 0.0, "unknowns": [],
            "denominator": {"total": 2, "completed": 2, "failed_or_refused": 0}, "critical_regressions": []}
    up = EV.gate(lift, dict(zero, arm="champ", metric=0.0), dict(zero, arm="cand", metric=0.5, quality=0.5))
    assert up["gain_kind"] == "ABSOLUTE_LIFT_ZERO_BASELINE" and up["gain"] == 0.5
    for variant, code in (
            (arm(math.nan), "METRIC_INVALID"), (arm(math.inf), "METRIC_INVALID"), (arm(True), "METRIC_INVALID"),
            (arm(-5), "METRIC_INVALID"), (arm(1001), "METRIC_INVALID"), (arm("80"), "METRIC_INVALID"),
            (arm(80, q=math.nan), "QUALITY_INVALID"), (arm(80, q=1.5), "QUALITY_INVALID"),
            (arm(80, q=False), "QUALITY_INVALID"),
            ({k: v for k, v in arm(80).items() if k != "denominator"}, "ARM_SCHEMA_INVALID"),
            ({k: v for k, v in arm(80).items() if k != "critical_regressions"}, "ARM_SCHEMA_INVALID"),
            (dict(arm(80), extra=1), "ARM_SCHEMA_INVALID"),
            (arm(80, critical_regressions="none"), "CRITICAL_LIST_INVALID"),
            (arm(80, critical_regressions=[""]), "CRITICAL_LIST_INVALID"),
            (arm(80, denominator={"total": 2, "completed": 2, "failed_or_refused": 1}), "DENOMINATOR_INVALID"),
            (arm(80, denominator={"total": 3, "completed": 3, "failed_or_refused": 0}), "DENOMINATOR_INVALID"),
            (arm(80, denominator={"total": 2, "completed": 1, "failed_or_refused": 1}), "DENOMINATOR_MISMATCH"),
            (arm(80, denominator={"total": 2, "completed": True, "failed_or_refused": 1}), "DENOMINATOR_INVALID"),
            (arm(80, task_ids=["a", "c"]), "TASK_IDENTITY_MISMATCH"), (arm(80, task_ids=[]), "TASK_IDENTITY_MISMATCH"),
            (arm(80, label="champion"), "ARM_IDENTITY_MISMATCH"),
            (arm(80, predeclaration_sha256="late"), "PREDECLARATION_AFTER_CANDIDATE")):
        assert _stop(EV.gate, decl, champ, variant) == code
    assert _stop(EV.gate, dict(decl, min_gain=0.0001), champ, arm(80)) == "PREDECLARATION_MISMATCH"
    assert _stop(EV.gate, {k: v for k, v in decl.items() if k != "task_ids"}, champ, arm(80)) == "PREDECLARATION_INVALID"
    for args, code in ((("c", "d", "cost", 0.1, ids, {"h": ids}, 1.0), "PREDECLARATION_INVALID"),  # unknown metric
                       (("c", "d", "effective_cost_usd", math.nan, ids, {"h": ids}, 1.0), "PREDECLARATION_INVALID"),
                       (("c", "d", "effective_cost_usd", 0.1, ids, {"h": ids}, math.inf), "PREDECLARATION_INVALID"),
                       (("c", "d", "effective_cost_usd", 0.1, [], {"h": []}, 1.0), "PREDECLARATION_INVALID"),
                       (("c", "d", "effective_cost_usd", 0.1, ["a", "a"], {"h": ["a"]}, 1.0), "PREDECLARATION_INVALID"),
                       (("c", "c", "effective_cost_usd", 0.1, ids, {"h": ids}, 1.0), "PREDECLARATION_INVALID"),
                       (("c", "d", "effective_cost_usd", 0.1, ["z"], {"h": ids}, 1.0), "PREDECLARATION_INVALID"),
                       (("c", "d", "effective_cost_usd", 0.1, ids, {"t": ["a"], "h": ids}, 1.0), "SPLIT_LEAKAGE")):
        assert _stop(EV.predeclare, *args) == code
    prior = b"# champion v0\n"
    assert EV.rollback_verified(prior, bytes(prior)) and not EV.rollback_verified(prior, prior + b"- edit\n")
    # fault injection: with the refusals removed a negative metric and a leaked holdout pass: the checks are load-bearing
    leaked = skillopt_case(extra_edit=False)
    leaked["run"]["optimizer_input_ids"].append("h1")
    monkeypatch.setattr(EV, "_require", lambda condition, code: None)
    assert EV.gate(decl, champ, arm(-5))["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW"
    assert _so(leaked)["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW"


# ------------------------------------------------------------------ R007


INVOCATIONS = ["Skill:ponytail:lite", "SpecKit:902ee5f:plan+tasks+analyze"]


def _ledger(prompt: bytes) -> list:
    names = EV.ledger_skills(prompt)
    mandatory = set(EV.MANDATORY_SKILLS) | {n for n in names if n.startswith("ponytail")}
    rows = [{"skill": n, "source": "user skill", "version": "local", "mechanism": "reasoned exclusion", "phase": "all",
             "disposition": "INLINE_APPLIED" if n in mandatory else "NOT_APPLICABLE",
             "action": "applied in phase" if n in mandatory else "none", "evidence": "report section",
             "reason": "discipline" if n in mandatory else "no UI change", "applicable": n in mandatory, "order": None}
            for n in names]
    rows[names.index("ponytail")].update(disposition="INVOKED", evidence=INVOCATIONS[0], order=1)
    return rows + [{"skill": "spec-kit", "source": "github/spec-kit", "version": EV.SPEC_KIT_COMMIT,
                    "mechanism": "external isolated install", "phase": "startup", "disposition": "INVOKED",
                    "action": "plan/tasks/analyze", "evidence": INVOCATIONS[1], "reason": "pinned startup step",
                    "applicable": True, "order": 2}]


def test_w14a_truth_and_authority(tmp_path):
    prompt, _ = _pair()
    rows = _ledger(prompt)
    got = EV.check_ledger(prompt, rows, INVOCATIONS)
    assert got["skills"] == 55 and got["rows"] == 56 and got["mandatory_applied"] >= 11

    def all_na(r):  # Side27 probe: every row N/A
        for row in r:
            row.update(disposition="NOT_APPLICABLE", applicable=False)

    def mut(i, **kw):
        return lambda r: r[i].update(**kw)
    ix = {r["skill"]: i for i, r in enumerate(rows)}
    for mutate, code in (
            (all_na, "LEDGER_MANDATORY_NOT_APPLIED"),
            (mut(ix["prompt-optimizer"], disposition="NOT_APPLICABLE", applicable=False), "LEDGER_MANDATORY_NOT_APPLIED"),
            (mut(ix["ponytail-review"], disposition="UNAVAILABLE"), "LEDGER_MANDATORY_NOT_APPLIED"),
            (mut(ix["ponytail"], evidence="I ran it"), "LEDGER_INVOCATION_UNPROVEN"),
            (mut(ix["semgrep"], disposition="INVOKED", applicable=True, evidence="Skill:semgrep"),
             "LEDGER_INVOCATION_UNPROVEN"),
            (lambda r: r.pop(ix["semgrep"]), "LEDGER_INCOMPLETE"),
            (lambda r: r.pop(), "LEDGER_INCOMPLETE"),  # Spec Kit row missing
            (lambda r: r.append(dict(r[0], skill="made-up-skill")), "LEDGER_INCOMPLETE"),
            (lambda r: r.append(dict(r[0])), "LEDGER_DUPLICATE"),
            (mut(1, disposition="SOURCE_READ_ONLY", applicable=True), "LEDGER_SOURCE_READ_ONLY_APPLICABLE"),
            (mut(ix["semgrep"], reason=""), "LEDGER_ROW_INVALID"),
            (mut(ix["semgrep"], evidence=" "), "LEDGER_ROW_INVALID"),
            (mut(ix["semgrep"], applicable=True), "LEDGER_ROW_INVALID"),
            (mut(ix["semgrep"], disposition="MAYBE"), "LEDGER_ROW_INVALID"),
            (lambda r: r[0].pop("version"), "LEDGER_ROW_INVALID"),
            (mut(-1, order=3), "LEDGER_STARTUP_ORDER_INVALID")):
        bad = copy.deepcopy(rows)
        mutate(bad)
        assert _stop(EV.check_ledger, prompt, bad, INVOCATIONS) == code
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
    # the CLI stages SkillOpt evidence from a witnessed folder; a non-JSON or missing input is one closed refusal
    case = skillopt_case()
    EV._write_tree(tmp_path / "staged", case["staged"])
    (tmp_path / "run.json").write_bytes(json.dumps(case["run"]).encode())
    (tmp_path / "pre.json").write_bytes(case["raw"])
    (tmp_path / "fx.json").write_bytes(json.dumps(case["effects"]).encode())
    cli = ["skillopt", "--run", str(tmp_path / "run.json"), "--predeclaration", str(tmp_path / "pre.json"),
           "--staged", str((tmp_path / "staged").resolve()), "--native-effects", str(tmp_path / "fx.json")]
    assert EV.main(cli) == 0
    assert EV.main(cli[:-1] + [str(tmp_path / "missing.json")]) == 1
