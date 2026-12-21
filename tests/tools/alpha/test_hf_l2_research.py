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
