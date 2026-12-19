"""R007 and the pure negatives of the integrated research campaign joins (S10-CAP-INTEGRATED-RESEARCH-QUAL-01)."""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

from src.data_layer.analytical_research import integrated_research_campaign as IC
from src.data_layer.analytical_research import learning_routing as LR

REPO_ROOT = Path(__file__).resolve().parents[3]
MATRIX = REPO_ROOT / "docs/roadmaps/nine_agent_capability_first_20261117/03_FULL_36_CAPABILITY_ADOPTION_MATRIX.csv"
MATRIX_SHA256 = "ecea9023e74f7b97f0c6386ef00d9fc0ec57ef4919f70f3df432d2f5e529dedd"
TARGET = {"market_id": "market:polymarket:1", "candidate_id": "alphacandidate:sha256:" + "a" * 64,
          "hypothesis_family_id": "alphafamily:sha256:" + "b" * 64, "rule_sha256": "c" * 64}


def pytest_generate_tests(metafunc):
    """Both frozen campaign test files share one basename; releasing the collected name lets pytest import the other."""
    sys.modules.pop(metafunc.module.__name__, None)


def stop_code(fn, *args, **kwargs) -> str:
    with pytest.raises(IC.CampaignStop) as caught:
        fn(*args, **kwargs)
    return str(caught.value)


def changed(value: dict, path: str, new) -> dict:
    out = copy.deepcopy(value)
    node, parts = out, path.split(".")
    for part in parts[:-1]:
        node = node[part]
    if new is KeyError:
        del node[parts[-1]]
    else:
        node[parts[-1]] = new
    return out


def matrix() -> list:
    raw = MATRIX.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == MATRIX_SHA256
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"), newline="")))


def campaign_doc(**over) -> dict:
    return dict({"schema_id": IC.CAMPAIGN_SCHEMA, "campaign_label": "w15-synthetic", "route": "FULL_SHARED_CASE",
                 "rights": {"corpus_class": "SANITIZED_SYNTHETIC", "owner_grant_reference": None,
                            "statement": "Synthetic fixture text written for this test; no third-party rights."},
                 "discovery": {"prior_as_of": "2026-06-01T00:00:03Z", "analysis_temporal_mode": "CURRENT_BUILD_ANALYSIS",
                               "alpha_memory_temporal_posture": "CURRENT_REGISTRY_BUILD_TIME_ONLY"}}, **over)


def protocol_doc(target: dict) -> dict:
    return {"schema_id": IC.PROTOCOL_SCHEMA, "authorization": "SEPARATE_OWNER_GRANT_REQUIRED",
            "target": {k: target[k] for k in TARGET},
            "cohort": {"selection_rule": "Every market the frozen discovery policy selects in the capture window.",
                       "event_group_key": "event_id", "min_independent_events": 200, "exclusions": ["crypto"]},
            "split": {"development_end": "2027-03-01T00:00:00Z", "embargo_seconds": 604800,
                      "holdout_start": "2027-03-08T00:00:00Z", "holdout_end": "2027-06-08T00:00:00Z"},
            "capture": {"sources": [{"source": "public venue metadata and books", "rights_basis": "owner grant pending"}],
                        "window_start": "2027-01-01T00:00:00Z", "window_end": "2027-06-30T00:00:00Z", "cadence_seconds": 300,
                        "max_requests": 50000},
            "thresholds": {"min_net_edge_per_share": "0.01", "max_brier_minus_market": "0", "confidence_level": "0.95"},
            "costs": {"operating_usd_per_trade": None, "provider_usd_per_decision": None},
            "adverse_slippage_per_share": ["0.01", "0.03"], "capacity": {"min_shares": "10", "max_notional_usd": "100"},
            "stop": {"max_capture_failures": 5, "no_trade_on": list(IC.NO_TRADE_CODES)}}


CAMPAIGN = {"as_of": "2026-06-01T12:00:00Z", "grounding_receipt_id": "srcground:sha256:" + "d" * 64,
            "discovery": {"target": TARGET}, "forecast": {"case_id": "t"},
            "rights": {"corpus_class": "SANITIZED_SYNTHETIC"}}


# ------------------------------------------------------------------ R007


def observed(**calls) -> dict:
    base = {k: ("FIXTURE", g[0], 1) for k, g in IC.BASELINE.items() if g[0] in IC._LINKED}
    return {"calls": {**base, **calls}, "recorded_not_invoked": ["R3-09", "R3-15"]}


