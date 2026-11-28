"""S10-CAP-LEARNING-ROUTING-01 R006/R011: the pure B5-A policy/review envelope and the conserved accounting.

Fully unpinned (no skips: the hosted WP167 step fails on any skip under this folder). Inputs are closed synthetic
dicts built from the module's own constants; the real native receipts are exercised in the operator tests.
"""
from __future__ import annotations

import copy

import pytest

from src.data_layer.analytical_research import learning_feedback as LF
from src.data_layer.analytical_research import learning_routing as LR
from src.data_layer.analytical_research import nine_role_coordination as NR

H = "0123456789abcdef" * 4
CUTOFF = "2026-10-01T00:00:00Z"
FACTS = {"b4_receipt_id": "b4receipt:sha256:" + H, "handoff_task_id": "b4task:sha256:" + H,
         "forecast_receipt_id": "fcsteval:sha256:" + H, "case_id": "t-cpi", "target_market_id": "0x" + H,
         "category": "economics", "learning_receipt_id": LF.RECEIPT_PREFIX + H, "learning_cutoff": CUTOFF,
         "proposal_id": LF.PROPOSAL_PREFIX + H, "proposal_reasons": ["FORECAST_ABSTENTION", "INSUFFICIENT_SAMPLE"],
         "case_state": LF.SCORABLE}
REVIEWER = {"kind": LR.REVIEWER_KIND, "id": "fixture-reviewer-01"}


def chain(versions: int = 3, *, binding_over=None, review_over=None, policy_over=None):
    base = {"schema_id": LR.POLICY_SCHEMA, "scope": LR.SCOPE, "proposer": LR.PROPOSER}
    v1 = dict(base, version=1, prior_policy_id=None, kind="CHAMPION", route="SOURCE_REVIEW")
    binding = {k: copy.deepcopy(FACTS[k]) for k in LR.BINDING_KEYS}
    binding.update(binding_over or {})
    v2 = dict(base, version=2, prior_policy_id=LR.ident("policy", v1), kind="CANDIDATE", route="FORECAST_REVIEW",
              binding=binding)
    v2.update((policy_over or {}).get(2, {}))
    v3 = dict(base, version=3, prior_policy_id=LR.ident("policy", v2), kind="ROLLBACK", route="SOURCE_REVIEW",
              restores_policy_id=LR.ident("policy", v1))
    v3.update((policy_over or {}).get(3, {}))
    policies = [v1, v2, v3][:versions]
    reviews = []
    for policy, key in zip(policies[1:], ("next-forecast-01", "next-rollback-01")):
        review = {"schema_id": LR.REVIEW_SCHEMA, "policy_id": LR.ident("policy", policy),
                  "policy_version": policy["version"], "prior_policy_id": policy["prior_policy_id"],
                  "outcome": LR.OUTCOME_OF[policy["version"]], "reviewer": dict(REVIEWER), "next_decision_key": key,
                  "valid_from": "2026-09-30T00:00:00Z", "valid_until": "2026-10-31T00:00:00Z"}
        review.update((review_over or {}).get(policy["version"], {}))
        reviews.append(review)
    routing = {"schema_id": LR.ROUTING_SCHEMA, "selection": {"b4_receipt_id": FACTS["b4_receipt_id"],
                                                             "case_slot": "case-01", "b2_receipt_id": "b2research:sha256:" + H},
               "policies": policies, "reviews": reviews}
    # the expected ids come from the independent fixture reviewer, never from the routing payload itself
    return routing, [LR.ident("review", r) for r in reviews]


def _code(routing, expected, facts=FACTS) -> str:
    with pytest.raises(LR.RoutingStop) as excinfo:
        LR.decide_routes(routing, expected, facts)
    return str(excinfo.value)


