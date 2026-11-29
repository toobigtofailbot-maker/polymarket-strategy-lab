"""S10-CAP-BOT-IMPROVEMENT-01 R003/R005/R013/R014: the pure A9 triage, comparison, capability and authority core.

Fully unpinned (no skips: the hosted WP167 step fails on any skip under this folder). Inputs are closed synthetic fact
dicts shaped exactly like the runner's native derivatives (the actual captured evidence is exercised in
``tests/tools/alpha/test_run_bot_improvement.py``); every case is decided by the core, none is pre-labelled.
"""
from __future__ import annotations

import ast
import copy
import csv
import hashlib
import inspect
import json
from pathlib import Path
import random
import re

import pytest

from src.data_layer.analytical_research import bot_improvement as BI
from src.data_layer.analytical_research import learning_routing as LR
from src.data_layer.analytical_research import nine_role_coordination as NR

REPO_ROOT = Path(__file__).resolve().parents[3]
RELEASE, OLD, FIX = "a" * 40, "b" * 40, "c" * 40
NATIVE = "src/data_layer/analytical_research/nine_role_coordination.py"
TEST = "tests/data_layer/analytical_research/test_nine_role_coordination.py"
NODE = "probe/test_probe.py::test_probe"
REG = "tests/tools/alpha/test_run_nine_role_coordination.py::test_regression"
ROLES = {r: {"status": "SKIPPED", "reason": None, "api_calls": None, "tokens_recorded": False,
             "cost_status": "UNKNOWN_NOT_OBSERVED", "latency": "UNKNOWN_NOT_OBSERVED"} for r in NR.ROLES}
CONTEXT = {"verified_wp_ids": [NR.WP_ID, LR.WP_ID], "a8_connected": True, "roles": ROLES,
           "path_roles": {r: None for r in NR.ROLES}}
A9 = {"task_id": "b4task:sha256:" + "1" * 64, "campaign_id": "b4campaign:sha256:" + "2" * 64}
A8 = {"b5a_receipt_id": LR.PREFIX["receipt"] + "3" * 64,
      "learning_proposal_reasons": ["FORECAST_ABSTENTION", "INSUFFICIENT_SAMPLE"]}
MATRIX = REPO_ROOT / "docs" / "roadmaps" / "nine_agent_capability_first_20261117" / "03_FULL_36_CAPABILITY_ADOPTION_MATRIX.csv"
MATRIX_SHA256 = "ecea9023e74f7b97f0c6386ef00d9fc0ec57ef4919f70f3df432d2f5e529dedd"


def _stop(fn, *args, **kwargs) -> str:
    with pytest.raises(BI.ImprovementStop) as excinfo:
        fn(*args, **kwargs)
    return str(excinfo.value)


def log(key, head, outcome, *, node=NODE, env="NOT_APPLICABLE", frames=(), codes=()):
    return {"item_key": key, "kind": "VALIDATION_LOG", "subject": node, "head_sha": head, "environment": env,
            "facts": {"outcome": outcome, "native_status": outcome.lower(), "pass_count": int(outcome == "PASSED"),
                      "fail_count": int(outcome == "FAILED"), "error_count": 0, "skipped": int(outcome == "SKIPPED"),
                      "frames": [{"path": p, "line": n, "function": f} for p, n, f in frames],
                      "stop_codes": sorted(codes)}}


def source(key, head, functions, path=NATIVE):
    return {"item_key": key, "kind": "SOURCE_SNAPSHOT", "subject": path, "head_sha": head, "environment": "NOT_APPLICABLE",
            "facts": {"functions": [{"name": n, "start": s, "end": e, "codes": sorted(c)} for n, s, e, c in functions]}}


def diff(key, base, head, files, *, protected=0, check=0):
    return {"item_key": key, "kind": "DIFF_SCOPE", "subject": None, "head_sha": head, "environment": "NOT_APPLICABLE",
            "facts": {"base_sha": base, "head_sha": head, "changed_files": sorted(files), "protected_hits": protected,
                      "diff_check_errors": check, "dependency_lock_changes": 0}}


def blast(key, head, tests, consumers=("tools/alpha/run_nine_role_coordination.py",)):
    return {"item_key": key, "kind": "BLAST_RADIUS", "subject": NATIVE, "head_sha": head, "environment": "NOT_APPLICABLE",
            "facts": {"subject": NATIVE, "consumers": list(consumers), "tests": list(tests)}}