def test_integrated_all_36_dispositions():
    from tests.tools.alpha import test_full_system_integration_acceptance as W12
    rows = matrix()
    assert set(IC.BASELINE) == set(LR.CAPABILITY_IDS) == set(W12.DISPOSITIONS) and len(IC.BASELINE) == 36
    assert {k: v[:2] for k, v in IC.BASELINE.items()} == {k: (v[0], v[4]) for k, v in W12.DISPOSITIONS.items()}
    done = IC.dispositions(rows, observed(**{"R3-27": ("DISCOVERY", IC._NATIVE, 1)}))
    by_id = {r["capability_id"]: r for r in done["rows"]}
    assert done["total"] == len(by_id) == 36 and done["owner_accepted"] == 0
    assert done["change_counts"] == {"CONNECTED_BY_THIS_PACKAGE": 1, "REOBSERVED": 16, "UNCHANGED_OPEN": 19}
    assert by_id["R3-27"]["change"] == "CONNECTED_BY_THIS_PACKAGE" and "orientation stays unproven" in by_id["R3-27"]["missing_evidence"]
    for row in done["rows"]:  # every open row names its exact evidence and its exact decision, and nothing is accepted
        frozen = next(m for m in rows if m["capability_id"] == row["capability_id"])
        assert row["status_at_plan"] == frozen["capability_status_at_plan"] and row["pinned_commit"] == frozen["pinned_commit"]
        assert row["missing_evidence"] and row["owner_decision_required"].split(":")[0].split("_")[0] in ("DECIDE", "WAIT")
        assert (row["owner_disposition"], row["operational_status"]) == ("PENDING", "NOT_OPERATIONALLY_ACCEPTED")
    assert {k for k, r in by_id.items() if r["owner_decision_required"].startswith("DECIDE_W07")} == {"R3-09", "R3-09-BOOK_GAPS"}
    assert {k for k, r in by_id.items() if r["baseline_grade"] == "LANE_B_SEPARATE"} == {"R3-15", "R3-16", "R3-17", "R3-26"}
    assert (done["w07"], done["lane_b"], done["pr_268"]) == ("SEPARATE_OPEN", "SEPARATELY_OWNED_UNTOUCHED", "SEPARATE_UNTOUCHED")
    # a run that did not observe a linked method says so instead of inheriting the baseline
    silent = observed()
    del silent["calls"]["R3-03"]
    assert next(r for r in IC.dispositions(rows, silent)["rows"] if r["capability_id"] == "R3-03")["change"] == "NOT_OBSERVED_IN_THIS_RUN"
    # missing, duplicate and foreign ids; unsupported upgrades; a zero-call "observation"
    for bad in (rows[:-1], rows[:-1] + [rows[0]], rows + [rows[0]]):
        assert stop_code(IC.dispositions, bad, observed()) == "CAPABILITY_ID_SET_INVALID"
    assert stop_code(IC.dispositions, rows, observed(**{"R3-99": ("X", IC._UP, 1)})) == "CAPABILITY_ID_SET_INVALID"
    for key, call in (("R3-07", ("X", IC._UP, 1)), ("R3-15", ("X", IC._NATIVE, 1)), ("R3-27", ("X", IC._UP, 1)),
                      ("R3-03", ("X", IC._UP, 0)), ("R3-02", ("X", IC._UP, 3)), ("R3-23", ("X", IC._UP, True))):
        assert stop_code(IC.dispositions, rows, observed(**{key: call})) == "CAPABILITY_GRADE_NOT_SUPPORTED", key


# ------------------------------------------------------------------ manifest, rights and no outcome


def test_campaign_manifest_rights_and_outcome_refusals():
    doc = campaign_doc()
    assert IC.validate_campaign(doc) is doc
    real = changed(changed(doc, "rights.corpus_class", "LOCAL_REAL_PIT"), "rights.owner_grant_reference", "owner grant 2027-01")
    assert IC.validate_campaign(real) is real
    for path, new, code in (
            ("schema_id", "v0", "CAMPAIGN_FIELDS_INVALID"), ("campaign_label", "../x", "CAMPAIGN_FIELDS_INVALID"),
            ("rights", None, "RIGHTS_NOT_CLEARED"), ("rights.statement", " ", "RIGHTS_NOT_CLEARED"),
            ("rights.corpus_class", "PUBLIC", "RIGHTS_NOT_CLEARED"), ("rights.corpus_class", "LOCAL_REAL_PIT", "RIGHTS_NOT_CLEARED"),
            ("rights.owner_grant_reference", "self", "RIGHTS_NOT_CLEARED"), ("rights.statement", KeyError, "RIGHTS_NOT_CLEARED"),
            ("discovery.prior_as_of", KeyError, "CAMPAIGN_FIELDS_INVALID"), ("route", "EVERYTHING", "CAMPAIGN_ROUTE_INVALID"),
            ("route", ["FULL_SHARED_CASE"], "CAMPAIGN_ROUTE_INVALID")):
        assert stop_code(IC.validate_campaign, changed(doc, path, new)) == code, path
    rights, cases = doc["rights"], {"corpus_class": "SANITIZED_SYNTHETIC", "targets": [{"outcome": None}]}
    IC.require_prospective(cases, rights)
    for bad, code in ((dict(cases, corpus_class="LOCAL_REAL_PIT"), "RIGHTS_CORPUS_MISMATCH"),
                      (dict(cases, targets=[{"outcome": {"label": "Yes"}}]), "FUTURE_OUTCOME_IN_CAMPAIGN"),
                      (dict(cases, targets=[{}]), "FUTURE_OUTCOME_IN_CAMPAIGN"), (dict(cases, targets=None), "FORECAST_CASES_INVALID")):
        assert stop_code(IC.require_prospective, bad, rights) == code


