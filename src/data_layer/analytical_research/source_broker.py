"""One typed question to public sources, and one sealed answer (S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01).

A need names what has to be known. Closed source cards say who may be asked and how. The rows that a fetched document really
holds are taken out by fixed rules, compared across independent origins, and sealed with the bytes they came from. A role or
the planner gets only what an authority or two origins said; everything else is a gap with its reason.

Pure: no file, clock, process or network. ``tools/alpha/run_source_broker.py`` reads the network and the disk. The same bytes
always give the same rows, so a stored receipt is checked by working it out again. All text of a source is data: it reaches no
address, command, instruction, order, limit or live path.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import ipaddress
import json
import math
import re
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

from src.data_layer.analytical_research import specialist_delegation as SD
from src.data_layer.analytical_research.research_cooperation import _INSTRUCTION_RE
from src.data_layer.analytical_research.research_optimization import _require, canonical, sha
from src.data_layer.analytical_research.source_grounding import BLOCK_SIGNATURES, LOGIN_SIGNATURES, SECRET_RE

NEED_SCHEMA, RECEIPT_SCHEMA = "s10-source-need-v1", "s10-source-receipt-v1"
RECEIPT_PREFIX = "sourcereceipt:sha256:"
NEED_KEYS = {"schema_id", "need_id", "question", "role", "market_id", "rule_sha256", "topic", "params", "fields", "authority", "cutoff",
             "max_age_seconds", "min_origins", "max_requests"}
READ_KEYS = {"source_id", "url", "requested_at", "received_at", "elapsed_ms", "status", "media_type", "raw_sha256", "raw_bytes", "first_seen_at", "cache", "outcome"}
OUTCOMES = ("OK", "NOT_MODIFIED", "RATE_LIMITED", "HTTP_REFUSED", "NETWORK_FAILED", "TOO_LARGE", "ADDRESS_REFUSED", "REDIRECT_REFUSED",
            "MEDIA_TYPE_REFUSED", "TOOL_DRIFT", "QUOTA_WAIT", "NOT_FOUND")
CONTENT = ("UNREADABLE", "BLOCK_PAGE", "NO_MATCHING_ROW", "READ")
FIELD_STATES = ("AUTHORITY", "CORROBORATED", "LISTED", "ONE_ORIGIN_ONLY", "CONFLICT", "STALE", "MISSING")
DELIVERED = FIELD_STATES[:2]  # only these say what is so; a list holds leads that somebody still has to read
LEADS = ("headline", "release_page", "tool_candidate", "tool_revision", "tool_license", "paper_title", "paper_page", "document_title", "document_page")
MAX_ROWS, MAX_VALUE, MAX_REQUESTS, MAX_BYTES = 40, 240, 8, 2 << 20
MAX_PART = 6000  # characters of a page that stand around its table
DAY_FIELDS = ("monetary_statement_date", "ecb_decision_date", "fed_target_range", "ecb_key_rates", "public_debt_usd")  # their source may state a day without a time
_FIGURE = re.compile(r"-?[0-9]{1,30}(\.[0-9]{1,30})?")  # of a field that is a number, also when the source gives it as text
FIGURES = ("public_debt_usd", "temperature_c")
_UNSEEN = re.compile(r"<!--.*?(?:-->|\Z)|<(script|style|template|noscript)\b.*?(?:</\1\s*>|\Z)", re.S | re.I)  # what a reader of the page never sees
_HIDDEN = re.compile(r"<[^>]*(?:\bhidden\b|display\s*:\s*none)", re.I)
MAX_FACT_TEXT = 300  # the limit of one supplied fact of a role case
ROLES = tuple(SD.CONTRACT_OF)
_UTC = "%Y-%m-%dT%H:%M:%SZ"

# ------------------------------------------------------------------ who may be asked

_WORDS = r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}"
_REPO, _PACKAGE = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,38}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", r"[a-z0-9][a-z0-9_.-]{0,63}"


def _card(source_id: str, origin: str, topic: str, method: str, url: str, media: tuple, rows: dict, rights: str, *, params: dict | None = None,
          perishable: bool = False, max_bytes: int = MAX_BYTES, wait: int = 60, tool: dict | None = None) -> dict:
    """``origin``: who answers for the content; two cards of one origin never corroborate each other. ``wait``: least seconds
    between two requests. ``rows``: how the fields are found. ``perishable``: the age of the event counts, not of the reading."""
    return {"source_id": source_id, "origin": origin, "topic": topic, "method": method, "url": url, "host": urlsplit(url).hostname, "media": list(media),
            "rows": rows, "rights": rights, "params": params or {}, "perishable": perishable, "max_bytes": max_bytes, "wait": wait, "tool": tool}


_JSON, _XML, _HTML = ("application/json", "application/geo+json"), ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml"), ("text/html",)
# The same form of link leads to minutes and other notices, so the feed asks for the title and the page for the text of the link.
_FOMC = r"/newsevents/pressreleases/monetary(\d{4})(\d{2})(\d{2})a\.htm"
_ECB = r"/press/pr/date/(\d{4})/html/ecb\.mp\d{2}(\d{2})(\d{2})~[0-9a-f]+\.en\.html"  # a field of its own: the days of two banks are no two voices about one fact
_FINAL = {"release_version": r"v?\d+(?:\.\d+)+"}  # a final release: no letters for alpha, beta, rc or dev behind the numbers
_CELL = r"\s*<td[^>]*>\s*%s\s*</td>"
_RATE, _BP = r"\d{1,2}(?:\.\d{1,3})?", r"\d{1,3}(?:\.\d{1,2})?"
# ``part``: where the piece of the page begins. ``first``: what stands directly before the newest row. Only that row counts, so a new form
# of it leaves a gap and never an older rate.
_FED_RATES = {"part": r"FOMC(?:'|&#39;|&rsquo;|\u2019)s target federal funds rate or range", "first": r"<h4>\s*20\d\d\s*</h4>",
              "row": r"<h4>\s*(?P<year>20\d\d)\s*</h4>\s*(?:<div[^>]*>\s*)?<table[^>]*>\s*<thead>(?:(?!</?table).)*</thead>\s*<tbody>\s*<tr[^>]*>" + _CELL % r"(?P<month>[A-Z][a-z]+) (?P<day>\d{1,2})"
              + _CELL % _BP + _CELL % _BP + _CELL % f"(?P<low>{_RATE})-(?P<high>{_RATE})", "say": {"fed_target_range": "{low}-{high} percent"}}
_ECB_RATES = {"part": r"<strong>Deposit facility:</strong>", "first": r"<tbody>",
              "row": r"<tbody>\s*<tr[^>]*>" + _CELL % r"<strong>(?P<year>20\d\d)</strong>" + _CELL % r"(?P<day>\d{1,2}) (?P<month>[A-Z][a-z]+)\.?" + _CELL % f"(?P<deposit>-?{_RATE})"
              + _CELL % f"(?P<main>{_RATE})" + _CELL % "-" + _CELL % f"(?P<marginal>{_RATE})",
              "say": {"ecb_key_rates": "deposit facility {deposit}, main refinancing {main}, marginal lending {marginal} percent"}}
CARDS = (
    _card("fed-press-feed", "federalreserve.gov", "MONETARY_POLICY", "FEED", "https://www.federalreserve.gov/feeds/press_monetary.xml", _XML,
          {"links": {"monetary_statement_date": _FOMC}, "link_title": "Federal Reserve issues FOMC statement", "items": {"headline": "title"}}, "Public domain unless marked otherwise"),
    _card("fed-target-range-page", "federalreserve.gov", "MONETARY_POLICY", "HTML", "https://www.federalreserve.gov/monetarypolicy/openmarket.htm", _HTML,
          {"table": _FED_RATES}, "Public domain unless marked otherwise"),
    _card("fed-calendar-page", "federalreserve.gov", "MONETARY_POLICY", "HTML", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", _HTML,
          {"links": {"monetary_statement_date": _FOMC + r'"[^>]*>\s*HTML\s*</a>'}}, "Public domain unless marked otherwise"),
    _card("ecb-press-feed", "ecb.europa.eu", "MONETARY_POLICY", "FEED", "https://www.ecb.europa.eu/rss/press.html", (*_XML, "text/html"),
          {"links": {"ecb_decision_date": _ECB}, "link_title": "Monetary policy decisions", "items": {"headline": "title"}}, "Free use with the ECB named as source"),
    _card("ecb-key-rates-page", "ecb.europa.eu", "MONETARY_POLICY", "HTML", "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/key_ecb_interest_rates/html/index.en.html", _HTML,
          {"table": _ECB_RATES}, "Free use with the ECB named as source"),
    _card("ecb-decisions-page", "ecb.europa.eu", "MONETARY_POLICY", "HTML", "https://www.ecb.europa.eu/press/govcdec/mopo/{year}/html/index_include.en.html", _HTML,
          {"links": {"ecb_decision_date": _ECB + r'"[^>]*>\s*Monetary policy decisions\s*</a>'}}, "Free use with the ECB named as source", params={"year": r"20\d{2}"}),
    _card("treasury-debt", "fiscaldata.treasury.gov", "PUBLIC_FINANCE", "JSON",
          "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny?sort=-record_date&page%5Bsize%5D=5", _JSON,
          {"list": "/data", "map": {"public_debt_usd": "/tot_pub_debt_out_amt"}, "time": "/record_date"}, "Free to copy and use without restriction"),
    _card("nws-observation", "weather.gov", "WEATHER", "JSON", "https://api.weather.gov/stations/{station}/observations/latest", _JSON,
          {"list": None, "map": {"temperature_c": "/properties/temperature/value"}, "time": "/properties/timestamp"}, "Open data, free for any purpose",
          params={"station": r"[A-Z]{4}"}, perishable=True),
    _card("github-releases", "github.com", "SOFTWARE_RELEASE", "JSON", "https://api.github.com/repos/{repository}/releases?per_page=20", _JSON,
          {"list": "", "map": {"release_version": "/tag_name", "release_page": "/html_url"}, "time": "/published_at", "only": _FINAL, "skip": "/prerelease"}, "Public metadata, documented API",
          params={"repository": _REPO}),
    _card("pypi-release-feed", "pypi.org", "SOFTWARE_RELEASE", "FEED", "https://pypi.org/rss/project/{package}/releases.xml", _XML,
          {"items": {"release_version": "title", "release_page": "link"}, "only": _FINAL}, "Public documented feed", params={"package": _PACKAGE}),
    _card("mcp-registry", "modelcontextprotocol.io", "TOOL_DISCOVERY", "JSON", "https://registry.modelcontextprotocol.io/v0/servers?limit=20&search={words}", _JSON,
          {"list": "/servers", "map": {"tool_candidate": "/server/name", "tool_revision": "/server/version"}, "time": None}, "Metadata CC0; a listing approves no server",
          params={"words": _WORDS}),
    _card("github-tool-search", "github.com", "TOOL_DISCOVERY", "JSON", "https://api.github.com/search/repositories?per_page=10&sort=updated&q={words}", _JSON,
          {"list": "/items", "map": {"tool_candidate": "/full_name", "tool_revision": "/pushed_at", "tool_license": "/license/spdx_id"}, "time": "/pushed_at"},
          "Public metadata, documented API", params={"words": _WORDS}),
    _card("arxiv-search", "arxiv.org", "RESEARCH_PAPER", "FEED", "https://export.arxiv.org/api/query?max_results=10&sortBy=submittedDate&search_query=all:%22{words}%22", _XML,
          {"items": {"paper_title": "title", "paper_page": "link"}}, "Metadata CC0; no full text is taken", params={"words": _WORDS}),
    _card("openalex-search", "openalex.org", "RESEARCH_PAPER", "JSON", "https://api.openalex.org/works?per-page=10&sort=publication_date:desc&filter=title.search:{words}", _JSON,
          {"list": "/results", "map": {"paper_title": "/title", "paper_page": "/doi"}, "time": "/publication_date"}, "Metadata CC0", params={"words": _WORDS}),
    _card("microsoft-learn-search", "learn.microsoft.com", "TECHNICAL_DOCS", "MCP", "https://learn.microsoft.com/api/mcp", ("text/event-stream", "application/json"),
          {"list": "/results", "map": {"document_title": "/title", "document_page": "/contentUrl"}, "time": None}, "Terms: personal and non-commercial use; only title and link become a lead",
          params={"words": _WORDS}, tool={"name": "microsoft_docs_search", "argument": "query", "protocol": "2025-06-18",
                                          "schema_sha256": "05a2ae7548ca618ba0f07424e8e07b7180b858b3bcd4d1bb375e212acc538e23"}),
)
# Asked before and not admitted now. A name here can never be read; the reason is what would have to change.
NOT_ADMITTED = {
    "github-release-feed": "ROBOTS_FILE_OF_THE_HOST_CLOSES_IT",
    "gdelt": "RATE_LIMITED_ON_FIRST_REQUEST", "crossref": "TIMED_OUT", "bea-feed": "TLS_CLOSED_BY_THE_HOST", "bls-api": "HOST_NOT_REACHED",
    "polymarket-gamma": "NATIVE_PUBLIC_CLIENT_READS_IT", "sec-submissions": "OPERATOR_HAS_TO_NAME_A_CONTACT_FIRST", "deepwiki-mcp": "HOST_NOT_REACHED",
}
TOPICS = tuple(dict.fromkeys(c["topic"] for c in CARDS))
CATALOG_SHA256 = sha(canonical(list(CARDS)))
EARLIER_CATALOGS = ("6308bb91b31f88924d9cf8976b3880bf76878cb5e5baa9c0803d903658346e7f",)  # of release 2a4946e: every card of it stands above unchanged, and no card added since answers one of its fields
CATALOG_ORDER, OBSERVED_ORDER = "CATALOG_ORDER", "OBSERVED_ORDER"


def card(source_id: str) -> dict:
    found = next((c for c in CARDS if c["source_id"] == source_id), None)
    _require(found is not None, "SOURCE_UNKNOWN")
    return found


def fields_of(c: dict) -> set[str]:
    return {f for k in ("map", "links", "items") for f in c["rows"].get(k, {})} | set(c["rows"].get("table", {}).get("say", {}))


# ------------------------------------------------------------------ the need


def moment(text: object) -> datetime:
    _require(type(text) is str, "TIME_INVALID")
    try:
        return datetime.strptime(text + "+0000", _UTC + "%z")
    except ValueError:
        _require(False, "TIME_INVALID")


def check_need(value: object) -> dict:
    """The closed form of one need. ``authority`` names the one origin whose word is enough because the rule of the market says
    so; without it a fact needs ``min_origins`` independent origins."""
    ok = type(value) is dict and set(value) == NEED_KEYS and value["schema_id"] == NEED_SCHEMA \
        and all(type(value[k]) is str for k in ("need_id", "question", "role", "topic")) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value["need_id"]) \
        and 0 < len(value["question"].strip()) <= 400 and value["question"].isprintable() and SECRET_RE.search(value["question"]) is None \
        and value["role"] in ROLES and value["topic"] in TOPICS and type(value["params"]) is dict \
        and (value["market_id"] is None or type(value["market_id"]) is str and re.fullmatch(r"[\w:.-]{1,96}", value["market_id"], re.A)) \
        and (value["rule_sha256"] is None or type(value["rule_sha256"]) is str and re.fullmatch("[0-9a-f]{64}", value["rule_sha256"])) \
        and type(value["fields"]) is list and value["fields"] and all(type(f) is str for f in value["fields"]) and len(set(value["fields"])) == len(value["fields"]) \
        and all(type(value[k]) is int and low <= value[k] <= high for k, low, high in (("max_age_seconds", 1, 90 * 86400), ("min_origins", 1 if set(value["fields"]) <= set(LEADS) else 2, 4), ("max_requests", 1, MAX_REQUESTS)))
    _require(bool(ok), "NEED_INVALID")
    moment(value["cutoff"])
    cards = [c for c in CARDS if c["topic"] == value["topic"]]
    patterns = {k: p for c in cards for k, p in c["params"].items()}
    _require(all(type(k) is str and k in patterns and type(v) is str and re.fullmatch(patterns[k], v, re.A) for k, v in value["params"].items()), "NEED_PARAMS_INVALID")
    _require(set(value["fields"]) <= set().union(*map(fields_of, cards)), "NEED_FIELD_UNKNOWN")
    _require(value["authority"] is None or value["rule_sha256"] is not None and value["authority"] in {c["origin"] for c in cards}, "NEED_AUTHORITY_INVALID")
    return value


def address(c: dict, need: dict) -> str:
    """The one address of a card for this need. Only checked parameters go in, and each is quoted."""
    return c["url"].format(**{k: quote(need["params"][k], safe="/" if k == "repository" else "") for k in c["params"]})


def select(need: dict, shares: dict[str, float], order: str = CATALOG_ORDER) -> list[dict]:
    """Every card that can answer, best first, each with the reason of its place. The first ones are asked; the others are the
    fallback. ``shares``: earlier success by source. Authority comes first, then what the recorded version of the order says."""
    share = shares if order == OBSERVED_ORDER else {}
    rows = []
    for place, c in enumerate(CARDS):
        if c["topic"] != need["topic"] or not set(c["params"]) <= set(need["params"]) or not fields_of(c) & set(need["fields"]):
            continue
        key = (c["origin"] != need["authority"], -len(fields_of(c) & set(need["fields"])), -share.get(c["source_id"], 0.5) if share else 0.0, place)
        rows.append((key, {"source_id": c["source_id"], "origin": c["origin"], "authority": not key[0], "fields": -key[1], "observed_share": round(-key[2], 6) if share else None}))
    seen: dict[str, int] = {}
    for key, r in sorted(rows, key=lambda r: r[0]):  # another origin comes before a second page of the same one
        seen[r["origin"]] = seen.get(r["origin"], -1) + 1
        r["round"] = seen[r["origin"]]
    return [r for _, r in sorted(rows, key=lambda r: (r[0][0], r[1]["round"], r[0]))]


def reliability(reads: list[dict]) -> dict[str, float]:
    """For each source the share of its reads that gave a row, never zero, so that none is shut out for good."""
    seen: dict[str, list[int]] = {}
    for r in reads:
        n = seen.setdefault(r["source_id"], [0, 0])
        n[0] += bool(r["ok"])
        n[1] += 1
    return {s: (good + 1) / (n + 2) for s, (good, n) in seen.items()}


# ------------------------------------------------------------------ where a request may go


def public_address(text: str) -> bool:
    """Whether a resolved address belongs to the public internet; an IPv4 address inside an IPv6 one counts as that address."""
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if inner is None and ip in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return public_address(str(inner))
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and not getattr(ip, "is_site_local", False)


def allowed_url(url: str, host: str) -> bool:
    """https on the standard port of exactly this host, without a name, password or fragment."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return parts.scheme == "https" and parts.hostname == host and parts.netloc in (host, host + ":443") and port in (None, 443) \
        and not parts.fragment and url.isascii() and url.isprintable() and not re.search(r"[\s\\]", url) and len(url) <= 2000