def status(key, head, latest):
    return {"item_key": key, "kind": "STATUS_SNAPSHOT", "subject": None, "head_sha": head, "environment": "NOT_APPLICABLE",
            "facts": {"latest_merged_wp": latest, "stale_warning": False}}


FRAMES = ((("probe/test_probe.py", 4, "test_probe"), (NATIVE, 470, "_check_terminal"), (NATIVE, 120, "_require")))
SPANS = (("_require", 118, 122, set()), ("_check_terminal", 455, 478, {"PROTOCOL_EVENT_INVALID"}),
         ("_other", 500, 520, {"PROTOCOL_EVENT_INVALID"}))


def resolved_world() -> list:
    """A historical failure, its fix diff, the same node passing at the release and the fix's regression node
    skipped without the pin, plus the blob, blast radius and a matching status snapshot."""
    return [log("hist", OLD, "FAILED", frames=FRAMES, codes={"PROTOCOL_EVENT_INVALID"}),
            log("pass", RELEASE, "PASSED"), log("unpinned", RELEASE, "SKIPPED", node=REG, env="PIN_ABSENT"),
            diff("fix", OLD, FIX, [NATIVE, REG.split("::")[0]]), source("blob", OLD, SPANS),
            blast("blast", RELEASE, [TEST]), status("status", RELEASE, NR.WP_ID)]


def _lanes(triaged) -> dict:
    return {k: v["outcome"] for k, v in triaged["lanes"].items()}


def _proposal(triaged) -> dict:
    plan = BI.evaluation_plan(["case-01"], RELEASE)
    return BI.build_proposal(RELEASE, A9, A8, triaged, plan["plan_id"])


# ------------------------------------------------------------------ R003


