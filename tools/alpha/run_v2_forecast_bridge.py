"""Offline bridge between one V2 campaign event and the native P2 forecaster/falsifier (S10-CAP-V2-FORECAST-READINESS-01).

  method   --origin CONTROLLED_FIXTURE|RECORDED_CAPTURE  the method digest a protocol must name before the window
  prepare  --root ROOT --event GROUP --sources FILE --out DIR
                                                         native grounding and the exact native P2 case for one enrolled event
  subject  --root ROOT --event GROUP --batch DIR --registry FILE --specialist-acceptance FILE
                                                         what an independent reviewer must name; it writes nothing
Third-version campaigns and development rehearsals, which forecast a reserved market before its price is read:
  prepare-set  --root ROOT --sources FILE --out DIR      one case per waiting market of the last reservation, over one registry
  plans        --root ROOT --prepared DIR --pin-root DIR --work-root DIR --selection FILE --out DIR
                                                         the exact native plans and the unsigned list of what the owner must supply

Example: python -B tools/alpha/run_v2_forecast_bridge.py method --origin RECORDED_CAPTURE

``prepare`` reads only the verified campaign bytes and the given local source files. The owner then runs the native
``run_hermes_provider_specialists.py plan-real`` and its batch under the native grants; this module has no transport, grant,
credential or acceptance writer. ``run_v2_prospective_campaign.py study --step forecast`` is the only way into the journal.

Output is one JSON line without paths. Exit codes: 0 done, 1 refused.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from src.data_layer import point_in_time_market_research as PIT  # noqa: E402
from src.data_layer.analytical_research import alpha_factory as AF  # noqa: E402
from src.data_layer.analytical_research import alpha_factory_registry as AFR  # noqa: E402
from src.data_layer.analytical_research import integrated_research_campaign as IC  # noqa: E402
from src.data_layer.analytical_research import operational_research_session as ORS  # noqa: E402
from src.data_layer.analytical_research import prospective_study as PS  # noqa: E402
from src.data_layer.analytical_research import research_cooperation as HC  # noqa: E402
from src.data_layer.analytical_research import source_forecast_spine as SP  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from src.data_layer.analytical_research import v2_prospective_campaign as C  # noqa: E402
from src.data_layer.point_in_time_market_research import research_provenance as RP  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS  # noqa: E402
from tools.alpha import run_hermes_provider_specialists as OP  # noqa: E402
from tools.alpha import run_near_term_market_screener as N  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402
from tools.alpha import run_v2_prospective_campaign as R  # noqa: E402

VERSION = "s10-v2-forecast-bridge-v1"
MAX_FILES, MAX_BYTES, SOURCE_BYTES = 2000, 64 * C.MIB, C.MIB
STOPS = (IC.CampaignStop, HC.CoopStop, SG.GroundingStop, DS.DelegationRefusal, SP.SpineStop)
POLICY = {"schema_version": "1.0.0", "policy_version": VERSION, "eligible_market_statuses": ["open"], "metadata_freshness_seconds": 300,
          "order_book_freshness_seconds": 30, "resolution_rule_freshness_seconds": 300, "soft_last_trade_price_abs_delta": "0.1",
          "soft_mid_price_abs_delta": "0.1", "soft_spread_abs_delta": "0.05", "soft_top_depth_relative_delta": "0.25", "queue_capacity": 4,
          "exploration_slots": 1, "audit_slots": 1, "max_per_category": 2, "audit_seed": VERSION,
          "research_archetype_taxonomy_version": "alpha-archetypes/1", "advisory_only": True, "no_execution_authority": True,
          "no_strategy_authority": True, "no_qualification_authority": True}


def method(origin: str) -> str:
    """The native method digest of this worktree's P2 producer: contract, policy, provider route and worker code."""
    mode = {PS.FIXTURE: DS.CUSTODY_SYNTHETIC, PS.CAPTURED: DS.CUSTODY_REAL}.get(origin)
    PS.require(mode is not None, "EVIDENCE_ORIGIN_INVALID")
    plan = {"policy_id": OP._custody_policy(mode, {"contract": C.P2_CONTRACT}).policy_id, "route": dict(DS.PROVIDER_ROUTE),
            "worker_sha256": SG.sha256_hex(Path(DS.__file__).read_bytes())}
    return IC.specialist_method({"case": {"contract": C.P2_CONTRACT}, "plan": plan})


# ------------------------------------------------------------------ the one market behind one enrolled event


