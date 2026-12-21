"""S10-CAP-HF-L2-RESEARCH-01 R002: pinned HF-L2 adapter (schemas, refusals, WP169, lineage).

Fixtures are tiny Parquet files written with the exact pinned schemas; the real dataset is
never committed.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.data_layer.analytical_research import hf_l2 as H
from src.data_layer.analytical_research import pmxt_v2 as P

T0 = 1794960000  # 2026-11-18T00:00:00Z
MARKET = "0x" + "ab" * 32
MARKET2 = "0x" + "cd" * 32
TOKEN_A, TOKEN_B = "1001", "2002"
TOKEN_C, TOKEN_D = "3003", "4004"


def lv(*pairs):
    return [{"price": p, "size": s} for p, s in pairs]


def book(token, at, bids, asks, *, market=MARKET, rowid, lag=0.05, **over):
    row = {"capture": "crypto", "asks": lv(*asks), "asset_id": token, "bids": lv(*bids),
           "ev_ts": int(round((T0 + at - lag) * 1000)), "hash": f"h{rowid}", "market": market,
           "recv_ts": float(T0 + at), "source_rowid": rowid, "source_table": "books"}
    row.update(over)
    return row


def trade(token, at, *, market=MARKET, rowid, price="0.41", size="5", side="BUY"):
    return {"capture": "crypto", "asset_id": token, "ev_ts": int((T0 + at) * 1000) - 40, "market": market,
            "price": price, "recv_ts": float(T0 + at), "side": side, "size": size, "source_rowid": rowid,
            "source_table": "trades"}


def default_books():
    """Two binary markets. Token A: a crossed snapshot at +88 s, one-sided at +200 s."""
    return [
        book(TOKEN_A, 28, [("0.40", "100")], [("0.42", "10"), ("0.43", "1000")], rowid=1),
        book(TOKEN_B, 28, [("0.58", "10")], [("0.60", "100")], rowid=2),
        book(TOKEN_A, 58, [("0.42", "10"), ("0.41", "1000")], [("0.44", "100"), ("0.45", "1000")], rowid=3),
        book(TOKEN_B, 58, [("0.56", "100")], [("0.58", "10")], rowid=4),
        book(TOKEN_A, 88, [("0.50", "10")], [("0.45", "10")], rowid=5),  # crossed
        book(TOKEN_B, 88, [("0.55", "10")], [("0.57", "10")], rowid=6),
        book(TOKEN_A, 118, [("0.44", "10")], [("0.46", "10")], rowid=7),
        book(TOKEN_B, 118, [("0.54", "10")], [("0.56", "10")], rowid=8),
        book(TOKEN_A, 200, [], [("0.46", "10")], rowid=9),  # one-sided
        book(TOKEN_C, 30, [("0.20", "5")], [("0.22", "5")], market=MARKET2, rowid=10),
        book(TOKEN_D, 31, [("0.78", "5")], [("0.80", "5")], market=MARKET2, rowid=11),
    ]


def write(tmp_path: Path, rows, table="books", day="2026-11-18", hour="00", schema=None,
          root_name="root") -> H.HfL2SourceFile:
    name = f"data/crypto_updown/{table}/{day}/{hour}.parquet"
    path = tmp_path / root_name / H.HF_L2_PINNED_REVISION / name
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=schema or (
        H.HF_L2_BOOK_SCHEMA if table == "books" else H.HF_L2_TRADE_SCHEMA)), path)
    data = path.read_bytes()
    return H.HfL2SourceFile(path, name, hashlib.sha256(data).hexdigest(), len(data))


def sources(tmp_path, books=None, trades=None, root_name="root"):
    out = [write(tmp_path, books if books is not None else default_books(), root_name=root_name)]
    out.append(write(tmp_path, trades if trades is not None else [trade(TOKEN_A, 40, rowid=1)],
                     table="trades", root_name=root_name))
    return out


def dataset(tmp_path, **kwargs):
    return H.load_hf_l2_dataset(sources(tmp_path, **kwargs))


def refusal(fn):
    with pytest.raises(H.HfL2Error) as info:
        fn()
    return info.value.code


def test_hf_l2_validated_adapter(tmp_path) -> None:
    ds = dataset(tmp_path)
    # Exact binary mapping and native WP169 reduction.
    assert ds.market_tokens == ((MARKET, (TOKEN_A, TOKEN_B)), (MARKET2, (TOKEN_C, TOKEN_D)))
    assert ds.trade_rows == 1 and ds.continuity == "UNPROVEN_SNAPSHOTS_ONLY"
    a_events = [e for e in ds.books if e.asset_id == TOKEN_A]
    assert [e.valid for e in a_events] == [True, True, False, True, False]
    assert a_events[2].refusal == "BOOK_REFUSED_BY_REDUCER"  # crossed book gaps the token
    assert a_events[4].refusal == "BOOK_ONE_SIDED"
    assert a_events[2].best_bid is None and a_events[2].bids == ()  # nothing carried past it
    assert a_events[0].best_bid == Decimal("0.40") and a_events[0].best_ask == Decimal("0.42")
    assert a_events[0].bid_size == 100 and a_events[0].ask_size == 10
    # Receive time is availability, exact integer ns; event time is diagnostic.
    assert a_events[0].availability_time_ns == (T0 + 28) * 1_000_000_000
    assert a_events[0].event_time_ns == (T0 + 28) * 1_000_000_000 - 50_000_000
    assert dict(ds.refusals)["BOOK_REFUSED_BY_REDUCER"] == 1
    # WP167 keeps rejecting HF bytes as PMXT.
    src = sources(tmp_path / "p")[0]
    pm = P.validate_and_describe_pmxt_v2_archive(
        [P.PmxtV2SourceFile(path=src.path, object_name=src.object_name, partition_identity="x")],
        quality_tier="RESEARCH", known_gap_policy="DECLARED", license_id="CC-BY-4.0", attribution="x")
    assert not pm.is_valid and pm.error_codes == ("EXTERNAL_SOURCE_SCHEMA_INVALID",)

    # Negative matrix: every refusal is closed and coded.
    def load(books=None, trades=None, mutate=None, sub="n"):
        files = sources(tmp_path / sub, books=books, trades=trades)
        if mutate:
            files = mutate(files)
        return H.load_hf_l2_dataset(files)

    rows = default_books()
    extra = pa.schema(list(H.HF_L2_BOOK_SCHEMA) + [pa.field("extra", pa.int64())])
    assert refusal(lambda: H.load_hf_l2_dataset(
        [write(tmp_path / "s", [dict(r, extra=1) for r in rows], schema=extra)])) == "HF_L2_SCHEMA_INVALID"
    assert refusal(lambda: load([dict(rows[0], asset_id=None)] + rows[1:], sub="n1")) == "HF_L2_IDENTITY_INVALID"
    assert refusal(lambda: load([dict(rows[0], capture="other")] + rows[1:], sub="n2")) == "HF_L2_IDENTITY_INVALID"
    assert refusal(lambda: load([dict(rows[0], ev_ts=(T0 + 29) * 1000)] + rows[1:], sub="n3")) == "HF_L2_TIMESTAMP_INVALID"
    assert refusal(lambda: load([dict(rows[0], recv_ts=math.nan)] + rows[1:], sub="n4")) == "HF_L2_TIMESTAMP_INVALID"
    assert refusal(lambda: load([dict(rows[0], recv_ts=float(T0 + 3600), ev_ts=(T0 + 3599) * 1000)] + rows[1:],
                                sub="n5")) == "HF_L2_PARTITION_INVALID"
    assert refusal(lambda: load(mutate=lambda f: [replace(f[0], sha256="0" * 64), f[1]], sub="n6")) == "HF_L2_DIGEST_MISMATCH"
    assert refusal(lambda: load(mutate=lambda f: [replace(f[0], byte_length=f[0].byte_length + 1), f[1]],
                                sub="n7")) == "HF_L2_DIGEST_MISMATCH"
    assert refusal(lambda: load(mutate=lambda f: [replace(f[0], revision="0" * 40), f[1]], sub="n8")) == "HF_L2_SOURCE_INVALID"
    assert refusal(lambda: load(mutate=lambda f: [replace(f[0], object_name="data/x/books/2026-11-18/00.parquet"), f[1]],
                                sub="n9")) == "HF_L2_PARTITION_INVALID"
    assert refusal(lambda: load([dict(rows[0], market=MARKET2)] + rows[1:], sub="n10")) == "HF_L2_MAPPING_INVALID"
    assert refusal(lambda: load(rows + [dict(rows[1], hash="other")], sub="n11")) == "HF_L2_DUPLICATE_CONFLICT"
    assert refusal(lambda: load(trades=[trade(TOKEN_A, 40, rowid=1, market=MARKET2)], sub="n12")) == "HF_L2_MAPPING_INVALID"
    assert refusal(lambda: load(trades=[trade(TOKEN_A, 40, rowid=1, price="1.5")], sub="n13")) == "HF_L2_IDENTITY_INVALID"
    assert refusal(lambda: H.describe_files([])) == "HF_L2_SOURCE_INVALID"
    # A market with one observed token is excluded and counted, never guessed.
    single = load(rows + [book("5005", 40, [("0.1", "1")], [("0.2", "1")], market="0x" + "ef" * 32, rowid=12)], sub="n14")
    assert dict(single.refusals)["MARKET_NOT_BINARY_PAIR"] == 1 and len(single.market_tokens) == 2
    # Byte-identical duplicates keep distinct digest:ordinal identities.
    dup = load(rows + [dict(rows[0])], sub="n15")
    assert dup.duplicate_rows == 1


def test_hf_l2_receive_time_and_lineage_identity(tmp_path) -> None:
    assert H.recv_seconds_to_ns(1794960000.4266090) == 1794960000426609000
    assert H.recv_seconds_to_ns(1794960000.5361204) == 1794960000536120400
    for bad in (0.0, -1.0, math.inf, math.nan, 5, "1.0", True):
        assert refusal(lambda bad=bad: H.recv_seconds_to_ns(bad)) == "HF_L2_TIMESTAMP_INVALID"
    assert H.ns_to_utc_micros_ceiling(1794960000426609001) == "2026-11-18T00:00:00.426610Z"
    assert H.ns_to_utc_micros_ceiling(1794960000000000000) == "2026-11-18T00:00:00.000000Z"

    ds = dataset(tmp_path)
    a_valid = [e.source_event_digest for e in ds.books if e.asset_id == TOKEN_A and e.valid]
    lin = H.build_hf_l2_research_lineage(ds, TOKEN_A, list(reversed(a_valid)))
    assert lin.is_valid and lin.member_count == 3 and H.verify_hf_l2_research_lineage(lin)
    assert [m.source_event_digest for m in lin.members] == a_valid  # canonical, not caller order
    assert lin.lineage_id.startswith("hfl2researchlineage:sha256:")
    assert all(m.member_id.startswith("externalmember:sha256:") for m in lin.members)
    # Paths and file order never enter an identity.
    moved = sources(tmp_path, root_name="elsewhere")
    again = H.build_hf_l2_research_lineage(H.load_hf_l2_dataset(list(reversed(moved))), TOKEN_A, a_valid)
    assert again.lineage_id == lin.lineage_id and again.members == lin.members
    # A changed byte changes the dataset identity and therefore every id.
    changed = default_books()
    changed[-1] = dict(changed[-1], hash="changed")
    other = H.build_hf_l2_research_lineage(dataset(tmp_path / "c", books=changed), TOKEN_A, a_valid)
    assert other.is_valid and other.lineage_id != lin.lineage_id
    # Refusals: empty, duplicate, foreign token, invalid snapshot, unknown digest, over limit.
    invalid = next(e.source_event_digest for e in ds.books if e.asset_id == TOKEN_A and not e.valid)
    for bad in ([], a_valid + a_valid[:1], ["x"], a_valid + [invalid], ["0" * 64 + ":0"],
                [f"{i}" for i in range(H.HF_L2_MAX_LINEAGE_MEMBERS + 1)]):
        assert not H.build_hf_l2_research_lineage(ds, TOKEN_A, bad).is_valid
    b_valid = [e.source_event_digest for e in ds.books if e.asset_id == TOKEN_B]
    assert not H.build_hf_l2_research_lineage(ds, TOKEN_A, b_valid).is_valid
    assert not H.build_hf_l2_research_lineage(ds, "9999", a_valid).is_valid
    assert not H.build_hf_l2_research_lineage({"books": []}, TOKEN_A, a_valid).is_valid
    # Forged fields never verify.
    assert not H.verify_hf_l2_research_lineage(replace(lin, instrument_id=TOKEN_B))
    assert not H.verify_hf_l2_research_lineage(replace(lin, members=lin.members[:2]))
    assert not H.verify_hf_l2_research_lineage(replace(lin, members=(replace(lin.members[0], availability_time_ns=1),)
                                                       + lin.members[1:]))
    assert not H.verify_hf_l2_research_lineage(replace(lin, source_dataset_kind="WP167_EXTERNAL_DATASET_DESCRIPTOR"))


def test_hf_l2_adapter_has_no_transport() -> None:
    text = Path(H.__file__).read_text(encoding="utf-8")
    for token in ("import socket", "import urllib", "import requests", "httpx", "subprocess", "time.sleep",
                  "http://", "https://"):
        assert token not in text, token