def address_form(c: dict) -> str:
    """The pattern of every address of one card. A redirect has to match it, so it cannot lead to another part of the host."""
    out = re.escape(c["url"])
    for name in c["params"]:
        out = out.replace(re.escape(f"{{{name}}}"), c["params"][name] if name != "words" else "[^/?&#]+")
    return out


# ------------------------------------------------------------------ what a document says


def _text(value: object) -> str | None:
    """One plain line. Markup, control characters and long texts do not get through; a longer text is cut."""
    if type(value) in (int, float):
        value = json.dumps(value) if type(value) is int or math.isfinite(value) else ""
        if len(value) > MAX_VALUE:
            return None  # a number that was cut would be another number
    if type(value) is not str:
        return None
    plain = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())
    plain = "".join(ch for ch in plain if ch.isprintable())[:MAX_VALUE]
    return plain if plain and SECRET_RE.search(plain) is None else None


def _published(value: object) -> str | None:
    if type(value) is not str:
        return None
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            when = parsedate_to_datetime(value.strip())
        except (TypeError, ValueError):
            return None
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    try:
        return when.astimezone(timezone.utc).strftime(_UTC)
    except (OverflowError, ValueError):
        return None


def _at(value: object, pointer: str) -> object:
    for part in pointer.split("/")[1:]:
        if type(value) is dict and part in value:
            value = value[part]
        else:
            return None
    return value


