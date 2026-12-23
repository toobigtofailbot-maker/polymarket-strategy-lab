"""S10-CAP-HF-L2-RESEARCH-01 R001/R004/R005: offline HF-L2 research tool.

Fixture roots mirror the owner-private layout (receipts + raw/<revision>/<object>); the real
dataset never enters the repository.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import random
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

import tools.alpha.run_hf_l2_research as T
from src.data_layer.analytical_research import hf_l2 as H
from tests.data_layer.test_hf_l2 import MARKET, MARKET2, TOKEN_A, TOKEN_B, TOKEN_C, TOKEN_D, book, default_books, refusal, trade, write

TOOL = Path(T.__file__)


def make_root(tmp_path: Path, books=None) -> Path:
    root = tmp_path / "root"
    files = [write(tmp_path, books if books is not None else default_books(), root_name="root/raw"),
             write(tmp_path, [trade(TOKEN_A, 40, rowid=1)], table="trades", root_name="root/raw")]
    (root / "receipts").mkdir(parents=True)
    plan = {"schema_id": T.PLAN_SCHEMA, "source": {"id": "huggingface:ithiria894/polymarket-l2-orderbook@"
                                                   + H.HF_L2_PINNED_REVISION},
            "files": [{"path": f.object_name, "sha256": f.sha256, "bytes": f.byte_length} for f in files]}
    (root / "receipts" / "ACQUISITION_PLAN.json").write_text(json.dumps(plan), encoding="utf-8")
    (root / "receipts" / "DEVELOPMENT_PROTOCOL.json").write_text(
        json.dumps({"schema_id": T.PROTOCOL_SCHEMA, "version": 1}), encoding="utf-8")
    return root


def run(capsys, *argv) -> tuple[int, dict]:
    code = T.main(list(argv))
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_hf_l2_data_custody(tmp_path, capsys) -> None:
    root = make_root(tmp_path)
    code, out = run(capsys, "verify", "--root", str(root))
    assert code == 0 and out["status"] == "VERIFIED" and out["files"] == 2
    assert out["external_dataset_id"].startswith("externaldataset:sha256:") and str(root) not in json.dumps(out)
    # A tampered byte, a missing file, an unpinned revision or a foreign schema are refused.
    raw = root / "raw" / H.HF_L2_PINNED_REVISION / "data/crypto_updown/books/2026-11-18/00.parquet"
    original = raw.read_bytes()
    raw.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    assert run(capsys, "verify", "--root", str(root)) == (1, {"status": "REFUSED", "code": "HF_L2_DIGEST_MISMATCH"})
    raw.unlink()
    assert run(capsys, "verify", "--root", str(root)) == (1, {"status": "REFUSED", "code": "HF_L2_SOURCE_INVALID"})
    raw.write_bytes(original)
    plan_path = root / "receipts" / "ACQUISITION_PLAN.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan_path.write_text(json.dumps(dict(plan, source={"id": "huggingface:x@" + "0" * 40})), encoding="utf-8")
    assert run(capsys, "verify", "--root", str(root)) == (1, {"status": "REFUSED", "code": "PLAN_INVALID"})
    plan_path.write_text(json.dumps(dict(plan, schema_id="other")), encoding="utf-8")
    assert run(capsys, "verify", "--root", str(root))[0] == 1
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    assert run(capsys, "verify", "--root", str(root))[0] == 0
    # The tool has no transport of any kind.
    tree = ast.parse(TOOL.read_text(encoding="utf-8"))
    roots = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    roots |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not roots & {"socket", "ssl", "http", "urllib", "requests", "httpx", "aiohttp", "subprocess", "websockets"}


def test_hf_l2_development_diagnostic(tmp_path) -> None:
    root = make_root(tmp_path)
    dataset = T.load_dataset(T.sources_from_plan(root), 1)
    report, per_instrument = T.diagnostic(dataset)
    grid = report["grid"]
    # 30 s grid inside each market's receive span; 5 s freshness; both tokens valid.
    assert grid["scheduled_points"] == 7 and grid["valid_pairs"] == 3
    assert grid["excluded_by_reason"] == {"PAIR_INVALID": 1, "PAIR_STALE": 2, "PAIR_MISSING": 1}
    assert grid["exact_mirror_pairs"] == 3 and grid["gross_complement_arbitrage_points"] == 0
    test = report["test"]
    # +1 at 30 s scored (dmid +0.02); -1 at 60 s censored because the 90 s snapshot is crossed.
    assert test["signals_scored"] == 1 and test["signals_censored"] == 1
    assert test["hit_rate_nonzero"] == 1.0 and test["mean_signed_markout"] is None  # n<2: no SE
    assert report["baselines"]["market_drift_mean_dmid"] is None
    # Displayed-depth round trip at 100 USDC, computed independently here.
    entry_q = Decimal(10) + (Decimal(100) - Decimal("4.2")) / Decimal("0.43")
    entry = Decimal(100) / entry_q
    exit_px = (Decimal(10) * Decimal("0.42") + (entry_q - 10) * Decimal("0.41")) / entry_q
    _t, a, later, side = per_instrument[TOKEN_A][0]
    assert side == 1 and later.best_bid == Decimal("0.42")
    got, q = T._walk(a.asks, notional=Decimal(100))
    assert got == entry and q == entry_q and T._walk(later.bids, shares=q)[0] == exit_px
    assert report["economics"]["500"]["depth_short_or_censored"] == 1  # displayed depth too thin
    assert report["fees"].startswith("UNKNOWN") and report["verdict"] == "INADEQUATE_DATA"
    # Stale or later-than-t state is never used; an invalid latest snapshot is never bypassed.
    at = a.availability_time_ns
    timeline = ([at], [a])
    assert T._state(timeline, at - 1) == (None, "MISSING")
    assert T._state(timeline, a.event_time_ns + T.FRESH_NS) == (a, None)  # fresh by both clocks
    assert T._state(timeline, a.event_time_ns + T.FRESH_NS + 1)[1] == "STALE"  # source time too old
    crossed = next(e for e in dataset.books if not e.valid)
    assert T._state(([crossed.availability_time_ns], [crossed]), crossed.availability_time_ns)[1] == "INVALID"
    # Stop rule: below the frozen minimums the verdict is never a signal.
    assert T.MIN_SIGNALS == 100 and T.MIN_DECISIONS == 1000 and T.THRESHOLD == Decimal("0.5")


def test_hf_l2_retain_and_replay(tmp_path, capsys) -> None:
    root = make_root(tmp_path)
    outs = []
    for workers, name in ((1, "a"), (2, "b")):
        code, result = run(capsys, "run", "--root", str(root), "--out", str(tmp_path / f"{name}.json"),
                           "--registry", str(tmp_path / f"{name}.sqlite3"), "--workers", str(workers))
        assert code == 0 and result["verdict"] == "INADEQUATE_DATA"
        outs.append((tmp_path / f"{name}.json").read_bytes())
    assert outs[0] == outs[1]  # cold replay is byte-identical, independent of workers
    report = json.loads(outs[0])
    binding = report["native_binding"]
    assert binding["status"] == "BOUND" and binding["registry"] == "ROUNDTRIP_VERIFIED"
    assert binding["source_kind"] == "HF_L2_EXTERNAL_DATASET_DESCRIPTOR" and binding["canonical_pit"] is False
    assert report["role"] == "DEVELOPMENT_ONLY" and report["no_execution_authority"] is True
    assert report["protocol_sha256"] == hashlib.sha256(
        (root / "receipts" / "DEVELOPMENT_PROTOCOL.json").read_bytes()).hexdigest()
    assert str(root) not in outs[0].decode()
    # An unfrozen protocol or a changed byte refuses before any diagnostic.
    (root / "receipts" / "DEVELOPMENT_PROTOCOL.json").write_text("{}", encoding="utf-8")
    assert run(capsys, "run", "--root", str(root), "--out", str(tmp_path / "c.json")) == (
        1, {"status": "REFUSED", "code": "PROTOCOL_INVALID"})


# ── S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 R009: closed development study ────


def study_protocol_file(tmp_path: Path, root: Path, name: str = "protocol.json", **changes) -> tuple[Path, str]:
    protocol = {"schema_id": T.STUDY_SCHEMA, "version": 1, "card_id": "c" * 64, "trial_id": "d" * 64,
                "plan_sha256": hashlib.sha256((root / "receipts" / "ACQUISITION_PLAN.json").read_bytes()).hexdigest(),
                "dates": ["2026-11-18"], "threshold": "0.3", "horizon_seconds": 60, "grid_seconds": 30,
                "fresh_seconds": 5, "family_size": 15}
    protocol.update(changes)
    for key in [k for k, v in changes.items() if v is KeyError]:
        protocol.pop(key)
    path = tmp_path / name
    path.write_bytes(json.dumps(protocol, sort_keys=True).encode("utf-8"))
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_hf_l2_development_study(tmp_path, capsys, monkeypatch) -> None:
    from statistics import NormalDist
    root = make_root(tmp_path)
    # The frozen run is unchanged: the default parameters are exactly the frozen constants.
    assert T.DEFAULT_PARAMS == {"threshold": T.THRESHOLD, "horizon_ns": T.HORIZON_NS, "grid_ns": T.GRID_NS,
                                "fresh_ns": T.FRESH_NS}
    dataset = T.load_dataset(T.sources_from_plan(root), 1)
    assert T.diagnostic(dataset)[0] == T.diagnostic(dataset, dict(T.DEFAULT_PARAMS))[0]
    # Parameters are actually used: a 10 s horizon censors both signals at threshold 0.3, 0.9 scores none.
    short = T.diagnostic(dataset, dict(T.DEFAULT_PARAMS, threshold=Decimal("0.3"), horizon_ns=10_000_000_000))[0]
    assert (short["test"]["signals_scored"], short["test"]["signals_censored"]) == (0, 2)
    assert T.diagnostic(dataset, dict(T.DEFAULT_PARAMS, threshold=Decimal("0.9")))[0]["test"]["signals_scored"] == 0

    # Positive: one closed point, Bonferroni level 0.05/15, write-once output without paths.
    path, digest = study_protocol_file(tmp_path, root)
    out = tmp_path / "out.json"
    code, result = run(capsys, "study", "--root", str(root), "--protocol", str(path), "--protocol-sha256", digest,
                       "--out", str(out))
    assert code == 0 and result["command"] == "study" and result["verdict"] == "INADEQUATE_DATA"
    assert result["out_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    report = json.loads(out.read_text(encoding="utf-8"))
    study = report["study"]
    assert study["bonferroni_alpha"] == round(0.05 / 15, 10)
    assert abs(study["z"] - NormalDist().inv_cdf(1 - 0.05 / 30)) < 1e-6
    assert (study["threshold"], study["horizon_seconds"], study["dates"]) == ("0.3", 60, ["2026-11-18"])
    assert report["role"] == "DEVELOPMENT_ONLY" and report["no_execution_authority"] is True
    assert str(tmp_path) not in out.read_text(encoding="utf-8") and str(tmp_path) not in json.dumps(result)
    assert run(capsys, "study", "--root", str(root), "--protocol", str(path), "--protocol-sha256", digest,
               "--out", str(out)) == (1, {"status": "REFUSED", "code": "OUTPUT_EXISTS"})
    # The matched evidence is a second write-once file of the same run, bound to the report's bytes.
    twin = tmp_path / "out.paired.json"
    paired = json.loads(twin.read_bytes())
    assert paired["report_sha256"] == result["out_sha256"] and paired["schema_id"] == "s10-cap-hf-l2-paired-economics-v1"
    assert (paired["trial_id"], paired["protocol_sha256"], paired["fill_rule"], paired["notional_usdc"], paired["spread_rule"]) == (
        study["trial_id"], digest, "ROUNDED_V1", "100", "none")
    assert str(tmp_path) not in twin.read_text(encoding="utf-8")
    alone = tmp_path / "alone.json"
    (tmp_path / "alone.paired.json").write_bytes(b"{}")
    with monkeypatch.context() as patch:  # refused before any study work
        patch.setattr(T, "bounded_study", lambda *_a: pytest.fail("study started although its second receipt exists"))
        assert run(capsys, "study", "--root", str(root), "--protocol", str(path), "--protocol-sha256", digest,
                   "--out", str(alone)) == (1, {"status": "REFUSED", "code": "OUTPUT_EXISTS"}) and not alone.exists()

    # Negative matrix: every refusal is a closed code and writes nothing.
    def refused(code_expected, **changes):
        p, h = study_protocol_file(tmp_path, root, "p.json", **changes)
        target = tmp_path / "never.json"
        assert run(capsys, "study", "--root", str(root), "--protocol", str(p), "--protocol-sha256", h,
                   "--out", str(target)) == (1, {"status": "REFUSED", "code": code_expected})
        assert not target.exists()
    refused("EXACT_REJECTED_HYPOTHESIS", threshold="0.5", horizon_seconds=30)
    refused("CHALLENGE_LOCKED", dates=["2026-11-20"])
    refused("CHALLENGE_LOCKED", dates=["2026-11-18", "2026-11-22"])
    refused("DATES_UNAVAILABLE", dates=["2026-11-19"])
    refused("PARAMETER_OUTSIDE_GRID", threshold="0.4")
    refused("PARAMETER_OUTSIDE_GRID", horizon_seconds=45)
    refused("PARAMETER_OUTSIDE_GRID", family_size=17)
    refused("PARAMETER_OUTSIDE_GRID", grid_seconds=15)
    refused("PARAMETER_OUTSIDE_GRID", horizon_seconds=True)
    refused("PROTOCOL_INVALID", version=True)
    refused("PROTOCOL_INVALID", schema_id="other")
    refused("PROTOCOL_INVALID", extra="x")
    refused("PROTOCOL_INVALID", card_id=KeyError)
    refused("PROTOCOL_INVALID", card_id="../../etc/passwd")
    refused("PROTOCOL_INVALID", dates=[])
    refused("PLAN_DIGEST_MISMATCH", plan_sha256="0" * 64)
    assert run(capsys, "study", "--root", str(root), "--protocol", str(path), "--protocol-sha256", "0" * 64,
               "--out", str(tmp_path / "x.json")) == (1, {"status": "REFUSED", "code": "PROTOCOL_DIGEST_MISMATCH"})
    raw = root / "raw" / H.HF_L2_PINNED_REVISION / "data/crypto_updown/books/2026-11-18/00.parquet"
    original = raw.read_bytes()
    raw.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    assert run(capsys, "study", "--root", str(root), "--protocol", str(path), "--protocol-sha256", digest,
               "--out", str(tmp_path / "y.json")) == (1, {"status": "REFUSED", "code": "HF_L2_DIGEST_MISMATCH"})
    raw.write_bytes(original)

    # Verdict rule at the adjusted level: significant at 95 % but not at 0.05/m is NO_SIGNAL.
    def fake(mean, se, scored=150, pairs=5000):
        report = {"grid": {"valid_pairs": pairs}, "verdict": "x", "fees": "UNKNOWN",
                  "test": {"signals_scored": scored, "mean_signed_markout":
                           {"mean": mean, "hour_clustered_se": se, "ci95_clustered": [mean - 1.96 * se, mean + 1.96 * se]}}}
        monkeypatch.setattr(T, "bounded_study", lambda sources, params, workers, paired: (dict(report), {}, dataset))
        monkeypatch.setattr(T, "native_binding", lambda *a, **k: {"status": "NOT_BOUND"})
        target = tmp_path / f"v{mean}-{se}-{scored}-{pairs}.json"
        return T.cmd_study(root, path, digest, target, 1)[0]["verdict"]
    assert fake(0.025, 0.01) == "NO_SIGNAL"  # 95 % excludes 0, Bonferroni (z 3.14) does not
    assert fake(0.04, 0.01) == "SIGNAL_DEVELOPMENT_ONLY"
    assert fake(-0.04, 0.01) == "SIGNAL_DEVELOPMENT_ONLY"  # excludes zero; economics decides later
    assert fake(0.04, 0.01, scored=99) == "NO_SIGNAL"
    assert fake(0.04, 0.01, pairs=999) == "INADEQUATE_DATA"


# ── S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01 R003: the version 2 exploratory study ────


def test_hf_l2_exploratory_spread_study(tmp_path, capsys) -> None:
    second = write(tmp_path, [dict(r, recv_ts=r["recv_ts"] + 86400, ev_ts=r["ev_ts"] + 86400000) for r in default_books()], day="2026-11-19", root_name="root/raw")
    root = make_root(tmp_path)
    plan_path = root / "receipts" / "ACQUISITION_PLAN.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["files"].append({"path": second.object_name, "sha256": second.sha256, "bytes": second.byte_length})
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    two = dict(version=2, max_spread="0.01", dates=["2026-11-19"])
    path, digest = study_protocol_file(tmp_path, root, **two)
    out = tmp_path / "v2.json"
    code, result = run(capsys, "study", "--root", str(root), "--protocol", str(path), "--protocol-sha256", digest, "--out", str(out))
    report = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0 and result["verdict"] == "INADEQUATE_DATA" and report["files"] == 1  # only the forward split was read
    assert (report["study"]["max_spread"], report["study"]["evidence_label"]) == ("0.01", "EXPLORATORY_DEVELOPMENT_ONLY")
    assert report["spread_filter"] == {"max_spread": "0.01", "signals_skipped": 2} and report["test"]["signals_scored"] == 0
    paired = json.loads((tmp_path / "v2.paired.json").read_bytes())
    assert (paired["fill_rule"], paired["spread_rule"]) == ("EXACT_V2", "maximum quoted spread 0.01, not the venue tick size")
    assert paired["population"]["filtered"] == 2 and paired["hours"] == []

    def refused(expected, **changes):
        p, h = study_protocol_file(tmp_path, root, "p2.json", **dict(two, **changes))
        assert run(capsys, "study", "--root", str(root), "--protocol", str(p), "--protocol-sha256", h, "--out", str(tmp_path / "never.json")) == (
            1, {"status": "REFUSED", "code": expected})
    refused("CHALLENGE_LOCKED", dates=["2026-11-20"])
    refused("PARAMETER_OUTSIDE_GRID", dates=["2026-11-18"])  # the split is forward only
    refused("PARAMETER_OUTSIDE_GRID", dates=["2026-11-18", "2026-11-19"])
    refused("PARAMETER_OUTSIDE_GRID", max_spread="0.02")
    refused("PARAMETER_OUTSIDE_GRID", max_spread=0.01)
    refused("PARAMETER_OUTSIDE_GRID", family_size=1)  # the nominal level stays the predecessor's
    refused("PROTOCOL_INVALID", version=1)
    refused("PROTOCOL_INVALID", max_spread=KeyError)
    assert not (tmp_path / "never.json").exists()

    # The filter uses the quote at the decision only, and the bounded path equals the native one with it.
    rows = study_books()
    sources = study_sources(tmp_path, rows, "v2")
    dataset = T.load_dataset(sources, 1)
    params = dict(T.DEFAULT_PARAMS, threshold=Decimal("0.3"), horizon_ns=10 * 10 ** 9)
    everything, _ = T.diagnostic(dataset, params)
    narrow, per_instrument = T.diagnostic(dataset, dict(params, max_spread=Decimal("0.01")))
    assert "spread_filter" not in everything and narrow["grid"] == everything["grid"]
    assert all(a.best_ask - a.best_bid <= Decimal("0.01") for scored in per_instrument.values() for _t, a, _l, _s in scored)
    total = everything["test"]["signals_scored"] + everything["test"]["signals_censored"]
    assert narrow["test"]["signals_scored"] + narrow["test"]["signals_censored"] + narrow["spread_filter"]["signals_skipped"] == total
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(T, "ProcessPoolExecutor", _InlinePool)
        bounded, scored, header = T.bounded_study(sources, dict(params, max_spread=Decimal("0.01")), 1)
    assert json.dumps(bounded, sort_keys=True) == json.dumps(narrow, sort_keys=True)
    assert T.native_binding(header, scored, None, dict(params, max_spread=Decimal("0.01")))["dataset_binding_id"]

    # Version 1 keeps its recorded rounding rule; version 2 fills a level that covers the order at every price.
    cents = [Decimal(c) / 100 for c in range(1, 100)]
    deep = {p: ((p, Decimal(10 ** 6)),) for p in cents}
    assert T._walk(deep[Decimal("0.43")], notional=Decimal(100)) == (None, None)
    for p in cents:
        price, shares = T._walk(deep[p], notional=Decimal(100), exact=True)
        assert abs(price - p) < Decimal("1e-20") and T._walk(deep[p], shares=shares, exact=True)[0] is not None
    assert T._walk(((Decimal("0.43"), Decimal(100)),), notional=Decimal(100), exact=True) == (None, None)  # really short
    assert T._walk(((Decimal("0.4"), Decimal(100)), (Decimal("0.5"), Decimal(200))), notional=Decimal(100), exact=True) == (
        T._walk(((Decimal("0.4"), Decimal(100)), (Decimal("0.5"), Decimal(200))), notional=Decimal(100)))


def test_paired_evidence_uses_one_population() -> None:
    def event(name, bid, ask, bid_size="9000", ask_size="1000", deep=True):
        def side(price):
            return ((Decimal(price), Decimal(10 ** 6 if deep else 1)),)
        return H.HfL2BookEvent(name, MARKET, TOKEN_A, 0, 0, True, None, Decimal(bid), Decimal(ask), Decimal(bid_size), Decimal(ask_size),
                               side(bid), side(ask))
    dataset = type("D", (), {"market_tokens": ((MARKET, (TOKEN_A, TOKEN_B)),)})

    def tally(*points):
        out = T._Tally(Decimal("0.5"), light=True)
        for t, (now, later) in enumerate(points):
            state = (None, "MISSING") if now is None else (now, None)
            out.point(0, t, TOKEN_A, state, (now, None), later)
        return out
    # Controlled example: midpoint markouts 0.01 and 0.09, only the first can be filled, at a gross of -0.005.
    fills = (event("a", "0.50", "0.51"), event("b", "0.505", "0.525"))
    short = (event("c", "0.50", "0.51", deep=False), event("d", "0.59", "0.60"))
    seen = tally(fills, short)
    result = seen.paired(dataset)
    assert [str(r[2]) for r in seen.signals] == ["0.010", "0.090"] and [round(r[2], 12) for r in seen.costs["100"]["pnl"]] == [Decimal("-0.005")]
    assert [(h, n, Decimal(m), Decimal(g)) for h, n, m, g in result["hours"]] == [(0, 1, Decimal("0.01"), Decimal("-0.005"))]  # cost 0.015, not 0.055
    assert result["population"] == {"scheduled": 2, "excluded": 0, "abstained": 0, "filtered": 0, "censored": 0, "scored": 2,
                                    "unpriced_entry": 1, "unpriced_exit": 0, "priced": 1}
    # Every other fate is counted in exactly one place; an exit without a displayed fill is no zero return.
    stuck = (event("e", "0.50", "0.51"), event("f", "0.52", "0.53", deep=False))
    flat = (event("g", "0.50", "0.51", "100", "100"), None)
    everything = tally(fills, short, stuck, flat, (event("h", "0.50", "0.51"), None), (None, None)).paired(dataset)
    assert everything["population"] == {"scheduled": 6, "excluded": 1, "abstained": 1, "filtered": 0, "censored": 1, "scored": 3,
                                        "unpriced_entry": 1, "unpriced_exit": 1, "priced": 1}
    assert everything["hours"] == result["hours"]
    # The digest names the opportunities: another later event, side or order of arrival is visible or irrelevant.
    other = tally((fills[0], event("z", "0.505", "0.525")), short).paired(dataset)
    assert other["hours"] == result["hours"] and other["opportunities_sha256"] != result["opportunities_sha256"]
    turned = T._Tally(Decimal("0.5"), light=True)
    for t, (now, later) in ((1, short), (0, fills)):
        turned.point(0, t, TOKEN_A, (now, None), (now, None), later)
    assert turned.paired(dataset) == result
    assert tally(short, short).paired(dataset)["hours"] == []


# ── Amendment 01 R011: bounded study evaluation equals the native path ──────────

NATIVE_COMMIT = "1ec6c37e9a0494cc3872e23aaabecdd8c10684ec"  # main before this package: the independent reference
HOURS = (("2026-11-18", "22"), ("2026-11-18", "23"), ("2026-11-19", "00"), ("2026-11-19", "02"))  # 01 is a gap


def native_reference(tmp_path: Path):
    blob = subprocess.run(["git", "show", f"{NATIVE_COMMIT}:tools/alpha/run_hf_l2_research.py"], cwd=TOOL.parents[2],
                          capture_output=True, check=True).stdout
    path = tmp_path / "reference" / "tools" / "alpha" / "native_hf_l2_reference.py"
    path.parent.mkdir(parents=True)
    path.write_bytes(blob)
    spec = importlib.util.spec_from_file_location("native_hf_l2_reference", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def study_books() -> dict:
    """Four receive hours around midnight: random valid books plus every boundary the evaluation must keep."""
    rng, rows, rowid = random.Random(11), {h: [] for h in HOURS}, 0
    base = {h: (0 if h[0].endswith("18") else 86400) + int(h[1]) * 3600 for h in HOURS}

    def add(hour, token, at, bid, ask, bid_size, ask_size, market=MARKET, **kw):
        nonlocal rowid
        rowid += 1
        rows[hour].append(book(token, base[hour] + at, [] if bid is None else [(f"{bid:.2f}", str(bid_size)), ("0.05", "9000")],
                               [(f"{ask:.2f}", str(ask_size)), ("0.95", "9000")], rowid=rowid, market=market, **kw))
    sizes = [(65, 35), (35, 65), (75, 25), (25, 75), (85, 15), (95, 5), (5, 95), (50, 50)]  # exact thresholds
    for hour in HOURS:
        for token, market, mid in ((TOKEN_A, MARKET, 40), (TOKEN_B, MARKET, 60), (TOKEN_C, MARKET2, 30), (TOKEN_D, MARKET2, 70)):
            for step in range(120):  # before, on and after each instant, and before or on its 10 s lookahead
                for offset in (rng.choice((-5.5, -5, -3, -0.5, 0)), rng.choice((5, 8, 10, 10.5))):
                    if rng.random() < 0.15 or step + offset < 0:
                        continue
                    level = mid + rng.randint(-4, 4)
                    add(hour, token, step * 30 + offset, level / 100, (level + rng.randint(1, 3)) / 100,
                        *rng.choice(sizes), market=market, lag=rng.choice((0, 0.05)))
    late, early = HOURS[1], HOURS[2]
    for token, level in ((TOKEN_A, 41), (TOKEN_B, 58)):  # last state of a date is the only fresh one at midnight
        add(late, token, 3598, level / 100, (level + 1) / 100, 95, 5, lag=0)
        add(late, token, 3565, level / 100, (level + 1) / 100, 95, 5, lag=0)  # exactly at the freshness limit
        add(early, token, 28, (level + 3) / 100, (level + 4) / 100, 50, 50, lag=0)  # lookahead across the date
    add(late, TOKEN_A, 1800, 0.39, 0.40, 95, 5)
    add(late, TOKEN_A, 1800, 0.44, 0.45, 5, 95)  # equal receive time
    add(late, TOKEN_A, 1890, 0.60, 0.50, 10, 10)  # crossed: refused by the native reducer
    add(late, TOKEN_B, 1890, None, 0.61, 0, 10)  # one-sided
    add(early, "5005", 100, 0.40, 0.42, 10, 10, market="0x" + "ee" * 32)  # not a binary pair
    rows[late].append(dict(rows[late][3]))  # an exact duplicate row
    for hour in HOURS:
        rng.shuffle(rows[hour])  # file order is not receive order
    return rows


def study_sources(tmp_path: Path, rows: dict, name: str) -> list:
    out = [write(tmp_path, rows[h], day=h[0], hour=h[1], root_name=name) for h in reversed(HOURS)]
    trades = [trade(TOKEN_A, 79300, rowid=1), trade(TOKEN_C, 79400, rowid=2, market=MARKET2), trade("9009", 79500, rowid=3)]
    return out + [write(tmp_path, trades, table="trades", day="2026-11-18", hour="22", root_name=name)]


class _InlinePool:
    """Same submission order as the worker pool, in this process (one spawned worker per hour costs seconds)."""

    def __init__(self, **_kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        pass

    def submit(self, fn, *args):
        value = fn(*args)
        return type("Done", (), {"result": lambda self: value})()


def _killed_worker(*_args) -> None:
    os._exit(9)


def test_hf_l2_bounded_study_equivalence(tmp_path, capsys, monkeypatch) -> None:
    native, rows = native_reference(tmp_path), study_books()
    sources = study_sources(tmp_path, rows, "a")
    reference = native.load_dataset(sources, 1)
    assert T.load_dataset(sources, 1) == reference
    grid = [(x, h) for x in T.STUDY_THRESHOLDS for h in T.STUDY_HORIZONS if (x, h) != T.REJECTED_POINT]
    assert len(grid) == 15
    real_pool, scored, bound, coverage = T.ProcessPoolExecutor, set(), 0, set()
    for threshold, horizon in [*grid, T.REJECTED_POINT]:
        params = {"threshold": Decimal(threshold), "horizon_ns": horizon * 10 ** 9, "grid_ns": T.GRID_NS, "fresh_ns": T.FRESH_NS}
        monkeypatch.setattr(native, "THRESHOLD", params["threshold"])
        monkeypatch.setattr(native, "HORIZON_NS", params["horizon_ns"])
        expected, expected_rows = native.diagnostic(reference)
        # The refactored default path keeps the exact bytes, key order included.
        native_paired, paired = {}, {}
        current, current_rows = T.diagnostic(reference, params, native_paired)
        assert json.dumps(current) == json.dumps(expected) and current_rows == expected_rows
        # Real fresh worker processes for two points, the same worker function in-process for the others.
        monkeypatch.setattr(T, "ProcessPoolExecutor", real_pool if (threshold, horizon) in (("0.3", 10), ("0.7", 120)) else _InlinePool)
        report, per_instrument, header = T.bounded_study(sources, params, 3, paired)
        # Matched evidence: both paths agree, and an independent pass over the native rows gives the same sums.
        assert paired == native_paired
        sums: dict = {}
        for _t, first, later, side in (r for rows_ in expected_rows.values() for r in rows_):
            opening, closing = (first.asks, later.bids) if side > 0 else (first.bids, later.asks)
            entry, shares = native._walk(opening, notional=Decimal(100))
            leaving = None if entry is None else native._walk(closing, shares=shares)[0]
            if leaving is not None:
                row = sums.setdefault(_t // T.HOUR_NS, [0, Decimal(0), Decimal(0)])
                row[0] += 1
                row[1] += side * (later.best_bid + later.best_ask - first.best_bid - first.best_ask) / 2
                row[2] += side * (leaving - entry)
        assert [h[:2] for h in paired["hours"]] == [[h, sums[h][0]] for h in sorted(sums)]
        assert all(abs(Decimal(got[i + 2]) - sums[got[0]][i + 1]) < Decimal("1e-11") for got in paired["hours"] for i in (0, 1))
        coverage.add((paired["population"]["priced"] > 0, paired["population"]["priced"] < paired["population"]["scored"]))
        assert paired["population"]["scored"] - paired["population"]["priced"] == expected["economics"]["100"]["depth_short_or_censored"]
        assert json.dumps(report, sort_keys=True) == json.dumps(expected, sort_keys=True)
        expected_binding = T.native_binding(reference, expected_rows, None, params)
        assert T.native_binding(header, per_instrument, None, params) == expected_binding
        assert (header.external_dataset_id, header.source_objects) == (reference.external_dataset_id, reference.source_objects)
        assert len(header.books) < len(reference.books) / 2  # only scored decision events are kept
        scored.add(report["test"]["signals_scored"])
        bound += expected_binding["status"] == "BOUND"
    assert (True, True) in coverage  # really mixed: some priced, some not
    assert bound == 16 and len(scored) > 4 and min(scored) > 0
    assert set(report["grid"]["excluded_by_reason"]) == {"PAIR_MISSING", "PAIR_STALE", "PAIR_INVALID"}
    assert report["coverage"]["duplicate_rows"] == 1 and report["test"]["signals_censored"] > 0
    assert {"BOOK_REFUSED_BY_REDUCER", "BOOK_ONE_SIDED", "MARKET_NOT_BINARY_PAIR", "TRADE_TOKEN_UNMAPPED"} <= set(
        report["coverage"]["book_refusals"])

    # Negative cases: the bounded path refuses exactly what the native path refuses.
    params = dict(T.DEFAULT_PARAMS)
    monkeypatch.setattr(T, "ProcessPoolExecutor", _InlinePool)

    def both(name, change):
        changed = {h: [dict(r) for r in rs] for h, rs in rows.items()}
        change(changed)
        bad = study_sources(tmp_path, changed, name)
        codes = refusal(lambda: native.load_dataset(bad, 1)), refusal(lambda: T.bounded_study(bad, params, 3))
        assert codes[0] == codes[1]
        return codes[0]
    late, early = HOURS[1], HOURS[2]

    def reuse(target, source):
        def change(r):
            r[target][0]["source_rowid"] = r[source][1]["source_rowid"]
        return change
    assert both("within", reuse(late, late)) == "HF_L2_DUPLICATE_CONFLICT"
    assert both("across", reuse(early, late)) == "HF_L2_DUPLICATE_CONFLICT"
    assert both("mapping", lambda r: next(x for x in r[early] if x["asset_id"] == TOKEN_A).update(
        market=MARKET2)) == "HF_L2_MAPPING_INVALID"
    assert both("partition", lambda r: r[early].append(dict(r[late][0], source_rowid=99999))) == "HF_L2_PARTITION_INVALID"
    assert both("time", lambda r: r[early][0].update(ev_ts=r[early][0]["ev_ts"] + 10 ** 7)) == "HF_L2_TIMESTAMP_INVALID"
    assert T.STUDY_REORDER_ROWS == 20_000 and T.STUDY_BATCH_ROWS == 2048 and T.STUDY_MAX_WORKERS == 3
    monkeypatch.setattr(T, "STUDY_REORDER_ROWS", 3)
    assert refusal(lambda: T.bounded_study(sources, params, 3)) == "STUDY_REORDER_BOUND"
    monkeypatch.setattr(T, "STUDY_REORDER_ROWS", 20_000)

    # A killed worker or a memory error is one closed code without output; other dates are never opened.
    root = make_root(tmp_path / "cli")
    sealed = write(tmp_path / "cli", default_books(), day="2026-11-20", root_name="root/raw")
    plan_path = root / "receipts" / "ACQUISITION_PLAN.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["files"].append({"path": sealed.object_name, "sha256": sealed.sha256, "bytes": sealed.byte_length})
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    Path(sealed.path).write_bytes(b"unreadable")
    protocol, digest = study_protocol_file(tmp_path, root)
    out = tmp_path / "study.json"
    argv = ("study", "--root", str(root), "--protocol", str(protocol), "--protocol-sha256", digest, "--out", str(out),
            "--workers", "3")

    def exhausted(*_args):
        raise MemoryError
    worker = T._load_hour
    for pool, failing in ((real_pool, _killed_worker), (_InlinePool, exhausted)):
        monkeypatch.setattr(T, "ProcessPoolExecutor", pool)
        monkeypatch.setattr(T, "_load_hour", failing)
        assert run(capsys, *argv) == (1, {"status": "REFUSED", "code": "STUDY_RESOURCE_EXHAUSTED"})
        assert not out.exists()
    monkeypatch.setattr(T, "_load_hour", worker)
    seen = []
    monkeypatch.setattr(T, "bounded_study", lambda s, p, w, paired: seen.append((len(s), w)) or (_ for _ in ()).throw(MemoryError))
    assert run(capsys, *argv[:-1], "9")[1]["code"] == "STUDY_RESOURCE_EXHAUSTED"
    assert seen == [(2, 3)]  # the date outside the protocol is not a source; at most three workers
