"""Pure rules of one V2 prospective research campaign (S10-CAP-V2-PROSPECTIVE-CAMPAIGN-01).

* Source contract: pinned public facts about V2 ids, the BinaryModule result and the public read sources.
* Admission: one plan, one owner approval per scope, one finite budget; chunks inside a grant need no new approval.
* Settlement: a deterministic question/answer session over read-only chain methods at one finalized block.
* Study: an append-only journal oriented on outcome index 0 and measured by the native ``prospective_study`` functions.

No file, clock, socket or store is touched here; ``tools/alpha/run_v2_prospective_campaign.py`` supplies bytes and times.
A digest shows which bytes were used, never who approved or when they existed. Nothing here accepts a study or an edge.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
import re

from src.data_layer.analytical_research import operational_research_session as ORS
from src.data_layer.analytical_research import prospective_study as PS
from src.data_layer.analytical_research import source_grounding as SG
from src.data_layer.analytical_research.prospective_study import _fields, _match, count, digest, number, require, when
from src.execution_feasibility import evaluator as EV

WP_ID = "S10-CAP-V2-PROSPECTIVE-CAMPAIGN-01"
PLAN_SCHEMA, APPROVAL_SCHEMA = "s10-v2-campaign-plan-v1", "s10-v2-campaign-approval-v1"
ADMISSION_SCHEMA, MARKER_SCHEMA = "s10-v2-campaign-admission-v1", "s10-v2-campaign-marker-v1"
PROTOCOL_SCHEMA, JOURNAL_SCHEMA = "s10-v2-campaign-protocol-v1", "s10-v2-campaign-journal-v1"
PURPOSE = "PRIVATE_READ_ONLY_RESEARCH"
# Second version: one reviewed fee policy, per-source use and retention, and a forecast that only a verified native receipt supplies.
# Every v1 schema, digest and replay above stays as it was.
PLAN_SCHEMA_V2, PROTOCOL_SCHEMA_V2, FEE_POLICY_SCHEMA = "s10-v2-campaign-plan-v2", "s10-v2-campaign-protocol-v2", "s10-v2-fee-policy-v1"
# Third version (S10-CAP-V2-PREDECISION-01): reserve markets, commit every verified forecast, and only then read one fresh price per market.
PLAN_SCHEMA_V3, PROTOCOL_SCHEMA_V3, JOURNAL_SCHEMA_V3 = "s10-v2-campaign-plan-v3", "s10-v2-campaign-protocol-v3", "s10-v2-campaign-journal-v3"
# Development version (S10-CAP-V2-DEVELOPMENT-01): the third version's order for at most three events, from an empty root. It has its own
# documents, purpose and journal kinds, so no text in a file can turn it into a holdout.
PLAN_SCHEMA_DEVELOPMENT, PROTOCOL_SCHEMA_DEVELOPMENT = "s10-v2-development-plan-v1", "s10-v2-development-protocol-v1"
JOURNAL_SCHEMA_DEVELOPMENT, DEVELOPMENT_PURPOSE = "s10-v2-development-journal-v1", "DEVELOPMENT_ONLY_READ_ONLY_REHEARSAL"
MIB = 1 << 20

# ------------------------------------------------------------------ source contract (public facts only, reviewed 2026-12-19)

POSITION_MANAGER, POSITION_MANAGER_IMPL = "0x006f54f7f9a22e0000cc2ab60031000000ae9fef", "0xcc5de1e9d14a7ab75e872e23fc9d605518bac2d0"
BINARY_MODULE, BINARY_MODULE_IMPL = "0x1000008dd9001b968442c1000017eae6e0da00ba", "0xf6428c0b5fa9361c0708cddb95468cf54c56e9a2"
IMPLEMENTATION_SLOT = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
RESOLVED_TOPIC = "0xe560c1a2847d4cf2e66de11fe592605556989449f38cc3ab96e2e287daa68caa"
SELECTORS = {"hasResult(bytes31)": "0x8b005065", "getResult(bytes31)": "0xe4939c77", "moduleById(uint256)": "0x4d51cdf1",
             "moduleId()": "0xa1308f27", "POSITION_MANAGER()": "0x1bea83fe", "RESOLUTION_CHAIN()": "0x5c743374"}
CHAIN_ID, BINARY_MODULE_ID, DENOMINATOR = 137, 1, 1_000_000
RPC_METHODS = ("eth_chainId", "eth_getBlockByNumber", "eth_getStorageAt", "eth_call", "eth_getLogs", "eth_getTransactionReceipt")
SOURCES = {"GAMMA_MARKETS": "gamma-api.polymarket.com", "CLOB_BOOK": "clob.polymarket.com",
           "MARKET_CHANNEL": "ws-subscriptions-clob.polymarket.com", "POLYGON_RPC": "polygon.drpc.org"}
FEE_FROM, FEE_UNTIL = "2026-12-19T00:00:00Z", "2026-12-26T00:00:00Z"

SOURCE_CONTRACT = {
    "schema_id": "s10-v2-source-contract-v1", "reviewed_on": "2026-12-19",
    "upstream": {"repository": "https://github.com/Polymarket/polymarket-v2-external",
                 "commit": "741f8bbe88c3f29a1c55d1248a3dd411f622f111", "license": "BUSL-1.1",
                 "use": "REFERENCE_FACTS_ONLY_NO_CODE_COPIED"},
    "chain": {"name": "Polygon PoS", "chain_id": CHAIN_ID, "finality": "eth_getBlockByNumber(finalized)"},
    "deployment": {"position_manager": {"proxy": POSITION_MANAGER, "implementation": POSITION_MANAGER_IMPL},
                   "binary_module": {"proxy": BINARY_MODULE, "implementation": BINARY_MODULE_IMPL, "module_id": BINARY_MODULE_ID},
                   "implementation_slot": IMPLEMENTATION_SLOT, "runtime_check": "REQUIRED_AT_EVERY_EVIDENCE_BLOCK"},
    "interface": {"functions": SELECTORS, "event": "ConditionResolved(bytes31,uint256[])", "topic": RESOLVED_TOPIC,
                  "rpc_methods": list(RPC_METHODS)},
    "result": {"denominator": DENOMINATOR, "length": 2, "order": ["OUTCOME_INDEX_0", "OUTCOME_INDEX_1"],
               "index_1_is_complement_of_index_0": True},
    "sources": SOURCES,
    "rights": {"state": "OWNER_RECORD_REQUIRED_PER_SOURCE", "redistribution": False,
               "terms": "https://polymarket.com/tos", "ambiguous": "NO_REQUEST"},
    "fees": {"documentation": "https://docs.polymarket.com/trading/fees", "from": FEE_FROM, "until": FEE_UNTIL,
             "automatic_extension": False, "midpoint": "BOUNDED_NOT_EXACT"},
    "alternatives": [
        {"source": "public-chain data providers listed at docs.polymarket.com/resources/blockchain-data",
         "covers": "trades, positions and results", "does_not_cover": "venue order books, forecasts"},
        {"source": "separately licensed public research datasets", "covers": "the history and fields their licence names",
         "does_not_cover": "prospective V2 order books, forecasts"}]}
SOURCE_CONTRACT_SHA256 = digest(SOURCE_CONTRACT)


def contract_states(rights_current: bool, runtime_evidence: bool) -> dict:
    """Four separate facts; none of them implies another."""
    return {"software": "VERIFIED_BY_FIXTURES_ONLY", "source_contract": "VERIFIED_AGAINST_PUBLISHED_SOURCE",
            "access_and_retention": "OWNER_RECORDED" if rights_current is True else "UNRESOLVED_NO_REQUEST",
            "runtime_evidence": "PRESENT_AS_RECORDED" if runtime_evidence is True else "ABSENT"}


def binary_positions(condition_id: object) -> list[str]:
    """Both position ids of one V2 binary condition, in outcome-index order. The external condition id is the 31-byte typed
    id followed by a zero byte; every field after the base hash is zero for a plain binary market on Polygon."""
    _match(PS._CONDITION_RE, condition_id, "CONDITION_ID_INVALID")
    value = int(condition_id, 16)
    require(value >> 248 == BINARY_MODULE_ID, "MODULE_UNSUPPORTED")
    require(value & ((1 << 120) - 1) == 0 and (value >> 120) & ((1 << 128) - 1) != 0, "CONDITION_LAYOUT_UNSUPPORTED")
    return [str(value), str(value | 1)]


# ------------------------------------------------------------------ source admission and the reviewed fee policy

SOURCE_USE = {"CLOB_BOOK": "two public order books per selected market at one decision instant",
              "GAMMA_MARKETS": "public market, rule and fee-schedule pages that select a market",
              "MARKET_CHANNEL": "one bounded public market connection per chunk",
              "POLYGON_RPC": "read-only finalized payout questions"}
LOCALITY = "OWNER_PRIVATE_STORAGE_ONLY"
# Reviewed 2026-12-19 from the provider's public pages. It is a separate licence, never a way around an unresolved source.
ALTERNATE_ROUTE = {"route": "DUNE_LICENSED_QUERY_RESULTS", "documentation": "https://docs.dune.com", "reviewed_on": "2026-12-19",
                   "covers": ["trades", "positions", "market metadata and resolution fields", "hourly prices"],
                   "does_not_cover": ["order books", "forecasts", "the decision instant"],
                   "rights": "a limited revocable licence through the provided interface only; storage period and sharing are not stated",
                   "cost": "API needs a trial or a paid plan; the price was not readable", "state": "NOT_ADMITTED"}
FEE_DOCUMENTATION, FEE_FORMULA = "https://docs.polymarket.com/trading/fees", "fee = C * feeRate * p * (1 - p)"
FEE_UNIT, FEE_QUANTUM, FEE_REVIEW_SECONDS = "USDC_TAKER", "0.00001", 7 * 86400


def source_admission(rights: list, at: str) -> dict:
    """One row per source. Passing software or a reachable page never resolves a right; only the owner's own record does."""
    rows, now = [], when(at)
    require(type(rights) is list and all(type(r) is dict for r in rights), "RIGHTS_UNRESOLVED")
    require(len({str(r.get("source")) for r in rights}) == len(rights) and {r.get("source") for r in rights} <= set(SOURCES), "RIGHTS_UNRESOLVED")
    given = {r["source"]: r for r in rights}
    for source, host in SOURCES.items():
        state, reason = "OWNER_RECORDED", None
        try:
            require(source in given, "OWNER_DETERMINATION_MISSING")
            _right_v2(given[source])
            require(when(given[source]["reviewed_at"]) <= now < when(given[source]["valid_until"]), "OWNER_DETERMINATION_NOT_CURRENT")
        except PS.StudyStop as stop:
            state, reason = "BLOCKED_RIGHTS", str(stop)
        rows.append({"source": source, "host": host, "purpose": PURPOSE, "use": SOURCE_USE[source], "locality": LOCALITY, "state": state, "reason": reason})
    blocked = [r["source"] for r in rows if r["state"] != "OWNER_RECORDED"]
    return {"sources": rows, "blocked": blocked, "scopes_blocked": sorted(s for s, need in SCOPE_SOURCES.items() if set(need) & set(blocked)),
            "alternate": ALTERNATE_ROUTE, "states": contract_states(not blocked, False)}


def validate_fee_policy(value: object) -> dict:
    """One reading of the official fee page by a named reviewer. It starts at the real review time and ends at most seven days
    later; nothing renews it. The page states five decimals but no rounding direction, so a midpoint stays bounded."""
    code = "FEE_POLICY_INVALID"
    p = _fields(value, "schema_id policy_id documentation formula unit quantum midpoint rates page_sha256 reviewer review_record_sha256 reviewed_at "
                       "valid_until", code)
    require((p["schema_id"], p["documentation"], p["formula"], p["unit"], p["quantum"], p["midpoint"]) == (
        FEE_POLICY_SCHEMA, FEE_DOCUMENTATION, FEE_FORMULA, FEE_UNIT, FEE_QUANTUM, "BOUNDED_NOT_EXACT"), code)
    _match(PS._NAME_RE, p["policy_id"], code)
    _text(p["reviewer"], code)
    for key in ("page_sha256", "review_record_sha256"):
        _match(PS._SHA_RE, p[key], code)
    require(type(p["rates"]) is dict and 0 < len(p["rates"]) <= 32, code)
    for category, rates in p["rates"].items():
        require(type(category) is str and 0 < len(category) <= 40 and category == category.casefold().strip(), code)
        require(type(rates) is list and 0 < len(rates) <= 4 and len(set(map(str, rates))) == len(rates), code)
        for rate in rates:
            number(rate, code, "0", "0.1")
    begins, ends = when(p["reviewed_at"], code), when(p["valid_until"], code)
    require(begins < ends <= begins + timedelta(seconds=FEE_REVIEW_SECONDS), "FEE_POLICY_WINDOW_INVALID")
    return p


# ------------------------------------------------------------------ plan, approvals, admission, markers

# Hard software ceilings of one operation. A plan may only be tighter.
CEILINGS = {"DISCOVERY": {"requests": 20, "bytes": 40 * MIB, "seconds": 240}, "CAPTURE": {"requests": 64, "bytes": 64 * MIB, "seconds": 240},
            "CHANNEL": {"requests": 1, "bytes": 32 * MIB, "seconds": 900}, "SETTLEMENT": {"requests": 320, "bytes": 32 * MIB, "seconds": 600},
            "STUDY": {"requests": 0, "bytes": 0, "seconds": 0}}
CHUNK_BYTES, RESPONSE_BYTES, REQUEST_SECONDS = 64 * MIB, 2 * MIB, 15
MAX_OPERATIONS, MAX_PAGES, MAX_MARKETS, MAX_FRAMES = 400, 20, 32, 100_000
SCOPE_SOURCES = {"DISCOVERY": ["GAMMA_MARKETS"], "CAPTURE": ["CLOB_BOOK"], "CHANNEL": ["MARKET_CHANNEL"], "SETTLEMENT": ["POLYGON_RPC"],
                 "STUDY": []}
OPERATIONS = {"CHUNK": ("DISCOVERY", "CAPTURE"), "CHANNEL": ("CHANNEL",), "SETTLEMENT": ("SETTLEMENT",),
              "RESERVATION": ("DISCOVERY",), "DECISION": ("DISCOVERY", "CAPTURE"), "CENSUS": ("DISCOVERY",)}
# Fixed before any page is read: seconds from the start, above the first bound and up to the second.
COHORTS = {"UP_TO_2H": (0, 7200), "OVER_2H_TO_24H": (7200, 86_400), "OVER_24H_TO_7D": (86_400, 604_800)}
SLICE_SECONDS = 7200  # the one documented Gamma end-date filter in use here spans two hours; a longer cohort is read slice by slice
DEVELOPMENT_OPERATIONS, CENSUS_SECONDS = 40, 3600  # operations per scope, and how long one census may take from its first page
FEE_BOUND_SCOPES = ("DISCOVERY", "CAPTURE")


def _text(value: object, code: str, limit: int = 200) -> str:
    require(type(value) is str and 0 < len(value.strip()) <= limit, code)
    return value


def _budget(scope: str, value: object) -> None:
    code = "BUDGET_INVALID"
    budget = _fields(value, "operations requests bytes seconds per_operation", code)
    each = _fields(budget["per_operation"], "requests bytes seconds", code)
    operations = count(budget["operations"], code, 1, MAX_OPERATIONS)
    for key, ceiling in CEILINGS[scope].items():
        count(each[key], "BUDGET_ABOVE_CEILING", min(1, ceiling), ceiling)
        count(budget[key], code, each[key], operations * each[key])