def test_b5a_reviewed_fixture_policy():
    # positives: champion only -> explicit NO_CHANGE; reviewed v2 -> candidate; reviewed v3 -> rollback
    routing, expected = chain(1)
    assert LR.decide_routes(routing, expected, FACTS)["outcome"] == "NO_CHANGE_NO_APPROVED_CANDIDATE"
    routing, expected = chain(2)
    got = LR.decide_routes(routing, expected, FACTS)
    assert got["outcome"] == "CANDIDATE_CONSUMED" and [d["route"] for d in got["decisions"]] == ["SOURCE_REVIEW",
                                                                                                    "FORECAST_REVIEW"]
    routing, expected = chain(3)
    got = LR.decide_routes(routing, expected, FACTS)
    assert got["outcome"] == "ROLLED_BACK_TO_CHAMPION" and [d["kind"] for d in got["decisions"]] == [
        "CHAMPION", "CANDIDATE", "ROLLBACK"]
    assert got["decisions"][2]["restores_policy_id"] == got["decisions"][0]["policy_id"]
    assert [d["execution"] for d in got["decisions"]] == ["PLANNED_ONLY", "EXECUTED_NATIVE_B4", "PLANNED_ONLY"]
    # the one allowed extension: the atomic A3/A4 pair with mandatory A1/A2 retained
    assert set(NR.ROUTES["FORECAST_REVIEW"]) - set(NR.ROUTES["SOURCE_REVIEW"]) == {"A3", "A4"}
    assert set(LR.MANDATORY_ROLES) == {"A1", "A2"} and set(LR.EXTENSION_ROLES) == {"A3", "A4"}
    # negative matrix: forged / stale / missing / mismatched approvals and unrelated fields
    r3, e3 = chain(3)
    forged = copy.deepcopy(r3)
    forged["reviews"][0]["reviewer"]["id"] = "other-reviewer-01"  # a review edited after the fixture reviewer signed
    assert _code(forged, e3) == "REVIEW_ID_MISMATCH"
    assert _code(r3, e3[:1]) == "EXPECTED_REVIEW_COUNT_MISMATCH"
    assert _code(r3, []) == "EXPECTED_REVIEW_COUNT_MISMATCH"
    assert _code(r3, list(reversed(e3))) == "REVIEW_ID_MISMATCH"
    assert _code(r3, ["b5areview:sha256:" + H.upper()] * 2) == "EXPECTED_REVIEW_ID_INVALID"
    assert _code(r3, "b5areview:sha256:" + H) == "EXPECTED_REVIEW_ID_INVALID"
    cases = {
        "stale": (chain(3, review_over={2: {"valid_until": "2026-09-30T12:00:00Z"}}), "APPROVAL_STALE_OR_NOT_YET_VALID"),
        "not-yet": (chain(3, review_over={3: {"valid_from": "2026-10-02T00:00:00Z"}}), "APPROVAL_STALE_OR_NOT_YET_VALID"),
        "window": (chain(2, review_over={2: {"valid_from": "2026-10-31T00:00:00Z"}}), "REVIEW_WINDOW_INVALID"),
        "naive-time": (chain(2, review_over={2: {"valid_from": "2026-09-30T00:00:00"}}), "REVIEW_WINDOW_INVALID"),
        "self": (chain(2, review_over={2: {"reviewer": {"kind": LR.REVIEWER_KIND, "id": "b5a"}}}), "SELF_APPROVAL_REFUSED"),
        "self-wp": (chain(2, review_over={2: {"reviewer": {"kind": LR.REVIEWER_KIND, "id": LR.WP_ID.lower()}}}),
                    "SELF_APPROVAL_REFUSED"),
        "reviewer-kind": (chain(2, review_over={2: {"reviewer": {"kind": "HERMES", "id": "fixture-reviewer-01"}}}),
                          "REVIEWER_INVALID"),
        "reviewer-extra": (chain(2, review_over={2: {"reviewer": dict(REVIEWER, role="x")}}), "REVIEWER_UNKNOWN_FIELD"),
        "outcome": (chain(2, review_over={2: {"outcome": "APPROVED"}}), "REVIEW_OUTCOME_INVALID"),
        "wrong-policy": (chain(3, review_over={3: {"policy_id": "b5apolicy:sha256:" + H}}), "REVIEW_POLICY_MISMATCH"),
        "wrong-version": (chain(2, review_over={2: {"policy_version": 3}}), "REVIEW_POLICY_MISMATCH"),
        "bool-version": (chain(2, review_over={2: {"policy_version": True}}), "REVIEW_FIELD_TYPE_INVALID"),
        "key": (chain(2, review_over={2: {"next_decision_key": "Next Key"}}), "NEXT_DECISION_KEY_INVALID"),
        "repeat": (chain(3, review_over={3: {"next_decision_key": "next-forecast-01"}}), "NEXT_DECISION_REPEATED"),
        "review-extra": (chain(2, review_over={2: {"permissions": ["live"]}}), "REVIEW_UNKNOWN_FIELD"),
        "route": (chain(2, policy_over={2: {"route": "FULL_SHARED_CASE"}}), "POLICY_FIELD_VALUE_INVALID"),
        "scope": (chain(2, policy_over={2: {"scope": "MORE_SAMPLES"}}), "POLICY_FIELD_VALUE_INVALID"),
        "kind": (chain(2, policy_over={2: {"kind": "CHAMPION"}}), "POLICY_FIELD_VALUE_INVALID"),
        "proposer": (chain(2, policy_over={2: {"proposer": "HERMES"}}), "POLICY_FIELD_VALUE_INVALID"),
        "provider": (chain(2, policy_over={2: {"provider": "openai"}}), "POLICY_UNKNOWN_FIELD"),
        "strategy": (chain(2, policy_over={2: {"strategy": "buy", "order": 1}}), "POLICY_UNKNOWN_FIELD"),
        "prior": (chain(2, policy_over={2: {"prior_policy_id": "b5apolicy:sha256:" + H}}), "POLICY_PRIOR_VERSION_INVALID"),
        "rollback-target": (chain(3, policy_over={3: {"restores_policy_id": "b5apolicy:sha256:" + H}}),
                            "ROLLBACK_TARGET_INVALID"),
        "binding-extra": (chain(2, binding_over={"risk_cap": "1"}), "BINDING_UNKNOWN_FIELD"),
        "binding-type": (chain(2, binding_over={"proposal_reasons": "INSUFFICIENT_SAMPLE"}), "BINDING_FIELD_TYPE_INVALID"),
    }
    for label, ((routing, expected), code) in cases.items():
        assert _code(routing, expected) == code, label
    # tampered version: downgrade, gap, reorder, bool-as-int and a fourth version are all refused
    r, e = chain(3)
    for label, mutate, code in (
            ("reorder", lambda x: x["policies"].reverse(), "POLICY_VERSION_INVALID"),
            ("bool", lambda x: x["policies"][0].update(version=True), "POLICY_FIELD_TYPE_INVALID"),
            ("gap", lambda x: x["policies"].pop(1), "POLICY_CHAIN_LENGTH_INVALID"),
            ("four", lambda x: x["policies"].append(copy.deepcopy(x["policies"][2])), "POLICY_CHAIN_LENGTH_INVALID"),
            ("none", lambda x: x.update(policies=[], reviews=[]), "POLICY_CHAIN_LENGTH_INVALID"),
            ("unrelated", lambda x: x.update(notes="x"), "ROUTING_UNKNOWN_FIELD"),
            ("schema", lambda x: x.update(schema_id="side26-b5a-routing-v2"), "ROUTING_SCHEMA_UNSUPPORTED")):
        bad = copy.deepcopy(r)
        mutate(bad)
        with pytest.raises(LR.RoutingStop) as excinfo:
            LR.validate_routing(bad)
        assert str(excinfo.value) == code, label
    # an approval binds exactly the verified facts: any changed handoff / forecast / learning / proposal /
    # target / category / source cutoff is a mismatch, never a silent re-bind
    r2, e2 = chain(2)
    for key in LR.BINDING_KEYS:
        facts = dict(FACTS, **{key: ["INSUFFICIENT_SAMPLE"] if key == "proposal_reasons" else FACTS[key] + "x"})
        assert _code(r2, e2, facts) in ("APPROVAL_BINDING_MISMATCH", "APPROVAL_STALE_OR_NOT_YET_VALID"), key
    later = dict(FACTS, learning_cutoff="2026-10-15T00:00:00Z")  # a changed cutoff inside the window still mismatches
    assert _code(r2, e2, later) == "APPROVAL_BINDING_MISMATCH"
    # unscored / unsafe evidence never routes, even under an exactly bound approval; no approval = NO_CHANGE
    for state in LF.CASE_STATES[1:]:
        assert _code(r2, e2, dict(FACTS, case_state=state)) == "CANDIDATE_NOT_ELIGIBLE", state
    for reasons in (["FORECAST_ABSTENTION"], ["INSUFFICIENT_SAMPLE", "RESOLUTION_EVIDENCE_MISSING"],
                    ["INSUFFICIENT_SAMPLE", "SOURCE_RULE_REVIEW"]):
        r, e = chain(2, binding_over={"proposal_reasons": reasons})
        assert _code(r, e, dict(FACTS, proposal_reasons=reasons)) == "CANDIDATE_NOT_ELIGIBLE", reasons
    r1, e1 = chain(1)
    assert LR.decide_routes(r1, e1, dict(FACTS, case_state=LF.MISSING))["outcome"] == "NO_CHANGE_NO_APPROVED_CANDIDATE"
    # ids are closed digests over canonical bytes: any one-field change gives a different id
    r, _ = chain(3)
    ids = {LR.ident("policy", p) for p in r["policies"]} | {LR.ident("review", v) for v in r["reviews"]}
    assert len(ids) == 5 and all(LR.ID_RE[i.split(":")[0][3:]].fullmatch(i) for i in ids)


