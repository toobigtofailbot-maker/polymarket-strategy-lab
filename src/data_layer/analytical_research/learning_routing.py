"""B5-A offline A8 learning return and reviewed next-task routing: pure core (S10-CAP-LEARNING-ROUTING-01).

Pure, deterministic functions only (no I/O). Over already cold-verified native receipts it
binds the sealed B4 v1 A8 ``W09_PENDING`` handoff, the frozen B1-A forecast (``SP.bind_forecast``), the native
LEARN-01 later synthetic scoring and its advisory FUTURE_RESEARCH_PROPOSAL, and the separate B1-B methods receipt
(``SEPARATE_FIXTURE_NOT_BOUND``); evaluates a closed, versioned, externally reviewed diagnostic-only route policy
chain (v1 champion SOURCE_REVIEW -> v2 candidate FORECAST_REVIEW -> v3 rollback to v1); plans each decision with the
native B4 ``NR.build_plan``/``NR.decide``; checks the actual candidate B4 receipt against its native plan; and builds
the sealed successor receipt core. Nothing here scores, routes or plans with copied tables, dispatches a model,
provider, Hermes child or network call, or grants economic, provider, runtime or promotion authority.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, localcontext
import hashlib
import json
import re

from src.data_layer.analytical_research import forecast_evaluation as FE
from src.data_layer.analytical_research import forecast_methods_integration as FMI
from src.data_layer.analytical_research import learning_feedback as LF
from src.data_layer.analytical_research import nine_role_coordination as NR
from src.data_layer.analytical_research import prospective_study as PS
from src.data_layer.analytical_research import source_forecast_spine as SP
from src.data_layer.analytical_research import source_grounding as SG

WP_ID = "S10-CAP-LEARNING-ROUTING-01"
VERSION = "b5a-learning-routing-v1"
ROUTING_SCHEMA = "side26-b5a-routing-v1"
POLICY_SCHEMA = "b5a-route-policy-v1"
REVIEW_SCHEMA = "b5a-route-review-v1"
INTENT_SCHEMA = "b5a-learning-routing-intent-v1"
QUARANTINE_SCHEMA = "b5a-learning-routing-quarantine-v1"
RECEIPT_SCHEMA = "b5a-learning-routing-receipt-v1"
EVIDENCE_CLASS = "OFFLINE_A8_LEARNING_ROUTING_DIAGNOSTIC"
KINDS = ("policy", "review", "decision", "intent", "receipt")
PREFIX = {k: "b5a" + k + ":sha256:" for k in KINDS}
ID_RE = {k: re.compile(re.escape(PREFIX[k]) + "[0-9a-f]{64}") for k in KINDS}
NATIVE_ID_RE = {"b4": re.compile(r"b4receipt:sha256:[0-9a-f]{64}"), "b2": NR.RECEIPT_RE["B2"]}
KEY_RE = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
PROPOSAL_RE = re.compile(re.escape(LF.PROPOSAL_PREFIX) + "[0-9a-f]{64}")
SLOT_RE = re.compile(r"case-0[1-%d]" % NR.MAX_CASES)

CHAMPION, CANDIDATE, ROLLBACK = "CHAMPION", "CANDIDATE", "ROLLBACK"
KIND_OF = {1: CHAMPION, 2: CANDIDATE, 3: ROLLBACK}
ROUTE_OF = {1: "SOURCE_REVIEW", 2: "FORECAST_REVIEW", 3: "SOURCE_REVIEW"}
OUTCOME_OF = {2: "APPROVED_DIAGNOSTIC_ONLY", 3: "APPROVED_ROLLBACK_TO_CHAMPION"}
MANDATORY_ROLES, EXTENSION_ROLES = ("A1", "A2"), ("A3", "A4")
SCOPE = "DIAGNOSTIC_ATTENTION_ONLY_NOT_MORE_SAMPLES_NOT_BETTER_PERFORMANCE"
PROPOSER = "B5A_A8_LEARNING_RETURN"
REVIEWER_KIND = "EXTERNAL_TEST_FIXTURE"
SELF_IDS = frozenset({PROPOSER.lower().replace("_", "-"), WP_ID.lower(), "a8-learning", "b5a", "a8"})
BLOCKING_REASONS = ("RESOLUTION_EVIDENCE_MISSING", "SOURCE_RULE_REVIEW")  # evidence problems never route attention

ROUTING_KEYS = {"schema_id", "selection", "policies", "reviews"}
SELECTION_KEYS = {"b4_receipt_id", "case_slot", "b2_receipt_id"}
POLICY_BASE = {"schema_id", "version", "prior_policy_id", "kind", "route", "scope", "proposer"}
POLICY_KEYS = {1: POLICY_BASE, 2: POLICY_BASE | {"binding"}, 3: POLICY_BASE | {"restores_policy_id"}}
BINDING_KEYS = ("b4_receipt_id", "handoff_task_id", "forecast_receipt_id", "case_id", "target_market_id", "category",
                "learning_receipt_id", "learning_cutoff", "proposal_id", "proposal_reasons")
REVIEW_KEYS = {"schema_id", "policy_id", "policy_version", "prior_policy_id", "outcome", "reviewer", "next_decision_key",
               "valid_from", "valid_until"}

# 36-ID capability ledger: historical statuses retained; only three W09 scope annotations, two owner-pending concepts.
CAPABILITY_IDS = ("R3-01", "R3-02", "R3-03", "R3-04", "R3-05", "R3-06", "R3-07", "R3-08", "R3-09", "R3-10", "R3-11",
                  "R3-12", "R3-13", "R3-14", "R3-15", "R3-16", "R3-17", "R3-18", "R3-19", "R3-20", "R3-21", "R3-22",
                  "R3-23", "R3-24", "R3-25", "R3-26", "R3-27", "R3-28", "R3-29", "R3-01-SOURCE_ARCHIVE", "R3-03-FEES",
                  "R3-05-CITATIONS", "R3-07-ROUTER", "R3-09-BOOK_GAPS", "R3-10-WANG", "R3-12-SAMPLER")
W09_ANNOTATED = ("R3-06", "R3-20", "R3-22")
OWNER_PENDING = ("R3-21", "R3-29")
AUTHORITY = {"advisory_only": True, "offline_only": True, "diagnostic_routing_only": True, "provider_calls": 0,
             "network_calls": 0, "hermes_dispatches": 0, "model_calls": 0, "orders": 0, "capital_usd": 0,
             "paper": False, "execution": False, "live": False, "strategy_mutation": False, "scheduler": False,
             "canonical_store_writes": 0, "global_config_writes": 0, "automatic_promotion": False,
             "production_authorization": False, "human_review_required": True}
CLAIMS = {"forecast_improved": False, "calibration_verified": False, "edge_or_oos_lift": False, "profit": False,
          "nine_autonomous_roles": False, "qualification": False, "paper_or_live_release": False,
          "real_reviewer_authenticated": False, "global_replay_protection": False, "wang_is_exogenous": False,
          "new_independent_samples": False}
DEFERRALS = ("W10_A9_BOT_IMPROVEMENT_SEPARATELY_GATED", "REAL_LEARNING_QUALITY_UNVERIFIED_N1",
             "HARD_KILL_LOCK_BREAK_W11_W12", "FIXTURE_REVIEW_ID_IS_TRUST_ANCHOR_NOT_HUMAN_AUTHENTICATION",
             "B1B_PARITY_SEPARATE_FIXTURE_NOT_BOUND")


class RoutingStop(Exception):
    """Whole-operation fail-closed stop with a stable closed code (never echoes input)."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RoutingStop(code)