def validate_plan(value: object) -> dict:
    code = "PLAN_INVALID"
    second = is_v2(value)
    plan = _fields(value, "schema_id campaign_id release evidence_origin source_contract_sha256 purpose rights egress limits budgets "
                          "starts_at ends_at" + " fee_policy" * second + " cohorts" * is_development(value), code)
    if second:
        validate_fee_policy(plan["fee_policy"])
    require((second or plan["schema_id"] == PLAN_SCHEMA) and plan["evidence_origin"] in (PS.FIXTURE, PS.CAPTURED)
            and plan["purpose"] == purpose_of(plan), code)
    _match(PS._NAME_RE, plan["campaign_id"], code)
    _match(PS._RELEASE_RE, plan["release"], code)
    require(plan["source_contract_sha256"] == SOURCE_CONTRACT_SHA256, "SOURCE_CONTRACT_MISMATCH")
    require(when(plan["starts_at"], code) < when(plan["ends_at"], code), code)
    require(type(plan["budgets"]) is dict and 0 < len(plan["budgets"]) and set(plan["budgets"]) <= set(CEILINGS), code)
    for scope, budget in plan["budgets"].items():
        _budget(scope, budget)
        require(not is_development(plan) or budget["operations"] <= DEVELOPMENT_OPERATIONS, "BUDGET_ABOVE_CEILING")
    require(not is_development(plan) or type(plan["cohorts"]) is list and 0 < len(plan["cohorts"])
            and plan["cohorts"] == [c for c in COHORTS if c in plan["cohorts"]], "COHORT_INVALID")
    chunk = [plan["budgets"][s]["per_operation"]["bytes"] for s in OPERATIONS["CHUNK"] if s in plan["budgets"]]
    require(sum(chunk) <= CHUNK_BYTES, "BUDGET_ABOVE_CEILING")
    validate_limits(plan["limits"])
    sources = sorted({s for scope in plan["budgets"] for s in SCOPE_SOURCES[scope]})
    egress = _fields(plan["egress"], "control hosts", "EGRESS_INVALID")
    _text(egress["control"], "EGRESS_INVALID")
    require(egress["hosts"] == sorted(SOURCES[s] for s in sources), "EGRESS_INVALID")
    require(type(plan["rights"]) is list and all(type(r) is dict for r in plan["rights"])
            and [r.get("source") for r in plan["rights"]] == sources, "RIGHTS_UNRESOLVED")
    for right in plan["rights"]:
        (_right_v2 if second else _right)(right)
        require(not second or when(right["retain_until"], code) >= when(plan["ends_at"], code), "RETENTION_ENDS_BEFORE_CAMPAIGN")
    return plan


def is_v2(document: object) -> bool:
    """Plan or protocol of the second version or the third, which keeps the second one's fee, rights and producer rules."""
    return is_v3(document) or type(document) is dict and document.get("schema_id") in (PLAN_SCHEMA_V2, PROTOCOL_SCHEMA_V2)


def is_v3(document: object) -> bool:
    """Plan or protocol that commits forecasts before the decision price is read: the third version, or a development rehearsal of it."""
    return is_development(document) or type(document) is dict and document.get("schema_id") in (PLAN_SCHEMA_V3, PROTOCOL_SCHEMA_V3)


def is_development(document: object) -> bool:
    """Plan or protocol of the development version, which has no holdout."""
    return type(document) is dict and document.get("schema_id") in (PLAN_SCHEMA_DEVELOPMENT, PROTOCOL_SCHEMA_DEVELOPMENT)


def purpose_of(plan: dict) -> str:
    return DEVELOPMENT_PURPOSE if is_development(plan) else PURPOSE


def operations_of(plan: dict) -> tuple:
    """One version never runs the other's sequence."""
    return (("RESERVATION", "DECISION") if is_v3(plan) else ("CHUNK",)) + ("CHANNEL", "SETTLEMENT") + ("CENSUS",) * is_development(plan)


def fee_policy_sha256(plan: dict) -> str:
    return digest(plan["fee_policy"])


def _right_v2(value: object) -> None:
    code, extra = "RIGHTS_UNRESOLVED", ("host", "use", "locality", "terms_sha256", "retain_until")
    require(type(value) is dict and set(extra) <= set(value), code)
    _right({k: v for k, v in value.items() if k not in extra})
    require((value["host"], value["use"], value["locality"]) == (SOURCES.get(value["source"]), SOURCE_USE.get(value["source"]), LOCALITY), code)
    _match(PS._SHA_RE, value["terms_sha256"], code)
    require(when(value["reviewed_at"], code) < when(value["retain_until"], code), code)


def _right(value: object) -> None:
    """One source's private owner determination, named only by digest. Silence or doubt is not permission."""
    code = "RIGHTS_UNRESOLVED"
    right = _fields(value, "source purpose basis_sha256 automated_access private_retention redistribution reviewed_at valid_until", code)
    _match(PS._SHA_RE, right["basis_sha256"], code)
    require(right["purpose"] == PURPOSE and right["automated_access"] is True and right["private_retention"] is True, code)
    require(right["redistribution"] is False, "RAW_SHARING_REFUSED")
    require(when(right["reviewed_at"], code) < when(right["valid_until"], code), code)


def validate_limits(value: object) -> dict:
    limits = _fields(value, "max_pages max_markets min_lead_seconds", "LIMITS_INVALID")
    count(limits["max_pages"], "LIMITS_INVALID", 1, MAX_PAGES)
    count(limits["max_markets"], "LIMITS_INVALID", 1, MAX_MARKETS)
    count(limits["min_lead_seconds"], "LIMITS_INVALID", 300, 7000)  # below 300 s a forecast could not be committed in time
    return limits


def validate_approval(value: object) -> dict:
    code = "APPROVAL_INVALID"
    record = _fields(value, "schema_id record_id approver scope plan_sha256 subject_sha256 release sources rights_sha256 budget state_root "
                            "purpose valid_from valid_until cost_ceiling_usd", code)
    require(record["schema_id"] == APPROVAL_SCHEMA and type(record["scope"]) is str and record["scope"] in CEILINGS
            and record["purpose"] in (PURPOSE, DEVELOPMENT_PURPOSE), code)
    _match(PS._NAME_RE, record["record_id"], code)
    _text(record["approver"], code)
    _text(record["state_root"], code, 1024)
    for key in ("plan_sha256", "rights_sha256"):
        _match(PS._SHA_RE, record[key], code)
    if record["scope"] == "STUDY":  # this grant names the exact protocol it allows to be frozen
        _match(PS._SHA_RE, record["subject_sha256"], code)
    else:
        require(record["subject_sha256"] is None, code)
    require(when(record["valid_from"], code) < when(record["valid_until"], code), code)
    require(type(record["cost_ceiling_usd"]) is int and record["cost_ceiling_usd"] == 0, "PAID_SOURCE_REFUSED")
    return record


def rights_of(plan: dict, scope: str) -> list[dict]:
    return [r for r in plan["rights"] if r["source"] in SCOPE_SOURCES[scope]]


def check_approval(plan: dict, plan_sha256: str, record: dict, state_root: str) -> None:
    scope = record["scope"]
    require(scope in plan["budgets"] and record["plan_sha256"] == plan_sha256 and record["release"] == plan["release"]
            and record["sources"] == SCOPE_SOURCES[scope] and record["rights_sha256"] == digest(rights_of(plan, scope))
            and record["budget"] == plan["budgets"][scope] and record["state_root"] == state_root and record["purpose"] == purpose_of(plan),
            "APPROVAL_MISMATCH")


def require_open(plan: dict, record: dict, now: datetime) -> datetime:
    """The end of the span in which plan, approval, source rights and (for prices) the dated fee policy all hold."""
    rights = rights_of(plan, record["scope"])
    starts = [plan["starts_at"], record["valid_from"], *(r["reviewed_at"] for r in rights)]
    ends = [plan["ends_at"], record["valid_until"], *(r["valid_until"] for r in rights)]
    if record["scope"] in FEE_BOUND_SCOPES:
        starts.append(plan["fee_policy"]["reviewed_at"] if is_v2(plan) else FEE_FROM)
        ends.append(plan["fee_policy"]["valid_until"] if is_v2(plan) else FEE_UNTIL)
    require(max(map(when, starts)) <= now, "GRANT_NOT_OPEN")
    require(now < min(map(when, ends)), "GRANT_EXPIRED")
    return min(map(when, ends))


def admit(plan: dict, plan_sha256: str, record: dict, record_sha256: str, typed: str, release: str, state_root: str, at: str) -> dict:
    """One admission per scope for the whole finite campaign. The digest is typed by the operator, never read from a file."""
    require(typed == record_sha256, "APPROVAL_DIGEST_MISMATCH")
    check_approval(plan, plan_sha256, record, state_root)
    require(plan["release"] == release, "RELEASE_MISMATCH")
    require_open(plan, record, when(at))
    return _admission(plan, plan_sha256, record, record_sha256, at)


def _admission(plan: dict, plan_sha256: str, record: dict, record_sha256: str, at: str) -> dict:
    return {"schema_id": ADMISSION_SCHEMA, "scope": record["scope"], "plan_sha256": plan_sha256, "record_sha256": record_sha256,
            "release": plan["release"], "evidence_origin": plan["evidence_origin"], "at": at}


def validate_admission(value: object, plan: dict, plan_sha256: str, record: dict, record_sha256: str) -> dict:
    require(type(value) is dict and value == _admission(plan, plan_sha256, record, record_sha256, value.get("at")), "ADMISSION_INVALID")
    require_open(plan, record, when(value["at"], "ADMISSION_INVALID"))
    return value


def reserve(plan: dict, plan_sha256: str, admissions: dict, operation: str, markers: list[dict], at: str) -> dict:
    """The consumed marker of the next operation: full per-operation ceilings, whatever is used later. Nothing is released
    after a failure, so a retry is always a new, separately counted operation."""
    require(operation in operations_of(plan), "OPERATION_INVALID")
    check_markers(plan, plan_sha256, admissions, markers)
    for scope in OPERATIONS[operation]:
        require(scope in plan["budgets"] and scope in admissions, "SCOPE_NOT_ADMITTED")
        budget, spent = plan["budgets"][scope], [m["reserved"][scope] for m in markers if scope in m["reserved"]]
        require(len(spent) < budget["operations"] and all(
            sum(s[k] for s in spent) + budget["per_operation"][k] <= budget[k] for k in ("requests", "bytes", "seconds")), "BUDGET_EXHAUSTED")
    require(not markers or when(markers[-1]["at"]) <= when(at), "CLOCK_REVERSED")
    return _marker(plan, plan_sha256, admissions, operation, markers, at)


def _marker(plan: dict, plan_sha256: str, admissions: dict, operation: str, before: list[dict], at: str) -> dict:
    scopes = OPERATIONS[operation]
    return {"schema_id": MARKER_SCHEMA, "sequence": len(before) + 1, "operation": operation,
            "ordinal": sum(m["operation"] == operation for m in before) + 1, "plan_sha256": plan_sha256,
            "admissions": {s: admissions[s] for s in scopes}, "reserved": {s: plan["budgets"][s]["per_operation"] for s in scopes},
            "evidence_origin": plan["evidence_origin"], "at": at}


def check_markers(plan: dict, plan_sha256: str, admissions: dict, markers: list[dict]) -> None:
    """Every marker is exactly what ``reserve`` would have written there; no gap, edit, reorder or foreign origin."""
    for index, marker in enumerate(markers):
        require(type(marker) is dict and marker.get("operation") in operations_of(plan)
                and set(OPERATIONS[marker["operation"]]) <= set(admissions), "MARKER_INVALID")
        when(marker.get("at"), "MARKER_INVALID")
        require(marker == _marker(plan, plan_sha256, admissions, marker["operation"], markers[:index], marker["at"]), "MARKER_INVALID")


# ------------------------------------------------------------------ market channel: what one connection showed

CHANNEL_STATES = ("NO_SNAPSHOT", "SNAPSHOT_ONLY", "OBSERVED_CONTINUOUS", "UNNUMBERED", "GAP")


def _sequence(item: dict) -> tuple | None:
    epoch, seq = item.get("epoch"), item.get("seq")
    require((epoch is None and seq is None) or (type(epoch) is str and 0 < len(epoch) <= 128 and type(seq) is int and seq >= 0),
            "CHANNEL_FRAME_INVALID")
    return None if seq is None else (epoch, seq)


def channel_view(assets: dict, frames: list[tuple[str, bytes]]) -> dict:
    """Per position what the received frames prove. ``assets`` maps position id to condition id; ``frames`` are
    (receipt time, raw bytes) in order. Continuity means only: numbered snapshot, then every change +1 in one epoch, as
    received. It never proves that the source published everything."""
    found = {a: {"state": "NO_SNAPSHOT", "snapshots": 0, "changes": 0, "duplicates": 0, "first_at": None, "last_at": None} for a in assets}
    last: dict = {}  # asset -> (epoch, seq) of the last applied state
    resolved, conditions = [], set(assets.values())
    for received, raw in frames:
        try:
            document = PS._loads(raw)
        except PS.StudyStop:
            raise PS.StudyStop("CHANNEL_FRAME_INVALID") from None
        for message in document if type(document) is list else [document]:
            require(type(message) is dict, "CHANNEL_FRAME_INVALID")
            kind, market = message.get("event_type"), message.get("market")
            if kind not in ("book", "price_change", "market_resolved") or (kind == "market_resolved" and market not in conditions):
                continue  # other public event types carry no book state of a selected position
            stamp = message.get("timestamp")
            require(type(stamp) is str and re.fullmatch(r"[0-9]{1,15}", stamp) is not None, "CHANNEL_FRAME_INVALID")
            require(PS._venue_time(stamp) <= when(received), "CHANNEL_FUTURE_TIME")
            if kind == "market_resolved":
                winner = message.get("winning_asset_id")
                require(type(winner) is str and assets.get(winner) == market, "CHANNEL_ASSET_UNREQUESTED")
                resolved.append({"condition_id": market, "winning_position_id": winner, "received_at": received})
                continue
            changes = message.get("price_changes") if kind == "price_change" else [message]
            require(type(changes) is list and all(type(c) is dict for c in changes), "CHANNEL_FRAME_INVALID")
            for item in changes:
                asset = item.get("asset_id")
                require(type(asset) is str and asset in assets and market == assets[asset], "CHANNEL_ASSET_UNREQUESTED")
                row, now, before = found[asset], _sequence(item), last.get(asset)
                row.update(first_at=row["first_at"] or received, last_at=received)
                old = bool(now and before and now[0] == before[0] and now[1] <= before[1])
                if kind == "book":
                    require(type(item.get("bids")) is list and type(item.get("asks")) is list, "CHANNEL_FRAME_INVALID")
                    row["snapshots"] += 1
                    if row["snapshots"] == 1:
                        row["state"], last[asset] = "SNAPSHOT_ONLY" if now else "UNNUMBERED", now
                    elif old:
                        row["duplicates"] += 1
                    elif row["state"] != "UNNUMBERED":
                        row["state"] = "GAP"  # a later snapshot hides the changes it replaces
                    continue
                if row["snapshots"] == 0:
                    continue  # a change without its snapshot proves nothing
                row["changes"] += 1
                if row["state"] in ("UNNUMBERED", "GAP"):
                    continue
                if old:
                    row["duplicates"] += 1
                elif now == (before[0], before[1] + 1):
                    row["state"], last[asset] = "OBSERVED_CONTINUOUS", now
                else:
                    row["state"] = "GAP"
    return {"positions": found, "states": {s: sum(r["state"] == s for r in found.values()) for s in CHANNEL_STATES}, "resolved": resolved,
            "source_losslessness": "UNPROVEN", "native_continuity_gate": "BLOCKED"}


# A proposal only. Nothing accepts it here, and no gate reads it.
POINT_IN_TIME_PROPOSAL = {
    "schema_id": "s10-v2-point-in-time-proposal-v1", "status": "PROPOSED_NOT_ACCEPTED",
    "question": "may a research decision rest on two fresh REST books instead of a continuous stream?",
    "evidence": ["both books of one market by raw digest", "receipt time and venue time of each", "age of each book at the decision",
                 "time between the two receipts", "the decision instant is the later receipt"],
    "limits": {"max_book_age_ms": 30_000, "max_pair_skew_ms": 30_000},
    "does_not_show": ["what happened between two observations", "that the source published everything", "a fill"],
    "needs": "a separate independent review; it would not change the native continuity qualification"}


