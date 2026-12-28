"""Pure rules of the autonomous paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01).

No file, clock, process or network access: every function takes bytes, mappings and integers and returns values or raises
``CycleStop`` with a closed code. The reading, writing and starting is ``tools/deployment/run_autonomous_paper.py``.

What lives here: the one standing owner record and what it allows now, the derived receipts of its children, the choice of
markets with a reason for each, the fee check, exact resolutions, the seal chain, the rows of one paper cycle, the view that the
native learning rules read, and the closed status. Everything is research paper: nothing here can place, approve or promote.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation
import json
import re

from src.data_layer.analytical_research import research_adaptation as RA
from src.data_layer.analytical_research import source_broker as SB
from src.data_layer.analytical_research import v2_prospective_campaign as VC
from src.data_layer.analytical_research.oracle3 import fees as FEES
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, sha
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
            need = topic_need(topic, "need-1", "A question", "market-1", "0" * 64, "2026-01-01T00:00:00Z")
        except CycleStop:
            raise CycleStop("TOPICS_INVALID") from None
        # The broker asks the first cards of its own order, so each of those has to be one that the owner admitted.
        asked = [c["source_id"] for c in SB.select(need, {})[:need["max_requests"]]]
        _require(bool(asked) and set(asked) <= set(found["cards"]), "TOPIC_WITHOUT_ADMITTED_SOURCE")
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


# ------------------------------------------------------------------ the public catalogue

SELECTION_SCHEMA, SEAL_SCHEMA, REQUEST_SCHEMA = "s10-autonomous-paper-selection-v1", "s10-autonomous-paper-seal-v1", "s10-autonomous-paper-request-v1"
CHOSEN = HELD, SIGNAL, WAITING, IN_TURN = ("HELD_POSITION", "VALID_SIGNAL", "WAITS_FOR_A_FORECAST", "IN_TURN")
SEAL_REASONS = ("SEGMENT_TIME", "ROWS_REACHED", "STREAM_LOST", "NO_MARKET", "INTERRUPTED", "STOPPED", "EXPIRED", "REVOKED", "RECORD_CHANGED", "RECORD_DOUBTFUL")
TICKS = ("0.1", "0.01", "0.005", "0.0025", "0.001", "0.0001")
MARKET_ID, CONDITION_ID, TOKEN_ID = r"[1-9]\d{0,31}", r"0x[0-9a-f]{64}", r"[1-9]\d{0,95}"
MAX_WANTED = 200


def text_of(value: object, form: str) -> bool:
    return type(value) is str and re.fullmatch(form, value, re.A) is not None


def catalogue_rows(raw: bytes) -> list:
    """The rows of one catalogue page or one market page. Numbers stay as they are written; a page that is no JSON has no row."""
    try:
        value = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    except (ValueError, RecursionError):
        return []
    return value if type(value) is list else [value]


def _array(value: object) -> list | None:
    """The catalogue sends some arrays as JSON text."""
    if type(value) is str:
        try:
            value = json.loads(value, parse_float=Decimal)
        except (ValueError, RecursionError):
            return None
    return value if type(value) is list else None


def _number(value: object) -> Decimal | None:
    try:
        found = Decimal(value) if type(value) in (str, int, Decimal) else None
    except InvalidOperation:
        return None
    return found if found is not None and found.is_finite() else None


def _names(row: object) -> dict | None:
    """The market, its condition and its two assets, in the order of the source."""
    if type(row) is not dict:
        return None
    tokens = _array(row.get("clobTokenIds"))
    market = str(row["id"]) if type(row.get("id")) in (str, int) else None
    if not text_of(market, MARKET_ID) or not text_of(row.get("conditionId"), CONDITION_ID) or tokens is None or len(tokens) != 2 \
            or not all(text_of(t, TOKEN_ID) for t in tokens) or tokens[0] == tokens[1]:
        return None
    return {"market_id": market, "condition_id": row["conditionId"], "token_ids": tokens}


def fee_refusal(row: dict, tick: str, paper: dict) -> tuple[str | None, str | None]:
    """(reason, stated rate). The native schedule of the row against the owner's bound at every price step. A row without a fee
    statement has no known fee: the default of the native reader is an estimate and is not used."""
    schedule = row.get("feeSchedule")
    if type(row.get("feesEnabled")) is not bool or row["feesEnabled"] and type(schedule) is not dict:
        return "FEE_UNKNOWN", None
    stated = [{"feesEnabled": False}] if not row["feesEnabled"] else []
    if schedule is not None:
        stated.append({"feeSchedule": schedule})
    try:
        found = [FEES.PolymarketSchedule.from_gamma_market(s) for s in stated]
    except (FEES.UnsupportedFeeSchedule, ArithmeticError, TypeError, ValueError):
        return "FEE_UNKNOWN", None
    worst = max(found, key=lambda s: s.rate)
    step, shares, bound = Decimal(tick), Decimal(paper["shares"]), Decimal(paper["fee_bound"]["fee_rate"])
    for n in range(1, int(1 / step)):
        price = step * n
        if worst.fee(price, shares) > bound * price * shares:
            return "FEE_ABOVE_BOUND", str(worst.rate)
    return None, str(worst.rate)


def topic_of(question: str, topics: list[dict]) -> list[str]:
    """The topic rules of the record whose words all stand in the question."""
    said = question.lower()
    return [t["topic_id"] for t in topics if all(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", said) for w in t["words"])]


def market_facts(row: object, record: dict, page: dict) -> tuple[dict | None, str | None]:
    """(the facts of one catalogue row, why it cannot be chosen). The facts of a held market are kept when it can no longer be
    chosen for an entry; without its names there are none."""
    names = _names(row)
    if names is None:
        return None, "NAMES_MISSING"
    question, rule, events, universe = row.get("question"), row.get("description"), row.get("events"), record["universe"]
    end = row.get("endDate")
    try:
        end_ns = utc_ns(re.sub(r"\.\d+Z$", "Z", end)) if type(end) is str else None
    except CycleStop:
        end_ns = None
    tick = next((t for t in TICKS if _number(row.get("orderPriceMinTickSize")) == Decimal(t)), None)
    event = str(events[0].get("id")) if type(events) is list and len(events) == 1 and type(events[0]) is dict else None
    readable = type(question) is str and type(rule) is str and bool(question.strip()) and bool(rule.strip())
    fee = fee_refusal(row, tick, record["paper"]) if tick else ("FEE_UNKNOWN", None)
    topics = topic_of(question, record["sources"]["topics"]) if readable else []
    facts = {**names, "question": question if readable else None, "rule": rule if readable else None, "rule_sha256": sha(rule.encode("utf-8")) if readable else None,
             "event_id": event if text_of(event, MARKET_ID) else None, "topic": topics[0] if len(topics) == 1 else None, "end_ns": end_ns, "tick": tick,
             "fee_rate": fee[1] if fee[0] is None else None, "category": row["category"] if plain(row.get("category"), 80) else "uncategorized", **page}
    hours = None if end_ns is None else (end_ns - page["read_at_ns"]) / (3600 * NS)
    checks = (
        (row.get("active") is not True or row.get("closed") is not False or row.get("archived") is True, "NOT_OPEN"),
        (row.get("acceptingOrders") is not True or row.get("enableOrderBook") is False, "NOT_TAKING_ORDERS"),
        (not readable, "QUESTION_OR_RULE_MISSING"),
        (readable and (VC.p2_ineligible(_array(row.get("outcomes")) or [], question, rule) or False), None),
        (facts["event_id"] is None, "EVENT_MISSING"),
        (end_ns is None, "END_MISSING"),
        (hours is not None and not universe["min_hours_to_end"] <= hours <= universe["max_hours_to_end"], "END_OUTSIDE_THE_HOURS"),
        (_too_low(row.get("openInterest"), universe["min_open_interest"]), "OPEN_INTEREST_LOW_OR_UNKNOWN"),
        (_too_low(row.get("volumeNum", row.get("volume")), universe["min_volume"]), "VOLUME_LOW_OR_UNKNOWN"),
        (readable and any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", question.lower()) for w in universe["excluded_words"]), "EXCLUDED_WORD"),
        (not topics, "NO_TOPIC_RULE"), (len(topics) > 1, "MORE_THAN_ONE_TOPIC_RULE"),
        (tick is None, "PRICE_STEP_UNKNOWN"), (fee[0] is not None, fee[0]))
    return facts, next((code or found for found, code in checks if found), None)


def _too_low(value: object, least: str) -> bool:
    found = _number(value)
    return Decimal(least) > 0 and (found is None or found < Decimal(least))


def in_turn(market_id: str, number: int) -> tuple[int, str]:
    """A fixed order by digest that turns with the number of the segment, so that no market is always first."""
    return (int(sha(market_id.encode())[:8], 16) + number * 0x9E3779B1) % (1 << 32), market_id


def select_markets(read: list[tuple[dict | None, str | None]], request: dict, number: int, places: int) -> tuple[list[dict], dict]:
    """(markets of this segment, count of every reason). ``read``: facts and refusal of each row in the order of reading."""
    held = {m["market_id"]: m for m in request["held"]}
    signals, waiting = ({m: i for i, m in enumerate(request[k])} for k in ("signals", "waiting"))
    counts, best, able = {}, {}, {}
    for facts, refused in read:
        key = None if facts is None else facts["market_id"]
        if key in best and (key not in held or refused is not None or key in able):
            counts["ALREADY_READ"] = counts.get("ALREADY_READ", 0) + 1
            continue
        if facts is not None:
            best[key] = facts
        if refused is None:
            able[key] = facts
        elif key not in held:
            counts[refused] = counts.get(refused, 0) + 1
    chosen = []
    for key, names in held.items():
        facts = best.get(key)
        same = facts is not None and (facts["condition_id"], facts["token_ids"]) == (names["condition_id"], names["token_ids"])
        chosen.append({**names, "why": HELD, "facts": facts if same else None})
    others = sorted((k for k in able if k not in held),
                    key=lambda k: (0, signals[k], "") if k in signals else (1, waiting[k], "") if k in waiting else (2, *in_turn(k, number)))
    for key in others:
        why = SIGNAL if key in signals else WAITING if key in waiting else IN_TURN
        if len(chosen) < places:
            chosen.append({**{k: able[key][k] for k in ("market_id", "condition_id", "token_ids")}, "why": why, "facts": able[key]})
        else:
            counts["NO_PLACE_IN_THIS_SEGMENT"] = counts.get("NO_PLACE_IN_THIS_SEGMENT", 0) + 1
    for row in chosen:
        counts[row["why"]] = counts.get(row["why"], 0) + 1
    return chosen, counts


EMPTY_REQUEST = {"held": [], "signals": [], "waiting": [], "watch": [], "needs": [], "removable": []}


def check_request(raw: bytes) -> dict:
    """What the step service may ask of the collector: names of markets, typed source needs and numbers of old segments."""
    code = "REQUEST_INVALID"
    value = closed(strict(raw, code), {"schema_id", "standing_sha256", *EMPTY_REQUEST}, code)
    named = lambda rows: type(rows) is list and len(rows) <= MAX_WANTED and all(  # noqa: E731
        type(r) is dict and set(r) == {"market_id", "condition_id", "token_ids"} and text_of(r["market_id"], MARKET_ID) and text_of(r["condition_id"], CONDITION_ID)
        and type(r["token_ids"]) is list and len(r["token_ids"]) == 2 and all(text_of(t, TOKEN_ID) for t in r["token_ids"]) for r in rows)
    _require(value["schema_id"] == REQUEST_SCHEMA and hexed(value["standing_sha256"]) and named(value["held"]) and named(value["watch"]) and len(value["held"]) <= MAX_ENTRIES
             and all(type(value[k]) is list and len(value[k]) <= MAX_WANTED and all(text_of(m, MARKET_ID) for m in value[k]) for k in ("signals", "waiting"))
             and type(value["needs"]) is list and len(value["needs"]) <= MAX_WANTED and all(type(n) is dict for n in value["needs"])
             and type(value["removable"]) is list and all(whole(n, 1, 1 << 40) for n in value["removable"]), code)
    return value


def resolution(row: object, names: dict) -> str | None:
    """The winning asset when this row proves an exact end of this market, else None. Anything short of it stays open."""
    if type(row) is not dict or _names(row) is None or _names(row)["market_id"] != names["market_id"] or row["conditionId"] != names["condition_id"] \
            or sorted(_names(row)["token_ids"]) != sorted(names["token_ids"]):
        return None
    prices = [_number(p) for p in _array(row.get("outcomePrices")) or []]
    if row.get("closed") is not True or row.get("umaResolutionStatus") != "resolved" or len(prices) != 2 or None in prices or sorted(prices) != [0, 1]:
        return None
    return _names(row)["token_ids"][prices.index(Decimal(1))]


# ------------------------------------------------------------------ sealed segments


def seal(number: int, opened_ns: int, ended_ns: int, reason: str, rows: int, size: int, store_sha256: str | None, selection_sha256: str | None, before: str | None) -> dict:
    return check_seal({"schema_id": SEAL_SCHEMA, "number": number, "opened_ns": opened_ns, "ended_ns": ended_ns, "reason": reason, "rows": rows, "bytes": size,
                       "store_sha256": store_sha256, "selection_sha256": selection_sha256, "before": before}, number, before)


def check_seal(value: object, number: int, before: str | None) -> dict:
    """One link of the chain; ``before`` is the digest of the seal before it, None for the first."""
    code = "SEAL_INVALID"
    found = closed(value, {"schema_id", "number", "opened_ns", "ended_ns", "reason", "rows", "bytes", "store_sha256", "selection_sha256", "before"}, code)
    _require(found["schema_id"] == SEAL_SCHEMA and type(found["number"]) is int and found["number"] == number and whole(found["opened_ns"], 1, 1 << 63)
             and whole(found["ended_ns"], found["opened_ns"], 1 << 63) and found["reason"] in SEAL_REASONS and whole(found["rows"], 0, 1 << 40) and whole(found["bytes"], 0, 1 << 50)
             and all(found[k] is None or hexed(found[k]) for k in ("store_sha256", "selection_sha256")), code)
    _require(found["before"] == before, "SEAL_CHAIN_BROKEN")
    return found


def wait_after(failures: int) -> int:
    """Seconds to the next segment: at once after a good one, then 1, 2, 4 up to 15 minutes."""
    return 0 if failures == 0 else min(60 << min(failures - 1, 4), 900)
