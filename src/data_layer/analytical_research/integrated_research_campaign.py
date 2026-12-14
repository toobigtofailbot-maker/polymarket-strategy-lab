"""Pure joins of one integrated research campaign over the existing native receipts (S10-CAP-INTEGRATED-RESEARCH-QUAL-01).

Nothing here discovers, forecasts, scores, replays, learns or qualifies: the native producers do. This module only
selects the discovered target, restricts each role to the fields its native consumer reads, joins an advisory
specialist receipt to the campaign it belongs to, states the economic evidence that is still missing, and accounts for
the 36 capabilities and the 12 acceptance gates from observed receipts. Every result is advisory, and an unknown value
stays unknown.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import itertools
import json
import re

from src.data_layer.analytical_research import forecast_evaluation as FE
from src.data_layer.analytical_research import nine_role_coordination as NR
from src.data_layer.analytical_research import public_market_contract_parity as PMC
from src.data_layer.analytical_research import source_forecast_spine as SP
from src.data_layer.analytical_research import source_grounding as SG

WP_ID = "S10-CAP-INTEGRATED-RESEARCH-QUAL-01"
CAMPAIGN_SCHEMA = "integrated-research-campaign-v1"
PROTOCOL_SCHEMA = "integrated-prospective-protocol-v1"
VECTORS_SCHEMA = "integrated-public-identity-vectors-v1"
ACCEPTANCE_SCHEMA = "integrated-specialist-acceptance-v1"
CORPUS_CLASSES = ("SANITIZED_SYNTHETIC", "LOCAL_REAL_PIT")
EVIDENCE_CLASS = "ENGINEERED_OFFLINE"
AUTHORITY = {"advisory_only": True, "human_review_required": True, "offline_only": True, "network_calls": 0,
             "provider_calls": 0, "model_calls": 0, "orders": 0, "capital_usd": 0, "paper": False, "live": False,
             "execution": False, "strategy_mutation": False, "qualification_authority": False, "self_approval": False}
SHA1_RE = re.compile(r"[0-9a-f]{40}")
LABEL_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")


class CampaignStop(SG.GroundingStop):
    """Closed refusal with a stable code; never echoes input."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise CampaignStop(code)


def sha_json(value: object) -> str:
    return hashlib.sha256(SG.canonical_bytes(value)).hexdigest()


def _text(value: object, limit: int = 400) -> bool:
    return type(value) is str and 0 < len(value.strip()) <= limit


def _time(value: object) -> datetime:
    _require(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value) is not None, "TIMESTAMP_INVALID")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise CampaignStop("TIMESTAMP_INVALID") from None


def _decimal(value: object, code: str, *, low: str = "0", high: str | None = None) -> Decimal:
    _require(type(value) is str and len(value) <= 32, code)
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise CampaignStop(code) from None
    _require(number.is_finite() and number >= Decimal(low) and (high is None or number <= Decimal(high)), code)
    return number


# ------------------------------------------------------------------ campaign manifest and rights


def validate_campaign(value: object) -> dict:
    _require(type(value) is dict and set(value) == {"schema_id", "campaign_label", "rights", "discovery", "route"}
             and value["schema_id"] == CAMPAIGN_SCHEMA, "CAMPAIGN_FIELDS_INVALID")
    _require(type(value["campaign_label"]) is str and LABEL_RE.fullmatch(value["campaign_label"]) is not None,
             "CAMPAIGN_FIELDS_INVALID")
    rights, discovery = value["rights"], value["discovery"]
    _require(type(rights) is dict and set(rights) == {"corpus_class", "statement", "owner_grant_reference"}
             and rights["corpus_class"] in CORPUS_CLASSES and _text(rights["statement"]), "RIGHTS_NOT_CLEARED")
    real = rights["corpus_class"] == "LOCAL_REAL_PIT"  # real data needs the owner's own grant reference
    _require(_text(rights["owner_grant_reference"]) if real else rights["owner_grant_reference"] is None, "RIGHTS_NOT_CLEARED")
    _require(type(discovery) is dict and set(discovery) == {"prior_as_of", "analysis_temporal_mode",
                                                            "alpha_memory_temporal_posture"}, "CAMPAIGN_FIELDS_INVALID")
    _require(type(value["route"]) is str and value["route"] in NR.ROUTES, "CAMPAIGN_ROUTE_INVALID")
    return value


def require_prospective(forecast_cases: object, rights: dict) -> None:
    """A campaign never carries an outcome: outcomes arrive later, through the learning step."""
    _require(type(forecast_cases) is dict and type(forecast_cases.get("targets")) is list
             and all(type(t) is dict for t in forecast_cases["targets"]), "FORECAST_CASES_INVALID")
    _require(forecast_cases.get("corpus_class") == rights["corpus_class"], "RIGHTS_CORPUS_MISMATCH")
    _require(all("outcome" in t and t["outcome"] is None for t in forecast_cases["targets"]), "FUTURE_OUTCOME_IN_CAMPAIGN")


# ------------------------------------------------------------------ discovery: complete denominator, one exact target

LANES = ("core_triage_ids", "exploration_triage_ids", "audit_triage_ids")


def select_target(found: dict, grounding: dict, family_id: str) -> dict:
    """First market in native queue order that the native A1 scout admits; every observed market gets one disposition.

    ``found`` is the unmodified native discovery result over the same PIT store. A market is never replaced by a
    similar one, and a market that native memory already ties to a different family is refused, not re-labelled."""
    _require(found["summary"]["universe_id"] == grounding["universe"].alpha_universe_snapshot_id,
             "DISCOVERY_GROUNDING_UNIVERSE_MISMATCH")
    queue, by_triage, rows, chosen = found["queue"], found["by_triage"], [], None
    order = [t for lane in LANES for t in getattr(queue, lane)]
    for rank, triage_id in enumerate(order, 1):
        decision = by_triage[triage_id]
        scouted = SP.scout(grounding, decision.market_id)
        reason, known = scouted["reason"], decision.matched_hypothesis_family_ids
        if reason is None and known and family_id not in known:
            reason = "TARGET_FAMILY_MISMATCH"
        status = "REFUSED" if reason else "ADMITTED_NOT_CHOSEN" if chosen else "TARGET"
        if status == "TARGET":
            chosen = dict(scouted["target"], hypothesis_family_id=family_id, market_triage_decision_id=triage_id,
                          lane=decision.selected_lane, queue_rank=rank, priority_class=decision.priority_class,
                          matched_research_episode_ids=list(decision.matched_research_episode_ids))
        rows.append({"market_id": decision.market_id, "queue_rank": rank, "lane": decision.selected_lane,
                     "disposition": status, "reason": reason})
    for decision in found["decisions"]:
        if decision.market_triage_decision_id not in order:
            rows.append({"market_id": decision.market_id, "queue_rank": None, "lane": None,
                         "disposition": decision.final_disposition, "reason": None})
    part = found["summary"]["partition"]
    denominators = {
        "observed": len(rows), "eligible": len(rows) - part["skipped_ineligible"], "selected": len(order),
        "target": int(chosen is not None), "admitted_not_chosen": sum(r["disposition"] == "ADMITTED_NOT_CHOSEN" for r in rows),
        "refused": sum(r["disposition"] == "REFUSED" for r in rows), "deferred": part["deferred"],
        "skipped_capacity": part["skipped_capacity"], "skipped_ineligible": part["skipped_ineligible"],
        "stale": sum(any("STALE" in code for code in d.reason_codes) for d in found["decisions"])}
    _require(len(rows) == found["summary"]["observed_market_count"] == len({r["market_id"] for r in rows})
             == len(order) + part["deferred"] + part["skipped_capacity"] + part["skipped_ineligible"],
             "DISCOVERY_DENOMINATOR_INCOMPLETE")
    _require(chosen is not None, "NO_ADMISSIBLE_DISCOVERED_TARGET")
    return {"target": chosen, "rows": sorted(rows, key=lambda r: r["market_id"]), "denominators": denominators}