# ------------------------------------------------------------------ prospective protocol


def test_prospective_protocol_negative_matrix():
    good = protocol_doc(TARGET)
    assert IC.validate_protocol(good, CAMPAIGN) is good
    for path, new, code in (
            ("schema_id", "x", "PROTOCOL_FIELDS_INVALID"), ("stop", KeyError, "PROTOCOL_FIELDS_INVALID"),
            ("authorization", "APPROVED", "PROTOCOL_AUTHORITY_INVALID"),
            ("target.market_id", "market:polymarket:2", "PROTOCOL_TARGET_MISMATCH"),
            ("target.rule_sha256", "e" * 64, "PROTOCOL_TARGET_MISMATCH"),
            ("cohort.min_independent_events", 5, "PROTOCOL_COHORT_INVALID"), ("cohort.min_independent_events", True, "PROTOCOL_COHORT_INVALID"),
            ("cohort.event_group_key", "market_id", "PROTOCOL_COHORT_INVALID"), ("cohort.selection_rule", "", "PROTOCOL_COHORT_INVALID"),
            ("split.holdout_start", "2027-03-02T00:00:00Z", "PROTOCOL_SPLIT_INVALID"),
            ("split.holdout_end", "2027-03-08T00:00:00Z", "PROTOCOL_SPLIT_INVALID"), ("split.embargo_seconds", 0, "PROTOCOL_SPLIT_INVALID"),
            ("split.holdout_end", "2027-02-30T00:00:00Z", "TIMESTAMP_INVALID"), ("split.holdout_end", "tomorrow", "TIMESTAMP_INVALID"),
            ("capture.sources", [], "PROTOCOL_RIGHTS_MISSING"),
            ("capture.sources", [{"source": "x", "rights_basis": ""}], "PROTOCOL_RIGHTS_MISSING"),
            ("capture.window_end", "2027-05-01T00:00:00Z", "PROTOCOL_CAPTURE_INVALID"),
            ("capture.window_start", "2027-03-01T00:00:00Z", "PROTOCOL_CAPTURE_INVALID"), ("capture.max_requests", 0, "PROTOCOL_CAPTURE_INVALID"),
            ("thresholds.min_net_edge_per_share", "0", "PROTOCOL_THRESHOLD_INVALID"),
            ("thresholds.min_net_edge_per_share", 0.01, "PROTOCOL_THRESHOLD_INVALID"),
            ("thresholds.max_brier_minus_market", "0.1", "PROTOCOL_THRESHOLD_INVALID"),
            ("thresholds.confidence_level", "0.5", "PROTOCOL_THRESHOLD_INVALID"), ("thresholds.confidence_level", "NaN", "PROTOCOL_THRESHOLD_INVALID"),
            ("costs.operating_usd_per_trade", "-1", "PROTOCOL_COST_INVALID"), ("costs.provider_usd_per_decision", KeyError, "PROTOCOL_COST_INVALID"),
            ("adverse_slippage_per_share", [], "PROTOCOL_ADVERSE_CASES_MISSING"), ("adverse_slippage_per_share", ["0"], "PROTOCOL_ADVERSE_CASES_MISSING"),
            ("capacity.min_shares", "0", "PROTOCOL_CAPACITY_INVALID"), ("stop.no_trade_on", ["EVIDENCE_STALE"], "PROTOCOL_STOP_INVALID"),
            ("stop.max_capture_failures", 0, "PROTOCOL_STOP_INVALID")):
        assert stop_code(IC.validate_protocol, changed(good, path, new), CAMPAIGN) == code, (path, new)
    for as_of in ("2027-01-01T00:00:00Z", "2027-04-01T00:00:00Z"):  # a window that already opened is not prospective
        assert stop_code(IC.validate_protocol, good, dict(CAMPAIGN, as_of=as_of)) == "PROTOCOL_NOT_PROSPECTIVE"


# ------------------------------------------------------------------ economics