def decision_evidence(row: dict, books: list[dict], selected: dict) -> dict:
    """The exact pair of books behind one decision, bound to its event, positions and clock."""
    code = "DECISION_EVIDENCE_INVALID"
    require([b["position_id"] for b in books] == row["market"]["token_ids"], code)
    decided, out = when(row["decided_at"]), []
    for book in books:
        received, stamped = when(book["received_at"]), PS._venue_time(book["venue_time_ms"])
        age = (decided - stamped) // timedelta(milliseconds=1)
        require(stamped <= received <= decided and 0 <= age <= POINT_IN_TIME_PROPOSAL["limits"]["max_book_age_ms"], code)
        out.append({**book, "age_ms_at_decision": age})
    first, second = sorted(when(b["received_at"]) for b in books)
    skew = (second - first) // timedelta(milliseconds=1)
    require(second == decided and skew <= POINT_IN_TIME_PROPOSAL["limits"]["max_pair_skew_ms"], code)
    return {"event_group": row["event_group"], "condition_id": row["market"]["condition_id"], "decided_at": row["decided_at"], "selected_from": selected,
            "books": out, "pair_skew_ms": skew, "grade": "POINT_IN_TIME_PAIR", "source_completeness": "UNPROVEN", "native_continuity_gate": "BLOCKED"}


def decision_continuity(row: dict, view: dict | None, end_reason: str | None) -> dict:
    """What one recorded connection adds to one decision. Only a numbered run that began before the decision and still changed
    after it could cover that instant; a connection opened after the chunk never does."""
    out, decided = [], when(row["decided_at"])
    for position in row["market"]["token_ids"]:
        seen = None if view is None else view["positions"].get(position)
        if seen is None or seen["state"] == "NO_SNAPSHOT":
            state = "NOT_OBSERVED"
        elif seen["state"] in ("GAP", "UNNUMBERED"):
            state = seen["state"]
        elif when(seen["first_at"]) > decided:
            state = "STARTED_AFTER_DECISION"
        elif seen["state"] != "OBSERVED_CONTINUOUS" or when(seen["last_at"]) < decided:
            state = "ENDED_BEFORE_DECISION"
        else:
            state = "NUMBERED_SPAN_COVERS_DECISION"
        out.append({"position_id": position, "state": state})
    return {"positions": out, "covers_decision": all(x["state"] == "NUMBERED_SPAN_COVERS_DECISION" for x in out), "connection_end": end_reason,
            "connection_lost": end_reason in ("DISCONNECTED", "HEARTBEAT_LOST", "CONNECT_FAILED", "FRAME_TOO_LARGE"),
            "source_completeness": "UNPROVEN", "native_continuity_gate": "BLOCKED"}


# ------------------------------------------------------------------ finalized payout: one read-only chain session

BLOCK_SPAN = 2_000  # the native MarketTruth bound of one log query
_QUANTITY_RE = re.compile(r"0x(0|[1-9a-f][0-9a-f]{0,15})")
_WORD_RE = re.compile(r"0x[0-9a-f]{64}")


def rpc_result(raw: bytes, request_id: int) -> object:
    """The one result of one JSON-RPC answer; an error, a foreign id or a missing result is never an answer."""
    try:
        document = PS._loads(raw)
    except PS.StudyStop:
        raise PS.StudyStop("RPC_RESPONSE_INVALID") from None
    require(type(document) is dict and document.get("jsonrpc") == "2.0" and type(document.get("id")) is int and document["id"] == request_id
            and "error" not in document and "result" in document, "RPC_RESPONSE_INVALID")
    return document["result"]


def _quantity(value: object) -> int:
    require(type(value) is str and _QUANTITY_RE.fullmatch(value) is not None, "RPC_RESPONSE_INVALID")
    return int(value, 16)


def _word(value: object) -> str:
    require(type(value) is str and _WORD_RE.fullmatch(value) is not None, "RPC_RESPONSE_INVALID")
    return value


def _header(value: object, expected: int | None = None) -> dict:
    require(type(value) is dict, "RPC_BLOCK_INVALID")
    block = {"number": _quantity(value.get("number")), "hash": _word(value.get("hash")), "timestamp": _quantity(value.get("timestamp"))}
    require(expected is None or block["number"] == expected, "RPC_BLOCK_INVALID")
    require(block["timestamp"] < 2**35, "RPC_BLOCK_INVALID")
    return block