def cross_check_identity(document: object, grounding: dict, market_id: str) -> dict:
    """R3-27: the read-only A1 consumer of recorded CCXT-prediction identity vectors. A conflict refuses the target."""
    if document is None:
        return {"capability_id": "R3-27", "status": "NOT_SUPPLIED", "vectors": 0}
    _require(type(document) is dict and set(document) == {"schema_id", "rights_statement", "vectors"}
             and document["schema_id"] == VECTORS_SCHEMA and _text(document["rights_statement"])
             and type(document["vectors"]) is list and 0 < len(document["vectors"]) <= 64, "IDENTITY_VECTORS_INVALID")
    native = PMC.normalize_native(grounding["universe"], grounding["rules"])
    result = PMC.evaluate_ccxt_vectors(document["vectors"], native)
    mine = [r for r in result["vectors"] if r["native_market_id"] == market_id]
    _require(not any(r["native_cross_check"] == "IDENTITY_CONFLICT" for r in mine), "TARGET_IDENTITY_CONFLICT")
    agreed = [r["vector_id"] for r in mine if r["native_cross_check"] == "IDENTITY_CONSISTENT"]
    return {"capability_id": "R3-27", "status": "IDENTITY_CONSISTENT" if agreed else "TARGET_NOT_COVERED",
            "vectors": len(document["vectors"]), "status_counts": result["status_counts"],
            "cross_check_counts": result["cross_check_counts"], "target_vector_ids": agreed, "orientation": "UNPROVEN",
            "orientation_proven": result["orientation_proven"], "tradable_sides_assigned": result["tradable_sides_assigned"]}


# ------------------------------------------------------------------ nine roles: minimal contexts at the consumer call

_CHILD = ("task_index", "role", "status", "session_id", "parent_session_id", "subagent_id", "api_calls", "tokens",
          "summary_sha256")
_PAIR = {"w01": ("receipt_id", "core.witness_id", "core.episode_id", "core.provider_invocations",
                 "core.witness_body.parent_session_id"),
         "spine": ("core.w01.children", "core.w01.witness_id", "core.w01.episode_id"),
         "b2": ("core.b1a_lineage.a3_a4",)}
# exactly the members each native consumer reads; everything else in the shared case is withheld from that role
CONTEXT = {
    "A1": {"spine": ("receipt_id", "core.a1_scout"), "b2": ("core.b1a_lineage.a1_target", "core.b1a_lineage.grounding_receipt_id")},
    "A2": {"spine": ("receipt_id", "core.a2_research"),
           "b2": ("core.b1a_lineage.a2_source_allowlist", "core.b1a_lineage.a2_raw_evidence_reference_ids",
                  "core.b1a_lineage.grounding_receipt_id")},
    "A3": dict(_PAIR, spine=_PAIR["spine"] + ("core.forecast_diagnostic",)),
    "A4": _PAIR,
    "A5": {"b2": ("receipt_id", "core.a5_relations", "core.shared_case.grounding_receipt_id", "core.shared_case.target")},
    "A6": {"b2": ("receipt_id", "core.a6_wallet", "core.shared_case.grounding_receipt_id")},
    "A7": {"b2": ("receipt_id",), "b3": ("receipt_id", "core.a7_role", "core.b2_lineage", "core.point_mechanics",
                                         "core.replay_diagnostic")}}


def role_view(role: str, view: dict) -> dict:
    """The restricted copy of a native case view that one role's consumer is called with."""
    _require(role in CONTEXT, "ROLE_HAS_NO_CONTEXT")
    out: dict = {"source_kind": view["source_kind"], "receipt_id": view["receipt_id"]}
    for section, members in CONTEXT[role].items():
        out[section] = {}
        for member in members:
            source, target, parts = view[section], out[section], member.split(".")
            for part in parts[:-1]:
                source, target = source[part], target.setdefault(part, {})
            target[parts[-1]] = source[parts[-1]]
    if role in ("A3", "A4"):  # neither child ever receives an answer text, its peer's or its own: digests only
        own = int(role == "A4")
        out["w01"]["core"]["witness_body"]["children"] = [
            {k: child[k] for k in _CHILD + (("effective_tools", "cost") if i == own else ())}
            for i, child in enumerate(view["w01"]["core"]["witness_body"]["children"])]
    return json.loads(SG.canonical_bytes(out))


def role_contexts(view: dict, recorded: dict) -> list:
    """Call each native consumer with only its restricted context; the projection must equal the sealed one."""
    rows, done = [], {}
    for task in sorted(recorded["tasks"], key=lambda t: t["role"]):
        role = task["role"]
        row = {"role": role, "status": task["status"], "reason": task["reason"], "context_sha256": None,
               "withheld_receipts": None}
        if task["status"] == "COMPLETED_CONSUMED":
            context = role_view(role, view)
            consumed = NR.consume(role, context, {p: done[p] for p in NR.PREREQUISITES[role]})
            _require(consumed["projection"] == task["projection"], "ROLE_CONTEXT_PROJECTION_MISMATCH")
            done[role] = consumed["projection"]
            row.update(context_sha256=sha_json(context), withheld_receipts=sorted(
                s for s in ("b2", "b3", "spine", "w01") if view[s] is not None and s not in context))
        rows.append(row)
    return rows


# ------------------------------------------------------------------ advisory specialist evidence

SPECIALIST_PENDING = "REAL_SPECIALIST_ACCEPTANCE_PENDING"