def _selected():
    slots = [{"role": role, "status": "COMPLETED_CONSUMED" if role <= "A6" else "SKIPPED",
              "reason": {"A7": "B3_NOT_SUPPLIED", "A8": "W09_PENDING", "A9": "W10_PENDING"}.get(role),
              "native_status": None} for role in NR.ROLES]
    counts = {s.lower(): 0 for s in NR.DELIVERY}
    counts.update(completed_consumed=6, skipped=3)
    return {"prior_slots": slots, "prior_counts": counts}


def _learning():
    od = {"selected_cases": 1, **{s.lower(): 0 for s in LF.CASE_STATES}}
    od["scorable"] = 1
    return {"outcome_denominators": od, "scoring_denominators": {"paired_intersection": 0}}


def _decisions():
    plan = lambda pid, roles: {"plan_id": "b4plan:sha256:" + pid * 64, "requested_roles": roles}  # noqa: E731
    return [{"kind": "CHAMPION", "execution": "PLANNED_ONLY", "plan": plan("1", ["A1", "A2"])},
            {"kind": "CANDIDATE", "execution": "EXECUTED_NATIVE_B4", "plan": plan("2", ["A1", "A2", "A3", "A4"]),
             "candidate": {"executed_roles": ["A1", "A2", "A3", "A4"]}},
            {"kind": "ROLLBACK", "execution": "PLANNED_ONLY", "plan": plan("1", ["A1", "A2"])}]


