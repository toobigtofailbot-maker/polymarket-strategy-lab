"""Pure rules of the autonomous paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01).

No file, clock, process or network access: every function takes bytes, mappings and integers and returns values or raises
``CycleStop`` with a closed code. The reading, writing and starting is ``tools/deployment/run_autonomous_paper.py``.

What lives here: the one standing owner record and what it allows now, the derived receipts of its children, the choice of
markets with a reason for each, the fee check, exact resolutions, the seal chain, the rows of one paper cycle, the view that the
native learning rules read, and the closed status. Everything is research paper: nothing here can place, approve or promote.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
import json
import re

from src.data_layer.analytical_research import research_adaptation as RA
from src.data_layer.analytical_research import source_broker as SB
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha
from src.data_layer.analytical_research.source_grounding import SECRET_RE

RECORD_SCHEMA, RECEIPT_SCHEMA = "s10-paper-standing-authorization-v1", "s10-autonomous-paper-receipt-v1"
MODE, DERIVED = "PAPER_ONLY", "DERIVED_FROM_STANDING_AUTHORIZATION"
PUBLIC_SOURCE, FIXTURE_SOURCE = "POLYMARKET_PUBLIC", "SYNTHETIC_FIXTURE"
ROUTE_OFF, ROUTE_PLAN, ROUTE_FIXTURE = "OFF", "CHATGPT_PLAN_OAUTH", "SYNTHETIC_IN_MEMORY"
STATEMENTS = ("entitled_for_unattended_use", "purchased_credits_disabled", "model_visible_in_account", "unknown_cost_accepted")
NS = 1_000_000_000
MAX_RECORD_BYTES, MAX_VALID_NS, RECEIPT_NS = 65_536, 31 * 86_400 * NS, 900 * NS

# Every number of the record: (lowest, highest). A whole number stays a whole number; an amount is a decimal text.
WHOLE = {
    "universe": {"pages_per_scan": (1, 50), "markets_per_segment": (1, 50), "min_hours_to_end": (1, 8760), "max_hours_to_end": (1, 8760),
                 "rows_per_segment": (1000, 200_000)},
    "paper": {"latency_ms": (1, 60_000), "data_age_seconds": (1, 300), "markout_seconds": (1, 3600), "holding_hours": (1, 720)},
    "storage": {"max_bytes": (1 << 30, 1 << 41), "max_days": (1, 365)},
    "timing": {"segment_seconds": (300, 3600)},
}
AMOUNT = {
    "universe": {"min_open_interest": ("0", "1000000000"), "min_volume": ("0", "1000000000")},
    "paper": {"shares": ("1", "10000"), "min_edge": ("0.01", "0.50")},
}
RISK_AMOUNTS = ("max_single_order_notional", "max_per_market_gross_exposure", "max_total_gross_exposure", "max_session_drawdown", "max_utc_day_loss")
MAX_ENTRIES, MAX_TOPICS, MAX_WORDS = 8, 32, 12
PROVIDER_WHOLE = {"campaigns_per_day": (0, 100), "turns_per_day": (0, 200), "forecast_valid_minutes": (5, 10_080)}
CHILD_KINDS = ("MODEL_TASK", "SOURCE_NEED")
_KEYS = {
    "record": {"schema_id", "authorization_id", "mode", "owner", "issued", "valid_from", "entries_until", "valid_until", "release", "host_sha256",
               "sources", "universe", "paper", "learning", "provider", "storage", "timing"},
    "sources": {"market", "cards", "topics"},
    "universe": {*WHOLE["universe"], *AMOUNT["universe"], "excluded_words"},
    "paper": {*WHOLE["paper"], *AMOUNT["paper"], "risk_limits", "fee_bound", "exploration", "open_entries"},
    "risk_limits": {"initial_cash", *RISK_AMOUNTS, "minimum_free_cash_reserve", "max_open_orders", "max_position_quantity"},
    "provider": {"route", "statements", "selection_sha256", "quota_root", "allowance_bp", "chat_headroom_bp", "chat", *PROVIDER_WHOLE},
    "need": {"topic", "params", "fields", "authority", "max_age_seconds", "min_origins", "max_requests"},
}


# ------------------------------------------------------------------ closed values


def whole(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def hexed(value: object, size: int = 64) -> bool:
    return type(value) is str and re.fullmatch("[0-9a-f]{%d}" % size, value) is not None


def plain(value: object, most: int) -> bool:
    return type(value) is str and 0 < len(value.strip()) <= most and value.isprintable() and SECRET_RE.search(value) is None


def amount(value: object, low: str, high: str) -> bool:
    """A plain decimal text inside its range; no exponent, sign or special value."""
    return type(value) is str and re.fullmatch(r"\d{1,12}(\.\d{1,12})?", value, re.A) is not None and Decimal(low) <= Decimal(value) <= Decimal(high)


def closed(value: object, keys: set, code: str) -> dict:
    _require(type(value) is dict and set(value) == keys, code)
    return value


def strict(raw: bytes, code: str, most: int = 1 << 24) -> dict:
    """One JSON object without a doubled key, a float or a special number."""
    def pairs(items: list) -> dict:
        _require(len(dict(items)) == len(items), code)
        return dict(items)

    def refuse(_text: str) -> None:
        raise CycleStop(code)
    _require(type(raw) is bytes and 0 < len(raw) <= most, code)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_float=refuse, parse_constant=refuse)
    except (ValueError, RecursionError):
        raise CycleStop(code) from None
    _require(type(value) is dict, code)
    return value


def utc_ns(text: object) -> int:
    return int(SB.moment(text).timestamp()) * NS


# ------------------------------------------------------------------ the standing owner record


def _words(value: object, least: int) -> bool:
    return type(value) is list and least <= len(value) <= MAX_WORDS and len(set(map(str, value))) == len(value) \
        and all(type(w) is str and re.fullmatch(r"[a-z0-9][a-z0-9 .&'-]{0,39}", w, re.A) for w in value)


def topic_need(topic: dict, need_id: str, question: str, market_id: str, rule_sha256: str, cutoff: str) -> dict:
    """The full typed need of one market from the words of the record; the native check decides about its form."""
    return SB.check_need({**topic["need"], "schema_id": SB.NEED_SCHEMA, "need_id": need_id, "question": question[:400], "role": "RESEARCHER",
                          "market_id": market_id, "rule_sha256": rule_sha256, "cutoff": cutoff})


def _check_sources(value: object) -> None:
    code = "SOURCES_INVALID"
    found = closed(value, _KEYS["sources"], code)
    market = closed(found["market"], {"source", "rights_statement"}, code)
    _require(market["source"] in (PUBLIC_SOURCE, FIXTURE_SOURCE) and plain(market["rights_statement"], 1000), code)
    known = {c["source_id"]: c for c in SB.CARDS}
    _require(type(found["cards"]) is list and all(type(c) is str and c in known for c in found["cards"]) and len(set(found["cards"])) == len(found["cards"]), code)
    topics = found["topics"]
    _require(type(topics) is list and 1 <= len(topics) <= MAX_TOPICS, "TOPICS_INVALID")
    for topic in topics:
        closed(topic, {"topic_id", "words", "need"}, "TOPICS_INVALID")
        _require(type(topic["topic_id"]) is str and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", topic["topic_id"], re.A) is not None and _words(topic["words"], 1), "TOPICS_INVALID")
        closed(topic["need"], _KEYS["need"], "TOPICS_INVALID")
        try:
            topic_need(topic, "need-1", "A question", "market-1", "0" * 64, "2026-01-01T00:00:00Z")
        except CycleStop:
            raise CycleStop("TOPICS_INVALID") from None
        _require(any(known[c]["topic"] == topic["need"]["topic"] for c in found["cards"]), "TOPIC_WITHOUT_ADMITTED_SOURCE")
    _require(len({t["topic_id"] for t in topics}) == len(topics), "TOPICS_INVALID")


def _check_numbers(record: dict) -> None:
    for part in ("universe", "paper", "storage", "timing"):
        code = f"{part.upper()}_INVALID"
        found = closed(record[part], _KEYS.get(part) or set(WHOLE[part]), code)
        _require(all(whole(found[k], *span) for k, span in WHOLE[part].items()) and all(amount(found[k], *span) for k, span in AMOUNT.get(part, {}).items()), code)
    universe, paper = record["universe"], record["paper"]
    _require(universe["min_hours_to_end"] < universe["max_hours_to_end"] and _words(universe["excluded_words"], 0)
             and universe["rows_per_segment"] <= 200 * record["timing"]["segment_seconds"], "UNIVERSE_INVALID")
    limits = closed(paper["risk_limits"], _KEYS["risk_limits"], "RISK_LIMITS_INVALID")
    cash = limits["initial_cash"]
    _require(amount(cash, "1", "1000000") and all(amount(limits[k], "0.01", cash) for k in RISK_AMOUNTS) and amount(limits["minimum_free_cash_reserve"], "0", cash)
             and whole(limits["max_open_orders"], 1, 50) and amount(limits["max_position_quantity"], "1", "10000"), "RISK_LIMITS_INVALID")
    fee = closed(paper["fee_bound"], {"fee_rate", "fee_exponent"}, "FEE_BOUND_INVALID")
    _require(amount(fee["fee_rate"], "0.0001", "0.20") and whole(fee["fee_exponent"], 1, 4), "FEE_BOUND_INVALID")
    most = closed(paper["open_entries"], {"theme", "topic", "all"}, "OPEN_ENTRIES_INVALID")
    _require(all(whole(v, 1, MAX_ENTRIES) for v in most.values()) and max(most.values()) == most["all"], "OPEN_ENTRIES_INVALID")
    # Every held market has to be read in every segment, so there must be room for all of them.
    _require(universe["markets_per_segment"] >= most["all"], "MARKETS_FEWER_THAN_OPEN_ENTRIES")


def _check_provider(value: object, fixture: bool) -> None:
    code = "PROVIDER_INVALID"
    _require(type(value) is dict and type(value.get("route")) is str, code)
    if value["route"] == ROUTE_OFF:
        closed(value, {"route"}, code)
        return
    found = closed(value, _KEYS["provider"], code)
    _require(found["route"] in (ROUTE_PLAN, ROUTE_FIXTURE), "PROVIDER_ROUTE_INVALID")
    _require((found["route"] == ROUTE_FIXTURE) == fixture, "FIXTURE_AND_REAL_MIXED")
    said = closed(found["statements"], set(STATEMENTS), "PROVIDER_STATEMENT_MISSING")
    _require(all(v is True for v in said.values()), "PROVIDER_STATEMENT_MISSING")
    share, kept = found["allowance_bp"], found["chat_headroom_bp"]
    chat = closed(found["chat"], {"model", "effort", "turns_per_claim"}, code)
    _require(hexed(found["selection_sha256"]) and plain(found["quota_root"], 200) and found["quota_root"].startswith("/") and ".." not in found["quota_root"].split("/")
             and type(share) is list and len(share) == 2 and all(whole(s, 1, 8500) for s in share)
             and type(kept) is list and len(kept) == 2 and all(whole(k, 0, s) for k, s in zip(kept, share))
             and all(whole(found[k], *span) for k, span in PROVIDER_WHOLE.items()) and plain(chat["model"], 64) and plain(chat["effort"], 16)
             and whole(chat["turns_per_claim"], 1, 10), code)


def check_record(raw: bytes, exploration_ok: Callable[[object], bool]) -> dict:
    """The closed schema of the record. ``exploration_ok`` is the native check of the paper runner; its limits are not copied here."""
    record = closed(strict(raw, "RECORD_INVALID", MAX_RECORD_BYTES), _KEYS["record"], "RECORD_FIELDS_INVALID")
    _require(record["schema_id"] == RECORD_SCHEMA, "RECORD_INVALID")
    _require(record["mode"] == MODE, "MODE_NOT_PAPER_ONLY")
    owner = closed(record["owner"], {"name", "owner_id"}, "OWNER_INVALID")
    _require(plain(owner["name"], 128) and type(owner["owner_id"]) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", owner["owner_id"], re.A) is not None, "OWNER_INVALID")
    _require(type(record["authorization_id"]) is str and re.fullmatch(r"[a-z0-9][a-z0-9-]{7,63}", record["authorization_id"], re.A) is not None
             and hexed(record["release"], 40) and hexed(record["host_sha256"]), "RECORD_INVALID")
    try:
        issued, begin, entries, end = (utc_ns(record[k]) for k in ("issued", "valid_from", "entries_until", "valid_until"))
    except CycleStop:
        raise CycleStop("RECORD_TIMES_INVALID") from None
    _require(0 < issued <= begin < entries <= end <= issued + MAX_VALID_NS, "RECORD_TIMES_INVALID")
    _check_sources(record["sources"])
    _check_numbers(record)
    _require(exploration_ok(record["paper"]["exploration"]) is True, "EXPLORATION_INVALID")
    RA.check_profile(record["learning"])
    _check_provider(record["provider"], record["sources"]["market"]["source"] == FIXTURE_SOURCE)
    return record


def is_fixture(record: dict) -> bool:
    return record["sources"]["market"]["source"] == FIXTURE_SOURCE


def binding_refusal(record: dict, release: str, host_sha256: str) -> str | None:
    """Only the release and the host that the owner named."""
    return "RECORD_FOREIGN_RELEASE" if record["release"] != release else "RECORD_FOREIGN_HOST" if record["host_sha256"] != host_sha256 else None


def standing(record: dict, record_sha256: str, revoked: set, stopped: bool, now_ns: int) -> tuple[str, bool]:
    """(what the record allows now, whether this end is final). REVOKED goes before everything, an end before STOP."""
    if record_sha256 in revoked:
        return "REVOKED", True
    if now_ns >= utc_ns(record["valid_until"]):
        return "EXPIRED", True
    if stopped:
        return "STOPPED", False
    if now_ns < utc_ns(record["valid_from"]):
        return "NOT_YET_VALID", False
    return ("ACTIVE" if now_ns < utc_ns(record["entries_until"]) else "EXITS_ONLY"), False


def model_bounds(record: dict, record_sha256: str) -> dict:
    """What the one usage ledger needs to know of the record."""
    p = record["provider"]
    return {"standing_sha256": record_sha256, "issued_ns": utc_ns(record["issued"]), "valid_until_ns": utc_ns(record["valid_until"]),
            **{k: p[k] for k in ("allowance_bp", "chat_headroom_bp", "campaigns_per_day", "turns_per_day")}}


def template(release: str, host_sha256: str, exploration: dict, policy_sha256: str) -> dict:
    """A record without the owner's values. It is refused as it is, so it grants nothing."""
    topic = {"topic_id": "", "words": [], "need": {"topic": "", "params": {}, "fields": [], "authority": None, "max_age_seconds": 86_400, "min_origins": 1, "max_requests": 2}}
    return {
        "schema_id": RECORD_SCHEMA, "authorization_id": "", "mode": MODE, "owner": {"name": "", "owner_id": ""}, "issued": "", "valid_from": "",
        "entries_until": "", "valid_until": "", "release": release, "host_sha256": host_sha256,
        "sources": {"market": {"source": PUBLIC_SOURCE, "rights_statement": ""}, "cards": [], "topics": [topic]},
        "universe": {"pages_per_scan": 5, "markets_per_segment": 16, "min_hours_to_end": 2, "max_hours_to_end": 720, "min_open_interest": "0", "min_volume": "0",
                     "excluded_words": [], "rows_per_segment": 120_000},
        "paper": {"shares": "", "min_edge": "", "latency_ms": 1000, "data_age_seconds": 60, "markout_seconds": 60, "holding_hours": 72,
                  "risk_limits": {"initial_cash": "", **dict.fromkeys(RISK_AMOUNTS, ""), "minimum_free_cash_reserve": "", "max_open_orders": 8, "max_position_quantity": ""},
                  "fee_bound": {"fee_rate": "", "fee_exponent": 1}, "exploration": exploration, "open_entries": {"theme": 1, "topic": 2, "all": 8}},
        "learning": {"schema_id": RA.PROFILE_SCHEMA_V2, "targets": [RA.IDEAS], "max_jobs": RA.MAX_JOBS, "policy_sha256": policy_sha256, "admitted_lessons": []},
        "provider": {"route": ROUTE_OFF}, "storage": {"max_bytes": 20 << 30, "max_days": 30}, "timing": {"segment_seconds": 900}}