def _moment(block: dict) -> datetime:
    return datetime.fromtimestamp(block["timestamp"], timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def _address_word(address: str) -> str:
    return "0x" + "0" * 24 + address[2:]


def payout_vector(value: object) -> list[int]:
    """Canonical ABI bytes of exactly two outcome weights that share the official denominator."""
    require(type(value) is str and re.fullmatch(r"0x[0-9a-f]{256}", value) is not None, "PAYOUT_ENCODING_INVALID")
    offset, length, *vector = (int(value[2 + i * 64:66 + i * 64], 16) for i in range(4))
    require(offset == 32 and length == 2, "PAYOUT_ENCODING_INVALID")
    require(sum(vector) == DENOMINATOR, "PAYOUT_DENOMINATOR_INVALID")
    return vector


def _log(value: object, conditions: list[str], low: int, high: int) -> dict:
    require(type(value) is dict and type(value.get("topics")) is list, "RPC_LOG_INVALID")
    topics = value["topics"]
    require(str(value.get("address")).lower() == BINARY_MODULE and len(topics) == 2 and topics[0] == RESOLVED_TOPIC
            and topics[1] in conditions, "RPC_LOG_UNREQUESTED")
    require(value.get("removed", False) is False, "LOG_REMOVED")
    block = _quantity(value.get("blockNumber"))
    require(low <= block <= high, "RPC_LOG_UNREQUESTED")
    return {"condition_id": topics[1], "data": value.get("data"), "block_number": block, "block_hash": _word(value.get("blockHash")),
            "transaction_hash": _word(value.get("transactionHash")), "log_index": _quantity(value.get("logIndex"))}


BOUND = ("event_group", "market_id", "condition_id", "committed_at", "capture_sha256", "rule_sha256")


def settlement_session(markets: list[dict], max_requests: int = CEILINGS["SETTLEMENT"]["requests"]):
    """Generator: yields (method, params), is sent each decoded result, returns the verdicts. A run and its replay use this
    one sequence, so an archive that answers other questions cannot verify. ``markets`` rows carry exactly ``BOUND``.

    A ``StudyStop`` raised here is a defect of the source as a whole: no verdict of the session is usable then."""
    asked, headers = 0, {}

    def ask(method: str, *params):
        nonlocal asked
        require(asked < max_requests, "SETTLEMENT_REQUESTS_EXHAUSTED")
        asked += 1
        return (yield method, list(params))

    def call(address: str, signature: str, argument: str = ""):
        return (yield from ask("eth_call", {"to": address, "data": SELECTORS[signature] + argument}, pinned))

    def header(block: int):
        if block not in headers:
            headers[block] = _header((yield from ask("eth_getBlockByNumber", hex(block), False)), block)
        return headers[block]

    for market in markets:
        binary_positions(market["condition_id"])  # neg-risk, combinatorial and unknown layouts never reach the chain
    require(0 < len(markets) <= MAX_MARKETS and len({m["condition_id"] for m in markets}) == len(markets), "SETTLEMENT_MARKETS_INVALID")
    require(_quantity((yield from ask("eth_chainId"))) == CHAIN_ID, "WRONG_CHAIN")
    final = _header((yield from ask("eth_getBlockByNumber", "finalized", False)))
    pinned = hex(final["number"])
    for proxy, implementation in ((POSITION_MANAGER, POSITION_MANAGER_IMPL), (BINARY_MODULE, BINARY_MODULE_IMPL)):
        require((yield from ask("eth_getStorageAt", proxy, IMPLEMENTATION_SLOT, pinned)) == _address_word(implementation),
                "CONTRACT_REVISION_UNKNOWN")
    module = format(BINARY_MODULE_ID, "064x")
    require((yield from call(POSITION_MANAGER, "moduleById(uint256)", module)) == _address_word(BINARY_MODULE), "MODULE_ROUTING_MISMATCH")
    require((yield from call(BINARY_MODULE, "moduleId()")) == "0x" + module
            and (yield from call(BINARY_MODULE, "POSITION_MANAGER()")) == _address_word(POSITION_MANAGER)
            and (yield from call(BINARY_MODULE, "RESOLUTION_CHAIN()")) == "0x" + "0" * 64, "MODULE_IDENTITY_MISMATCH")

    verdicts, pending = {}, {}
    for market in markets:
        condition = market["condition_id"]
        row = {**{k: market[k] for k in BOUND}, "status": "UNRESOLVED", "reason": "NO_RESULT_AT_FINALIZED_BLOCK", "payout": None,
               "winning_index": None, "resolved_at": None, "block_number": None, "block_hash": None, "transaction_hash": None, "log_index": None}
        verdicts[condition] = row
        has = int(_word((yield from call(BINARY_MODULE, "hasResult(bytes31)", condition[2:]))), 16)
        require(has in (0, 1), "RPC_RESPONSE_INVALID")
        if has == 0:
            continue
        row.update(status="UNSUPPORTED", reason="RESOLUTION_EVENT_NOT_FOUND")
        try:
            row["payout"] = payout_vector((yield from call(BINARY_MODULE, "getResult(bytes31)", condition[2:])))
            pending[condition] = row
        except PS.StudyStop as stop:
            if str(stop).startswith("SETTLEMENT_"):
                raise
            row["reason"] = str(stop)

    logs, high = {}, final["number"]
    while wanted := [c for c in pending if c not in logs]:
        if asked + 2 + 2 * len(pending) + 1 > max_requests:  # keep a receipt and block per market, and the closing header
            for condition in wanted:
                pending[condition]["reason"] = "RESOLUTION_EVENT_SEARCH_BUDGET"
            break
        low = max(0, high - BLOCK_SPAN + 1)
        rows = yield from ask("eth_getLogs", {"address": BINARY_MODULE, "topics": [RESOLVED_TOPIC, wanted],
                                              "fromBlock": hex(low), "toBlock": hex(high)})
        require(type(rows) is list and len(rows) <= 2 * MAX_MARKETS, "RPC_LOG_INVALID")
        for value in rows:
            log = _log(value, wanted, low, high)
            logs.setdefault(log["condition_id"], []).append(log)
        if low == 0 or _moment((yield from header(low))) <= min(when(pending[c]["committed_at"]) for c in wanted):
            break
        high = low - 1

    for condition, found in sorted(logs.items()):
        row = pending[condition]
        try:
            require(len(found) == 1, "CONFLICTING_RESOLUTION_EVENTS")
            log = found[0]
            require(payout_vector(log["data"]) == row["payout"], "EVENT_AND_VIEW_CONFLICT")
            receipt = yield from ask("eth_getTransactionReceipt", log["transaction_hash"])
            require(type(receipt) is dict and receipt.get("transactionHash") == log["transaction_hash"] and receipt.get("status") == "0x1",
                    "RECEIPT_NOT_SUCCESSFUL")
            require(receipt.get("blockHash") == log["block_hash"] and receipt.get("blockNumber") == hex(log["block_number"])
                    and type(receipt.get("logs")) is list, "RECEIPT_BLOCK_MISMATCH")
            same = [x for x in receipt["logs"] if type(x) is dict and x.get("logIndex") == hex(log["log_index"])]
            require(len(same) == 1 and _log(same[0], [condition], log["block_number"], log["block_number"]) == log, "RECEIPT_LOG_MISMATCH")
            block = yield from header(log["block_number"])
            require(block["hash"] == log["block_hash"], "RESOLUTION_BLOCK_NOT_CANONICAL")
            row.update(resolved_at=_stamp(_moment(block)), **{k: log[k] for k in ("block_number", "block_hash", "transaction_hash", "log_index")})
            require(when(row["committed_at"]) < _moment(block), "RESOLVED_BEFORE_COMMITMENT")
        except PS.StudyStop as stop:
            row.update(status="UNSUPPORTED", reason=str(stop))
            continue
        if DENOMINATOR in row["payout"]:
            row.update(status="FINAL_FULL", reason=None, winning_index=row["payout"].index(DENOMINATOR))
        else:
            row.update(status="FINAL_NONBINARY", reason="PAYOUT_NOT_FULL")  # a split stays in every denominator, unscored
    closing = _header((yield from ask("eth_getBlockByNumber", pinned, False)), final["number"])
    require(closing == final, "FINALIZED_BLOCK_CHANGED")
    return {"chain_id": CHAIN_ID, "finalized": dict(final, at=_stamp(_moment(final))), "requests": asked,
            "verdicts": [verdicts[m["condition_id"]] for m in markets]}


# ------------------------------------------------------------------ protocol and orientation

ORIENTATION = "OUTCOME_INDEX_0_IS_THE_EVENT"
SELECTION = "ALL_USABLE_V2_BINARY_BY_CUTOFF_THEN_MARKET_ID_ONE_PER_EVENT_GROUP"
REFUSALS = ["BELOW_BOOK_MINIMUM", "BELOW_MINIMUM_NOTIONAL", "DELAY_NOT_MODELED", "DELAY_UNKNOWN", "FEE_NOT_EXACT", "TICK_INCOMPATIBLE"]


def native_protocol(protocol: dict, universe_ids: list[str]) -> dict:
    """The native study protocol of this campaign. Only the list of market ids is filled in later, by the frozen rule."""
    policy = {"schema_id": PS.POLICY_SCHEMA, "selection": PS.SELECTION, "universe": universe_ids}
    return {**protocol["native"], "discovery_policy": policy, "discovery_policy_sha256": digest(policy)}


def validate_protocol(value: object) -> dict:
    """Frozen before the window. Every native rule (split, embargo, power, size, stops) is checked by the native validator."""
    code = "CAMPAIGN_PROTOCOL_INVALID"
    require(not is_development(value), "DEVELOPMENT_NEVER_QUALIFIES")
    second = is_v2(value)
    p = _fields(value, "schema_id source_contract_sha256 orientation selection limits refusals native" + " fee_policy_sha256 producer" * second
                + " sequencing used_elsewhere cost_rule" * is_v3(value), code)
    require((second or p["schema_id"] == PROTOCOL_SCHEMA) and p["orientation"] == ORIENTATION and p["selection"] == SELECTION
            and p["refusals"] == REFUSALS and type(p["native"]) is dict, code)
    require(p["source_contract_sha256"] == SOURCE_CONTRACT_SHA256, "SOURCE_CONTRACT_MISMATCH")
    validate_limits(p["limits"])
    require(not {"discovery_policy", "discovery_policy_sha256"} & set(p["native"]), code)  # the universe is observed, not declared
    PS.validate_protocol(native_protocol(p, ["1"]))
    require(not PS.hunter_rule(p["native"]), "HUNTER_RULE_REFUSED")
    require(p["native"]["window"]["longest_horizon_seconds"] >= 7200, code)  # the two-hour discovery window must fit
    if second:
        _match(PS._SHA_RE, p["fee_policy_sha256"], code)
        producer = _fields(p["producer"], "contract labels reviewer workflow", "PRODUCER_INVALID")
        require(producer["contract"] == P2_CONTRACT and producer["labels"] == P2_LABELS, "PRODUCER_INVALID")
        _text(producer["reviewer"], "PRODUCER_INVALID")
        if is_v3(p):
            _sequencing(p)
        else:
            require(p["limits"]["max_markets"] <= chunk_capacity(producer["workflow"], p["native"]["cadence_seconds"]), "CHUNK_ABOVE_FORECAST_CAPACITY")
    return p


# ------------------------------------------------------------------ third version: forecast first, price second

# A proposal only. Development use is diagnostic; a prospective use needs the review that this text asks for.
SEQUENCING_PROPOSAL = {
    "schema_id": "s10-v2-sequencing-proposal-v1", "status": "PROPOSED_NOT_ACCEPTED",
    "question": "may a prospective study commit its forecast before it reads the one price the forecast is judged against?",
    "native_order": ["decision snapshot", "forecast inside the native cadence"],
    "proposed_order": ["reserve markets without reading a book", "commit or miss every forecast of the reservation",
                       "read one fresh pair of books per market, in the frozen order", "journal that decision inside the native cadence"],
    "uses": {"development_testing": "diagnostic only, never holdout evidence", "prospective_point_in_time": "needs this independent review first",
             "canonical_native_study": "needs the unchanged native continuity and study acceptance as well"},
    "changes": ["a forecast may be older than its decision, up to the frozen bound"],
    "unchanged": ["native decision rule, cadence, cost gate, power, embargo and coverage", "native grants, custody and both acceptances"],
    "needs": "a separate independent review of this order and of the point-in-time proposal"}
SEQUENCING_SHA256 = digest(SEQUENCING_PROPOSAL)
NATIVE_FORECAST_AGE = 86_400  # the native limit: an accepted forecast is usable on the day of its source cutoff
GRANT_SECONDS, ADMISSION_MARGIN, PREFLIGHT_SECONDS = 900, 300, 120  # native grant lifetime, validity left at each admission, preflight child limit
COST_RULE = "EQUAL_SHARE_PER_STARTED_ATTEMPT"
_WORKFLOW = "prepare_seconds approve_seconds batch_seconds overhead_seconds review_seconds capture_seconds record_seconds"


def _workflow(value: object) -> dict:
    code = "WORKFLOW_INVALID"
    w = _fields(value, _WORKFLOW, code)
    for key in ("prepare_seconds", "review_seconds", "record_seconds"):
        count(w[key], code, 1, 900)
    count(w["approve_seconds"], code, 1, GRANT_SECONDS)
    count(w["batch_seconds"], code, P2_HOST_SECONDS, 3600)
    count(w["overhead_seconds"], code, PREFLIGHT_SECONDS, 3600)  # every plan starts its own bounded preflight child first
    count(w["capture_seconds"], code, 1, CEILINGS["CAPTURE"]["seconds"])
    return w


def set_capacity(workflow: object) -> int:
    """How many exact plans one typed batch set can hold, worst case. All grants start together, the plans run one after another,
    and each admission still needs the native margin. Never above the native plan limit."""
    w = _workflow(workflow)
    left = GRANT_SECONDS - ADMISSION_MARGIN - w["approve_seconds"]
    return 0 if left < 0 else min(ORS.MAX_PLANS, 1 + left // (w["batch_seconds"] + w["overhead_seconds"]))


def cycle_seconds(workflow: object, size: int) -> int:
    """Worst case from the sealed reservation to the last journaled decision of a set of ``size`` markets."""
    w = _workflow(workflow)
    return (w["prepare_seconds"] + w["approve_seconds"] + w["record_seconds"]
            + size * (w["batch_seconds"] + w["overhead_seconds"] + w["review_seconds"] + w["capture_seconds"] + w["record_seconds"]))


def _sequencing(p: dict) -> None:
    code, size = "SEQUENCING_INVALID", p["limits"]["max_markets"]
    found = _fields(p["sequencing"], "proposal_sha256 forecast_age_seconds source_age_seconds", code)
    require(found["proposal_sha256"] == SEQUENCING_SHA256 and p["cost_rule"] == COST_RULE, code)
    age = count(found["forecast_age_seconds"], code, 1, NATIVE_FORECAST_AGE)
    count(found["source_age_seconds"], code, age, NATIVE_FORECAST_AGE)
    require(type(p["used_elsewhere"]) is list and len(p["used_elsewhere"]) <= PS.MAX_EVENTS and all(
        type(g) is str and PS._NAME_RE.fullmatch(g) for g in p["used_elsewhere"]) and p["used_elsewhere"] == sorted(set(p["used_elsewhere"])), code)
    require(size <= set_capacity(p["producer"]["workflow"]), "RESERVATION_ABOVE_SET_CAPACITY")
    require(cycle_seconds(p["producer"]["workflow"], size) <= min(age, p["limits"]["min_lead_seconds"]), "SEQUENCE_DOES_NOT_FIT")


# ------------------------------------------------------------------ development version: one rehearsal of at most three events

DEVELOPMENT_SELECTION = "ONE_COHORT_ALL_USABLE_V2_YES_NO_BY_CUTOFF_THEN_MARKET_ID_ONE_PER_EVENT_GROUP_NO_REPLACEMENT"
DEVELOPMENT_SETS = ([1], [1, 2])  # one market first, then at most two
DEVELOPMENT_REVIEW = "V2_DEVELOPMENT_REVIEW"


def validate_development(value: object) -> dict:
    """The fixed rules of one rehearsal. It needs no settled development row and no holdout freeze, and it can never be one:
    the native study validator is not asked, because nothing here is a study."""
    code = "DEVELOPMENT_PROTOCOL_INVALID"
    p = _fields(value, "schema_id claim source_contract_sha256 orientation selection cohort sets limits refusals native fee_policy_sha256 producer "
                       "sequencing used_elsewhere cost_rule", code)
    require((p["schema_id"], p["claim"], p["orientation"], p["selection"], p["refusals"]) == (
        PROTOCOL_SCHEMA_DEVELOPMENT, "DEVELOPMENT_ONLY", ORIENTATION, DEVELOPMENT_SELECTION, REFUSALS), code)
    require(p["source_contract_sha256"] == SOURCE_CONTRACT_SHA256, "SOURCE_CONTRACT_MISMATCH")
    require(type(p["cohort"]) is str and p["cohort"] in COHORTS, "COHORT_INVALID")
    require(p["sets"] in DEVELOPMENT_SETS and all(type(n) is int for n in p["sets"]), "DEVELOPMENT_SETS_INVALID")
    require(validate_limits(p["limits"])["max_markets"] == max(p["sets"]), "DEVELOPMENT_SETS_INVALID")
    native = _fields(p["native"], "release evidence_origin method decision_rule size window cadence_seconds max_capture_failures enrolment_target "
                                  "development", code)
    require(native["evidence_origin"] in (PS.FIXTURE, PS.CAPTURED) and native["development"] == []
            and type(native["enrolment_target"]) is int and native["enrolment_target"] == sum(p["sets"]), code)
    _match(PS._RELEASE_RE, native["release"], code)
    method = _fields(native["method"], "method_id method_sha256", code)
    _match(PS._NAME_RE, method["method_id"], code)
    _match(PS._SHA_RE, method["method_sha256"], code)
    rule = _fields(native["decision_rule"], "schema_id rule min_edge tick", code)
    require((rule["schema_id"], rule["rule"]) == (PS.RULE_SCHEMA, PS.DECISION), code)
    number(rule["min_edge"], code, "0.001", "0.5")
    number(rule["tick"], code, "0.0001", "0.1")
    size = _fields(native["size"], "shares min_price max_price", code)
    low, high = (number(size[k], code) for k in ("min_price", "max_price"))
    require(0 < low <= high < 1 and count(size["shares"], code, 10, 1_000_000) * high <= 100, code)  # the native hypothetical size
    count(native["cadence_seconds"], code, 1, PS.MAX_CADENCE)
    count(native["max_capture_failures"], code, 1, PS.MAX_FAILURES)
    window = _fields(native["window"], "starts_at ends_at longest_horizon_seconds", code)
    begins, ends = when(window["starts_at"], code), when(window["ends_at"], code)
    require(begins < ends <= begins + timedelta(seconds=FEE_REVIEW_SECONDS), code)
    require(type(window["longest_horizon_seconds"]) is int and window["longest_horizon_seconds"] == COHORTS[p["cohort"]][1], "COHORT_INVALID")
    _match(PS._SHA_RE, p["fee_policy_sha256"], code)
    producer = _fields(p["producer"], "contract labels reviewer workflow", "PRODUCER_INVALID")
    require(producer["contract"] == P2_CONTRACT and producer["labels"] == P2_LABELS, "PRODUCER_INVALID")
    _text(producer["reviewer"], "PRODUCER_INVALID")
    _sequencing(p)  # the same two ages, native set capacity and worst-case time as the third version
    return p


def development_subject(plan_sha256: str, protocol: dict) -> str:
    """What the independent development review must name: this plan, this protocol, its method and the order they use. It is no
    holdout witness, and no holdout protocol is needed for it."""
    return digest({"purpose": DEVELOPMENT_PURPOSE, "plan_sha256": plan_sha256, "protocol_sha256": digest(protocol),
                   "method_sha256": protocol["native"]["method"]["method_sha256"], "proposal_sha256": SEQUENCING_SHA256})


def next_set(state: dict) -> int:
    """How many markets the next reservation of this rehearsal may take; 0 when all are used. A failed one is used too."""
    sets = state["protocol"]["sets"]
    return sets[len(state["chunks"])] if len(state["chunks"]) < len(sets) else 0


def rehearsal_over(state: dict, moment: datetime) -> bool:
    native = state["protocol"]["native"]
    return next_set(state) == 0 or state["failures"] >= native["max_capture_failures"] or moment >= when(native["window"]["ends_at"])


def sequencing_subject(protocol: dict) -> str:
    """What an independent review of the new order must name: the proposal text and the exact protocol that uses it."""
    return digest({"proposal_sha256": SEQUENCING_SHA256, "protocol_sha256": digest(protocol)})


RESERVED = "event_group market labels cutoff question_sha256 rule_sha256 rule_text_sha256 terms_sha256 page"


def validate_reserved(value: object) -> dict:
    """One reserved market: identity, rule and terms by digest, and the page it came from. It holds no price."""
    code = "RESERVATION_ROW_INVALID"
    row = _fields(value, RESERVED, code)
    _match(PS._NAME_RE, row["event_group"], code)
    market = PS.validate_market(row["market"], code)
    require(market["token_ids"] == binary_positions(market["condition_id"]), "POSITION_ORDER_INVALID")
    require(row["labels"] == P2_LABELS, P2_INELIGIBLE)
    page = _fields(row["page"], "raw_sha256 receipt_sha256 received_at", code)
    for found in (*(row[k] for k in ("question_sha256", "rule_sha256", "rule_text_sha256", "terms_sha256")), page["raw_sha256"], page["receipt_sha256"]):
        _match(PS._SHA_RE, found, code)
    require(when(page["received_at"], code) < when(row["cutoff"], code), code)
    return row


def open_market(state: dict) -> dict | None:
    """The next reserved market in the frozen order that has no decision yet."""
    return next((e for e in state["events"].values() if e["decision"] is None), None)


def unreachable(state: dict, event: dict, moment: datetime) -> str | None:
    """Why the one decision attempt of a reserved market can no longer start; None while it still can."""
    native = state["protocol"]["native"]
    for code, gone in (("CUTOFF_PASSED", moment >= when(event["cutoff"])), ("WINDOW_CLOSED", moment >= when(native["window"]["ends_at"])),
                       ("ADMISSION_EXPIRED", moment >= when(event["expires_at"])),
                       ("STOPPED_CAPTURE_FAILURES", state["failures"] >= native["max_capture_failures"])):
        if gone:
            return code
    return None


# The native P2 goal asks for "the probability that the market resolves YES". That is the index-0 event only where the source
# itself labels index 0 Yes and index 1 No; every other label pair is refused before a price is read, and never renamed.
P2_CONTRACT, P2_LABELS = "role-output-p2-v1", ["Yes", "No"]
P2_INELIGIBLE = "PROPOSITION_NOT_INDEX_0_YES"
P2_RULE_REASON, P2_RULE_BYTES, P2_ITEM = "RULE_NOT_SUPPLIABLE_TO_P2", 3000, 300
P2_LONG_RULE_BYTES, P2_LONG_ITEM = 5000, 600  # only for a caller that says so; its case has a schema of its own
P2_HOST_SECONDS = 180  # the native custody host limit of one batch; batches run one after another


def p2_ineligible(labels: list, question: str, rule: str, most: int = P2_RULE_BYTES) -> str | None:
    """Declared before any price is read. The forecaster must see the whole question and rule, and the index-0 event must be Yes."""
    if list(labels) != P2_LABELS:
        return P2_INELIGIBLE
    plainly = SG.SECRET_RE.search(question + "\n" + rule) is None and all(x["text"].strip() for x in rule_items(rule))
    return None if plainly and len(rule.encode("utf-8")) <= most else P2_RULE_REASON


def rule_items(rule: str) -> list[dict]:
    """The exact rule text as native supplied facts; joining the pieces gives the same bytes back. Only a long rule has longer pieces."""
    size = P2_ITEM if len(rule.encode("utf-8")) <= P2_RULE_BYTES else P2_LONG_ITEM
    return [{"id": f"rule-{i // size + 1:02d}", "text": rule[i:i + size]} for i in range(0, len(rule), size)]


def chunk_capacity(workflow: object, cadence_seconds: int) -> int:
    """How many events of one chunk can have a forecast, its review and its journal entry inside the cadence, worst case."""
    code = "WORKFLOW_INVALID"
    w = _fields(workflow, "prepare_seconds batch_seconds review_seconds record_seconds", code)
    count(w["prepare_seconds"], code, 1, 300)
    count(w["record_seconds"], code, 1, 300)
    count(w["review_seconds"], code, 1, 300)
    count(w["batch_seconds"], code, P2_HOST_SECONDS, 3600)
    each = w["prepare_seconds"] + w["batch_seconds"] + w["review_seconds"] + w["record_seconds"]
    return max(0, cadence_seconds // each)


ROW = ("event_group market labels cutoff decided_at reference_p0 question_sha256 rule_sha256 rule_text_sha256 seconds_delay tick "
       "min_notional books")


def validate_row(value: object) -> dict:
    """One decision snapshot. Index order, positions and labels are exactly the source's; nothing is renamed to Yes or No."""
    code = "CAPTURE_ROW_INVALID"
    row = _fields(value, ROW, code)
    _match(PS._NAME_RE, row["event_group"], code)
    market = PS.validate_market(row["market"], code)
    require(market["token_ids"] == binary_positions(market["condition_id"]), "POSITION_ORDER_INVALID")
    labels = row["labels"]
    require(type(labels) is list and len(labels) == 2 and all(type(x) is str and x.strip() for x in labels)
            and labels[0].casefold() != labels[1].casefold(), "LABELS_AMBIGUOUS")
    require(when(row["decided_at"], code) < when(row["cutoff"], code), "POST_CUTOFF_DECISION")
    for key in ("question_sha256", "rule_sha256", "rule_text_sha256"):
        _match(PS._SHA_RE, row[key], code)
    require(row["seconds_delay"] is None or type(row["seconds_delay"]) is int and row["seconds_delay"] >= 0, code)
    require(number(row["tick"], code) > 0 and number(row["min_notional"], code) >= 0, code)
    require(type(row["books"]) is list and len(row["books"]) == 2, code)
    for book in row["books"]:
        book = _fields(book, "best_bid asks min_shares", code)
        last = number(book["best_bid"], code)
        require(0 < last < 1 and number(book["min_shares"], code) >= 0, code)
        require(type(book["asks"]) is list and 0 < len(book["asks"]) <= 5000, code)
        for level in book["asks"]:
            level = _fields(level, "price size fee fee_upper", code)
            price = number(level["price"], code)
            require(last < price < 1 and number(level["size"], code) > 0, code)
            last = price
            for fee in (level["fee"], level["fee_upper"]):
                require(fee is None or number(fee, code) >= 0, code)
            require(level["fee"] is None or level["fee_upper"] == level["fee"], code)  # an exact fee is its own bound
    require(row["reference_p0"] == plain(reference(row)), "REFERENCE_PRICE_MISMATCH")
    return row


def reference(row: dict) -> Decimal:
    """The market's own probability of the oriented event: the index-0 midpoint at the decision instant."""
    book = row["books"][0]
    return (Decimal(book["best_bid"]) + Decimal(book["asks"][0]["price"])) / 2


def plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def measure(native: dict, row: dict, p0: str) -> dict:
    """The frozen rule over one forecast and one observed pair of books. Hypothetical size only: not an order and not a fill."""
    rule = PS.decide(native, p0, row["reference_p0"])
    out = {"decision": rule["decision"], "reason": rule["reason"], "side_index": None, "position_id": None, "limit_price": None,
           "filled": None, "principal": None, "fee": None, "depth_for_size": None}
    if rule["decision"] != "TRADE":
        return out
    side, shares = 0 if rule["side"] == "YES" else 1, Decimal(native["size"]["shares"])
    book, limit = row["books"][side], Decimal(rule["limit_price"])
    with localcontext() as context:
        context.prec = 60
        fills = EV._sweep(tuple((x["price"], x["size"]) for x in book["asks"]), lambda price: price <= limit, shares)[0]
        filled = sum((q for _, q in fills), Decimal(0))
        principal = sum((p * q for p, q in fills), Decimal(0))
        fees = {Decimal(x["price"]): x["fee"] for x in book["asks"]}
        # Exact only where one share's fee needs no rounding, so any split into whole shares costs the same.
        exact = all(fees[p] is not None and q == q.to_integral_value() for p, q in fills)
        reason = ("DELAY_UNKNOWN" if row["seconds_delay"] is None else "DELAY_NOT_MODELED" if row["seconds_delay"] else
                  "TICK_INCOMPATIBLE" if limit % Decimal(row["tick"]) else "BELOW_BOOK_MINIMUM" if shares < Decimal(book["min_shares"]) else
                  "FEE_NOT_EXACT" if not exact else
                  "BELOW_MINIMUM_NOTIONAL" if fills and principal < Decimal(row["min_notional"]) else None)
        if reason is not None:
            return dict(out, decision="REFUSED", reason=reason)
        fee = sum((Decimal(fees[p]) * q for p, q in fills), Decimal(0))
        return dict(out, side_index=side, position_id=row["market"]["token_ids"][side], limit_price=rule["limit_price"], filled=plain(filled),
                    principal=plain(principal), fee=plain(fee), depth_for_size=filled == shares)


# ------------------------------------------------------------------ append-only campaign journal

KINDS = {"FREEZE": "protocol study_record_sha256", "WITNESS": "acceptance",
         "ENROL": "chunk chunk_sha256 evidence_origin started_at stop_reason events refused unselected",
         "FORECAST": "event_group p0 reference_p0 source_sha256 method_sha256 cost_usd acceptance measure",
         "FORECAST_P2": "event_group p0 reference_p0 source_sha256 method_sha256 cost_usd acceptance measure producer",
         "RESERVE": "operation operation_sha256 evidence_origin started_at stop_reason reserved_at expires_at events refused unselected",
         "FORECAST_COMMIT": "event_group p0 source_sha256 method_sha256 cost_usd acceptance producer", "MISSING": "event_group reason",
         "DECIDE": "event_group operation operation_sha256 started_at stop_reason reason row measure",
         "CLOSE": "membership_sha256", "RELEASE": "", "RESULT": "settlements evaluation",
         "START": "protocol plan_sha256 study_record_sha256 review", "FINISH": "membership_sha256"}  # the development version only
PHASES = {"FREEZE": ("NEW",), "WITNESS": ("OPEN", "CLOSED"), "ENROL": ("OPEN",), "FORECAST": ("OPEN",), "FORECAST_P2": ("OPEN",), "CLOSE": ("OPEN",),
          **dict.fromkeys(("RESERVE", "FORECAST_COMMIT", "MISSING", "DECIDE"), ("OPEN", "REHEARSAL")),
          "RELEASE": ("CLOSED",), "RESULT": ("RELEASED",), "START": ("NEW",), "FINISH": ("REHEARSAL",)}
PRECOMMIT, CLOSED_SUBJECT, FORECAST_SUBJECT = "V2_CAMPAIGN_PRECOMMIT", "V2_CAMPAIGN_CLOSED_HOLDOUT", "V2_CAMPAIGN_FORECAST"
SEQUENCING_REVIEW = "V2_CAMPAIGN_SEQUENCING_REVIEW"
PRICE_FIRST, FORECAST_FIRST = ("ENROL", "FORECAST", "FORECAST_P2"), ("RESERVE", "FORECAST_COMMIT", "MISSING", "DECIDE")


def new_state() -> dict:
    return {"phase": "NEW", "protocol": None, "last_at": None, "sealed": None, "sealed_at": None, "events": {}, "refused": [], "chunks": [], "decisions": [],
            "failures": 0, "unselected": Counter(), "witnesses": set(), "result": None}


def entry(entries: list[dict], kind: str, body: dict, at: str) -> dict:
    first = entries[0]["body"] if entries else body
    found = first.get("protocol") if type(first) is dict else None
    schema = JOURNAL_SCHEMA_DEVELOPMENT if is_development(found) else JOURNAL_SCHEMA_V3 if is_v3(found) else JOURNAL_SCHEMA
    return {"schema_id": schema, "sequence": len(entries), "previous": digest(entries[-1]) if entries else None,
            "kind": kind, "body": body, "at": at}


def replay(entries: list[dict]) -> dict:
    state = new_state()
    for index, item in enumerate(entries):
        _fields(item, "schema_id sequence previous kind body at", "JOURNAL_INVALID")
        require(item == entry(entries[:index], item["kind"], item["body"], item["at"]) and type(item["sequence"]) is int, "JOURNAL_INVALID")
        state = apply(state, item)
    return state


def apply(state: dict, item: dict) -> dict:
    """One journal step. The same function admits a new entry and re-reads an old journal."""
    kind, at = item["kind"], item["at"]
    require(type(kind) is str and kind in KINDS, "JOURNAL_INVALID")
    body, moment = _fields(item["body"], KINDS[kind], "JOURNAL_INVALID"), when(at)
    require(state["last_at"] is None or when(state["last_at"]) <= moment, "CLOCK_REVERSED")
    require(state["phase"] in PHASES[kind], "JOURNAL_ORDER_INVALID")
    state = dict(state, last_at=at)
    if kind == "FREEZE":
        p = validate_protocol(body["protocol"])
        _match(PS._SHA_RE, body["study_record_sha256"], "JOURNAL_INVALID")
        require(moment < when(p["native"]["window"]["starts_at"]), "NOT_PROSPECTIVE")
        return dict(state, protocol=p, phase="OPEN", sealed=digest(item), sealed_at=at)
    if kind == "START":
        return _start(state, body, item)
    native = state["protocol"]["native"]
    window, third = native["window"], is_v3(state["protocol"])
    require(kind not in (FORECAST_FIRST if not third else PRICE_FIRST), "JOURNAL_ORDER_INVALID")
    if kind in FORECAST_FIRST:
        return {"RESERVE": _reserve, "FORECAST_COMMIT": _commit, "MISSING": _missing, "DECIDE": _decide}[kind](state, native, body, item)
    if kind == "WITNESS" and third and type(body["acceptance"]) is dict and body["acceptance"].get("subject_kind") == SEQUENCING_REVIEW:
        require(state["phase"] == "OPEN" and ORS.validate_acceptance(body["acceptance"], SEQUENCING_REVIEW, sequencing_subject(state["protocol"]),
                                                                     native["release"]), "WITNESS_INVALID")
        require(when(body["acceptance"]["accepted_at"]) <= moment, "WITNESS_TIME_INVALID")
        return dict(state, witnesses=state["witnesses"] | {SEQUENCING_REVIEW})
    if kind == "WITNESS":
        subject = PRECOMMIT if state["phase"] == "OPEN" else CLOSED_SUBJECT
        require(ORS.validate_acceptance(body["acceptance"], subject, state["sealed"], native["release"]), "WITNESS_INVALID")
        require(when(state["sealed_at"]) <= when(body["acceptance"]["accepted_at"]) <= moment, "WITNESS_TIME_INVALID")
        require(subject != PRECOMMIT or moment < when(window["starts_at"]), "NOT_PROSPECTIVE")
        return dict(state, witnesses=state["witnesses"] | {subject})
    if kind == "ENROL":
        return _enrol(state, native, body, at)
    if kind in ("FORECAST", "FORECAST_P2"):
        require((kind == "FORECAST_P2") == is_v2(state["protocol"]), "FORECAST_PRODUCER_UNVERIFIED")
        if kind == "FORECAST_P2":
            _producer(state, native, body)
        return _forecast(state, native, body, at)
    if kind == "FINISH":
        require(open_market(state) is None, "RESERVATION_NOT_DISPOSED")
        require(rehearsal_over(state, moment), "WINDOW_OPEN")
        require(body["membership_sha256"] == membership(state), "MEMBERSHIP_MISMATCH")
        return dict(state, phase="REHEARSED", sealed=digest(item), sealed_at=at)
    if kind == "CLOSE":
        done = len(state["events"]) == native["enrolment_target"] or state["failures"] >= native["max_capture_failures"]
        require(done or moment >= when(window["ends_at"]), "WINDOW_OPEN")
        require(len(state["events"]) > 0, "CAMPAIGN_EMPTY")
        require(not third or open_market(state) is None, "RESERVATION_NOT_DISPOSED")
        require(body["membership_sha256"] == membership(state), "MEMBERSHIP_MISMATCH")
        return dict(state, phase="CLOSED", sealed=digest(item), sealed_at=at)
    if kind == "RELEASE":
        require(moment >= PS.evaluation_at(native), "FIRST_LOOK_NOT_DUE")
        return dict(state, phase="RELEASED")
    require(body["evaluation"] == evaluate(state, body["settlements"]), "RESULT_MISMATCH")
    return dict(state, phase="COMPLETE", result=body)


def _start(state: dict, body: dict, item: dict) -> dict:
    """Open one rehearsal. With recorded evidence an outside review of this exact plan, protocol and method comes first."""
    p, moment = validate_development(body["protocol"]), when(item["at"])
    for key in ("plan_sha256", "study_record_sha256"):
        _match(PS._SHA_RE, body[key], "JOURNAL_INVALID")
    require(moment < when(p["native"]["window"]["ends_at"]), "WINDOW_CLOSED")
    captured, review = p["native"]["evidence_origin"] == PS.CAPTURED, body["review"]
    if captured:
        require(review is not None, "DEVELOPMENT_REVIEW_MISSING")
        require(ORS.validate_acceptance(review, DEVELOPMENT_REVIEW, development_subject(body["plan_sha256"], p), p["native"]["release"])
                and when(review["accepted_at"]) <= moment, "DEVELOPMENT_REVIEW_INVALID")
    else:
        require(review is None, "FIXTURE_PROMOTION_REFUSED")  # a fixture is rehearsed, never accepted
    return dict(state, protocol=p, phase="REHEARSAL", sealed=digest(item), sealed_at=item["at"], witnesses={DEVELOPMENT_REVIEW} if captured else set())


def _enrol(state: dict, native: dict, body: dict, at: str) -> dict:
    moment, window = when(at), native["window"]
    count(body["chunk"], "JOURNAL_INVALID")
    require(not state["chunks"] or body["chunk"] == state["chunks"][-1] + 1, "CHUNK_NOT_DISPOSED")  # every chunk once, in order
    require(when(window["starts_at"]) <= when(body["started_at"]) <= moment and when(body["started_at"]) < when(window["ends_at"]), "WINDOW_CLOSED")
    require(state["failures"] < native["max_capture_failures"], "STOPPED_CAPTURE_FAILURES")
    require(body["evidence_origin"] == native["evidence_origin"], "MIXED_EVIDENCE_ORIGIN")
    _match(PS._SHA_RE, body["chunk_sha256"], "JOURNAL_INVALID")
    require(type(body["events"]) is list and type(body["refused"]) is list and len(body["events"]) + len(body["refused"]) <= MAX_MARKETS
            and type(body["unselected"]) is dict, "JOURNAL_INVALID")
    for reason, total in body["unselected"].items():
        _match(PS._NAME_RE, reason, "JOURNAL_INVALID")
        count(total, "JOURNAL_INVALID", 0)
    used = {e["event_group"] for e in native["development"]} | set(state["events"]) | {r["event_group"] for r in state["refused"]}
    markets = {e["market_id"] for e in native["development"]} | set(universe(state))

    def claim(group: str, market_id: str) -> None:
        require(group not in used and market_id not in markets, "EVENT_REPEATED")
        used.add(group)
        markets.add(market_id)
    events = dict(state["events"])
    for row in body["events"]:
        row = validate_row(row)
        claim(row["event_group"], row["market"]["market_id"])
        decided = when(row["decided_at"])
        require(when(body["started_at"]) <= decided <= moment <= decided + timedelta(seconds=native["cadence_seconds"])
                and moment < when(row["cutoff"]), "ENROLMENT_LATE")
        require(when(row["cutoff"]) <= moment + timedelta(seconds=window["longest_horizon_seconds"]), "HORIZON_INVALID")
        events[row["event_group"]] = {**row, "chunk_sha256": body["chunk_sha256"], "enrolled_at": at, "forecast": None}
    for item in body["refused"]:
        item = _fields(item, "event_group market_id reason", "JOURNAL_INVALID")
        _match(PS._NAME_RE, item["event_group"], "JOURNAL_INVALID")
        _match(PS._MARKET_RE, item["market_id"], "JOURNAL_INVALID")
        _match(PS._NAME_RE, item["reason"], "JOURNAL_INVALID")
        claim(item["event_group"], item["market_id"])
    require(len(events) <= native["enrolment_target"], "TARGET_EXCEEDED")
    stop = body["stop_reason"]
    require(stop is None or type(stop) is str and PS._NAME_RE.fullmatch(stop) is not None, "JOURNAL_INVALID")
    return dict(state, events=events, chunks=[*state["chunks"], body["chunk"]], refused=[*state["refused"], *body["refused"]],
                failures=state["failures"] + (stop is not None), unselected=state["unselected"] + Counter(body["unselected"]))


def _reserve(state: dict, native: dict, body: dict, item: dict) -> dict:
    """Every market of one reservation, before any forecast or price. From here each one stays in every denominator."""
    code, at, window = "JOURNAL_INVALID", item["at"], native["window"]
    moment, started = when(at), when(body["started_at"], "JOURNAL_INVALID")
    rehearsal, room = is_development(state["protocol"]), state["protocol"]["limits"]["max_markets"]
    if rehearsal:
        room = next_set(state)
        require(room > 0, "REHEARSAL_SETS_USED")
        require(native["evidence_origin"] != PS.CAPTURED or DEVELOPMENT_REVIEW in state["witnesses"], "DEVELOPMENT_REVIEW_MISSING")
    elif native["evidence_origin"] == PS.CAPTURED:  # nothing prospective is real before both outside records exist
        require(PRECOMMIT in state["witnesses"], "PRECOMMIT_EVIDENCE_MISSING")
        require(SEQUENCING_REVIEW in state["witnesses"], "SEQUENCING_NOT_ACCEPTED")
    require(open_market(state) is None, "RESERVATION_NOT_DISPOSED")
    count(body["operation"], code)
    require(not state["chunks"] or body["operation"] == state["chunks"][-1] + 1, "RESERVATION_NOT_DISPOSED")
    require(when(window["starts_at"]) <= started <= moment and started < when(window["ends_at"]), "WINDOW_CLOSED")
    require(state["failures"] < native["max_capture_failures"], "STOPPED_CAPTURE_FAILURES")
    require(body["evidence_origin"] == native["evidence_origin"], "MIXED_EVIDENCE_ORIGIN")
    _match(PS._SHA_RE, body["operation_sha256"], code)
    require(type(body["events"]) is list and type(body["refused"]) is list and type(body["unselected"]) is dict
            and len(body["events"]) + len(body["refused"]) <= room, code)
    for reason, total in body["unselected"].items():
        _match(PS._NAME_RE, reason, code)
        count(total, code, 0)
    used = {e["event_group"] for e in native["development"]} | set(state["events"]) | {r["event_group"] for r in state["refused"]} \
        | set(state["protocol"]["used_elsewhere"])
    markets = {e["market_id"] for e in native["development"]} | set(universe(state))

    def claim(group: str, market_id: str) -> None:
        require(group not in used and market_id not in markets, "EVENT_REPEATED")
        used.add(group)
        markets.add(market_id)
    events, order = dict(state["events"]), []
    require((body["reserved_at"] is not None) >= bool(body["events"]), code)
    for row in body["events"]:
        row, reserved = validate_reserved(row), when(body["reserved_at"], code)
        claim(row["event_group"], row["market"]["market_id"])
        require(started <= when(row["page"]["received_at"]) <= reserved <= moment, code)
        nearest = started + timedelta(seconds=COHORTS[state["protocol"]["cohort"]][0] if rehearsal else 0)
        require(nearest < when(row["cutoff"]) <= started + timedelta(seconds=window["longest_horizon_seconds"]), "HORIZON_INVALID")
        order.append((when(row["cutoff"]), int(row["market"]["market_id"])))
        events[row["event_group"]] = {**row, "chunk_sha256": body["operation_sha256"], "reserved_at": body["reserved_at"], "expires_at": body["expires_at"],
                                      "enrolled_at": at, "commit": None, "missing": None, "disposed_at": None, "disposed_sha256": None,
                                      "decision": None, "forecast": None}
    require(order == sorted(order), "RESERVATION_ORDER_INVALID")
    require(body["expires_at"] is None or started < when(body["expires_at"], code), code)
    require(body["expires_at"] is not None or not body["events"], code)
    for refused in body["refused"]:
        refused = _fields(refused, "event_group market_id reason", code)
        for key, rule in (("event_group", PS._NAME_RE), ("market_id", PS._MARKET_RE), ("reason", PS._NAME_RE)):
            _match(rule, refused[key], code)
        claim(refused["event_group"], refused["market_id"])
    require(len(events) <= native["enrolment_target"], "TARGET_EXCEEDED")
    stop = body["stop_reason"]
    require(stop is None or type(stop) is str and PS._NAME_RE.fullmatch(stop) is not None, code)
    return dict(state, events=events, chunks=[*state["chunks"], body["operation"]], refused=[*state["refused"], *body["refused"]],
                failures=state["failures"] + (stop is not None), unselected=state["unselected"] + Counter(body["unselected"]))


def _undisposed(state: dict, group: object) -> dict:
    event = state["events"].get(group) if type(group) is str else None
    require(event is not None, "EVENT_NOT_ENROLLED")
    require(event["disposed_at"] is None, "FORECAST_REPEATED")  # a forecast or its absence is final
    return event


def _commit(state: dict, native: dict, body: dict, item: dict) -> dict:
    """Seal one verified forecast while its market still has no decision price. Nothing can change it afterwards."""
    code, moment, event = "FORECAST_INVALID", when(item["at"]), _undisposed(state, body["event_group"])
    _producer(state, native, body)
    require(moment < when(event["cutoff"])
            and moment <= when(event["reserved_at"]) + timedelta(seconds=state["protocol"]["sequencing"]["forecast_age_seconds"]), "FORECAST_LATE")
    require(body["method_sha256"] == native["method"]["method_sha256"], "METHOD_MISMATCH")
    PS._probability(body["p0"], code)
    require(body["cost_usd"] is None, "TYPED_COST_REFUSED")  # the native receipt states no money figure, and a bound is never an exact cost
    _check_acceptance(native, body, moment)
    return _dispose(state, event, item, commit=body)


def _missing(state: dict, native: dict, body: dict, item: dict) -> dict:
    """No forecast, stated before the price is read. The market stays in every denominator."""
    event = _undisposed(state, body["event_group"])
    require(body["reason"] in ("FORECAST_MISSING", "FORECAST_REFUSED"), "JOURNAL_INVALID")
    return _dispose(state, event, item, missing=body["reason"])


def _dispose(state: dict, event: dict, item: dict, **found) -> dict:
    return dict(state, events={**state["events"], event["event_group"]: dict(event, disposed_at=item["at"], disposed_sha256=digest(item), **found)})


def decision_result(state: dict, event: dict, row: dict) -> tuple[str | None, dict | None]:
    """(reason without a measurement, or None; the measurement). The committed number meets the fresh price here, and only here."""
    bounds, decided = state["protocol"]["sequencing"], when(row["decided_at"])
    if event["commit"] is None:
        return event["missing"], None
    oldest = when(event["commit"]["producer"]["oldest_source_at"])
    if decided > when(event["reserved_at"]) + timedelta(seconds=bounds["forecast_age_seconds"]) \
            or decided > oldest + timedelta(seconds=bounds["source_age_seconds"]):
        return "FORECAST_STALE", None
    return None, measure(state["protocol"]["native"], row, event["commit"]["p0"])


def ready_to_price(state: dict) -> dict:
    """The one market whose price may be read next. Every forecast of its reservation is committed or stated missing first."""
    event = open_market(state)
    require(event is not None, "NOTHING_TO_DECIDE")
    require(all(e["disposed_at"] is not None for e in state["events"].values()), "FORECASTS_NOT_COMMITTED")
    return event


def _decide(state: dict, native: dict, body: dict, item: dict) -> dict:
    """The one attempt of the next market in the frozen order: a fresh pair, a stated refusal, or no attempt at all."""
    code, moment, event = "DECISION_INVALID", when(item["at"]), open_market(state)
    require(event is not None and body["event_group"] == event["event_group"], "DECISION_ORDER_INVALID")
    if body["operation"] is None:
        require(event["disposed_at"] is not None, "FORECASTS_NOT_COMMITTED")  # its forecast or the absence of one is stated first
        reason = unreachable(state, event, moment)
        require(reason is not None and body["reason"] == reason and all(
            body[k] is None for k in ("operation_sha256", "started_at", "stop_reason", "row", "measure")), "DECISION_STILL_POSSIBLE")
        return dict(state, events={**state["events"], event["event_group"]: dict(event, decision=dict(body, at=item["at"]))})
    ready_to_price(state)
    count(body["operation"], code)
    require(not state["decisions"] or body["operation"] == state["decisions"][-1] + 1, "DECISION_NOT_DISPOSED")
    _match(PS._SHA_RE, body["operation_sha256"], code)
    started, stop, row = when(body["started_at"], code), body["stop_reason"], body["row"]
    require(max(when(e["disposed_at"]) for e in state["events"].values()) <= started <= moment, "PRICE_BEFORE_COMMITMENT")
    require(unreachable(state, event, started) is None, "WINDOW_CLOSED")
    require(stop is None or type(stop) is str and PS._NAME_RE.fullmatch(stop) is not None, code)
    changed = dict(event, decision=dict(body, at=item["at"]))
    if row is None:
        _match(PS._NAME_RE, body["reason"], code)
        require(body["measure"] is None, code)
    else:
        row, decided = validate_row(row), when(row["decided_at"])
        require(stop is None and all(row[k] == event[k] for k in ("event_group", "market", "labels", "cutoff", "question_sha256", "rule_sha256",
                                                                  "rule_text_sha256")), "RESERVATION_MISMATCH")
        require(started <= decided <= moment <= decided + timedelta(seconds=native["cadence_seconds"]) and moment < when(row["cutoff"]), "DECISION_LATE")
        require((body["reason"], body["measure"]) == decision_result(state, event, row), "DECISION_RULE_MISMATCH")
        changed["decided_at"] = row["decided_at"]
        if body["measure"] is not None:  # the complete native record: the committed forecast, its fresh reference and the rule's answer
            changed["forecast"] = {**event["commit"], "reference_p0": row["reference_p0"], "measure": body["measure"], "at": item["at"]}
    return dict(state, events={**state["events"], event["event_group"]: changed}, decisions=[*state["decisions"], body["operation"]],
                failures=state["failures"] + (stop is not None))


def forecast_subject(body: dict) -> str:
    """What an independent producer acceptance must name: this probability for this event from this source and method."""
    return digest({k: body[k] for k in ("event_group", "p0", "source_sha256", "method_sha256")})


PRODUCER = ("evidence evidence_sha256 receipt_id rubric_commitment specialist_acceptance_sha256 specialist_state grounding_receipt_id case_sha256 "
            "registry_head plan_sha256 as_of")
PRODUCER_V3 = PRODUCER + " reservation_sha256 oldest_source_at"  # so the existing forecast subject also names the sealed reservation


def producer_sha256(producer: dict) -> str:
    """The source one acceptance names: everything but the number of the folder the evidence is kept in."""
    return digest({k: v for k, v in producer.items() if k != "evidence"})


def _producer(state: dict, native: dict, body: dict) -> None:
    """The native receipt this probability came from. The digest of these facts is the source an acceptance must name."""
    code = "FORECAST_PRODUCER_INVALID"
    third = is_v3(state["protocol"])
    made = _fields(body["producer"], PRODUCER_V3 if third else PRODUCER, code)
    count(made["evidence"], code, 1, MAX_OPERATIONS)
    for key in ("evidence_sha256", "specialist_acceptance_sha256", "case_sha256", "plan_sha256") + ("reservation_sha256",) * third:
        _match(PS._SHA_RE, made[key], code)
    for key in ("receipt_id", "rubric_commitment", "grounding_receipt_id", "registry_head"):  # native prefixed identities
        _text(made[key], code)
    require(body["source_sha256"] == producer_sha256(made), code)
    event = state["events"].get(body["event_group"]) if type(body["event_group"]) is str else None
    require(event is not None, "EVENT_NOT_ENROLLED")
    require(event["labels"] == P2_LABELS, P2_INELIGIBLE)
    known = event["reserved_at"] if third else event["decided_at"]  # the instant after which the forecaster saw nothing
    require(when(made["as_of"], code) == when(known), code)
    if third:
        bound = timedelta(seconds=state["protocol"]["sequencing"]["source_age_seconds"])
        require(made["reservation_sha256"] == event["chunk_sha256"], code)
        require(when(known) - bound <= when(made["oldest_source_at"], code) <= when(known), "SOURCE_STALE")
    if native["evidence_origin"] != PS.CAPTURED:  # a fixture can be rehearsed, never accepted
        require(body["acceptance"] is None and made["specialist_state"] == "FIXTURE_ACCEPTANCE_NOT_INDEPENDENT", "FIXTURE_PROMOTION_REFUSED")
        return
    require(made["specialist_state"] == "INDEPENDENTLY_ACCEPTED_AS_RECORDED" and type(body["acceptance"]) is dict, "FORECAST_NOT_ACCEPTED")
    require(body["acceptance"].get("accepted_by") == state["protocol"]["producer"]["reviewer"], "REVIEWER_MISMATCH")
    require(when(body["acceptance"].get("accepted_at"), code) >= when(known), "FORECAST_ACCEPTANCE_INVALID")


def _check_acceptance(native: dict, body: dict, moment: datetime) -> None:
    if body["acceptance"] is not None:
        require(ORS.validate_acceptance(body["acceptance"], FORECAST_SUBJECT, forecast_subject(body), native["release"])
                and when(body["acceptance"]["accepted_at"]) <= moment, "FORECAST_ACCEPTANCE_INVALID")


def _forecast(state: dict, native: dict, body: dict, at: str) -> dict:
    code, moment = "FORECAST_INVALID", when(at)
    group = body["event_group"]
    require(type(group) is str and group in state["events"], "EVENT_NOT_ENROLLED")
    event = state["events"][group]
    require(event["forecast"] is None, "FORECAST_REPEATED")
    require(moment <= when(event["decided_at"]) + timedelta(seconds=native["cadence_seconds"]) and moment < when(event["cutoff"]), "FORECAST_LATE")
    require(body["method_sha256"] == native["method"]["method_sha256"], "METHOD_MISMATCH")
    _match(PS._SHA_RE, body["source_sha256"], code)
    PS._probability(body["p0"], code)
    require(body["reference_p0"] == event["reference_p0"], "REFERENCE_PRICE_MISMATCH")
    if body["cost_usd"] is not None:
        number(body["cost_usd"], code)
    require(body["measure"] == measure(native, event, body["p0"]), "DECISION_RULE_MISMATCH")
    _check_acceptance(native, body, moment)
    return dict(state, events={**state["events"], group: dict(event, forecast=dict(body, at=at))})


def universe(state: dict) -> list[str]:
    """Every market the frozen rule selected, enrolled or refused, in the native order."""
    return sorted([e["market"]["market_id"] for e in state["events"].values()] + [r["market_id"] for r in state["refused"]], key=int)


def membership(state: dict) -> str:
    if is_v3(state["protocol"]):
        return digest({"events": sorted([g, e["market"]["market_id"], e["enrolled_at"], e["disposed_sha256"], digest(e["decision"])]
                                        for g, e in state["events"].items()), "refused": state["refused"]})
    return digest({"events": sorted([g, e["market"]["market_id"], e["enrolled_at"], digest(e["forecast"])] for g, e in state["events"].items()),
                   "refused": state["refused"]})


# ------------------------------------------------------------------ crossing into the native evaluation


def committed_at(event: dict) -> str:
    """The instant a payout must come after: the journaled decision, else the last thing this market is known to have had."""
    return event["forecast"]["at"] if event["forecast"] else event.get("decided_at") or event["enrolled_at"]


def native_settlement(event: dict, verdict: dict | None) -> dict:
    """One finalized payout as the native settlement record. Only a full winner after commitment is a label."""
    reason = "SETTLEMENT_NOT_OBSERVED" if verdict is None else verdict["reason"]
    if verdict is not None and verdict["status"] == "FINAL_FULL":
        require(verdict["condition_id"] == event["market"]["condition_id"] and verdict["capture_sha256"] == event["chunk_sha256"]
                and verdict["rule_sha256"] == event["rule_sha256"] and verdict["winning_index"] in (0, 1)
                and verdict["payout"][verdict["winning_index"]] == DENOMINATOR, "SETTLEMENT_BINDING_INVALID")
        if when(verdict["resolved_at"]) > when(committed_at(event)):
            return {"status": "SETTLED", "reason": None, "winning_token_id": event["market"]["token_ids"][verdict["winning_index"]],
                    "resolved_at": verdict["resolved_at"], "received_at": verdict["received_at"],
                    "raw_occurrence_ids": [verdict["evidence_sha256"]], "captures": [verdict["evidence_sha256"]]}
        reason = "RESOLVED_BEFORE_COMMITMENT"
    return {"status": "UNRESOLVED", "reason": reason, "winning_token_id": None, "resolved_at": None, "received_at": None,
            "raw_occurrence_ids": [], "captures": []}


def native_events(state: dict) -> dict:
    """Index 0 takes the native ``yes`` slot. The slot is an orientation only; display labels keep their own text."""
    out = {}
    for group, event in state["events"].items():
        made, forecast, execution = event["forecast"], None, None
        if made is not None:
            found = made["measure"]
            forecast = {"decision": found["decision"], "reason": found["reason"], "p_yes": made["p0"], "market_p_yes": made["reference_p0"],
                        "token_id": found["position_id"], "cost_usd": made["cost_usd"], "at": made["at"]}
            if found["decision"] == "TRADE":
                execution = {k: found[k] for k in ("filled", "principal", "fee", "depth_for_size")}
        out[group] = {"market": event["market"], "yes_token_id": event["market"]["token_ids"][0], "forecast": forecast, "execution": execution}
    return out


def evaluate(state: dict, settlements: dict) -> dict:
    """The native evaluation, unchanged, over every enrolled event."""
    require(type(settlements) is dict and set(settlements) == set(state["events"]), "SETTLEMENT_INCOMPLETE")
    native = native_protocol(state["protocol"], universe(state))
    PS.validate_protocol(native)
    checked = {g: native_settlement(state["events"][g], v) for g, v in settlements.items()}
    return PS.evaluate(native, PS.study_events({"protocol": native, "events": native_events(state)}, checked), state["failures"])


def development_event(native: dict, row: dict, p0: str, verdict: dict, cost_usd: str) -> dict:
    """One retrospective development row for a later protocol. It is diagnostic: never holdout evidence."""
    made = measure(native, validate_row(row), p0)
    settled = native_settlement({**row, "chunk_sha256": verdict["capture_sha256"], "forecast": None}, verdict)
    require(settled["status"] == "SETTLED", "DEVELOPMENT_UNSETTLED")
    won = made["decision"] == "TRADE" and settled["winning_token_id"] == made["position_id"]
    with localcontext() as context:
        context.prec = 50
        result = PS.event_return({"payout_per_share": int(won), **{k: made[k] for k in ("decision", "filled", "principal", "fee")}},
                                 native["size"]["shares"], PS.ADVERSE[0], number(cost_usd, "COST_INVALID"))
    return {"event_group": row["event_group"], "market_id": row["market"]["market_id"], "decided_at": row["decided_at"],
            "known_at": settled["resolved_at"], "net_usdc_per_intended_share": PS.text(result)}


def evidence_class(state: dict) -> tuple[str, list[str]]:
    """What the journal can show about its own origin. Digests and self-reported times never move it up."""
    if state["protocol"]["native"]["evidence_origin"] != PS.CAPTURED:
        return "TECHNICAL_FIXTURE_MEASUREMENT", ["CONTROLLED_FIXTURE_ORIGIN"]
    unaccepted = not state["events"] or any(e["forecast"] is None or e["forecast"]["acceptance"] is None for e in state["events"].values())
    missing = [code for code, bad in (("PRECOMMIT_NOT_INDEPENDENTLY_HELD", PRECOMMIT not in state["witnesses"]),
                                      ("CLOSED_HOLDOUT_NOT_INDEPENDENTLY_HELD", CLOSED_SUBJECT not in state["witnesses"]),
                                      ("SEQUENCING_NOT_INDEPENDENTLY_ACCEPTED",
                                       is_v3(state["protocol"]) and SEQUENCING_REVIEW not in state["witnesses"]),
                                      ("FORECAST_NOT_INDEPENDENTLY_ACCEPTED", unaccepted)) if bad]
    return "RECORDED_ORIGIN_UNPROVEN" if missing else "INDEPENDENTLY_ACCEPTED_AS_RECORDED", missing


def report(state: dict) -> dict:
    """Readiness, gaps and the measurement. No status here is an acceptance, and the last two gates are never met here."""
    require(state["protocol"] is not None, "CAMPAIGN_NOT_FROZEN")
    if is_development(state["protocol"]):
        return rehearsal_report(state)
    native = state["protocol"]["native"]
    grade, missing = evidence_class(state)
    found = state["result"]["evaluation"] if state["result"] else None
    required = PS.required_events(Decimal(native["target_mean"]), PS.development_deviation(native))
    made = [e["forecast"]["measure"]["decision"] for e in state["events"].values() if e["forecast"] is not None]
    counts = {"selected": len(state["events"]) + len(state["refused"]), "enrolled": len(state["events"]), "refused": len(state["refused"]),
              "forecast": len(made), "traded": made.count("TRADE"), "refused_by_rule": made.count("REFUSED"),
              "missing_forecast": len(state["events"]) - len(made), "chunks": len(state["chunks"]), "failures": state["failures"],
              "unselected": dict(sorted(state["unselected"].items()))}

    def gate(name: str, need: str, met: bool, label: str = "MET_IN_THIS_MEASUREMENT") -> dict:
        return {"gate": name, "need": need, "state": label if met else "MISSING"}

    def clear(*codes: str) -> bool:
        return found is not None and not set(codes) & set(found["blockers"])
    gates = [
        gate("ENROLMENT", f"{native['enrolment_target']} fixed before the window", len(state["events"]) == native["enrolment_target"]),
        gate("INDEPENDENT_SCORED_GROUPS", f">={required}", clear("SCORED_EVENTS_BELOW_REQUIRED")),
        gate("SCORED_COVERAGE", f">={PS.COVERAGE}", clear("SCORED_COVERAGE_BELOW_90_PERCENT")),
        gate("BRIER_NO_WORSE_THAN_SAME_EVENT_MARKET", "model <= market", clear("MODEL_BRIER_WORSE_THAN_MARKET", "SCORED_EVENTS_BELOW_REQUIRED")),
        gate("DEPTH_FOR_SIZE", f">={PS.COVERAGE} of traded", clear("DEPTH_FOR_SIZE_BELOW_90_PERCENT")),
        gate("ALL_COSTS_AND_EXACT_FEES", "every event", clear("COST_UNKNOWN", "FILL_OR_FEE_UNKNOWN")),
        gate("LOWER_BOUND_" + PS.MEASURE.upper(), f">={PS.HURDLE} at adverse {PS.ADVERSE[0]} and {PS.ADVERSE[1]}",
             clear("STATISTIC_BELOW_HURDLE", "ZERO_VARIANCE", "COST_UNKNOWN", "FILL_OR_FEE_UNKNOWN")),
        gate("EVIDENCE_ORIGIN", "INDEPENDENTLY_ACCEPTED_AS_RECORDED", not missing, "MET_AS_RECORDED"),
        gate("NATIVE_CONTINUITY", "a native V2 continuity contract", False),
        gate("CANONICAL_STUDY_ACCEPTANCE", "a separate independent decision", False)]
    out = {"status": "MEASUREMENT_ONLY" if found else "IN_PROGRESS", "phase": state["phase"], "evidence_class": grade, "origin_gaps": missing,
           "counts": counts, "gates": gates, "measurement": found, "study_accepted": False, "hunter_or_p2": False, "paper_or_live": False}
    if is_v2(state["protocol"]):  # every enrolled event without a verified forecast, named by digest; it stays in each denominator
        out["missing_forecasts"] = sorted(digest(g) for g, e in state["events"].items() if e["forecast"] is None)
    if is_v3(state["protocol"]):
        rows = state["events"].values()
        out["sequence"] = {**_sequence_counts(rows), "proposal": SEQUENCING_PROPOSAL["status"], "review_recorded": SEQUENCING_REVIEW in state["witnesses"]}
        out["cost"] = {"native_receipt": "UNKNOWN", "native_cost_gate": "UNKNOWN", "rule": COST_RULE}
    return out


def _sequence_counts(rows) -> dict:
    return {"reserved": len(rows), "committed_before_price": sum(e["commit"] is not None for e in rows),
            "stated_missing": sum(e["missing"] is not None for e in rows), "priced": sum(bool(e["decision"] and e["decision"]["row"]) for e in rows),
            "undecided": sum(e["decision"] is None for e in rows),
            "without_measurement": dict(sorted(Counter(e["decision"]["reason"] for e in rows if e["decision"] and e["decision"]["reason"]).items()))}


# ------------------------------------------------------------------ development diagnostics: what one priced market would have faced

DELAY_EVIDENCE = {
    "status": "REQUIRED_NOT_AVAILABLE", "applies_when": "secondsDelay is above zero or not published",
    "needs": ["the published delay of the exact market, read at the decision", "a numbered channel snapshot of both positions before the decision",
              "every numbered change from that snapshot to the end of the delay, in one epoch and without a gap",
              "receipt and venue time of each, on one clock with a stated error", "an independent review of that span"],
    "does_not_count": ["a second book read later", "the decision book itself", "an assumed price move"]}
DIAGNOSTIC_ADVERSE = ("0", "0.01", "0.03", "0.05")  # a stated scenario per share, not an estimate


def _fee_span(used: list) -> dict:
    """The taker fee of the levels a hypothetical size would use. Each rounded share fee lies within one quantum of its upper end, and
    a part of a share is rounded once more, so both ends of every level are rounded outward."""
    if any(x["fee_upper"] is None for x, _ in used):
        return {"state": "UNKNOWN", "lower": None, "upper": None}
    step = Decimal(FEE_QUANTUM)
    exact = all(x["fee"] is not None and q == q.to_integral_value() for x, q in used)
    high = sum(((Decimal(x["fee_upper"]) * q).quantize(step, ROUND_CEILING) for x, q in used), Decimal(0))
    low = high if exact else sum(((max(Decimal(0), Decimal(x["fee_upper"]) - step) * q).quantize(step, ROUND_FLOOR) for x, q in used), Decimal(0))
    return {"state": "EXACT" if exact else "BOUNDED", "lower": plain(low), "upper": plain(high)}


def decision_diagnostics(native: dict, row: dict, p0: str | None) -> dict:
    """Both sides of one observed pair at the frozen hypothetical size. Nothing here is an order, a fill or a return, and no native
    refusal changes: a bounded fee stays bounded and the price of a delay stays unknown."""
    shares, delay, sides = Decimal(native["size"]["shares"]), row["seconds_delay"], []
    with localcontext() as context:
        context.prec = 50
        for side, book in enumerate(row["books"]):
            fills, visible, _ = EV._sweep(tuple((x["price"], x["size"]) for x in book["asks"]), lambda price: True, shares)
            filled, principal = sum((q for _, q in fills), Decimal(0)), sum((p * q for p, q in fills), Decimal(0))
            levels, margins = {Decimal(x["price"]): x for x in book["asks"]}, None
            fee = _fee_span([(levels[p], q) for p, q in fills])
            if p0 is not None and filled == shares and fee["upper"] is not None:
                each = (Decimal(p0) if side == 0 else 1 - Decimal(p0)) - (principal + Decimal(fee["upper"])) / filled
                margins = {a: plain((each - Decimal(a)).quantize(Decimal("0.000001"), ROUND_FLOOR)) for a in DIAGNOSTIC_ADVERSE}
            best = book["asks"][0]["price"]
            sides.append({"side_index": side, "best_bid": book["best_bid"], "best_ask": best, "spread": plain(Decimal(best) - Decimal(book["best_bid"])),
                          "visible_ask_shares": plain(visible), "covers_size": filled == shares, "principal": plain(principal), "fee": fee,
                          "modelled_margin_per_share": margins})
    state = "UNKNOWN" if delay is None else "POSITIVE" if delay else "NONE"
    return {"claim": "DIAGNOSTIC_ONLY_NOT_AN_EXECUTION", "shares": native["size"]["shares"], "sides": sides,
            "delay": {"state": state, "seconds": delay, "cost": "NOT_APPLICABLE" if state == "NONE" else "UNKNOWN"},
            "margin_basis": "OBSERVED_BOOK" if state == "NONE" else "OBSERVED_BOOK_WITHOUT_THE_UNKNOWN_COST_OF_THE_DELAY", "provider_cost": "UNKNOWN"}


def rehearsal_report(state: dict) -> dict:
    """What one rehearsal did. Every attempt is counted, and no field here can pass a native gate."""
    p, rows, decisions = state["protocol"], list(state["events"].values()), []
    made = [e["forecast"]["measure"]["decision"] for e in rows if e["forecast"] is not None]
    for event in rows:
        decision, commit, measured = event["decision"] or {}, event["commit"], event["forecast"] and event["forecast"]["measure"]
        decisions.append({"event": digest(event["event_group"]), "forecast": "COMMITTED" if commit else event["missing"] or "NOT_YET",
                          "decision": measured and measured["decision"], "reason": measured["reason"] if measured else decision.get("reason"),
                          "diagnostics": decision_diagnostics(p["native"], decision["row"], commit and commit["p0"]) if decision.get("row") else None})
    captured = p["native"]["evidence_origin"] == PS.CAPTURED
    return {"status": "DEVELOPMENT_ONLY", "phase": state["phase"],
            "evidence_class": "DEVELOPMENT_RECORDED_ORIGIN_UNPROVEN" if captured else "DEVELOPMENT_FIXTURE",
            "cohort": p["cohort"], "sets": {"planned": p["sets"], "used": len(state["chunks"])}, "review_recorded": DEVELOPMENT_REVIEW in state["witnesses"],
            "counts": {"selected": len(rows) + len(state["refused"]), "enrolled": len(rows), "refused": len(state["refused"]), "forecast": len(made),
                       "traded": made.count("TRADE"), "refused_by_rule": made.count("REFUSED"), "missing_forecast": len(rows) - len(made),
                       "failures": state["failures"], "unselected": dict(sorted(state["unselected"].items()))},
            "sequence": _sequence_counts(rows), "decisions": decisions, "delay_evidence": DELAY_EVIDENCE,
            "cost": {"native_receipt": "UNKNOWN", "native_cost_gate": "UNKNOWN", "rule": COST_RULE},
            "native_continuity_gate": "BLOCKED", "qualifies_for_holdout": False, "study_accepted": False, "hunter_or_p2": False, "paper_or_live": False}


# ------------------------------------------------------------------ development planning: the proposed stream review, and native power

CONTINUITY_PROPOSAL = {
    "schema_id": "s10-v2-decision-continuity-proposal-v1", "status": "PROPOSED_NOT_ACCEPTED",
    "question": "which recorded channel evidence would show the state of both positions around one decision?",
    "documentation": "https://docs.polymarket.com/market-data/realtime-data",
    "documented": ["a change number rises by one within an epoch; the epoch changes when the publisher restarts",
                   "numbers are compared only within one epoch",
                   "a subscription snapshot may carry no number; a gap before the first numbered change cannot be seen then",
                   "after a missed change, a restart, a change without a number or a disconnect, start again from a fresh snapshot",
                   "a change and its mirror on the other outcome share one number"],
    "would_need": {
        "start": "one numbered snapshot per position, received before the decision",
        "alignment": "every change from the snapshot number + 1, without a gap, in the same epoch, to a change received after the decision",
        "pair": "both REST books equal the rebuilt state at a number inside the span, and that number is the same for both positions",
        "timing": "receipt time on one local clock with a stated error, venue time of each frame, and the decision between two received changes",
        "gap": "any gap, unnumbered frame, epoch change, missed heartbeat or disconnect ends the span; a decision after it is not covered",
        "resync": "a fresh numbered snapshot starts a new span; spans are never joined"},
    "does_not_show": ["that the source published everything", "a fill", "the state after a delay unless the span reaches past it"],
    "current_tool": "the bounded connection opens after a decision and cannot give this evidence; no stream code changes in this version",
    "needs": "a separate independent review and its own work package; native continuity stays BLOCKED"}
DEVELOPMENT_ROOTS = {
    "status": "PLAN_ONLY", "events_per_root": 3,
    "each_root_needs": ["its own plan, protocol, state root and typed approvals", "source rights and a fee review that are valid on its own dates",
                        "its own independent development review", "every event group of all earlier roots in used_elsewhere"],
    "native_split": "settled development groups on both sides of a split of at least seven days, then at least seven days before a holdout",
    "settlement": "after FINISH only, in the same root; a payout outside one chain search stays unscored",
    "never": "rows of these roots are not added up and not relabelled as holdout; a later protocol needs a separate decision on them"}
POWER_TARGETS = ("0.10", "0.05", "0.03")


def power_plan(workflow: dict, seconds_per_request: str, groups: dict) -> dict:
    """What the unchanged native rules ask for. ``groups`` is the number of usable independent groups seen in one look at a cohort, or
    None where nobody has measured it. One observed number is a scenario, never a forecast of supply."""
    code = "PLAN_INPUT_INVALID"
    pace, size = number(seconds_per_request, code, "0.01", "15"), set_capacity(workflow)
    require(size > 0, "GRANT_TOO_SHORT_FOR_ONE_PLAN")
    require(type(groups) is dict and set(groups) <= set(COHORTS), code)
    for found in groups.values():
        found is None or count(found, code, 0, 100_000)
    cycle, pages, targets = cycle_seconds(workflow, size), int((MAX_PAGES * pace).to_integral_value(rounding=ROUND_CEILING)), []
    for target in POWER_TARGETS:
        scored, supply = PS.required_events(Decimal(target), PS.DEFAULT_SD), {}
        enrolled = int((scored / PS.COVERAGE).to_integral_value(rounding=ROUND_CEILING))
        sets = -(-enrolled // size)
        for cohort, (low, high) in COHORTS.items():
            seen = groups.get(cohort)
            looks = -(-enrolled // seen) if seen else None
            span = looks and looks * (high - low)  # a new look shows new markets only after the cohort's own width has passed
            supply[cohort] = {"groups_per_look": seen, "looks": looks, "coverage_seconds": span,
                              "state": "SUPPLY_UNKNOWN" if seen is None else "NO_SUPPLY_SEEN" if seen == 0 else
                              "FITS_ONE_FEE_REVIEW" if span <= FEE_REVIEW_SECONDS else "LONGER_THAN_ONE_FEE_REVIEW"}
        targets.append({"target_usdc_per_share": target, "assumed_deviation": str(PS.DEFAULT_SD), "scored": scored, "enrolled": enrolled, "sets": sets,
                        "grants": enrolled, "operations": sets + enrolled, "above_operation_ceiling": sets + enrolled > MAX_OPERATIONS,
                        "above_native_event_maximum": enrolled > PS.MAX_EVENTS, "attended_seconds": sets * (pages + cycle), "supply": supply,
                        "provider_cost": "UNKNOWN"})
    return {"status": "SCENARIO_NOT_FORECAST", "targets": targets, "operation_ceiling": MAX_OPERATIONS, "safe_plans": size, "cycle_seconds": cycle,
            "fee_review_seconds": FEE_REVIEW_SECONDS, "minimum_calendar_seconds": {"development_split": PS.MIN_EMBARGO, "embargo": PS.MIN_EMBARGO},
            "settlement_lookback": settlement_lookback(sum(DEVELOPMENT_SETS[-1])), "roots": DEVELOPMENT_ROOTS,
            "unknown": ["supply over time", "real seconds of approval, batch and review", "provider cost"], "native_gates": "UNCHANGED", "spend_usd": 0}


# ------------------------------------------------------------------ cost evidence, kept apart from the native gate

COST_SCHEMA = "s10-v2-cost-evidence-v1"
COST_BASES = ("PROVIDER_USAGE_RECORD", "SUBSCRIPTION_PERIOD_CHARGE")
COST_NEED = ("the provider's own charge record for the whole campaign period, with every started attempt of every user of that charge, "
             "checked by an outside reviewer")


def cost_evidence(value: object, *, campaign: dict, approvers: list[str]) -> dict:
    """One private cost receipt against this campaign. ``campaign`` has campaign_id, release, method_sha256, starts_at, ends_at and
    ``attempts``, the native batches kept in the root. The result never changes the journal or the native gate."""
    out = {"native_receipt": "UNKNOWN", "native_cost_gate": "UNKNOWN", "rule": COST_RULE, "state": "UNKNOWN", "evidenced_allocation_usd": None,
           "conservative_bound_usd": None, "needs": COST_NEED}
    if value is None:
        return out
    code = "COST_EVIDENCE_INVALID"
    r = _fields(value, "schema_id campaign_id release method_sha256 provider basis rule period_from period_until charge_usd overhead_usd document_sha256 "
                       "consumers reviewer review_record_sha256 reviewed_at", code)
    require(r["schema_id"] == COST_SCHEMA and r["basis"] in COST_BASES and r["rule"] == COST_RULE, code)
    require(all(r[k] == campaign[k] for k in ("campaign_id", "release", "method_sha256")), "COST_OF_ANOTHER_CAMPAIGN")
    _text(r["provider"], code)
    for key in ("document_sha256", "review_record_sha256"):
        _match(PS._SHA_RE, r[key], code)
    require(_text(r["reviewer"], code).strip().casefold() not in {a.strip().casefold() for a in approvers}, "REVIEWER_NOT_INDEPENDENT")
    begins, ends = when(r["period_from"], code), when(r["period_until"], code)
    require(begins <= when(campaign["starts_at"]) and when(campaign["ends_at"]) <= ends <= when(r["reviewed_at"], code), "COST_PERIOD_INCOMPLETE")
    charge = number(r["charge_usd"], code)
    require(charge > 0, "COST_ZERO_NOT_EVIDENCED")
    require(type(r["consumers"]) is list and 0 < len(r["consumers"]) <= 100, code)
    started: dict = {}
    for row in r["consumers"]:
        row = _fields(row, "campaign_id completed failed refused", code)
        _match(PS._NAME_RE, row["campaign_id"], code)
        require(row["campaign_id"] not in started, "COST_COUNTED_TWICE")
        started[row["campaign_id"]] = sum(count(row[k], code, 0) for k in ("completed", "failed", "refused"))
    own = started.get(r["campaign_id"], 0)
    require(own > 0 and own >= campaign["attempts"], "COST_ATTEMPTS_OMITTED")
    require(r["basis"] != COST_BASES[0] or set(started) == {r["campaign_id"]}, "COST_COUNTED_TWICE")  # a usage record is of one campaign
    if r["overhead_usd"] is None:
        return dict(out, needs="the overhead of the same period; it is not assumed to be zero")
    overhead = number(r["overhead_usd"], code)
    with localcontext() as context:
        context.prec = 50
        share = charge * own / sum(started.values()) + overhead
        return dict(out, state="ALLOCATION_PROPOSED_NOT_ACCEPTED", evidenced_allocation_usd=plain(share.quantize(Decimal("0.000001"), ROUND_CEILING)),
                    conservative_bound_usd=plain(charge + overhead), needs="a separate decision that this allocation is an exact native cost")


# ------------------------------------------------------------------ one private list of what a real run still needs


def prerequisites(plan: dict | None, admitted: list[str], at: str, witnesses: set = frozenset()) -> list[dict]:
    """Every outside record of one forecast-first campaign. An item is never resolved by software, only found or missing."""
    rows = [{"item": "SOURCE_RIGHTS", "subject": r["source"], "state": r["state"], "by": "owner", "needs": r["reason"]}
            for r in source_admission([] if plan is None else plan["rights"], at)["sources"]]

    def add(item: str, state: str, by: str, needs: str, subject: str | None = None) -> None:
        rows.append({"item": item, "subject": subject, "state": state, "by": by, "needs": needs})
    policy = plan["fee_policy"] if is_v2(plan) else None
    current = policy is not None and when(policy["reviewed_at"]) <= when(at) < when(policy["valid_until"])
    add("FEE_REVIEW", "RECORDED" if current else "MISSING", "fee reviewer", "a reading of the fee page that is current at every price request")
    add("EGRESS_CONTROL", "NAMED" if plan is not None else "MISSING", "owner", "an outer network control that allows only the named hosts")
    for scope in CEILINGS:
        add("SCOPE_APPROVAL", "RECORDED" if scope in admitted else "MISSING", "owner", "one typed approval of the exact plan", scope)
    add("PROVIDER_TRANSFER_RIGHTS", "PER_RESEARCH_SOURCE", "owner", "a basis that covers getting, keeping and sending each research source to the provider")
    for item, needs in (("NATIVE_GRANT", "one exact plan digest, one campaign, at most 900 s"),
                        ("PREFLIGHT_OPERATOR_RECORD", "the preflight alias of that exact plan"),
                        ("SPECIALIST_OPERATOR_RECORD", "the specialist alias of that exact plan"),
                        ("RUBRIC_COMMITMENT", "the commitment that the grant and the acceptance both name")):
        add(item, "PER_PLAN", "owner", needs)
    add("TYPED_SET_DIGEST", "PER_BATCH_SET", "owner", "the digest of the exact ordered set, typed at a terminal")
    add("SPECIALIST_ACCEPTANCE", "PER_RECEIPT", "independent reviewer", "the native acceptance of the receipt and its rubric")
    add("FORECAST_ACCEPTANCE", "PER_RECEIPT", "independent reviewer", "the acceptance of the forecast subject, before any price request")
    outside = ((PRECOMMIT, "the frozen protocol, held outside before the window"),
               (SEQUENCING_REVIEW, "a review of the forecast-first order and the point-in-time scope"))
    if is_development(plan):
        outside = ((DEVELOPMENT_REVIEW, "a review of the exact development plan, protocol and method, before the first reservation"),)
    for subject, needs in outside:
        add("OUTSIDE_WITNESS", "RECORDED" if subject in witnesses else "MISSING", "independent reviewer", needs, subject)
    add("NATIVE_CONTINUITY", "BLOCKED", "independent reviewer", "a native V2 continuity contract; two books at one instant are not a lossless stream")
    add("EXACT_COST", "UNKNOWN", "cost reviewer", COST_NEED)
    return rows


# ------------------------------------------------------------------ campaign arithmetic


def operation_plan(enrolment_target: int, usable: int, attempted: int, seconds_per_request: str, development_chunks: int = 2) -> dict:
    """Finite budgets for one campaign from a stated yield. ``usable``/``attempted`` is an observed ratio, not a promise."""
    code = "PLAN_INPUT_INVALID"
    count(enrolment_target, code, 1, PS.MAX_EVENTS)
    count(attempted, code)
    count(usable, code, 1, attempted)
    count(development_chunks, code, 1, 20)
    pace = number(seconds_per_request, code, "0.01", "15")
    holdout = -(-enrolment_target * attempted // (usable * MAX_MARKETS))
    chunks = holdout + development_chunks
    settlements = 2 * -(-enrolment_target // MAX_MARKETS) + development_chunks  # a second look for late resolutions
    require(chunks <= MAX_OPERATIONS, code)
    per = {"DISCOVERY": {"requests": 20, "bytes": 24 * MIB, "seconds": 240}, "CAPTURE": {"requests": 64, "bytes": 40 * MIB, "seconds": 240},
           "CHANNEL": {"requests": 1, "bytes": 8 * MIB, "seconds": 300}, "SETTLEMENT": CEILINGS["SETTLEMENT"], "STUDY": CEILINGS["STUDY"]}
    operations = {"DISCOVERY": chunks, "CAPTURE": chunks, "CHANNEL": development_chunks, "SETTLEMENT": settlements, "STUDY": 1}
    budgets = {s: {"operations": n, **{k: n * v for k, v in per[s].items()}, "per_operation": per[s]} for s, n in operations.items()}
    return {"status": "NOT_STARTED_NOT_AUTHORIZED", "enrolment_target": enrolment_target, "yield_basis": {"usable": usable, "attempted": attempted},
            "chunks": {"development": development_chunks, "holdout_at_this_yield": holdout, "markets_per_chunk": MAX_MARKETS, "requests_per_chunk": 84},
            "expected_chunk_seconds": str((84 * pace).to_integral_value(rounding=ROUND_CEILING)), "chunk_fits_deadline": 84 * pace < 240,
            "budgets": budgets, "requests_total": sum(b["requests"] for b in budgets.values()), "spend_usd": 0,
            "owner_records": {"one_each_for_the_campaign": sorted(CEILINGS), "per_chunk": 0},
            "external_acceptances": [PRECOMMIT, CLOSED_SUBJECT, FORECAST_SUBJECT], "price_scopes_end": FEE_UNTIL,
            # Development rows captured under this fee review cannot be followed by a holdout under it: the embargo is as long.
            "minimum_embargo_seconds": PS.MIN_EMBARGO,
            "holdout_needs_fee_revalidation": when(FEE_FROM) + timedelta(seconds=PS.MIN_EMBARGO) >= when(FEE_UNTIL)}


def predecision_plan(enrolment_target: int, usable: int, attempted: int, seconds_per_request: str, workflow: dict, measured: bool = False) -> dict:
    """The forecast-first campaign: exact grants, sets and operations. ``usable``/``attempted`` is the share of reserved markets that
    ends with a measurement. Every reserved market counts, so a low share cannot be repaired by taking more of them."""
    code = "PLAN_INPUT_INVALID"
    count(enrolment_target, code, 1, PS.MAX_EVENTS)
    count(attempted, code)
    count(usable, code, 1, attempted)
    pace, size = number(seconds_per_request, code, "0.01", "15"), set_capacity(workflow)
    blockers, each = [] if size else ["GRANT_TOO_SHORT_FOR_ONE_PLAN"], max(size, 1)
    sets = -(-enrolment_target // each)
    pages = int((MAX_PAGES * pace).to_integral_value(rounding=ROUND_CEILING))
    priced = int(((MAX_PAGES + 2) * pace).to_integral_value(rounding=ROUND_CEILING))
    cycle = cycle_seconds(workflow, each)
    span = sets * (pages + cycle)
    for name, bad in (("CAPTURE_SLOWER_THAN_PLANNED", priced > workflow["capture_seconds"]), ("OPERATIONS_ABOVE_CEILING", sets + enrolment_target > MAX_OPERATIONS),
                      ("LONGER_THAN_ONE_FEE_REVIEW", span > FEE_REVIEW_SECONDS), ("SCORED_COVERAGE_NOT_REACHED", Decimal(usable) / attempted < PS.COVERAGE)):
        if bad:
            blockers.append(name)
    return {"status": "NOT_STARTED_NOT_AUTHORIZED", "basis": "MEASURED" if measured else "SCENARIO_NOT_FORECAST", "enrolment_target": enrolment_target,
            "yield_basis": {"usable": usable, "attempted": attempted},
            "set": {"native_plan_limit": ORS.MAX_PLANS, "safe_plans": size, "grant_seconds": GRANT_SECONDS, "admission_margin_seconds": ADMISSION_MARGIN,
                    "workflow": workflow, "cycle_seconds": cycle},
            "reserved": {"RESERVATION": {"operations": sets, "requests": sets * MAX_PAGES},
                         "NATIVE_P2_BATCH": {"sets": sets, "owner_grants": enrolment_target, "operator_records": 2 * enrolment_target,
                                             "provider_requests": 2 * enrolment_target, "cost": "UNKNOWN_SUBSCRIPTION_QUOTA", "retries": 0},
                         "INDEPENDENT_REVIEW": {"receipts": enrolment_target, "acceptances": 2 * enrolment_target},
                         "DECISION": {"operations": enrolment_target, "requests": enrolment_target * (MAX_PAGES + 2)},
                         "SETTLEMENT": {"sessions": 2 * -(-enrolment_target // MAX_MARKETS), "requests_each": CEILINGS["SETTLEMENT"]["requests"]}},
            "attended_seconds": span, "settlement_lookback": settlement_lookback(min(MAX_MARKETS, enrolment_target)), "blockers": blockers, "spend_usd": 0}


BLOCK_SECONDS = 2  # Polygon's nominal block time, for planning only


def settlement_lookback(markets: int, max_requests: int = CEILINGS["SETTLEMENT"]["requests"]) -> dict:
    """How far back one session can search for a resolution event when every one of its markets has a result."""
    count(markets, "PLAN_INPUT_INVALID", 1, MAX_MARKETS)
    pages = max(0, (max_requests - 8 - 2 * markets - (2 * markets + 3)) // 2 + 1)
    return {"markets": markets, "log_queries": pages, "seconds": pages * BLOCK_SPAN * BLOCK_SECONDS, "later": "UNSUPPORTED_STAYS_UNSCORED"}


def forecast_plan(enrolment_target: int, usable: int, attempted: int, seconds_per_request: str, workflow: dict, measured: bool = False) -> dict:
    """The second-version campaign: one native batch, one review and one settlement per event, each reserved on its own.
    Without a measured yield this is a scenario. A blocker here means the campaign must not start as planned."""
    code = "PLAN_INPUT_INVALID"
    count(enrolment_target, code, 1, PS.MAX_EVENTS)
    count(attempted, code)
    count(usable, code, 1, attempted)
    pace, each = number(seconds_per_request, code, "0.01", "15"), chunk_capacity(workflow, PS.MAX_CADENCE)
    blockers = ["CADENCE_TOO_SHORT_FOR_ONE_FORECAST"] if each == 0 else []
    size = min(max(each, 1), MAX_MARKETS)
    chunks = -(-enrolment_target * attempted // (usable * size))
    if chunks > MAX_OPERATIONS:
        blockers.append("OPERATIONS_ABOVE_CEILING")
    capture = ((MAX_PAGES + 2 * size) * pace).to_integral_value(rounding=ROUND_CEILING)
    span = chunks * (int(capture) + sum(workflow.values()) * size)
    if span > FEE_REVIEW_SECONDS:
        blockers.append("LONGER_THAN_ONE_FEE_REVIEW")
    settled = min(MAX_MARKETS, enrolment_target)
    return {"status": "NOT_STARTED_NOT_AUTHORIZED", "basis": "MEASURED_YIELD" if measured else "SCENARIO_NOT_FORECAST",
            "yield_basis": {"usable": usable, "attempted": attempted}, "enrolment_target": enrolment_target,
            "chunk": {"markets": size, "requests": MAX_PAGES + 2 * size, "seconds": str(capture), "cadence_seconds": PS.MAX_CADENCE, "workflow": workflow},
            "reserved": {"CHUNK": {"operations": chunks, "requests": chunks * (MAX_PAGES + 2 * size)},
                         "NATIVE_P2_BATCH": {"plans": enrolment_target, "provider_requests": 2 * enrolment_target, "owner_grants": enrolment_target,
                                             "cost": "UNKNOWN_SUBSCRIPTION_QUOTA", "retries": 0},
                         "INDEPENDENT_REVIEW": {"receipts": enrolment_target, "seconds": enrolment_target * workflow["review_seconds"]},
                         "SETTLEMENT": {"sessions": 2 * -(-enrolment_target // MAX_MARKETS), "requests_each": CEILINGS["SETTLEMENT"]["requests"]}},
            "attended_seconds": span, "settlement_lookback": settlement_lookback(settled), "blockers": blockers, "spend_usd": 0,
            "embargo": {"seconds": PS.MIN_EMBARGO, "fee_review": "read the fee page again at the holdout start; it is never dated ahead"}}