def digest(kind: str, value: object) -> str:
    return hashlib.sha256(("b5a:" + kind + "\n").encode("ascii") + SG.canonical_bytes(value)).hexdigest()


def ident(kind: str, value: object) -> str:
    return PREFIX[kind] + digest(kind, value)


def sha_json(value: object) -> str:
    return hashlib.sha256(SG.canonical_bytes(value)).hexdigest()


def _closed(value: object, keys: set, code: str, schema: str | None = None) -> None:
    """WP159 precedence: type -> schema -> unknown -> missing (field types/values are checked by the caller)."""
    _require(type(value) is dict, code + "_FIELD_TYPE_INVALID")
    if schema is not None:
        _require(type(value.get("schema_id")) is str and value["schema_id"] == schema, code + "_SCHEMA_UNSUPPORTED")
    _require(set(value) <= keys, code + "_UNKNOWN_FIELD")
    _require(set(value) == keys, code + "_FIELD_MISSING")


def _utc_ok(value: object) -> bool:
    return type(value) is str and FE._utc(value) == value


# ------------------------------------------------------------------ R006 closed policy chain + review envelopes


def validate_routing(routing: object) -> None:
    """Closed routing v1: selection, 1..3 linearly chained policies and one review per non-champion version."""
    _closed(routing, ROUTING_KEYS, "ROUTING", ROUTING_SCHEMA)
    selection, policies, reviews = routing["selection"], routing["policies"], routing["reviews"]
    _closed(selection, SELECTION_KEYS, "SELECTION")
    _require(all(type(v) is str for v in selection.values()), "SELECTION_FIELD_TYPE_INVALID")
    _require(NATIVE_ID_RE["b4"].fullmatch(selection["b4_receipt_id"]) is not None
             and NATIVE_ID_RE["b2"].fullmatch(selection["b2_receipt_id"]) is not None
             and SLOT_RE.fullmatch(selection["case_slot"]) is not None, "SELECTION_FIELD_VALUE_INVALID")
    _require(type(policies) is list and type(reviews) is list, "ROUTING_FIELD_TYPE_INVALID")
    _require(1 <= len(policies) <= 3 and len(reviews) == len(policies) - 1, "POLICY_CHAIN_LENGTH_INVALID")
    for index, policy in enumerate(policies):
        _require(type(policy) is dict and type(policy.get("version")) is int, "POLICY_FIELD_TYPE_INVALID")
        version = policy["version"]
        _require(version == index + 1, "POLICY_VERSION_INVALID")  # no downgrade, gap, reorder or bool-as-int
        _closed(policy, POLICY_KEYS[version], "POLICY", POLICY_SCHEMA)
        _require(policy["kind"] == KIND_OF[version] and policy["route"] == ROUTE_OF[version]
                 and policy["scope"] == SCOPE and policy["proposer"] == PROPOSER, "POLICY_FIELD_VALUE_INVALID")
        prior = None if version == 1 else ident("policy", policies[index - 1])
        _require(policy["prior_policy_id"] == prior, "POLICY_PRIOR_VERSION_INVALID")
        if version == 2:
            binding = policy["binding"]
            _closed(binding, set(BINDING_KEYS), "BINDING")
            _require(all(type(binding[k]) is str for k in BINDING_KEYS if k != "proposal_reasons")
                     and type(binding["proposal_reasons"]) is list
                     and all(type(r) is str for r in binding["proposal_reasons"]), "BINDING_FIELD_TYPE_INVALID")
        if version == 3:
            _require(policy["restores_policy_id"] == ident("policy", policies[0]), "ROLLBACK_TARGET_INVALID")
    # the one extension the candidate may add: the atomic A3/A4 pair, A1/A2 always retained, nothing else
    champion, candidate = set(NR.ROUTES[ROUTE_OF[1]]), set(NR.ROUTES[ROUTE_OF[2]])
    _require(champion == set(MANDATORY_ROLES) and candidate - champion == set(EXTENSION_ROLES), "ROUTE_UNSAFE")
    keys = []
    for index, review in enumerate(reviews):
        policy = policies[index + 1]
        _closed(review, REVIEW_KEYS, "REVIEW", REVIEW_SCHEMA)
        _require(type(review["policy_version"]) is int and type(review["reviewer"]) is dict, "REVIEW_FIELD_TYPE_INVALID")
        _closed(review["reviewer"], {"kind", "id"}, "REVIEWER")
        _require(review["policy_id"] == ident("policy", policy) and review["policy_version"] == policy["version"]
                 and review["prior_policy_id"] == policy["prior_policy_id"], "REVIEW_POLICY_MISMATCH")
        _require(review["outcome"] == OUTCOME_OF[policy["version"]], "REVIEW_OUTCOME_INVALID")
        reviewer = review["reviewer"]
        _require(reviewer["kind"] == REVIEWER_KIND and type(reviewer["id"]) is str
                 and KEY_RE.fullmatch(reviewer["id"]) is not None, "REVIEWER_INVALID")
        _require(reviewer["id"] not in SELF_IDS, "SELF_APPROVAL_REFUSED")
        _require(type(review["next_decision_key"]) is str and KEY_RE.fullmatch(review["next_decision_key"]) is not None,
                 "NEXT_DECISION_KEY_INVALID")
        _require(_utc_ok(review["valid_from"]) and _utc_ok(review["valid_until"])
                 and FE._key(review["valid_from"]) < FE._key(review["valid_until"]), "REVIEW_WINDOW_INVALID")
        keys.append(review["next_decision_key"])
    _require(len(set(keys)) == len(keys), "NEXT_DECISION_REPEATED")