def _event(c: dict, group: str) -> dict:
    """The enrolled row and the exact Gamma market it came from, rebuilt from the chunk's original bytes."""
    if C.is_v3(c["plan"]):
        return _reserved_event(c, group)
    PS.require(c["state"]["protocol"] is not None and C.is_v2(c["state"]["protocol"]), "SECOND_VERSION_ONLY")
    event = c["state"]["events"].get(group)
    PS.require(event is not None, "EVENT_NOT_ENROLLED")
    for index, marker in enumerate(c["markers"]):
        manifest = R._manifest(c, "CHUNK", marker["ordinal"]) if marker["operation"] == "CHUNK" else None
        if manifest is not None and PS.digest(manifest) == event["chunk_sha256"]:
            break
    else:
        raise PS.StudyStop("CAPTURE_NOT_FOUND")
    tape = R._recheck(c, index)["tape"]
    rows = [r for item in manifest["core"]["markets"] if (r := item["row"]) is not None and r["event_group"] == group]
    PS.require(len(rows) == 1 and all(event[k] == v for k, v in rows[0].items()), "CAPTURE_ROW_MISMATCH")
    return _source(tape, event)


def _reserved_event(c: dict, group: str) -> dict:
    """The same for a reserved market, which has no price yet. After the freeze it must also stand in the journal."""
    for index, marker in enumerate(c["markers"]):
        manifest = R._manifest(c, "RESERVATION", marker["ordinal"]) if marker["operation"] == "RESERVATION" else None
        rows = [] if manifest is None else [e for e in manifest["core"]["events"] if e["event_group"] == group]
        if rows:
            break
    else:
        raise PS.StudyStop("EVENT_NOT_ENROLLED")
    event = {**rows[0], "reserved_at": manifest["core"]["reserved_at"], "chunk_sha256": PS.digest(manifest)}
    if R._counted(c, marker):
        kept = c["state"]["events"].get(group)
        PS.require(kept is not None, "EVENT_NOT_ENROLLED")
        PS.require(all(kept[k] == v for k, v in event.items()), "CAPTURE_ROW_MISMATCH")
    return _source(R._recheck(c, index)["tape"], event)


def _known_at(event: dict) -> str:
    """The instant the forecaster may know everything up to: the reservation, or in the older version the decision."""
    return event["reserved_at"] if "reserved_at" in event else event["decided_at"]


def _source(tape, event: dict) -> dict:
    for receipt in tape.receipts:
        if receipt["endpoint_kind"] != "DISCOVERY" or receipt["raw_file"] is None:
            continue
        for market in N.source_body(receipt, tape.body):
            if str(market.get("id")) == event["market"]["market_id"] and R.P._terms(market) and \
                    R.P._terms(market)["rule_sha256"] == event["rule_sha256"]:
                return _facts(event, market, receipt)
    raise PS.StudyStop("CAPTURE_NOT_FOUND")


def _facts(event: dict, market: dict, receipt: dict) -> dict:
    question, rule = market["question"], market["description"]
    PS.require(SG.sha256_hex(question.encode("utf-8")) == event["question_sha256"] and SG.sha256_hex(rule.encode("utf-8")) == event["rule_text_sha256"]
               and market["conditionId"] == event["market"]["condition_id"], "CAPTURE_ROW_MISMATCH")
    reason = C.p2_ineligible(event["labels"], question, rule)
    PS.require(reason is None, str(reason))
    return {"event": event, "question": question, "rule": rule, "received_at": receipt["received_utc"], "page_sha256": receipt["raw_sha256"],
            "page_bytes": receipt["byte_count"], "url": receipt["url"], "category": str(market.get("category") or "uncategorized").casefold(),
            "as_of": RP.canonicalize_utc_timestamp(_known_at(event)), "market_id": "market:polymarket:" + event["market"]["market_id"],
            "event_id": "event:polymarket:" + event["event_group"].split(":", 1)[1]}


def _payload(facts: dict) -> dict:
    """The market in the source's own order: index 0 first, no label renamed."""
    event = facts["event"]
    return {"market_status": "open", "outcome_labels": list(event["labels"]), "question_text": facts["question"],
            "token_ids": ["token:polymarket:" + t for t in event["market"]["token_ids"]], "condition_id": event["market"]["condition_id"],
            "category": facts["category"], "resolution_date": event["cutoff"]}


def _built(result) -> object:
    PS.require(result.is_valid, "NATIVE_RECORD_REFUSED")
    return result.record