def _reject(*_: object) -> None:
    raise ValueError


def _json_rows(raw: bytes, rows: dict) -> list[dict]:
    value = json.loads(raw.decode("utf-8"), parse_constant=_reject)
    listed = [value] if rows["list"] is None else _at(value, rows["list"])
    if type(listed) is not list:
        raise ValueError
    out = []
    for i, item in enumerate(listed[:MAX_ROWS]):
        if rows.get("skip") and _at(item, rows["skip"]) is True:
            continue
        where = "" if rows["list"] is None else f"{rows['list']}/{i}"
        out += [{"field": f, "value": _text(_at(item, p)), "published_at": _published(_at(item, rows["time"])) if rows["time"] else None, "locator": where + p} for f, p in rows["map"].items()]
    return out


def _linked(text: str, links: dict, locator: str) -> list[dict]:
    out = []
    for field, pattern in links.items():
        for m in list(re.finditer(pattern, text))[:400]:
            when = _published("-".join(m.groups()))
            if when is not None:
                out.append({"field": field, "value": when[:10], "published_at": when, "locator": f"{locator}@{m.start()}"})
    return out


def _seen(text: str) -> str:
    """The page without what a reader never sees; every other character keeps its place."""
    return _UNSEEN.sub(lambda m: " " * len(m[0]), text)