def check_expected(routing: dict, expected: object) -> None:
    """Each review's canonical digest must equal the independently supplied fixture review id, in order."""
    _require(type(expected) is list and all(type(e) is str and ID_RE["review"].fullmatch(e) for e in expected),
             "EXPECTED_REVIEW_ID_INVALID")
    _require(len(expected) == len(routing["reviews"]), "EXPECTED_REVIEW_COUNT_MISMATCH")
    _require(all(ident("review", r) == e for r, e in zip(routing["reviews"], expected)), "REVIEW_ID_MISMATCH")


def decide_routes(routing: dict, expected: list, facts: dict) -> dict:
    """Closed decision set from the verified facts only: champion always planned; an approved candidate only on the
    exact bound, verified, scored, sample-insufficient evidence; rollback only after an approved candidate."""
    validate_routing(routing)
    check_expected(routing, expected)
    policies, reviews = routing["policies"], routing["reviews"]
    ids = [ident("policy", p) for p in policies]
    review_ids = [ident("review", r) for r in reviews]
    for review in reviews:
        _require(FE._key(review["valid_from"]) <= FE._key(facts["learning_cutoff"]) <= FE._key(review["valid_until"]),
                 "APPROVAL_STALE_OR_NOT_YET_VALID")
    candidate_key = reviews[0]["next_decision_key"] if reviews else None
    decisions = [{"kind": CHAMPION, "policy_version": 1, "policy_id": ids[0], "review_id": None, "route": ROUTE_OF[1],
                  "next_decision_key": candidate_key, "execution": "PLANNED_ONLY"}]
    if len(policies) == 1:
        return {"outcome": "NO_CHANGE_NO_APPROVED_CANDIDATE", "decisions": decisions}
    binding = policies[1]["binding"]
    _require(binding == {k: facts[k] for k in BINDING_KEYS}, "APPROVAL_BINDING_MISMATCH")
    _require(facts["case_state"] == LF.SCORABLE and "INSUFFICIENT_SAMPLE" in facts["proposal_reasons"]
             and not set(BLOCKING_REASONS) & set(facts["proposal_reasons"]), "CANDIDATE_NOT_ELIGIBLE")
    decisions.append({"kind": CANDIDATE, "policy_version": 2, "policy_id": ids[1], "review_id": review_ids[0],
                      "route": ROUTE_OF[2], "next_decision_key": candidate_key, "execution": "EXECUTED_NATIVE_B4"})
    if len(policies) == 3:
        decisions.append({"kind": ROLLBACK, "policy_version": 3, "policy_id": ids[2], "review_id": review_ids[1],
                          "route": ROUTE_OF[3], "next_decision_key": reviews[1]["next_decision_key"],
                          "execution": "PLANNED_ONLY", "restores_policy_id": ids[0]})
    return {"outcome": "ROLLED_BACK_TO_CHAMPION" if len(policies) == 3 else "CANDIDATE_CONSUMED",
            "decisions": decisions}


# ------------------------------------------------------------------ R001 exact verified B4 A8 handoff


def select_handoff(b4_receipt: dict, selection: dict) -> dict:
    """The exact A8 W09_PENDING handoff of one VERIFIED B2 case with consumed A1-A4 (never an approval)."""
    core = b4_receipt["core"]
    _require(b4_receipt["receipt_id"] == selection["b4_receipt_id"], "B4_RECEIPT_ID_MISMATCH")
    _require(core["schema_id"] == NR.RECEIPT_SCHEMA and core["version"] == NR.VERSION and core["wp_id"] == NR.WP_ID,
             "B4_VERSION_UNSUPPORTED")
    cases = [c for c in core["cases"] if c["slot"] == selection["case_slot"]]
    _require(len(cases) == 1, "SELECTION_CASE_INVALID")
    case = cases[0]
    _require(case["source_kind"] == "B2" and case["receipt_id"] == selection["b2_receipt_id"], "SELECTION_SOURCE_MISMATCH")
    _require(case["verify"]["status"] == "VERIFIED" and type(case["lineage"]) is dict, "CASE_NOT_VERIFIED")
    rows = {t["role"]: t for t in case["tasks"]}
    _require(list(rows) == list(NR.ROLES), "B4_SLOTS_INVALID")
    _require(all(rows[r]["status"] == "COMPLETED_CONSUMED" for r in ("A1", "A2", "A3", "A4"))
             and rows["A1"]["native_status"] == rows["A2"]["native_status"] == "ADMITTED", "PREREQUISITES_NOT_CONSUMED")
    _require((rows["A8"]["status"], rows["A8"]["reason"]) == ("SKIPPED", NR.FUTURE["A8"])
             and (rows["A9"]["status"], rows["A9"]["reason"]) == ("SKIPPED", NR.FUTURE["A9"]), "A8_HANDOFF_NOT_PENDING")
    handoff = case["handoffs"]["A8"]
    expected = {"campaign_id": core["campaign_id"], "case_id": case["case_id"], "task_id": rows["A8"]["task_id"],
                "version": NR.VERSION, "evidence_consumer_ids": [t["consumer_id"] for t in case["tasks"] if t["consumer_id"]],
                "dependency": NR.FUTURE["A8"], "authorizes": "NOTHING"}
    _require(handoff == expected and SG.canonical_bytes(handoff) == SG.canonical_bytes(expected), "A8_HANDOFF_MISMATCH")
    a3 = rows["A3"]["projection"]["forecast"]
    _require(a3["is_a3_child_forecast"] is False and a3["receipt_id"] == case["lineage"]["forecast_receipt_id"],
             "A3_DIAGNOSTIC_LINEAGE_INVALID")
    return {"b4_receipt_id": b4_receipt["receipt_id"], "b4_code_identity": core["code_identity"],
            "plan_id": core["plan_id"], "slot": case["slot"], "case_id": case["case_id"], "route": case["route"],
            "b2_receipt_id": case["receipt_id"], "handoff": handoff, "lineage": case["lineage"], "a3_forecast": a3,
            "prior_slots": [{"role": t["role"], "status": t["status"], "reason": t["reason"],
                             "native_status": t["native_status"]} for t in case["tasks"]],
            "prior_counts": case["counts"]}


