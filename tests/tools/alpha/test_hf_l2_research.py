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
from src.data_layer.analytical_research import research_cycle as RC
from src.data_layer.analytical_research import research_optimization as RO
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
    assert T.STUDY_REORDER_ROWS == 20_000 and T.STUDY_BATCH_ROWS == 2048 and T.STUDY_WORKERS == {"3": 3, "4": 4, "5": 5}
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
    for asked in ("3", "4", "5"):
        assert run(capsys, *argv[:-1], asked)[1]["code"] == "STUDY_RESOURCE_EXHAUSTED"
    assert run(capsys, *argv[:-2])[1]["code"] == "STUDY_RESOURCE_EXHAUSTED"  # three by default
    assert seen == [(2, 3), (2, 4), (2, 5), (2, 3)]  # the date outside the protocol is not a source
    for asked in ("0", "1", "2", "6", "9", "-3", "03", "3.0", "True", "true", "three", ""):  # refused, never moved into the range
        assert run(capsys, *argv[:-1], asked) == (1, {"status": "REFUSED", "code": "STUDY_WORKERS_INVALID"})
    assert len(seen) == 4 and not out.exists()


# ── S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02 R003: fixed arms over one universe (CONTROLLED_FIXTURE) ──


def joint_arms(*points) -> list[dict]:
    """(role, parameters) -> protocol arms; everything but the parent and named comparators is a new claim."""
    out = []
    for role, p in points:
        known = role == "PARENT"
        out.append({"role": role, "intent_id": RO.intent_id(p), **p, "claim": "COMPARATOR" if known else "NEW",
                    "reuse_reason": RO.REUSE[1] if known else None})
    return out