def _span(c: dict, text: str) -> tuple[int, int] | None:
    table = c["rows"].get("table")
    start = re.search(table["part"], _seen(text)) if table else None
    end = -1 if start is None else text.rfind("</tr>", start.start(), start.start() + MAX_PART)
    return None if end < 0 else (start.start(), end + len("</tr>"))


def part(c: dict, raw: bytes) -> bytes | None:
    """The one unbroken piece of a page around its table, byte for byte: a role can read and quote it, the whole page would be too long."""
    text = raw.decode("utf-8", "replace")
    span = _span(c, text)
    return None if span is None else text[slice(*span)].encode("utf-8")


def _table_rows(c: dict, text: str) -> list[dict]:
    span, table = _span(c, text), c["rows"]["table"]
    first = None if span is None else re.compile(table["first"]).search(_seen(text), *span)
    row = None if first is None else re.compile(table["row"], re.S).match(_seen(text), first.start(), span[1])
    if row is None or _HIDDEN.search(row[0]):  # a hidden newest row leaves a gap as well
        return []
    try:
        when = datetime.strptime(f"{row['year']} {row['month'][:3]} {row['day']}", "%Y %b %d").strftime(_UTC)
    except ValueError:
        return []
    return [{"field": f, "value": form.format(**row.groupdict()), "published_at": when, "locator": f"page@{row.start()}"} for f, form in table["say"].items()]


