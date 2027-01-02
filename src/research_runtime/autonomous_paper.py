"""Pure rules of the autonomous paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01).

No file, clock, process or network access: every function takes bytes, mappings and integers and returns values or raises
``CycleStop`` with a closed code. The reading, writing and starting is ``tools/deployment/run_autonomous_paper.py``.

What lives here: the one standing owner record and what it allows now, the derived receipts of its children, the choice of
markets with a reason for each, the fee check, exact resolutions, the seal chain, the rows of one paper cycle, the view that the
native learning rules read, and the closed status. Everything is research paper: nothing here can place, approve or promote.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import re

from src.data_layer.analytical_research import research_adaptation as RA
from src.data_layer.analytical_research import source_broker as SB
from src.data_layer.analytical_research import specialist_delegation as SD
from src.data_layer.analytical_research import v2_prospective_campaign as VC
from src.data_layer.analytical_research.oracle3_upstream_bridge import load_upstream
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha
from src.data_layer.analytical_research.source_grounding import SECRET_RE
from src.research_runtime import paper_policy as PP

FEES = load_upstream()[0]  # the pinned upstream file: checked by its digest, and no bytecode is written beside it
RECORD_SCHEMA, RECORD_SCHEMA_V2, RECEIPT_SCHEMA = "s10-paper-standing-authorization-v1", "s10-paper-standing-authorization-v2", "s10-autonomous-paper-receipt-v1"
RECORD_SCHEMA_V3 = "s10-paper-standing-authorization-v3"  # version 2 with more places and topics, each topic with its stage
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
    "storage": {"max_bytes": (4 << 30, 1 << 41), "max_days": (1, 365)},
    "timing": {"segment_seconds": (300, 3600)},
}
AMOUNT = {
    "universe": {"min_open_interest": ("0", "1000000000"), "min_volume": ("0", "1000000000")},
    "paper": {"shares": ("1", "10000"), "min_edge": ("0.01", "0.50")},
}
RISK_AMOUNTS = ("max_single_order_notional", "max_per_market_gross_exposure", "max_total_gross_exposure", "max_session_drawdown", "max_utc_day_loss")
MAX_ENTRIES, MAX_TOPICS, MAX_WORDS, POLICY_WINDOW = PP.MAX_ENTRIES, 64, 12, 100
STAGES = PAPER, RESEARCH_FIRST = ("PAPER", "RESEARCH_FIRST")  # a market of the second stage is researched and judged, and gets an entry only after its family has proven itself
OLD_TOPICS, OLD_TAGS = 32, 8  # what a record of version 1 or 2 may name
MAX_TAGS, TAG_ID = 32, r"[1-9][0-9]{0,11}"  # the numbers under which the source files its markets; none means its whole list
PROVIDER_WHOLE = {"campaigns_per_day": (0, 100), "turns_per_day": (0, 200), "forecast_valid_minutes": (5, 10_080)}
CHILD_KINDS = ("MODEL_TASK", "SOURCE_NEED")
_KEYS = {
    "record": {"schema_id", "authorization_id", "mode", "owner", "issued", "valid_from", "entries_until", "valid_until", "release", "host_sha256",
               "sources", "universe", "paper", "learning", "provider", "storage", "timing"},
    "sources": {"market", "cards", "topics"},
    "universe": {*WHOLE["universe"], *AMOUNT["universe"], "excluded_words", "tag_ids"},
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


def strict(raw: bytes, code: str, most: int = 1 << 24, floats: bool = False) -> dict:
    """One JSON object without a doubled key or a special number, and without a float where none is expected."""
    def pairs(items: list) -> dict:
        _require(len(dict(items)) == len(items), code)
        return dict(items)

    def refuse(_text: str) -> None:
        raise CycleStop(code)
    _require(type(raw) is bytes and 0 < len(raw) <= most, code)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_float=float if floats else refuse, parse_constant=refuse)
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


def _check_sources(value: object, third: bool) -> None:
    code = "SOURCES_INVALID"
    found = closed(value, _KEYS["sources"], code)
    market = closed(found["market"], {"source", "rights_statement"}, code)
    _require(market["source"] in (PUBLIC_SOURCE, FIXTURE_SOURCE) and plain(market["rights_statement"], 1000), code)
    known = {c["source_id"]: c for c in SB.CARDS}
    _require(type(found["cards"]) is list and all(type(c) is str and c in known for c in found["cards"]) and len(set(found["cards"])) == len(found["cards"]), code)
    topics = found["topics"]
    _require(type(topics) is list and 1 <= len(topics) <= (MAX_TOPICS if third else OLD_TOPICS), "TOPICS_INVALID")
    for topic in topics:
        closed(topic, {"topic_id", "words", "need", *(("stage",) if third else ())}, "TOPICS_INVALID")
        _require(not third or topic["stage"] in STAGES, "TOPICS_INVALID")
        _require(type(topic["topic_id"]) is str and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", topic["topic_id"], re.A) is not None and _words(topic["words"], 1), "TOPICS_INVALID")
        closed(topic["need"], _KEYS["need"], "TOPICS_INVALID")
        try:
            need = topic_need(topic, "need-1", "A question", "market-1", "0" * 64, "2026-01-01T00:00:00Z")
        except CycleStop:
            raise CycleStop("TOPICS_INVALID") from None
        _require(not set(need["fields"]) & set(SB.LEADS), "TOPIC_ASKS_FOR_A_LEAD_ONLY")  # a lead is never delivered, so no market of this topic could ever be forecast
        # The broker asks the first cards of its own order, so each of those has to be one that the owner admitted.
        asked = [c["source_id"] for c in SB.select(need, {})[:need["max_requests"]]]
        _require(bool(asked) and set(asked) <= set(found["cards"]), "TOPIC_WITHOUT_ADMITTED_SOURCE")
    _require(len({t["topic_id"] for t in topics}) == len(topics), "TOPICS_INVALID")


def _check_numbers(record: dict) -> None:
    for part in ("universe", "paper", "storage", "timing"):
        code = f"{part.upper()}_INVALID"
        found = closed(record[part], _KEYS.get(part) or set(WHOLE[part]), code)
        _require(all(whole(found[k], *span) for k, span in WHOLE[part].items()) and all(amount(found[k], *span) for k, span in AMOUNT.get(part, {}).items()), code)
    universe, paper, third = record["universe"], record["paper"], is_third(record)
    _require(universe["min_hours_to_end"] < universe["max_hours_to_end"] and _words(universe["excluded_words"], 0)
             and type(tags := universe["tag_ids"]) is list and len(tags) <= (MAX_TAGS if third else OLD_TAGS) and all(text_of(t, TAG_ID) for t in tags) and len(set(tags)) == len(tags)
             and universe["rows_per_segment"] <= 200 * record["timing"]["segment_seconds"], "UNIVERSE_INVALID")
    limits = closed(paper["risk_limits"], _KEYS["risk_limits"], "RISK_LIMITS_INVALID")
    cash = limits["initial_cash"]
    _require(amount(cash, "1", "1000000") and all(amount(limits[k], "0.01", cash) for k in RISK_AMOUNTS) and amount(limits["minimum_free_cash_reserve"], "0", cash)
             and whole(limits["max_open_orders"], 1, 50) and amount(limits["max_position_quantity"], "1", "10000"), "RISK_LIMITS_INVALID")
    fee = closed(paper["fee_bound"], {"fee_rate", "fee_exponent"}, "FEE_BOUND_INVALID")
    _require(amount(fee["fee_rate"], "0.0001", "0.20") and whole(fee["fee_exponent"], 1, 4), "FEE_BOUND_INVALID")
    most = closed(paper["open_entries"], {"theme", "topic", "all"}, "OPEN_ENTRIES_INVALID")
    _require(all(whole(v, 1, MAX_ENTRIES if third else PP.OLD_ENTRIES) for v in most.values()) and max(most.values()) == most["all"], "OPEN_ENTRIES_INVALID")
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
    record = strict(raw, "RECORD_INVALID", MAX_RECORD_BYTES)
    closed(record, _KEYS["record"] | ({"policy"} if has_policy(record) else set()), "RECORD_FIELDS_INVALID")
    _require(record["schema_id"] in (RECORD_SCHEMA, RECORD_SCHEMA_V2, RECORD_SCHEMA_V3), "RECORD_INVALID")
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
    _check_sources(record["sources"], is_third(record))
    _check_numbers(record)
    _require(exploration_ok(record["paper"]["exploration"]) is True, "EXPLORATION_INVALID")
    if has_policy(record):
        knobs, paper = PP.check_policy(record["policy"])["knobs"], record["paper"]
        _require(is_third(record) or record["policy"]["schema_id"] == PP.POLICY_SCHEMA, "POLICY_INVALID")
        twice = (("min_edge", paper["min_edge"]), ("holding_hours", paper["holding_hours"]), ("exploration_min_edge", paper["exploration"]["min_edge"]), ("exploration_percent", paper["exploration"]["target_percent"]))
        _require(all(Decimal(knobs[k]) == Decimal(v) for k, v in twice) and paper["exploration"]["window"] == POLICY_WINDOW, "POLICY_NOT_AS_IN_THE_PAPER_PART")
    RA.check_profile(record["learning"])
    _check_provider(record["provider"], record["sources"]["market"]["source"] == FIXTURE_SOURCE)
    return record


def has_policy(record: dict) -> bool:
    """A record of version 2 or 3 signs the paper policy; under one of version 1 every cycle stays as it was."""
    return record.get("schema_id") in (RECORD_SCHEMA_V2, RECORD_SCHEMA_V3)


def is_third(record: dict) -> bool:
    """Everything that version 3 adds asks this. Under an earlier record every row stays as it was."""
    return record.get("schema_id") == RECORD_SCHEMA_V3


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


_US = {"us-cpi-year": (["2026 cpi yoy"], "us_cpi_yoy", "bls-cpi-year"), "us-core-cpi-year": (["core cpi yoy"], "us_core_cpi_yoy", "bls-core-cpi-year"), "us-cpi-month": (["2026 cpi mom"], "us_cpi_mom", "bls-cpi-month"),
       "us-unemployment": (["2026 unemployment rate"], "us_unemployment", "bls-unemployment"), "us-jobs": (["the us", "jobs in"], "us_payroll_change", "bls-payrolls"),
       "us-job-openings": (["jolts job openings"], "us_job_openings", "bls-job-openings")}
_CITIES = {"KATL": "atlanta", "KAUS": "austin", "KDAL": "dallas", "KHOU": "houston", "KLAX": "los angeles", "KLGA": "new york city", "KMIA": "miami", "KORD": "chicago", "KSEA": "seattle", "KSFO": "san francisco"}
STARTER_CARDS = ("fed-press-feed", "fed-calendar-page", "fed-target-range-page", "ecb-press-feed", "ecb-decisions-page", "ecb-key-rates-page", "boc-overnight-rate", "metar-day", "nws-forecast",
                 *(card for _words, _field, card in _US.values()), "eurostat-hicp", "ons-cpi", "ons-unemployment", "usgs-quakes")


def starter_topics() -> list[dict]:
    """Topics over every family of sources that this release can read, as a start for the owner. Only the two whose sources have run begin on paper."""
    def topic(name: str, words: list[str], family: str, fields: list[str], authority: str, age: int = 86_400, stage: str = RESEARCH_FIRST, **params: str) -> dict:
        return {"topic_id": name, "words": words, "stage": stage, "need": {"topic": family, "params": params, "fields": fields, "authority": authority, "max_age_seconds": age, "min_origins": 2, "max_requests": 3}}
    return [topic("fed-policy", ["fed"], "MONETARY_POLICY", ["monetary_statement_date", "fed_target_range"], "federalreserve.gov", stage=PAPER),
            topic("ecb-policy", ["ecb"], "MONETARY_POLICY", ["ecb_decision_date", "ecb_key_rates"], "ecb.europa.eu", stage=PAPER, year="2026"),
            topic("boc-policy", ["bank of canada"], "MONETARY_POLICY", ["boc_overnight_rate"], "bankofcanada.ca", 7 * 86_400),
            *(topic(name, words, "US_STATISTICS", [field], "bls.gov") for name, (words, field, _card) in _US.items()),
            topic("euro-inflation", ["eurozone", "annual inflation"], "EUROPE_STATISTICS", ["euro_hicp_yoy"], "ec.europa.eu"),
            topic("uk-inflation", ["uk", "inflation"], "EUROPE_STATISTICS", ["uk_cpi_yoy"], "ons.gov.uk"),
            topic("uk-unemployment", ["u.k", "unemployment rate"], "EUROPE_STATISTICS", ["uk_unemployment"], "ons.gov.uk"),
            topic("earthquakes-worldwide", ["worldwide"], "EARTHQUAKES", ["quakes_m55", "quakes_m65"], "usgs.gov"),
            *(topic(f"high-{city.replace(' ', '-')}", ["highest temperature", city], "WEATHER", ["metar_high_f", "nws_forecast_highs_f"], "weather.gov", 7200, airport=code) for code, city in _CITIES.items())]


def template(release: str, host_sha256: str, exploration: dict, policy_sha256: str) -> dict:
    """A record without the owner's values. It is refused as it is, so it grants nothing."""
    knobs = {name: row[0] for name, row in PP.KNOBS.items()}
    return {
        "schema_id": RECORD_SCHEMA_V3, "authorization_id": "", "mode": MODE, "owner": {"name": "", "owner_id": ""}, "issued": "", "valid_from": "",
        "entries_until": "", "valid_until": "", "release": release, "host_sha256": host_sha256,
        "sources": {"market": {"source": PUBLIC_SOURCE, "rights_statement": ""}, "cards": list(STARTER_CARDS), "topics": starter_topics()},
        "universe": {"pages_per_scan": 5, "markets_per_segment": 32, "min_hours_to_end": 2, "max_hours_to_end": 720, "min_open_interest": "0", "min_volume": "0",
                     "excluded_words": [], "tag_ids": [], "rows_per_segment": 180_000},
        "paper": {"shares": "", "min_edge": knobs["min_edge"], "latency_ms": 1000, "data_age_seconds": 60, "markout_seconds": 60, "holding_hours": int(knobs["holding_hours"]),
                  "risk_limits": {"initial_cash": "", **dict.fromkeys(RISK_AMOUNTS, ""), "minimum_free_cash_reserve": "", "max_open_orders": MAX_ENTRIES, "max_position_quantity": ""},
                  "fee_bound": {"fee_rate": "", "fee_exponent": 1}, "exploration": exploration, "open_entries": {"theme": 1, "topic": 2, "all": MAX_ENTRIES}},
        "learning": {"schema_id": RA.PROFILE_SCHEMA_V2, "targets": [RA.IDEAS], "max_jobs": RA.MAX_JOBS, "policy_sha256": policy_sha256, "admitted_lessons": []},
        "provider": {"route": ROUTE_OFF}, "storage": {"max_bytes": 20 << 30, "max_days": 30}, "timing": {"segment_seconds": 900},
        "policy": {"schema_id": PP.POLICY_SCHEMA, "bootstrap": {**{k: most for k, (_, most) in PP._BOOT_WHOLE.items()}, "min_events": PP._BOOT_WHOLE["min_events"][0], **PP._BOOT_PERCENT},
                   "knobs": knobs, "adaptation": PP.BOUNDED, "size_multiplier_signed": False}}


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