def b3_core(**mechanics) -> dict:
    facts = {"best_bid": "0.38", "best_ask": "0.4", "spread": "0.02", "weighted_execution_price": "0.4", "slippage_per_share": "0",
             "fee_upper_bound_usd": "0.048", "visible_fill_shares": "10", "price_bound_capacity_shares": "50", "fill_ratio": "1"}
    facts.update(mechanics)
    return {"b2_lineage": {"selected": {"leg": {"side": "YES"}}},
            "point_mechanics": {"status": "FEASIBLE", "fee_exactness": "CONSERVATIVE_5DP_UPPER_BOUND",
                                "mechanics": {k: {"value": v} for k, v in facts.items()},
                                "frozen_unknowns": {"adverse_selection_cost": None, "client_latency_ns": None}},
            "replay_diagnostic": {"status": "NOT_SUPPLIED", "window": None, "assessment": None, "wp173": None}}


METHODS = {"base": {"p_yes": "0.5", "lineage": "EXOGENOUS"}, "market": {"p_yes": "0.9", "lineage": "MARKET_PRICE"},
           "prior": {"p_yes": None, "lineage": "EXOGENOUS"}}


def forecast_core() -> dict:
    return {"wp170": {"status": "DIAGNOSTIC_ONLY_EXPERIMENT_UNBOUND", "experiment_id": None, "split_assignment_id": None, "membership": None},
            "targets": [{"event_group": "e1", "status": "SELECTED"}, {"event_group": "e1", "status": "SELECTED"},
                        {"event_group": "e2", "status": "REFUSED"}],
            "score_status": "DIAGNOSTIC_ONLY", "forecasts": {"t": {"methods": METHODS}}}


def test_net_edge_units_and_unknown_dominance():
    known = changed(changed(protocol_doc(TARGET), "costs.operating_usd_per_trade", "0.10"), "costs.provider_usd_per_decision", "0.02")
    edges = IC.net_edges(METHODS, b3_core(), known)
    # 0.5 - 0.4 = 0.1 gross; (0.048 + 0.10 + 0.02) USDC / 10 shares = 0.0168; adverse 0.01 and 0.03
    assert edges["base"] == {"independent_of_market": True, "gross": "0.1", "net": "0.0832", "adverse": ["0.0732", "0.0532"],
                             "verdict": "ABOVE_THRESHOLD_DIAGNOSTIC_ONLY"}
    assert edges["prior"]["verdict"] == "UNKNOWN_FORECAST_ABSTAINED" and edges["market"]["independent_of_market"] is False
    no_side = b3_core()
    no_side["b2_lineage"]["selected"]["leg"]["side"] = "NO"
    assert IC.net_edges(METHODS, no_side, known)["market"]["gross"] == "-0.3"
    for doc, b3, verdict in ((protocol_doc(TARGET), b3_core(), "UNKNOWN_COST"), (known, b3_core(fee_upper_bound_usd=None), "UNKNOWN_EXECUTION"),
                             (known, b3_core(weighted_execution_price=None), "UNKNOWN_EXECUTION"),
                             (known, b3_core(visible_fill_shares="0"), "UNKNOWN_EXECUTION"),
                             (known, b3_core(weighted_execution_price="0.48"), "NO_TRADE_ADVERSE_NET_EDGE"),
                             # net 0.0332: the 0.01 stress still clears the threshold, the 0.03 stress does not
                             (known, b3_core(weighted_execution_price="0.45"), "NO_TRADE_ADVERSE_NET_EDGE")):
        assert IC.net_edges(METHODS, b3, doc)["base"]["verdict"] == verdict
    infeasible = b3_core()
    infeasible["point_mechanics"]["status"] = "REFUSED"
    assert IC.net_edges(METHODS, infeasible, known)["base"]["verdict"] == "UNKNOWN_EXECUTION"


def test_economics_blockers_never_qualify():
    doc = protocol_doc(TARGET)
    result = IC.economics(CAMPAIGN, forecast_core(), b3_core(), doc)
    assert result["independent_events"] == 1 and result["decision"] == "NOT_QUALIFIED" and result["qualification_claim"] is False
    assert {"EVIDENCE_IS_SYNTHETIC", "WP170_EXPERIMENT_UNBOUND", "SAMPLE_INSUFFICIENT", "OPERATING_COST_UNKNOWN", "BOOK_CONTINUITY_UNPROVEN",
            "WP173_ADMISSION_ABSENT", "UNKNOWN_ADVERSE_SELECTION_COST", "NO_INDEPENDENT_NET_EDGE_ABOVE_THRESHOLD",
            "PROSPECTIVE_PROTOCOL_NOT_EXECUTED"} <= set(result["blockers"])
    assert "SPREAD_UNKNOWN" in IC.economics(CAMPAIGN, forecast_core(), b3_core(spread=None), doc)["blockers"]
    assert "CAPACITY_BELOW_PROTOCOL" in IC.economics(CAMPAIGN, forecast_core(), b3_core(price_bound_capacity_shares="9"), doc)["blockers"]
    assert "NOTIONAL_UNKNOWN_OR_ABOVE_PROTOCOL" not in result["blockers"]
    for b3, cap in ((b3_core(), "3.99"), (b3_core(weighted_execution_price=None), "100")):  # 10 shares at 0.4 pay 4 USDC
        assert "NOTIONAL_UNKNOWN_OR_ABOVE_PROTOCOL" in IC.economics(
            CAMPAIGN, forecast_core(), b3, changed(doc, "capacity.max_notional_usd", cap))["blockers"]
    without = IC.economics(CAMPAIGN, forecast_core(), None, doc)
    assert "EXECUTION_ECONOMICS_NOT_SUPPLIED" in without["blockers"] and without["execution"] is None
    # even perfect-looking inputs stay unqualified: the prospective study has not run
    perfect = changed(CAMPAIGN, "rights.corpus_class", "LOCAL_REAL_PIT")
    assert "PROSPECTIVE_PROTOCOL_NOT_EXECUTED" in IC.economics(perfect, forecast_core(), b3_core(), doc)["blockers"]