def _feed_rows(raw: bytes, rows: dict) -> list[dict]:
    text = raw.decode("utf-8-sig")  # another encoding could hide a declaration from the next line
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):  # no declared entity, so no expansion and no outside file
        raise ValueError
    tail = lambda tag: tag.rpartition("}")[2]  # noqa: E731
    items = [e for e in ElementTree.fromstring(text).iter() if tail(e.tag) in ("item", "entry")]
    out = []
    for i, item in enumerate(items[:MAX_ROWS]):
        found: dict[str, str] = {}
        for child in item:
            name = tail(child.tag)
            found.setdefault(name, child.get("href") or "".join(child.itertext()) if name == "link" else "".join(child.itertext()))
        when = next((p for k in ("pubDate", "published", "updated", "date") if (p := _published(found.get(k)))), None)
        out += [{"field": f, "value": _text(found.get(k)), "published_at": when, "locator": f"item/{i}/{k}"} for f, k in rows.get("items", {}).items()]
        if _text(found.get("title")) == rows.get("link_title"):
            out += [{**r, "published_at": when or r["published_at"]} for r in _linked(found.get("link", ""), rows.get("links", {}), f"item/{i}/link")[:1]]
    return out


def tool_payload(raw: bytes) -> object:
    """The structured result of one MCP answer: its typed content, else the one text block that holds JSON."""
    value = json.loads(raw.decode("utf-8"), parse_constant=_reject)
    result = value.get("result") if type(value) is dict else None
    if type(result) is not dict or result.get("isError") is True:
        raise ValueError
    if type(result.get("structuredContent")) is dict:
        return result["structuredContent"]
    blocks = [b for b in result.get("content", []) if type(b) is dict and b.get("type") == "text"]
    return json.loads(blocks[0]["text"], parse_constant=_reject)