def _pit_records(facts: dict, captured: bool) -> list:
    market, seen = facts["event"]["market"]["market_id"], facts["received_at"]
    base = {"schema_id": "point-in-time-market-research-record", "schema_version": "1.0.0", "ingestion_batch_id": "batch:v2:" + facts["page_sha256"],
            "event_time": None, "observed_time": seen, "ingestion_time": seen, "classification": "PRIMARY_ASSERTION", "lineage_parent_ids": [],
            "supersedes_record_version_id": None, "normalizer_version": VERSION, "validator_version": "pit-native", "parameter_set_id": VERSION,
            "human_review_required": False}
    place = {"platform_id": "platform:polymarket", "event_id": facts["event_id"], "market_id": facts["market_id"], "lifecycle_state": "NORMALIZED_ACCEPTED"}
    page = _built(PIT.build_source_snapshot({
        **base, "record_family": "SOURCE_SNAPSHOT", "lifecycle_state": "RAW_CAPTURED", "snapshot_id": "snapshot:v2:page:" + market,
        "source_id": "source:polymarket:gamma-markets", "source_type": "POLYMARKET_PUBLIC_API" if captured else "SANITIZED_SYNTHETIC_SOURCE",
        "access_classification": "PUBLIC" if captured else "SANITIZED_SYNTHETIC", "source_reference": facts["url"].split("?")[0],
        "retrieval_method": "CAMPAIGN_CAPTURE", "retrieval_version": VERSION, "media_type": "application/json", "byte_length": facts["page_bytes"],
        "raw_content_sha256": facts["page_sha256"], "prior_source_snapshot_id": None, "upstream_revision": None,
        "canonical_payload": {"content_class": "MARKET_PAGE"}}))
    meta = _built(PIT.build_market_observation({
        **base, **place, "record_family": "MARKET_OBSERVATION", "observation_kind": "MARKET_METADATA", "snapshot_id": "snapshot:v2:meta:" + market,
        "token_id": None, "source_id": "source:polymarket:gamma-markets", "source_assertion_id": "assertion:v2:meta:" + market,
        "source_snapshot_id": "source-snapshot:v2:meta:" + market, "canonical_payload": _payload(facts)}))
    rule = _built(PIT.build_resolution_rule_snapshot({
        **base, **place, "record_family": "RESOLUTION_RULE_SNAPSHOT", "snapshot_id": "snapshot:v2:rule:" + market,
        "resolution_source_id": "resolution-source:polymarket:primary", "source_snapshot_id": page.envelope.source_snapshot_id,
        "rule_content_sha256": facts["event"]["rule_text_sha256"], "source_declared_effective_time": None,
        "source_hierarchy_rank": "PRIMARY_RESOLUTION_SOURCE", "ambiguity_labels": ["NONE_IDENTIFIED"], "human_review_state": "NOT_REVIEWED",
        "canonical_payload": {"rule_content": "BY_DIGEST"}}))
    return [page, meta, rule]


def _alpha_records(facts: dict) -> tuple:
    """(source reference, candidate, family): one campaign-local question, a pure function of the captured market."""
    market = facts["event"]["market"]["market_id"]
    source = _built(AF.build_research_source_reference({
        "source_kind": "PUBLIC_HTTPS", "source_class": "PUBLIC_MARKET_DATA", "source_locator": "https://gamma-api.polymarket.com/markets",
        "title": "Captured market page", "observed_at": facts["received_at"], "content_sha256": facts["page_sha256"], "provenance": VERSION}))
    scope, mechanism = f"v2-campaign-{market}", "v2-index-0-probability"
    candidate = _built(AF.build_opportunity_candidate({
        "candidate_version": "v1", "title": f"V2 campaign event {market}", "research_question": "How likely is the index-0 outcome?",
        "thesis": "A grounded estimate may differ from the market midpoint.", "subject_refs": [facts["market_id"]], "evidence_lanes": ["FUNDAMENTAL"],
        "scope_key": scope, "mechanism_hint": mechanism, "novelty_dimensions": {"subject_keys": [market], "scope_key": scope, "mechanism_key": mechanism},
        "discovery_provenance": VERSION, "human_review_required": True}))
    family = _built(AF.build_hypothesis_family({
        "family_version": "v1", "family_name": "V2 index-0 probability", "mechanism_key": mechanism, "mechanism_dimensions": {"producer": C.P2_CONTRACT},
        "falsifiable_theme": "the estimate is no better than the market midpoint", "predecessor_family_id": None, "creation_provenance": VERSION,
        "human_review_required": True}))
    return source, candidate, family


def p2_case(facts: dict, labels: list, rights: str) -> dict:
    """The native case. ``p_yes`` can only mean outcome index 0: the labels were checked and the proposition says so in words."""
    source, candidate, family = _alpha_records(facts)
    roles = DS.ROLE_CONTRACTS[C.P2_CONTRACT][0]
    return {"schema_id": OP.BATCH_CASE_SCHEMA, "contract": C.P2_CONTRACT, "supplied": {roles[0]: C.rule_items(facts["rule"]), roles[1]: []},
            "question": {"question_id": "q-" + facts["event"]["market"]["market_id"], "market_id": facts["market_id"],
                         "candidate_id": candidate.candidate_id, "source_cutoff": facts["as_of"], "rule_sha256": facts["event"]["rule_text_sha256"],
                         "source_allowlist": labels},
            "research_question": f'The market resolves YES when outcome index 0, labeled "Yes", wins. The supplied rule items are its exact rule. '
                                 f'{facts["question"]}',
            "hypothesis_family_id": family.hypothesis_family_id, "source_reference_ids": [source.source_reference_id],
            "evidence_lanes": ["FUNDAMENTAL"], "rights_statement": rights, "control_plane_refresh": 1}