def reference_joint(dataset: H.HfL2Dataset, arms: list[dict]) -> tuple[list[dict], dict]:
    """An independent slow reading of the design over every native event: states per arm and common sums per pair."""
    lines: dict = {}
    for e in dataset.books:
        lines.setdefault(e.asset_id, []).append(e)

    def as_of(token, t):
        past = [e for e in lines[token] if e.availability_time_ns <= t]
        e = past[-1] if past else None
        return e if e is not None and e.valid and t - e.availability_time_ns <= 5 * 10 ** 9 and t - e.event_time_ns <= 5 * 10 ** 9 else None

    def side_of(e, threshold):
        x = (e.bid_size - e.ask_size) / (e.bid_size + e.ask_size)
        return (x >= Decimal(threshold)) - (x <= -Decimal(threshold))

    def fill(first, last, side, share=1):
        cash, shares = Decimal(100), Decimal(0)
        for price, size in first.asks if side > 0 else first.bids:
            take = min(size * share, cash / price)
            cash, shares = cash - take * price, shares + take
            if cash <= Decimal("1e-20"):
                break
        else:
            return "unpriced_entry", None
        rest, paid = shares, Decimal(0)
        for price, size in last.bids if side > 0 else last.asks:
            take = min(size * share, rest)
            rest, paid = rest - take, paid + take * price
            if rest <= Decimal("1e-20"):
                return "priced", (side * (paid - 100), shares)
        return "unpriced_exit", None
    states = [dict.fromkeys(RO.STATES, 0) for _ in arms]
    pairs = {i: {k: {} for k in ("hours", "half_depth", "delayed_entry")} for i, a in enumerate(arms) if a["role"] in ("CHALLENGER", "NEIGHBOR")}
    for _market, (one, two) in dataset.market_tokens:
        times = [e.availability_time_ns for e in lines[one] + lines[two]]
        t = -(-min(times) // (30 * 10 ** 9)) * 30 * 10 ** 9
        while t <= max(times):
            now, prior = as_of(one, t), as_of(one, t - 30 * 10 ** 9)
            row = []
            for arm in arms:
                side = side_of(now, arm["threshold"]) if now is not None and as_of(two, t) is not None else None
                later, value = as_of(one, t + arm["horizon_seconds"] * 10 ** 9), {}
                if side is None:
                    state = "excluded"
                elif side == 0:
                    state = "abstained"
                elif arm["persistence"] and prior is None:
                    state = "feature_missing"
                elif (arm["persistence"] and (side_of(prior, arm["threshold"]) == side) != (arm["persistence"] == "SAME_SIDE")) \
                        or (arm["max_spread"] and now.best_ask - now.best_bid > Decimal(arm["max_spread"])) \
                        or (arm["min_entry_notional"] and (now.best_ask * now.ask_size if side > 0 else now.best_bid * now.bid_size)
                            < Decimal(arm["min_entry_notional"])):
                    state = "filtered"
                elif later is None:
                    state = "censored"
                else:
                    state, base = fill(now, later, side)
                    after = [e for e in lines[one] if t < e.availability_time_ns <= t + 5 * 10 ** 9 and e.valid]
                    value = {"hours": base, "half_depth": fill(now, later, side, Decimal("0.5"))[1],
                             "delayed_entry": fill(after[0], later, side)[1] if after else None}
                states[len(row)][state] += 1
                row.append((state, value))
            for i, kinds_ in pairs.items():
                for kind, sums in kinds_.items():
                    legs = [(Decimal(0), Decimal(0)) if row[j][0] in ("abstained", "filtered") else row[j][1].get(kind) for j in (i, 1)]
                    if None in legs:
                        continue
                    active = any(row[j][0] not in ("abstained", "filtered") for j in (i, 1))
                    total = sums.setdefault(t // T.HOUR_NS if kind == "hours" else 0, [0, 0, *[Decimal(0)] * 4])
                    for k, v in enumerate((1, active, legs[0][0], legs[1][0], legs[0][1], legs[1][1])):
                        total[k] += v
            t += 30 * 10 ** 9
    return states, pairs


def close(got: list, want: list) -> bool:
    return got[:2] == want[:2] and all(abs(Decimal(a) - b) < Decimal("1e-9") for a, b in zip(got[2:], want[2:]))


def test_joint_arm_study(tmp_path, capsys, monkeypatch) -> None:
    rows = study_books()
    for r in (r for hour in rows.values() for r in hour):  # best levels both above and below 100 USDC, same imbalance
        for levels in (r["bids"], r["asks"]):
            levels[:1] = [dict(x, size=str(20 * int(x["size"]))) for x in levels[:1]]
    sources = study_sources(tmp_path, rows, "root/raw")
    dataset = T.load_dataset(sources, 1)
    P = RO.point
    persistent = joint_arms(("CHALLENGER", P("0.3", 10, persistence="SAME_SIDE")), ("PARENT", P("0.3", 10)), ("CONTROL", P("0.3", 10, persistence="NOT_SAME_SIDE")))
    levers = joint_arms(("CHALLENGER", P("0.5", 60, "0.02", "100")), ("PARENT", P("0.5", 60)), ("NEIGHBOR", P("0.7", 60, "0.02", "100")), ("NEIGHBOR", P("0.5", 120, "0.02", "100")))
    real_pool, seen = T.ProcessPoolExecutor, set()

    def scored(arms, files=sources):
        lead, joint, paired = arms[0], {}, {}
        params = {"threshold": Decimal(lead["threshold"]), "horizon_ns": lead["horizon_seconds"] * 10 ** 9, "grid_ns": T.GRID_NS, "fresh_ns": T.FRESH_NS,
                  "arms": [T.study_arm(a) for a in arms]}
        report, _rows, _header = T.bounded_study(files, params, 3, paired, joint)
        return report, paired, joint
    monkeypatch.setattr(T, "ProcessPoolExecutor", _InlinePool)
    for arms in (persistent, levers):
        report, paired, joint = scored(arms)
        states, pairs = reference_joint(dataset, arms)
        assert [a["states"] for a in joint["arms"]] == states  # every point of every arm is in exactly one state
        assert all(sum(s.values()) == joint["scheduled"] == report["grid"]["scheduled_points"] and s["excluded"] == joint["excluded"] for s in states)
        assert [p["arm"] for p in joint["pairs"]] == list(pairs)
        for got in joint["pairs"]:
            want = pairs[got["arm"]]
            assert [h[0] for h in got["hours"]] == sorted(want["hours"]) and all(close(h[1:], want["hours"][h[0]]) for h in got["hours"])
            assert all(close(got[k], want[k][0]) for k in ("half_depth", "delayed_entry"))
            assert got["half_depth"][0] <= sum(h[1] for h in got["hours"])
            assert sum(Decimal(h[3]) for h in got["hours"]) != 0  # the challenger really traded
        # The report and the matched receipt of the challenger count the same points.
        assert {k: paired["population"][k] for k in RO.STATES} == states[0] and paired["hours"] == joint["arms"][0]["hours"]
        assert sum(h[1] for h in joint["arms"][0]["hours"]) == states[0]["priced"]
        seen |= {s for state in states for s, n in state.items() if n}
    assert seen >= set(RO.STATES) - {"unpriced_entry", "unpriced_exit"}  # those two are checked by hand below
    same, _parent, other = (a["states"] for a in scored(persistent)[2]["arms"])
    assert same["feature_missing"] == other["feature_missing"] > 0 and same["filtered"] != other["filtered"]
    # One universe whatever the arms, and later information never changes an earlier decision.
    whole, early = scored(persistent)[2], [dict(r) for r in rows[HOURS[3]]]
    assert whole["universe_sha256"] == scored(levers)[2]["universe_sha256"] and whole["arms"][0]["points_sha256"] != whole["arms"][1]["points_sha256"]
    for r in early:
        r["bids"], r["asks"] = r["bids"][:1], [dict(r["asks"][0], size="77")] if r["asks"] else []
    changed = scored(persistent, study_sources(tmp_path, {**rows, HOURS[3]: early}, "changed"))[2]
    last = max(h[0] for h in whole["pairs"][0]["hours"])
    assert [h for h in whole["pairs"][0]["hours"] if h[0] < last] == [h for h in changed["pairs"][0]["hours"] if h[0] < last]
    assert whole["universe_sha256"] != changed["universe_sha256"] and whole["pairs"][0]["hours"][-1] != changed["pairs"][0]["hours"][-1]

    # By hand, 100 USDC each. Entry 0.50 (200 shares): 0.53 after 60 s, 0.52 after 30 s. Entry 0.25 (400 shares): 0.24 after 30 s.
    def event(name, at, bid, ask, bid_size="9000", ask_size="1000", depth=10 ** 6):
        def side(price):
            return ((Decimal(price), Decimal(depth)),)
        return H.HfL2BookEvent(name, MARKET, TOKEN_A, at, at, True, None, Decimal(bid), Decimal(ask), Decimal(bid_size), Decimal(ask_size), side(bid), side(ask))
    S = 10 ** 9
    hand = joint_arms(("CHALLENGER", P("0.7", 60, "0.01")), ("PARENT", P("0.7", 30)))
    joint = T._Joint([T.study_arm(a) for a in hand], ((MARKET, (TOKEN_A, TOKEN_B)),))
    one, two = event("a", 0, "0.49", "0.50"), event("b", 300 * S, "0.22", "0.25")
    joint.point(0, 0, (one, None), (one, None), None, {60 * S: event("c", 60 * S, "0.53", "0.54"), 30 * S: event("d", 30 * S, "0.52", "0.53")}, None)
    joint.point(0, 300 * S, (two, None), (two, None), None, {60 * S: None, 30 * S: event("e", 330 * S, "0.24", "0.25")}, None)
    got = joint.receipt()
    ((hour, known, active, *sums),) = got["pairs"][0]["hours"]
    assert (hour, known, active, [Decimal(v) for v in sums]) == (0, 2, 2, [6, 0, 200, 600])  # per decision 3 and 0 USDC
    assert (got["arms"][0]["states"]["filtered"], got["pairs"][0]["delayed_entry"][0]) == (1, 0)
    # Depth: 200 shares cover the order, but half of them do not; a short entry and a short exit are unknown, never zero.
    for thin_entry, thin_exit, state, whole_known, half_known in ((200, 10 ** 6, "priced", 1, 0), (100, 10 ** 6, "unpriced_entry", 0, 0), (10 ** 6, 100, "unpriced_exit", 0, 0)):
        single = T._Joint([dict(T.study_arm(a), horizon_ns=30 * S) for a in hand], ((MARKET, (TOKEN_A, TOKEN_B)),))
        shown = event("s", 0, "0.49", "0.50", depth=thin_entry)
        single.point(0, 0, (shown, None), (shown, None), None, {30 * S: event("t", 30 * S, "0.52", "0.53", depth=thin_exit)}, None)
        facts = single.receipt()
        assert (facts["arms"][0]["states"][state], sum(h[1] for h in facts["pairs"][0]["hours"]), facts["pairs"][0]["half_depth"][0]) == (1, whole_known, half_known)
    gate = T._gate
    arm = T.study_arm(joint_arms(("CHALLENGER", P("0.7", 60, "0.01", "500", "SAME_SIDE")))[0])
    assert (gate(arm, two, None), gate(arm, two, two), gate(arm, one, one)) == ((1, "feature_missing"), (1, "filtered"), (1, None))
    assert gate(arm, one, event("n", 0, "0.49", "0.50", "1000", "9000")) == (1, "filtered") and gate(arm, event("f", 0, "0.49", "0.50", "1", "1"), None) == (0, "abstained")
    assert gate(arm, event("thin", 0, "0.49", "0.50", "9999", "999"), one) == (1, "filtered")  # 499.50 USDC shown
    # Delayed entry: strictly after the decision, valid, at most 5 s later, and before the exit.
    late = [event(str(at), at, "0.49", "0.50") for at in (0, 5 * S, 6 * S)]
    refused_book = H.HfL2BookEvent("x", MARKET, TOKEN_A, S, S, False, "BOOK_ONE_SIDED", None, None, None, None, (), ())

    def line(*events):
        return [e.availability_time_ns for e in events], list(events)
    assert (T._following(line(*late), 0), T._following(line(late[0], late[2]), 0), T._following(line(late[0], refused_book, late[1]), 0)) == (late[1], None, late[1])
    for entry, exit_at, known in ((late[1], 10, 1), (late[1], 5, 0)):
        single = T._Joint([dict(T.study_arm(a), horizon_ns=exit_at * S) for a in hand], ((MARKET, (TOKEN_A, TOKEN_B)),))
        single.point(0, 0, (one, None), (one, None), None, {exit_at * S: event("g", exit_at * S, "0.53", "0.54")}, entry)
        assert single.receipt()["pairs"][0]["delayed_entry"][0] == known

    # The real command: three worker processes, protocol version 3, three files bound to one report.
    root = tmp_path / "root"
    (root / "receipts").mkdir()
    (root / "receipts" / "ACQUISITION_PLAN.json").write_text(json.dumps({
        "schema_id": T.PLAN_SCHEMA, "source": {"id": "x@" + H.HF_L2_PINNED_REVISION},
        "files": [{"path": f.object_name, "sha256": f.sha256, "bytes": f.byte_length} for f in sources]}), encoding="utf-8")
    monkeypatch.setattr(T, "ProcessPoolExecutor", real_pool)
    three = dict(version=3, dates=["2026-11-18", "2026-11-19"], threshold=KeyError, horizon_seconds=KeyError)
    path, digest = study_protocol_file(tmp_path, root, "v3.json", **three, arms=persistent)

    def study(out, protocol=path, sha=digest):
        return run(capsys, "study", "--root", str(root), "--protocol", str(protocol), "--protocol-sha256", sha, "--out", str(out), "--workers", "3")
    out = tmp_path / "j.json"
    code, result = study(out)
    raw = [p.read_bytes() for p in (out, T.paired_path(out), T.joint_path(out))]
    report, paired, joint = (json.loads(b) for b in raw)
    assert code == 0 and paired["report_sha256"] == joint["report_sha256"] == result["out_sha256"] == hashlib.sha256(raw[0]).hexdigest()
    assert (report["study"]["protocol_version"], report["study"]["evidence_label"], report["study"]["arms"]) == (3, "EXPLORATORY_DEVELOPMENT_ONLY", persistent)
    assert {k: joint[k] for k in ("universe_sha256", "scheduled", "excluded", "pairs")} == {k: whole[k] for k in ("universe_sha256", "scheduled", "excluded", "pairs")}
    assert (joint["fill_rule"], paired["fill_rule"], paired["intent_id"]) == ("EXACT", "EXACT", persistent[0]["intent_id"])
    assert report["native_binding"]["status"] == "BOUND" and str(tmp_path) not in b"".join(raw).decode()
    bound = dict(report=report, report_sha256=result["out_sha256"], trial_id="d" * 64, arms=persistent)
    assert RO.check_joint(raw[2], **bound) == joint
    for lost in (out, T.paired_path(out), T.joint_path(out)):  # each of the three files alone blocks a second run
        keep = {p: p.read_bytes() for p in (out, T.paired_path(out), T.joint_path(out)) if p != lost}
        for p in keep:
            p.unlink()
        assert study(out)[1]["code"] == "OUTPUT_EXISTS" and not any(p.exists() for p in keep)
        for p, data in keep.items():
            p.write_bytes(data)

    # A receipt of another report, trial, arm or universe, or with one point lost or counted twice, is refused.
    def forged(code_, change, **other):
        copy = json.loads(raw[2])
        change(copy)
        with pytest.raises(RO.CycleStop, match=code_):
            RO.check_joint(json.dumps(copy).encode(), **{**bound, **other})
    with pytest.raises(RO.CycleStop, match="JOINT_RECEIPT_MISSING"):
        RO.check_joint(None, **bound)
    keep = lambda c: None  # noqa: E731
    forged("JOINT_RECEIPT_INVALID", keep, report_sha256="0" * 64)
    forged("JOINT_RECEIPT_INVALID", keep, trial_id="0" * 64)
    forged("JOINT_RECEIPT_INVALID", keep, arms=joint_arms(("CHALLENGER", P("0.3", 10, "0.01")), *((a["role"], {k: a[k] for k in RO.PARAMETERS}) for a in persistent[1:])))
    forged("JOINT_RECEIPT_INVALID", lambda c: c.update(trial_id="0" * 64))
    forged("JOINT_POPULATION_MISMATCH", lambda c: c["arms"][2]["states"].update(filtered=c["arms"][2]["states"]["filtered"] + 1))
    forged("JOINT_RECEIPT_INVALID", lambda c: c.update(universe_sha256="0" * 64))
    forged("JOINT_RECEIPT_INVALID", lambda c: c.update(fill_rule="ROUNDED_V1"))
    forged("JOINT_RECEIPT_INVALID", lambda c: c.update(dates=["2026-11-19"]))
    forged("JOINT_RECEIPT_INVALID", lambda c: c.update(extra=1))
    forged("JOINT_RECEIPT_INVALID", lambda c: c["arms"][0].update(evaluation_id="0" * 64))
    forged("JOINT_RECEIPT_INVALID", lambda c: c["arms"][0].update(threshold="0.5"))
    forged("JOINT_RECEIPT_INVALID", lambda c: c["pairs"][0].update(arm=2))
    forged("JOINT_RECEIPT_INVALID", lambda c: c["pairs"][0]["hours"][0].__setitem__(3, "NaN"))
    forged("JOINT_POPULATION_MISMATCH", lambda c: c["arms"][1]["states"].update(priced=c["arms"][1]["states"]["priced"] + 1))
    forged("JOINT_POPULATION_MISMATCH", lambda c: c["arms"][1]["states"].update(priced=c["arms"][1]["states"]["priced"] - 1, censored=c["arms"][1]["states"]["censored"] + 1))
    forged("JOINT_POPULATION_MISMATCH", lambda c: c["arms"][0]["hours"].pop())
    forged("JOINT_POPULATION_MISMATCH", lambda c: c["pairs"][0]["hours"].append(c["pairs"][0]["hours"][0]))
    forged("JOINT_POPULATION_MISMATCH", lambda c: c["pairs"][0]["hours"][0].__setitem__(1, 10 ** 6))
    forged("JOINT_POPULATION_MISMATCH", lambda c: c["pairs"][0]["hours"].clear())

    # What the evaluator really writes for a thin, an empty and an inadequate study is sound evidence, never corruption.
    with monkeypatch.context() as patch:
        patch.setattr(T, "ProcessPoolExecutor", _InlinePool)
        thin = joint_arms(("CHALLENGER", P("0.9", 10, None, "500")), ("PARENT", P("0.9", 10)), ("NEIGHBOR", P("0.9", 30, None, "500")))
        empty = joint_arms(("CHALLENGER", P("0.9", 10, "0.01", "500", "SAME_SIDE")), ("PARENT", P("0.9", 10)), ("CONTROL", P("0.9", 10, "0.01", "500", "NOT_SAME_SIDE")))
        for name, arms, decisions, wanted in (("thin", thin, 1, "PRICED_SAMPLE_TOO_SMALL"), ("empty", empty, 1, "PRICED_SAMPLE_TOO_SMALL"), ("inadequate", persistent, 10 ** 9, "STUDY_NOT_ADEQUATE")):
            patch.setattr(T, "MIN_DECISIONS", decisions)
            target = tmp_path / f"{name}.json"
            assert study(target, *study_protocol_file(tmp_path, root, f"{name}_protocol.json", **three, arms=arms))[0] == 0
            data, second = target.read_bytes(), T.paired_path(target).read_bytes()
            written = json.loads(data)
            digest_ = hashlib.sha256(data).hexdigest()
            assert RC.economic_evidence(written, digest_, second, "JOINT") == (None, wanted)
            RC._same_challenger(RO.check_joint(T.joint_path(target).read_bytes(), report=written, report_sha256=digest_, trial_id="d" * 64, arms=arms)["arms"][0], second)
            assert json.loads(second)["population"]["priced"] < 100 or name == "inadequate"

    # Every wrong plan refuses before one data byte is read: the raw files are gone here.
    for source in sources:
        Path(source.path).unlink()

    def refused(expected, **changes):
        p, h = study_protocol_file(tmp_path, root, "bad.json", **{**three, "arms": persistent, **changes})
        assert study(tmp_path / "never.json", p, h)[1] == {"status": "REFUSED", "code": expected}
    refused("HF_L2_SOURCE_INVALID")  # the unchanged plan gets as far as the data
    refused("CHALLENGE_LOCKED", dates=["2026-11-19"])
    refused("CHALLENGE_LOCKED", dates=["2026-11-18", "2026-11-20"])
    refused("PARAMETER_OUTSIDE_GRID", family_size=1)
    refused("PARAMETER_OUTSIDE_GRID", fresh_seconds=5.0)
    refused("PROTOCOL_INVALID", max_spread="0.01")
    refused("PROTOCOL_INVALID", arms=KeyError)
    refused("PROTOCOL_INVALID", version=2)
    refused("ARMS_INVALID", arms=persistent[:1])
    refused("ARMS_INVALID", arms=levers + levers[2:3])
    refused("ARMS_INVALID", arms=persistent[::-1])
    refused("ARMS_DUPLICATE", arms=[levers[0], levers[1], dict(levers[0], role="NEIGHBOR")])
    refused("EXACT_REJECTED_HYPOTHESIS", arms=joint_arms(("CHALLENGER", P("0.5", 60)), ("PARENT", P("0.5", 30))))
    for change in (dict(threshold="0.4"), dict(horizon_seconds=45), dict(horizon_seconds=10.0), dict(max_spread="0.03"), dict(max_spread=0.01),
                   dict(min_entry_notional="50"), dict(persistence="ALWAYS"), dict(threshold=["0.3"])):
        refused("PARAMETER_OUTSIDE_GRID", arms=[dict(persistent[0], **change), *persistent[1:]])
    for change in (dict(intent_id="0" * 64), dict(claim="COMPARATOR"), dict(reuse_reason="because"), dict(extra=1)):
        refused("ARMS_INVALID", arms=[dict(persistent[0], **change), *persistent[1:]])
    refused("ARMS_INVALID", arms=[persistent[0], dict(persistent[1], claim="NEW", reuse_reason=None), persistent[2]])
    refused("ARMS_INVALID", arms=[levers[0], levers[1], dict(persistent[2], role="NEIGHBOR")])
    assert not (tmp_path / "never.json").exists()


# ── S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01: measured-only points and simulated risk (CONTROLLED_FIXTURE) ──


def test_wide_study_and_simulated_risk(tmp_path, capsys, monkeypatch) -> None:
    rows = study_books()
    for r in (r for hour in rows.values() for r in hour):
        for levels in (r["bids"], r["asks"]):
            levels[:1] = [dict(x, size=str(20 * int(x["size"]))) for x in levels[:1]]
    sources, P = study_sources(tmp_path, rows, "root/raw"), RO.point
    root = tmp_path / "root"
    (root / "receipts").mkdir()
    (root / "receipts" / "ACQUISITION_PLAN.json").write_text(json.dumps({
        "schema_id": T.PLAN_SCHEMA, "source": {"id": "x@" + H.HF_L2_PINNED_REVISION},
        "files": [{"path": f.object_name, "sha256": f.sha256, "bytes": f.byte_length} for f in sources]}), encoding="utf-8")
    monkeypatch.setattr(T, "ProcessPoolExecutor", _InlinePool)
    base = joint_arms(("CHALLENGER", P("0.3", 10, persistence="SAME_SIDE")), ("PARENT", P("0.3", 10)), ("CONTROL", P("0.3", 10, persistence="NOT_SAME_SIDE")))
    taken = {a["intent_id"] for a in base}
    extra = [("PROBE", p) for p in RO.domain() if RO.legal(p) and not RO.ordinary(p) and RO.intent_id(p) not in taken]
    wide = base + joint_arms(*extra)
    shape = dict(dates=["2026-11-18", "2026-11-19"], threshold=KeyError, horizon_seconds=KeyError)
    narrow_file, wide_file = (study_protocol_file(tmp_path, root, f"v{v}.json", version=v, arms=a, **shape) for v, a in ((3, base), (4, wide)))

    def command(name, protocol, out):
        return run(capsys, name, "--root", str(root), "--protocol", str(protocol[0]), "--protocol-sha256", protocol[1], "--out", str(out), "--workers", "3")
    read = lambda path: json.loads(path.read_bytes())  # noqa: E731
    small, large = tmp_path / "small.json", tmp_path / "large.json"
    assert command("study", narrow_file, small)[0] == command("study", wide_file, large)[0] == 0
    one, two = read(T.joint_path(small)), read(T.joint_path(large))
    # The extra points change nothing that was compared: the same universe, states, sums and pairs, under a new receipt version.
    assert (one["schema_id"], two["schema_id"]) == (RO.JOINT_SCHEMA, RO.JOINT_SCHEMA_PROBES) and len(two["arms"]) == len(wide) == 3 + 414
    assert all(one[k] == two[k] for k in ("universe_sha256", "scheduled", "excluded", "pairs"))
    assert [{k: a[k] for k in ("states", "hours", "points_sha256")} for a in one["arms"]] == [{k: a[k] for k in ("states", "hours", "points_sha256")} for a in two["arms"][:3]]
    assert read(T.paired_path(small))["hours"] == read(T.paired_path(large))["hours"] and read(small)["test"] == read(large)["test"]
    assert all(sum(a["states"].values()) == two["scheduled"] for a in two["arms"])
    # Each measured-only point has exactly the figures of its own study as a challenger.
    chosen = next(i for i, a in enumerate(two["arms"]) if i > 2 and a["states"]["priced"])
    own = {k: wide[chosen][k] for k in RO.PARAMETERS}
    alone = joint_arms(("CHALLENGER", own), ("PARENT", P("0.3", 10)), *([("CONTROL", dict(own, persistence="NOT_SAME_SIDE"))] if own["persistence"] == "SAME_SIDE" else []))
    if own["persistence"] != "NOT_SAME_SIDE":
        assert command("study", study_protocol_file(tmp_path, root, "alone.json", version=3, arms=alone, **shape), tmp_path / "alone.json.out.json")[0] == 0
        single = read(T.joint_path(tmp_path / "alone.json.out.json"))["arms"][0]
        assert {k: single[k] for k in ("states", "hours", "points_sha256")} == {k: two["arms"][chosen][k] for k in ("states", "hours", "points_sha256")}
    report = read(large)
    bound = dict(report=report, report_sha256=hashlib.sha256(large.read_bytes()).hexdigest(), trial_id="d" * 64, arms=wide)
    raw = T.joint_path(large).read_bytes()
    compared = RO.compare(RO.check_joint(raw, **bound), "0" * 64, report["study"]["z"])
    assert len(compared["probes"]) == 414 and all((p["facts"] is None) == (p["code"] is not None) for p in compared["probes"]) and "probes" not in RO.compare(
        RO.check_joint(T.joint_path(small).read_bytes(), report=read(small), report_sha256=hashlib.sha256(small.read_bytes()).hexdigest(), trial_id="d" * 64, arms=base), "0" * 64, report["study"]["z"])
    for change in (lambda c: c.update(schema_id=RO.JOINT_SCHEMA), lambda c: c["arms"].pop(), lambda c: c["arms"][9].update(role="NEIGHBOR"), lambda c: c["arms"][9]["states"].update(priced=10 ** 6)):
        copy = json.loads(raw)
        change(copy)
        with pytest.raises(RO.CycleStop, match="JOINT_"):
            RO.check_joint(json.dumps(copy).encode(), **bound)
    # A version and its arms belong together, and a used challenger is only the promoted one.
    promoted = [dict(base[0], claim="COMPARATOR", reuse_reason=RO.PROMOTED), *base[1:]]
    for version, arms, code in ((3, wide, "PROTOCOL_INVALID"), (4, base, "PROTOCOL_INVALID"), (3, promoted, "PROTOCOL_INVALID"), (4, wide + wide[-1:], "ARMS_DUPLICATE"),
                                (4, [*wide[:3], dict(wide[3], role="CONTROL")], "ARMS_INVALID"), (5, wide, "PROTOCOL_INVALID"), (True, wide, "PROTOCOL_INVALID")):
        got = command("study", study_protocol_file(tmp_path, root, "bad.json", version=version, arms=arms, **shape), tmp_path / "bad.out.json")[1]
        assert got == {"status": "REFUSED", "code": code}, (version, got)
    assert command("study", study_protocol_file(tmp_path, root, "ok.json", version=4, arms=promoted, **shape), tmp_path / "ok.out.json")[0] == 0

    # Simulated risk reads the same frozen protocol and prices the challenger's points only; it is advice about nothing live.
    out = tmp_path / "risk.json"
    code, result = command("simulate-risk", wide_file, out)
    found = read(out)
    assert code == 0 and result["out_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest() and not T.joint_path(out).exists()
    assert result["opportunities"] == two["arms"][0]["states"]["priced"] > 0 and found["fees"].startswith("UNKNOWN") and found["no_execution_authority"] is True
    assert found["simulation"]["mode"] == "PAPER_SIMULATION_ONLY" and len(found["simulation"]["runs"]) == 6 and found["intent_id"] == wide[0]["intent_id"]
    again = tmp_path / "again.json"
    assert command("simulate-risk", narrow_file, again)[0] == 0 and read(again)["simulation"] == found["simulation"]
    assert command("simulate-risk", wide_file, out)[1]["code"] == "OUTPUT_EXISTS"
    assert command("simulate-risk", study_protocol_file(tmp_path, root, "plain.json", threshold="0.3"), tmp_path / "x.json")[1]["code"] == "JOINT_PROTOCOL_REQUIRED"
    # Selling a token at its bid is buying the other token of the pair at one minus it, for the same shares and gain.
    from decimal import Decimal as D
    sold = T._opportunity(("0xm", ("1", "2")), 0, 10, -1, (D("0.40"), D("250"), D("0.35")))
    assert (sold["asset_id"], sold["entry_price"], sold["exit_price"], sold["quantity"]) == ("2", "0.60", "0.65", "250")


def test_joint_receipt_of_the_whole_cohort_is_written(tmp_path, capsys, monkeypatch) -> None:
    """The adopted cohort has 48 hours. Its joint receipt is larger than the bounded record encoder accepts, for four arms already."""
    P, claims = RO.point, {RO.intent_id(RO.point("0.5", 60)): {"measured": True}}
    arms = RO.build_arms(P("0.5", 60, "0.02"), P("0.5", 60), claims, False)
    whole = arms + [RO._arm("PROBE", p, claims) for p in RO.domain() if RO.legal(p) and not RO.ordinary(p) and RO.intent_id(p) not in {a["intent_id"] for a in arms}]
    for chosen in (arms, whole):
        joint = {"arms": [dict(role=a["role"], hours=[[h, 3, "0.1", "0.1"] for h in range(48)]) for a in chosen],
                 "pairs": [dict(arm=i, hours=[[h, 3, 3, "0.1", "0.1", "9", "9"] for h in range(48)]) for i in (0, 2, 3)]}
        with pytest.raises(ValueError, match="_LIMIT_EXCEEDED"):
            T.canonical_json_bytes(joint)
        monkeypatch.setattr(T, "cmd_study", lambda *a, j=joint: ({"verdict": "NO_SIGNAL"}, {"hours": []}, j))
        out = tmp_path / f"{len(chosen)}.json"
        code, result = run(capsys, "study", "--root", "x", "--protocol", "x", "--protocol-sha256", "0" * 64, "--out", str(out))
        assert code == 0 and json.loads(T.joint_path(out).read_bytes()) == dict(joint, report_sha256=result["out_sha256"])
    small = {"b": ["1.5", 2, None, True], "a": "x"}
    assert RO.canonical(small) == T.canonical_json_bytes(small)  # the same bytes as before wherever both can write