def extract(c: dict, raw: bytes) -> tuple[str, list[dict]]:
    """(what the content was, its rows). A page that only asks for a login or a proof of being human is no evidence."""
    try:
        if c["method"] == "HTML":
            text = raw.decode("utf-8", "replace")
            low = text[:20000].lower()
            if any(s in low for s in (*BLOCK_SIGNATURES, *LOGIN_SIGNATURES)):
                return "BLOCK_PAGE", []
            rows = _table_rows(c, text) if "table" in c["rows"] else _linked(_seen(text), c["rows"]["links"], "page")
        elif c["method"] == "FEED":
            rows = _feed_rows(raw, c["rows"])
        else:
            rows = _json_rows(canonical(tool_payload(raw)) if c["method"] == "MCP" else raw, c["rows"])
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, ElementTree.ParseError):
        return "UNREADABLE", []
    only = c["rows"].get("only", {})
    rows = [r for r in rows if r["value"] is not None and (r["field"] not in FIGURES or _FIGURE.fullmatch(r["value"])) and _INSTRUCTION_RE.search(r["value"]) is None and (r["field"] not in only or re.fullmatch(only[r["field"]], r["value"], re.A))]
    return ("READ", rows) if rows else ("NO_MATCHING_ROW", [])


# ------------------------------------------------------------------ what may be believed


def _same(field: str, value: str) -> str:
    """The form in which two origins are compared: the version number of a release without its prefix, else the text."""
    return value.removeprefix("v") if field == "release_version" else " ".join(value.casefold().split())


def _rank(field: str, row: dict) -> tuple:
    """Which row of one origin is taken: the highest version of a release, of everything else the newest."""
    return tuple(int(n) for n in _same(field, row["value"]).split(".")) if field == "release_version" else (row["published_at"] or "",)