def test_proactive_triage_and_deduplication():
    # genuine positive: a resolved defect whose regression is guarded only with the pin -> one grounded candidate
    world = resolved_world()
    triaged = BI.triage(RELEASE, world, CONTEXT)
    assert sorted(triaged["lanes"]) == sorted(BI.LANES) and len(BI.LANES) == 6
    assert all(v["outcome"] in BI.LANE_OUTCOMES and v["results"] for v in triaged["lanes"].values())
    assert _lanes(triaged) == {"RECURRING_FAILURES": "NO_CHANGE", "INTEGRATION_GAPS": "NO_CHANGE",
                               "QUALITY_REGRESSION": "CANDIDATE", "EFFICIENCY": "REQUEST_FOR_EVIDENCE",
                               "PINNED_UPSTREAM": "NO_CHANGE", "ARCHITECTURE_DEBT": "NO_CHANGE"}
    (finding,) = triaged["findings"]
    assert finding["kind"] == "UNPINNED_REGRESSION_GUARD" and finding["localization"]["function"] == "_check_terminal"
    assert finding["current_status"] == "RESOLVED_AT_RELEASE" and finding["smallest_change"]["target_paths"] == [TEST]
    for key in ("root_cause_id", "release_head_sha", "affected_roles", "affected_capabilities", "affected_consumers",
                "recurrence", "severity", "confidence", "benefit", "effort", "alternative", "smallest_change",
                "required_authority", "falsifier", "baseline", "comparator", "validation", "rollback",
                "safety_priority", "uncertainty", "facts", "hypothesis"):
        assert key in finding, key
    assert finding["cost_roi"] == "NOT_ESTIMATED_NO_INVENTED_ROI" and finding["required_authority"] == BI.REQUIRED_AUTHORITY
    assert finding["baseline"] == {"observed": "FIX_REGRESSION_NODES_AT_RELEASE_WITHOUT_PIN", "skipped": 1, "passed": 0}
    assert triaged["lanes"]["EFFICIENCY"]["results"] == [{"outcome": "REQUEST_FOR_EVIDENCE",
                                                          "reason": "LATENCY_AND_COST_NOT_OBSERVED"}]
    assert triaged["lanes"]["RECURRING_FAILURES"]["results"][0]["reason"] == "KNOWN_RESOLVED_PRESERVED"
    # deterministic and order-independent: the same evidence in any order yields the same triage bytes
    shuffled = copy.deepcopy(world)
    random.Random(7).shuffle(shuffled)
    assert BI.sha_json(BI.triage(RELEASE, shuffled, CONTEXT)) == BI.sha_json(triaged)
    # deduplication: the same root cause failing at two heads is one finding with recurrence 2 (evidence merged)
    twice = world + [log("hist2", "d" * 40, "FAILED", frames=FRAMES, codes={"PROTOCOL_EVENT_INVALID"}),
                     source("blob2", "d" * 40, SPANS)]
    again = BI.triage(RELEASE, twice, CONTEXT)
    assert len(again["resolutions"]) == 1 and len(again["findings"]) == 1
    assert again["findings"][0]["recurrence"] == 2 and "hist2" in again["findings"][0]["evidence_item_keys"]
    # current open defect at the release -> the open-defect lane candidate ranks with the guard kept separate
    current = [log("now", RELEASE, "FAILED", frames=FRAMES, codes={"PROTOCOL_EVENT_INVALID"}),
               source("blob-now", RELEASE, SPANS), blast("blast", RELEASE, [TEST]), status("status", RELEASE, LR.WP_ID),
               diff("d", OLD, RELEASE, ["docs/x.md"])]
    open_ = BI.triage(RELEASE, current, CONTEXT)
    assert [f["kind"] for f in open_["findings"]] == ["OPEN_DEFECT_FIX"]
    assert open_["findings"][0]["current_status"] == "CURRENT_OPEN" and open_["findings"][0]["severity"] == "HIGH"
    assert open_["findings"][0]["smallest_change"]["target_paths"] == [NATIVE]
    # no change: nothing failing, orientation matching the verified lineage -> grounded non-proposal
    quiet = [log("pass", RELEASE, "PASSED"), status("status", RELEASE, NR.WP_ID), diff("d", OLD, RELEASE, ["docs/x.md"])]
    none = BI.triage(RELEASE, quiet, CONTEXT)
    assert none["findings"] == [] and _proposal(none)["reason"] == "NO_GROUNDED_CANDIDATE"
    assert _proposal(none)["schema_id"] == BI.NONPROPOSAL_SCHEMA and "candidate_decision" not in _proposal(none)
    # insufficient: no validation, no status, no diff -> requests for evidence, never a candidate
    empty = BI.triage(RELEASE, [], dict(CONTEXT, a8_connected=False))
    assert _lanes(empty)["RECURRING_FAILURES"] == "REQUEST_FOR_EVIDENCE" == _lanes(empty)["INTEGRATION_GAPS"]
    assert _proposal(empty)["reason"] == "INSUFFICIENT_EVIDENCE"
    # known resolved work stays NO_CHANGE once guarded without the pin
    guarded = [i if i["item_key"] != "unpinned" else log("unpinned", RELEASE, "PASSED", node=REG, env="PIN_ABSENT")
               for i in world]
    assert BI.triage(RELEASE, guarded, CONTEXT)["findings"] == []
    # adversarial negatives: each leaves the defect unlocalized or contested (a request, never a guess)
    for name, items, check in (
            ("wrong-head blob", [i if i["item_key"] != "blob" else source("blob", RELEASE, SPANS) for i in world],
             lambda t: t["unlocalized_item_keys"] == ["hist"]),
            ("span does not spell the code", [i if i["item_key"] != "blob" else
                                              source("blob", OLD, (("_check_terminal", 455, 478, {"OTHER_CODE"}),))
                                              for i in world], lambda t: t["unlocalized_item_keys"] == ["hist"]),
            ("frame only in tests", [log("hist", OLD, "FAILED", frames=FRAMES[:1], codes={"PROTOCOL_EVENT_INVALID"})]
             + world[1:], lambda t: t["unlocalized_item_keys"] == ["hist"]),
            ("contradiction", world + [log("hist-pass", OLD, "PASSED")],
             lambda t: t["contradictions"] and t["contradictions"][0]["outcomes"] == ["FAILED", "PASSED"]
             and {"outcome": "REQUEST_FOR_EVIDENCE", "reason": "CONTRADICTORY_EVIDENCE_PRESERVED"}
             in t["lanes"]["RECURRING_FAILURES"]["results"])):
        out = BI.triage(RELEASE, items, CONTEXT)
        assert check(out), name
        assert "UNPINNED_REGRESSION_GUARD" not in [f["kind"] for f in out["findings"]], name
    # stale orientation helper and diff hygiene are their own lanes; protected changes are refused, not proposed
    stale = BI.triage(RELEASE, world[:-1] + [status("status", RELEASE, "WP170")], CONTEXT)
    assert "ORIENTATION_HELPER_STALE" in [f["kind"] for f in stale["findings"]]
    assert stale["findings"][0]["kind"] == "UNPINNED_REGRESSION_GUARD"  # ranked by severity, both retained
    debt = BI.triage(RELEASE, world + [diff("bad", OLD, RELEASE, ["src/x.py"], protected=1, check=2)], CONTEXT)
    assert debt["lanes"]["ARCHITECTURE_DEBT"]["outcome"] == "REFUSAL"
    assert "DIFF_HYGIENE_DEFECT" in [f["kind"] for f in debt["findings"]]
    # the core has no route from free text: every reason is a closed code
    for t in (triaged, none, empty, stale, debt):
        assert all(re.fullmatch(r"[A-Z][A-Z0-9_]+", r["reason"]) for v in t["lanes"].values() for r in v["results"])
    # validation_facts: closed derivative only; a foreign node or a secret-bearing summary refuses
    native = {"secret_like_output_detected": False, "status": "failed", "pass_count": 0, "fail_count": 1,
              "error_count": 0}
    item = {"subject": NODE, "exit_code": 1}
    text = "FAILED " + NODE + "\n" + NATIVE + ":470: in _check_terminal\nE   CoordinationStop: PROTOCOL_EVENT_INVALID\n"
    facts = BI.validation_facts(item, text, native)
    assert facts["outcome"] == "FAILED" and facts["stop_codes"] == ["PROTOCOL_EVENT_INVALID"]
    assert facts["frames"] == [{"path": NATIVE, "line": 470, "function": "_check_terminal"}]
    assert _stop(BI.validation_facts, item, text.replace(NODE, "tests/x.py::other"), native) == "VALIDATION_LOG_NODE_MISMATCH"
    assert _stop(BI.validation_facts, item, text, dict(native, secret_like_output_detected=True)) == \
        "SECRET_MATERIAL_REJECTED"
    assert _stop(BI.validation_facts, dict(item, exit_code=0), text, native) == "VALIDATION_EXIT_CODE_MISMATCH"


