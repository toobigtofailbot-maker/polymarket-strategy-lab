"""S10-CAP-HF-L2-RESEARCH-01 pinned Hugging Face L2 order-book dataset adapter.

Local and offline only. It reads explicitly supplied LOCAL Parquet files of the pinned
Hugging Face dataset ``ithiria894/polymarket-l2-orderbook`` (declared CC BY 4.0) and
never downloads. The dataset is NOT PMXT: it has its own book and trade schemas, both
versioned here, and the WP167 PMXT adapter keeps rejecting it.

Every file is checked against its pinned digest, byte length and partition (table,
UTC date and hour). Rows keep the raw source event time (``ev_ts``, integer UTC
milliseconds, diagnostic only) and the real receive time (``recv_ts``, float UTC
seconds), which is the availability time. Receive seconds become integer
nanoseconds through the shortest round-trip decimal text of the float, never binary
arithmetic. A row received before its event time, a nonfinite receive time, a null
identity, a token mapped to two markets or a market with other than two tokens is
refused.

Books are reduced only through the native WP169 normaliser and ``MarketBookState``:
an invalid or crossed snapshot gaps the token and nothing earlier is carried past
it. The files hold snapshots only, so continuity stays UNPROVEN. Trades are counted
and mapped, never turned into fills.

A research lineage binds the pinned revision, every file digest, the schema
versions, an exact instrument and an exact ordered member set (at most 4096 book
events). Paths and file order never enter an identity. Every result is advisory
only and has no execution authority.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ..point_in_time_market_research import canonical_json_bytes
from ..polymarket import market_truth as _mt
from ..polymarket import market_truth_websocket as _ws
from .experiment_os import HF_L2_EXTERNAL_DATASET_BINDING_SOURCE_KIND
from .external_dataset import ExternalSourceObject, build_external_dataset_descriptor

HF_L2_PROVIDER_ID = "huggingface"
HF_L2_DATASET_NAME = "ithiria894/polymarket-l2-orderbook"
HF_L2_PINNED_REVISION = "16f1ba8d8073d4eba275d75d71d81392d3e9e7c7"
HF_L2_LICENSE_ID = "CC-BY-4.0"
HF_L2_ATTRIBUTION = "Polymarket L2 Order Book Capture (ithiria894), Hugging Face, CC BY 4.0"
HF_L2_SOURCE_CLASS = "DERIVED_RESEARCH_DATASET"
HF_L2_IMPORTER_ID = "s10-cap-hf-l2-adapter"
HF_L2_IMPORTER_VERSION = "1.0.0"
HF_L2_BOOK_SCHEMA_VERSION = "hf-l2-crypto-books/1"
HF_L2_TRADE_SCHEMA_VERSION = "hf-l2-crypto-trades/1"
HF_L2_CONVERSION_POLICY_VERSION = "s10-cap-hf-l2-books/1.0.0"
HF_L2_SOURCE_DATASET_KIND = HF_L2_EXTERNAL_DATASET_BINDING_SOURCE_KIND
HF_L2_MEMBER_ID_PREFIX = "externalmember:sha256:"
HF_L2_LINEAGE_ID_PREFIX = "hfl2researchlineage:sha256:"
HF_L2_MAX_LINEAGE_MEMBERS = 4096
HF_L2_CONTINUITY = "UNPROVEN_SNAPSHOTS_ONLY"

_LEVEL = pa.large_list(pa.struct([("price", pa.large_string()), ("size", pa.large_string())]))
HF_L2_BOOK_SCHEMA = pa.schema([
    ("capture", pa.large_string()), ("asks", _LEVEL), ("asset_id", pa.large_string()),
    ("bids", _LEVEL), ("ev_ts", pa.int64()), ("hash", pa.large_string()),
    ("market", pa.large_string()), ("recv_ts", pa.float64()), ("source_rowid", pa.int64()),
    ("source_table", pa.large_string()),
])
HF_L2_TRADE_SCHEMA = pa.schema([
    ("capture", pa.large_string()), ("asset_id", pa.large_string()), ("ev_ts", pa.int64()),
    ("market", pa.large_string()), ("price", pa.large_string()), ("recv_ts", pa.float64()),
    ("side", pa.large_string()), ("size", pa.large_string()), ("source_rowid", pa.int64()),
    ("source_table", pa.large_string()),
])
# Capture processes the card documents for data/crypto_updown (source_rowid is unique per capture).
HF_L2_CAPTURES = ("crypto", "crypto_b", "crypto_c")
_TABLES = {"books": (HF_L2_BOOK_SCHEMA, HF_L2_BOOK_SCHEMA_VERSION),
           "trades": (HF_L2_TRADE_SCHEMA, HF_L2_TRADE_SCHEMA_VERSION)}
_OBJECT_RE = re.compile(r"^data/crypto_updown/(books|trades)/(\d{4}-\d{2}-\d{2})/(\d{2})\.parquet$")
_MARKET_RE = re.compile(r"^0x[0-9a-f]{64}$")
_TOKEN_RE = re.compile(r"^[1-9][0-9]{0,77}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_NS = Decimal(1_000_000_000)

HF_L2_ERROR_CODES = (
    "HF_L2_SOURCE_INVALID", "HF_L2_DIGEST_MISMATCH", "HF_L2_PARTITION_INVALID",
    "HF_L2_SCHEMA_INVALID", "HF_L2_IDENTITY_INVALID", "HF_L2_TIMESTAMP_INVALID",
    "HF_L2_DUPLICATE_CONFLICT", "HF_L2_MAPPING_INVALID", "HF_L2_LINEAGE_INVALID",
)


class HfL2Error(Exception):
    """Closed refusal; ``code`` is one of :data:`HF_L2_ERROR_CODES`. Never echoes data."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class HfL2SourceFile:
    """One pinned local file: path is local only and never enters an identity."""

    path: object
    object_name: str
    sha256: str
    byte_length: int
    revision: str = HF_L2_PINNED_REVISION


