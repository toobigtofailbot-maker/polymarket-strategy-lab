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
import json
import re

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
