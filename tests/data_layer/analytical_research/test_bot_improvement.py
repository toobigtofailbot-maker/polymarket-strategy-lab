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


def log(key, head, outcome, *, node=NODE, env="NOT_APPLICABLE", frames=(), codes=(), origin="LOCAL_COMMAND",
        pin_skip=True):
    return {"item_key": key, "kind": "VALIDATION_LOG", "subject": node, "head_sha": head, "environment": env,
            "origin": origin,
            "facts": {"outcome": outcome, "native_status": outcome.lower(), "pass_count": int(outcome == "PASSED"),
                      "fail_count": int(outcome == "FAILED"), "error_count": 0, "skipped": int(outcome == "SKIPPED"),
                      "frames": [{"path": p, "line": n, "function": f} for p, n, f in frames],
                      "pin_only_skip": outcome == "SKIPPED" and pin_skip, "stop_codes": sorted(codes)}}


def source(key, head, functions, path=NATIVE, raw=None):
    return {"item_key": key, "kind": "SOURCE_SNAPSHOT", "subject": path, "head_sha": head, "environment": "NOT_APPLICABLE",
            "raw_sha256": raw or hashlib.sha256(key.encode()).hexdigest(),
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
REG_FILE, REG_OLD, REG_NEW = REG.split("::")[0], (("test_regression", 1, 9, {"OTHER_CODE"}),), (
    ("test_regression", 1, 12, {"OTHER_CODE", "PROTOCOL_EVENT_INVALID"}), ("test_neighbour", 20, 30, {"OTHER_CODE"}))


def resolved_world() -> list:
    """A historical failure, the exact fail -> release diff and both exact blobs, the same node passing at the release
    in the same environment, the fix's precise regression node (which newly spells the localized code) skipped without
    the pin, the blast radius and a status snapshot."""
    return [log("hist", OLD, "FAILED", frames=FRAMES, codes={"PROTOCOL_EVENT_INVALID"}),
            log("pass", RELEASE, "PASSED"), log("unpinned", RELEASE, "SKIPPED", node=REG, env="PIN_ABSENT"),
            diff("fix", OLD, RELEASE, [NATIVE, REG_FILE]), source("blob", OLD, SPANS),
            source("blob-release", RELEASE, SPANS), source("test-old", OLD, REG_OLD, REG_FILE),
            source("test-release", RELEASE, REG_NEW, REG_FILE), blast("blast", RELEASE, [TEST]), status("status", RELEASE, NR.WP_ID)]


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
    assert finding["baseline"] == {"observed": "PRECISE_REGRESSION_NODES_AT_RELEASE_WITHOUT_PIN", "skipped": 1, "passed": 0}
    assert triaged["lanes"]["EFFICIENCY"]["results"] == [{"outcome": "REQUEST_FOR_EVIDENCE",
                                                          "reason": "LATENCY_AND_COST_NOT_OBSERVED"}]
    assert triaged["lanes"]["RECURRING_FAILURES"]["results"][0]["reason"] == "KNOWN_RESOLVED_PRESERVED"
    # deterministic and order-independent: the same evidence in any order yields the same triage bytes
    shuffled = copy.deepcopy(world)
    random.Random(7).shuffle(shuffled)
    assert BI.sha_json(BI.triage(RELEASE, shuffled, CONTEXT)) == BI.sha_json(triaged)
    # deduplication: the same root cause failing at two heads is one finding with recurrence 2 (evidence merged)
    twice = world + [log("hist2", "d" * 40, "FAILED", frames=FRAMES, codes={"PROTOCOL_EVENT_INVALID"}),
                     source("blob2", "d" * 40, SPANS), diff("fix2", "d" * 40, RELEASE, [NATIVE, REG_FILE]),
                     source("test-old2", "d" * 40, REG_OLD, REG_FILE)]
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
    # F4: a resolution needs the same node, environment and origin passing at the exact head of a fail -> pass diff that
    # lists the localized file, with both exact blobs and a changed one; every gap is unknown, never a guess
    def with_(key, *new):
        return [i for i in resolved_world() if i["item_key"] != key] + list(new)

    def results(triaged, lane):
        return [r["reason"] for r in triaged["lanes"][lane]["results"]]
    old = "e" * 40
    for name, items in (
            ("fix head is not the passing head", with_("fix", diff("fix", OLD, FIX, [NATIVE, REG_FILE]))),
            ("no diff", with_("fix")),
            ("diff misses the localized file", with_("fix", diff("fix", OLD, RELEASE, [REG_FILE]))),
            ("diff from another head", with_("fix", diff("fix", FIX, RELEASE, [NATIVE, REG_FILE]))),
            ("environment differs", with_("pass", log("pass", RELEASE, "PASSED", env="PIN_PRESENT"))),
            ("origin differs", with_("pass", log("pass", RELEASE, "PASSED", origin="HOSTED_RUN"))),
            ("another node passes", with_("pass", log("pass", RELEASE, "PASSED", node="probe/test_probe.py::other"))),
            ("older pass", with_("pass", log("pass", old, "PASSED"), source("blob-old", old, SPANS))),
            ("skip is not a pass", with_("pass", log("pass", RELEASE, "SKIPPED"))),
            ("no blob at the passing head", with_("blob-release")),
            ("blob unchanged", with_("blob-release", source(
                "blob-release", RELEASE, SPANS, raw=hashlib.sha256(b"blob").hexdigest()))),
            ("release contradicts", resolved_world() + [log("pass2", RELEASE, "FAILED", env="PIN_ABSENT")]),
            ("release contradicts in place", resolved_world() + [log("pass2", RELEASE, "FAILED")]),
            ("release unknown", resolved_world() + [log("pass2", RELEASE, "UNKNOWN", env="PIN_PRESENT")])):
        out = BI.triage(RELEASE, items, CONTEXT)
        assert [r["status"] for r in out["resolutions"].values()] == ["HISTORICAL_UNRESOLVED_UNKNOWN"], name
        assert "RESOLUTION_EVIDENCE_MISSING" in results(out, "RECURRING_FAILURES"), name
        assert out["findings"] == [] and "KNOWN_RESOLVED_PRESERVED" not in results(out, "RECURRING_FAILURES"), name
    # one of two failing heads without its own proof keeps the whole root cause unresolved
    out = BI.triage(RELEASE, [i for i in twice if i["item_key"] != "fix2"], CONTEXT)
    assert out["findings"] == [] and "RESOLUTION_EVIDENCE_MISSING" in results(out, "RECURRING_FAILURES")
    # proven at an earlier head only: historical, distinguishable, and no statement about the release
    earlier = [i for i in with_("pass", log("pass", FIX, "PASSED"), source("blob-fix", FIX, SPANS))
               if i["item_key"] != "fix"] + [diff("fix", OLD, FIX, [NATIVE, REG_FILE])]
    out = BI.triage(RELEASE, earlier, CONTEXT)
    assert [r["status"] for r in out["resolutions"].values()] == ["RESOLVED_HISTORICAL"] and out["findings"] == []
    assert results(out, "RECURRING_FAILURES") == ["RESOLVED_EARLIER_RELEASE_NOT_OBSERVED"]
    for name, extra in (("another environment fails at the passing head", log("pass2", FIX, "FAILED", env="PIN_PRESENT")),
                        ("another environment fails at the release", log("pass2", RELEASE, "FAILED", env="PIN_PRESENT"))):
        out = BI.triage(RELEASE, earlier + [extra], CONTEXT)
        assert [r["status"] for r in out["resolutions"].values()] == ["HISTORICAL_UNRESOLVED_UNKNOWN"], name
    # coverage: only a proven pass of the precise regression node is coverage, only its pin-only skip is a candidate
    other = REG_FILE + "::test_neighbour"
    for name, items, reason in (
            ("failed", with_("unpinned", log("unpinned", RELEASE, "FAILED", node=REG, env="PIN_ABSENT")),
             "UNPINNED_REGRESSION_NOT_PROVEN"),
            ("unknown", with_("unpinned", log("unpinned", RELEASE, "UNKNOWN", node=REG, env="PIN_ABSENT")),
             "UNPINNED_REGRESSION_NOT_PROVEN"),
            ("mixed", resolved_world() + [log("unpinned2", RELEASE, "PASSED", node=REG, env="PIN_ABSENT")],
             "UNPINNED_REGRESSION_NOT_PROVEN"),
            ("absent", with_("unpinned"), "UNPINNED_REGRESSION_NODE_NOT_OBSERVED"),
            ("pinned only", with_("unpinned", log("unpinned", RELEASE, "PASSED", node=REG, env="PIN_PRESENT")),
             "UNPINNED_REGRESSION_NODE_NOT_OBSERVED"),
            ("older regression run", with_("unpinned", log("unpinned", FIX, "PASSED", node=REG, env="PIN_ABSENT")),
             "UNPINNED_REGRESSION_NODE_NOT_OBSERVED"),
            ("another test of the changed file", with_("unpinned", log("unpinned", RELEASE, "PASSED", node=other,
                                                                       env="PIN_ABSENT")),
             "UNPINNED_REGRESSION_NODE_NOT_OBSERVED"),
            ("code not newly spelled", with_("test-old", source("test-old", OLD, REG_NEW, REG_FILE)),
             "UNPINNED_REGRESSION_NODE_NOT_OBSERVED"),
            ("no historical test blob", with_("test-old"), "UNPINNED_REGRESSION_NODE_NOT_OBSERVED"),
            ("test file not in the diff", with_("fix", diff("fix", OLD, RELEASE, [NATIVE])),
             "UNPINNED_REGRESSION_NODE_NOT_OBSERVED"),
            ("skip for another reason", with_("unpinned", log("unpinned", RELEASE, "SKIPPED", node=REG, env="PIN_ABSENT",
                                                              pin_skip=False)),
             "UNPINNED_SKIP_REASON_NOT_PIN_ABSENCE"),
            ("no target at the release", with_("blast", blast("blast", OLD, [TEST])),
             "UNPINNED_TEST_TARGET_NOT_ESTABLISHED"),
            ("matching pass", with_("unpinned", log("unpinned", RELEASE, "PASSED", node=REG, env="PIN_ABSENT")),
             "RESOLVED_DEFECT_GUARDED_WITHOUT_PIN")):
        out = BI.triage(RELEASE, items, CONTEXT)
        assert results(out, "QUALITY_REGRESSION") == [reason] and out["findings"] == [], name
        assert (out["lanes"]["QUALITY_REGRESSION"]["outcome"] == "NO_CHANGE") == (name == "matching pass"), name
    # WP36 is orientation only: a legitimate different WP and the unconditional stale warning are requests, not defects
    for latest, warning in (("WP170", False), ("WP170", True), ("UNKNOWN", True), ("S10-OTHER-WP-01", True)):
        snap = status("status", RELEASE, latest)
        snap["facts"]["stale_warning"] = warning
        stale = BI.triage(RELEASE, with_("status", snap), CONTEXT)
        assert [f["kind"] for f in stale["findings"]] == ["UNPINNED_REGRESSION_GUARD"]
        assert {"outcome": "REQUEST_FOR_EVIDENCE", "reason": "ORIENTATION_ONLY_NO_COMPARABLE_REPO_TRUTH"} in stale[
            "lanes"]["INTEGRATION_GAPS"]["results"]
    stale = BI.triage(RELEASE, with_("status", status("status", OLD, NR.WP_ID)), CONTEXT)
    assert "STATUS_SNAPSHOT_AT_RELEASE_MISSING" in results(stale, "INTEGRATION_GAPS")
    assert "ORIENTATION_HELPER_STALE" not in BI.FINDING_KINDS
    # diff hygiene at the release is its own lane (an older range is a request); protected changes are refused
    past = BI.triage(RELEASE, quiet + [diff("old", OLD, FIX, ["src/x.py"], check=2)], CONTEXT)
    assert past["findings"] == [] and "DIFF_CHECK_ERRORS_NOT_AT_RELEASE" in results(past, "ARCHITECTURE_DEBT")
    debt = BI.triage(RELEASE, world + [diff("bad", OLD, RELEASE, ["src/x.py"], protected=1, check=2)], CONTEXT)
    assert debt["lanes"]["ARCHITECTURE_DEBT"]["outcome"] == "REFUSAL"
    assert "DIFF_HYGIENE_DEFECT" in [f["kind"] for f in debt["findings"]]
    # the core has no route from free text: every reason is a closed code
    for t in (triaged, none, empty, stale, debt):
        assert all(re.fullmatch(r"[A-Z][A-Z0-9_]+", r["reason"]) for v in t["lanes"].values() for r in v["results"])
    # validation_facts: closed derivative only; a foreign node or a secret-bearing summary refuses
    native = {"secret_like_output_detected": False, "status": "failed", "pass_count": 0, "fail_count": 1,
              "error_count": 0}
    skipped = dict(native, status="unknown", fail_count=0)
    for reason, pin in (("POLYMARKET_HERMES_PIN_ROOT not set: absent", True), ("no network here", False)):
        text = "SKIPPED [1] tests/x.py:7: " + reason + "\n1 skipped in 0.1s\n"
        facts = BI.validation_facts({"subject": NODE, "exit_code": 0}, text, skipped)
        assert (facts["outcome"], facts["pin_only_skip"]) == ("SKIPPED", pin)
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
    writer = {"basis": "LOCK_PRESENT_WRITER_UNWITNESSED"}
    record = BI.inspection_record("B4", "WRITER_MAY_BE_ACTIVE", "0" * 64, 3, True, writer)
    assert record["authorizes"] == "NOTHING" and record["allowed_next"].startswith("NONE_REFUSE")
    assert BI.NEXT_ACTION["LAYOUT_UNKNOWN"].startswith("NONE_REFUSE")
    assert BI.check_inspection(record, record["inspection_id"]) == record

    def rehashed(value, **over):
        body = {k: v for k, v in dict(value, **over).items() if k != "inspection_id"}
        return dict(body, inspection_id=BI.ident("inspection", body))
    # a self-consistent id proves nothing: every field, invariant and detail is closed (types before any hash)
    torn = BI.inspection_record("B4", "TORN_UNCERTAIN", "1" * 64, 3, False,
                                {"basis": "NATIVE_B4_LOAD_REFUSED", "reason": "JOURNAL_EVENT_INVALID"})
    for name, value, over in (
            ("next", record, {"allowed_next": "NATIVE_RESUME"}), ("authority", record, {"authorizes": "NATIVE_RESUME"}),
            ("death", record, {"death_witness": "LOCK_OLD"}), ("lock", record, {"lock_present": False}),
            ("lock-torn", torn, {"lock_present": True}), ("wp", torn, {"wp_id": "OTHER"}), ("kind", torn, {"kind": "B9"}),
            ("schema", torn, {"schema_id": "v2"}), ("files", torn, {"target_files": -1}), ("bool", torn, {"target_files": True}),
            ("sha", torn, {"target_inventory_sha256": "X" * 64}), ("extra", torn, {"note": 1}),
            ("detail", torn, {"detail": {}}), ("detail-extra", torn, {"detail": dict(torn["detail"], note=1)}),
            ("torn-code", torn, {"detail": {"basis": "NATIVE_B4_LOAD_REFUSED", "reason": "PLAN_MISMATCH"}}),
            ("claimed", torn, {"classification": "SEALED_VERIFIED", "allowed_next": "NONE_SEALED"}),
            ("torn-a9", torn, {"kind": "A9"}), ("b4-quarantined", torn, {
                "classification": "QUARANTINED", "detail": {"basis": "DURABLE_QUARANTINE_RECORD"}})):
        forged = rehashed(value, **over)
        assert _stop(BI.check_inspection, forged, forged["inspection_id"]) == "INSPECTION_INVALID", name
    for key in sorted(BI.INSPECTION_KEYS):
        for bad in ({}, [], [{}], None, 1.5, float("inf"), "\ud800", {"a": [1]}):
            value = dict(torn, **{key: bad})
            assert _stop(BI.check_inspection, value, torn["inspection_id"]) == "INSPECTION_INVALID", (key, bad)
    assert _stop(BI.check_inspection, torn, record["inspection_id"]) == "INSPECTION_MISMATCH"
    assert _stop(BI.check_inspection, torn, None) == "INSPECTION_MISMATCH"
    assert _stop(BI.inspection_record, "B4", {}, "0" * 64, 1, True, writer) == "INSPECTION_INVALID"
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


def test_diff_evidence_survives_a_growing_repository() -> None:
    """The failing head is fixed and the release moves on: at 201 changed files the improvement role lost its evidence."""
    item = {"range_base_sha": "a" * 40, "head_sha": "b" * 40}

    def facts(count: int) -> dict:
        files = [f"src/m{i:04d}.py" for i in range(count)]
        return BI.diff_facts(item, {"summary_schema_version": "1.0", "base": "a" * 12, "head": "b" * 12, "changed_files_by_status": {"added": files}, "counts": {"added": count},
                                    "total_changed_files": count, "protected_path_hits": [], "diff_check_errors": [], "dependency_lock_changes": []})
    for count in (1, 200, 201, 2000):
        assert len(facts(count)["changed_files"]) == count
    with pytest.raises(Exception, match="DIFF_FIELDS_INVALID"):
        facts(2001)