# ------------------------------------------------------------------ prepare


SOURCE_FIELDS = ("label file url http_status media_type source_publish_time public_available_time local_first_seen_time ingestion_time "
                 "rights_basis_sha256 provider_transfer_allowed")


def prepare(root: object, group: str, sources_path: object, out_path: object) -> dict:
    """Native grounding plus the exact P2 case in a new private folder. The given sources must predate the decision."""
    c, (given, _) = R.load(R._root(root)), R._input(sources_path)
    facts, out = _event(c, group), _new_folder(c, out_path)
    entries = _entries(c, facts, given)
    out.mkdir(mode=0o700)
    _registry(out / "alpha.sqlite3", [facts])
    made = _case(c, facts, entries, given["rights_statement"], out, out / "alpha.sqlite3")
    return {"status": "CASE_PREPARED", **made, "contract": C.P2_CONTRACT, "proposition": "INDEX_0_YES", "as_of": facts["as_of"], "sources": len(entries),
            "provider_calls": 0}


def _new_folder(c: dict, path: object) -> Path:
    out = N.safe(path)
    PS.require(not out.exists() and not out.is_relative_to(c["root"]) and not c["root"].is_relative_to(out), "OUTPUT_OVERLAPS_INPUT")
    return out


def _entries(c: dict, facts: dict, given: object) -> list[dict]:
    """The given local sources as native grounding entries: each with a rights basis that covers the provider, and none too old."""
    PS._fields(given, "rights_statement sources", "SOURCES_INVALID")
    PS.require(type(given["sources"]) is list and 0 < len(given["sources"]) <= 8, "SOURCES_INVALID")
    protocol, entries = c["state"]["protocol"], []
    bound = protocol["sequencing"]["source_age_seconds"] if C.is_v3(protocol) else C.NATIVE_FORECAST_AGE if C.is_v3(c["plan"]) else None
    for item in given["sources"]:
        PS._fields(item, SOURCE_FIELDS, "SOURCES_INVALID")
        PS._match(PS._SHA_RE, item["rights_basis_sha256"], "SOURCE_RIGHTS_UNRESOLVED")
        PS.require(item["provider_transfer_allowed"] is True, "SOURCE_RIGHTS_UNRESOLVED")
        PS.require(bound is None or (PS.when(_known_at(facts["event"])) - PS.when(item["local_first_seen_time"], "SOURCES_INVALID")).total_seconds() <= bound,
                   "SOURCE_STALE")
        raw = N.read_bytes(item["file"], SOURCE_BYTES)
        entries.append({"source_label": item["label"], "market_id": facts["market_id"], "file": str(N.safe(item["file"])),
                        **{k: item[k] for k in SOURCE_FIELDS.split()[2:9]}, "capture_mode": "PROSPECTIVE_LOCAL_CAPTURE",
                        "declared_sha256": SG.sha256_hex(raw), "revision_time": None})
    return entries


def _registry(path: Path, all_facts: list[dict]) -> None:
    """One native registry with the records of every given market; a page or family that two markets share is one record."""
    records: list = []
    for facts in all_facts:
        records += [r for r in _alpha_records(facts) if r not in records]
    PS.require(AFR.initialize_alpha_factory_registry(path).is_valid and AFR.append_alpha_factory_records(path, records).is_valid, "NATIVE_STORE_REFUSED")


def _case(c: dict, facts: dict, entries: list, rights: str, out: Path, alpha: Path, last: bool = True) -> dict:
    """The native record store, grounding and case of one market inside ``out``. ``last``: this case is the one that is asked. The paper
    system makes another one from it, which has room for a longer rule, and checks that one."""
    captured = c["plan"]["evidence_origin"] == PS.CAPTURED
    pit, rule = out / "pit.sqlite3", out / "rule.txt"
    PS.require(PIT.initialize_point_in_time_record_store(pit).is_valid and PIT.append_point_in_time_records(pit, _pit_records(facts, captured)).is_valid,
               "NATIVE_STORE_REFUSED")
    R._seal_raw(rule, facts["rule"].encode("utf-8"))
    R._seal_raw(out / "grounding_case.json", SG.canonical_bytes({
        "schema_id": SG.CASE_SCHEMA, "case_label": "v2-campaign", "corpus_class": "LOCAL_REAL_PIT" if captured else "SANITIZED_SYNTHETIC",
        "pit_store": str(pit), "alpha_registry": str(alpha), "policy": POLICY, "as_of": facts["as_of"],
        "rule_texts": [{"market_id": facts["market_id"], "file": str(rule)}], "sources": entries,
        "queries": [{"query_id": "q-" + facts["event"]["market"]["market_id"], "text": facts["question"], "category_hint": None,
                     "relevant_market_ids": [facts["market_id"]]}]}))
    SGCLI.run(out / "grounding_case.json", out / "grounding")
    case = p2_case(facts, sorted(e["source_label"] for e in entries), rights)
    target = _target(facts, SP.load_grounding(out / "grounding"), case)
    R._seal_raw(out / "case.json", SG.canonical_bytes(case))
    if last:
        OP.parse_real_case((out / "case.json").read_bytes())
    return {"case_sha256": SG.sha256_hex((out / "case.json").read_bytes()), "grounding_receipt_id": target["grounding_receipt_id"]}