@dataclass(frozen=True)
class HfL2BookEvent:
    """One validated book snapshot after the native WP169 reducer."""

    source_event_digest: str
    market_id: str
    asset_id: str
    event_time_ns: int
    availability_time_ns: int
    valid: bool
    refusal: str | None
    best_bid: Decimal | None
    best_ask: Decimal | None
    bid_size: Decimal | None
    ask_size: Decimal | None
    bids: tuple[tuple[Decimal, Decimal], ...]
    asks: tuple[tuple[Decimal, Decimal], ...]


@dataclass(frozen=True)
class HfL2Dataset:
    """Validated books (canonical order) plus trade counts for a pinned file set."""

    external_dataset_id: str
    revision: str
    source_objects: tuple[ExternalSourceObject, ...]
    books: tuple[HfL2BookEvent, ...]
    market_tokens: tuple[tuple[str, tuple[str, str]], ...]
    trade_rows: int
    trade_rows_by_market: tuple[tuple[str, int], ...]
    refusals: tuple[tuple[str, int], ...]
    duplicate_rows: int
    continuity: str = HF_L2_CONTINUITY
    advisory_only: bool = True
    no_execution_authority: bool = True


@dataclass(frozen=True)
class HfL2ResearchLineageMember:
    member_id: str
    source_event_digest: str
    event_type: str
    event_time_ns: int
    availability_time_ns: int


@dataclass(frozen=True)
class HfL2ResearchLineage:
    is_valid: bool
    status: str
    error_codes: tuple[str, ...]
    lineage_id: str | None
    source_dataset_kind: str | None
    source_external_dataset_id: str | None
    instrument_id: str | None
    conversion_policy_version: str | None
    membership_digest: str | None
    member_count: int | None
    members: tuple[HfL2ResearchLineageMember, ...]
    first_event_time_ns: int | None
    last_event_time_ns: int | None
    first_availability_time_ns: int | None
    last_availability_time_ns: int | None
    advisory_only: bool = True
    no_execution_authority: bool = True


# ── File and row validation ──────────────────────────────────────────────────