# ------------------------------------------------------------------ advisory specialist join


def specialist(real: bool = True) -> dict:
    mode = "PROTECTED_CUSTODY_REAL" if real else "PROTECTED_CUSTODY_SYNTHETIC"
    receipt = {"receipt_id": "hermescustodyrealreceipt:sha256:" + "1" * 64, "core": {
        "mode": mode, "best_cold_grade": "CONSISTENT_AS_RECORDED", "grounding_receipt_id": CAMPAIGN["grounding_receipt_id"],
        "evidence_class": "X", "acceptance_status": "PENDING", "provider_invocations": 2, "cost": "UNKNOWN",
        "episode_id": "alphaepisode:sha256:" + "2" * 64, "witness_id": "w", "custody": {"rubric_commitment": "sha256:" + "3" * 64}}}
    return {"checked": {"status": "CONSISTENT_AS_RECORDED", "receipt_id": receipt["receipt_id"], "mode": mode, "limits": ["L"]},
            "receipt": receipt, "plan": {"source_commit": "9" * 40}, "campaign": CAMPAIGN, "real": real, "release": "9" * 40,
            "case": {"hypothesis_family_id": TARGET["hypothesis_family_id"], "question": {
                "market_id": TARGET["market_id"], "candidate_id": TARGET["candidate_id"], "rule_sha256": TARGET["rule_sha256"],
                "source_cutoff": CAMPAIGN["as_of"]}}, "acceptance": None, "acceptance_id": None}


def test_specialist_join_stays_advisory():
    joined = IC.join_specialist(**specialist())
    assert joined["independent_acceptance"] == IC.SPECIALIST_PENDING == "REAL_SPECIALIST_ACCEPTANCE_PENDING"
    assert joined["operational_acceptance"] is False and joined["acceptance_authenticated"] is False
    assert IC.join_specialist(**specialist(real=False))["independent_acceptance"] == "SYNTHETIC_SEAM_ONLY"
    for path, new, code in (
            ("release", None, "EXPECTED_RELEASE_MISSING"), ("release", "main", "EXPECTED_RELEASE_MISSING"),
            ("release", "8" * 40, "SPECIALIST_RELEASE_MISMATCH"), ("checked.status", "TAMPER_DETECTED", "SPECIALIST_RECEIPT_NOT_CONSISTENT"),
            ("checked.status", "ACCEPTED", "SPECIALIST_RECEIPT_NOT_CONSISTENT"), ("checked.receipt_id", None, "SPECIALIST_RECEIPT_NOT_CONSISTENT"),
            ("receipt.core.best_cold_grade", "PROVEN", "SPECIALIST_GRADE_UNKNOWN"),
            ("receipt.core.mode", "PROTECTED_CUSTODY_SYNTHETIC", "SPECIALIST_GRADE_UNKNOWN"),
            ("receipt.core.grounding_receipt_id", "srcground:sha256:" + "0" * 64, "SPECIALIST_GROUNDING_MISMATCH"),
            ("case.question.market_id", "market:polymarket:2", "SPECIALIST_QUESTION_MISMATCH"),
            ("case.question.rule_sha256", "0" * 64, "SPECIALIST_QUESTION_MISMATCH"),
            ("case.hypothesis_family_id", "other", "SPECIALIST_QUESTION_MISMATCH"),
            ("case.question.source_cutoff", "2026-06-01T12:00:01Z", "SPECIALIST_CUTOFF_MISMATCH")):
        assert stop_code(IC.join_specialist, **changed(specialist(), path, new)) == code, path
    receipt = specialist()["receipt"]
    accepted = {"schema_id": IC.ACCEPTANCE_SCHEMA, "receipt_id": receipt["receipt_id"], "reviewer": "SIDE27", "decision": "ACCEPTED",
                "rubric_commitment": receipt["core"]["custody"]["rubric_commitment"]}

    def with_acceptance(record, anchor=None, real=True):
        return dict(specialist(real), acceptance=record, acceptance_id=anchor or IC.sha_json(record))
    assert IC.join_specialist(**with_acceptance(accepted))["independent_acceptance"] == "INDEPENDENTLY_ACCEPTED_AS_RECORDED"
    rejected = dict(accepted, decision="REJECTED")
    assert IC.join_specialist(**with_acceptance(rejected))["independent_acceptance"] == "INDEPENDENTLY_REJECTED_AS_RECORDED"
    for record, anchor, real, code in (
            (accepted, None, False, "SYNTHETIC_CANNOT_BE_ACCEPTED"), (accepted, "0" * 64, True, "ACCEPTANCE_NOT_BOUND"),
            (dict(accepted, reviewer="CC"), None, True, "ACCEPTANCE_NOT_BOUND"),
            (dict(accepted, rubric_commitment="sha256:" + "0" * 64), None, True, "ACCEPTANCE_NOT_BOUND"),
            (dict(accepted, receipt_id="x"), None, True, "ACCEPTANCE_NOT_BOUND"),
            (dict(accepted, decision="PASS"), None, True, "ACCEPTANCE_INVALID"), (dict(accepted, extra=1), None, True, "ACCEPTANCE_INVALID")):
        assert stop_code(IC.join_specialist, **with_acceptance(record, anchor, real)) == code