# ------------------------------------------------------------------ R002 frozen native forecast binding


def bind_forecast(spine_receipt: dict, forecast_receipt: dict, selected: dict) -> dict:
    """The verified B1-A forecast re-bound with the native ``SP.bind_forecast`` to the spine's own A1/A2 fields."""
    sc, fc, lineage = spine_receipt["core"], forecast_receipt["core"], selected["lineage"]
    _require(spine_receipt["receipt_id"] == lineage["spine_receipt_id"], "NESTED_SPINE_MISMATCH")
    diag = sc["forecast_diagnostic"]
    _require(forecast_receipt["receipt_id"] == diag["receipt_id"] == lineage["forecast_receipt_id"], "FORECAST_FOREIGN")
    _require(SG.canonical_bytes(SP.bind_forecast(forecast_receipt, sc["a1_scout"], sc["a2_research"]))
             == SG.canonical_bytes(diag), "FORECAST_BINDING_MISMATCH")
    _require({k: diag[k] for k in selected["a3_forecast"]} == selected["a3_forecast"], "A3_DIAGNOSTIC_LINEAGE_INVALID")
    _require(diag["is_a3_child_forecast"] is False, "A3_CHILD_PROBABILITY_REFUSED")
    _require(fc["corpus_class"] == "SANITIZED_SYNTHETIC", "FORECAST_NOT_SYNTHETIC")
    rows = [r for r in fc["targets"] if r["status"] == "SELECTED"]
    _require(len(rows) == 1 and fc["cohort"]["selected_case_ids"] == [rows[0]["case_id"]] == [diag["case_id"]],
             "FORECAST_TARGET_AMBIGUOUS")
    row, target = rows[0], sc["a1_scout"]["target"]
    _require(row["market_id"] == target["market_id"] == lineage["target_market_id"]
             and row["event_group"] == target["event_id"], "FORECAST_TARGET_MISMATCH")
    _require(fc["source_grounding"]["receipt_id"] == lineage["grounding_receipt_id"]
             and fc["source_grounding"]["alpha_universe_snapshot_id"] == lineage["alpha_universe_snapshot_id"],
             "FORECAST_GROUNDING_MISMATCH")
    methods = fc["forecasts"][row["case_id"]]["methods"]
    return {"spine_receipt_id": spine_receipt["receipt_id"], "spine_code_identity": sc["code_identity"],
            "w01_receipt_id": lineage["w01_receipt_id"], "witness_id": lineage["witness_id"],
            "episode_id": lineage["episode_id"], "forecast_receipt_id": forecast_receipt["receipt_id"],
            "forecast_code_identity": fc["code_identity"], "corpus_class": fc["corpus_class"],
            "cohort_membership_sha256": fc["cohort"]["membership_sha256"], "case_id": row["case_id"],
            "grounding_receipt_id": lineage["grounding_receipt_id"],
            "alpha_universe_snapshot_id": lineage["alpha_universe_snapshot_id"],
            "source_reference_ids": row["grounded_source_reference_ids"], "market_id": row["market_id"],
            "event_id": target["event_id"], "condition_id": target["condition_id"],
            "question_sha256": row["question_sha256"], "rule_sha256": row["rule_content_sha256"],
            "yes_label": row["yes_label"], "outcome_labels": row["outcome_labels"], "category": row["category"],
            "horizon_band": row["horizon_band"], "decision_time": row["decision_time"],
            "original_scoring_cutoff": fc["inputs"]["scoring_cutoff"],
            "original_scoring_denominators": fc["scoring"]["denominators"],
            "original_forecasts_sha256": LF._sha(fc["forecasts"]),
            "original_scoring_snapshot_sha256": LF._sha(fc["scoring"]),
            "methods": {m: {"status": methods[m]["status"], "p_yes": methods[m]["p_yes"], "lineage": FE.LINEAGE[m]}
                        for m in FE.METHODS},
            "is_a3_child_forecast": False, "wang_is_exogenous": False}


def require_pre_outcome(frozen_cases: dict, binding: dict) -> None:
    """Unscored is not pre-outcome: the selected target in the verified forecast's frozen cases has a strictly null
    outcome, the native original denominator is exactly one UNRESOLVED case, and the decision is strictly before the
    original scoring cutoff (no availability is inferred from receipt timestamps)."""
    targets = [t for t in frozen_cases["targets"] if t["case_id"] == binding["case_id"]]
    original = binding["original_scoring_denominators"]
    _require(len(targets) == 1 and "outcome" in targets[0] and targets[0]["outcome"] is None
             and original["selected"] == 1 and original["scorable"] == 0
             and original["not_scorable_by_reason"] == {"UNRESOLVED": 1}
             and FE._key(binding["decision_time"]) < FE._key(binding["original_scoring_cutoff"]),
             "ORIGINAL_NOT_PRE_OUTCOME")


# ------------------------------------------------------------------ R003/R004 native later scoring + proposal