# ------------------------------------------------------------------ one bounded set: cases, exact native plans, unsigned owner list

PREPARED_SCHEMA, CHECKLIST_SCHEMA = "s10-v2-prepared-set-v1", "s10-v2-specialist-set-checklist-v1"


def _waiting(c: dict) -> tuple[list[str], int]:
    """(markets of the last reservation without a forecast, in the frozen order; how many one native set can hold)."""
    protocol = c["state"]["protocol"]
    if protocol is not None:
        return [g for g, e in c["state"]["events"].items() if e["disposed_at"] is None], C.set_capacity(protocol["producer"]["workflow"])
    found = [m for x in R._marked(c, "RESERVATION") if (m := R._manifest(c, "RESERVATION", x["ordinal"])) is not None]
    return [e["event_group"] for e in found[-1]["core"]["events"]] if found else [], 1  # development has no measured workflow yet


def prepare_set(root: object, sources_path: object, out_path: object) -> dict:
    """One native case per named market. A waiting market without sources is left out here and later stated missing, never replaced."""
    c, (given, _) = R.load(R._root(root)), R._input(sources_path)
    PS.require(C.is_v3(c["plan"]), "THIRD_VERSION_ONLY")
    waiting, capacity = _waiting(c)
    PS._fields(given, "events", "SOURCES_INVALID")
    PS.require(type(given["events"]) is dict and bool(given["events"]) and set(given["events"]) <= set(waiting), "EVENT_NOT_WAITING")
    PS.require(len(given["events"]) <= capacity, "SET_ABOVE_CAPACITY")
    out, chosen = _new_folder(c, out_path), [g for g in waiting if g in given["events"]]
    all_facts = [_event(c, g) for g in chosen]
    entries = [_entries(c, f, given["events"][g]) for f, g in zip(all_facts, chosen)]
    out.mkdir(mode=0o700)
    _registry(out / "alpha.sqlite3", all_facts)
    rows = []
    for number, (group, facts, sources) in enumerate(zip(chosen, all_facts, entries), 1):
        folder = out / f"event-{number:02d}"
        folder.mkdir(mode=0o700)
        rows.append({"event_group": group, "folder": folder.name,
                     **_case(c, facts, sources, given["events"][group]["rights_statement"], folder, out / "alpha.sqlite3")})
    R._seal(out / "set.json", {"schema_id": PREPARED_SCHEMA, "plan_sha256": c["plan_sha256"], "events": rows})
    return {"status": "SET_PREPARED", "cases": len(rows), "waiting": len(waiting), "without_sources": len(waiting) - len(rows), "safe_plans": capacity,
            "native_plan_limit": ORS.MAX_PLANS, "provider_calls": 0}


