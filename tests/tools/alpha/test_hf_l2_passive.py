"""S10-CAP-HF-L2-VALIDATION-01 R001-R005: typed HF trades and the passive-quote counterfactual.

Fixtures are tiny Parquet files in the owner-private layout or hand-built events; the real
dataset never enters the repository.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

import pytest

import tools.alpha.run_hf_l2_passive as P
import tools.alpha.run_hf_l2_research as RR
from src.data_layer.analytical_research import hf_l2 as H
from tests.data_layer.test_hf_l2 import MARKET, T0, TOKEN_A, TOKEN_B, book, refusal, trade, write

S = 1_000_000_000
BASE = T0 * S


# ── Hand-built events ───────────────────────────────────────────────────────


def ev(at, bid="0.40", ask="0.42", *, valid=True, lag=0.05, token=TOKEN_A, bids=None, asks=None):
    recv = BASE + int(at * S)
    bids = bids or ((D(bid), D(100)),)
    asks = asks or ((D(ask), D(10)),)
    return H.HfL2BookEvent(f"b{token}:{at}", MARKET, token, recv - int(lag * S), recv, valid, None if valid else "X",
                           bids[0][0] if valid else None, asks[0][0] if valid else None,
                           bids[0][1] if valid else None, asks[0][1] if valid else None,
                           bids if valid else (), asks if valid else ())


def tr(at, price="0.39", size="12", side="SELL", *, ev_at=None, token=TOKEN_A, capture="crypto", rowid=None):
    recv = BASE + int(at * S)
    event = BASE + int((at if ev_at is None else ev_at) * S) - (0 if ev_at is not None else 40_000_000)
    return H.HfL2TradeEvent(f"t{token}:{at}:{price}:{size}:{side}:{capture}", capture, rowid or int(at * 1000),
                            MARKET, token, event, recv, D(price), D(size), side)


def timeline(events):
    return ([e.availability_time_ns for e in events], events)


def trades(rows):
    rows = sorted(rows, key=lambda r: r.availability_time_ns)
    return ([r.availability_time_ns for r in rows], rows)


DENSE = [ev(28 + 2 * i) for i in range(10)]  # fresh every 2 s from 28 s to 46 s
T30 = BASE + 30 * S


def sim(books=DENSE, prints=(), q=D(10), latency=P.LAT_PRIMARY, bid=D("0.40")):
    return P.simulate(timeline(list(books)), trades(list(prints)), T30, bid, q, latency)


# ── Fixture root (PR306 layout) ──────────────────────────────────────────────


def e2e_books():
    rows, rowid = [], 1
    for i in range(22):  # 28 s .. 70 s every 2 s
        at = 28 + 2 * i
        bid, ask = ("0.40", "0.42") if at < 50 else ("0.43", "0.45")
        rows.append(book(TOKEN_A, at, [(bid, "100")], [(ask, "10")], rowid=rowid))
        rows.append(book(TOKEN_B, at, [(str(1 - D(ask)), "10")], [(str(1 - D(bid)), "100")], rowid=rowid + 1))
        rowid += 2
    return rows


def make_root(tmp_path: Path, *, day="2026-11-18", prints=None) -> tuple[Path, Path, str]:
    root = tmp_path / "root"
    files = [write(tmp_path, e2e_books(), day=day, root_name="root/raw"),
             write(tmp_path, prints if prints is not None else [trade(TOKEN_A, 33, rowid=1, price="0.39", size="12", side="SELL")],
                   table="trades", day=day, root_name="root/raw")]
    (root / "receipts").mkdir(parents=True)
    plan = {"schema_id": RR.PLAN_SCHEMA, "source": {"id": "huggingface:ithiria894/polymarket-l2-orderbook@"
                                                    + H.HF_L2_PINNED_REVISION},
            "files": [{"path": f.object_name, "sha256": f.sha256, "bytes": f.byte_length} for f in files]}
    plan_path = root / "receipts" / "ACQUISITION_PLAN.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    protocol = tmp_path / "VALIDATION_PROTOCOL.json"
    protocol.write_text(json.dumps({"schema_id": P.PROTOCOL_SCHEMA, "version": 1, "predecessor": {
        "prior_plan_sha256": hashlib.sha256(plan_path.read_bytes()).hexdigest()}}), encoding="utf-8")
    return root, protocol, hashlib.sha256(protocol.read_bytes()).hexdigest()


def run(capsys, *argv) -> tuple[int, dict]:
    code = P.main(list(argv))
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def run_args(tmp_path, root, protocol, sha, name="a", *extra):
    return ("run", "--data-root", str(root), "--protocol", str(protocol), "--protocol-sha256", sha,
            "--out", str(tmp_path / f"{name}.json"), "--attempts", str(tmp_path / f"{name}.jsonl"), *extra)


# ── R001 ─────────────────────────────────────────────────────────────────────


def test_hf_l2_passive_frozen_inputs(tmp_path, capsys) -> None:
    # The frozen model is the PR306 signal plus one fixed passive rule; nothing is a parameter.
    assert (RR.GRID_NS, RR.HORIZON_NS, RR.FRESH_NS, RR.THRESHOLD) == (30 * S, 30 * S, 5 * S, D("0.5"))
    assert (P.Q_PRIMARY, P.Q_STRESS, P.LAT_PRIMARY, P.LAT_STRESS, P.EXPIRY_NS) == (D(10), D(100), S, 5 * S, 10 * S)
    assert P.FEES == (D(0), D("0.005"), D("0.01"), D("0.03")) and P.ADVERSE == (D(0), D("0.01"), D("0.03"))
    assert (P.MIN_FILLED, P.MIN_HOURS, P.SIDE_MIN_CHECKED, P.SIDE_MIN_RATIO) == (100, 24, 1000, D("0.95"))
    assert P.WINDOWS == {"development": ("2026-11-18", "2026-11-19"), "challenge": ("2026-11-20", "2026-11-21")}
    root, protocol, sha = make_root(tmp_path)
    code, out = run(capsys, *run_args(tmp_path, root, protocol, sha))
    assert code == 0 and out["verdict"] == "INCONCLUSIVE"
    report = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert report["protocol_sha256"] == sha and report["role"] == "development" and report["files"] == 2
    assert report["tool_sha256"] == hashlib.sha256(Path(P.__file__).read_bytes()).hexdigest()
    assert report["adapter_sha256"] == hashlib.sha256(Path(H.__file__).read_bytes()).hexdigest()
    assert str(tmp_path) not in (tmp_path / "a.json").read_text(encoding="utf-8")
    # A changed protocol digest, schema or plan digest refuses before any byte is read.
    assert run(capsys, *run_args(tmp_path, root, protocol, "0" * 64)) == (1, {"status": "REFUSED", "code": "PROTOCOL_DIGEST_MISMATCH"})
    good = protocol.read_bytes()
    protocol.write_text(json.dumps({"schema_id": "other", "version": 1}), encoding="utf-8")
    bad = hashlib.sha256(protocol.read_bytes()).hexdigest()
    assert run(capsys, *run_args(tmp_path, root, protocol, bad)) == (1, {"status": "REFUSED", "code": "PROTOCOL_INVALID"})
    protocol.write_bytes(good)
    plan = root / "receipts" / "ACQUISITION_PLAN.json"
    plan.write_text(plan.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert run(capsys, *run_args(tmp_path, root, protocol, sha)) == (1, {"status": "REFUSED", "code": "PLAN_DIGEST_MISMATCH"})
    # Challenge-window bytes cannot enter a development run, and never a challenge run without clearance.
    other = tmp_path / "ch"
    other.mkdir()
    root2, protocol2, sha2 = make_root(other, day="2026-11-20")
    assert run(capsys, *run_args(other, root2, protocol2, sha2)) == (1, {"status": "REFUSED", "code": "FILE_OUTSIDE_ROLE_WINDOW"})
    assert run(capsys, *run_args(other, root2, protocol2, sha2, "b", "--role", "challenge")) == (
        1, {"status": "REFUSED", "code": "CHALLENGE_LOCKED"})


# ── R002 ─────────────────────────────────────────────────────────────────────


def test_hf_l2_trade_evidence(tmp_path) -> None:
    rows = [trade(TOKEN_A, 40, rowid=1, price="0.39", size="12", side="SELL"), trade(TOKEN_B, 41, rowid=2)]
    source = write(tmp_path, rows, table="trades")
    out = H.iter_hf_l2_file_trades(source)
    first = out[0]
    assert (first.price, first.size, first.side, first.market_id, first.asset_id) == (D("0.39"), D(12), "SELL", MARKET, TOKEN_A)
    assert first.availability_time_ns == (T0 + 40) * S and first.event_time_ns == first.availability_time_ns - 40_000_000
    assert len(first.source_row_digest) == 64 and first.source_row_digest != out[1].source_row_digest
    assert H.iter_hf_l2_file_trades(source) == out  # deterministic
    # Same checks as PR306 count_trades, which is unchanged.
    assert H.count_trades([source], {TOKEN_A: MARKET, TOKEN_B: MARKET}) == (2, {MARKET: 2}, 0)
    bad = [dict(rows[0], price="1"), dict(rows[0], price="0"), dict(rows[0], size="0"), dict(rows[0], size="-1"),
           dict(rows[0], side="X"), dict(rows[0], price="NaN"), dict(rows[0], market=None), dict(rows[0], capture="other")]
    for i, row in enumerate(bad):
        assert refusal(lambda: H.iter_hf_l2_file_trades(write(tmp_path / f"b{i}", [row], table="trades"))) == "HF_L2_IDENTITY_INVALID"
    assert refusal(lambda: H.iter_hf_l2_file_trades(write(tmp_path / "n", [dict(rows[0], recv_ts=math.inf)], table="trades"))) == "HF_L2_TIMESTAMP_INVALID"
    late = dict(rows[0], ev_ts=(T0 + 50) * 1000)  # received before its event time
    assert refusal(lambda: H.iter_hf_l2_file_trades(write(tmp_path / "l", [late], table="trades"))) == "HF_L2_TIMESTAMP_INVALID"
    assert refusal(lambda: H.iter_hf_l2_file_trades(write(tmp_path / "p", rows, table="trades", hour="01"))) == "HF_L2_PARTITION_INVALID"
    assert refusal(lambda: H.iter_hf_l2_file_trades(write(tmp_path / "s", [book(TOKEN_A, 40, [("0.4", "1")], [("0.5", "1")], rowid=1)]))) == "HF_L2_PARTITION_INVALID"
    assert refusal(lambda: H.iter_hf_l2_file_trades(replace(source, sha256="0" * 64))) == "HF_L2_DIGEST_MISMATCH"
    # Duplicates: the same print in two captures collapses; a row-id conflict or a foreign market refuses.
    a, twin = tr(33), replace(tr(33), capture="crypto_b", source_rowid=7, source_row_digest="other",
                             availability_time_ns=tr(33).availability_time_ns + 5)
    kept, counts = H.unique_hf_l2_trades([twin, a, tr(34, token="9999")], {TOKEN_A: MARKET})
    assert kept == [a] and counts == {"TRADE_TOKEN_UNMAPPED": 1, "TRADE_DUPLICATE_COLLAPSED": 1}
    with pytest.raises(H.HfL2Error) as info:
        H.unique_hf_l2_trades([a, replace(a, source_row_digest="x")], {TOKEN_A: MARKET})
    assert info.value.code == "HF_L2_DUPLICATE_CONFLICT"
    with pytest.raises(H.HfL2Error) as info:
        H.unique_hf_l2_trades([a], {TOKEN_A: "0x" + "ee" * 32})
    assert info.value.code == "HF_L2_MAPPING_INVALID"
    # Aggressor-side semantics are checked against the causal fresh book, never guessed.
    tl = {TOKEN_A: timeline(DENSE)}
    good = [tr(31, "0.40", side="SELL"), tr(33, "0.42", side="BUY"), tr(35, "0.41"), tr(37, "0.42", side="SELL")]
    check = P.side_semantics(tl, {TOKEN_A: trades(good)})
    assert (check["consistent"], check["inverse"], check["inside_spread_ambiguous"]) == (2, 1, 1)
    assert check["status"] == "FILLS_UNVERIFIABLE"  # fewer than 1000 classified prints
    many = [tr(29 + i * 0.01, "0.40", side="SELL") for i in range(1000)]
    assert P.side_semantics(tl, {TOKEN_A: trades(many)})["status"] == "VERIFIED"
    flipped = [replace(t, side="BUY") for t in many]
    assert P.side_semantics(tl, {TOKEN_A: trades(flipped)})["status"] == "FILLS_UNVERIFIABLE"


# ── R003 ─────────────────────────────────────────────────────────────────────


def test_hf_l2_passive_counterfactual() -> None:
    assert sim(prints=[tr(33)])["outcome"] == "FILLED"
    assert sim(prints=[tr(33, size="4"), tr(35, size="6")])["outcome"] == "FILLED"  # cumulative unique quantity
    assert sim(prints=[tr(33, size="4")])["outcome"] == "PARTIAL"  # insufficient volume
    assert sim()["outcome"] == "NOT_FILLED"
    # Same-price touch, buyer aggressor, other token, outside the window or future receipt never count.
    for bad in (tr(33, "0.40"), tr(33, side="BUY"), tr(33, token=TOKEN_B), tr(30.5), tr(40.5),
                tr(33, ev_at=30.5),  # event before placement, received after
                tr(40.2, ev_at=39)):  # event inside, received after expiry
        assert sim(prints=[bad])["outcome"] == "NOT_FILLED", bad
    # 5 s latency: a print at 33 s precedes placement.
    assert sim(prints=[tr(33)], latency=P.LAT_STRESS)["outcome"] == "NOT_FILLED"
    assert sim(prints=[tr(36)], latency=P.LAT_STRESS)["outcome"] == "FILLED"
    # Marketable or stale placement: no entry. Gap or invalid snapshot inside the window: uncertain.
    crossed = [ev(28), ev(30.5, "0.38", "0.40")] + DENSE[2:]
    assert sim(crossed, prints=[tr(33)])["outcome"] == "NO_PLACEMENT"
    assert sim([ev(24)], prints=[tr(33)])["outcome"] == "NO_PLACEMENT"
    gap = [e for e in DENSE if not 32 <= (e.availability_time_ns - BASE) / S <= 38]
    assert sim(gap, prints=[tr(33)])["outcome"] == "UNCERTAIN"
    invalid = DENSE[:4] + [ev(35, valid=False)] + DENSE[4:]
    assert sim(invalid, prints=[tr(33)])["outcome"] == "UNCERTAIN"
    assert sim([ev(28), ev(32), ev(36, lag=6)] + DENSE[5:], prints=[tr(33)])["outcome"] == "UNCERTAIN"  # lagged receipt
    # Expiry: books stop before t+10 s -> not continuously observed.
    assert sim(DENSE[:4], prints=[tr(33)])["outcome"] == "UNCERTAIN"  # last fresh until 38.95 s
    assert sim(DENSE[:5], prints=[tr(33)])["outcome"] == "FILLED"  # 36 s snapshot fresh until 40.95 s
    assert sim(prints=[tr(33)], q=D(100))["outcome"] == "PARTIAL"  # capacity stress
    # Money: entry at the quote price, never the trade price; missing exit and short depth value residuals at 0.
    exit_state = ev(60, "0.43", "0.45", bids=((D("0.43"), D(6)), (D("0.41"), D(10))))
    bid = D("0.40")
    assert P.pnl(D(10), bid, exit_state, D(0), D(0)) == D(6) * D("0.43") + D(4) * D("0.41") - D(4)
    assert P.pnl(D(10), bid, None, D(0), D(0)) == D(-4)
    assert P.pnl(D(20), bid, exit_state, D(0), D(0)) == D(6) * D("0.43") + D(10) * D("0.41") - D(8)
    floor = ev(60, bids=((D("0.02"), D(100)),))
    assert P.pnl(D(10), bid, floor, D("0.03"), D(0)) == D(-4)  # adverse exit floored at 0
    assert P.pnl(D(10), bid, exit_state, D(0), D("0.01")) == P.pnl(D(10), bid, exit_state, D(0), D(0)) - D("0.1")
    up, down = ev(60, "0.45", "0.47"), ev(60, "0.35", "0.37")
    assert P.attempt_pnl("FILLED", D(10), D(10), bid, up, D(0), D(0)) == D("0.5")
    assert P.attempt_pnl("PARTIAL", D(4), D(10), bid, up, D(0), D(0)) == 0  # worst of 0, +0.2, +0.5
    assert P.attempt_pnl("PARTIAL", D(4), D(10), bid, down, D(0), D(0)) == D("-0.5")
    assert P.attempt_pnl("UNCERTAIN", D(0), D(10), bid, None, D(0), D(0)) == D(-4)
    assert P.attempt_pnl("NOT_FILLED", D(0), D(10), bid, down, D(0), D("0.03")) == 0
    assert P.attempt_pnl("NO_PLACEMENT", D(0), D(10), bid, None, D(0), D(0)) == 0
    # Aligned taker comparator walks displayed asks; short entry depth is excluded, not guessed.
    assert P.taker_comparator(ev(30), up, D(10)) == D("0.3")
    assert P.taker_comparator(ev(30, asks=((D("0.42"), D(5)),)), up, D(10)) is None


# ── R004 ─────────────────────────────────────────────────────────────────────


def _report(gross="5", filled=150, hours=30, lb=0.001, adverse="1", lat="0", side="VERIFIED"):
    return {"side_semantics": {"status": side}, "latency_5s": {"gross_total_usdc": lat},
            "primary": {"gross_total_usdc": gross, "filled": filled, "filled_hours": hours,
                        "hour_clustered": {"one_sided_lb95": lb}, "fee_adverse_grid": {"0.01|0.005": {"total_usdc": adverse}}}}


def test_hf_l2_passive_challenge_gate(tmp_path, capsys) -> None:
    assert P.verdict(_report(), True)[0] == "DEVELOPMENT_CLEARED"
    for change in ({"gross": "-1"}, {"lb": -0.001}, {"lb": None}, {"adverse": "0"}, {"lat": "-0.01"}):
        name, checks = P.verdict(_report(**change), True)
        assert name == "NO_ECONOMIC_CLEARANCE" and not all(checks.values()), change
    assert P.verdict(_report(side="FILLS_UNVERIFIABLE"), True)[0] == "INCONCLUSIVE"
    assert P.verdict(_report(), False)[0] == "INCONCLUSIVE"
    assert P.verdict(_report(filled=99), True)[0] == "INCONCLUSIVE"
    assert P.verdict(_report(hours=23), True)[0] == "INCONCLUSIVE"
    assert P.verdict(_report(gross="-1", filled=10), True)[0] == "NO_ECONOMIC_CLEARANCE"
    # The challenge stays locked after any development verdict other than clearance.
    result = tmp_path / "dev.json"
    for verdict, code in (("NO_ECONOMIC_CLEARANCE", 1), ("INCONCLUSIVE", 1), ("DEVELOPMENT_CLEARED", 0)):
        result.write_text(json.dumps({"role": "development", "verdict": verdict}), encoding="utf-8")
        assert run(capsys, "gate", "--result", str(result))[0] == code
    result.write_text(json.dumps({"role": "challenge", "verdict": "DEVELOPMENT_CLEARED"}), encoding="utf-8")
    assert run(capsys, "gate", "--result", str(result)) == (1, {"challenge": "LOCKED", "reason": "DEVELOPMENT_CLEARED"})
    assert run(capsys, "gate", "--result", str(tmp_path / "missing.json"))[0] == 1
    other = tmp_path / "ch"
    other.mkdir()
    root, protocol, sha = make_root(other, day="2026-11-20")
    result.write_text(json.dumps({"role": "development", "verdict": "NO_ECONOMIC_CLEARANCE"}), encoding="utf-8")
    assert run(capsys, *run_args(other, root, protocol, sha, "c", "--role", "challenge", "--cleared-result", str(result))) == (
        1, {"status": "REFUSED", "code": "CHALLENGE_LOCKED"})
    assert not (other / "c.json").exists() and not (other / "c.jsonl").exists()


# ── R005 ─────────────────────────────────────────────────────────────────────


def test_hf_l2_passive_validation_replay(tmp_path, capsys) -> None:
    root, protocol, sha = make_root(tmp_path)
    outs = []
    for workers, name in ((1, "a"), (2, "b")):
        assert run(capsys, *run_args(tmp_path, root, protocol, sha, name, "--workers", str(workers)))[0] == 0
        outs.append(((tmp_path / f"{name}.json").read_bytes(), (tmp_path / f"{name}.jsonl").read_bytes()))
    assert outs[0] == outs[1]  # cold replay byte-identical, independent of workers
    report = json.loads(outs[0][0])
    primary = report["primary"]
    # Two signal attempts (t=30 s filled, t=60 s no fill): the no-fill zero stays in the denominator.
    assert report["attempts"] == 2 and primary["outcomes"] == {"FILLED": 1, "NOT_FILLED": 1}
    assert primary["gross_total_usdc"] == "0.30" and primary["all_attempt_gross_per_intended_share"] == "0.01500000"
    assert primary["per_modeled_filled_share"] == "0.03000000" and primary["fill_ratio_all_attempts"] == 0.5
    assert primary["fee_adverse_grid"]["0|0.03"]["total_usdc"] == "0.00"  # unknown fees: sensitivity only
    assert primary["break_even_fee_per_filled_share"] == "0.03000000"
    assert report["capacity_100"]["outcomes"] == {"NOT_FILLED": 1, "PARTIAL": 1}
    assert report["side_semantics"]["status"] == "FILLS_UNVERIFIABLE" and report["verdict"] == "INCONCLUSIVE"
    assert report["fees"].startswith("UNKNOWN") and report["no_execution_authority"] is True
    assert report["attempts_evidence_sha256"] == hashlib.sha256(outs[0][1]).hexdigest()
    lines = [json.loads(x) for x in outs[0][1].decode().splitlines()]
    assert all(r["decision_digests"] and r["primary"]["outcome"] for r in lines)
    assert lines[0]["primary"]["trades"] and str(tmp_path) not in outs[0][1].decode()
    # Unchanged PR306 baseline: the prior diagnostic on the same dataset is untouched by this package.
    dataset = RR.load_dataset(RR.sources_from_plan(root), 1)
    assert RR.diagnostic(dataset)[0]["verdict"] == "INADEQUATE_DATA"
    # Zero trades: every attempt is a zero, never dropped from the denominator.
    empty = tmp_path / "e"
    empty.mkdir()
    root2, protocol2, sha2 = make_root(empty, prints=[trade(TOKEN_B, 61, rowid=9, price="0.5", size="1")])
    assert run(capsys, *run_args(empty, root2, protocol2, sha2))[0] == 0
    zero = json.loads((empty / "a.json").read_text(encoding="utf-8"))["primary"]
    assert zero["outcomes"] == {"NOT_FILLED": 2} and zero["gross_total_usdc"] == "0" and zero["filled"] == 0
    assert zero["break_even_fee_per_filled_share"] == "0"
    # No transport anywhere in the new tool.
    tree = ast.parse(Path(P.__file__).read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not names & {"socket", "http", "urllib", "requests", "httpx", "aiohttp", "subprocess"}