def learning_facts(learn_receipt: dict, binding: dict) -> dict:
    """The verified LEARN-01 receipt bound to the frozen forecast; clocks, scores and denominators as native."""
    core = learn_receipt["core"]
    up = core["upstream"]
    _require(up["forecast_receipt_id"] == binding["forecast_receipt_id"]
             and up["forecast_code_identity"] == binding["forecast_code_identity"]
             and up["cohort_membership_sha256"] == binding["cohort_membership_sha256"], "LEARNING_FOREIGN_FORECAST")
    _require(up["original_forecasts_sha256"] == binding["original_forecasts_sha256"]
             and up["original_scoring_snapshot_sha256"] == binding["original_scoring_snapshot_sha256"]
             and up["original_scoring_cutoff"] == binding["original_scoring_cutoff"], "FROZEN_FORECAST_CHANGED")
    original = binding["original_scoring_denominators"]
    _require(original["selected"] == 1 and original["scorable"] == 0, "ORIGINAL_ALREADY_SCORED")
    outcomes, scoring = core["outcomes"], core["scoring"]
    _require(outcomes["evidence_class"] == "SANITIZED_SYNTHETIC" and outcomes["settlement_origin_verified"] is False,
             "OUTCOME_NOT_SYNTHETIC")
    cases = [c for c in outcomes["cases"] if c["case_id"] == binding["case_id"]]
    _require(len(cases) == 1 and len(outcomes["cases"]) == 1, "LEARNING_CASE_INVALID")
    case, cutoff = cases[0], outcomes["learning_cutoff"]
    clocks = {"decision_time": binding["decision_time"], "original_scoring_cutoff": binding["original_scoring_cutoff"],
              "learning_cutoff": cutoff}
    if case["state"] == LF.SCORABLE:
        clocks.update({k: case[k] for k in ("resolved_time", "known_time", "available_time", "clock_basis")})
        k = FE._key
        _require(k(clocks["decision_time"]) < k(clocks["original_scoring_cutoff"]) < k(case["known_time"])
                 <= k(case["available_time"]) <= k(cutoff) and k(case["resolved_time"]) > k(clocks["decision_time"]),
                 "LEARNING_CLOCK_INVALID")  # strictly later than the frozen forecast could have seen: no lookahead
        for m, per in scoring["per_case"][case["case_id"]].items():  # recomputed with the native scorer, unchanged p
            native = FE.score_one(Decimal(binding["methods"][m]["p_yes"]), case["y"])
            _require(per == {"brier": FE._q(native["brier"]), "log_loss": FE._q(native["log_loss"])},
                     "LEARNING_SCORE_MISMATCH")
    proposals = [p for p in core["proposals"] if p["evidence_group"] == {"dimension": "category",
                                                                          "value": binding["category"]}]
    _require(len(proposals) == 1 == len(core["proposals"]), "PROPOSAL_NOT_BOUND")
    proposal = proposals[0]
    _require(proposal["kind"] == "FUTURE_RESEARCH_PROPOSAL" and PROPOSAL_RE.fullmatch(proposal["proposal_id"]) is not None
             and proposal["source_forecast_receipt_id"] == binding["forecast_receipt_id"]
             and proposal["cohort_membership_sha256"] == binding["cohort_membership_sha256"], "PROPOSAL_NOT_BOUND")
    group = [g for g in core["diagnostics"]["by_category"] if g["category"] == binding["category"]][0]
    return {"learning_receipt_id": learn_receipt["receipt_id"], "learning_code_identity": core["code_identity"],
            "case_state": case["state"], "case_reason": case["reason"], "y": case["y"], "clocks": clocks,
            "outcome_denominators": outcomes["denominators"], "scoring_denominators": scoring["denominators"],
            "method_denominators": {m: v["denominators"] for m, v in scoring["methods"].items()},
            "paired_case_ids_sha256": scoring["paired_case_ids_sha256"], "lift_status": scoring["lift_status"],
            "per_case": scoring["per_case"], "corrections": outcomes["corrections"],
            "record_ledger": [{k: e[k] for k in ("index", "status", "reason")} for e in outcomes["records"]],
            "group": {k: group[k] for k in ("selected", "scorable", "paired", "sample_status", "min_group_n")},
            "proposal": proposal, "alpha_status": core["alpha"]["status"],
            "native_authority": core["authority"], "automatic_change": "NONE_ADVISORY_ONLY"}


def route_facts(selected: dict, binding: dict, learning: dict) -> dict:
    """The exact verified identities a candidate approval must bind (never caller aliases)."""
    return {"b4_receipt_id": selected["b4_receipt_id"], "handoff_task_id": selected["handoff"]["task_id"],
            "forecast_receipt_id": binding["forecast_receipt_id"], "case_id": binding["case_id"],
            "target_market_id": binding["market_id"], "category": binding["category"],
            "learning_receipt_id": learning["learning_receipt_id"], "learning_cutoff": learning["clocks"]["learning_cutoff"],
            "proposal_id": learning["proposal"]["proposal_id"], "proposal_reasons": learning["proposal"]["reasons"],
            "case_state": learning["case_state"]}


# ------------------------------------------------------------------ R005 separate B1-B methods provenance


def methods_provenance(methods_receipt: dict, bound_forecast_receipt_id: str) -> dict:
    """Historical B1-B parity read as-is from its own verified receipt; never attached to the B4 fixture."""
    core = methods_receipt["core"]
    _require(core["schema_id"] == FMI.RECEIPT_SCHEMA and core["wp_id"] == FMI.WP_ID, "METHODS_RECEIPT_UNSUPPORTED")
    fixture = core["forecast_receipt"]["receipt_id"]
    _require(fixture != bound_forecast_receipt_id, "METHODS_FIXTURE_UNEXPECTEDLY_BOUND")
    register = {e["capability"]: e for e in core["capability_register"]}
    expected = {"R3-06": (FMI.PORT_ONLY, "BLOCKED"), "R3-20": (FMI.EXECUTED_STUBS, "ENG_OFFLINE"),
                "R3-22": (FMI.EXECUTED, "ENG_OFFLINE")}
    _require(all((register[c]["method_class"], register[c]["disposition"]) == v for c, v in expected.items()),
             "METHODS_INVOCATION_CLAIM_INVALID")
    parity = {c: core["metric_parity"][c] for c in W09_ANNOTATED}
    _require(all(p["counts"] == {"MATCH": p["n"]} and p["n"] > 0 for p in parity.values()), "METHODS_PARITY_NOT_EXACT")
    return {"methods_receipt_id": methods_receipt["receipt_id"], "methods_code_identity": core["code_identity"],
            "fixture_forecast_receipt_id": fixture, "fixture_corpus_class": core["forecast_receipt"]["corpus_class"],
            "score_convention": core["scoring"]["scorer"], "binding_status": "SEPARATE_FIXTURE_NOT_BOUND",
            "parity": {c: {"n": p["n"], "counts": p["counts"], "method_class": register[c]["method_class"],
                           "disposition": register[c]["disposition"]} for c, p in parity.items()},
            "upstream_rerun": False, "new_invocation": False, "rights_or_value_claim": False}


# ------------------------------------------------------------------ R007/R008 native planning and the actual consumer


def manifest_bytes(route: str, b2_receipt_id: str) -> bytes:
    """One native B4 manifest (canonical bytes) for the same verified B2 source, one case, one route."""
    manifest = {"schema_id": NR.MANIFEST_SCHEMA, "cases": [{"source_kind": "B2", "receipt_id": b2_receipt_id,
                                                            "route": route}]}
    NR.validate_manifest(manifest)
    return SG.canonical_bytes(manifest)