def plans(root: object, prepared_path: object, pin_root: object, work_root: object, selection: object, out_path: object) -> dict:
    """The native ``plan_real`` for each prepared case, and one unsigned list of everything only the owner can add. The native
    command writes the plans; no grant, operator record, rubric, set id, host or approval is filled in here."""
    c, prepared = R.load(R._root(root)), N.safe(prepared_path)
    found = N.read_record(prepared / "set.json")
    PS._fields(found, "schema_id plan_sha256 events", "PREPARED_SET_INVALID")
    PS.require(found["schema_id"] == PREPARED_SCHEMA and found["plan_sha256"] == c["plan_sha256"], "PREPARED_SET_INVALID")
    waiting, capacity = _waiting(c)
    PS.require([e["event_group"] for e in found["events"]] == [g for g in waiting if g in {e["event_group"] for e in found["events"]}]
               and 0 < len(found["events"]) <= capacity, "EVENT_NOT_WAITING")
    out = _new_folder(c, out_path)
    out.mkdir(mode=0o700)
    mode, rows, skipped = {PS.FIXTURE: DS.CUSTODY_SYNTHETIC, PS.CAPTURED: DS.CUSTODY_REAL}[c["plan"]["evidence_origin"]], [], []
    for number, item in enumerate(found["events"], 1):
        folder, scratch = prepared / item["folder"], out / f"plan-{number:02d}"
        PS.require(SG.sha256_hex(N.read_bytes(folder / "case.json")) == item["case_sha256"], "PREPARED_SET_INVALID")
        made = OP.plan_real(folder / "case.json", folder / "grounding", scratch, Path(pin_root), Path(work_root), Path(selection), mode=mode)
        if made["status"] != "PLAN_WRITTEN":
            skipped.append({"contract": made["contract"], "reason_code": made["reason_code"], "case_sha256": item["case_sha256"]})
            continue
        PS.require(made["source_commit"] == c["plan"]["release"], "RELEASE_MISMATCH")
        rows.append({"event_group": item["event_group"], "contract": C.P2_CONTRACT, "case_sha256": item["case_sha256"],
                     **{k: made[k] for k in ("plan_sha256", "preflight_alias", "specialist_alias", "runtime_profile_sha256", "code_identity")},
                     "inputs": {"plan": str(scratch / "operator_plan.json"), "case": str(folder / "case.json"), "grounding_scratch": str(folder / "grounding"),
                                "selection": str(selection), "grant": None, "preflight_record": None, "specialist_record": None}})
    workflow = c["state"]["protocol"]["producer"]["workflow"] if c["state"]["protocol"] else None
    R._seal(out / "checklist.json", {
        "schema_id": CHECKLIST_SCHEMA, "status": "UNSIGNED_NOTHING_APPROVED", "registry": str(prepared / "alpha.sqlite3"), "plans": rows,
        # The native set document as far as software can know it. Every null is the owner's, and the native command refuses a null.
        "batch_set": {"schema_id": ORS.SET_SCHEMA, "set_id": None, "approved_by": None, "release": c["plan"]["release"], "host_id": None, "set_root": None,
                      "valid_until_ns": None, "skipped": skipped,
                      "plans": [{"plan_sha256": r["plan_sha256"], "contract": r["contract"], "rubric_commitment": None} for r in rows]},
        "owner_supplies": {"per_plan": ["grant", "preflight_record", "specialist_record", "rubric_commitment"],
                           "per_set": ["set_id", "approved_by", "host_id", "set_root", "valid_until_ns", "typed digest of the exact set bytes"]},
        "limits": {"safe_plans": capacity, "native_plan_limit": ORS.MAX_PLANS, "grant_seconds": C.GRANT_SECONDS,
                   "seconds_left_at_each_admission": C.ADMISSION_MARGIN, "batch_seconds": C.P2_HOST_SECONDS, "workflow": workflow}})
    return {"status": "PLANS_WRITTEN", "plans": len(rows), "skipped": len(skipped), "safe_plans": capacity, "owner_grants_needed": len(rows),
            "operator_records_needed": 2 * len(rows), "checklist_sha256": SG.sha256_hex(N.read_bytes(out / "checklist.json")), "approved": False,
            "provider_calls": 0}


def _target(facts: dict, grounding: dict, case: dict) -> dict:
    """The native campaign target, after every identity in the grounding equals the captured market."""
    event, code = facts["event"], "GROUNDING_NOT_THIS_EVENT"
    found = SP.scout(grounding, facts["market_id"])
    PS.require(found["status"] == "ADMITTED", "GROUNDING_TARGET_REFUSED")
    target = found["target"]
    PS.require((target["market_id"], target["event_id"], target["condition_id"], sorted(target["token_ids"]), target["question_sha256"], target["rule_sha256"]) == (
        facts["market_id"], facts["event_id"], event["market"]["condition_id"], sorted(_payload(facts)["token_ids"]), event["question_sha256"],
        event["rule_text_sha256"]) and grounding["as_of"] == facts["as_of"], code)
    # The native universe sorts labels and positions, so their order is read from the retained record itself.
    store = PIT.load_and_verify_point_in_time_record_store(grounding["inputs"] / "pit.sqlite3")
    PS.require(store.is_valid, code)
    metadata = [PS._loads(r.canonical_payload_json.encode("utf-8")) for r in store.snapshot.records if getattr(r, "observation_kind", None) == "MARKET_METADATA"
                and getattr(r, "market_id", None) == facts["market_id"]]
    PS.require(metadata == [_payload(facts)], "ORDERED_POSITIONS_MISMATCH")
    rows = grounding["core"]["sources"]["entries"]
    PS.require(bool(rows) and len(grounding["core"]["sources"]["accepted_references"]) == len(rows) and all(r["reason"] is None for r in rows),
               "SOURCE_NOT_GROUNDED")  # a source the native clock or byte check left out is not part of any case
    labels = sorted(s["source_label"] for s in grounding["frozen"]["sources"])
    PS.require(SG.canonical_bytes(case) == SG.canonical_bytes(p2_case(facts, labels, case["rights_statement"])), "CASE_NOT_THIS_EVENT")
    return {"discovery": {"target": {**target, "hypothesis_family_id": case["hypothesis_family_id"]}}, "grounding_receipt_id": grounding["receipt_id"],
            "as_of": grounding["as_of"]}