# ------------------------------------------------------------------ gates


def facts(**over) -> dict:
    return dict({"roles": 9, "wp170": True, "wp172": True, "wp173": True, "cycles": 2, "proposal": True, "recovery": True,
                 "specialist": IC.SPECIALIST_PENDING, "corpus_class": "SANITIZED_SYNTHETIC", "unlinked": 19}, **over)


def test_gate_ledger_cannot_promote():
    ledger = IC.gate_ledger(**facts())
    passed = {k for k, g in ledger.items() if g["technical"] == "PASS"}
    assert tuple(ledger) == IC.GATES and len(IC.GATES) == 12
    assert passed == {"FORECAST_WP170_INTERFACE", "WP172_WP173_READ_ECONOMICS", "LEARNING_AND_IMPROVEMENT", "COORDINATOR_RECOVERY"}
    for over, lost in (({"wp170": False}, "FORECAST_WP170_INTERFACE"), ({"wp173": False}, "WP172_WP173_READ_ECONOMICS"),
                       ({"cycles": 1}, "LEARNING_AND_IMPROVEMENT"), ({"recovery": False}, "COORDINATOR_RECOVERY")):
        assert {k for k, g in IC.gate_ledger(**facts(**over)).items() if g["technical"] == "PASS"} == passed - {lost}
    # the best facts this package could ever hold still leave the owner and reviewer gates open
    best = IC.gate_ledger(**facts(specialist="INDEPENDENTLY_ACCEPTED_AS_RECORDED", corpus_class="LOCAL_REAL_PIT", unlinked=0))
    assert {"NINE_REAL_ROLES", "RISK_OMS_RECONCILIATION", "SOURCE_RIGHTS", "INDEPENDENT_GOVERNANCE"} <= {
        k for k, g in best.items() if g["technical"] == "INCONCLUSIVE"}
    assert stop_code(IC.gate_ledger, **facts(wp170=1)) == "GATE_FACTS_INVALID"
    rows = IC.dispositions(matrix(), observed())["rows"]
    assert IC.decide(ledger, rows, []) == "INTEGRATION_INCOMPLETE"
    assert stop_code(IC.decide, ledger, rows, ["CC"]) == "EXECUTOR_APPROVAL_REFUSED"
    for over in ({"evidence_class": "OPERATIONAL"}, {"technical": "ACCEPTED"}, {"limit": ""}):
        assert stop_code(IC.decide, dict(ledger, SOURCE_RIGHTS=dict(ledger["SOURCE_RIGHTS"], **over)), rows, []) == "EVIDENCE_PROMOTION_REFUSED"
    assert stop_code(IC.decide, {k: ledger[k] for k in IC.GATES[1:]}, rows, []) == "EVIDENCE_PROMOTION_REFUSED"
    assert stop_code(IC.decide, ledger, [dict(rows[0], owner_disposition="ACCEPTED")] + rows[1:], []) == "OWNER_DISPOSITION_NOT_EXECUTOR_OWNED"


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01 R009


def _linked(tmp_path_factory, tmp_path, monkeypatch) -> dict:
    """Receipts sealed by the native producers. The approved capture needs a Linux terminal and a Linux file lock."""
    from tests.tools.alpha import test_operational_completion as OC
    from tests.tools.alpha import test_run_bot_improvement as A9T
    from tests.tools.alpha import test_run_learning_routing as LRT
    study, learning, learned = LRT.real_learning(tmp_path_factory, monkeypatch)
    improvement = tmp_path / "improvement"
    improved = A9T._real((study, learning, learned), A9T.packet(tmp_path / "engineering"), improvement)
    economics, limits = OC.bound(study, monkeypatch, 901)
    return {"study": study, "improvement": improvement, "final": A9T._jread(study.dir / "study_receipt.json"),
            "learned": A9T._jread(learning / "receipt.json"), "improved": A9T._jread(improvement / "receipt.json"),
            "done": (improved, learned, OC.OPS.cycle(economics, limits, tmp_path / "cycle"))}