def native_plan(raw: bytes, inventory: dict) -> dict:
    """``NR.build_plan`` + per-role ``NR.decide`` under a verified case whose eligible roles deliver."""
    plan_doc = NR.build_plan(json.loads(raw), inventory)
    case = plan_doc["plan"]["cases"][0]
    results, planned = {}, {}
    for role in NR.ROLES:
        decision, reason = NR.decide(case, role, "VERIFIED", results)
        planned[role] = "ATTEMPT" if decision == "ATTEMPT" else "SKIP:" + reason
        if decision == "ATTEMPT":
            results[role] = {"status": "COMPLETED_CONSUMED", "native_status": "ADMITTED"}
    return {"plan_id": plan_doc["plan_id"], "campaign_id": plan_doc["plan"]["campaign_id"], "route": case["route"],
            "manifest_sha256": hashlib.sha256(raw).hexdigest(),
            "requested_roles": [t["role"] for t in case["tasks"] if t["requested"]],
            "task_ids": {t["role"]: t["task_id"] for t in case["tasks"]}, "planned": planned}


def check_candidate(b4_receipt: dict, plan: dict) -> dict:
    """The actual cold-verified candidate B4 receipt consumed exactly the planned route on the native plan ids."""
    core = b4_receipt["core"]
    _require(core["plan_id"] == plan["plan_id"] and core["campaign_id"] == plan["campaign_id"]
             and len(core["cases"]) == 1, "CANDIDATE_PLAN_MISMATCH")
    case = core["cases"][0]
    _require(case["route"] == plan["route"] and case["verify"]["status"] == "VERIFIED", "CANDIDATE_CASE_NOT_VERIFIED")
    executed = []
    for task in case["tasks"]:
        role, step = task["role"], plan["planned"][task["role"]]
        _require(task["task_id"] == plan["task_ids"][role], "CANDIDATE_TASK_MISMATCH")
        if step == "ATTEMPT":
            _require(task["status"] == "COMPLETED_CONSUMED" and task["projection"] is not None, "CANDIDATE_ROUTE_NOT_CONSUMED")
            executed.append(role)
        else:
            _require("SKIP:" + str(task["reason"]) == step and task["status"] == "SKIPPED", "CANDIDATE_UNPLANNED_ROLE")
    _require(executed == plan["requested_roles"], "CANDIDATE_ROUTE_NOT_CONSUMED")
    return {"b4_receipt_id": b4_receipt["receipt_id"], "case_id": case["case_id"], "executed_roles": executed,
            "consumer_ids": {t["role"]: t["consumer_id"] for t in case["tasks"] if t["consumer_id"]},
            "native_status": {t["role"]: t["native_status"] for t in case["tasks"] if t["native_status"]},
            "projection_sha256": {t["role"]: t["projection_sha256"] for t in case["tasks"] if t["projection_sha256"]},
            "nine_slots": [{"role": t["role"], "status": t["status"], "reason": t["reason"]} for t in case["tasks"]],
            "a8_slot": case["handoffs"]["A8"]["dependency"], "new_activity": core["new_activity"]}


def decision_id(decision: dict, plan: dict) -> str:
    return ident("decision", {"kind": decision["kind"], "policy_id": decision["policy_id"],
                              "review_id": decision["review_id"], "next_decision_key": decision["next_decision_key"],
                              "route": decision["route"], "plan_id": plan["plan_id"]})


# ------------------------------------------------------------------ R011/R012 accounting + receipt core


def accounting(selected: dict, decisions: list, learning: dict) -> dict:
    """Conserved denominators; planned vs executed kept apart; unknowns stay unknown (never a false zero)."""
    prior = selected["prior_slots"]
    _require([r["role"] for r in prior] == list(NR.ROLES) and sum(selected["prior_counts"][s.lower()]
                                                                   for s in NR.DELIVERY) == len(NR.ROLES),
             "PRIOR_DENOMINATOR_LOST")
    rows = []
    for d in decisions:
        consumed = d.get("candidate", {}).get("executed_roles", [])
        _require(set(consumed) <= set(d["plan"]["requested_roles"]), "CONSUMED_NOT_REQUESTED")
        _require((d["execution"] == "EXECUTED_NATIVE_B4") == ("candidate" in d), "EXECUTION_STATE_INVALID")
        rows.append({"kind": d["kind"], "execution": d["execution"], "requested_roles": d["plan"]["requested_roles"],
                     "consumed_roles": consumed, "plan_id": d["plan"]["plan_id"]})
    od = learning["outcome_denominators"]
    _require(od["selected_cases"] == sum(od[s.lower()] for s in LF.CASE_STATES), "OUTCOME_DENOMINATOR_LOST")
    return {"prior_b4": {"planned_slots": len(prior), "slots": prior, "a8": "SKIPPED:" + NR.FUTURE["A8"],
                         "a9": "SKIPPED:" + NR.FUTURE["A9"], "status": "UNCHANGED_HISTORICAL_DENOMINATOR"},
            "a8_successor": {"delivery": "DELIVERED_VERIFIED_ADVISORY_COMPUTATION",
                             "meaning": "VERIFIED_ADVISORY_COMPUTATION_NOT_FORECAST_IMPROVEMENT"},
            "decisions": rows,
            "samples": {"selected": od["selected_cases"], "scorable": od["scorable"],
                        "paired": learning["scoring_denominators"]["paired_intersection"],
                        "new_independent_samples": 0, "new_forecasts": 0,
                        "candidate_is": "REPEAT_USE_OF_SEALED_NATIVE_EVIDENCE_IN_A_DIFFERENT_FINITE_TASK"},
            "unknown": {"elapsed": "UNKNOWN_NOT_MEASURED", "cost": "UNKNOWN_NOT_MEASURED"},
            "new_activity": {"provider_calls": 0, "model_calls": 0, "hermes_dispatches": 0, "network_calls": 0,
                             "orders": 0, "capital_usd": 0}}