# ------------------------------------------------------------------ verified receipt -> forecast


def verified(c: dict, group: str, batch_path: Path, registry: Path, acceptance: object) -> dict:
    """One native P2 batch, cold-verified, joined to exactly this event and accepted by the native rule. Nothing here trusts a
    stated probability or digest, and nothing here can accept."""
    facts, plan = _event(c, group), c["plan"]
    try:
        batch = OP.read_batch(batch_path, registry, C.P2_CONTRACT, plan["evidence_origin"])
        grounding = SP.load_grounding(Path(batch_path) / "inputs" / "grounding")
        campaign = _target(facts, grounding, batch["case"])
        joined = IC.accept_specialist(batch, campaign, origin=plan["evidence_origin"], release=plan["release"], acceptance=acceptance,
                                      acceptance_id=None if acceptance is None else IC.sha_json(acceptance))
    except STOPS as stop:
        raise PS.StudyStop(str(stop)) from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise PS.StudyStop("SPECIALIST_RECEIPT_UNREADABLE") from None
    maker, falsifier = batch["roles"]
    PS.require(maker["status"] == "ACCEPTED" and falsifier["status"] == "ACCEPTED"
               and batch["cooperation"]["outcome"] == "CITATIONS_VERIFIED_REVIEW_REQUIRED", "SPECIALIST_FORECAST_REFUSED")
    PS.require(batch["core"]["cost"] == "UNKNOWN", "SPECIALIST_COST_UNSUPPORTED")  # the native receipt states no money figure, so neither does the journal
    return {"p0": C.plain(PS._probability(maker["output"]["p_yes"], "FORECAST_INVALID")), "method_sha256": IC.specialist_method(batch),
            "producer": {"receipt_id": batch["receipt_id"], "rubric_commitment": joined["rubric_commitment"],
                         "specialist_acceptance_sha256": IC.sha_json(acceptance), "specialist_state": joined["forecast_acceptance"],
                         "grounding_receipt_id": grounding["receipt_id"], "case_sha256": batch["plan"]["case_sha256"],
                         "registry_head": batch["core"]["registry_head_after"], "plan_sha256": batch["core"]["custody"]["plan_sha256"],
                         "as_of": _known_at(facts["event"]), **_reservation(facts["event"], grounding)}}


def _reservation(event: dict, grounding: dict) -> dict:
    """What binds a forecast made before its price: the sealed reservation, and how old its oldest source was."""
    if "reserved_at" not in event:
        return {}
    return {"reservation_sha256": event["chunk_sha256"],
            "oldest_source_at": C._stamp(min(PS.when(s["local_first_seen_time"]) for s in grounding["frozen"]["sources"]))}


def _files(folder: Path) -> list[Path]:
    """Every entry below one folder; a link, a special file or an oversized tree is refused."""
    found, total = [], 0
    for base, folders, names in os.walk(folder, followlinks=False):
        for name in folders + names:
            path = Path(base) / name
            PS.require(not path.is_symlink() and (path.is_dir() or path.is_file()), "EVIDENCE_UNSAFE")
            total += path.stat().st_size if path.is_file() else 0
            found.append(path)
    PS.require(0 < len(found) <= MAX_FILES and total <= MAX_BYTES, "EVIDENCE_UNSAFE")
    return sorted(found)


def _evidence_sha256(batch: Path, registry: Path) -> str:
    return PS.digest({"batch": [[p.relative_to(batch).as_posix(), SG.sha256_hex(p.read_bytes()) if p.is_file() else None] for p in _files(batch)],
                      "registry": SG.sha256_hex(registry.read_bytes())})


def keep(item: dict, folder: Path) -> None:
    """Copy the native evidence into the campaign root once. Later reads use only this copy."""
    PS.require(type(item["batch"]) is str and type(item["registry"]) is str, "INPUT_INVALID")
    batch, registry = N.safe(item["batch"]), N.safe(item["registry"])
    PS.require(batch.is_dir() and registry.is_file() and not any(Path(str(registry) + x).exists() for x in ("-wal", "-shm", "-journal")), "EVIDENCE_UNSAFE")
    (folder / "batch").mkdir(mode=0o700)
    for path in _files(batch):
        target = folder / "batch" / path.relative_to(batch)
        target.mkdir(mode=0o700, exist_ok=True) if path.is_dir() else R._seal_raw(target, path.read_bytes())
    R._seal_raw(folder / "registry.sqlite3", registry.read_bytes())
    R._seal(folder / "record.json", {k: item[k] for k in ("event_group", "specialist_acceptance", "acceptance")})