# ------------------------------------------------------------------ R005


def test_bounded_comparison_and_accounting():
    cases = ["case-pos", "case-quiet", "case-open"]
    plan = BI.evaluation_plan(cases, RELEASE)
    # predeclared before any scoring; labels are never a triage input
    assert plan["plan_id"] == BI.ident("plan", {k: v for k, v in plan.items() if k != "plan_id"})
    for key in ("cases", "cutoff_release_head_sha", "baseline", "challenger", "falsifier", "held_out",
                "resource_envelope", "rollback_trigger"):
        assert plan[key], key
    assert plan["resource_envelope"]["model_calls"] == 0 and plan["labels"] == "SEPARATE_NEVER_TRIAGE_INPUT"
    assert "labels" not in inspect.signature(BI.triage).parameters
    worlds = {"case-pos": resolved_world(),
              "case-quiet": [log("pass", RELEASE, "PASSED"), status("status", RELEASE, NR.WP_ID),
                             diff("d", OLD, RELEASE, ["docs/x.md"])],
              "case-open": [log("now", RELEASE, "FAILED", frames=FRAMES, codes={"PROTOCOL_EVENT_INVALID"}),
                            source("blob", RELEASE, SPANS), status("status", RELEASE, NR.WP_ID)]}
    routed = {}
    for case in cases:
        found = BI.triage(RELEASE, worlds[case], CONTEXT)["findings"]
        routed[case] = found[0]["kind"] if found else None
    labels = {"case-pos": "UNPINNED_REGRESSION_GUARD", "case-quiet": None, "case-open": "OPEN_DEFECT_FIX"}
    got = BI.evaluate(plan, routed, labels)
    assert got["prior"] == {"cases": 3, "correct": 1, "false_accept": 0, "missed": 2, "proposals": 0, "model_calls": 0,
                            "false_refusal": "NOT_APPLICABLE_NEITHER_ROUTE_EMITS_A_REFUSAL_HERE",
                            "latency": "UNKNOWN_NOT_MEASURED"}
    assert got["challenger"]["correct"] == 3 and got["challenger"]["false_accept"] == 0
    assert got["challenger"]["model_calls"] == 0 and got["challenger"]["latency"] == "UNKNOWN_NOT_MEASURED"
    assert got["falsified"] is False and got["rollback_triggered"] is False
    assert got["interpretation"] == "DEVELOPMENT_FIXTURE_COMPARISON_NOT_AN_IMPROVEMENT_CLAIM"
    assert got["facts_lessons_policy"]["approved_policy"] == "NONE_NO_POLICY_CHANGE"
    # failure case: a wrong proposal is a false accept -> falsified and rollback triggered
    wrong = BI.evaluate(plan, dict(routed, **{"case-quiet": "DIFF_HYGIENE_DEFECT"}), labels)
    assert wrong["challenger"]["false_accept"] == 1 and wrong["falsified"] and wrong["rollback_triggered"]
    # no-change case: a challenger that proposes nothing never beats the prior route
    idle = BI.evaluate(plan, {c: None for c in cases}, labels)
    assert idle["challenger"] == idle["prior"] and idle["falsified"] is True
    # labels outside the predeclared cases, invalid labels or a changed plan refuse (no oracle leakage)
    assert _stop(BI.evaluate, plan, routed, dict(labels, extra=None)) == "LABELS_NOT_PREDECLARED"
    assert _stop(BI.evaluate, plan, routed, dict(labels, **{"case-pos": "ANY"})) == "LABEL_VALUE_INVALID"
    assert _stop(BI.evaluate, dict(plan, cases=cases[:2]), routed, labels) == "PLAN_ID_MISMATCH"
    for bad in ([], ["x"], ["case-pos", "case-pos"], ["case-%02d" % n for n in range(17)]):
        assert _stop(BI.evaluation_plan, bad, RELEASE) == "EVALUATION_CASES_INVALID"