def judge(need: dict, reads: list[dict]) -> dict[str, dict]:
    """One state for each asked field. ``reads``: checked rows of a receipt with their ``rows``. Of each origin only one statement
    up to the cutoff counts, so a repeated or syndicated text is one voice. An unknown time is told, never invented, and a text
    without a date, or with only the day of the cutoff, that was read after the cutoff settles nothing. The age is measured at the last reading, or at the cutoff when
    that came first."""
    cutoff, out = moment(need["cutoff"]), {}
    now = min([cutoff, *([max(moment(r["received_at"]) for r in reads)] if reads else [])])
    for field in need["fields"]:
        voices: dict[str, dict] = {}
        old = later = False
        for r in reads:
            c, seen = card(r["source_id"]), moment(r["received_at"])
            for row in r["rows"]:
                if row["field"] != field:
                    continue
                told = None if row["published_at"] is None else moment(row["published_at"])
                if told is not None and (told > cutoff or told > seen):
                    later = True
                    continue
                if ((told or seen) if c["perishable"] else seen).timestamp() < now.timestamp() - need["max_age_seconds"]:
                    old = True
                    continue
                one = {**row, "source_id": r["source_id"], "origin": c["origin"], "raw_sha256": r["raw_sha256"], "known_since": r["first_seen_at"]}
                a_day = field in DAY_FIELDS and told is not None and told == cutoff.replace(hour=0, minute=0, second=0) and cutoff.strftime("%H:%M:%S") != "23:59:59"  # the day of the cutoff, at an unknown hour; its last second holds the whole day
                one["firm"] = seen <= cutoff or told is not None and not a_day
                best = voices.get(c["origin"])
                if best is None or _rank(field, one) > _rank(field, best):
                    voices[c["origin"]] = one
        heard = sorted(voices.values(), key=lambda v: (v["origin"] != need["authority"], v["origin"]))
        said = [v for v in heard if v.pop("firm") or field in LEADS]
        different = {_same(field, v["value"]) for v in said}
        if said and field in LEADS:
            state = "LISTED" if len(said) >= need["min_origins"] else "ONE_ORIGIN_ONLY"
        elif not said:
            state = "STALE" if old else "MISSING"
        elif said[0]["origin"] == need["authority"]:
            state = "AUTHORITY"
        else:
            state = "CONFLICT" if len(different) > 1 else "CORROBORATED" if len(said) >= max(2, need["min_origins"]) else "ONE_ORIGIN_ONLY"
        out[field] = {"state": state, "voices": said or heard, "disagreement": len(different) > 1 and field not in LEADS, "later_rows_left_out": later}
    return out


def settled(need: dict, reads: list[dict]) -> bool:
    """Whether nothing asked for would change by another source; a conflict stays open for one more voice only by its budget."""
    return all(f["state"] in (*DELIVERED, "LISTED") for f in judge(need, reads).values())


def role_facts(core: dict) -> list[dict]:
    """The supplied facts of a role case: id and one short text. A gap is told as a gap, so that a role can abstain on it."""
    out, need = [], core["need"]
    for field, f in core["fields"].items():
        name = f"source:{need['need_id'][:40]}:{field}"
        if any(_INSTRUCTION_RE.search(v["value"]) for v in f["voices"]):
            text = f"{field} is withheld: a source text reads like an instruction. Abstain where it decides the answer."
        elif f["state"] == "LISTED":
            newest = max(f["voices"], key=lambda v: v["published_at"] or "")
            text = f"{field}: leads were listed by {' and '.join(x['origin'] for x in f['voices'])[:80]}, the newest is \"{newest['value'][:120]}\". A lead is no evidence."
        elif f["state"] in DELIVERED:
            v = f["voices"][0]
            other = " Another origin disagrees." if f["disagreement"] else ""
            text = f"{field} is \"{v['value'][:120]}\", {f['state'].lower()} by {' and '.join(x['origin'] for x in f['voices'])[:60]}, dated {v['published_at'] or 'unknown'}, known since {v['known_since']}.{other}"
        else:
            text = f"{field} is unknown: {f['state'].lower()}. Abstain where it decides the answer."
        out.append({"id": name, "text": text[:MAX_FACT_TEXT]})
    return out


# ------------------------------------------------------------------ the receipt