def test_b5a_paired_diagnostic_accounting():
    got = LR.accounting(_selected(), _decisions(), _learning())
    prior = got["prior_b4"]
    assert prior["planned_slots"] == 9 and prior["status"] == "UNCHANGED_HISTORICAL_DENOMINATOR"
    assert (prior["a8"], prior["a9"]) == ("SKIPPED:W09_PENDING", "SKIPPED:W10_PENDING")
    assert got["a8_successor"]["delivery"] == "DELIVERED_VERIFIED_ADVISORY_COMPUTATION"
    assert got["a8_successor"]["meaning"] == "VERIFIED_ADVISORY_COMPUTATION_NOT_FORECAST_IMPROVEMENT"
    rows = got["decisions"]
    assert [(r["kind"], r["execution"], r["consumed_roles"]) for r in rows] == [
        ("CHAMPION", "PLANNED_ONLY", []), ("CANDIDATE", "EXECUTED_NATIVE_B4", ["A1", "A2", "A3", "A4"]),
        ("ROLLBACK", "PLANNED_ONLY", [])]  # planning is never counted as execution
    s = got["samples"]
    assert (s["selected"], s["scorable"], s["paired"], s["new_independent_samples"], s["new_forecasts"]) == (1, 1, 0, 0, 0)
    assert s["candidate_is"] == "REPEAT_USE_OF_SEALED_NATIVE_EVIDENCE_IN_A_DIFFERENT_FINITE_TASK"
    assert got["unknown"] == {"elapsed": "UNKNOWN_NOT_MEASURED", "cost": "UNKNOWN_NOT_MEASURED"}  # never a false zero
    assert set(got["new_activity"].values()) == {0}
    # conservation failures refuse: a lost prior slot, a lost outcome, consumed-not-requested, a fake execution
    bad = _selected()
    bad["prior_slots"].pop()
    for label, args, code in (
            ("slot", (bad, _decisions(), _learning()), "PRIOR_DENOMINATOR_LOST"),
            ("count", (dict(_selected(), prior_counts=dict(_selected()["prior_counts"], skipped=2)), _decisions(),
                       _learning()), "PRIOR_DENOMINATOR_LOST")):
        with pytest.raises(LR.RoutingStop) as excinfo:
            LR.accounting(*args)
        assert str(excinfo.value) == code, label
    lost = _learning()
    lost["outcome_denominators"]["scorable"] = 0
    with pytest.raises(LR.RoutingStop) as excinfo:
        LR.accounting(_selected(), _decisions(), lost)
    assert str(excinfo.value) == "OUTCOME_DENOMINATOR_LOST"
    over = _decisions()
    over[1]["candidate"]["executed_roles"] = ["A1", "A2", "A3", "A4", "A5"]
    fake = _decisions()
    fake[0]["execution"] = "EXECUTED_NATIVE_B4"
    hidden = _decisions()
    del hidden[1]["candidate"]
    for label, decisions, code in (("over", over, "CONSUMED_NOT_REQUESTED"), ("fake", fake, "EXECUTION_STATE_INVALID"),
                                   ("hidden", hidden, "EXECUTION_STATE_INVALID")):
        with pytest.raises(LR.RoutingStop) as excinfo:
            LR.accounting(_selected(), decisions, _learning())
        assert str(excinfo.value) == code, label
    # identical native plans for champion and rollback stay distinct logical decisions
    dec = _decisions()
    ids = [LR.decision_id({"kind": d["kind"], "policy_id": "p" + str(i), "review_id": None,
                           "next_decision_key": "k" + str(i), "route": "SOURCE_REVIEW"}, d["plan"])
           for i, d in enumerate(dec)]
    assert dec[0]["plan"]["plan_id"] == dec[2]["plan"]["plan_id"] and len(set(ids)) == 3
    # no performance, calibration, edge, profit, autonomy, qualification or release claim
    assert set(LR.CLAIMS.values()) == {False}
    assert LR.AUTHORITY["provider_calls"] == 0 and LR.AUTHORITY["advisory_only"] is True
    cap = LR.capability()
    assert cap["total"] == 36 and cap["status_changes"] == 0 and cap["unchanged"] == 33