# ------------------------------------------------------------------ R013


def test_original_capability_and_continuity_labels():
    raw = MATRIX.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == MATRIX_SHA256  # the frozen 36-row matrix, never rewritten
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    status = {r["capability_id"]: r["capability_status_at_plan"] for r in rows}
    assert len(status) == 36 and sorted(status) == sorted(BI.CAPABILITY_IDS)
    got = BI.capability(status)
    assert got["total"] == 36 and got["status_changes"] == 0
    for cid, row in got["rows"].items():
        assert row["original_status"] == status[cid] and row["status_change"] == "NONE" and row["upstream_invoked"] is False
        assert row["recommendation"] in ("KEEP", "CONNECT", "ADAPT", "DEFER", "REJECT")
    for cid in ("R3-21", "R3-29"):
        row = got["rows"][cid]
        assert (row["recommendation"], row["owner_disposition"]) == ("KEEP", "PENDING")
        assert row["delta"] == "CONCEPT_ONLY_TAXONOMY_INSPIRATION_NO_RUNTIME_INTEGRATION"
        assert re.fullmatch(r"[0-9a-f]{40}", row["inspection"]["commit"])
        assert re.fullmatch(r"[0-9a-f]{64}", row["inspection"]["inspected_sha256"])
    r325 = got["rows"]["R3-25"]
    assert (r325["recommendation"], r325["owner_disposition"]) == ("ADAPT", "PENDING")
    assert r325["inspection"]["status_vocabulary"] == ["CONNECTING", "CONNECTED", "DISCONNECTED"]
    assert r325["inspection"]["native_relation"] == "RECORDED_OFFLINE_PROJECTION_ONLY_NO_STREAM_CLIENT_NO_PROVIDER_CURRENTNESS"
    assert got["cockpit_sse_is_provider_currentness"] is False
    assert (got["w07_source_rights"], got["lane_b"], got["pr_268"]) == ("OPEN", "SEPARATELY_OWNED_UNTOUCHED",
                                                                       "SEPARATE_UNTOUCHED")
    others = [r for c, r in got["rows"].items() if c not in ("R3-21", "R3-25", "R3-29")]
    assert len(others) == 33 and all(r["delta"] == "UNCHANGED_BY_W10_W11" and r["owner_disposition"] == "UNCHANGED"
                                     for r in others)
    assert all(r["owner_disposition"] != "ACCEPTED" for r in got["rows"].values())  # no fabricated owner disposition
    missing = dict(status)
    missing.pop("R3-25")
    assert _stop(BI.capability, missing) == "CAPABILITY_ROWS_INVALID"
    assert _stop(BI.capability, dict(status, **{"R9-99": "x"})) == "CAPABILITY_ROWS_INVALID"