def forecast_body(c: dict, group: str, number: int) -> dict:
    """The whole journal body from the kept evidence. The writer and the offline verifier both call exactly this."""
    folder = c["root"] / "forecasts" / f"{number:04d}"
    record = N.read_record(folder / "record.json")
    PS.require({p.name for p in folder.iterdir()} == {"batch", "registry.sqlite3", "record.json"} and record["event_group"] == group, "EVIDENCE_INVALID")
    return _body(c, group, folder / "batch", folder / "registry.sqlite3", record["specialist_acceptance"], record["acceptance"], number)


def _body(c: dict, group: str, batch: Path, registry: Path, specialist: object, acceptance: object, number: int) -> dict:
    before = _evidence_sha256(batch, registry)
    made = verified(c, group, batch, registry, specialist)
    PS.require(_evidence_sha256(batch, registry) == before, "EVIDENCE_CHANGED")
    producer = {"evidence": number, "evidence_sha256": before, **made["producer"]}
    if C.is_v3(c["plan"]):  # no price exists yet, so none can be named
        return {"event_group": group, "p0": made["p0"], "source_sha256": C.producer_sha256(producer), "method_sha256": made["method_sha256"],
                "cost_usd": None, "acceptance": acceptance, "producer": producer}
    event = c["state"]["events"][group]
    # An acceptance that names another subject, or comes too late, is refused by the journal rule itself.
    return {"event_group": group, "p0": made["p0"], "reference_p0": event["reference_p0"], "source_sha256": C.producer_sha256(producer),
            "method_sha256": made["method_sha256"], "cost_usd": None, "acceptance": acceptance,
            "measure": C.measure(c["state"]["protocol"]["native"], event, made["p0"]), "producer": producer}


def subject(root: object, group: str, batch: object, registry: object, acceptance_path: object) -> dict:
    """The exact digest an independent reviewer names after the native acceptance. It is stable and writes nothing."""
    c = R.load(R._root(root))
    body = _body(c, group, N.safe(batch), N.safe(registry), None if acceptance_path is None else R._input(acceptance_path)[0], None, 0)
    return {"status": "AWAITING_INDEPENDENT_ACCEPTANCE", "subject_kind": C.FORECAST_SUBJECT, "subject_sha256": C.forecast_subject(body),
            "receipt_id": body["producer"]["receipt_id"], "rubric_commitment": body["producer"]["rubric_commitment"],
            "release": c["plan"]["release"], "reviewer": c["state"]["protocol"]["producer"]["reviewer"] if c["state"]["protocol"] else None}


# ------------------------------------------------------------------ command


def run(args) -> dict:
    if args.command == "method":
        return {"status": "METHOD", "method_id": IC.SPECIALIST_METHOD, "method_sha256": method(args.origin), "labels": C.P2_LABELS}
    PS.require(args.root is not None, "USAGE")
    if args.command == "prepare-set":
        PS.require(args.sources is not None and args.out is not None, "USAGE")
        return prepare_set(args.root, args.sources, args.out)
    if args.command == "plans":
        given = (args.prepared, args.pin_root, args.work_root, args.selection, args.out)
        PS.require(None not in given, "USAGE")
        return plans(args.root, *given)
    PS.require(args.event is not None, "USAGE")
    if args.command == "prepare":
        PS.require(args.sources is not None and args.out is not None, "USAGE")
        return prepare(args.root, args.event, args.sources, args.out)
    PS.require(args.batch is not None and args.registry is not None and args.specialist_acceptance is not None, "USAGE")
    return subject(args.root, args.event, args.batch, args.registry, args.specialist_acceptance)


def main(argv: list[str] | None = None) -> int:
    try:
        parser = N.Parser(description=__doc__, allow_abbrev=False)
        parser.add_argument("command", choices=("method", "prepare", "subject", "prepare-set", "plans"))
        for name in ("--root", "--event", "--sources", "--out", "--batch", "--registry", "--specialist-acceptance", "--origin",
                     "--prepared", "--pin-root", "--work-root", "--selection"):
            parser.add_argument(name)
        result, code = run(parser.parse_args(argv)), 0
    except (PS.StudyStop, *STOPS) as stop:
        result, code = {"status": "REFUSED", "reason": str(stop)}, 1
    except Exception:  # noqa: BLE001 - closed refusal; paths, ids and source text are never echoed
        result, code = {"status": "REFUSED", "reason": "INPUT_REFUSED"}, 1
    print(N.canonical(result).decode("utf-8"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
