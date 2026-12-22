"""S10-CAP-HF-L2-RESEARCH-01 R001/R004/R005: offline HF-L2 research tool.

Fixture roots mirror the owner-private layout (receipts + raw/<revision>/<object>); the real
dataset never enters the repository.
"""

from __future__ import annotations

import ast
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import tools.alpha.run_hf_l2_research as T
from src.data_layer.analytical_research import hf_l2 as H
from tests.data_layer.test_hf_l2 import TOKEN_A, default_books, trade, write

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
        report = {"grid": {"valid_pairs": pairs}, "verdict": "x",
                  "test": {"signals_scored": scored, "mean_signed_markout":
                           {"mean": mean, "hour_clustered_se": se, "ci95_clustered": [mean - 1.96 * se, mean + 1.96 * se]}}}
        monkeypatch.setattr(T, "diagnostic", lambda ds, params=None: (report, {}))
        monkeypatch.setattr(T, "native_binding", lambda *a, **k: {"status": "NOT_BOUND"})
        target = tmp_path / f"v{mean}-{se}-{scored}-{pairs}.json"
        T.cmd_study(root, path, digest, target, 1)
        return T.cmd_study(root, path, digest, target, 1)["verdict"]
    assert fake(0.025, 0.01) == "NO_SIGNAL"  # 95 % excludes 0, Bonferroni (z 3.14) does not
    assert fake(0.04, 0.01) == "SIGNAL_DEVELOPMENT_ONLY"
    assert fake(-0.04, 0.01) == "SIGNAL_DEVELOPMENT_ONLY"  # excludes zero; economics decides later
    assert fake(0.04, 0.01, scored=99) == "NO_SIGNAL"
    assert fake(0.04, 0.01, pairs=999) == "INADEQUATE_DATA"