def capability() -> dict:
    rows = {}
    for cid in CAPABILITY_IDS:
        if cid in W09_ANNOTATED:
            rows[cid] = "HISTORICAL_STATUS_RETAINED_W09_SCOPED_DIAGNOSTIC_INTEGRATION_ANNOTATION_NO_UPSTREAM_PROMOTION"
        elif cid in OWNER_PENDING:
            rows[cid] = "HISTORICAL_STATUS_RETAINED_CONCEPT_ONLY_OWNER_DISPOSITION_PENDING"
        else:
            rows[cid] = "UNCHANGED"
    counts = Counter(v for v in rows.values())
    return {"rows": rows, "total": len(rows), "status_changes": 0, "w09_annotated": list(W09_ANNOTATED),
            "unchanged": counts["UNCHANGED"] + len(OWNER_PENDING), "owner_pending": list(OWNER_PENDING),
            "w07_source_rights": "OPEN", "lane_b": "SEPARATELY_OWNED_UNTOUCHED", "pr_268": "SEPARATE_UNTOUCHED"}


def build_core(*, code_identity: str, inputs: dict, intent_id: str, selected: dict, binding: dict, learning: dict,
               methods: dict, routing: dict, expected: list, routed: dict, decisions: list, sealed_inventory: dict) -> dict:
    by_kind = {d["kind"]: d for d in decisions}
    champion = by_kind[CHAMPION]["plan"]
    comparison = {"champion_plan_id": champion["plan_id"], "prior_campaign_id": selected["handoff"]["campaign_id"],
                  "distinct_from_prior": all(d["plan"]["campaign_id"] != selected["handoff"]["campaign_id"]
                                             for d in decisions)}
    _require(comparison["distinct_from_prior"], "NEXT_TASK_EQUALS_PRIOR_CAMPAIGN")
    if CANDIDATE in by_kind:
        cand = by_kind[CANDIDATE]
        added = [r for r in cand["candidate"]["executed_roles"] if r not in champion["requested_roles"]]
        _require(champion["requested_roles"] == list(MANDATORY_ROLES) and added == list(EXTENSION_ROLES)
                 and cand["plan"]["plan_id"] != champion["plan_id"], "CANDIDATE_NO_ROUTE_CHANGE")
        comparison.update(candidate_plan_id=cand["plan"]["plan_id"], retained_roles=list(MANDATORY_ROLES),
                          added_roles=added)
    if ROLLBACK in by_kind:
        back = by_kind[ROLLBACK]
        _require(back["plan"]["plan_id"] == champion["plan_id"]
                 and back["plan"]["requested_roles"] == champion["requested_roles"], "ROLLBACK_NOT_RESTORED")
        comparison.update(rollback_plan_id=back["plan"]["plan_id"], rollback_restores_champion_plan=True)
    ids = [d["decision_id"] for d in decisions]
    _require(len(set(ids)) == len(ids), "DECISION_REPEATED")
    core = {"schema_id": RECEIPT_SCHEMA, "wp_id": WP_ID, "version": VERSION, "evidence_class": EVIDENCE_CLASS,
            "code_identity": code_identity, "inputs": inputs, "intent_id": intent_id,
            "a8_return": {"b4_receipt_id": selected["b4_receipt_id"], "b4_code_identity": selected["b4_code_identity"],
                          "b4_plan_id": selected["plan_id"], "slot": selected["slot"], "case_id": selected["case_id"],
                          "route": selected["route"], "b2_receipt_id": selected["b2_receipt_id"],
                          "handoff": selected["handoff"], "lineage_sha256": sha_json(selected["lineage"]),
                          "handoff_is_approval": False},
            "forecast_binding": binding, "learning": learning, "methods": methods,
            "policy": {"chain": [{"version": p["version"], "kind": p["kind"], "route": p["route"],
                                  "policy_id": ident("policy", p)} for p in routing["policies"]],
                       "reviews": [{"review_id": e, "policy_version": r["policy_version"], "outcome": r["outcome"],
                                    "reviewer_kind": r["reviewer"]["kind"], "next_decision_key": r["next_decision_key"]}
                                   for r, e in zip(routing["reviews"], expected)],
                       "outcome": routed["outcome"], "trust_anchor": "SEPARATELY_SUPPLIED_FIXTURE_REVIEW_ID"},
            "decisions": decisions, "comparison": comparison,
            "accounting": accounting(selected, decisions, learning), "capability": capability(),
            "sealed_inventory": sealed_inventory, "authority": AUTHORITY, "claims": CLAIMS,
            "deferrals": list(DEFERRALS)}
    return json.loads(SG.canonical_bytes(core))


def finalize(core: dict) -> dict:
    return {"schema_id": RECEIPT_SCHEMA, "receipt_id": ident("receipt", core), "core": core}


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01 C8: the real cohort lane

REAL_WP_ID = PS.WP_ID
REAL_SCHEMA = "s10-learning-cohort-receipt-v1"
REAL_ACCEPTANCE_SCHEMA = "s10-learning-acceptance-v1"
REAL_POLICY_SCHEMA = "s10-forecast-route-policy-v1"
REAL_REVIEWER = {PS.FIXTURE: REVIEWER_KIND, PS.CAPTURED: "SIDE27"}
BASELINE = {"method_id": "MARKET_PRICE", "method_sha256": None}
MIN_EVENTS = 30  # independent event groups scored for both
MARGIN = Decimal("0.005")  # frozen in source: mean Brier must improve by more than this over the whole 95% interval
KEEP, PROPOSE = "KEEP_CHAMPION", "PROPOSE_CHALLENGER"
MAX_DIAGNOSED = 12


def study_rows(state: dict) -> dict:
    """One finished study as {event group: scored facts}; outcomes come from its settled, later-than-commitment labels."""
    _require(state["phase"] == "COMPLETE", "STUDY_NOT_COMPLETE")
    rows = PS.study_events(state, state["result"]["settlements"])
    return {r["event_group"]: {"market": state["events"][r["event_group"]]["market"],
                               "cutoff": (state["events"][r["event_group"]]["forecast"] or {}).get("cutoff"),
                               **{k: r[k] for k in ("decision", "p_yes", "market_p_yes", "yes", "cost_usd")}} for r in rows}


def check_acceptance(document: object, expected_id: object, origin: str, study_receipts: list) -> dict:
    """The forecasts of a real cohort count only after a separate reviewer accepted exactly these sealed studies.
    A fixture acceptance exercises the same path on fixture evidence only and is never an independent one."""
    keys = {"schema_id", "study_receipt_sha256", "reviewer", "decision"}
    _require(type(document) is dict and set(document) == keys and document["schema_id"] == REAL_ACCEPTANCE_SCHEMA, "ACCEPTANCE_INVALID")
    _require(type(expected_id) is str and expected_id == sha_json(document) and document["study_receipt_sha256"] == study_receipts,
             "ACCEPTANCE_NOT_BOUND")
    _require(document["reviewer"] == REAL_REVIEWER[origin], "ACCEPTANCE_REVIEWER_INVALID")
    _require(document["decision"] == "ACCEPTED", "FORECASTS_NOT_ACCEPTED")
    return {"acceptance_sha256": expected_id, "reviewer": document["reviewer"], "independent": origin == PS.CAPTURED,
            "authenticated": False}