def join_specialist(checked: dict, receipt: dict, case: dict, plan: dict, campaign: dict, *, real: bool, release: str,
                    acceptance: dict | None, acceptance_id: str | None) -> dict:
    """One natively cold-verified specialist receipt joined to this campaign's exact market, rule, clock and release."""
    _require(type(release) is str and SHA1_RE.fullmatch(release) is not None, "EXPECTED_RELEASE_MISSING")
    _require(checked["status"] == "CONSISTENT_AS_RECORDED" and checked["receipt_id"] == receipt["receipt_id"],
             "SPECIALIST_RECEIPT_NOT_CONSISTENT")
    core, target, question = receipt["core"], campaign["discovery"]["target"], case["question"]
    _require(core["best_cold_grade"] == checked["status"] and core["mode"] == checked["mode"], "SPECIALIST_GRADE_UNKNOWN")
    _require(plan["source_commit"] == release, "SPECIALIST_RELEASE_MISMATCH")
    _require(core["grounding_receipt_id"] == campaign["grounding_receipt_id"], "SPECIALIST_GROUNDING_MISMATCH")
    _require((question["market_id"], question["candidate_id"], question["rule_sha256"], case["hypothesis_family_id"])
             == tuple(target[k] for k in ("market_id", "candidate_id", "rule_sha256", "hypothesis_family_id")),
             "SPECIALIST_QUESTION_MISMATCH")
    _require(question["source_cutoff"] == campaign["as_of"], "SPECIALIST_CUTOFF_MISMATCH")
    state = SPECIALIST_PENDING if real else "SYNTHETIC_SEAM_ONLY"
    if acceptance is not None:
        _require(real, "SYNTHETIC_CANNOT_BE_ACCEPTED")
        _require(type(acceptance) is dict and set(acceptance) == {"schema_id", "receipt_id", "rubric_commitment", "reviewer",
                                                                  "decision"}
                 and acceptance["schema_id"] == ACCEPTANCE_SCHEMA and acceptance["decision"] in ("ACCEPTED", "REJECTED"),
                 "ACCEPTANCE_INVALID")
        _require(acceptance["receipt_id"] == receipt["receipt_id"]
                 and acceptance["rubric_commitment"] == core["custody"]["rubric_commitment"]
                 and acceptance["reviewer"] == "SIDE27" and acceptance_id == sha_json(acceptance), "ACCEPTANCE_NOT_BOUND")
        state = "INDEPENDENTLY_" + acceptance["decision"] + "_AS_RECORDED"
    return {"specialist_receipt_id": receipt["receipt_id"], "mode": core["mode"], "grade": checked["status"],
            "evidence_class": core["evidence_class"], "acceptance_status": core["acceptance_status"],
            "provider_invocations": core["provider_invocations"], "cost": core["cost"], "limits": list(checked["limits"]),
            "release": release, "episode_id": core["episode_id"], "witness_id": core["witness_id"],
            "rubric_commitment": core["custody"]["rubric_commitment"], "independent_acceptance": state,
            "acceptance_authenticated": False, "operational_acceptance": False, "advisory_only": True}


def next_triage(found: dict, market_id: str, episode_id: str) -> dict:
    """The native downstream consumer: the next discovery pass reads the specialist episode from Alpha memory."""
    rows = [d for d in found["decisions"] if d.market_id == market_id]
    _require(len(rows) == 1 and episode_id in rows[0].matched_research_episode_ids, "SPECIALIST_EPISODE_NOT_CONSUMED")
    row = rows[0]
    return {"consumer": "alpha_discovery.build_pre_allocation_triage_bases", "market_triage_decision_id": row.market_triage_decision_id,
            "queue_id": found["summary"]["queue_id"], "alpha_registry_head": found["summary"]["alpha_registry_head"],
            "priority_class": row.priority_class, "reopen_disposition": row.reopen_disposition,
            "reason_codes": list(row.reason_codes), "matched_research_episode_ids": list(row.matched_research_episode_ids)}


# ------------------------------------------------------------------ prospective protocol and economic evidence

NO_TRADE_CODES = ("ANY_REQUIRED_COST_UNKNOWN", "BOOK_OR_PRICE_MISSING", "EVIDENCE_STALE", "NET_EDGE_BELOW_THRESHOLD",
                  "RULE_OR_MARKET_CHANGED", "SAMPLE_INSUFFICIENT")


def _fields(value: object, keys: set, code: str) -> dict:
    _require(type(value) is dict and set(value) == keys, code)
    return value