def recv_seconds_to_ns(value: object) -> int:
    """Exact integer ns from a float second value via its shortest decimal text."""
    if type(value) is not float or not math.isfinite(value) or value <= 0:
        raise HfL2Error("HF_L2_TIMESTAMP_INVALID")
    return int((Decimal(repr(value)) * _NS).to_integral_value(rounding=ROUND_HALF_EVEN))


def ns_to_utc_micros_ceiling(value: int) -> str:
    """RFC3339 UTC text at microsecond precision, rounded UP (never before ``value``)."""
    micros = int((Decimal(value) / 1000).to_integral_value(rounding=ROUND_CEILING))
    return _mt.epoch_ms_to_rfc3339(micros // 1000)[:20] + f"{micros % 1_000_000:06d}Z"


def _check_file(source: object) -> tuple[str, str, int]:
    if type(source) is not HfL2SourceFile or source.revision != HF_L2_PINNED_REVISION:
        raise HfL2Error("HF_L2_SOURCE_INVALID")
    match = _OBJECT_RE.fullmatch(source.object_name) if isinstance(source.object_name, str) else None
    if match is None or not (isinstance(source.sha256, str) and _SHA_RE.fullmatch(source.sha256)):
        raise HfL2Error("HF_L2_PARTITION_INVALID" if match is None else "HF_L2_SOURCE_INVALID")
    if type(source.byte_length) is not int or source.byte_length <= 0:
        raise HfL2Error("HF_L2_SOURCE_INVALID")
    path = Path(source.path) if isinstance(source.path, (str, Path)) else None
    if path is None or not path.is_file():
        raise HfL2Error("HF_L2_SOURCE_INVALID")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    if size != source.byte_length or digest.hexdigest() != source.sha256:
        raise HfL2Error("HF_L2_DIGEST_MISMATCH")
    table, day, hour = match.groups()
    start_ms = _mt.rfc3339_to_epoch_ms(f"{day}T{hour}:00:00.000000Z")
    if start_ms is None or not 0 <= int(hour) <= 23:
        raise HfL2Error("HF_L2_PARTITION_INVALID")
    return table, f"{day}T{hour}", start_ms


def _read_rows(source: HfL2SourceFile, table: str) -> list[dict]:
    expected, _version = _TABLES[table]
    try:
        data = pq.read_table(Path(source.path))
    except Exception:  # noqa: BLE001 - closed refusal, never echoed
        raise HfL2Error("HF_L2_SCHEMA_INVALID") from None
    if not data.schema.remove_metadata().equals(expected):
        raise HfL2Error("HF_L2_SCHEMA_INVALID")
    return data.to_pylist()


def _row_times(row: dict, start_ms: int) -> tuple[int, int]:
    ev_ms = row["ev_ts"]
    if type(ev_ms) is not int or ev_ms <= 0:
        raise HfL2Error("HF_L2_TIMESTAMP_INVALID")
    recv_ns = recv_seconds_to_ns(row["recv_ts"])
    ev_ns = ev_ms * 1_000_000
    if recv_ns < ev_ns:
        raise HfL2Error("HF_L2_TIMESTAMP_INVALID")
    # The partition hour holds rows RECEIVED in that hour (availability partition).
    if not start_ms * 1_000_000 <= recv_ns < (start_ms + 3_600_000) * 1_000_000:
        raise HfL2Error("HF_L2_PARTITION_INVALID")
    return ev_ns, recv_ns


def _row_identity(row: dict, table: str) -> None:
    if row.get("capture") not in HF_L2_CAPTURES or row.get("source_table") != table:
        raise HfL2Error("HF_L2_IDENTITY_INVALID")
    if not (isinstance(row.get("market"), str) and _MARKET_RE.fullmatch(row["market"])):
        raise HfL2Error("HF_L2_IDENTITY_INVALID")
    if not (isinstance(row.get("asset_id"), str) and _TOKEN_RE.fullmatch(row["asset_id"])):
        raise HfL2Error("HF_L2_IDENTITY_INVALID")
    if type(row.get("source_rowid")) is not int or row["source_rowid"] < 0:
        raise HfL2Error("HF_L2_IDENTITY_INVALID")
    if table == "books" and not (isinstance(row.get("hash"), str) and row["hash"]):
        raise HfL2Error("HF_L2_IDENTITY_INVALID")


def _canonical_row(row: dict, ev_ns: int, recv_ns: int) -> dict:
    """Path-free canonical row content (receive time as exact integer ns)."""
    return {
        "capture": row["capture"], "market": row["market"], "asset_id": row["asset_id"],
        "source_rowid": row["source_rowid"],
        "event_time_ns": ev_ns, "availability_time_ns": recv_ns, "hash": row["hash"],
        "bids": [[lvl["price"], lvl["size"]] for lvl in row["bids"] or []],
        "asks": [[lvl["price"], lvl["size"]] for lvl in row["asks"] or []],
    }


def _reduce_book(state: _ws.MarketBookState, row: dict, seq: int, recv_ns: int) -> tuple[bool, str | None, tuple, tuple]:
    """Apply one snapshot through the native WP169 normaliser and reducer."""
    message = {"event_type": "book", "asset_id": row["asset_id"], "market": row["market"],
               "timestamp": str(row["ev_ts"]), "hash": row["hash"], "bids": row["bids"] or [],
               "asks": row["asks"] or []}
    raw = _mt.make_raw_envelope(
        "WS", "hf-l2:" + HF_L2_PINNED_REVISION[:12], f"row:{row['source_rowid']}",
        ns_to_utc_micros_ceiling(recv_ns), json.dumps(message, separators=(",", ":")).encode(),
        occurrence_sequence=seq)
    observations = _mt.normalize_websocket_message(raw, book_readiness={row["asset_id"]: True})
    results = state.commit(_mt.BookFramePlan(observations=observations, transitions=(), state_json=""))
    if len(results) != 1 or results[0].status not in ("APPLIED", "NO_CHANGE"):
        return False, "BOOK_REFUSED_BY_REDUCER", (), ()
    asset = json.loads(state.snapshot_json())["assets"].get(row["asset_id"])
    if asset is None or asset.get("state") != "READY":
        return False, "BOOK_NOT_READY", (), ()
    bids = tuple((Decimal(p), Decimal(s)) for p, s in asset["bids"])
    asks = tuple((Decimal(p), Decimal(s)) for p, s in asset["asks"])
    if not bids or not asks:
        return False, "BOOK_ONE_SIDED", bids, asks
    return True, None, bids, asks


def describe_files(sources: object) -> tuple[str, tuple[ExternalSourceObject, ...]]:
    """External dataset id over the exact pinned file set (order independent)."""
    if type(sources) not in (list, tuple) or not sources:
        raise HfL2Error("HF_L2_SOURCE_INVALID")
    objects, starts, schemas = [], [], set()
    for source in sources:
        table, partition, start_ms = _check_file(source)
        schemas.add(table)
        starts.append(start_ms)
        objects.append(ExternalSourceObject(source.object_name, source.sha256, source.byte_length,
                                            f"{table}:{partition}"))
    if len({o.object_name for o in objects}) != len(objects):
        raise HfL2Error("HF_L2_DUPLICATE_CONFLICT")
    fingerprint = hashlib.sha256(canonical_json_bytes({
        name: [version, str(_TABLES[name][0])] for name, version in
        ((t, _TABLES[t][1]) for t in sorted(schemas))})).hexdigest()
    result = build_external_dataset_descriptor(
        provider_id=HF_L2_PROVIDER_ID, dataset_name=HF_L2_DATASET_NAME,
        dataset_version=HF_L2_PINNED_REVISION, source_class=HF_L2_SOURCE_CLASS,
        coverage_start=_mt.epoch_ms_to_rfc3339(min(starts)),
        coverage_end=_mt.epoch_ms_to_rfc3339(max(starts) + 3_599_999),
        source_objects=objects, source_schema_fingerprint_sha256=fingerprint,
        source_timestamp_semantics="EV_TS_SOURCE_EVENT_TIME_UTC_MS_DIAGNOSTIC_ONLY",
        receive_timestamp_semantics="RECV_TS_CAPTURE_RECEIVE_TIME_UTC_SECONDS_FLOAT_AVAILABILITY",
        event_types=sorted(schemas), known_gap_policy="SNAPSHOTS_ONLY_CONTINUITY_UNPROVEN",
        quality_tier="THIRD_PARTY_RESEARCH_CAPTURE", importer_id=HF_L2_IMPORTER_ID,
        importer_version=HF_L2_IMPORTER_VERSION, license_id=HF_L2_LICENSE_ID,
        attribution=HF_L2_ATTRIBUTION)
    if not result.is_valid:
        raise HfL2Error("HF_L2_SOURCE_INVALID")
    return result.descriptor.external_dataset_id, result.descriptor.source_objects


def load_hf_l2_file_books(source: HfL2SourceFile) -> tuple[list[tuple[str, dict, int, int]], dict]:
    """Validated canonical book rows of one file and its refusal counts (no reduction)."""
    table, _partition, start_ms = _check_file(source)
    if table != "books":
        raise HfL2Error("HF_L2_PARTITION_INVALID")
    out, counts = [], {}
    for row in _read_rows(source, table):
        _row_identity(row, table)
        ev_ns, recv_ns = _row_times(row, start_ms)
        canonical = _canonical_row(row, ev_ns, recv_ns)
        out.append((hashlib.sha256(canonical_json_bytes(canonical)).hexdigest(), row, ev_ns, recv_ns))
    return out, counts


def reduce_book_rows(rows: list[tuple[str, dict, int, int]]) -> list[HfL2BookEvent]:
    """Native WP169 reduction of canonical-ordered rows, one reducer per token."""
    states: dict[str, _ws.MarketBookState] = {}
    events = []
    for seq, (digest, row, ev_ns, recv_ns) in enumerate(rows):
        state = states.setdefault(row["asset_id"], _ws.MarketBookState([row["asset_id"]]))
        valid, refusal, bids, asks = _reduce_book(state, row, seq, recv_ns)
        events.append(HfL2BookEvent(
            digest, row["market"], row["asset_id"], ev_ns, recv_ns, valid, refusal,
            bids[0][0] if valid else None, asks[0][0] if valid else None,
            bids[0][1] if valid else None, asks[0][1] if valid else None,
            bids if valid else (), asks if valid else ()))
    return events


def order_and_number(rows: list[tuple[str, dict, int, int]]) -> tuple[list[tuple[str, dict, int, int]], int]:
    """Canonical order (receive, event, digest, rowid) with ``digest:ordinal`` identities."""
    rows = sorted(rows, key=lambda r: (r[3], r[2], r[0], r[1]["source_rowid"]))
    seen: dict[str, int] = {}
    rowids: dict[tuple[str, int], str] = {}
    numbered, duplicates = [], 0
    for digest, row, ev_ns, recv_ns in rows:
        key = (row["capture"], row["source_rowid"])
        previous = rowids.get(key)
        if previous is not None and previous != digest:
            raise HfL2Error("HF_L2_DUPLICATE_CONFLICT")
        rowids[key] = digest
        ordinal = seen.get(digest, 0)
        seen[digest] = ordinal + 1
        duplicates += ordinal > 0
        numbered.append((f"{digest}:{ordinal}", row, ev_ns, recv_ns))
    return numbered, duplicates


def market_token_map(events: list) -> tuple[tuple[tuple[str, tuple[str, str]], ...], int]:
    """Exact binary mapping: every token maps to one market (else refused). Markets
    without exactly two observed tokens are excluded and counted, never guessed."""
    by_market: dict[str, set[str]] = {}
    by_token: dict[str, str] = {}
    for event in events:
        market, token = event.market_id, event.asset_id
        if by_token.setdefault(token, market) != market:
            raise HfL2Error("HF_L2_MAPPING_INVALID")
        by_market.setdefault(market, set()).add(token)
    pairs, excluded = [], 0
    for market in sorted(by_market):
        tokens = sorted(by_market[market], key=int)
        if len(tokens) != 2:
            excluded += 1
            continue
        pairs.append((market, (tokens[0], tokens[1])))
    return tuple(pairs), excluded


def count_trades(sources: list[HfL2SourceFile], tokens: dict[str, str]) -> tuple[int, dict[str, int], int]:
    """Validated trade rows per mapped market; trades on unmapped tokens are counted apart."""
    total, per_market, unmapped = 0, {}, 0
    for source in sources:
        table, _partition, start_ms = _check_file(source)
        if table != "trades":
            raise HfL2Error("HF_L2_PARTITION_INVALID")
        for row in _read_rows(source, table):
            _row_identity(row, table)
            _row_times(row, start_ms)
            try:
                price, size = Decimal(row["price"]), Decimal(row["size"])
            except (InvalidOperation, TypeError):
                raise HfL2Error("HF_L2_IDENTITY_INVALID") from None
            if not (0 < price < 1 and size > 0 and row["side"] in ("BUY", "SELL")):
                raise HfL2Error("HF_L2_IDENTITY_INVALID")
            mapped = tokens.get(row["asset_id"])
            if mapped is None:
                unmapped += 1
                continue
            if mapped != row["market"]:
                raise HfL2Error("HF_L2_MAPPING_INVALID")
            total += 1
            per_market[row["market"]] = per_market.get(row["market"], 0) + 1
    return total, per_market, unmapped


@dataclass(frozen=True)
class HfL2TradeEvent:
    """One validated last-trade print (S10-CAP-HF-L2-VALIDATION-01). ``side`` is the
    aggressor side under the native WP168 Nautilus mapping (BUY = buyer aggressor).
    ``duplicate_key`` ignores capture, row id and receive time, so the same print seen
    by two captures collapses (conservative: it can only lower traded volume)."""

    source_row_digest: str
    capture: str
    source_rowid: int
    market_id: str
    asset_id: str
    event_time_ns: int
    availability_time_ns: int
    price: Decimal
    size: Decimal
    side: str

    @property
    def duplicate_key(self) -> tuple:
        return (self.market_id, self.asset_id, self.event_time_ns, self.price, self.size, self.side)


def iter_hf_l2_file_trades(source: HfL2SourceFile) -> list[HfL2TradeEvent]:
    """Validated typed trades of one pinned trade file, same checks as :func:`count_trades`."""
    table, _partition, start_ms = _check_file(source)
    if table != "trades":
        raise HfL2Error("HF_L2_PARTITION_INVALID")
    out = []
    for row in _read_rows(source, table):
        _row_identity(row, table)
        ev_ns, recv_ns = _row_times(row, start_ms)
        try:
            price, size = Decimal(row["price"]), Decimal(row["size"])
        except (InvalidOperation, TypeError):
            raise HfL2Error("HF_L2_IDENTITY_INVALID") from None
        if not (price.is_finite() and size.is_finite() and 0 < price < 1 and size > 0
                and row["side"] in ("BUY", "SELL")):
            raise HfL2Error("HF_L2_IDENTITY_INVALID")
        canonical = {"capture": row["capture"], "market": row["market"], "asset_id": row["asset_id"],
                     "source_rowid": row["source_rowid"], "event_time_ns": ev_ns,
                     "availability_time_ns": recv_ns, "price": row["price"], "size": row["size"],
                     "side": row["side"]}
        out.append(HfL2TradeEvent(hashlib.sha256(canonical_json_bytes(canonical)).hexdigest(), row["capture"],
                                  row["source_rowid"], row["market"], row["asset_id"], ev_ns, recv_ns,
                                  price, size, row["side"]))
    return out


def unique_hf_l2_trades(trades: list[HfL2TradeEvent],
                        tokens: dict[str, str]) -> tuple[list[HfL2TradeEvent], dict[str, int]]:
    """Mapped, de-duplicated trades in (availability, event, digest) order.

    A capture row id seen with two different digests refuses; a token mapped to another
    market refuses; unmapped tokens and cross-capture duplicates are counted, not kept."""
    by_rowid: dict[tuple[str, int], str] = {}
    first: dict[tuple, HfL2TradeEvent] = {}
    counts = {"TRADE_TOKEN_UNMAPPED": 0, "TRADE_DUPLICATE_COLLAPSED": 0}
    for trade in sorted(trades, key=lambda t: (t.availability_time_ns, t.event_time_ns, t.source_row_digest)):
        key = (trade.capture, trade.source_rowid)
        if by_rowid.setdefault(key, trade.source_row_digest) != trade.source_row_digest:
            raise HfL2Error("HF_L2_DUPLICATE_CONFLICT")
        mapped = tokens.get(trade.asset_id)
        if mapped is None:
            counts["TRADE_TOKEN_UNMAPPED"] += 1
            continue
        if mapped != trade.market_id:
            raise HfL2Error("HF_L2_MAPPING_INVALID")
        if trade.duplicate_key in first:
            counts["TRADE_DUPLICATE_COLLAPSED"] += 1
            continue
        first[trade.duplicate_key] = trade
    return list(first.values()), counts


def load_hf_l2_dataset(sources: object) -> HfL2Dataset:
    """Validate the exact pinned file set and reduce every book natively."""
    dataset_id, objects = describe_files(sources)
    books = [s for s in sources if s.object_name.split("/")[2] == "books"]
    trades = [s for s in sources if s.object_name.split("/")[2] == "trades"]
    if not books:
        raise HfL2Error("HF_L2_SOURCE_INVALID")
    rows = []
    for source in books:
        rows.extend(load_hf_l2_file_books(source)[0])
    numbered, duplicates = order_and_number(rows)
    events = reduce_book_rows(numbered)
    pairs, excluded = market_token_map(events)
    trade_total, trade_by_market, unmapped = count_trades(trades, {t: m for m, pair in pairs for t in pair})
    refusals: dict[str, int] = {"MARKET_NOT_BINARY_PAIR": excluded, "TRADE_TOKEN_UNMAPPED": unmapped}
    for event in events:
        if event.refusal:
            refusals[event.refusal] = refusals.get(event.refusal, 0) + 1
    return HfL2Dataset(dataset_id, HF_L2_PINNED_REVISION, objects, tuple(events), pairs, trade_total,
                       tuple(sorted(trade_by_market.items())), tuple(sorted(refusals.items())), duplicates)


# ── Research lineage ─────────────────────────────────────────────────────────


def _member_id(dataset_id: str, instrument: str, digest: str, ev_ns: int, recv_ns: int) -> str:
    preimage = {"hf_l2_research_member.identity_preimage": {
        "source_dataset_kind": HF_L2_SOURCE_DATASET_KIND, "source_external_dataset_id": dataset_id,
        "instrument_id": instrument, "conversion_policy_version": HF_L2_CONVERSION_POLICY_VERSION,
        "source_event_digest": digest, "event_type": "book", "event_time_ns": ev_ns,
        "availability_time_ns": recv_ns}}
    return HF_L2_MEMBER_ID_PREFIX + hashlib.sha256(canonical_json_bytes(preimage)).hexdigest()


def _lineage_id(dataset_id: str, instrument: str, membership: str, members: tuple) -> str:
    preimage = {"hf_l2_research_lineage.identity_preimage": {
        "source_dataset_kind": HF_L2_SOURCE_DATASET_KIND, "source_external_dataset_id": dataset_id,
        "instrument_id": instrument, "conversion_policy_version": HF_L2_CONVERSION_POLICY_VERSION,
        "membership_digest": membership, "member_count": len(members),
        "first_event_time_ns": min(m.event_time_ns for m in members),
        "last_event_time_ns": max(m.event_time_ns for m in members),
        "first_availability_time_ns": min(m.availability_time_ns for m in members),
        "last_availability_time_ns": max(m.availability_time_ns for m in members)}}
    return HF_L2_LINEAGE_ID_PREFIX + hashlib.sha256(canonical_json_bytes(preimage)).hexdigest()


def _lineage_rejected() -> HfL2ResearchLineage:
    return HfL2ResearchLineage(False, "HF_L2_RESEARCH_LINEAGE_REJECTED", ("HF_L2_LINEAGE_INVALID",),
                               None, None, None, None, None, None, None, (), None, None, None, None)


def build_hf_l2_research_lineage(dataset: object, instrument_id: object,
                                 member_event_digests: object) -> HfL2ResearchLineage:
    """Closed lineage over exact valid book events of one mapped instrument. Never raises."""
    try:
        if type(dataset) is not HfL2Dataset or type(instrument_id) is not str:
            raise HfL2Error("HF_L2_LINEAGE_INVALID")
        if type(member_event_digests) not in (list, tuple):
            raise HfL2Error("HF_L2_LINEAGE_INVALID")
        requested = tuple(member_event_digests)
        if (not requested or len(requested) > HF_L2_MAX_LINEAGE_MEMBERS
                or any(type(d) is not str for d in requested) or len(set(requested)) != len(requested)):
            raise HfL2Error("HF_L2_LINEAGE_INVALID")
        if instrument_id not in {t for _m, pair in dataset.market_tokens for t in pair}:
            raise HfL2Error("HF_L2_LINEAGE_INVALID")
        by_digest = {e.source_event_digest: e for e in dataset.books}
        if any(d not in by_digest for d in requested):
            raise HfL2Error("HF_L2_LINEAGE_INVALID")
        wanted = set(requested)
        selected = [e for e in dataset.books if e.source_event_digest in wanted]
        if any(e.asset_id != instrument_id or not e.valid for e in selected):
            raise HfL2Error("HF_L2_LINEAGE_INVALID")
        members = tuple(HfL2ResearchLineageMember(
            _member_id(dataset.external_dataset_id, instrument_id, e.source_event_digest,
                       e.event_time_ns, e.availability_time_ns),
            e.source_event_digest, "book", e.event_time_ns, e.availability_time_ns) for e in selected)
        return _assemble(dataset.external_dataset_id, instrument_id, members)
    except Exception:  # noqa: BLE001 - closed refusal, never echoed
        return _lineage_rejected()


def _assemble(dataset_id: str, instrument: str, members: tuple) -> HfL2ResearchLineage:
    membership = hashlib.sha256(canonical_json_bytes(
        {"source_event_digests": [m.source_event_digest for m in members]})).hexdigest()
    return HfL2ResearchLineage(
        True, "HF_L2_RESEARCH_LINEAGE_BUILT", (), _lineage_id(dataset_id, instrument, membership, members),
        HF_L2_SOURCE_DATASET_KIND, dataset_id, instrument, HF_L2_CONVERSION_POLICY_VERSION, membership,
        len(members), members, min(m.event_time_ns for m in members),
        max(m.event_time_ns for m in members), min(m.availability_time_ns for m in members),
        max(m.availability_time_ns for m in members))


def verify_hf_l2_research_lineage(lineage: object) -> bool:
    """Recompute every member id and the lineage id; any forged field fails."""
    try:
        if type(lineage) is not HfL2ResearchLineage or not lineage.is_valid or not lineage.members:
            return False
        if (lineage.source_dataset_kind != HF_L2_SOURCE_DATASET_KIND
                or lineage.conversion_policy_version != HF_L2_CONVERSION_POLICY_VERSION
                or len(lineage.members) > HF_L2_MAX_LINEAGE_MEMBERS
                or type(lineage.members) is not tuple
                or any(type(m) is not HfL2ResearchLineageMember for m in lineage.members)):
            return False
        order = [(m.availability_time_ns, m.event_time_ns, m.source_event_digest) for m in lineage.members]
        if order != sorted(order) or len({m.source_event_digest for m in lineage.members}) != len(order):
            return False
        for m in lineage.members:
            if m.event_type != "book" or m.member_id != _member_id(
                    lineage.source_external_dataset_id, lineage.instrument_id, m.source_event_digest,
                    m.event_time_ns, m.availability_time_ns):
                return False
        rebuilt = _assemble(lineage.source_external_dataset_id, lineage.instrument_id, lineage.members)
        return rebuilt == lineage
    except Exception:  # noqa: BLE001
        return False