def compare(challenger: dict, champion: dict | None, seen: set) -> dict:
    """Champion and challenger on the same cases, one credit for each new event group. ``champion`` None is the market price."""
    other = challenger if champion is None else champion
    key = "market_p_yes" if champion is None else "p_yes"
    _require(set(other) == set(challenger) and all(other[g][k] == row[k] for g, row in challenger.items() for k in ("market", "yes"))
             and all(other[g]["cutoff"] == row["cutoff"] for g, row in challenger.items() if None not in (other[g]["cutoff"], row["cutoff"])),
             "COHORT_CASES_DIFFER")
    fresh = {g: r for g, r in challenger.items() if g not in seen and r["market"]["market_id"] not in seen}
    both = {g: (Decimal(r["p_yes"]), Decimal(other[g][key]), r["yes"]) for g, r in sorted(fresh.items())
            if None not in (r["p_yes"], other[g][key], r["yes"])}
    counts = {"enrolled": len(challenger), "repeated_without_credit": len(challenger) - len(fresh), "scored_for_both": len(both),
              "refused": sum(r["decision"] == "REFUSED" for r in fresh.values()), "missing": sum(r["decision"] == "MISSING" for r in fresh.values()),
              "unresolved": sum(r["yes"] is None for r in fresh.values()), "not_scored": len(fresh) - len(both), "required": MIN_EVENTS}

    def spend(rows: dict) -> Decimal | None:
        costs = [rows[g]["cost_usd"] for g in fresh]
        return None if None in costs or not costs else sum(map(Decimal, costs), Decimal(0)) / len(costs)
    with localcontext() as ctx:
        ctx.prec = 50
        costs = {"challenger": spend(challenger), "champion": Decimal(0) if champion is None else spend(other)}
        cases, reasons, interval = [], [], None
        for group, (new, old, yes) in both.items():
            change = FE.score_one(new, yes)["brier"] - FE.score_one(old, yes)["brier"]
            cases.append({"event_group": group, "market_id": challenger[group]["market"]["market_id"], "challenger_p": str(new),
                          "champion_p": str(old), "yes": yes, "brier_change": PS.text(change)})
        if None in costs.values():
            reasons.append("COST_UNKNOWN")
        if len(both) < MIN_EVENTS:
            reasons.append("TOO_FEW_INDEPENDENT_EVENTS")
        if len(both) >= 2:
            mean, deviation = PS._moments([FE.score_one(n, y)["brier"] - FE.score_one(o, y)["brier"] for n, o, y in both.values()])
            half = PS.Z_TWO_SIDED * deviation / Decimal(len(both)).sqrt()
            interval = {"mean": PS.text(mean), "low": PS.text(mean - half), "high": PS.text(mean + half)}
            if mean + half >= -MARGIN:
                reasons.append("IMPROVEMENT_NOT_ABOVE_MARGIN")
        return {"counts": counts, "paired_brier_difference": interval, "margin": str(MARGIN), "cases": cases,
                "cost_per_event_usd": {k: PS.text(v) for k, v in costs.items()},
                "decision": KEEP if reasons else PROPOSE, "reasons": reasons}


def route_policy(method: dict, prior: dict | None = None) -> dict:
    return {"schema_id": REAL_POLICY_SCHEMA, "role": "A3", **{k: method[k] for k in ("method_id", "method_sha256")},
            "prior_policy_sha256": None if prior is None else sha_json(prior)}


def routed_policies(champion: dict, challenger: dict, decision: str) -> dict:
    """The next-task route. A proposal names the exact policy that a rollback restores; nothing is switched here."""
    current = route_policy(champion)
    proposed = route_policy(challenger, current) if decision == PROPOSE else None
    return {"current": current, "current_sha256": sha_json(current), "proposed": proposed,
            "status": "PENDING_INDEPENDENT_REVIEW" if proposed else "NO_CHANGE"}


def rollback_policy(policies: dict) -> dict:
    """The exact previous policy, refused unless its digest is the one the proposal was built on."""
    _require(policies["proposed"] is not None, "NOTHING_TO_ROLL_BACK")
    _require(sha_json(policies["current"]) == policies["proposed"]["prior_policy_sha256"], "ROLLBACK_NOT_RESTORED")
    return policies["current"]


def build_real(*, code_identity: str, origin: str, studies: list, acceptance: dict, champion: dict, challenger: dict, compared: dict,
               prior: list, inputs: dict) -> dict:
    policies = routed_policies(champion, challenger, compared["decision"])
    return {"schema_id": REAL_SCHEMA, "wp_id": REAL_WP_ID, "evidence_class": "LOCAL_REAL_PIT", "evidence_origin": origin,
            "evidence_ceiling": PS.CEILING[origin], "code_identity": code_identity, "studies": studies, "acceptance": acceptance,
            "champion": champion, "challenger": challenger, "comparison": compared, "policies": policies,
            "rollback": rollback_policy(policies) if policies["proposed"] else None, "prior_receipts": prior, "inputs": inputs,
            "real_improvement_established": False, "advisory_only": True, "automatic_promotion": False, "orders": 0, "capital_usd": 0}


def finalize_real(core: dict) -> dict:
    core = json.loads(SG.canonical_bytes(core))
    return {"schema_id": REAL_SCHEMA, "receipt_id": f"{REAL_SCHEMA}:sha256:{sha_json(core)}", "core": core}


def diagnosis_facts(core: dict, receipt_id: str) -> dict:
    """What a LEARNING reader may see: this receipt's worst scored cases, never a verdict to change."""
    worst = sorted(core["comparison"]["cases"], key=lambda c: (-Decimal(c["brier_change"]), c["event_group"]))[:MAX_DIAGNOSED]
    return {"receipt": receipt_id, **{c["event_group"]: f"challenger {c['challenger_p']} champion {c['champion_p']} outcome {c['yes']} "
                                                        f"brier change {c['brier_change']}" for c in worst}}