def _count(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def validate_protocol(value: object, campaign: dict) -> dict:
    """A prospective study frozen before its window opens. It plans work; only a separate owner grant can run it."""
    doc = _fields(value, {"schema_id", "target", "cohort", "split", "capture", "thresholds", "costs",
                          "adverse_slippage_per_share", "capacity", "stop", "authorization"}, "PROTOCOL_FIELDS_INVALID")
    _require(doc["schema_id"] == PROTOCOL_SCHEMA, "PROTOCOL_FIELDS_INVALID")
    _require(doc["authorization"] == "SEPARATE_OWNER_GRANT_REQUIRED", "PROTOCOL_AUTHORITY_INVALID")
    chosen = campaign["discovery"]["target"]
    _require(doc["target"] == {k: chosen[k] for k in ("market_id", "candidate_id", "hypothesis_family_id", "rule_sha256")},
             "PROTOCOL_TARGET_MISMATCH")
    cohort = _fields(doc["cohort"], {"selection_rule", "event_group_key", "min_independent_events", "exclusions"},
                     "PROTOCOL_COHORT_INVALID")
    _require(_text(cohort["selection_rule"]) and cohort["event_group_key"] == "event_id"
             and _count(cohort["min_independent_events"], 30, 100_000) and type(cohort["exclusions"]) is list
             and all(_text(x) for x in cohort["exclusions"]), "PROTOCOL_COHORT_INVALID")
    split = _fields(doc["split"], {"development_end", "holdout_start", "holdout_end", "embargo_seconds"}, "PROTOCOL_SPLIT_INVALID")
    ends, start, stop = (_time(split[k]) for k in ("development_end", "holdout_start", "holdout_end"))
    _require(_count(split["embargo_seconds"], 1, 366 * 86400) and (start - ends).total_seconds() >= split["embargo_seconds"]
             and start < stop, "PROTOCOL_SPLIT_INVALID")
    capture = _fields(doc["capture"], {"sources", "window_start", "window_end", "cadence_seconds", "max_requests"},
                      "PROTOCOL_CAPTURE_INVALID")
    _require(type(capture["sources"]) is list and len(capture["sources"]) > 0 and all(
        type(s) is dict and set(s) == {"source", "rights_basis"} and _text(s["source"]) and _text(s["rights_basis"])
        for s in capture["sources"]), "PROTOCOL_RIGHTS_MISSING")
    _require(_count(capture["cadence_seconds"], 1, 86400) and _count(capture["max_requests"], 1, 1_000_000)
             and _time(capture["window_start"]) < ends and _time(capture["window_end"]) >= stop, "PROTOCOL_CAPTURE_INVALID")
    _require(_time(capture["window_start"]) > _time(campaign["as_of"]), "PROTOCOL_NOT_PROSPECTIVE")
    limits = _fields(doc["thresholds"], {"min_net_edge_per_share", "max_brier_minus_market", "confidence_level"},
                     "PROTOCOL_THRESHOLD_INVALID")
    _require(_decimal(limits["min_net_edge_per_share"], "PROTOCOL_THRESHOLD_INVALID", high="1") > 0, "PROTOCOL_THRESHOLD_INVALID")
    _decimal(limits["max_brier_minus_market"], "PROTOCOL_THRESHOLD_INVALID", low="-1", high="0")
    _decimal(limits["confidence_level"], "PROTOCOL_THRESHOLD_INVALID", low="0.9", high="0.999")
    for cost in _fields(doc["costs"], {"operating_usd_per_trade", "provider_usd_per_decision"}, "PROTOCOL_COST_INVALID").values():
        if cost is not None:  # null is an honest UNKNOWN and blocks every edge claim below
            _decimal(cost, "PROTOCOL_COST_INVALID")
    slips = doc["adverse_slippage_per_share"]
    _require(type(slips) is list and 1 <= len(slips) <= 8
             and all(_decimal(s, "PROTOCOL_ADVERSE_CASES_MISSING", high="1") > 0 for s in slips), "PROTOCOL_ADVERSE_CASES_MISSING")
    capacity = _fields(doc["capacity"], {"min_shares", "max_notional_usd"}, "PROTOCOL_CAPACITY_INVALID")
    _require(all(_decimal(c, "PROTOCOL_CAPACITY_INVALID") > 0 for c in capacity.values()), "PROTOCOL_CAPACITY_INVALID")
    rules = _fields(doc["stop"], {"max_capture_failures", "no_trade_on"}, "PROTOCOL_STOP_INVALID")
    _require(_count(rules["max_capture_failures"], 1, 1000) and rules["no_trade_on"] == list(NO_TRADE_CODES),
             "PROTOCOL_STOP_INVALID")
    return doc


def net_edges(methods: dict, b3: dict, protocol: dict) -> dict:
    """Per native forecast method, USDC per share: p(side) - executable price - fee - operating cost - adverse slippage.

    Held to resolution, one decision per trade; an earlier exit would add its own costs. The executable price already contains the depth-walk slippage. Any
    missing input makes the result UNKNOWN, and a market-derived method is never an independent edge source. Arithmetic on fixtures is a diagnostic, not evidence."""
    point, leg = b3["point_mechanics"], b3["b2_lineage"]["selected"]["leg"]
    price, fee, shares = (point["mechanics"][k]["value"]
                          for k in ("weighted_execution_price", "fee_upper_bound_usd", "visible_fill_shares"))
    operating = list(protocol["costs"].values())
    usable = point["status"] == "FEASIBLE" and None not in (price, fee, shares) and Decimal(shares) > 0
    rows = {}
    for method, row in sorted(methods.items()):
        out = {"independent_of_market": row["lineage"] == "EXOGENOUS", "gross": None, "net": None, "adverse": None}
        if row["p_yes"] is None:
            verdict = "UNKNOWN_FORECAST_ABSTAINED"
        elif not usable:
            verdict = "UNKNOWN_EXECUTION"
        else:
            p = Decimal(row["p_yes"]) if leg["side"] == "YES" else 1 - Decimal(row["p_yes"])
            gross, verdict = p - Decimal(price), "UNKNOWN_COST"
            out["gross"] = str(gross)
            if None not in operating:
                net = gross - (Decimal(fee) + sum(map(Decimal, operating))) / Decimal(shares)
                adverse = [net - Decimal(s) for s in protocol["adverse_slippage_per_share"]]
                below = min(adverse) < Decimal(protocol["thresholds"]["min_net_edge_per_share"])
                verdict = "NO_TRADE_ADVERSE_NET_EDGE" if below else "ABOVE_THRESHOLD_DIAGNOSTIC_ONLY"
                out.update(net=str(net), adverse=[str(a) for a in adverse])
        rows[method] = dict(out, verdict=verdict)
    return rows


def economics(campaign: dict, forecast_core: dict, b3: dict | None, protocol: dict) -> dict:
    """What is known, what is unknown, and every blocker between this evidence and a qualification review."""
    case_id, wp170 = campaign["forecast"]["case_id"], forecast_core["wp170"]
    events = len({t["event_group"] for t in forecast_core["targets"] if t["status"] == "SELECTED"})
    required = protocol["cohort"]["min_independent_events"]
    checks = {"EVIDENCE_IS_SYNTHETIC": campaign["rights"]["corpus_class"] != "SANITIZED_SYNTHETIC",
              "WP170_EXPERIMENT_UNBOUND": wp170["status"] == "WP170_REFERENCES_VERIFIED_READ_ONLY_MEMBERSHIP_MAPPED",
              "SAMPLE_INSUFFICIENT": events >= required,
              "FORECAST_SCORING_DIAGNOSTIC_ONLY": forecast_core["score_status"] != "DIAGNOSTIC_ONLY",
              "PROSPECTIVE_PROTOCOL_NOT_EXECUTED": False,  # nothing in this package can run the study
              "EXECUTION_ECONOMICS_NOT_SUPPLIED": b3 is not None}
    execution = edges = None
    if b3 is not None:
        point, replay = b3["point_mechanics"], b3["replay_diagnostic"]
        facts = {k: point["mechanics"][k]["value"] for k in (
            "best_bid", "best_ask", "spread", "weighted_execution_price", "slippage_per_share", "fee_upper_bound_usd",
            "visible_fill_shares", "price_bound_capacity_shares", "fill_ratio")}
        capacity, wp173 = facts["price_bound_capacity_shares"], replay["wp173"] or {}
        paid = facts["weighted_execution_price"], facts["visible_fill_shares"]
        edges = net_edges(forecast_core["forecasts"][case_id]["methods"], b3, protocol)
        checks.update({
            "POINT_MECHANICS_NOT_FEASIBLE": point["status"] == "FEASIBLE", "SPREAD_UNKNOWN": facts["spread"] is not None,
            "CAPACITY_BELOW_PROTOCOL": capacity is not None and Decimal(capacity) >= Decimal(protocol["capacity"]["min_shares"]),
            "NOTIONAL_UNKNOWN_OR_ABOVE_PROTOCOL": None not in paid and Decimal(paid[0]) * Decimal(paid[1]) <= Decimal(
                protocol["capacity"]["max_notional_usd"]),
            "OPERATING_COST_UNKNOWN": None not in protocol["costs"].values(),
            "BOOK_CONTINUITY_UNPROVEN": replay["window"] is not None and replay["window"]["continuity_complete"] is True,
            "WP173_ADMISSION_ABSENT": wp173.get("binding_created") is True,
            "NO_INDEPENDENT_NET_EDGE_ABOVE_THRESHOLD": any(
                e["independent_of_market"] and e["verdict"] == "ABOVE_THRESHOLD_DIAGNOSTIC_ONLY" for e in edges.values()),
            **{"UNKNOWN_" + k.upper(): v is not None for k, v in point["frozen_unknowns"].items()}})
        execution = {"point_status": point["status"], "mechanics": facts, "fee_exactness": point["fee_exactness"],
                     "unknowns": dict(point["frozen_unknowns"]), "replay_status": replay["status"],
                     "wp172_status": (replay["assessment"] or {}).get("status"), "wp173_refusal": wp173.get("refusal_code"),
                     "fill_claimed": False, "profit_claimed": False}
    return {"wp170": {k: wp170[k] for k in ("status", "experiment_id", "split_assignment_id", "membership")},
            "independent_events": events, "required_independent_events": required, "execution": execution,
            "net_edge_per_share": edges, "blockers": sorted(k for k, ok in checks.items() if not ok),
            "decision": "NOT_QUALIFIED", "qualification_claim": False,
            "next_authority": "SEPARATE_OWNER_GRANT_FOR_PROSPECTIVE_CAPTURE"}


# ------------------------------------------------------------------ the 36 capabilities

_UP, _GOLD, _NATIVE = ("UPSTREAM_CALLABLE_EXECUTED_OFFLINE", "UPSTREAM_LOCAL_EXECUTION_GOLDEN_PINNED",
                       "NATIVE_ONLY_CONSUMED_OFFLINE")
_SEP, _CONCEPT, _BLOCKED, _LANE_B = ("NATIVE_SEPARATE_NOT_LINKED", "CONCEPT_OR_STATIC_ONLY", "PROVIDER_OR_RIGHTS_BLOCKED",
                                     "LANE_B_SEPARATE")
_LINKED = (_UP, _GOLD, _NATIVE)
_EQ = "DECIDE_EQUIVALENCE: accept the native adaptation as it is, or order the original upstream call"
_OUT = "DECIDE_RIGHTS: grant source access, retention and rate limits, or record non-adoption"
_W07 = "DECIDE_W07: the separate W07 source-rights decision"
_LB = "WAIT_LANE_B: take the accepted Lane B artifact when its owner hands it over"
_CO = "DECIDE_CONCEPT_ONLY: accept the vocabulary or concept use, or record non-adoption"
_W14 = "DECIDE_GRANT: the W14B one-campaign specialist grant"
_COHORT = "DECIDE_GRANT: the prospective cohort capture"
# id: (W12 grade, recommendation, exact remaining evidence, exact owner decision)
BASELINE = {
    "R3-01": (_BLOCKED, "DEFER", "a real ForecastBot run; its dependency closure is not installed",
              "DECIDE_GRANT: one bounded model-provider run"),
    "R3-01-SOURCE_ARCHIVE": (_UP, "KEEP", "real archived source bytes with rights", "DECIDE_GRANT: one rights-cleared source capture"),
    "R3-02": (_NATIVE, "ADAPT", "30 valid labelled retrieval cases", _EQ),
    "R3-03": (_UP, "KEEP", "one resolver-backed real relation", "DECIDE_GRANT: one dated public relation capture"),
    "R3-03-FEES": (_UP, "KEEP", "a dated current venue fee schedule", "DECIDE_GRANT: one dated public fee capture"),
    "R3-04": (_NATIVE, "DEFER", "a Kairos settlement source and its rights", _OUT),
    "R3-05": (_UP, "CONNECT", "a real provider run with independent acceptance", _W14),
    "R3-05-CITATIONS": (_NATIVE, "ADAPT", "semantic citation truth over genuine model children", _W14),
    "R3-06": (_NATIVE, "ADAPT", "the original Benchmarker was never executed (LGPL-3.0)", _EQ),
    "R3-07": (_BLOCKED, "DEFER", "PMXT source rights, version and caps", _OUT),
    "R3-07-ROUTER": (_BLOCKED, "DEFER", "a PMXT Router call grant", _OUT),
    "R3-08": (_BLOCKED, "DEFER", "Agent-Reach channel, retention and rate rights", _OUT),
    "R3-09": (_BLOCKED, "DEFER", "Synpath history rights and real coverage", _W07),
    "R3-09-BOOK_GAPS": (_BLOCKED, "DEFER", "Synpath continuity rights", _W07),
    "R3-10": (_BLOCKED, "DEFER", "odds vendor access and data", _OUT),
    "R3-10-WANG": (_NATIVE, "ADAPT", "the original estimate_mle needs an absent dependency", _EQ),
    "R3-11": (_NATIVE, "DEFER", "the original implication extractor needs model calls", _EQ),
    "R3-12": (_GOLD, "KEEP", "one real frozen cohort", _COHORT),
    "R3-12-SAMPLER": (_GOLD, "KEEP", "one real frozen cohort", _COHORT),
    "R3-13": (_BLOCKED, "DEFER", "LSE macro licence, schema and rate", _OUT),
    "R3-14": (_BLOCKED, "DEFER", "historical trades dataset licence and retention", _OUT),
    "R3-15": (_LANE_B, "DEFER", "an accepted Lane B fill-calibration artifact", _LB),
    "R3-16": (_LANE_B, "DEFER", "an accepted Lane B maker-fill artifact", _LB),
    "R3-17": (_LANE_B, "DEFER", "an accepted Lane B quoting artifact", _LB),
    "R3-18": (_BLOCKED, "DEFER", "no declared licence; provider dependencies", "DECIDE_NON_ADOPTION: record it, or obtain a licence"),
    "R3-19": (_NATIVE, "DEFER", "the original tri-state matcher was never executed", _EQ),
    "R3-20": (_GOLD, "KEEP", "owner acceptance of the metric parity", "DECIDE_PARITY: accept the recorded metric parity"),
    "R3-21": (_CONCEPT, "KEEP", "the original server was never installed", _CO),
    "R3-22": (_GOLD, "KEEP", "owner acceptance of the metric parity (GPL-3.0, never vendored)",
              "DECIDE_PARITY: accept the parity and the licence posture"),
    "R3-23": (_UP, "KEEP", "one live public typed page", "DECIDE_GRANT: one bounded public read"),
    "R3-24": (_CONCEPT, "DEFER", "no established need for the TypeScript SDK", "DECIDE_NON_ADOPTION: record it"),
    "R3-25": (_CONCEPT, "ADAPT", "no stream client; static inspection only", _CO),
    "R3-26": (_LANE_B, "DEFER", "an accepted Lane B replay artifact", _LB),
    "R3-27": (_SEP, "CONNECT", "a dated real CCXT-prediction vector; orientation stays unproven",
              "DECIDE_GRANT: one rights-cleared public vector"),
    "R3-28": (_BLOCKED, "DEFER", "Kalshi terms and source", _OUT),
    "R3-29": (_CONCEPT, "KEEP", "the original enum was never imported", _CO)}


def observe(*, spine: dict, w01: dict, b2: dict, b3: dict | None, identity: dict, methods: dict | None, a9: dict | None) -> dict:
    """Per capability, what a sealed receipt of this run records for the original method (never a source import)."""
    a2 = spine["a2_research"]
    calls = {"R3-01-SOURCE_ARCHIVE": ("B1A", _UP, a2["metaculus"]["invocations"]["quality.evaluate"]),
             "R3-02": ("B1A", _NATIVE, int(bool(spine["capability_touched"]["R3-02"]))),
             "R3-05": ("W01", _UP, min(w01["witness_body"]["upstream_calls_observed"].values())),
             "R3-05-CITATIONS": ("W01", _NATIVE, sum(w01["cooperation"]["cooperation"]["claim_status_counts"].values())),
             "R3-23": ("B1A", _UP, a2["sdk"]["mock_transport_requests"])}
    for key, row in b2["capability"]["touched"].items():
        if row["call"] in ("TRUE_VENDORED_UPSTREAM_CALL", "NATIVE_ONLY"):
            calls[key] = ("B2", _UP if row["call"] == "TRUE_VENDORED_UPSTREAM_CALL" else _NATIVE, 1)
    for row in (methods or {}).get("capability_register", []):
        executed = row["method_class"].startswith("UPSTREAM_CALLABLE_EXECUTED_LOCALLY")
        if executed or row["method_class"].startswith("SOURCE_PORT"):
            calls[row["capability"]] = ("METHODS", _GOLD if executed else _NATIVE, 1)
    if identity["status"] == "IDENTITY_CONSISTENT":
        calls["R3-27"] = ("DISCOVERY", _NATIVE, len(identity["target_vector_ids"]))
    silent = {k for k, r in (b3["capability_ledger"]["touched"] if b3 else {}).items() if r["call"] == "NOT_INVOKED"}
    silent |= {k for k, r in (a9["capability"]["rows"] if a9 else {}).items() if r.get("upstream_invoked") is False}
    return {"calls": calls, "recorded_not_invoked": sorted(silent - set(calls))}


def dispositions(matrix: list, observed: dict) -> dict:
    """All 36 frozen ids, one row each, graded from this run's observations against the W12 baseline."""
    ids, calls, rows = [r["capability_id"] for r in matrix], observed["calls"], []
    _require(len(ids) == 36 and set(ids) == set(BASELINE) and set(calls) <= set(ids), "CAPABILITY_ID_SET_INVALID")
    for frozen in matrix:
        key = frozen["capability_id"]
        grade, recommendation, evidence, decision = BASELINE[key]
        producer, seen, count = calls.get(key, (None, None, None))
        connected = grade == _SEP and seen == _NATIVE
        _require(seen is None or ((seen == grade or connected) and type(count) is int and count > 0),
                 "CAPABILITY_GRADE_NOT_SUPPORTED")
        change = ("CONNECTED_BY_THIS_PACKAGE" if connected else "REOBSERVED" if seen
                  else "NOT_OBSERVED_IN_THIS_RUN" if grade in _LINKED else "UNCHANGED_OPEN")
        rows.append({"capability_id": key, "original_repo": frozen["original_repo"], "pinned_commit": frozen["pinned_commit"],
                     "status_at_plan": frozen["capability_status_at_plan"], "baseline_grade": grade, "observed_grade": seen,
                     "observed_in": producer, "change": change, "recommendation": recommendation,
                     "recorded_not_invoked": key in observed["recorded_not_invoked"], "missing_evidence": evidence,
                     "owner_decision_required": decision, "owner_disposition": "PENDING",
                     "operational_status": "NOT_OPERATIONALLY_ACCEPTED"})
    return {"rows": rows, "total": len(rows), "owner_accepted": 0,
            "change_counts": {c: sum(r["change"] == c for r in rows) for c in sorted({r["change"] for r in rows})},
            "unlinked": sum(r["observed_grade"] is None for r in rows),
            "w07": "SEPARATE_OPEN", "lane_b": "SEPARATELY_OWNED_UNTOUCHED", "pr_268": "SEPARATE_UNTOUCHED"}


# ------------------------------------------------------------------ the 12 acceptance gates

GATES = ("NINE_REAL_ROLES", "HERMES_A3_A4", "MARKET_SOURCE_PIT", "MULTI_SOURCE_SPECIALISTS", "FORECAST_WP170_INTERFACE",
         "WP172_WP173_READ_ECONOMICS", "RISK_OMS_RECONCILIATION", "LEARNING_AND_IMPROVEMENT", "COORDINATOR_RECOVERY",
         "CONTROL_CENTER_HOST", "SOURCE_RIGHTS", "INDEPENDENT_GOVERNANCE")


def gate_ledger(*, roles: int, wp170: bool, wp172: bool, wp173: bool, cycles: int, proposal: bool, recovery: bool,
                specialist: str, corpus_class: str, unlinked: int) -> dict:
    """PASS here only means: observed offline in this run. No gate is operational and none is approved by the executor."""
    _require(all(type(v) is bool for v in (wp170, wp172, wp173, proposal, recovery)), "GATE_FACTS_INVALID")
    ledger = {
        "NINE_REAL_ROLES": (False, f"{roles} of 9 roles consumed offline; A3 and A4 have no accepted real run"),
        "HERMES_A3_A4": (specialist == "INDEPENDENTLY_ACCEPTED_AS_RECORDED",
                         "a real specialist run with independent acceptance; now " + specialist),
        "MARKET_SOURCE_PIT": (corpus_class == "LOCAL_REAL_PIT", "a rights-cleared real PIT corpus; now " + corpus_class),
        "MULTI_SOURCE_SPECIALISTS": (False, f"{unlinked} of 36 capabilities have no call observed in this run"),
        "FORECAST_WP170_INTERFACE": (wp170, "interface only; no real cohort or released holdout"),
        "WP172_WP173_READ_ECONOMICS": (wp172 and wp173, "diagnostic only; fee currentness and book continuity are open"),
        "RISK_OMS_RECONCILIATION": (False, "no admitted intent reaches risk or OMS, by design of this package"),
        "LEARNING_AND_IMPROVEMENT": (cycles >= 2 and proposal, "no improvement demonstrated and no new independent sample"),
        "COORDINATOR_RECOVERY": (recovery, "trusted local storage; no external attestation"),
        "CONTROL_CENTER_HOST": (False, "deployed-host currentness was not observed"),
        "SOURCE_RIGHTS": (False, "owner rights decisions are open for the blocked capabilities"),
        "INDEPENDENT_GOVERNANCE": (False, "the Side27 review and the owner merge decision are pending")}
    return {gate: {"technical": "PASS" if ok else "INCONCLUSIVE", "evidence_class": EVIDENCE_CLASS, "limit": limit}
            for gate, (ok, limit) in ledger.items()}


def decide(ledger: dict, rows: list, approvals: list) -> str:
    """The one label this package may give the whole system; approvals can never be supplied by the executor."""
    _require(approvals == [], "EXECUTOR_APPROVAL_REFUSED")
    _require(tuple(ledger) == GATES and all(g["technical"] in ("PASS", "INCONCLUSIVE", "FAIL") and _text(g["limit"])
                                            and g["evidence_class"] == EVIDENCE_CLASS for g in ledger.values()),
             "EVIDENCE_PROMOTION_REFUSED")
    _require(len(rows) == 36 and all(r["owner_disposition"] == "PENDING" and r["operational_status"] == "NOT_OPERATIONALLY_ACCEPTED"
                                     for r in rows), "OWNER_DISPOSITION_NOT_EXECUTOR_OWNED")
    return "INTEGRATION_INCOMPLETE"


# ------------------------------------------------------------------ S10-CAP-INTEGRATED-LIVE-OPS-01: the accepted research hand-off

LIVE_OPS_WP_ID = "S10-CAP-INTEGRATED-LIVE-OPS-01"
FIXTURE_ACCEPTANCE_SCHEMA = "s10-fixture-specialist-acceptance-v1"
CEILINGS = {"CONTROLLED_FIXTURE": "TECHNICAL_ONLY", "RECORDED_CAPTURE": "CONSISTENT_AS_RECORDED"}
SPECIALIST_METHOD = "SPECIALIST_P2_PROBABILITY"
MAX_FORECAST_AGE_SECONDS = 86_400  # an accepted forecast is only usable on the day of its source cutoff
RELATION_OF = {"IMPLIES": "IMPLICATION", "EXCLUDES": "EXCLUSIVITY"}  # no native model proves EQUIVALENT


def accept_specialist(batch: dict, campaign: dict, *, origin: str, release: str, acceptance: object, acceptance_id: object) -> dict:
    """The native binding checks plus one acceptance. A recorded run needs the independent document. A fixture has its own
    document, which is never counted as independent acceptance."""
    _require(origin in CEILINGS, "EVIDENCE_ORIGIN_INVALID")
    real = origin == "RECORDED_CAPTURE"
    joined = join_specialist(batch["checked"], {"receipt_id": batch["receipt_id"], "core": batch["core"]}, batch["case"], batch["plan"],
                             campaign, real=real, release=release, acceptance=acceptance if real else None,
                             acceptance_id=acceptance_id if real else None)
    _require(acceptance is not None, "SPECIALIST_NOT_ACCEPTED")
    if real:
        _require(joined["independent_acceptance"] == "INDEPENDENTLY_ACCEPTED_AS_RECORDED", "SPECIALIST_NOT_ACCEPTED")
        return dict(joined, forecast_acceptance=joined["independent_acceptance"])
    _require(acceptance == {"schema_id": FIXTURE_ACCEPTANCE_SCHEMA, "receipt_id": batch["receipt_id"], "reviewer": "FIXTURE_ONLY",
                            "decision": "ACCEPTED", "rubric_commitment": joined["rubric_commitment"]}
             and acceptance_id == sha_json(acceptance), "FIXTURE_ACCEPTANCE_INVALID")
    return dict(joined, forecast_acceptance="FIXTURE_ACCEPTANCE_NOT_INDEPENDENT")


def specialist_method(batch: dict) -> str:
    """The digest that names this forecast producer: its contract, policy, provider route and worker code."""
    return sha_json({"method": SPECIALIST_METHOD, "contract": batch["case"]["contract"],
                     **{k: batch["plan"][k] for k in ("policy_id", "route", "worker_sha256")}})


def forecast_handoff(batch: dict, campaign: dict, cases: dict, forecast_core: dict, economics: dict) -> dict:
    """The accepted probability as one named candidate in the native scorer, and the proof that A7 priced exactly this forecast."""
    maker, falsifier = batch["roles"]
    _require(maker["status"] == "ACCEPTED" and batch["cooperation"]["outcome"] == "CITATIONS_VERIFIED_REVIEW_REQUIRED",
             "SPECIALIST_FORECAST_REFUSED")
    given, target, market = economics["forecast"], campaign["discovery"]["target"], economics["market"]
    _require((market["market_id"], market["condition_id"], sorted(market["token_ids"])) == (
        target["market_id"].rsplit(":", 1)[-1], target["condition_id"], sorted(t.rsplit(":", 1)[-1] for t in target["token_ids"])),
        "ECONOMICS_MARKET_MISMATCH")
    p_yes, method = maker["output"]["p_yes"], specialist_method(batch)
    _require((given["source_receipt_id"], given["p_yes"], given["method_sha256"], given["cutoff"]) == (
        batch["receipt_id"], p_yes, method, campaign["as_of"]), "ECONOMICS_FORECAST_MISMATCH")
    age = (_time(economics["decision"]["decided_at"]) - _time(campaign["as_of"])).total_seconds()
    _require(0 <= age <= MAX_FORECAST_AGE_SECONDS, "SPECIALIST_FORECAST_STALE")
    case_id, native = campaign["forecast"]["case_id"], forecast_core["forecasts"]
    _require(case_id in native, "FORECAST_CASE_MISSING")
    scored = FE.score_diagnostic_candidate(
        {c["case_id"]: c for c in cases["targets"]}, forecast_core["targets"], native,
        {"method_id": SPECIALIST_METHOD, "lineage": "EXOGENOUS", "p_yes": {c: p_yes if c == case_id else None for c in native}},
        cases["corpus_class"], cases["scoring_cutoff"])
    return {"case_id": case_id, "method_id": SPECIALIST_METHOD, "method_sha256": method, "p_yes": p_yes,
            "bounds": [maker["output"]["p_low"], maker["output"]["p_high"]], "age_seconds": int(age),
            "native_p_yes": {m: row["p_yes"] for m, row in sorted(native[case_id]["methods"].items())},
            "falsifier": {"status": falsifier["status"], "reason": falsifier["reason"],
                          "p_yes": falsifier["output"] and falsifier["output"]["p_yes"]},
            "score": {k: scored[k] for k in ("scorer", "denominators", "methods", "lift_status")}}


def triage_rows(found: dict) -> list:
    """The native queue as (market, lane, priority), in native order."""
    order = [t for lane in LANES for t in getattr(found["queue"], lane)]
    return [{"market_id": d.market_id, "lane": d.selected_lane, "priority_class": d.priority_class}
            for d in (found["by_triage"][t] for t in order)]


def triage_facts(rows: list) -> dict:
    return {r["market_id"].rsplit(":", 1)[-1]: f"lane {r['lane']} priority {r['priority_class']} native rank {n}"
            for n, r in enumerate(rows[:16], 1)}  # 16 is the role input limit


def market_notes(rows: list, batch: dict) -> dict:
    """P1: the ranking may only order markets that the native queue left tied; claims go to the citation ledger. Advisory."""
    scout, reader = batch["roles"]
    order = [r["market_id"] for r in rows]
    if scout["status"] == "ACCEPTED":
        place = {m: n for n, m in enumerate(scout["output"]["ranking"])}
        order = [r["market_id"] for _, tied in itertools.groupby(rows, key=lambda r: (r["lane"], r["priority_class"]))
                 for r in sorted(tied, key=lambda r: place.get(r["market_id"].rsplit(":", 1)[-1], len(place)))]
    native = [r["market_id"] for r in rows]
    return {"role_receipt_id": batch["receipt_id"], "scout": {"status": scout["status"], "reason": scout["reason"]},
            "native_order": native, "order_for_attention": order, "moved": sum(a != b for a, b in zip(native, order)),
            "researcher": {"status": reader["status"], "reason": reader["reason"]},
            "claims": reader["output"]["claims"] if reader["output"] else [],
            "contradictions": reader["output"]["contradictions"] if reader["output"] else [],
            "target_changed": False, "advisory_only": True}


def relation_facts(universe, rel_core: dict, wallet: dict) -> tuple:
    """What P3 may see: the questions of markets that the native relation run covers, and the admitted wallet facts."""
    covered = {m for r in rel_core["results"] for m in r["market_ids"]}
    questions = {m.market_id.rsplit(":", 1)[-1]: m.question_text and m.question_text[:300] for m in universe.markets if m.market_id in covered}
    if wallet["status"] != "ADMITTED":
        return questions, {}
    seen, strength = wallet["assessment"], wallet["profile"]["sample_strength"]
    return questions, {"target_events": str(seen["target_eligible_events"]), "sample": json.dumps(strength, sort_keys=True)[:300], **{
        f"delay_{d['delay_seconds']}s": f"{d['status']} eligible {d['eligible_event_count']} of {d['considered_event_count']}, after costs "
        f"{d['worst_scenario_price_difference_after_costs']} to {d['best_scenario_price_difference_after_costs']}"
        for d in seen["delay_results"]}}


def relation_notes(batch: dict, rel_core: dict, a5: dict, wallet: dict) -> dict:
    """P3: each hypothesis is looked up in the native relation models; the native disposition stands, whatever the note says."""
    linked, reader = batch["roles"]
    abstained = {s["model_id"]: s["reason"] for s in a5["selected"]}
    rows = []
    for note in linked["output"]["relations"] if linked["output"] else []:
        relation, pair = RELATION_OF.get(note["kind"]), [note["left"], note["right"]]
        models = [r for r in rel_core["results"] if relation is not None and r["relation"] == relation and len(r["market_ids"]) == 2
                  and (lambda ids: ids == pair if relation == "IMPLICATION" else sorted(ids) == sorted(pair))(
                      [m.rsplit(":", 1)[-1] for m in r["market_ids"]])]
        rows.append({k: note[k] for k in ("left", "right", "kind")} | {
            "native": [{"model_id": r["model_id"], "disposition": r["disposition"], "abstention": abstained.get(r["model_id"])} for r in models],
            "status": "NO_NATIVE_MODEL" if not models else "SUPPORTED_BY_NATIVE_MODEL" if all(
                r["disposition"] == "FORMAL_VALID" for r in models) else "NOT_SUPPORTED_BY_NATIVE_MODEL"})
    return {"role_receipt_id": batch["receipt_id"], "relations": {"status": linked["status"], "reason": linked["reason"], "rows": rows},
            "wallet": {"status": reader["status"], "reason": reader["reason"], "reading": reader["output"] and reader["output"]["reading"],
                       "native_status": wallet["status"], "native_reason": wallet["reason"]},
            "advisory_only": True}


# ------------------------------------------------------------------ 36 capabilities and 12 gates over linked real-lane receipts

# id: the disposition that Side27 delegated in the frozen specification; it is a development decision, never an acceptance
SIDE27 = {
    "R3-01": "ADAPT", "R3-01-SOURCE_ARCHIVE": "KEEP/CONNECT", "R3-02": "KEEP/ADAPT", "R3-03": "KEEP/CONNECT", "R3-03-FEES": "KEEP/CONNECT",
    "R3-04": "DEFER/SUBSTITUTE", "R3-05": "KEEP/CONNECT", "R3-05-CITATIONS": "KEEP/CONNECT", "R3-06": "ADAPT", "R3-07": "DEFER/SUBSTITUTE",
    "R3-07-ROUTER": "DEFER/SUBSTITUTE", "R3-08": "DEFER", "R3-09": "DEFER/SUBSTITUTE", "R3-09-BOOK_GAPS": "DEFER/SUBSTITUTE",
    "R3-10": "DEFER", "R3-10-WANG": "ADAPT", "R3-11": "ADAPT/CONNECT", "R3-12": "KEEP/CONNECT", "R3-12-SAMPLER": "KEEP/CONNECT",
    "R3-13": "DEFER", "R3-14": "DEFER/SUBSTITUTE", "R3-15": "CONNECT WHEN AVAILABLE", "R3-16": "CONNECT WHEN AVAILABLE",
    "R3-17": "CONNECT WHEN AVAILABLE", "R3-18": "REJECT", "R3-19": "ADAPT", "R3-20": "KEEP", "R3-21": "ADAPT CONCEPT ONLY", "R3-22": "KEEP",
    "R3-23": "KEEP/CONNECT", "R3-24": "REJECT", "R3-25": "ADAPT", "R3-26": "CONNECT WHEN AVAILABLE", "R3-27": "ADAPT/CONNECT",
    "R3-28": "DEFER", "R3-29": "ADAPT CONCEPT ONLY"}
# receipt kind: (the capabilities whose native method it exercises, the gates it is evidence for)
REAL_LANES = {
    "RESEARCH": (("R3-01-SOURCE_ARCHIVE", "R3-02", "R3-03", "R3-05", "R3-05-CITATIONS", "R3-11"), ("HERMES_A3_A4", "MARKET_SOURCE_PIT")),
    "ECONOMICS": (("R3-03-FEES", "R3-25"), ("WP172_WP173_READ_ECONOMICS", "MARKET_SOURCE_PIT")),
    "STUDY": (("R3-12",), ("FORECAST_WP170_INTERFACE",)), "LEARNING": ((), ("LEARNING_AND_IMPROVEMENT",)),
    "IMPROVEMENT": ((), ("LEARNING_AND_IMPROVEMENT",)), "PAPER": ((), ("RISK_OMS_RECONCILIATION",))}


def one_chain(study_sha256: str | None, learning: dict | None, improvement: dict | None) -> None:
    """Receipts that are counted together must have read each other, not only share an origin."""
    _require(None in (study_sha256, learning) or study_sha256 in [s["study_receipt_sha256"] for s in learning["core"]["studies"]],
             "RECEIPTS_NOT_ONE_CHAIN")
    _require(None in (learning, improvement) or improvement["core"]["learning"]["learning_receipt_id"] == learning["receipt_id"],
             "RECEIPTS_NOT_ONE_CHAIN")


def account(matrix: list, historical: dict, receipts: list) -> dict:
    """Every original id and gate with five separate answers. A fixture can never fill the real-evidence field.

    ``historical`` is the core of one sealed readiness receipt. ``receipts`` are verified real-lane receipts:
    {kind, receipt_id, evidence_origin}. Nothing here can accept anything: both acceptance fields are constants."""
    rows, gates = historical["capabilities"]["rows"], historical["gates"]
    _require([r["capability_id"] for r in rows] == [m["capability_id"] for m in matrix] and len(rows) == 36
             and {r["capability_id"] for r in rows} == set(SIDE27) == set(BASELINE) and set(gates) == set(GATES), "CAPABILITY_ID_SET_INVALID")
    gates = {g: gates[g] for g in GATES}  # a sealed receipt stores its keys sorted
    decide(gates, rows, [])  # the native promotion checks on the sealed rows and gates
    _require(all(type(r) is dict and set(r) == {"kind", "receipt_id", "evidence_origin"} and r["kind"] in REAL_LANES
                 and _text(r["receipt_id"]) for r in receipts) and len({r["kind"] for r in receipts}) == len(receipts), "REAL_RECEIPTS_INVALID")
    origins = {r["evidence_origin"] for r in receipts}
    _require(len(origins) <= 1 and origins <= set(CEILINGS), "EVIDENCE_ORIGIN_MIXED")
    origin = origins.pop() if origins else None

    def linked(index: int, key: str) -> dict:
        ids = [r["receipt_id"] for r in receipts if key in REAL_LANES[r["kind"]][index]]
        return {"technical_receipts": ids, "real_evidence_grade": CEILINGS[origin] if ids and origin == "RECORDED_CAPTURE" else "NONE"}
    table = [{"capability_id": r["capability_id"], "original_repo": r["original_repo"], "pinned_commit": r["pinned_commit"],
              "historical_grade": r["baseline_grade"], "offline_grade": r["observed_grade"], **linked(0, r["capability_id"]),
              "side27_disposition": SIDE27[r["capability_id"]], "side27_acceptance": "PENDING", "owner_acceptance": "PENDING",
              "missing_evidence": r["missing_evidence"]} for r in rows]
    ledger = {g: {"offline_technical": gates[g]["technical"], "limit": gates[g]["limit"], **linked(1, g), "side27_acceptance": "PENDING",
                  "owner_acceptance": "PENDING"} for g in GATES}
    return {"rows": table, "gates": ledger, "total": 36, "evidence_origin": origin, "accepted": 0,
            "offline_calls": sum(r["offline_grade"] is not None for r in table),
            "real_evidence": sum(r["real_evidence_grade"] != "NONE" for r in table),
            "w07": "SEPARATE_OPEN", "lane_b": "SEPARATELY_OWNED_UNTOUCHED", "pr_268": "SEPARATE_UNTOUCHED",
            "full_system_state": "INTEGRATION_INCOMPLETE"}