# ------------------------------------------------------------------ derived receipts


def child(record: dict, record_sha256: str, kind: str, ordinal: int, body: dict, now_ns: int, seconds: int = 900) -> dict:
    """One piece of work under the record. It names its source and never says that the owner saw it."""
    return check_child({"schema_id": RECEIPT_SCHEMA, "source": DERIVED, "standing_sha256": record_sha256, "kind": kind, "ordinal": ordinal, "made_at_ns": now_ns,
                        "not_after_ns": min(now_ns + seconds * NS, utc_ns(record["valid_until"])), "body": body}, record, record_sha256, kind, set(), now_ns)


def check_child(receipt: object, record: dict, record_sha256: str, kind: str, used: set, now_ns: int) -> dict:
    """The consumer's own check: this record, this kind, inside the time of both, and an ordinal that was not used before."""
    code = "DERIVED_RECEIPT_INVALID"
    found = closed(receipt, {"schema_id", "source", "standing_sha256", "kind", "ordinal", "made_at_ns", "not_after_ns", "body"}, code)
    _require(found["schema_id"] == RECEIPT_SCHEMA and found["source"] == DERIVED and kind in CHILD_KINDS and found["kind"] == kind and whole(found["ordinal"], 1, 1 << 40)
             and type(found["body"]) is dict and whole(found["made_at_ns"], 1, 1 << 63) and whole(found["not_after_ns"], 1, 1 << 63), code)
    _require(found["standing_sha256"] == record_sha256, "DERIVED_FROM_ANOTHER_RECORD")
    _require(found["made_at_ns"] < found["not_after_ns"] <= min(found["made_at_ns"] + RECEIPT_NS, utc_ns(record["valid_until"])), "DERIVED_RECEIPT_TOO_WIDE")
    _require(found["made_at_ns"] >= utc_ns(record["valid_from"]), "DERIVED_RECEIPT_TOO_WIDE")
    _require(found["ordinal"] not in used, "DERIVED_ORDINAL_USED")
    _require(found["made_at_ns"] <= now_ns < found["not_after_ns"], "DERIVED_RECEIPT_EXPIRED")
    return found