# ------------------------------------------------------------------ R014


def test_no_authority_or_completion_promotion():
    assert BI.AUTHORITY["human_review_required"] is True and BI.AUTHORITY["advisory_only"] is True
    for key, value in BI.AUTHORITY.items():
        if key not in ("advisory_only", "offline_only", "diagnostic_only", "human_review_required"):
            assert value in (0, False), key
    assert set(BI.CLAIMS.values()) == {False}
    assert "W12_INDEPENDENT_FULL_SYSTEM_ACCEPTANCE_SEPARATELY_GATED" in BI.DEFERRALS
    assert "SIDE27_INTAKE_DECISION_PENDING" in BI.DEFERRALS
    triaged = BI.triage(RELEASE, resolved_world(), CONTEXT)
    proposal = _proposal(triaged)
    assert (proposal["status"], proposal["authorizes"], proposal["applies_changes"]) == (
        "PENDING_SIDE27_REVIEW", "NOTHING", False)
    intake = BI.build_intake(BI.ident("receipt", {}), proposal)
    assert (intake["status"], intake["authorizes"], intake["reviewer"]) == ("PENDING_SIDE27_REVIEW", "NOTHING", None)
    record = BI.inspection_record("B4", "WRITER_MAY_BE_ACTIVE", "0" * 64, 3, True, {})
    assert record["authorizes"] == "NOTHING" and record["allowed_next"].startswith("NONE_REFUSE")
    assert BI.NEXT_ACTION["LAYOUT_UNKNOWN"].startswith("NONE_REFUSE")
    assert BI.check_inspection(record) == record
    assert _stop(BI.check_inspection, dict(record, allowed_next="NATIVE_RESUME")) == "INSPECTION_INVALID"
    core = BI.build_core(code_identity="code:sha256:" + "0" * 64, inputs={}, intent_id=BI.ident("intent", {}), a9=A9,
                         a8=A8, roles=ROLES, items=[], triaged=triaged, proposal=proposal,
                         plan=BI.evaluation_plan(["case-01"], RELEASE), capability_rows={}, sealed_inventory={})
    assert set(core["new_activity"].values()) == {0} and core["claims"] == BI.CLAIMS
    receipt = BI.finalize(core)
    assert receipt["receipt_id"] == BI.ident("receipt", core) and BI.ID_RE["receipt"].fullmatch(receipt["receipt_id"])
    # the pure core imports no I/O, process, network or clock module
    tree = ast.parse((REPO_ROOT / "src" / "data_layer" / "analytical_research" / "bot_improvement.py").read_text(
        encoding="utf-8"))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported <= {"__future__", "collections", "hashlib", "json", "re", "src"}
    # exact scope and evidence plan: 24 paths (revision 2 F01 XL; revision 1 had 18), 14 named nodes that exist,
    # no status promotion anywhere
    spec = json.loads((REPO_ROOT / "docs" / "wp_specs" / BI.WP_ID / "wp_spec.json").read_text(encoding="utf-8"))
    paths = spec["scope"]["required_changed_files"]
    assert len(paths) == 24 == len(set(paths)) and paths == spec["scope"]["allowed_changed_files"]
    assert spec["identity"]["package_size_class"] == "XL" and spec["identity"]["xl_explicit_authorization"] is True
    assert spec["scope"]["max_changed_files"] == 24 and set(spec["scope"]["historical_compatibility_edits"]) <= set(paths)
    items = spec["evidence_plan"]["items"]
    assert [i["requirement_id"] for i in items] == ["R%03d" % n for n in range(1, 15)]
    for i in items:
        rel, name = i["command"].rsplit(" ", 1)[1].split("::")
        assert re.search(r"^def " + name + r"\(", (REPO_ROOT / rel).read_text(encoding="utf-8"), re.M), name