def build(need: dict, order: str, shares: dict[str, float], reads: list[dict], raws: dict[str, bytes], code_sha256: str,
          catalog_sha256: str = CATALOG_SHA256) -> dict:
    """The sealed answer. ``reads``: one row for each request in its order; ``raws``: bytes by digest."""
    check_need(need)
    chosen, rows = select(need, shares, order), []
    asked = [r["source_id"] for r in reads]
    _require(order in (CATALOG_ORDER, OBSERVED_ORDER) and asked == [c["source_id"] for c in chosen][:len(asked)] and len(asked) <= need["max_requests"], "READS_NOT_AS_CHOSEN")
    for r in reads:
        _require(set(r) == READ_KEYS and r["outcome"] in OUTCOMES and moment(r["requested_at"]) <= moment(r["received_at"]), "READ_INVALID")
        _require((r["raw_sha256"] is None) == (r["outcome"] not in ("OK", "NOT_MODIFIED")) and (r["raw_sha256"] is None or moment(r["first_seen_at"]) <= moment(r["received_at"])), "READ_INVALID")
        content, found = "NOT_READ", []
        if r["outcome"] in ("OK", "NOT_MODIFIED"):
            raw = raws[r["raw_sha256"]]
            _require(sha(raw) == r["raw_sha256"] and len(raw) == r["raw_bytes"], "RAW_MISMATCH")
            content, found = extract(card(r["source_id"]), raw)
        rows.append({**r, "content": content, "rows": [x for x in found if x["field"] in need["fields"]][:MAX_ROWS]})
    core = {"schema_id": RECEIPT_SCHEMA, "need": need, "need_sha256": sha(canonical(need)), "catalog_sha256": catalog_sha256, "code_sha256": code_sha256,
            "order": order, "shares": shares, "chosen": chosen, "reads": rows, "fields": judge(need, rows), "authority": "RESEARCH_INPUT_ONLY"}
    core["known_since"] = max((r["received_at"] for r in reads), default=need["cutoff"])
    core["facts"] = role_facts(core)
    return {"receipt_id": RECEIPT_PREFIX + sha(canonical(core)), **core}


def verify(receipt: object, raws: dict[str, bytes]) -> dict:
    """The receipt again from its own bytes, or a refusal. It proves what the bytes say, not that the source is right."""
    try:
        reads = [{k: r[k] for k in READ_KEYS} for r in receipt["reads"]]
        _require(receipt["catalog_sha256"] in (CATALOG_SHA256, *EARLIER_CATALOGS), "CATALOG_CHANGED")
        again = build(receipt["need"], receipt["order"], receipt["shares"], reads, raws, receipt["code_sha256"], receipt["catalog_sha256"])
    except (KeyError, TypeError, AttributeError):
        _require(False, "RECEIPT_INVALID")
    _require(canonical(again) == canonical(receipt), "RECEIPT_NOT_REPRODUCED")
    return receipt


def ledger_row(receipt: dict) -> dict:
    """What the research ledger keeps of one verified receipt: how each source and field came out and the names of finds, no other
    text of a source. Only a source that was really asked counts as read, so one download is one piece of evidence. ``rivals``: the
    equally fitting sources of which the order alone decides who is asked first."""
    best = receipt["chosen"][0] if receipt["chosen"] else {}
    rivals = {c["source_id"] for c in receipt["chosen"] if all(c[k] == best[k] for k in ("authority", "fields"))}
    return {"receipt_id": receipt["receipt_id"], "topic": receipt["need"]["topic"], "role": receipt["need"]["role"], "known_since": receipt["known_since"],
            "reads": [{"source_id": r["source_id"], "ok": bool(r["rows"])} for r in receipt["reads"] if r["outcome"] != "QUOTA_WAIT" and r["cache"] != "HIT"],
            "rivals": [c["source_id"] for c in CARDS if c["source_id"] in rivals],
            "fields": {f: v["state"] for f, v in receipt["fields"].items()}, "candidates": candidates(receipt)}


# ------------------------------------------------------------------ new tools and methods


def candidates(receipt: dict) -> list[dict]:
    """Each found release, server, repository or paper once by source and revision. A find is quarantined: it names the first open
    question and installs nothing. Of a release only the version that was taken is a find, not its whole history."""
    found: dict[str, dict] = {}

    def add(origin: str, name: str, revision: str | None) -> None:
        key = sha(canonical([origin, name, revision]))[:16]
        found.setdefault(key, {"candidate_id": key, "name": name[:100], "revision": revision, "origin": origin, "status": "QUARANTINED",
                               "open": "NOT_PINNED_TO_EXACT_BYTES" if revision is None else "SOURCE_LICENSE_AND_NEED_NOT_REVIEWED"})
    need = receipt["need"]
    for v in receipt["fields"].get("release_version", {}).get("voices", []):
        add(v["origin"], need["params"][next(iter(card(v["source_id"])["params"]))], v["value"])
    kinds = {"TOOL_DISCOVERY": ("tool_candidate", "tool_revision"), "RESEARCH_PAPER": ("paper_title", "paper_page")}
    if need["topic"] not in kinds:
        return list(found.values())
    title, mark = kinds[need["topic"]]
    for r in receipt["reads"]:
        by_item: dict[str, dict] = {}
        for row in r["rows"]:
            by_item.setdefault(re.match(r".*?/\d+/|", row["locator"])[0], {})[row["field"]] = row["value"]
        for item in by_item.values():
            if title in item:
                add(card(r["source_id"])["origin"], item[title], item.get(mark))
    return list(found.values())[:20]