CURSOR = r"[A-Za-z0-9_=+/.-]{1,2048}"


def catalogue_rows(raw: bytes) -> list:
    """The rows of one catalogue page or one market page. Numbers stay as they are written; a page that is no JSON has no row."""
    try:
        value = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    except (ValueError, ArithmeticError, RecursionError):
        return []
    if type(value) is dict and type(value.get("markets")) is list and "id" not in value:
        return value["markets"]
    return value if type(value) is list else [value]


def next_cursor(raw: bytes) -> str | None:
    """Where the source says that the list goes on; None on its last page."""
    page = json.loads(raw.decode("utf-8"))
    _require(type(page) is dict and type(page.get("markets")) is list, "PAGE_INVALID")
    value = page.get("next_cursor")
    _require(value is None or value == "" or text_of(value, CURSOR), "CURSOR_INVALID")
    return value or None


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
    topics, third = topic_of(question, record["sources"]["topics"]) if readable else [], is_third(record)
    facts = {**names, "question": question if readable else None, "rule": rule if readable else None, "rule_sha256": sha(rule.encode("utf-8")) if readable else None,
             "event_id": event if text_of(event, MARKET_ID) else None, "topic": topics[0] if len(topics) == 1 else None, "end_ns": end_ns, "tick": tick,
             "fee_rate": fee[1], "least_notional": least_order(row.get("orderMinSize")), "category": category_of(row) if third else row["category"] if plain(row.get("category"), 80) else "uncategorized", **page}
    hours = None if end_ns is None else (end_ns - page["read_at_ns"]) / (3600 * NS)
    if third:
        facts.update(family=family_of(record).get(facts["topic"]), quality=quality(row, hours, universe["max_hours_to_end"]))
    checks = (
        (row.get("active") is not True or row.get("closed") is not False or row.get("archived") is True, "NOT_OPEN"),
        (row.get("acceptingOrders") is not True or row.get("enableOrderBook") is False, "NOT_TAKING_ORDERS"),
        (not readable, "QUESTION_OR_RULE_MISSING"),
        (readable and (VC.p2_ineligible(_array(row.get("outcomes")) or [], question, rule, VC.P2_LONG_RULE_BYTES if third else VC.P2_RULE_BYTES) or False), None),
        (facts["event_id"] is None, "EVENT_MISSING"),
        (third and (spread := _number(row.get("spread"))) is not None and spread > PP.WIDEST_BOOK, "BOOK_EMPTY_OR_WIDE"),
        (end_ns is None, "END_MISSING"),
        (hours is not None and not universe["min_hours_to_end"] <= hours <= universe["max_hours_to_end"], "END_OUTSIDE_THE_HOURS"),
        (_too_low(row.get("openInterest"), universe["min_open_interest"]), "OPEN_INTEREST_LOW_OR_UNKNOWN"),
        (_too_low(row.get("volumeNum", row.get("volume")), universe["min_volume"]), "VOLUME_LOW_OR_UNKNOWN"),
        (readable and any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", question.lower()) for w in universe["excluded_words"]), "EXCLUDED_WORD"),
        (not topics, "NO_TOPIC_RULE"), (len(topics) > 1, "MORE_THAN_ONE_TOPIC_RULE"),
        (tick is None, "PRICE_STEP_UNKNOWN"), (fee[0] is not None, fee[0]))
    return facts, next((code or found for found, code in checks if found), None)


# The own top lists of the source, the narrow ones first: a market stands in the first of them that it names.
CATEGORIES = {"84": "weather", "1": "sports", "21": "crypto", "144": "elections", "100265": "geopolitics", "102000": "macro", "120": "finance", "107": "business", "100328": "economy", "439": "ai", "1401": "technology",
              "596": "culture", "2": "politics", "101970": "world"}


def category_of(row: dict) -> str:
    named = {str(t.get("id")) for t in row["tags"] if type(t) is dict} if type(row.get("tags")) is list else set()
    return next((name for tag, name in CATEGORIES.items() if tag in named), "uncategorized")


def family_of(record: dict) -> dict[str, str]:
    """The family of sources behind each topic of the record: what one topic teaches about the forecasts counts for all of its family."""
    return {t["topic_id"]: t["need"]["topic"] for t in record["sources"]["topics"]}


def quality(row: dict, hours: float | None, most_hours: int) -> int:
    """How much a market is worth a place, from 0 to 100: a narrow spread, offers that are there, and an end that comes soon and teaches early.
    It decides only what is read first, never whether something is bought."""
    spread, money = _number(row.get("spread")), _number(row.get("liquidityNum"))
    near = 0 if hours is None else max(0, 30 - int(30 * hours / most_hours))
    return (0 if spread is None or spread < 0 else max(0, 40 - int(400 * spread))) + (0 if money is None or money < 0 else int(min(money, Decimal(20_000)) * 30 / 20_000)) + near


def survey(read: list[tuple[dict | None, str | None]]) -> dict[str, dict[str, int]]:
    """What this look at the catalogue found in each category: how many markets could be chosen, and for how many each reason stood against it."""
    out, seen = {}, set()
    for facts, refused in read:
        if facts is not None and facts["market_id"] not in seen:
            seen.add(facts["market_id"])
            one = out.setdefault(facts["category"], {})
            one[refused or "ABLE"] = one.get(refused or "ABLE", 0) + 1
    return {name: dict(sorted(one.items())) for name, one in sorted(out.items())}


def least_order(value: object) -> str | None:
    """The smallest order that the venue names for this market. What it does not say stays unknown. Plans up to version 4 read it as money, later ones as shares."""
    found = _number(value)
    return format(found, "f") if found is not None and 0 < found <= 10_000 else None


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
    if any("family" in f for f in able.values()):  # under a record of version 3 the other places go round the families, the best market of each first, and every fourth one by turn alone
        named = [k for k in others if k in signals or k in waiting]
        others = named + _round(others[len(named):], able)
    for key in others:
        why = SIGNAL if key in signals else WAITING if key in waiting else IN_TURN
        if len(chosen) < places:
            chosen.append({**{k: able[key][k] for k in ("market_id", "condition_id", "token_ids")}, "why": why, "facts": able[key]})
        else:
            counts["NO_PLACE_IN_THIS_SEGMENT"] = counts.get("NO_PLACE_IN_THIS_SEGMENT", 0) + 1
    for row in chosen:
        counts[row["why"]] = counts.get(row["why"], 0) + 1
    return chosen, counts


def _round(turned: list[str], able: dict[str, dict]) -> list[str]:
    """``turned``: the markets in the order of their turn. Nothing starves: the fourth, eighth ... place is the next one by turn."""
    groups: dict[str, list[str]] = {}
    for key in sorted(turned, key=lambda k: -able[k]["quality"]):  # equal ones stay in their turn
        groups.setdefault(able[key]["family"], []).append(key)
    best = [g[i] for i in range(max(map(len, groups.values()), default=0)) for g in groups.values() if i < len(g)]
    out: dict[str, None] = {}
    lists = iter(best), iter(turned)
    while len(out) < len(turned):
        key = next((k for k in lists[len(out) % 4 == 3] if k not in out), None)
        out.update(dict.fromkeys([key] if key is not None else [k for k in turned if k not in out]))
    return list(out)


EMPTY_REQUEST = {"held": [], "signals": [], "waiting": [], "watch": [], "needs": [], "removable": []}


def check_request(raw: bytes) -> dict:
    """What the step service may ask of the collector: names of markets, typed source needs and numbers of old segments."""
    code = "REQUEST_INVALID"
    value = closed(strict(raw, code), {"schema_id", "standing_sha256", *EMPTY_REQUEST}, code)
    named = lambda rows: type(rows) is list and len(rows) <= MAX_WANTED and all(  # noqa: E731
        type(r) is dict and set(r) == {"market_id", "condition_id", "token_ids"} and text_of(r["market_id"], MARKET_ID) and text_of(r["condition_id"], CONDITION_ID)
        and type(r["token_ids"]) is list and len(r["token_ids"]) == 2 and all(text_of(t, TOKEN_ID) for t in r["token_ids"]) for r in rows)
    _require(value["schema_id"] == REQUEST_SCHEMA and hexed(value["standing_sha256"]) and named(value["held"]) and named(value["watch"]) and len(value["held"]) <= PP.MAX_IN_PLAY
             and all(type(value[k]) is list and len(value[k]) <= MAX_WANTED and all(text_of(m, MARKET_ID) for m in value[k]) for k in ("signals", "waiting"))
             and type(value["needs"]) is list and len(value["needs"]) <= MAX_WANTED and all(type(n) is dict for n in value["needs"])
             and type(value["removable"]) is list and all(whole(n, 1, 1 << 40) for n in value["removable"]), code)
    return value


def over(row: object, names: dict) -> bool:
    """Whether this row says that this very market is closed and finally resolved, with two readable final prices."""
    if type(row) is not dict or _names(row) is None or _names(row)["market_id"] != names["market_id"] or row["conditionId"] != names["condition_id"] \
            or sorted(_names(row)["token_ids"]) != sorted(names["token_ids"]):
        return False
    prices = [_number(p) for p in _array(row.get("outcomePrices")) or []]
    status = row.get("resolutionStatus" if row.get("version") == "v2" else "umaResolutionStatus")  # a market of protocol V2 has no UMA status
    return row.get("closed") is True and status == "resolved" and len(prices) == 2 and None not in prices and sum(prices) == 1


def resolution(row: object, names: dict) -> str | None:
    """The winning asset when this row proves an exact end of this market, else None. Anything short of it stays open."""
    prices = [_number(p) for p in _array(row.get("outcomePrices")) or []] if over(row, names) else []
    return _names(row)["token_ids"][prices.index(Decimal(1))] if sorted(prices) == [0, 1] else None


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


# ------------------------------------------------------------------ one chained journal and what follows from it

ROW_KINDS = ("RECORD", "SELECTED", "FROZEN", "FINISHED", "PASSED", "NEED", "SOURCE", "TASK", "RESULT", "ENDED", "JOINED", "ADAPTED", "TUNED")
STANDARD, EXPLORE = "STANDARD", "EXPLORE"
ENTRY, EXIT, HORIZON = "ENTRY", "EXIT", "HORIZON_REACHED"
WIDE = Decimal("0.20")
DECISION_AFTER_OPENING, DECISION_AFTER_FREEZE, LATEST_DECISION = 45 * NS, 5 * NS, 600 * NS
ACTIVE, QUARANTINED, RETEST = "ACTIVE", "QUARANTINED", "RETEST"
TOPIC_ENDS, RETEST_ENDS, QUARANTINE_NS = 5, 2, 7 * 86_400 * NS
RESULTS = ("ACCEPTED", "REFUSED", "SKIPPED", "FAILED", "DROPPED")
SOURCE_PAUSE, PAIR_PAUSE = 3600 * NS, 6 * 3600 * NS
P1, P2, P3, P4, P5 = "role-output-p1-v3", "role-output-p2-v3", "role-output-p3-v3", "role-output-p4-v2", "role-output-p5-v5"
PAIRS = {P1: ("SCOUT", "RESEARCHER"), P2: ("FORECASTER", "FALSIFIER"), P3: ("RELATIONS", "WALLET"), P4: ("EXECUTION", "LEARNING"), P5: ("IMPROVEMENT", "IMPROVEMENT_REVIEWER")}


def journal_row(seq: int, before: str | None, kind: str, at_ns: int, body: dict) -> dict:
    core = {"seq": seq, "before": before, "kind": kind, "at_ns": at_ns, "body": body}
    return {**core, "hash": sha(canonical(core))}


def read_journal(raw: bytes) -> list[dict]:
    """Every row of the chain in its order. A torn last line, a changed row or a time that goes back is refused; nothing repairs it."""
    _require(raw == b"" or raw.endswith(b"\n"), "JOURNAL_CUT")
    rows, before, at = [], None, 0
    for seq, line in enumerate(raw.splitlines()):
        row = strict(line, "JOURNAL_INVALID", floats=True)
        _require(set(row) == {"seq", "before", "kind", "at_ns", "body", "hash"} and row["kind"] in ROW_KINDS and type(row["body"]) is dict and whole(row["at_ns"], 1, 1 << 63)
                 and row == journal_row(seq, before, row["kind"], row["at_ns"], row["body"]) and row["at_ns"] >= at, "JOURNAL_INVALID")
        rows.append(row)
        before, at = row["hash"], row["at_ns"]
    return rows


def topic_state(ends: list[dict], now_ns: int) -> tuple[str, int | None]:
    """(state, time of the next change) of one topic, version 1. ``ends``: its closed entries, each {net, at_ns}, in the order of their end."""
    since, state, retest = [], ACTIVE, None
    for end in ends:
        if end["at_ns"] > now_ns:
            break
        if state == ACTIVE:
            since.append(Decimal(end["net"]))
            if len(since) >= TOPIC_ENDS and sum(since) < 0 and sum(since[len(since) // 2:]) < 0:
                state, retest, since = QUARANTINED, end["at_ns"] + QUARANTINE_NS, []
        elif end["at_ns"] >= retest:  # what closes in the quarantine itself is recorded and counts for nothing
            since.append(Decimal(end["net"]))
            if len(since) == RETEST_ENDS:
                state, retest, since = (ACTIVE, None, []) if sum(since) > 0 else (QUARANTINED, end["at_ns"] + QUARANTINE_NS, [])
    if state == QUARANTINED and now_ns >= retest:
        return RETEST, None
    return state, retest


class Book:
    """Everything the step service knows, worked out from the rows of its journal alone and in their order."""

    def __init__(self) -> None:
        self.head, self.at_ns, self.seq = None, 0, -1
        self.record, self.record_sha256, self.markets, self.first_seen = None, None, {}, {}
        self.cycles, self.passed, self.selected = {}, {}, {}
        self.needs, self.sources, self.tasks, self.results = {}, {}, {}, {}
        self.signals, self.last_end, self.closed, self.joins = [], {}, [], []
        self.ended, self.jobs, self.ideas, self.sets, self.ranking = {}, [], [], [], {}
        self.knobs, self.unsettled, self._used = None, set(), {}  # the policy values in use, the forecasts that need a second look, and the forecasts of the frozen cycle
        self.cases, self.tuned, self.last_promotion_ns = {}, [], None  # judged forecasts by their digest, and what was tried under this record
        self.researched: set[str] = set()  # the judged forecasts of markets that could get no entry
        self.due: dict[str, int | None] = {}  # the end that the market named when its forecast was first judged
        self._routed: tuple[int, int, int, list] = (-1, 0, 0, [])  # (sets, from, until, questions): so long nothing about them changes

    def add(self, row: dict) -> None:
        getattr(self, "_" + row["kind"].lower())(row["body"], row)
        self.head, self.at_ns, self.seq = row["hash"], row["at_ns"], row["seq"]

    def _record(self, body: dict, row: dict) -> None:
        self.record, self.record_sha256 = strict(body["text"].encode("utf-8"), "JOURNAL_INVALID"), body["sha256"]
        self.knobs = dict(self.record["policy"]["knobs"]) if has_policy(self.record) else None
        self.tuned = []  # a new record begins with the values that it signs

    def _selected(self, body: dict, row: dict) -> None:
        self.selected[body["segment"]] = body
        for m in body["markets"]:
            known = self.markets.get(m["market_id"], {})  # a held market that no topic fits any more keeps its topic
            self.markets[m["market_id"]] = {**known, **{k: v for k, v in m.items() if v is not None or k not in known}}
            self.first_seen.setdefault(m["market_id"], row["at_ns"])

    def _frozen(self, body: dict, row: dict) -> None:
        self.cycles[body["cycle"]] = {**body, "finished": None}
        self._used = {s["condition_id"]: s for s in self.signals}

    def _finished(self, body: dict, row: dict) -> None:
        self.cycles[body["cycle"]]["finished"] = {**body, "at_ns": row["at_ns"]}
        self.closed += [{**e, "at_ns": row["at_ns"], "seq": row["seq"]} for e in body["closed"]]
        only = set(self.cycles[body["cycle"]].get("research", ()))
        for p in body.get("judged", {}).values():
            signal = self._used[p["market_id"]]
            if p["market_id"] in only:
                self.researched.add(signal["signal_sha256"])
            known = self.cases.get(signal["signal_sha256"])
            if p["market"] is not None and (known is None or known["waits"] and p["market_id"] not in only):  # each forecast counts once: as it was first judged, or after its second look, which a research market never gets
                self.due.setdefault(signal["signal_sha256"], (self.market(p["market_id"]) or {}).get("end_ns"))
                self.cases[signal["signal_sha256"]] = {"at_ns": signal["accepted_ns"], "fits": p["reason"] in (None, "EDGE_BELOW_MIN", "RESEARCH_ONLY"), "waits": p["detail"] == "SECOND_FORECAST_MISSING",
                                                       **{k: p[k] for k in ("market_id", "programme", "mapped", "market", "side", "price", "fee_rate")}}
        self.unsettled |= {self._used[p["market_id"]]["signal_sha256"] for p in body.get("judged", {}).values() if (p["reason"], p["detail"]) == ("MARKET_DISAGREEMENT_UNRESOLVED", "SECOND_FORECAST_MISSING") and p["market_id"] not in only}

    def _passed(self, body: dict, row: dict) -> None:
        self.passed[body["segment"]] = body["reason"]

    def _need(self, body: dict, row: dict) -> None:
        self.needs[body["ordinal"]] = {**body, "at_ns": row["at_ns"]}

    def _source(self, body: dict, row: dict) -> None:
        self.sources[body["ordinal"]] = {**body, "at_ns": row["at_ns"]}

    def _task(self, body: dict, row: dict) -> None:
        self.tasks[body["ordinal"]] = {**body, "at_ns": row["at_ns"]}

    def _result(self, body: dict, row: dict) -> None:
        task, at = self.tasks[body["ordinal"]], row["at_ns"]
        self.results[body["ordinal"]] = {**body, "at_ns": at}
        roles = {r["role"]: r["output"] for r in body["roles"] if r["status"] == "ACCEPTED"}
        if body["exchange"] is not None:
            self.sets.append({"set_id": str(body["ordinal"]), "at_ns": at, "rows": [body["exchange"]]})
        if task["contract"] == P1:
            for place, market in enumerate(roles["SCOUT"]["ranking"], 1) if "SCOUT" in roles else ():
                self.ranking[market.removeprefix("market-")] = place
        if task.get("reviews") is not None:
            if body["status"] != "DROPPED":  # a second look changes no forecast; what it said stands beside the first one
                first, (found, reason) = next(s for s in self.signals if s["signal_sha256"] == task["reviews"]), forecast_of(roles, task)
                first["review"] = {"second": found["p_yes"] if reason is None else None, "origins": sorted(set(first["origins"]) & set(task["origins"])), "source_ns": min(first["source_ns"], task["source_ns"])}
        elif task["contract"] == P2 and body["status"] != "DROPPED":
            self.last_end[task["market_id"]] = at
            found, reason = forecast_of(roles, task)
            if found is not None:
                name = sha(canonical([task["ordinal"], body["result_sha256"]]))
                known = {k: task[k] for k in ("market_id", "condition_id", "rule_sha256", "source_ns", "receipts")}
                self.signals.append({"signal_sha256": name, "accepted_ns": at, "valid_until_ns": at + valid_minutes(self.record) * 60 * NS, "reason": reason, **known, **found,
                                     "origins": task.get("origins", []), "review": None})

    def _ended(self, body: dict, row: dict) -> None:
        self.ended.setdefault(body["condition_id"], {**body, "at_ns": row["at_ns"]})
        for s in self.signals:  # every forecast of this market gets its label, traded or not
            if s["condition_id"] == body["condition_id"]:
                self.ideas.append({"ordinal": row["seq"], "case": s["signal_sha256"], "theme": self.theme(s["condition_id"]), "probability": float(s["p_yes"]),
                                   "label": "CENSORED" if body["winner_asset_id"] is None else body["winner_asset_id"] == self.markets[s["market_id"]]["token_ids"][0]})

    def _joined(self, body: dict, row: dict) -> None:
        self.joins.append({**body, "seq": row["seq"]})

    def _adapted(self, body: dict, row: dict) -> None:
        self.jobs.append({**body, "ordinal": row["seq"]})

    def _tuned(self, body: dict, row: dict) -> None:
        self.tuned.append(body)
        if body["action"] in (PROMOTED, ROLLED_BACK):
            self.knobs[body["knob"]] = body["value"]
        if body["action"] == PROMOTED:
            self.last_promotion_ns = body["at_ns"]

    # -------------------------------------------------------------- questions over the rows

    def market(self, condition_id: str) -> dict | None:
        return next((m for m in self.markets.values() if m["condition_id"] == condition_id), None)

    def group(self, theme: str) -> list[str]:
        """The themes joined with this one, in the order in which the journal named them."""
        found, order = {theme}, [t for j in self.joins for t in (j["left"], j["right"])]
        while more := {t for j in self.joins if {j["left"], j["right"]} & found for t in (j["left"], j["right"])} - found:
            found |= more
        return [t for t in dict.fromkeys(order) if t in found] or [theme]

    def theme(self, condition_id: str, held: list[str] | None = None) -> str | None:
        """The one theme of new rows of this market, or None while two of its joined themes have an open entry."""
        group = self.group(f"event:{self.market(condition_id)['event_id']}")
        open_now = [t for t in group if t in (held or [])]
        return None if len(open_now) > 1 else open_now[0] if open_now else group[0]

    def view(self) -> dict:
        """The rows as the merged learning rules read them."""
        r = self.record
        return {"pilot_id": r["authorization_id"], "profile": r["learning"], "workers": None, "jobs": self.jobs, "mechanisms": [], "finished": [], "sets": [], "evidence": [], "ideas": self.ideas}

    def choices(self) -> dict:
        labels = RA.idea_labels(self.view())
        return {"schema_id": "s10-research-choices-v2", "idea_map": RA.in_use(self.view(), RA.IDEAS), "idea_labels": [sum(labels), len(labels)], "cutoff_ns": self.at_ns, "ledger_sha256": self.head}

    def topics(self, now_ns: int) -> dict[str, tuple[str, int | None]]:
        names = {m["topic"] for m in self.markets.values() if m["topic"]} | {e["topic"] for e in self.closed}
        return {t: topic_state([e for e in self.closed if e["topic"] == t], now_ns) for t in sorted(names)}

    def questions(self, now_ns: int) -> list[dict]:
        """Every question with its status. Routing starts at the first one, so it is done again only for a new set or a passed deadline."""
        sets, since, until, found = self._routed
        if sets != len(self.sets) or not since <= now_ns < until:
            found = SD.route(self.sets, now_ns, wide=True)[0]
            self._routed = len(self.sets), now_ns, min((q["deadline_ns"] for q in found if q["status"] == "ADMITTED"), default=1 << 63), found
        return found

    def asks_about(self, now_ns: int) -> dict[str, list[dict]]:
        """The questions that still wait for an answer, by the market of the plan that asked."""
        out: dict[str, list[dict]] = {}
        for q in self.questions(now_ns):
            if q["status"] == "ADMITTED":
                out.setdefault(self.tasks[int(q["depends_on"]["set_id"])]["market_id"], []).append(q)
        return out

    def waiting_reviews(self, now_ns: int) -> int:
        """How many forecasts still wait for their second look."""
        last = {s["condition_id"]: s for s in self.signals}
        return sum(s["signal_sha256"] in self.unsettled and s["review"] is None and now_ns < s["valid_until_ns"] and now_ns - s["source_ns"] <= PP.DAY_NS and c not in self.ended for c, s in last.items())

    def signal(self, condition_id: str) -> dict | None:
        """The last forecast of this market, whether it may be used or not."""
        return next((s for s in reversed(self.signals) if s["condition_id"] == condition_id), None)


# ------------------------------------------------------------------ the bounded learning of the policy

PROPOSED, PROMOTED, REJECTED, ROLLED_BACK = "PROPOSED", "PROMOTED", "REJECTED", "ROLLED_BACK"


def ended_cases(book: Book, research: bool = False) -> list[dict]:
    """Every judged forecast whose market has a winner, in the order of the forecasts. A market without a clear winner teaches nothing.
    The policy learns only from markets that could get an entry; ``research``: also from the others."""
    out = []
    for name, case in book.cases.items():
        if name in book.researched and not research:
            continue
        market, end = book.market(case["market_id"]), book.ended.get(case["market_id"])
        if end is not None and end["winner_asset_id"] is not None:
            out.append({**case, "event": book.group(f"event:{market['event_id']}")[0], "topic": market["topic"], "won": end["winner_asset_id"] == market["token_ids"][0]})
    return sorted(out, key=lambda c: (c["at_ns"], c["market_id"]))


PROVEN_EVENTS = 20


def scores(book: Book) -> dict[str, dict]:
    """How the forecasts of each family of sources did against the market. PROVEN is no proof of profit and never replaces the economic
    gate. It is worked out anew each time, so a family that gets worse than the market loses its entries again by itself.

    What counts must not depend on how it ends. So each event counts once, with its first judged forecast, and only from the end that was
    named when it was judged: a question that Yes can end early would else bring its Yes first. An event whose end has passed without a
    result counts as the worse of both results until it has one."""
    families, first, out, voices = family_of(book.record), {}, {}, {}
    second = {(s["condition_id"], s["accepted_ns"]): s["falsifier"] for s in book.signals}
    for name, c in sorted(book.cases.items(), key=lambda item: (item[1]["at_ns"], item[1]["market_id"])):
        market = book.market(c["market_id"])
        if (family := families.get(market["topic"])) is not None:
            first.setdefault((family, book.group(f"event:{market['event_id']}")[0]), (name, c, market))
    for (family, _event), (name, c, market) in first.items():
        due, end = book.due.get(name), book.ended.get(c["market_id"])
        if due is not None and due > book.at_ns or end is not None and end["winner_asset_id"] is None:  # an end without a winner says nothing
            continue
        won = None if end is None else end["winner_asset_id"] == market["token_ids"][0]
        one, two = float(c["mapped"]), float(second[c["market_id"], c["at_ns"]])
        voices.setdefault(family, []).append((one, two, (one + two) / 2, float(c["market"]), won))
        if won is not None:
            net, _error = PP.outcome({**c, "won": won}, book.knobs)
            out.setdefault(family, []).append(((Decimal(c["mapped"]) - won) ** 2, (Decimal(c["market"]) - won) ** 2, Decimal(repr(net))))
    told = {}
    for family, events in sorted(out.items()):
        model, market, net = (sum(column, Decimal(0)) / len(events) for column in zip(*events))
        speaks = [PP.evidence([(row[i], row[3], row[4]) for row in voices[family]]) for i in range(3)]
        worse, enough = not (model < market and net > 0), len(events) >= PROVEN_EVENTS
        told[family] = {"events": len(events), "model_error": format(model, ".4f"), "market_error": format(market, ".4f"), "net_per_share": format(net, ".4f"),
                        "evidence": {k: f"{min(v, 9999.0):.2f}" for k, v in zip(("forecaster", "falsifier", "both"), speaks)},
                        "state": "LEARNING" if not enough else "WORSE_THAN_THE_MARKET" if worse else "PROVEN" if speaks[0] >= PP.ENOUGH_EVIDENCE else "LEARNING"}
    return told


def research_only(book: Book, record: dict, names: list[str]) -> set[str]:
    """The markets among these that are judged and get no entry: their topic begins with research and its family is not proven."""
    if not is_third(record):
        return set()
    stages, families, found = {t["topic_id"]: t["stage"] for t in record["sources"]["topics"]}, family_of(record), scores(book)
    topic = lambda n: book.market(n)["topic"]  # noqa: E731
    return {n for n in names if stages.get(topic(n)) != PAPER and found.get(families.get(topic(n)), {}).get("state") != "PROVEN"}


INTENTS = ("ATTEMPTED_INTENT", "RECOVERED")  # an order, also one that a restart found


def _violations(book: Book, since_ns: int) -> int:
    """Orders since then for which the recorded judgement had said no."""
    count = 0
    for c in book.cycles.values():
        if c["finished"] is None or c["frozen_ns"] <= since_ns:
            continue
        for name, p in c["finished"].get("judged", {}).items():
            pair = {f"{name.rpartition(':')[0]}:{t}" for t in book.market(p["market_id"])["token_ids"]}
            count += p["reason"] is not None and any(c["finished"]["reasons"].get(o) in INTENTS for o in pair)
    return count


def tuning(book: Book, at_ns: int) -> dict | None:
    """The next step of the policy learning, or None. One challenger at a time: named from the past, judged once on markets that were
    forecast after it was named, and taken back by itself when later markets speak against it."""
    if book.knobs is None or book.record["policy"]["adaptation"] != PP.BOUNDED:
        return None
    cases, policy, last = ended_cases(book), book.record["policy"], book.tuned[-1] if book.tuned else None
    step = lambda action, knob, value, before, reason, seen: {  # noqa: E731
        "at_ns": at_ns, "action": action, "knob": knob, "value": value, "before": before, "reason": reason, "seen": seen, "cases_sha256": sha(canonical(cases)), "policy_code": "paper-policy-v1"}
    done = next((t for t in reversed(book.tuned) if t["action"] in (PROMOTED, ROLLED_BACK)), None)
    if done is not None and done["action"] == PROMOTED:
        after = [c for c in cases if c["at_ns"] > done["at_ns"]]
        back = PP.compare(after, book.knobs, done["knob"], done["before"])  # the value before against the one in use
        seen = {"record_ok": True, "violations": _violations(book, done["at_ns"]), "telemetry": all("judged" in c["finished"] for c in book.cycles.values() if c["finished"] and c["frozen_ns"] > done["at_ns"]),
                "outcomes": len(after), "upper_bound": -PP.lower_bound(back["by_event"], f"{done['knob']}:{done['at_ns']}") if after else 0.0}
        if (reason := PP.rollback_reason(seen)) is not None:
            return step(ROLLED_BACK, done["knob"], done["before"], done["value"], reason, seen)
    if last is None or last["action"] != PROPOSED:
        found = PP.proposal(cases, policy, book.knobs)
        return None if found is None else step(PROPOSED, *found, book.knobs[found[0]], None, None)
    new, since = [c for c in cases if c["at_ns"] > last["at_ns"]], last["at_ns"]
    entered_after = lambda e: book.cycles[int(e["occurrence_id"].split(":")[0])]["frozen_ns"] > since  # noqa: E731
    seen = {"forecasts": len({c["market_id"] for c in cases}), "closed": len(book.closed), "clusters": len({c["event"] for c in cases}), "held_out_clusters": len({c["event"] for c in new}),
            "held_out_closed": sum(map(entered_after, book.closed)), "violations": _violations(book, since), "started_ns": since, "last_promotion_ns": book.last_promotion_ns, "new_outcomes": len(new)}
    trial = PP.compare(new, book.knobs, last["knob"], last["value"])
    by_event = trial.pop("by_event")
    seen.update(trial, lower_bound=PP.lower_bound(by_event, f"{last['knob']}:{last['value']}:{since}") if by_event else 0.0)
    reason = PP.promotion_refusal(seen, at_ns)
    return None if reason in PP.WAITS else step(PROMOTED if reason is None else REJECTED, last["knob"], last["value"], last["before"], reason, seen)


def valid_minutes(record: dict) -> int:
    return record["provider"].get("forecast_valid_minutes", PROVIDER_WHOLE["forecast_valid_minutes"][0])  # without a provider nothing is accepted


def forecast_of(roles: dict, task: dict) -> tuple[dict | None, str | None]:
    """(value and range, why they may not be used). None: not both answers were accepted, so nobody forecast anything."""
    one, two = (roles.get(r) for r in PAIRS[P2])
    if one is None or two is None:
        return None, "ROLE_REFUSED"
    low, mid, high = (Decimal(one[k]) for k in ("p_low", "p_yes", "p_high"))
    said = {"p_yes": one["p_yes"], "p_low": min((one["p_low"], two["p_low"]), key=Decimal), "p_high": max((one["p_high"], two["p_high"]), key=Decimal),
            "supports": [_line(c["text"]) for c in one["claims"]][:8] or ["The forecaster stated no claim."],
            "contradicts": [_line(c["text"]) for c in two["claims"]][:8] or ["The falsifier stated no claim."], "falsifier": two["p_yes"]}
    if any(r["effect"] in ("CANNOT_ANSWER", "CONTRADICTS") for o in (one, two) for r in o["responses"]):
        return said, "ANSWER_AGAINST_OR_MISSING"
    return said, None if low <= Decimal(two["p_yes"]) <= high else "ROLES_DISAGREE"


def _line(text: str) -> str:
    return "".join(c if c.isprintable() else " " for c in text)[:400].strip() or "-"


# ------------------------------------------------------------------ one cycle


def decision_time(opened_ns: int, frozen_ns: int, segment_seconds: int) -> tuple[int, bool]:
    """(decision, whether it is still early enough for a candidate)."""
    at = max(opened_ns + DECISION_AFTER_OPENING, frozen_ns + DECISION_AFTER_FREEZE)
    return at, at <= opened_ns + min(segment_seconds * NS // 2, LATEST_DECISION)


def why_not(book: Book, signal: dict | None, facts: dict | None, decision_ns: int, asking: dict) -> str | None:
    """Why the last forecast of a market gives no row now."""
    if signal is None:
        return "NO_SIGNAL"
    if signal["reason"] is not None:
        return signal["reason"]
    if decision_ns >= signal["valid_until_ns"]:
        return "SIGNAL_EXPIRED"
    if signal["market_id"] in asking:
        return "QUESTION_WAITS"
    if facts is None or facts["rule_sha256"] is None:
        return "MARKET_FACTS_MISSING"
    return None if facts["rule_sha256"] == signal["rule_sha256"] else "RULE_CHANGED"


def second_look(signal: dict, decision_ns: int) -> dict | None:
    """What a row says about the review of its forecast. ``primary``: how many primary sources both pairs had; ``fresh``: read within a day."""
    seen = signal["review"]
    return None if seen is None else {"second": seen["second"], "primary": len(seen["origins"]), "fresh": decision_ns - seen["source_ns"] <= PP.DAY_NS}


def cycle_rows(book: Book, record: dict, selection: dict, opening: dict, cycle: int, decision_ns: int, early: bool, allows: str) -> tuple[list[dict], dict, dict]:
    """(rows, {asset: condition id} in play, count of every reason) of one cycle, from what was known before its freeze."""
    now = {m["condition_id"]: m["facts"] for m in selection["markets"]}
    entries, reasons, rows = {e["market_id"]: e for e in opening["entries"]}, {}, []
    asking, topics = book.asks_about(decision_ns), book.topics(decision_ns)
    closing = allows != ACTIVE or decision_ns >= utc_ns(record["entries_until"])
    held_themes = [e["theme"] for e in entries.values()]
    usable = {}
    for name in dict.fromkeys([*entries, *now]):
        signal = book.signal(name)
        reason = why_not(book, signal, now.get(name), decision_ns, asking)
        if reason is None and book.knobs and name not in entries and Decimal(now[name]["fee_rate"] or "1") > Decimal(record["paper"]["fee_bound"]["fee_rate"]):
            reason = "FEE_ABOVE_BOUND"  # chosen under an earlier record that allowed more
        if reason is None:
            usable[name] = signal
        else:
            reasons[reason] = reasons.get(reason, 0) + 1
    only = research_only(book, record, [n for n in usable if n not in entries])
    fresh = sorted((n for n in usable if n not in entries), key=lambda n: (n in only, usable[n]["accepted_ns"], n))
    room = (PP.MAX_IN_PLAY if is_third(record) else PP.OLD_IN_PLAY) - len(entries)
    for name in fresh[room:]:
        reasons["NOT_IN_PLAY"] = reasons.get("NOT_IN_PLAY", 0) + 1
    fresh = fresh[:room]
    assets = {e["asset_id"]: n for n, e in entries.items()}
    assets.update({t: n for n in fresh for t in book.market(n)["token_ids"]})
    if not early:
        reasons["DECISION_TOO_LATE"] = 1
        return [], assets, reasons
    times = lambda name: {"signal": usable[name]["accepted_ns"], "source": usable[name]["source_ns"], "fee": now[name]["read_at_ns"]}  # noqa: E731
    base = {"decision_time_ns": decision_ns, "programme": STANDARD, "menu_id": None, "hypothesis": None, "pair_id": None, **({"width": None, "review": None} if book.knobs else {})}
    for name, e in entries.items():
        side = "YES" if e["asset_id"] == book.market(name)["token_ids"][0] else "NO"
        row = {**base, "occurrence_id": f"{cycle:06d}:out:{e['asset_id']}", "market_id": name, "asset_id": e["asset_id"], "side": side, "theme": e["theme"], "topic": e["topic"],
               "holding_until_ns": e["holding_until_ns"]}
        if closing or decision_ns >= e["holding_until_ns"]:
            rows.append({**row, "kind": HORIZON, "fair_value": "0", "source_time_ns": opening["as_of_ns"], "signal_sha256": None, "input_times_ns": dict.fromkeys(("signal", "source", "fee"))})
        elif name in usable:
            value = usable[name]["p_yes"]
            rows.append({**row, "kind": EXIT, "fair_value": value if side == "YES" else format(1 - Decimal(value), "f"), "source_time_ns": usable[name]["accepted_ns"],
                         "signal_sha256": usable[name]["signal_sha256"], "input_times_ns": times(name)})
    for name in fresh:
        market, signal = book.market(name), usable[name]
        theme, state = book.theme(name, held=held_themes), topics.get(market["topic"], (ACTIVE, None))[0]
        low, mid, high = (Decimal(signal[k]) for k in ("p_low", "p_yes", "p_high"))
        reason = "ENTRIES_CLOSED" if closing else "JOINED_THEMES_HELD" if theme is None else "TOPIC_QUARANTINED" if state == QUARANTINED \
            else "ZERO_WIDTH_RANGE" if state == RETEST and low == high else None
        if reason is not None:
            reasons[reason] = reasons.get(reason, 0) + 1
            continue
        until = decision_ns + int(book.knobs["holding_hours"] if book.knobs else record["paper"]["holding_hours"]) * 3600 * NS
        judged = {"width": format(high - low, "f"), "review": second_look(signal, decision_ns)} if book.knobs else {}
        explore, first = state == RETEST or high - low > WIDE, f"{cycle:06d}:in:{market['token_ids'][0]}"
        for side, token, ends in (("YES", market["token_ids"][0], (low, mid, high)), ("NO", market["token_ids"][1], (1 - high, 1 - mid, 1 - low))):
            a, b, c = (format(x, "f") for x in ends)
            row = {**base, "occurrence_id": f"{cycle:06d}:in:{token}", "market_id": name, "asset_id": token, "fair_value": b, "source_time_ns": signal["accepted_ns"], "kind": ENTRY, "side": side,
                   "pair_id": first, "theme": theme, "topic": market["topic"], "holding_until_ns": until, "signal_sha256": signal["signal_sha256"], "input_times_ns": times(name), **judged}
            if explore:
                row.update(programme=EXPLORE, menu_id=f"cycle-{cycle:06d}", hypothesis={
                    "claim": _line(f"{side} is worth {b} in: {market['question']}"), "rationale": "The accepted forecast of two blind roles over the exact rule and the admitted sources.",
                    "theme": theme, "p_low": a, "p_high": c, "supports": signal["supports"], "contradicts": signal["contradicts"],
                    "sources": [{"receipt_id": r, "known_since_ns": signal["source_ns"]} for r in signal["receipts"]][:8], "exit_rule": "A valid later signal, the holding time, or the end of the market.",
                    "holding_until_ns": until, "alternative": "NO_TRADE", "said": [{"role": "FORECASTER", "prediction": b}]})
            rows.append(row)
    return sorted(rows, key=lambda r: (r["kind"] == ENTRY, r["programme"] == EXPLORE, r["occurrence_id"])), assets, reasons


def cycle_plan(record: dict, selection: dict, segment: int, cycle: int, frozen_ns: int, decision_ns: int, assets: dict, digests: dict, knobs: dict | None = None, research: list[str] | None = None) -> dict:
    """The plan of one cycle. It names the owner's shares, limits and bound, and under a signed policy the values in use; nothing here
    chooses a number. Version 3 without ``knobs``, version 4 with them, version 5 under a record of version 3. ``research``: the markets
    that are only judged."""
    paper, code = record["paper"], record["release"]
    markets = sorted(set(assets.values()) or {m["condition_id"] for m in selection["markets"]})
    end = selection["ends_at_ns"]
    named = lambda kind, *of: f"{kind}:sha256:{sha(canonical(list(of)))}"  # noqa: E731
    binding = {"candidate_id": named("autonomouspaper", record["authorization_id"]), "hypothesis_family_id": named("family", "two-role-forecast"), "research_episode_id": named("episode", record["authorization_id"], cycle),
               "strategy_spec_id": named("strategyspec", "autonomous-paper-v1"), "strategy_version": "autonomous-paper-v1", "strategy_code_identity": named("code", code), "subject_refs": markets,
               "scope_id": named("scope", record["authorization_id"]), "allowed_market_ids": markets, "market_data_lineage_id": named("lineage", segment, selection["opened_ns"]), "decision_time_start_ns": selection["opened_ns"], "decision_time_end_ns": max(end, decision_ns + 1), "execution_mode": "AGGRESSIVE_TAKER",
               "fee_rate_bps": format(Decimal(paper["fee_bound"]["fee_rate"]) * 10_000, "f"), "maker_rebate_bps": "0", "latency_ns": paper["latency_ms"] * 1_000_000, "order_ttl_ns": None,
               "queue_ahead_multiplier": "1", "markout_horizon_ns": paper["markout_seconds"] * NS, "max_data_age_ns": paper["data_age_seconds"] * NS,
               "reserved_evidence_policy": "NON_CONFIRMATORY_RESEARCH_PAPER", "reserved_evidence_refs": [], "admitted_scope_refs": [], "created_time_ns": selection["opened_ns"]}
    rule, exploration, more = {"name": "FAIR_VALUE_EDGE_V1", "min_edge": paper["min_edge"], "max_quantity": paper["shares"]}, paper["exploration"], {}
    fee_bound = dict(paper["fee_bound"])
    if knobs is not None:
        facts = {m["condition_id"]: m["facts"] or {} for m in selection["markets"]}
        known = lambda m, key: facts.get(m, {}).get(key)  # noqa: E731 - a held market that the catalogue does not show pays the whole bound
        bound = Decimal(paper["fee_bound"]["fee_rate"])
        rates = {m: Decimal(known(m, "fee_rate") or bound) for m in markets}
        fee_rate = max(bound, *rates.values())  # a held market may cost more than a bound that a new record lowered: it pays its real rate and that much is set aside
        binding.update(market_fee_rates=[[m, format(r, "f")] for m, r in rates.items()], fee_rate_bps=format(fee_rate * 10_000, "f"))
        fee_bound["fee_rate"] = format(fee_rate, "f")
        rule.update(min_edge=knobs["min_edge"], max_quantity=format(min(Decimal(paper["shares"]) * Decimal(knobs["size_multiplier"]), Decimal(paper["risk_limits"]["max_position_quantity"])).normalize(), "f"))
        exploration = {**exploration, "min_edge": knobs["exploration_min_edge"], "target_percent": int(knobs["exploration_percent"])}
        more["policy"] = {**{k: knobs[k] for k in ("shrinkage", "ranking_weight")}, "bootstrap": record["policy"]["bootstrap"], "entries_until_ns": utc_ns(record["entries_until"]),
                          "least_shares" if is_third(record) else "least_notional": {m: known(m, "least_notional") for m in markets}}
        if is_third(record):
            more["policy"]["research_only"] = research or []
    return {"schema": f"s10-paper-forward-plan-v{5 if is_third(record) else 4 if more else 3}", "frozen_at_ns": frozen_ns, "session_label": f"autonomous-{cycle:06d}", "binding": binding,
            "risk_limits": {**paper["risk_limits"], "max_market_data_age_ns": paper["data_age_seconds"] * NS, **({"unpriced_holdings": "WORST_CASE"} if is_third(record) else {})},
            "rule": rule,
            "fee": {"basis": "CONSERVATIVE_UPPER_BOUND_ESTIMATE", **fee_bound, "maker_rebate_bps": "0"}, "outcome_handling": "NATIVE_SETTLEMENT_ONLY", "strategy_version_id": None,
            "exploration": exploration, **more, **digests, "assets": dict(sorted(assets.items())), "open_entries": paper["open_entries"],
            "segment": {"number": segment, "opened_ns": selection["opened_ns"], "decision_ns": decision_ns}}


# ------------------------------------------------------------------ who is asked what next

NEEDS_OPEN, TASKS_OPEN, FACTS, RANKING_WAIT = 4, 4, 6, 300 * NS
CHILD_LIFE = 900 * NS


def fresh_source(book: Book, record: dict, market_id: str, now_ns: int) -> dict | None:
    """The last delivered source receipt of this market that is not older than its need allows."""
    topic = next((t for t in record["sources"]["topics"] if t["topic_id"] == book.markets[market_id]["topic"]), None)
    if topic is None:
        return None
    return next((s for o, s in sorted(book.sources.items(), reverse=True) if book.needs[o]["market_id"] == market_id and s["delivered"]
                 and s["known_ns"] > now_ns - topic["need"]["max_age_seconds"] * NS), None)


def waited(book: Book, record: dict, market_id: str, now_ns: int) -> bool:
    """After a forecast batch, whatever its end was, the market waits for the validity of a forecast."""
    last = book.last_end.get(market_id)
    return last is None or now_ns >= last + valid_minutes(record) * 60 * NS


def new_answer(book: Book, market_id: str, now_ns: int) -> bool:
    """Another role answered a question about this market with a fact since the last forecast, so it is forecast once more."""
    last = book.last_end.get(market_id, 0)
    return any(q["status"] == "ANSWERED" and q["answered_by"]["effect"] != "CANNOT_ANSWER" and book.tasks[int(q["depends_on"]["set_id"])]["market_id"] == market_id
               and (other := book.results[int(q["answered_by"]["set_id"])])["at_ns"] > last and book.tasks[other["ordinal"]]["contract"] != P2 for q in book.questions(now_ns))


FAMILY_WEIGHT, LATELY = {"PAPER": 4, "PROVEN": 4, "LEARNING": 2, "WORSE_THAN_THE_MARKET": 1}, 7 * 86_400 * NS


def nothing_new(book: Book, record: dict, market_id: str, now_ns: int) -> bool:
    """The source of today says the same as the one before the last forecast, under the same rule."""
    last = max((t for t in book.tasks.values() if t["market_id"] == market_id and t["contract"] == P2), key=lambda t: t["ordinal"], default=None)
    source = fresh_source(book, record, market_id, now_ns)
    if last is None or source is None:
        return False
    before = [s for o, s in sorted(book.sources.items()) if s["delivered"] and book.needs[o]["market_id"] == market_id and s["at_ns"] <= last["at_ns"]]
    return bool(before) and source.get("says") is not None and before[-1].get("says") == source["says"] and last["rule_sha256"] == book.markets[market_id]["rule_sha256"]


def coming_reviews(book: Book, record: dict, now_ns: int) -> int:
    """How many second looks may still come from forecasts that are made: those that no finished cycle has judged yet, and those that wait."""
    frozen = max((c["frozen_ns"] for c in book.cycles.values() if c["finished"]), default=0)
    new = [s["condition_id"] for s in {s["condition_id"]: s for s in book.signals}.values() if s["reason"] is None and s["review"] is None and frozen <= s["accepted_ns"]
           and now_ns < s["valid_until_ns"] and now_ns - s["source_ns"] <= PP.DAY_NS and s["condition_id"] not in book.ended and s["signal_sha256"] not in book.unsettled]
    return len(new) - len(research_only(book, record, new)) + book.waiting_reviews(now_ns)


def family_turn(book: Book, record: dict, now_ns: int) -> dict[str, float]:
    """How much each family of sources had of the forecasts of the last week, against its weight; the one with the least goes first. So no
    family waits for ever, one that may trade gets most, and one that is worse than the market gets least."""
    families, found = family_of(record), scores(book)
    weight = {f: FAMILY_WEIGHT[found.get(f, {}).get("state", "LEARNING")] for f in families.values()}
    for topic in record["sources"]["topics"]:
        if topic["stage"] == PAPER:
            weight[topic["need"]["topic"]] = FAMILY_WEIGHT[PAPER]
    had = dict.fromkeys(weight, 0)
    for o, t in book.tasks.items():
        family = families.get(book.markets[t["market_id"]]["topic"])
        if t["contract"] == P2 and family is not None and t["at_ns"] > now_ns - LATELY and (o not in book.results or book.results[o]["status"] != "DROPPED"):
            had[family] += 1
    return {f: had[f] / weight[f] for f in weight}


def work(book: Book, record: dict, selection: dict | None, now_ns: int, held: list[str], model_wait: str | None = None, left: int | None = None) -> dict:
    """What the coordinator asks for now: the markets that wait, the source needs, the role batches, and why each other pair is not asked.

    ``held``: condition ids with a position. ``model_wait``: why no batch may be made now. ``left``: how many more the
    provider would take today, None when nobody said. The order of
    the batches is the order in which the models service takes them."""
    facts = {m["market_id"]: m for m in (selection or {"markets": []})["markets"] if m["facts"] is not None and m["facts"]["rule_sha256"] is not None}
    made = {o: t for o, t in book.tasks.items() if o not in book.results or book.results[o]["status"] != "DROPPED"}  # a dropped one never began
    asking, open_tasks = book.asks_about(now_ns), {o: t for o, t in made.items() if o not in book.results}
    open_of = {c: [t for t in open_tasks.values() if t["contract"] == c] for c in PAIRS}

    def stale(m: str) -> bool:
        signal = book.signal(facts[m]["condition_id"])
        return why_not(book, signal, facts[m]["facts"], now_ns, {}) is not None or m in asking
    ends = {t: sum(book.markets[m]["topic"] == t for m in book.markets if book.markets[m]["condition_id"] in book.ended) for t in {m["topic"] for m in book.markets.values()}}
    last_of, asked_again = {m: book.signal(facts[m]["condition_id"]) for m in facts}, {t.get("reviews") for t in made.values()}
    reviews = {m: s["signal_sha256"] for m, s in last_of.items() if s is not None and s["signal_sha256"] in book.unsettled - asked_again and not stale(m)
               and now_ns - s["source_ns"] <= PP.DAY_NS}  # an older source cannot pass a review any more
    wants = [m for m in facts if m in reviews or stale(m) and waited(book, record, m, now_ns) or m in book.last_end and new_answer(book, m, now_ns)]
    third, turn, families = is_third(record), {}, family_of(record)
    if third:  # what is held is forecast again only when its source says something else than before its last forecast, or a role answered
        wants = [m for m in wants if facts[m]["condition_id"] not in held or m in reviews or new_answer(book, m, now_ns) or not nothing_new(book, record, m, now_ns)]
    if third:
        turn = family_turn(book, record, now_ns)
    wants.sort(key=lambda m: (m not in reviews, facts[m]["condition_id"] not in held, turn.get(families.get(book.markets[m]["topic"]), 0), ends[book.markets[m]["topic"]], book.ranking.get(m, 99), book.first_seen[m], m))
    sourced = [m for m in wants if fresh_source(book, record, m, now_ns)]
    waits = {n["market_id"] for o, n in book.needs.items() if o not in book.sources}
    paused = {book.needs[o]["market_id"] for o, s in book.sources.items() if s["at_ns"] > now_ns - SOURCE_PAUSE and not s["delivered"]}
    needs = [m for m in wants if m not in sourced and m not in waits and m not in paused and book.markets[m]["topic"]][:NEEDS_OPEN - len(waits)] if len(waits) < NEEDS_OPEN else []
    waiting = [m for m in wants if m in waits or m in sourced and (m not in book.last_end or m in asking) or any(t["market_id"] == m for t in open_tasks.values())]
    if model_wait is not None:
        return {"waiting": waiting, "needs": needs, "batches": [], "skipped": dict.fromkeys(PAIRS, model_wait)}
    batches, skipped = [], {}

    def last(contract: str) -> int:
        return max((t["at_ns"] for t in made.values() if t["contract"] == contract), default=0)
    asked = {c: [q for q in book.questions(now_ns) if q["status"] == "ADMITTED" and q["contract"] == c] for c in PAIRS}
    # Ranking first where there is something to rank; the markets in an open ranking wait for it, the others do not.
    since = lambda m: max((t["at_ns"] for t in made.values() if t["contract"] == P1 and m in t["markets"]), default=0) <= book.last_end.get(m, 0)  # noqa: E731

    def ready_since(m: str) -> int:
        """When this market had all that a forecast needs: its time to be asked again, and the first source after its last end."""
        end = book.last_end.get(m, 0)
        due = end + valid_minutes(record) * 60 * NS if end and waited(book, record, m, now_ns) else end
        return max(due, min((s["at_ns"] for o, s in book.sources.items() if s["delivered"] and book.needs[o]["market_id"] == m and s["at_ns"] > end), default=0))
    unranked = [m for m in sourced if m not in reviews and facts[m]["condition_id"] not in held and since(m)]
    ranked_now = {m for t in open_of[P1] for m in t["markets"]}
    # Under a record of version 3 the other pairs get at most one of four batches, unless a role asked, and no market waits for a ranking.
    lately = [t["contract"] == P2 for t in made.values() if t["at_ns"] > now_ns - 86_400 * NS]
    sparing = third and (lately.count(False) + 1) * 3 > lately.count(True)
    if open_of[P1]:
        skipped[P1] = "ALREADY_ASKED"
    elif about := [m for q in asked[P1] if (m := book.tasks[int(q["depends_on"]["set_id"])]["market_id"]) in facts and fresh_source(book, record, m, now_ns)]:
        batches.append({"contract": P1, "market_id": about[0], "markets": list(dict.fromkeys(about[:1] + unranked))[:8], "why": "A_ROLE_ASKED"})  # its answer has to come from a case of that market
        ranked_now |= set(batches[-1]["markets"])
    elif third and (sparing or now_ns < last(P1) + PAIR_PAUSE):
        skipped[P1] = "FORECASTS_GO_FIRST" if sparing else "WAITS_AFTER_THE_LAST_ONE"
    elif unranked and (waits or needs) and not any(now_ns >= ready_since(m) + RANKING_WAIT for m in unranked):
        skipped[P1] = "WAITS_FOR_THE_SOURCES"  # one order over all of them, but no market waits longer than RANKING_WAIT for slow or dead sources
        ranked_now |= set(unranked)
    elif len(unranked) >= 2:
        batches.append({"contract": P1, "market_id": unranked[0], "markets": unranked[:8], "why": "ORDER_THE_WAITING_MARKETS"})
        ranked_now |= set(batches[-1]["markets"])
    else:
        skipped[P1] = "NEEDS_TWO_MARKETS_OR_A_CONTRADICTION"
    ready = [m for m in sourced if third or m not in ranked_now]
    if open_of[P2]:
        skipped[P2] = "ALREADY_ASKED"
    elif ready and ready[0] in reviews:
        batches.insert(0, {"contract": P2, "market_id": ready[0], "markets": [ready[0]], "why": "DISAGREEMENT_REVIEW", "reviews": reviews[ready[0]]})
    elif ready:
        batches.insert(0, {"contract": P2, "market_id": ready[0], "markets": [ready[0]], "why": "REPEAT_FOR_A_POSITION" if facts[ready[0]]["condition_id"] in held else "NEW_FORECAST"})
    else:
        skipped[P2] = "NEEDS_AN_ADMITTED_SOURCE" if wants and not sourced else "NO_MARKET_WAITS" if not wants else "WAITS_FOR_THE_RANKING"
    based = sorted((m for m in facts if fresh_source(book, record, m, now_ns)), key=lambda m: (book.first_seen[m], m))
    pairs = [(a, b) for i, a in enumerate(based) for b in based[i + 1:] if book.markets[a]["topic"] == book.markets[b]["topic"]
             and not any(t["contract"] == P3 and {a, b} <= set(t["markets"]) for t in made.values())]
    traded = [n for n, c in book.cycles.items() if c["finished"] and c["finished"]["orders"] and c["finished"]["at_ns"] > last(P4)]
    failed = failures(book, last(P5))
    free = [m for m in based] or [m for m in book.markets if fresh_source(book, record, m, now_ns)]
    for contract, wanted, reason, markets in ((P3, bool(pairs), "NEEDS_TWO_LINKED_MARKETS_OR_WALLET_FACTS", list(pairs[0]) if pairs else free[:2]), (P4, bool(traded), "NEEDS_A_NATIVE_RECEIPT", free[:1]),
                                              (P5, bool(failed), "NEEDS_A_FAILED_ITEM", free[:1])):
        if open_of[contract]:
            skipped[contract] = "ALREADY_ASKED"
        elif not markets:
            skipped[contract] = "NEEDS_AN_ADMITTED_SOURCE"
        elif not wanted and not asked[contract]:
            skipped[contract] = reason
        elif not asked[contract] and now_ns < last(contract) + PAIR_PAUSE:
            skipped[contract] = "WAITS_AFTER_THE_LAST_ONE"
        elif not asked[contract] and sparing:
            skipped[contract] = "FORECASTS_GO_FIRST"
        else:
            batches.append({"contract": contract, "market_id": markets[0], "markets": markets, "why": "A_ROLE_ASKED" if asked[contract] else "NEW_FACTS"})
    if third and left is not None:  # the last places of a day are kept for the second looks that may still come, and for no other reason
        coming, free_places, kept = coming_reviews(book, record, now_ns), left - len(open_tasks), []
        for b in batches:
            first = b["why"] == "DISAGREEMENT_REVIEW"
            coming -= first
            if first or free_places > coming:
                kept.append(b)
                free_places -= 1
            elif free_places > 0:
                skipped[b["contract"]] = "KEPT_FOR_A_SECOND_LOOK"
        if left > len(open_tasks):
            batches = kept
    places = TASKS_OPEN if left is None else min(TASKS_OPEN, left)
    if places < TASKS_OPEN:
        skipped.update(dict.fromkeys((b["contract"] for b in batches[max(0, places - len(open_tasks)):]), "DAILY_CAP_USED"))
    return {"waiting": waiting, "needs": needs, "batches": batches[:max(0, places - len(open_tasks))], "skipped": skipped}


def failures(book: Book, after_ns: int) -> list[dict]:
    """Refused role answers, diagnoses and refused exits since then, as the closed facts of the improvement pair."""
    counts: dict[tuple[str, str], int] = {}
    for r in book.results.values():
        for role in r["roles"] if r["at_ns"] > after_ns else ():
            if role["status"] == "REFUSED" and role["role"] in RA.ROLES and role["reason"] in RA.CODES:
                counts[role["role"], role["reason"]] = counts.get((role["role"], role["reason"]), 0) + 1
    out = [RA.failure_fact(role, code, n) for (role, code), n in sorted(counts.items()) if n >= 2]  # the native rule takes a refusal that came again
    for o, r in sorted(book.results.items()):
        if r["at_ns"] > after_ns and book.tasks[o]["contract"] == P4:
            for role in r["roles"]:
                for n, note in enumerate((role["output"] or {}).get("diagnoses", ())):
                    out.append({"id": f"diagnosis:{o}:{n}", "text": f"{note['cause']}: {_line(note['text'])}"[:300]})
    for number, c in sorted(book.cycles.items()):
        if c["finished"] and c["finished"]["at_ns"] > after_ns and c["finished"]["exits_refused"]:
            out.append({"id": f"cycle:{number}:exit-refused", "text": f"{c['finished']['exits_refused']} exits were refused by the native risk check in cycle {number}."})
    if is_third(book.record):
        since = {m["topic"] for m in book.markets.values() if (e := book.ended.get(m["condition_id"])) and e["at_ns"] > after_ns}
        families = {family_of(book.record).get(t) for t in since}
        out += [{"id": f"score:{f}", "text": f"Forecasts of the family {f} over {s['events']} ended events: mean squared error {s['model_error']}, that of the market {s['market_error']}; state {s['state']}."}
                for f, s in scores(book).items() if f in families and s["state"] == "WORSE_THAN_THE_MARKET"]
    return out[:FACTS]


def supplied(book: Book, batch: dict, rules: dict, source_facts: dict, now_ns: int) -> tuple[dict, list[str]]:
    """({role: facts}, ids of the questions that go along). ``rules``: exact rule text by market; ``source_facts``: broker facts by market."""
    contract, market = batch["contract"], batch["market_id"]
    one, two = PAIRS[contract]
    about = lambda m: _line(f"{book.markets[m]['question']} Ends {_day_text(book.markets[m]['end_ns'])}.")[:300]  # noqa: E731
    if contract == P1:
        items = {one: [{"id": f"market-{m}", "text": about(m)} for m in batch["markets"]], two: source_facts.get(market, [])[:FACTS]}
    elif contract == P2:
        claims = next(([c for role in r["roles"] if role["role"] == "RESEARCHER" and role["output"] for c in role["output"]["claims"]] for o, r in sorted(book.results.items(), reverse=True)
                       if book.tasks[o]["contract"] == P1 and book.tasks[o]["market_id"] == market), [])
        known = source_facts.get(market, [])[:2 if book.knobs is None else 4]
        items = {one: [*VC.rule_items(rules[market]), *known, *(claim_fact(c) for c in claims[:2])], two: list(known)}
    elif contract == P3:
        items = {one: [{"id": f"market-{m}", "text": _line(f"{book.markets[m]['question']} Rule: {rules.get(m, '')}")[:300]} for m in batch["markets"]],
                 two: [{"id": "wallet-facts", "text": "No verified wallet fact is supplied. This system collects none."}]}
    elif contract == P4:
        cycles = [(n, c["finished"]) for n, c in sorted(book.cycles.items()) if c["finished"] and c["finished"]["orders"]][-FACTS:]
        ended = [i for i in book.ideas if type(i["label"]) is bool][-FACTS:]
        traded = [{"id": f"cycle:{n}", "text": f"Paper cycle {n}: {f['orders']} orders, {f['fills']} simulated fills, {f['risk_denied']} refused by risk, fees so far {f['fees']}, "
                                                   f"realized so far {f['realized']}, quantity not filled {f['not_filled']}."} for n, f in cycles]
        # Before the first market has ended there is only the native result of the cycles to learn from.
        items = {one: traded, two: [{"id": f"case:{i['case'][:16]}", "text": f"Forecast {i['probability']:.4f} for Yes; the market ended {'Yes' if i['label'] else 'No'}."} for i in ended] or traded}
    else:
        items = {one: failures(book, max((t["at_ns"] for t in book.tasks.values() if t["contract"] == P5), default=0)), two: []}
        items[two] = items[one]
    asked = [q for q in book.questions(now_ns) if q["status"] == "ADMITTED" and q["contract"] == contract
             and (contract != P2 or book.tasks[int(q["depends_on"]["set_id"])]["market_id"] == market)]
    room = {role: 16 - len(items[role]) for role in items}
    carried = []
    for q in asked:
        facts = evidence_items(book, q)
        new = [i for i in facts if i["id"] not in {x["id"] for x in items[q["role"]]}]
        if len(new) + 1 <= room[q["role"]]:
            items[q["role"]] += [*new, {"id": q["request_id"], "text": SD.request_text(q)}]
            room[q["role"]] -= len(new) + 1
            carried.append(q["request_id"])
    return items, carried


def _day_text(ns: int | None) -> str:
    return "unknown" if ns is None else datetime.fromtimestamp(ns // NS, tz=timezone.utc).strftime("%Y-%m-%d")


def claim_fact(claim: dict) -> dict:
    """One accepted claim of an earlier role as a fact; its id is the one of its content."""
    text = _line(f"{claim['stance']}: {claim['text']}")[:300]
    return {"id": "claim:" + sha(text.encode("utf-8"))[:16], "text": text}


def evidence_items(book: Book, question: dict) -> list[dict]:
    """The facts on which a question rests, exactly as the role that asked had them."""
    seen = {i["id"]: i for i in book.tasks[int(question["depends_on"]["set_id"])]["facts"]}
    for role in book.results[int(question["depends_on"]["set_id"])]["roles"]:
        for claim in (role["output"] or {}).get("claims", ()):
            seen.setdefault(claim_fact(claim)["id"], claim_fact(claim))
    return [seen[i] for i in question["evidence_ids"] if i in seen]


def exchange(task: dict, plan_sha256: str, receipt_id: str, roles: list[dict]) -> dict:
    """What one accepted batch asked and answered, in the native form of the question rules."""
    items = {role: [i for i in task["facts"] if i["id"] in ids] for role, ids in task["facts_of"].items()}
    requests, answers, review = [], [], None
    for r in roles:
        out = r["output"]
        if out is None:
            continue
        answers += SD.answers(task["contract"], r["role"], out, items[r["role"]])
        review = out.get("verdict", review)
        for q in out.get("requests", ()):
            requests.append({"from": r["role"], **{k: q[k] for k in SD.REQUEST_KEYS}, "evidence_sha256": SD.digests(q["evidence_ids"], items[r["role"]])})
        claims = {c["claim_id"]: claim_fact(c) for c in out.get("claims", ())}
        for left, right in out.get("contradictions", ())[:1]:  # one contradiction becomes one question to the forecaster
            both = [claims[left], claims[right]]
            requests.append({"from": r["role"], "role": "FORECASTER", "question": "Two accepted claims contradict each other. Which one does the exact rule let decide?",
                             "why": "The researcher named the contradiction.", "evidence_ids": [i["id"] for i in both], "evidence_sha256": SD.digests([i["id"] for i in both], both)})
    return SD.check_exchange([{"plan_sha256": plan_sha256, "receipt_id": receipt_id, "subject_sha256": sha(canonical([task["contract"], task["market_id"]])), "review": review, "requests": requests,
                               "carried": task["carried"], "answers": answers}])[0]


def new_joins(book: Book, task: dict, roles: list[dict]) -> list[dict]:
    """The event themes that an accepted relation joins and that are not one group yet."""
    out = []
    for r in roles if task["contract"] == P3 else ():
        for relation in (r["output"] or {}).get("relations", ()):
            left, right = (f"event:{book.markets[relation[k].removeprefix('market-')]['event_id']}" for k in ("left", "right"))
            if right not in book.group(left) and {"left": left, "right": right} not in [{k: j[k] for k in ("left", "right")} for j in out]:
                out.append({"left": left, "right": right, "ordinal": task["ordinal"], "kind": relation["kind"]})
    return out