def _constructed() -> dict:
    """Other platforms may not skip here, so the same accounting checks read the smallest closed receipts instead."""
    final = {"journal_head_sha256": "1" * 64, "evidence_origin": "CONTROLLED_FIXTURE"}
    learned = {"receipt_id": "learningcohort:sha256:" + "2" * 64, "core": {"studies": [{"study_receipt_sha256": IC.sha_json(final)}]}}
    improved = {"receipt_id": "improvement:sha256:" + "3" * 64, "core": {"learning": {"learning_receipt_id": learned["receipt_id"]}}}
    ids = (improved["receipt_id"], learned["receipt_id"], "papercycle:sha256:" + "4" * 64)
    return {"final": final, "learned": learned, "improved": improved,
            "done": tuple({"receipt_id": i, "evidence_origin": "CONTROLLED_FIXTURE"} for i in ids)}


def test_operational_36_capabilities_and_gates(tmp_path_factory, tmp_path, monkeypatch):
    """Every original id and gate over real sealed study, learning, improvement and paper receipts, and the page that shows them."""
    native = sys.platform == "linux"
    made = _linked(tmp_path_factory, tmp_path, monkeypatch) if native else _constructed()
    improved, learned, paper = made["done"]
    final = made["final"]
    receipts = [{"kind": kind, "receipt_id": done["receipt_id"], "evidence_origin": done["evidence_origin"]}
                for kind, done in (("IMPROVEMENT", improved), ("LEARNING", learned), ("PAPER", paper))]
    receipts.append({"kind": "STUDY", "receipt_id": "study:sha256:" + final["journal_head_sha256"], "evidence_origin": final["evidence_origin"]})
    rows = matrix()
    sealed = {"capabilities": IC.dispositions(rows, observed()), "gates": IC.gate_ledger(**facts())}
    sealed = json.loads(json.dumps(sealed, sort_keys=True))  # as a sealed receipt stores it
    learned_receipt, improved_receipt = made["learned"], made["improved"]
    chain = (IC.sha_json(final), learned_receipt, improved_receipt)
    IC.one_chain(*chain)
    IC.one_chain(None, None, improved_receipt)
    for foreign in (("0" * 64, *chain[1:]), (*chain[:2], changed(improved_receipt, "core.learning.learning_receipt_id", "another"))):
        assert stop_code(IC.one_chain, *foreign) == "RECEIPTS_NOT_ONE_CHAIN"
    table = IC.account(rows, sealed, receipts)
    by_id = {r["capability_id"]: r for r in table["rows"]}
    assert len(by_id) == 36 and set(by_id) == set(IC.BASELINE) and tuple(table["gates"]) == IC.GATES
    for key, row in by_id.items():  # five separate answers; pins and the historical grade are the frozen ones
        frozen = next(m for m in rows if m["capability_id"] == key)
        assert (row["pinned_commit"], row["historical_grade"]) == (frozen["pinned_commit"], IC.BASELINE[key][0])
        assert (row["real_evidence_grade"], row["side27_acceptance"], row["owner_acceptance"]) == ("NONE", "PENDING", "PENDING")
    spec = (REPO_ROOT / "docs/wp_specs/S10-CAP-INTEGRATED-LIVE-OPS-01/wp_prompt.txt").read_text(encoding="utf-8")
    assert all(f"- {key}: {by_id[key]['side27_disposition']} " in spec for key in by_id)
    assert {k for k, r in by_id.items() if r["side27_disposition"] == "REJECT"} == {"R3-18", "R3-24"}
    assert by_id["R3-12"]["technical_receipts"] == [receipts[-1]["receipt_id"]] and by_id["R3-15"]["technical_receipts"] == []
    gates = table["gates"]
    assert gates["RISK_OMS_RECONCILIATION"]["technical_receipts"] == [paper["receipt_id"]]
    assert gates["RISK_OMS_RECONCILIATION"]["offline_technical"] == "INCONCLUSIVE"  # a receipt never moves the sealed offline result
    assert len(gates["LEARNING_AND_IMPROVEMENT"]["technical_receipts"]) == 2 and gates["INDEPENDENT_GOVERNANCE"]["technical_receipts"] == []
    assert all((g["real_evidence_grade"], g["side27_acceptance"], g["owner_acceptance"]) == ("NONE", "PENDING", "PENDING") for g in gates.values())
    assert (table["accepted"], table["real_evidence"], table["full_system_state"]) == (0, 0, "INTEGRATION_INCOMPLETE")
    # recorded origin fills only the real-evidence field of linked rows, and still accepts nothing
    recorded = IC.account(rows, sealed, [dict(r, evidence_origin="RECORDED_CAPTURE") for r in receipts])
    assert recorded["real_evidence"] == 1 and recorded["accepted"] == 0
    assert next(r for r in recorded["rows"] if r["capability_id"] == "R3-12")["real_evidence_grade"] == "CONSISTENT_AS_RECORDED"
    for bad, code in ((receipts + receipts[:1], "REAL_RECEIPTS_INVALID"), ([dict(receipts[0], kind="GRANT")], "REAL_RECEIPTS_INVALID"),
                      ([dict(receipts[0], accepted=True)], "REAL_RECEIPTS_INVALID"), ([dict(receipts[0], evidence_origin="LIVE")], "EVIDENCE_ORIGIN_MIXED"),
                      ([receipts[0], dict(receipts[1], evidence_origin="RECORDED_CAPTURE")], "EVIDENCE_ORIGIN_MIXED")):
        assert stop_code(IC.account, rows, sealed, bad) == code
    assert stop_code(IC.account, rows[1:], sealed, receipts) == "CAPABILITY_ID_SET_INVALID"
    promoted = changed(sealed, "gates.SOURCE_RIGHTS.technical", "ACCEPTED")
    assert stop_code(IC.account, rows, promoted, receipts) == "EVIDENCE_PROMOTION_REFUSED"

    if not native:
        return  # the rest exports the native receipt folders, which only the Linux producers can seal
    from src import operator_cockpit_agent_ops as AGENT_OPS
    from tests.tools.alpha import test_operational_completion as OC
    from tests.tools.alpha import test_run_bot_improvement as A9T
    from tests.tools.alpha import test_run_nine_role_coordination as B4T
    study, improvement = made["study"], made["improvement"]
    # the Control Center file made by the native export: receipt ids and times, mode, cost, blockers and the kill switch
    manifest, root, b4 = B4T._campaign(tmp_path / "b4", [(None, "B2", B4T.FAKE_B2, "SOURCE_REVIEW")])
    case = B4T._run(manifest, root, b4)
    state = tmp_path / "state"
    state.mkdir()
    asked = dict(command="export", b4_scratch=[b4], expected_b4_receipt=[case["receipt_id"]], a9_scratch=None, expected_a9_receipt=None,
                 intake=None, expected_intake=None, inspection=[], expected_inspection=[], inspection_target=[],
                 release_head=A9T.engineering()["release"], improvement=improvement, expected_improvement=improved["receipt_id"],
                 paper=tmp_path / "cycle", state_root=state)
    study.world.patch = monkeypatch
    study.world.at(OC.OPS._load_study(study.dir)[0]["result"]["at"])  # the fixture study ends on its own clock
    sections = {}
    for kill in ("CLEAR", "ENGAGED"):
        if kill == "ENGAGED":
            (state / "PILOT_KILL").write_text("stop", encoding="utf-8")
        out = tmp_path / (kill + ".json")
        exported = A9T.CLI.run_safe(A9T._args(**asked, out=out))
        assert exported["status"] == "EXPORTED", exported
        raw = out.read_bytes()
        sections[kill] = AGENT_OPS.validate_projection(raw)["operations"]
        assert not any(text in raw.decode("utf-8") for text in (str(tmp_path), "instructions", "bearer", "strategy_version"))
    shown = sections["CLEAR"]
    assert (shown["mode"], shown["kill_state"], shown["live_orders"], shown["capital_usd"]) == ("PAPER", "CLEAR", 0, 0)
    assert {r["receipt_id"] for r in shown["receipts"]} == {r["receipt_id"] for r in receipts} and "REAL_ORIGIN_UNVERIFIED" in shown["blockers"]
    assert sections["ENGAGED"]["kill_state"] == "ENGAGED" and "KILL_SWITCH_ENGAGED" in sections["ENGAGED"]["blockers"]
    asked.update(paper=None, state_root=None, out=tmp_path / "early.json")
    study.world.at(OC.ENROL)  # a receipt from after this moment cannot be shown as current
    assert A9T.CLI.run_safe(A9T._args(**asked))["reason_code"] == "PROJECTION_SCHEMA_REFUSED" and not asked["out"].exists()
    study.world.at(OC.OPS._load_study(study.dir)[0]["result"]["at"])
    asked["out"] = tmp_path / "unknown.json"
    assert A9T.CLI.run_safe(A9T._args(**asked))["status"] == "EXPORTED"
    unknown = AGENT_OPS.validate_projection((tmp_path / "unknown.json").read_bytes())["operations"]
    assert (unknown["mode"], unknown["kill_state"]) == ("OFFLINE", "UNKNOWN") and "KILL_SWITCH_UNKNOWN" in unknown["blockers"]
