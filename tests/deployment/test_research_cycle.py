"""S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 R001-R007: the bounded autonomous research cycle.

Every test builds the production layout in a temporary tree with production permissions (0750 state
root, read-only 0550/0440 sources, a non-writable record directory), runs the real operator, and runs
the HF-L2 lane as the real ``run_hf_l2_research.py study`` subprocess with its native argv. The uid-0
trust rule is exercised by replacing one module constant in-process; its production value is asserted.
Linux-only (flock, process groups, POSIX permissions); elsewhere the module skips with that reason.
S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01 R003/R004 use a CONTROLLED_FIXTURE source: it proves the
mechanism, never a profit. Provider calls do not exist here; the specialist intake lane is exercised with a fixture batch only.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid"),
                                reason="Linux-only: flock, process groups and POSIX ownership")

from src.data_layer.analytical_research import alpha_factory as AF  # noqa: E402
from src.data_layer.analytical_research import alpha_factory_registry as AR  # noqa: E402
from src.data_layer.analytical_research import hf_l2 as H  # noqa: E402
from src.data_layer.analytical_research import research_cycle as RC  # noqa: E402
from tests.data_layer.test_hf_l2 import TOKEN_A, TOKEN_B, book, default_books, trade, write  # noqa: E402
import tools.alpha.run_hf_l2_research as HF  # noqa: E402
from tools.deployment import run_research_cycle as R  # noqa: E402
from tools.deployment import runtime_baseline as RB  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SYSTEMD = REPO / "tools" / "deployment" / "systemd"
RELEASE = "e" * 40
NOW = 1_800_000_000 * 1_000_000_000  # 2027-01-15T08:00:00Z
DAY = 86_400


def utc(ns: int) -> str:
    return RC.ns_utc(ns)


# ------------------------------------------------------------------ world

def _readonly(path: Path) -> None:
    for current, dirs, files in os.walk(path):
        for name in files:
            if not (Path(current) / name).is_symlink():
                os.chmod(Path(current) / name, 0o440)
        os.chmod(current, 0o550)


def _writable(path: Path) -> None:
    for current, dirs, files in os.walk(path):
        os.chmod(current, 0o750)
        for name in files:
            if not (Path(current) / name).is_symlink():
                os.chmod(Path(current) / name, 0o640)


def _hf_source(base: Path, hours: dict | None = None) -> Path:
    """The native HF-L2 owner layout over both development dates: receipts + raw/<rev>/data/..."""
    tmp = base / "hfbuild"
    day2 = [book(t, DAY + at, b, a, rowid=100 + i) for i, (t, at, b, a) in enumerate([
        (TOKEN_A, 28, [("0.40", "100")], [("0.42", "10")]), (TOKEN_B, 28, [("0.58", "10")], [("0.60", "100")])])]
    files = [write(tmp, default_books(), root_name="src/raw"),
             write(tmp, [trade(TOKEN_A, 40, rowid=1)], table="trades", root_name="src/raw"),
             write(tmp, day2, day="2026-11-19", root_name="src/raw")] if hours is None else [
        write(tmp, rows, day=day, hour=hour, root_name="src/raw") for (day, hour), rows in sorted(hours.items())]
    root = tmp / "src"
    (root / "receipts").mkdir()
    plan = {"schema_id": HF.PLAN_SCHEMA, "source": {"id": "huggingface:ithiria894/polymarket-l2-orderbook@"
                                                    + H.HF_L2_PINNED_REVISION},
            "files": [{"path": f.object_name, "sha256": f.sha256, "bytes": f.byte_length} for f in files]}
    (root / "receipts" / "ACQUISITION_PLAN.json").write_text(json.dumps(plan), encoding="utf-8")
    (root / "receipts" / "DEVELOPMENT_PROTOCOL.json").write_text(json.dumps({"schema_id": HF.PROTOCOL_SCHEMA,
                                                                            "version": 1}), encoding="utf-8")
    manifest = "".join(f"{f.sha256}  {f.object_name}\n" for f in sorted(files, key=lambda f: f.object_name))
    (root / "MANIFEST.sha256").write_text(manifest, encoding="utf-8")
    (root / "SOURCE.json").write_text(json.dumps({"source_id": RC.HF_SOURCE_ID, "status": "ADMITTED_FOR_RESEARCH",
                                                  "canonical_pit": False}), encoding="utf-8")
    target = base / "var/lib/polymarket/local_data/research_sources" / "hf_l2_fixture"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(root), str(target))
    _readonly(target)
    return target


def _plain_source(base: Path, name: str, source_id: str) -> Path:
    target = base / "var/lib/polymarket/local_data/research_sources" / name
    (target / "data").mkdir(parents=True)
    (target / "data" / "a.json").write_bytes(b'{"a": 1}\n')
    digest = hashlib.sha256(b'{"a": 1}\n').hexdigest()
    (target / "MANIFEST.sha256").write_text(f"{digest}  a.json\n", encoding="utf-8")
    (target / "SOURCE.json").write_text(json.dumps({"source_id": source_id, "status": "ADMITTED_FOR_RESEARCH",
                                                    "canonical_pit": False}), encoding="utf-8")
    _readonly(target)
    return target


def _adopted_records() -> list:
    def ok(result):
        assert result.is_valid, result.error_codes
        return result.record
    records = []
    for key, state, mech in (("hf", "EXECUTION_UNECONOMIC", "top-of-book-imbalance-markout"),
                             ("weather", "DATA_INSUFFICIENT", "ndfd-forecast-vs-market-plan01")):
        z = hashlib.sha256(key.encode()).hexdigest()
        src = ok(AF.build_research_source_reference(dict(
            source_kind="REPO_EVIDENCE_ID", source_class="REPO_EVIDENCE", source_locator=f"side27-return-zip:sha256:{z}",
            title=key, observed_at="2026-12-21T00:00:00Z", content_sha256=z, provenance="fixture")))
        cand = ok(AF.build_opportunity_candidate(dict(
            candidate_version="1", title=key, research_question=f"q {key}", thesis="t", subject_refs=[src.source_reference_id],
            evidence_lanes=["MICROSTRUCTURE"], scope_key=key, mechanism_hint=mech,
            novelty_dimensions=dict(subject_keys=[key], scope_key=key, mechanism_key=mech),
            discovery_provenance="fixture", human_review_required=True)))
        fam = ok(AF.build_hypothesis_family(dict(
            family_version="1", family_name=f"{key}:{mech}", mechanism_key=mech, mechanism_dimensions=dict(scope=key),
            falsifiable_theme=f"q {key}", predecessor_family_id=None, creation_provenance="fixture",
            human_review_required=True)))
        ep = ok(AF.build_research_episode(dict(
            episode_version="1", candidate_id=cand.candidate_id, hypothesis_family_id=fam.hypothesis_family_id,
            predecessor_episode_id=None, reopened_episode_id=None, result_state=state, confidence_label="low",
            evidence_lanes=["MICROSTRUCTURE"], exact_scope=dict(lane=key, exact_hypothesis=f"q {key}"),
            evidence_regime=dict(kind="retrospective", evidence_level="manual_diagnostic", decision=state), research_question=f"q {key}", thesis="t",
            tested_assumptions=["t"], evidence_for=[], evidence_against=["a"], uncertainties=["u"], known_missing_data=["m"],
            falsification_checks_performed=["f"], limitations=["l"], what_would_change_the_conclusion=["w"],
            suggested_next_research_steps=["s"], source_reference_ids=[src.source_reference_id],
            deterministic_evidence_refs=[f"side27-return-zip:sha256:{z}"], material_change_basis=[],
            producer_type="HUMAN_RESEARCH", producer_version="fixture", producer_receipt_ref=None,
            research_as_of="2026-12-21T00:00:00Z", creation_provenance="fixture", human_review_required=True)))
        records += [src, cand, fam, ep]
    return records


class World:
    def __init__(self, base: Path, monkeypatch, hours: dict | None = None) -> None:
        self.base, self.mp = base, monkeypatch
        self.state = base / "var/lib/polymarket/research_ops"
        self.state.mkdir(parents=True)
        os.chmod(self.state, 0o750)
        self.pilot_dir = base / "etc/polymarket/research-pilot"
        self.pilot_dir.mkdir(parents=True)
        memory = base / "var/lib/polymarket/local_data/research_memory"
        memory.mkdir(parents=True)
        self.registry = memory / "alpha_registry.sqlite3"
        assert AR.initialize_alpha_factory_registry(self.registry).is_valid
        assert AR.append_alpha_factory_records(self.registry, _adopted_records()).is_valid
        self.hf = _hf_source(base, hours)
        self.foot = _plain_source(base, "openfootball_fixture", "openfootball_fixture")
        self.now = NOW
        monkeypatch.setattr(R, "STATE_ROOT", self.state)
        monkeypatch.setattr(R, "PILOT_DIR", self.pilot_dir)
        monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid())
        monkeypatch.setattr(R, "active_release", lambda: RELEASE)
        monkeypatch.setattr(R, "memory_available_bytes", lambda: 8 << 30)
        monkeypatch.setattr(R, "_now_ns", lambda: self.now)
        self.write_pilot()
        os.chmod(self.pilot_dir, 0o755)

    def entry(self, path: Path, source_id: str) -> dict:
        return {"source_id": source_id, "directory": str(path),
                "source_json_sha256": hashlib.sha256((path / "SOURCE.json").read_bytes()).hexdigest(),
                "manifest_sha256": hashlib.sha256((path / "MANIFEST.sha256").read_bytes()).hexdigest()}

    def pilot(self, **changes) -> dict:
        record = {"schema_id": RC.PILOT_SCHEMA, "pilot_id": "pilot-01", "release_sha": RELEASE,
                  "valid_from": utc(NOW - 3600 * 10 ** 9), "valid_until": utc(NOW + 60 * 3600 * 10 ** 9),
                  "interval_seconds": 10800, "max_starts": 24, "cycle_budget_seconds": 600,
                  "disk_floor_bytes": 1, "memory_floor_bytes": 1, "registry_path": str(self.registry),
                  "sources": [self.entry(self.hf, RC.HF_SOURCE_ID), self.entry(self.foot, "openfootball_fixture")],
                  "sealed_paths": list(RC.SEALED_FIXED), "lanes": [RC.LANE_HF], "specialist_sets": []}
        record.update(changes)
        return record

    def write_pilot(self, record: dict | None = None, raw: bytes | None = None) -> bytes:
        data = raw if raw is not None else RC.canonical(record or self.pilot())
        path = self.pilot_dir / "pilot.json"
        os.chmod(self.pilot_dir, 0o755)
        if path.exists():
            os.chmod(path, 0o644)
        path.write_bytes(data)
        os.chmod(path, 0o644)
        return data

    def tick(self) -> tuple[int, dict]:
        return run(["tick"])

    def ledger(self) -> list[dict]:
        data = (self.state / "ledger.jsonl").read_bytes() if (self.state / "ledger.jsonl").exists() else b""
        return RC.replay_ledger(data)[0]


def run(argv) -> tuple[int, dict]:
    import io
    import contextlib
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = R.main(argv)
    return code, json.loads(buffer.getvalue().strip().splitlines()[-1])


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    yield w
    for path in (tmp_path / "var/lib/polymarket/local_data/research_sources",):
        if path.exists():
            _writable(path)


def kinds(world) -> list[str]:
    return [e["kind"] for e in world.ledger()]


# ------------------------------------------------------------------ R001

def test_pilot_authority_and_limits(world, monkeypatch):
    assert (R.TRUSTED_OWNER_UID, R.STATE_ROOT, R.PILOT_DIR) != (0, Path("/var/lib/polymarket/research_ops"),
                                                                Path("/etc/polymarket/research-pilot"))
    monkeypatch.undo()
    assert R.TRUSTED_OWNER_UID == 0 and R.STATE_ROOT == Path("/var/lib/polymarket/research_ops")
    assert R.PILOT_DIR == Path("/etc/polymarket/research-pilot")
    world = World(world.base / "w2", monkeypatch)

    def blocked(code, kind="BLOCKED"):
        before = len(world.ledger())
        rc, out = world.tick()
        assert rc == 0 and (out["status"], out["code"]) == (kind, code), out
        new = world.ledger()[before:]
        assert [e["kind"] for e in new] == [kind] and not (world.state / "trials").exists()

    record = world.pilot_dir / "pilot.json"
    os.chmod(record, 0o666)
    blocked("PILOT_RECORD_UNTRUSTED")
    os.chmod(record, 0o644)
    os.chmod(world.pilot_dir, 0o777)
    blocked("PILOT_RECORD_UNTRUSTED")
    os.chmod(world.pilot_dir, 0o755)
    monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid() + 1)
    blocked("PILOT_RECORD_UNTRUSTED")
    monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid())
    record.rename(world.pilot_dir / "real.json")
    record.symlink_to(world.pilot_dir / "real.json")
    blocked("PILOT_RECORD_UNTRUSTED")
    record.unlink()
    blocked("PILOT_RECORD_MISSING")
    for bad in (dict(valid_until=utc(NOW + 73 * 3600 * 10 ** 9)), dict(max_starts=25), dict(cycle_budget_seconds=5401),
                dict(interval_seconds=3600), dict(sealed_paths=["data-03"]), dict(lanes=["SHELL"]),
                dict(registry_path="/var/lib/polymarket/controlled_research/x.sqlite3"), dict(pilot_id="../x"),
                dict(extra=1), dict(release_sha="E" * 40)):
        world.write_pilot(world.pilot(**bad))
        blocked("PILOT_RECORD_INVALID")
    world.write_pilot(raw=b"{not json")
    blocked("PILOT_RECORD_INVALID")
    world.write_pilot(world.pilot(release_sha="f" * 40))
    blocked("PILOT_FOREIGN_RELEASE")
    world.write_pilot(world.pilot(valid_from=utc(NOW + 3600 * 10 ** 9), valid_until=utc(NOW + 7200 * 10 ** 9)))
    blocked("PILOT_NOT_YET_VALID")
    world.write_pilot(world.pilot(valid_from=utc(NOW - 7200 * 10 ** 9), valid_until=utc(NOW - 3600 * 10 ** 9)))
    blocked("PILOT_EXPIRED", "PAUSED")
    world.write_pilot(world.pilot(disk_floor_bytes=1 << 49))
    blocked("DISK_BELOW_FLOOR", "STOPPED")
    world.write_pilot(world.pilot())
    monkeypatch.setattr(R, "memory_available_bytes", lambda: None)
    blocked("MEMORY_BELOW_FLOOR", "STOPPED")
    monkeypatch.setattr(R, "memory_available_bytes", lambda: 8 << 30)
    assert run(["stop"])[1]["status"] == "STOP_FILE_PRESENT"
    blocked("STOP_FILE_PRESENT", "STOPPED")
    (world.state / "STOP").unlink()
    # Budget: max_starts counts every START; the record cannot be swapped under the same pilot id.
    world.write_pilot(world.pilot(max_starts=2, lanes=[]))
    assert world.tick()[1]["status"] == "NO_ELIGIBLE_CANDIDATE"
    assert world.tick()[1]["status"] == "NO_ELIGIBLE_CANDIDATE"
    blocked("STARTS_EXHAUSTED", "PAUSED")
    world.write_pilot(world.pilot(max_starts=24, lanes=[]))
    blocked("PILOT_RECORD_CHANGED")
    assert kinds(world).count("START") == 2

    # authorize: uid 0, interactive terminal and the typed digest of the exact record.
    candidate = world.base / "candidate.json"
    data = RC.canonical(world.pilot(pilot_id="pilot-02"))
    candidate.write_bytes(data)
    monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid() + 1)
    assert run(["authorize", "--record", str(candidate)])[1]["code"] == "OWNER_ROOT_REQUIRED"
    monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid())
    assert run(["authorize", "--record", str(candidate)])[1]["code"] == "OPERATOR_TERMINAL_REQUIRED"
    monkeypatch.setattr(R, "_typed_digest", lambda: "0" * 64)
    assert run(["authorize", "--record", str(candidate)])[1]["code"] == "TYPED_DIGEST_MISMATCH"
    monkeypatch.setattr(R, "_typed_digest", lambda: hashlib.sha256(data).hexdigest())
    code, out = run(["authorize", "--record", str(candidate)])
    assert code == 0 and out["status"] == "PILOT_RECORD_INSTALLED" and out["pilot_id"] == "pilot-02"
    installed = world.pilot_dir / "pilot.json"
    assert installed.read_bytes() == data and stat.S_IMODE(installed.stat().st_mode) == 0o644
    assert stat.S_IMODE(world.pilot_dir.stat().st_mode) == 0o755
    candidate.write_bytes(RC.canonical(world.pilot(release_sha="f" * 40)))
    monkeypatch.setattr(R, "_typed_digest", lambda: hashlib.sha256(candidate.read_bytes()).hexdigest())
    assert run(["authorize", "--record", str(candidate)])[1]["code"] == "PILOT_FOREIGN_RELEASE"


# ------------------------------------------------------------------ R002

def test_locked_restart_safe_ledger(world, monkeypatch):
    import fcntl
    # Overlap: a tick that cannot take the lock writes bounded telemetry only, never the ledger.
    with open(world.state / "cycle.lock", "ab") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert world.tick() == (0, {"command": "tick", "status": "OVERLAP_SKIPPED"})
        assert not (world.state / "ledger.jsonl").exists()
        lines = (world.state / "overlap.jsonl").read_bytes().splitlines()
        assert len(lines) == 1 and len(lines[0]) <= 512
        (world.state / "overlap.jsonl").write_bytes(b"x" * (R.OVERLAP_MAX_BYTES - 10))
        world.tick()
        assert (world.state / "overlap.jsonl").stat().st_size == R.OVERLAP_MAX_BYTES - 10  # capped
        fcntl.flock(held.fileno(), fcntl.LOCK_UN)

    # Crash after the claim and before any receipt: the next tick closes the start and the trial exactly once.
    real = R.run_lane

    def crash(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(R, "run_lane", crash)
    with pytest.raises(KeyboardInterrupt):
        world.tick()
    first = world.ledger()
    assert [e["kind"] for e in first] == ["START", "TRIAL"]
    crashed = first[1]["trial_id"]
    assert (world.state / "trials" / crashed / "claim").exists()
    monkeypatch.setattr(R, "run_lane", real)
    world.now += 3 * 3600 * 10 ** 9
    rc, out = world.tick()
    assert rc == 0 and out["status"] == "TRIAL_COMPLETE"
    after = world.ledger()
    assert [e["kind"] for e in after[2:4]] == ["INTERRUPTED", "OUTCOME"]
    assert after[3]["trial_id"] == crashed and after[3]["outcome"] == "INCONCLUSIVE"
    assert after[3]["reasons"] == ["INTERRUPTED"] and after[3]["reconciled"] is True
    outcomes = [e for e in after if e["kind"] == "OUTCOME"]
    assert len({e["trial_id"] for e in outcomes}) == len(outcomes) == 2  # never a second outcome
    trials = [e for e in after if e["kind"] == "TRIAL"]
    assert len({e["trial"]["card_id"] for e in trials}) == 2  # the crashed card is never re-run

    # Crash after the native receipt and before the ledger: reconciled from the receipt, not re-run.
    def receipt_then_crash(*args, **kwargs):
        real(*args, **kwargs)
        raise KeyboardInterrupt
    monkeypatch.setattr(R, "run_lane", receipt_then_crash)
    world.now += 3 * 3600 * 10 ** 9
    with pytest.raises(KeyboardInterrupt):
        world.tick()
    pending = world.ledger()[-1]
    assert pending["kind"] == "TRIAL" and (world.state / "trials" / pending["trial_id"] / "out.json").exists()
    monkeypatch.setattr(R, "run_lane", lambda *a, **k: pytest.fail("a claimed trial was re-run"))
    world.write_pilot(world.pilot(lanes=[]))  # same pilot id, different record: reconcile still happens first
    rc, out = world.tick()
    assert out["code"] == "PILOT_RECORD_CHANGED"
    reconciled = [e for e in world.ledger() if e["kind"] == "OUTCOME"][-1]
    assert reconciled["trial_id"] == pending["trial_id"] and reconciled["reconciled"] is True
    assert reconciled["receipt_sha256"] == hashlib.sha256(
        (world.state / "trials" / pending["trial_id"] / "out.json").read_bytes()).hexdigest()
    assert run(["verify"])[1]["status"] == "VERIFIED"

    # Tampering anywhere in the chain refuses every command that reads it.
    ledger = world.state / "ledger.jsonl"
    good = ledger.read_bytes()
    lines = good.splitlines(keepends=True)
    edited = good.replace(b'"reasons":["INTERRUPTED"]', b'"reasons":["TIMEOUT"]', 1)  # canonical, chain-only
    assert edited != good and RC.canonical(json.loads(edited.splitlines()[3])) == edited.splitlines()[3]
    for bad in (edited, good.replace(b'"INTERRUPTED"', b'"INTERRUPTEX"', 1), b"".join(lines[:2] + lines[3:]),
                b"".join([lines[1], lines[0]] + lines[2:]), b"".join(lines[:2] + [lines[1]] + lines[2:]),
                good[:-1]):
        ledger.write_bytes(bad)
        for command in (["tick"], ["status"], ["verify"]):
            assert run(command) == (1, {"command": command[0], "status": "REFUSED", "code": "LEDGER_INVALID"})
    ledger.write_bytes(good)
    trial_file = world.state / "trials" / crashed / "trial.json"
    trial_file.write_bytes(trial_file.read_bytes().replace(b"taker", b"maker"))
    assert run(["verify"])[1]["code"] == "TRIAL_REWRITTEN"

    # The deadline kills the whole process group.
    marker = world.base / "grandchild.txt"
    grandchild = world.base / "grandchild.py"
    grandchild.write_text(f"import time\ntime.sleep(3)\nopen({str(marker)!r}, 'w').write('x')\n", encoding="utf-8")
    parent = world.base / "parent.py"
    parent.write_text(f"import subprocess, sys, time\nsubprocess.Popen([sys.executable, {str(grandchild)!r}])\n"
                      "time.sleep(60)\n", encoding="utf-8")
    argv = [sys.executable, str(parent)]
    started = time.monotonic()
    monkeypatch.setattr(R, "_now_ns", time.time_ns)
    assert R.run_child(argv, time.time_ns() + 2 * 10 ** 9) == ("TIMEOUT", None)
    assert time.monotonic() - started < 10
    time.sleep(4)
    assert not marker.exists()
    assert R.run_child(argv, time.time_ns()) == ("TIMEOUT", None)  # no budget left: nothing starts


# ------------------------------------------------------------------ R003

def test_admitted_source_verification(world):
    pilot = world.pilot()
    verdicts = R.verify_sources(pilot)
    hf = verdicts[RC.HF_SOURCE_ID]
    assert hf["status"] == "ADMITTED_FOR_RESEARCH" and hf["payload_base"] == f"raw/{H.HF_L2_PINNED_REVISION}"
    assert hf["files"] == 3 and {r["path"] for r in hf["receipts"]} == {"receipts/ACQUISITION_PLAN.json",
                                                                         "receipts/DEVELOPMENT_PROTOCOL.json"}
    assert verdicts["openfootball_fixture"]["payload_base"] == "data"

    pinned = world.pilot()

    def mutate(action, code, repin=False):
        _writable(world.foot)
        undo = action(world.foot)
        _readonly(world.foot)
        got = R.verify_sources(world.pilot() if repin else pinned)["openfootball_fixture"]
        assert (got["status"], got.get("code")) == ("BLOCKED", code), got
        _writable(world.foot)
        undo()
        _readonly(world.foot)
        assert R.verify_sources(world.pilot())["openfootball_fixture"]["status"] == "ADMITTED_FOR_RESEARCH"

    def alter(root):
        (root / "data/a.json").write_bytes(b'{"a": 2}\n')
        return lambda: (root / "data/a.json").write_bytes(b'{"a": 1}\n')

    def remove(root):
        (root / "data/a.json").unlink()
        return lambda: (root / "data/a.json").write_bytes(b'{"a": 1}\n')

    def extra(root):
        (root / "data/b.json").write_bytes(b"{}")
        return lambda: (root / "data/b.json").unlink()

    def link(root):
        (root / "data/l.json").symlink_to("/etc/hostname")
        return lambda: (root / "data/l.json").unlink()

    def sealed(root):
        (root / "data/challenge").mkdir()
        (root / "data/challenge/x.json").write_bytes(b"{}")
        return lambda: shutil.rmtree(root / "data/challenge")

    def descriptor(root):
        old = (root / "SOURCE.json").read_bytes()
        (root / "SOURCE.json").write_bytes(old.replace(b"ADMITTED", b"REVOKED"))
        return lambda: (root / "SOURCE.json").write_bytes(old)

    def top_extra(root):
        (root / "notes.txt").write_bytes(b"x")
        return lambda: (root / "notes.txt").unlink()
    mutate(alter, "SOURCE_ALTERED")
    mutate(remove, "SOURCE_FILE_MISSING")
    mutate(extra, "SOURCE_EXTRA_FILE")
    mutate(link, "SOURCE_SYMLINK_OR_SPECIAL")
    mutate(sealed, "SOURCE_SEALED_PATH")
    mutate(descriptor, "SOURCE_ALTERED")
    mutate(descriptor, "SOURCE_DESCRIPTOR_INVALID", repin=True)
    mutate(top_extra, "SOURCE_EXTRA_FILE")
    # A pinned digest the files do not match, a missing directory and a sealed directory in the record refuse.
    entry = dict(world.entry(world.foot, "openfootball_fixture"), manifest_sha256="0" * 64)
    assert R.verify_sources(world.pilot(sources=[entry]))["openfootball_fixture"]["code"] == "SOURCE_ALTERED"
    gone = dict(entry, directory=str(world.base / "missing"))
    assert R.verify_sources(world.pilot(sources=[gone]))["openfootball_fixture"]["code"] == "SOURCE_FILE_MISSING"
    with pytest.raises(RC.CycleStop, match="PILOT_RECORD_INVALID"):
        RC.validate_pilot(RC.canonical(world.pilot(sources=[dict(entry, directory="/data/data-03/x")])))
    # Sources are read in place: nothing under the state root is a copy of source bytes.
    world.tick()
    copied = {p.name for p in world.state.rglob("*.parquet")}
    assert not copied and stat.S_IMODE(world.hf.stat().st_mode) == 0o550


@pytest.fixture
def content_access(monkeypatch):
    """(device, inode) of every file really opened and really read in this process, however it was addressed."""
    import builtins
    import io
    opened, read = set(), set()
    real_os_open, real_os_read, real_open = os.open, os.read, io.open

    def note(target, fd):
        info = os.fstat(fd)
        target.add((info.st_dev, info.st_ino))

    def os_open(*args, **kwargs):
        fd = real_os_open(*args, **kwargs)
        note(opened, fd)
        return fd

    def os_read(fd, size):
        note(read, fd)
        return real_os_read(fd, size)

    def text_open(*args, **kwargs):
        handle = real_open(*args, **kwargs)
        note(opened, handle.fileno())
        note(read, handle.fileno())
        return handle
    monkeypatch.setattr(os, "open", os_open)
    monkeypatch.setattr(os, "read", os_read)
    monkeypatch.setattr(io, "open", text_open)
    monkeypatch.setattr(builtins, "open", text_open)
    return opened, read


def _inode(path: Path) -> tuple[int, int]:
    info = os.stat(path)
    return info.st_dev, info.st_ino


def test_source_admission_precedes_content(world, monkeypatch, content_access):
    """SIDE27 F01: a sealed or escaped path refuses from metadata; its content is never opened or hashed."""
    opened, read = content_access
    foot, name = world.foot, "openfootball_fixture"
    pilot = world.pilot()
    outside = world.base / "outside"
    outside.mkdir()
    reserved = outside / "reserved.json"  # a stand-in: no real sealed data is used
    reserved.write_bytes(b'{"reserved": true}\n')
    legitimate = {_inode(p) for p in foot.rglob("*") if p.is_file()}

    def verdict(record=None):
        opened.clear()
        read.clear()
        return R.verify_sources(record or pilot)[name]
    # Positive control: the admitted tree is really read through the spied calls, every file of it.
    assert verdict()["status"] == "ADMITTED_FOR_RESEARCH" and legitimate <= read and legitimate <= opened
    assert all(v["status"] == "ADMITTED_FOR_RESEARCH" for v in R.verify_sources(pilot).values())

    def refused(code, build, payload=None):
        """``build`` places the item and returns its undo; nothing in the refused tree may be opened."""
        _writable(foot)
        undo = build()
        _readonly(foot)
        hidden = {_inode(p) for p in (payload or [])} | {_inode(reserved)}
        got = verdict()
        assert (got["status"], got.get("code")) == ("BLOCKED", code), got
        assert not hidden & (opened | read)  # the sealed or escaped payload
        assert not legitimate & (opened | read)  # admission is complete before the first content byte
        _writable(foot)
        undo()
        _readonly(foot)
        assert verdict()["status"] == "ADMITTED_FOR_RESEARCH"
    for relative in ("data/2026-11-20/00.parquet", "data/nested/books/2026-11-22.parquet", "data/DATA-03/rows.json",
                     "receipts/data_03.json", "aaa/challenge/deep/x.json", "data/Evaluation/scores.json"):
        target = foot / relative

        def sealed(target=target):
            top = next(p for p in (target, *target.parents) if p.parent.exists())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"stand-in")
            return lambda: shutil.rmtree(top) if top.is_dir() else top.unlink()
        _writable(foot)
        undo = sealed()
        _readonly(foot)
        inodes = {_inode(p) for p in (target, *target.parents) if foot in p.parents and RC.sealed_hit(
            p.relative_to(foot).as_posix(), RC.SEALED_FIXED)}
        assert _inode(target) in inodes
        assert verdict()["code"] == "SOURCE_SEALED_PATH"
        assert not inodes & (opened | read), "sealed payload was opened"
        assert not legitimate & (opened | read), "content was read before admission"
        _writable(foot)
        undo()
        _readonly(foot)
        assert verdict()["status"] == "ADMITTED_FOR_RESEARCH"

    def replaced_by_link(relative, target):
        def build():
            path, parked = foot / relative, outside / "parked"
            path.rename(parked)
            path.symlink_to(target)
            return lambda: (path.unlink(), parked.rename(path))
        return build
    copies = {}
    for control in ("SOURCE.json", "MANIFEST.sha256"):  # same bytes outside: only the link is wrong
        copies[control] = outside / control
        copies[control].write_bytes((foot / control).read_bytes())
        refused("SOURCE_SYMLINK_OR_SPECIAL", replaced_by_link(control, copies[control]), [copies[control]])
    refused("SOURCE_SYMLINK_OR_SPECIAL", replaced_by_link("data/a.json", reserved))

    def linked_directory():
        (foot / "data/more").symlink_to(outside, target_is_directory=True)
        return lambda: (foot / "data/more").unlink()
    refused("SOURCE_SYMLINK_OR_SPECIAL", linked_directory)

    def fifo():
        os.mkfifo(foot / "data/pipe")
        return lambda: (foot / "data/pipe").unlink()
    refused("SOURCE_SYMLINK_OR_SPECIAL", fifo)

    # A second name for a payload or control file refuses from metadata, although every byte is admissible.
    for relative in ("data/a.json", "MANIFEST.sha256"):
        def hard_link(relative=relative):
            os.link(foot / relative, outside / "second-name")
            return lambda: (outside / "second-name").unlink()
        refused("SOURCE_SYMLINK_OR_SPECIAL", hard_link)

    # A linked root and a linked ancestor refuse although every byte behind them is admissible.
    entry = world.entry(foot, name)
    (world.base / "root_link").symlink_to(foot, target_is_directory=True)
    (world.base / "ancestor_link").symlink_to(foot.parent, target_is_directory=True)
    for directory in (world.base / "root_link", world.base / "ancestor_link" / foot.name):
        got = verdict(world.pilot(sources=[dict(entry, directory=str(directory))]))
        assert got["code"] == "SOURCE_SYMLINK_OR_SPECIAL" and not legitimate & (opened | read)
    got = verdict(world.pilot(sources=[dict(entry, directory=str(outside / "data-03"))]))
    assert got["code"] == "SOURCE_SEALED_PATH" and not opened

    # A path swapped after admission: a link is not followed, another file is refused before its first byte.
    real_scan, only_foot = R._scan, world.pilot(sources=[entry])
    for swap, code in ((lambda p: p.symlink_to(reserved), "SOURCE_SYMLINK_OR_SPECIAL"),
                       (lambda p: os.link(reserved, p), "SOURCE_ALTERED")):  # after the scan, by identity
        def swapped(root_fd, sealed, swap=swap):
            found = real_scan(root_fd, sealed)
            _writable(foot)
            (foot / "data/a.json").rename(outside / "parked")
            swap(foot / "data/a.json")
            return found
        monkeypatch.setattr(R, "_scan", swapped)
        assert verdict(only_foot)["code"] == code and _inode(reserved) not in read
        monkeypatch.setattr(R, "_scan", real_scan)
        (foot / "data/a.json").unlink()
        (outside / "parked").rename(foot / "data/a.json")
        _readonly(foot)

    # A blocked HF-L2 source starts no study: no child process, no trial, nothing claimed.
    monkeypatch.setattr(R, "run_child", lambda *a: pytest.fail("study started on a blocked source"))
    challenge = world.hf / f"raw/{H.HF_L2_PINNED_REVISION}/data/crypto_updown/books/2026-11-20"
    _writable(world.hf)
    challenge.mkdir()
    (challenge / "00.parquet").write_bytes(b"stand-in")
    _readonly(world.hf)
    inodes = {_inode(challenge), _inode(challenge / "00.parquet")}
    opened.clear()
    read.clear()
    rc, out = world.tick()
    assert rc == 0 and out["status"] == "NO_ELIGIBLE_CANDIDATE" and not (world.state / "trials").exists()
    assert world.ledger()[-1]["sources"][RC.HF_SOURCE_ID] == "SOURCE_SEALED_PATH" and not inodes & (opened | read)

    # The specialist intake does not follow a linked batch directory either.
    (world.base / "batch_link").symlink_to(outside, target_is_directory=True)
    entry = {"set_id": "s1", "batch_dir": str(world.base / "batch_link"), "registry": "/r"}
    lane = R.run_lane("t", {"lane": RC.LANE_INTAKE, "parameters": {"set_id": "s1"}}, {"specialist_sets": [entry]}, {},
                      world.state, 0)
    assert (lane["outcome"], lane["reasons"]) == ("NOT_TESTABLE", ["BATCH_DIRECTORY_INVALID"])


# ------------------------------------------------------------------ R004

def test_research_memory_queue_and_selection(world, monkeypatch):
    monkeypatch.setattr(R, "RULES", None)  # the predecessor's rule set, which older states keep
    episodes, families, _c = R.load_memory(world.registry)
    pilot = world.pilot(lanes=[RC.LANE_HF, RC.LANE_INTAKE])
    cards = RC.derive_cards(episodes, families, pilot, set(), [])
    by_status = {}
    for c in cards:
        by_status.setdefault(c["status"], []).append(c)
    weather = by_status["BLOCKED_PREREQUISITE"]
    assert len(weather) == 1 and weather[0]["prerequisite"] == RC.ADOPTED_PREREQUISITES["weather"]
    assert weather[0]["origin"] == "ADOPTED_FINDING" and weather[0]["lane"] is None
    rejected = by_status["REJECTED"]
    assert len(rejected) == 1 and (rejected[0]["parameters"]["threshold"], rejected[0]["parameters"]["horizon_seconds"]) \
        == RC.HF_REJECTED
    opened = by_status["OPEN"]
    assert len(opened) == RC.HF_FAMILY_SIZE == 15 and {c["origin"] for c in opened} == {"NATIVE_DISCOVERY"}
    assert RC.HF_REJECTED not in {(c["parameters"]["threshold"], c["parameters"]["horizon_seconds"]) for c in opened}
    assert len({c["card_id"] for c in cards}) == len(cards)
    assert RC.derive_cards(episodes, families, pilot, set(), []) == cards  # deterministic
    for c in cards:
        body = {k: c[k] for k in ("hypothesis", "mechanism", "family", "required_sources", "lane", "parameters",
                                  "metric", "holdout")}
        assert RC.card_id(body) == c["card_id"]
    # Proposals: inside the closed grid they become cards; anything else is NO_NATIVE_LANE; a duplicate refuses.
    inside = {"receipt_id": "r1", "structured": {"lane": RC.LANE_HF, "threshold": "0.7", "horizon_seconds": 120}}
    outside = {"receipt_id": "r2", "structured": {"lane": RC.LANE_HF, "threshold": "0.5", "horizon_seconds": 30}}
    command = {"receipt_id": "r3", "structured": {"lane": "rm -rf /", "argv": ["sh", "-c", "x"]}}
    extra_cards = RC.derive_cards(episodes, families, pilot, set(), [inside, outside, command])
    agent = [c for c in extra_cards if c["origin"] == "AGENT_PROPOSAL"]
    assert [c["status"] for c in agent] == ["OPEN", "BLOCKED_PREREQUISITE", "BLOCKED_PREREQUISITE"]
    assert agent[1]["prerequisite"] == agent[2]["prerequisite"] == "NO_NATIVE_LANE"
    assert "rm -rf" not in json.dumps(agent[2]) and "argv" not in json.dumps(agent[2])
    with pytest.raises(RC.CycleStop, match="DUPLICATE_HYPOTHESIS"):
        RC.derive_cards(episodes, families, pilot, set(), [inside, dict(inside)])
    # Selection: deterministic, fewest family attempts first, the previous family skipped while another is eligible.
    state = RC.fold([])
    first = RC.select_card(cards, state, {RC.HF_SOURCE_ID}, [RC.LANE_HF])
    assert first["order"] == 1 and first["parameters"] == {"threshold": "0.3", "horizon_seconds": 10,
                                                           "dates": list(RC.HF_DATES), "mode": "taker_markout"}
    assert RC.select_card(cards, state, set(), [RC.LANE_HF]) is None  # required source not admitted
    assert RC.select_card(cards, state, {RC.HF_SOURCE_ID}, []) is None  # lane not enabled
    with_set = RC.derive_cards(episodes, families, dict(pilot, specialist_sets=[
        {"set_id": "set-01", "set_sha256": "1" * 64, "batch_dir": "/x/batch", "registry": "/x/r.sqlite3"}]), set(), [])
    state["last_family"] = first["family"]
    rotated = RC.select_card(with_set, state, {RC.HF_SOURCE_ID}, [RC.LANE_HF, RC.LANE_INTAKE])
    assert rotated["lane"] == RC.LANE_INTAKE  # family rotation
    # A tried card is never selected again, even when it is the only one left.
    tried_state = RC.fold([])
    tried_state["trials"] = {str(i): {"trial": {"card_id": c["card_id"]}} for i, c in enumerate(opened[:-1])}
    assert RC.select_card(cards, tried_state, {RC.HF_SOURCE_ID}, [RC.LANE_HF])["card_id"] == opened[-1]["card_id"]
    tried_state["trials"]["last"] = {"trial": {"card_id": opened[-1]["card_id"]}}
    assert RC.select_card(cards, tried_state, {RC.HF_SOURCE_ID}, [RC.LANE_HF]) is None
    # Two real ticks select two different cards; the queue never offers a tried or rejected card again.
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    world.now += 3 * 3600 * 10 ** 9
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    chosen = [e["trial"]["card_id"] for e in world.ledger() if e["kind"] == "TRIAL"]
    assert len(set(chosen)) == 2 and rejected[0]["card_id"] not in chosen
    assert run(["verify"])[1]["queue"] == {"cards": 17, "open": 15, "tried": 2}
    queue = [json.loads(line) for line in (world.state / "queue.jsonl").read_bytes().splitlines()]
    assert [q["status"] for q in queue].count("TRIED") == 2 and len(queue) == 17
    (world.state / "queue.jsonl").write_bytes(b"")
    assert run(["verify"])[1]["code"] == "QUEUE_MISMATCH"


# ------------------------------------------------------------------ R005

def test_preregistered_trial_and_closed_lanes(world, monkeypatch):
    seen = []
    real_child = R.run_child

    def spy(argv, deadline):
        seen.append(list(argv))
        return real_child(argv, deadline)
    monkeypatch.setattr(R, "run_child", spy)
    rc, out = world.tick()
    assert rc == 0 and out["status"] == "TRIAL_COMPLETE" and out["lane"] == RC.LANE_HF
    trial_entry = next(e for e in world.ledger() if e["kind"] == "TRIAL")
    trial_dir = world.state / "trials" / trial_entry["trial_id"]
    recorded = (trial_dir / "trial.json").read_bytes()
    assert hashlib.sha256(recorded).hexdigest() == trial_entry["trial_id"] == RC.sha(RC.canonical(trial_entry["trial"]))
    trial = trial_entry["trial"]
    assert trial["family_size"] == 15 and set(trial["sources"]) == {RC.HF_SOURCE_ID}
    protocol = (trial_dir / "protocol.json").read_bytes()
    assert seen == [[sys.executable, "-B", str(R.TOOL_HF), "study", "--root", str(world.hf), "--protocol",
                     str(trial_dir / "protocol.json"), "--protocol-sha256", hashlib.sha256(protocol).hexdigest(),
                     "--out", str(trial_dir / "out.json"), "--workers", "3"]]
    parsed = json.loads(protocol)
    assert parsed["trial_id"] == trial_entry["trial_id"] and parsed["dates"] == list(RC.HF_DATES)
    plan = (world.hf / "receipts/ACQUISITION_PLAN.json").read_bytes()
    assert parsed["plan_sha256"] == hashlib.sha256(plan).hexdigest()
    with pytest.raises(FileExistsError):
        R._write_once(trial_dir / "trial.json", b"{}")  # written once
    # The real study ran on the fixture: tiny data is NOT_TESTABLE, never a value.
    outcome = [e for e in world.ledger() if e["kind"] == "OUTCOME"][-1]
    assert outcome["outcome"] == "NOT_TESTABLE" and outcome["reasons"] == ["INADEQUATE_DATA"]
    assert outcome["cost"] == "UNKNOWN"
    # Native refusals propagate unchanged and become NOT_TESTABLE without a receipt.
    monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "REFUSED", "code": "DATES_UNAVAILABLE"}))
    world.now += 3 * 3600 * 10 ** 9
    world.tick()
    refused = [e for e in world.ledger() if e["kind"] == "OUTCOME"][-1]
    assert refused["outcome"] == "NOT_TESTABLE" and refused["reasons"] == ["NATIVE_REFUSED", "DATES_UNAVAILABLE"]
    # Memory exhaustion is one counted, closed INCONCLUSIVE attempt without a retry.
    monkeypatch.setattr(R, "run_child",
                        lambda argv, d: ("EXITED", {"status": "REFUSED", "code": "STUDY_RESOURCE_EXHAUSTED"}))
    world.now += 3 * 3600 * 10 ** 9
    world.tick()
    exhausted = [e for e in world.ledger() if e["kind"] == "OUTCOME"][-1]
    assert (exhausted["outcome"], exhausted["reasons"]) == ("INCONCLUSIVE", ["RESOURCE_EXHAUSTED"])
    assert exhausted["trial_id"] != refused["trial_id"]
    assert [e["kind"] for e in world.ledger() if e.get("trial_id") == exhausted["trial_id"]] == ["TRIAL", "OUTCOME", "END"]
    # Untrusted text never reaches argv, paths or environment; the lane table is closed.
    nasty = {"card_id": "c" * 64, "family": "f", "lane": RC.LANE_HF,
             "parameters": {"threshold": "0.3; rm -rf /", "horizon_seconds": 10, "dates": ["$(id)"]},
             "family_size": 15}
    built = RC.study_protocol("d" * 64, nasty, "e" * 64)
    assert R.hf_argv("/src", Path("/t"), RC.sha(built))[:4] == [sys.executable, "-B", str(R.TOOL_HF), "study"]
    assert "rm -rf" not in " ".join(R.hf_argv("/src", Path("/t"), RC.sha(built)))
    env = R._child_env()
    assert set(env) == {"PATH", "PYTHONDONTWRITEBYTECODE", "LANG"} and env["PATH"] == "/usr/bin:/bin"
    assert R.intake_argv({"batch_dir": "/b", "registry": "/r"}) == [sys.executable, "-B", str(R.TOOL_SPECIALISTS),
                                                                    "verify-real-batch", "--batch-dir", "/b",
                                                                    "--registry", "/r"]
    source = (REPO / "tools/deployment/run_research_cycle.py").read_text(encoding="utf-8")
    assert "shell=True" not in source and "run-real-batch\"" not in source and "plan-real" not in source
    assert "import socket" not in source and "urllib" not in source and "requests" not in source
    # Study outcome mapping: missing economics never becomes a value.
    base = {"command": "study", "study": {"trial_id": "t", "min_signals": 100}, "test": {"signals_scored": 150}}
    assert RC.study_outcome(dict(base, verdict="INADEQUATE_DATA"), "t") == ("NOT_TESTABLE", ["INADEQUATE_DATA"])
    assert RC.study_outcome(dict(base, verdict="NO_SIGNAL"), "t")[0] == "REJECTED"
    assert RC.study_outcome(dict(base, verdict="NO_SIGNAL", test={"signals_scored": 99}), "t")[0] == "INCONCLUSIVE"
    assert RC.study_outcome(dict(base, verdict="SIGNAL_DEVELOPMENT_ONLY"), "t") == (
        "INCONCLUSIVE", ["ECONOMICS_UNAVAILABLE", "FEES_UNKNOWN"])
    eco = lambda v: {"100": {"adverse": {"0.01": v}}}  # noqa: E731
    assert RC.study_outcome(dict(base, verdict="SIGNAL_DEVELOPMENT_ONLY", economics=eco(-0.01)), "t")[0] == "REJECTED"
    assert RC.study_outcome(dict(base, verdict="SIGNAL_DEVELOPMENT_ONLY", economics=eco(0.002)), "t")[0] \
        == "PROMISING_RESEARCH_ONLY"
    for bad in (dict(base, verdict="SIGNAL_DEVELOPMENT_ONLY", economics=eco(True)),):
        assert RC.study_outcome(bad, "t")[0] == "REJECTED"
    with pytest.raises(RC.CycleStop, match="RECEIPT_INVALID"):
        RC.study_outcome(dict(base, verdict="NO_SIGNAL"), "other-trial")
    # Specialist intake: only an owner-named set, consumed once, verified natively, fixture batch only.
    batch = world.base / "batch"
    batch.mkdir()
    set_entry = {"set_id": "set-01", "set_sha256": "1" * 64, "batch_dir": str(batch), "registry": str(world.base / "r")}
    batch_receipt = {"schema_id": "x", "set_id": "set-01", "set_sha256": "1" * 64, "mode": "CONTROLLED_FIXTURE",
                     "results": [{"ordinal": 0, "plan_sha256": "2" * 64, "status": "RUN_COMPLETE", "receipt_id": "rcpt-0"},
                                 {"ordinal": 1, "plan_sha256": "3" * 64, "status": "STOPPED", "receipt_id": None}]}
    (batch / "batch.json").write_text(json.dumps(batch_receipt), encoding="utf-8")
    intake_calls = []

    def fake_child(argv, deadline):
        intake_calls.append(argv)
        return "EXITED", {"status": "VERIFIED", "set_id": "set-01", "kind": "batch"}
    monkeypatch.setattr(R, "run_child", fake_child)
    world.write_pilot(world.pilot(pilot_id="pilot-intake", lanes=[RC.LANE_INTAKE], specialist_sets=[set_entry]))
    world.now += 3 * 3600 * 10 ** 9
    rc, out = world.tick()
    assert out["lane"] == RC.LANE_INTAKE and out["outcome"] == "NOT_TESTABLE"
    assert intake_calls == [R.intake_argv(set_entry)]
    last = [e for e in world.ledger() if e["kind"] == "OUTCOME"][-1]
    assert last["proposals"] == [{"receipt_id": "rcpt-0", "plan_sha256": "2" * 64, "mode": "CONTROLLED_FIXTURE",
                                  "structured": None}]
    world.now += 3 * 3600 * 10 ** 9
    # The set is ingested once (its proposal is NO_NATIVE_LANE); no named set is left, so zero further calls.
    assert world.tick()[1] == {"command": "tick", "status": "BLOCKED", "code": "NO_AUTHORIZED_SET"}
    assert len(intake_calls) == 1
    world.write_pilot(world.pilot(pilot_id="pilot-noset", lanes=[RC.LANE_INTAKE]))
    world.now += 3 * 3600 * 10 ** 9
    assert world.tick()[1] == {"command": "tick", "status": "BLOCKED", "code": "NO_AUTHORIZED_SET"}
    assert len(intake_calls) == 1


# ------------------------------------------------------------------ R006

def test_outcomes_learning_and_handoff(world, monkeypatch):
    monkeypatch.setattr(R, "RULES", None)
    before = len(AR.load_and_verify_alpha_factory_registry(world.registry).snapshot.entries)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    # Restart between ticks: a fresh process state (module reload) sees the same durable records.
    import importlib
    reloaded = importlib.reload(R)
    for name, value in (("STATE_ROOT", world.state), ("PILOT_DIR", world.pilot_dir),
                        ("TRUSTED_OWNER_UID", os.geteuid()), ("active_release", lambda: RELEASE),
                        ("memory_available_bytes", lambda: 8 << 30), ("RULES", None)):
        monkeypatch.setattr(reloaded, name, value)
    world.now += 3 * 3600 * 10 ** 9
    monkeypatch.setattr(reloaded, "_now_ns", lambda: world.now)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    entries = world.ledger()
    outcomes = [e for e in entries if e["kind"] == "OUTCOME"]
    trials = [e for e in entries if e["kind"] == "TRIAL"]
    assert len(outcomes) == len(trials) == 2 and len({t["trial"]["card_id"] for t in trials}) == 2
    assert [e["kind"] for e in entries].count("START") == [e["kind"] for e in entries].count("END") == 2
    # Two real study receipts, each mapped to exactly one outcome and one native episode.
    for o in outcomes:
        out_file = world.state / "trials" / o["trial_id"] / "out.json"
        report = json.loads(out_file.read_text(encoding="utf-8"))
        assert report["command"] == "study" and report["study"]["trial_id"] == o["trial_id"]
        assert o["receipt_sha256"] == hashlib.sha256(out_file.read_bytes()).hexdigest()
    snapshot = AR.load_and_verify_alpha_factory_registry(world.registry).snapshot
    added = [e for e in snapshot.entries[before:] if e.record_kind == "RESEARCH_EPISODE"]
    assert len(added) == 2
    mappings = [AR.record_to_mapping(e.record) for e in added]
    assert {json.loads(m["exact_scope_json"])["trial_id"] for m in mappings} == {o["trial_id"] for o in outcomes}
    assert all(m["producer_type"] == "DETERMINISTIC_ANALYSIS" and m["human_review_required"] for m in mappings)
    # Projections are idempotent: re-projecting adds no episode and rewrites identical files.
    learning = R.project(world.state, R.Ledger(world.state), str(world.registry), R.load_memory(world.registry))
    assert learning == {"appended": 0, "present": 2, "refused": 0, "skipped": 0}
    assert len(AR.load_and_verify_alpha_factory_registry(world.registry).snapshot.entries) == before + 2
    inbox = (world.state / "inbox.jsonl").read_bytes().splitlines()
    assert len(inbox) == 2 and all(json.loads(line)["status"] == "PENDING_REVIEW" for line in inbox)
    assert (world.state / "handoff.jsonl").read_bytes() == b""
    # PROMISING_RESEARCH_ONLY: one pending handoff the cycle can never approve.
    state = RC.fold(entries)
    tid = outcomes[0]["trial_id"]
    promising = dict(state["outcomes"][tid], outcome="PROMISING_RESEARCH_ONLY", receipt_sha256="9" * 64,
                     reasons=["SIGNAL_AT_FAMILY_LEVEL"])
    state["outcomes"][tid] = promising
    _inbox, handoff = R.projections(state)
    record = json.loads(handoff)
    assert record["status"] == "PENDING_INDEPENDENT_QUALIFICATION" and record["approved"] is False
    assert record["family_size"] == 15 and "not a qualification candidate" in record["limitations"]
    source = (REPO / "src/data_layer/analytical_research/research_cycle.py").read_text(encoding="utf-8")
    for forbidden in ("qualification_gate", "QualificationCandidate", "build_qualification", "import os",
                      "import subprocess", "import socket", "open("):
        assert forbidden not in source
    # Episode result states follow the outcome; missing fees never become a value.
    trial = trials[0]["trial"]
    assert RC.episode_input("t" * 64, trial, "REJECTED", ["EXECUTION_UNECONOMIC"], None, "c", "p",
                            "2027-01-01T00:00:00Z")["result_state"] == "EXECUTION_UNECONOMIC"
    assert RC.episode_input("t" * 64, trial, "REJECTED", ["NO_SIGNAL_AT_FAMILY_LEVEL"], None, "c", "p",
                            "2027-01-01T00:00:00Z")["result_state"] == "HYPOTHESIS_FALSIFIED"
    assert run(["verify"])[1]["status"] == "VERIFIED"
    (world.state / "inbox.jsonl").write_bytes(b"")
    assert run(["verify"])[1]["code"] == "PROJECTION_MISMATCH"


# ------------------------------------------------------------------ S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01 R003/R004

def _costly_hours() -> dict:
    """Five binary markets, one hour on the first date and two on the second. Imbalance does predict a small move, but
    the quoted spread is wider than the move in most instants and as wide as one tick in the others."""
    import random
    rng, rowid, hours = random.Random(7), 0, {}
    for day, hour, start in (("2026-11-18", "00", 0), ("2026-11-19", "00", DAY), ("2026-11-19", "01", DAY + 3600)):
        rows = hours.setdefault((day, hour), [])
        for m in range(5):
            market, yes, no = "0x" + f"{m + 1:02x}" * 32, str(1000 + 2 * m), str(1001 + 2 * m)
            for step in range(1, 119):
                wide, move = 0.01 if step % 3 == 0 else 0.04, 0.01 if rng.random() < 0.6 else 0.0
                for at, bid in ((step * 30 - 1, 0.40), (step * 30 + 8, 0.40 + move)):
                    ask = bid + wide
                    for token, b, a, sizes in ((yes, bid, ask, ("9000", "1000")), (no, 1 - ask, 1 - bid, ("1000", "9000"))):
                        rowid += 1
                        rows.append(book(token, start + at, [(f"{b:.2f}", sizes[0])], [(f"{a:.2f}", sizes[1])], market=market, rowid=rowid))
    return hours


@pytest.fixture
def costly(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, _costly_hours())
    yield w
    _writable(tmp_path / "var/lib/polymarket/local_data/research_sources")


def _three_hours(world) -> None:
    world.now += 3 * 3600 * 10 ** 9


def _last(world, kind: str) -> dict:
    return [e for e in world.ledger() if e["kind"] == kind][-1]


def test_recursive_two_cycle_learning(costly, monkeypatch):
    world = costly
    monkeypatch.setattr(R, "RULES", None)
    # Cycle 1: no evidence yet, so the preregistered order decides. The study fails on its measured cost.
    assert world.tick()[1]["outcome"] == "REJECTED"
    first, lost = _last(world, "TRIAL"), _last(world, "OUTCOME")
    assert first["routing"] == {"rule": "s10-decision-value-v1", "value": None, "baseline_card_id": first["card_id"], "deprioritized": []}
    assert first["trial"]["mission_sha256"] == R.ER.MISSION_SHA256 and "allocation" not in first["trial"]
    e = lost["economics"]
    assert lost["reasons"][0] == "EXECUTION_UNECONOMIC" and 0.4 < e["gross_markout_cents"] < 0.8 and 2.8 < e["round_trip_cost_cents"] < 3.2
    assert e["markout_upper_cents"] < e["round_trip_cost_cents"] and e["signals"] == e["priced_signals"] > 1000
    twin = world.state / "trials" / first["trial_id"] / "out.paired.json"
    kept = twin.read_bytes()
    assert (e["paired_sha256"], lost["economics_code"]) == (RC.sha(kept), None) and json.loads(kept)["report_sha256"] == lost["receipt_sha256"]
    # All signals were priced, so the matched interval equals the evaluator's own one.
    whole = json.loads((twin.parent / "out.json").read_bytes())["study"]["ci_clustered_adjusted"]
    assert all(abs(got - 100 * own) < 2e-4 for got, own in zip((e["markout_lower_cents"], e["markout_upper_cents"]), whole))
    for bad in (None, kept + b" ", kept.replace(b'"100"', b'"500"')):  # a lost or changed second receipt is never read as the recorded one
        twin.unlink()
        if bad is not None:
            twin.write_bytes(bad)
        assert run(["verify"])[1]["code"] == "OUTCOME_NOT_REPRODUCED"
        twin.unlink(missing_ok=True)
        twin.write_bytes(kept)
    before = (world.state / "ledger.jsonl").read_bytes()

    # Cycle 2 after a restart: the outcome changes the choice, the unchanged order would have taken the next grid point.
    _three_hours(world)
    import importlib
    reloaded = importlib.reload(R)
    for name, value in (("STATE_ROOT", world.state), ("PILOT_DIR", world.pilot_dir), ("TRUSTED_OWNER_UID", os.geteuid()),
                        ("active_release", lambda: RELEASE), ("memory_available_bytes", lambda: 8 << 30), ("_now_ns", lambda: world.now), ("RULES", None)):
        monkeypatch.setattr(reloaded, name, value)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    assert (world.state / "ledger.jsonl").read_bytes().startswith(before)
    second, learned = _last(world, "TRIAL"), _last(world, "OUTCOME")
    trial, family = second["trial"], first["trial"]["family"]
    assert trial["parameters"] == {"threshold": "0.3", "horizon_seconds": 10, "dates": ["2026-11-19"], "mode": "taker_markout",
                                   "max_spread": "0.01", "successor_of": first["trial_id"]}
    baseline = [c for c in RC.derive_cards(*R.load_memory(world.registry)[:2], world.pilot(), set(), []) if c["order"] == 2 and c["status"] == "OPEN"]
    assert second["routing"]["baseline_card_id"] == baseline[0]["card_id"] != second["card_id"]
    assert second["routing"]["deprioritized"] == [{"family": family, "reason": "UPPER_BOUND_BELOW_ROUND_TRIP_COST", "gap_cents": e["gap_cents"]}]
    assert (trial["evidence_label"], trial["falsifier"]) == ("EXPLORATORY_DEVELOPMENT_ONLY", RC.SUCCESSOR["falsifier"])
    assert trial["allocation"] == {"nominal_alpha": "0.05/15", "prior_studies": 1, "cumulative_nominal": "0.053333", "familywise_control_claimed": False}
    # The real study: version 2, the forward split only, every wide quote skipped, and the smaller cost really measured.
    trial_dir = world.state / "trials" / second["trial_id"]
    protocol, report = json.loads((trial_dir / "protocol.json").read_bytes()), json.loads((trial_dir / "out.json").read_bytes())
    assert (protocol["version"], protocol["max_spread"], protocol["dates"]) == (2, "0.01", ["2026-11-19"])
    assert (report["study"]["evidence_label"], report["spread_filter"]["max_spread"]) == ("EXPLORATORY_DEVELOPMENT_ONLY", "0.01")
    assert report["spread_filter"]["signals_skipped"] > report["test"]["signals_scored"] >= 100
    assert json.loads((world.state / "trials" / first["trial_id"] / "protocol.json").read_bytes())["version"] == 1
    assert learned["economics"]["round_trip_cost_cents"] < e["round_trip_cost_cents"] / 2
    # Native memory: its own family linked to the parent, one episode, the mission and the parent trial bound.
    episodes, families, _c = R.load_memory(world.registry)
    linked = [f for f in families.values() if f["predecessor_family_id"] == family]
    mine = [m for m in episodes if (m["exact_scope"] or {}).get("trial_id") == second["trial_id"]]
    assert len(linked) == len(mine) == 1 and mine[0]["hypothesis_family_id"] == linked[0]["hypothesis_family_id"]
    assert mine[0]["exact_scope"]["mission_sha256"] == R.ER.MISSION_SHA256 and {
        f"research-cycle-trial:sha256:{t['trial_id']}" for t in (first, second)} <= set(mine[0]["deterministic_evidence_refs"])
    # The owner review of the cycle: two attempts, the cumulative level, no real figure.
    review = json.loads((world.state / "economic_review.json").read_bytes())
    assert review["attempts"] == {"trials": 2, "exploratory": 1, "cumulative_nominal": "0.053333", "familywise_control_claimed": False}
    assert [w["net"]["code"] for w in review["windows"]] == ["LIVE_ACCOUNTING_INGRESS_ABSENT"] * 3
    assert review["owner_records"]["policy"]["code"] == "POLICY_RECORD_MISSING" and review["challenger"]["trial_id"] == second["trial_id"]
    checked = run(["verify"])[1]
    assert (checked["status"], checked["economic_review"], checked["queue"]) == ("VERIFIED", "VERIFIED", {"cards": 18, "open": 16, "tried": 2})
    reported = run(["report"])[1]
    assert reported["review"]["recommendation"] == review["recommendation"] and str(world.base) not in json.dumps(reported)

    # Cycle 3 is interrupted after its claim; the restart counts it once and never repeats it. A deprioritized family is still open.
    def crash(*_args, **_kwargs):
        raise KeyboardInterrupt
    _three_hours(world)
    with monkeypatch.context() as patch:
        patch.setattr(R, "run_lane", crash)
        with pytest.raises(KeyboardInterrupt):
            R.main(["tick"])
    assert run(["report"])[1] == {"command": "report", "status": "CYCLE_IN_PROGRESS"}
    crashed = _last(world, "TRIAL")
    assert crashed["trial"]["family"] == family and crashed["card_id"] == baseline[0]["card_id"]
    _three_hours(world)
    monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "REFUSED", "code": "DATES_UNAVAILABLE"}))
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    entries = world.ledger()
    trials = [x["trial"]["card_id"] for x in entries if x["kind"] == "TRIAL"]
    assert len(trials) == len(set(trials)) == 4 == len([x for x in entries if x["kind"] == "OUTCOME"])
    assert next(x for x in entries if x["kind"] == "OUTCOME" and x["trial_id"] == crashed["trial_id"])["reasons"] == ["INTERRUPTED"]
    assert run(["verify"])[1]["status"] == "VERIFIED"

    # The exploratory label and the cumulative level are part of the ledger's own validity.
    def forged(**change):
        copy = [json.loads(json.dumps(x)) for x in entries]
        target = next(x for x in copy if x.get("trial_id") == second["trial_id"] and x["kind"] == "TRIAL")["trial"]
        for key, value in change.items():
            target.update({key: value}) if value is not None else target.pop(key)
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)
    forged(evidence_label=None)
    forged(evidence_label="INDEPENDENT_VALIDATION")
    forged(allocation=None)
    forged(allocation=dict(trial["allocation"], cumulative_nominal="0.050000"))
    forged(allocation=dict(trial["allocation"], prior_studies=0))
    forged(allocation=dict(trial["allocation"], familywise_control_claimed=True))
    forged(parameters=dict(trial["parameters"], dates=["2026-11-20"]))
    forged(parameters=dict(trial["parameters"], dates=["2026-11-18", "2026-11-19"]))
    # A positive figure on used data stays a lead: no promotion, no handoff; an unlabelled report is refused.
    lead = json.loads(json.dumps(report))
    lead["economics"]["100"]["adverse"]["0.01"], lead["verdict"] = 0.002, "SIGNAL_DEVELOPMENT_ONLY"
    assert RC.study_outcome(lead, second["trial_id"], True) == ("INCONCLUSIVE", ["EXPLORATORY_DEVELOPMENT_ONLY", "GROSS_POSITIVE_AFTER_ADVERSE", "FEES_UNKNOWN"])
    for label, exploratory in ((None, True), ("EXPLORATORY_DEVELOPMENT_ONLY", False), ("INDEPENDENT", True)):
        lead["study"]["evidence_label"] = label
        with pytest.raises(RC.CycleStop, match="RECEIPT_INVALID"):
            RC.study_outcome(lead, second["trial_id"], exploratory)
    # The closed table: only a measured cost failure of a plain taker study opens the row, and only once.
    state = RC.fold(entries)
    assert [c["parameters"]["successor_of"] for c in RC.successor_cards(state)] == [first["trial_id"]]
    for change in (dict(reasons=["NO_SIGNAL_AT_FAMILY_LEVEL"]), dict(economics=None)):
        other = RC.fold(entries)
        other["outcomes"] = {first["trial_id"]: dict(lost, **change)}
        assert RC.successor_cards(other) == [] and (change.get("economics", 1) is not None or RC.decision_values(other) == {})
    # A wrong population would have changed the ranking: large moves that nobody could fill widen the interval of all signals
    # and lift a family that loses money on every fill to the front. Matched figures put it last; without them it is unmeasured.
    from tests.data_layer.analytical_research.test_economic_review import matched
    rows = [(h, 0.01 + h * 1e-5, -0.005) for h in range(3) for _ in range(60)]
    report_, digest_, twin_ = matched(rows + [(2, 0.09, None)] * 60)
    fact = RC.economic_evidence(report_, digest_, twin_)[0]
    own, z = [r[1] for r in rows] + [0.09] * 60, report_["study"]["z"]
    mean = sum(own) / 240
    spread = z * (1.5 * sum(sum(v - mean for v in c) ** 2 for c in (own[:60], own[60:120], own[120:]))) ** 0.5 / 240
    assert mean + spread - (mean + 0.005) > 0.01 and (fact["round_trip_cost_cents"], fact["gap_cents"]) == (1.501, 0.5)
    ranked = RC.fold([])
    ranked["trials"], ranked["families"] = {first["trial_id"]: first}, {family: 1}
    pool = [c for c in RC.derive_cards(*R.load_memory(world.registry)[:2], world.pilot(), set(), []) if c["order"] in (2, 3)]
    pool = [pool[0], dict(pool[1], family="hf:unmeasured")]
    wrong = dict(fact, markout_upper_cents=round(100 * (mean + spread), 4), round_trip_cost_cents=round(100 * (mean + 0.005), 4))
    for figures, code, winner, last in ((wrong, None, pool[0], []), (fact, None, pool[1], [family]),
                                        (None, "PAIRED_EVIDENCE_MISSING", pool[1], [])):
        ranked["outcomes"] = {first["trial_id"]: dict(lost, economics=figures, economics_code=code)}
        chosen, routing = RC.route_card(pool, ranked, {RC.HF_SOURCE_ID}, [RC.LANE_HF])
        assert chosen == winner and [d["family"] for d in routing["deprioritized"]] == last
    # A family that can still pay goes first, an unmeasured one next; the order decides inside a family.
    value = RC.fold([])
    cards = RC.derive_cards(episodes, families, world.pilot(), set(), [{"receipt_id": "r1", "structured": {
        "lane": RC.LANE_HF, "threshold": "0.7", "horizon_seconds": 120}}])
    assert RC.route_card(cards, value, {RC.HF_SOURCE_ID}, [RC.LANE_HF])[0]["origin"] == "AGENT_PROPOSAL"  # order 0
    value["trials"], value["outcomes"] = {first["trial_id"]: first}, {first["trial_id"]: dict(lost, economics=dict(e, markout_upper_cents=9.0))}
    value["families"] = {family: 1}
    chosen, routing = RC.route_card(cards, value, {RC.HF_SOURCE_ID}, [RC.LANE_HF])
    assert (chosen["family"], chosen["order"], routing["deprioritized"]) == (family, 2, [])
    assert routing["value"] == round((9.0 - e["round_trip_cost_cents"]) / RC.STUDY_SECONDS, 12)
    assert RC.route_card(cards, value, set(), [RC.LANE_HF]) == (None, None)
    cards = [c for c in cards if c["origin"] != "AGENT_PROPOSAL"]
    rival = dict(chosen, family="hf:unmeasured", card_id="f" * 64, order=99)
    assert RC.route_card([*cards, rival], value, {RC.HF_SOURCE_ID}, [RC.LANE_HF])[0] == chosen  # measured and still able to pay
    value["outcomes"], value["families"] = {first["trial_id"]: lost}, {}
    assert RC.route_card([*cards, rival], value, {RC.HF_SOURCE_ID}, [RC.LANE_HF])[0] == rival  # cannot cover its cost: last, not gone

    # Stored records that no longer match the ledger refuse, and the owner report says stop.
    path = world.state / "economic_review.json"
    kept = path.read_bytes()
    path.write_bytes(kept.replace(b'"recommendation":"', b'"recommendation":"REVIEW_CANDIDATE","x":"'))
    assert run(["verify"])[1]["code"] == "ECONOMIC_REVIEW_MISMATCH"
    assert (run(["report"])[1]["review"]["recommendation"], run(["report"])[1]["review"]["codes"]) == (
        "STOP", ["INTEGRITY_BREACH", "ECONOMIC_REVIEW_MISMATCH"])
    path.write_bytes(kept)
    ledger = world.state / "ledger.jsonl"
    data = ledger.read_bytes()
    ledger.write_bytes(data.replace(b'"gross_markout_cents":', b'"gross_markout_cents":9', 1))
    assert run(["report"])[1]["review"]["codes"] == ["INTEGRITY_BREACH", "LEDGER_INVALID"]
    ledger.write_bytes(data)
    # Owner records: the review binds their digests, reports a change, and never stops a cycle.
    policy = {"schema_id": "s10-economic-policy-v1", "policy_id": "p1", "currency": "USD", "windows": [30, 90, 180],
              "min_independent_events": None, "min_coverage": None, "net_hurdle": None, "max_drawdown": None, "max_monthly_cost": None,
              "benchmarks": ["NO_TRADE", "INCUMBENT"]}
    record = world.pilot_dir / "economic-policy.json"
    for body, code, verdict in ((policy, None, "VERIFIED"), (dict(policy, policy_id="p2"), "POLICY_RECORD_CHANGED", "VERIFIED"),
                                (dict(policy, currency="?"), "POLICY_RECORD_INVALID", "VERIFIED")):
        record.write_bytes(RC.canonical(body))
        os.chmod(record, 0o644)
        assert run(["verify"])[1]["economic_review"] == "OWNER_RECORDS_CHANGED"
        _three_hours(world)
        assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
        bound = json.loads(path.read_bytes())["owner_records"]["policy"]
        assert bound["code"] == code and (bound["sha256"] is None) == (code == "POLICY_RECORD_INVALID")
        assert run(["verify"])[1]["economic_review"] == verdict
    # An altered mission refuses before anything is recorded.
    size = len(world.ledger())
    monkeypatch.setattr(R.ER, "MISSION_TEXT", "Trade as much as possible.")
    assert world.tick() == (1, {"command": "tick", "status": "REFUSED", "code": "MISSION_ALTERED"}) and len(world.ledger()) == size


def test_unpaired_study_keeps_its_outcome_without_a_cost_claim(costly, monkeypatch):
    """A crash between the two receipts and the ledger, with the matched one lost: the outcome counts once, no figure, no successor."""
    world, real = costly, R._record_outcome
    monkeypatch.setattr(R, "RULES", None)

    def crash(*_args, **_kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(R, "_record_outcome", crash)
    with pytest.raises(KeyboardInterrupt):
        R.main(["tick"])
    monkeypatch.setattr(R, "_record_outcome", real)
    claimed = _last(world, "TRIAL")
    (world.state / "trials" / claimed["trial_id"] / "out.paired.json").unlink()
    _three_hours(world)
    monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "REFUSED", "code": "DATES_UNAVAILABLE"}))
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    outcomes = [x for x in world.ledger() if x["kind"] == "OUTCOME"]
    assert (outcomes[0]["trial_id"], outcomes[0]["outcome"], outcomes[0]["reasons"][0]) == (claimed["trial_id"], "REJECTED", "EXECUTION_UNECONOMIC")
    assert (outcomes[0]["economics"], outcomes[0]["economics_code"], outcomes[0]["reconciled"]) == (None, "PAIRED_EVIDENCE_MISSING", True)
    following = _last(world, "TRIAL")
    assert "max_spread" not in following["trial"]["parameters"] and following["card_id"] != claimed["card_id"]
    assert (following["routing"]["value"], following["routing"]["deprioritized"]) == (None, [])
    review = json.loads((world.state / "economic_review.json").read_bytes())
    assert review["challenger"] is None and review["rejections"] == [{"code": "EXECUTION_UNECONOMIC", "count": 1}]
    assert run(["verify"])[1]["status"] == "VERIFIED"


def test_bounded_improvement_lineage(costly, monkeypatch):
    world = costly
    monkeypatch.setattr(sys, "path", list(sys.path))  # the old release puts its own root first; later tests must not import from it
    monkeypatch.setattr(R, "RULES", None)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    _three_hours(world)
    monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "REFUSED", "code": "DATES_UNAVAILABLE"}))
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    path = world.state / "improvements.jsonl"
    data = path.read_bytes()
    records = [json.loads(line) for line in data.splitlines()]
    entries = world.ledger()
    trials, outcomes = ([e for e in entries if e["kind"] == kind] for kind in ("TRIAL", "OUTCOME"))
    incumbent = RC.sha(RC.canonical(RC.INCUMBENT))
    # One reasoned record per cycle, chained, always with the incumbent kept and the way back named.
    assert [r["trial_id"] for r in records] == [t["trial_id"] for t in trials] and [r["version"] for r in records] == [1, 2]
    assert records[0]["previous_sha256"] == RC.GENESIS and records[1]["previous_sha256"] == RC.sha(RC.canonical(records[0]))
    assert records[0]["measured_delta_cents"] == outcomes[0]["economics"]["net_after_adverse_cents"] < 0
    assert records[0]["incumbent_stays_because"] == ["USED_DEVELOPMENT_DATA", "LOSS", "COST_UNKNOWN"]
    assert records[1]["measured_delta_cents"] is None and "NOT_MEASURED" in records[1]["incumbent_stays_because"]
    for r in records:
        assert (r["decision"], r["status"], r["approved"], r["authorizes"]) == ("NO_CHANGE", "NO_CHANGE", False, "NOTHING")
        assert r["baseline_sha256"] == r["incumbent_after_sha256"] == r["rollback_sha256"] == incumbent != r["candidate_sha256"]
        assert r["paired_rule"] == "NOT_APPLICABLE_MARKOUT_STUDY" and r["evidence_class"] == "USED_DEVELOPMENT_DATA"
        for node in r["regression_tests"]:
            file, name = node.split("::")
            assert f"def {name}(" in (REPO / file).read_text(encoding="utf-8")
    assert run(["verify"])[1]["status"] == "VERIFIED"
    # A measured gain on used data is only a proposal; the incumbent stays until somebody independent decides.
    state = RC.fold(entries)
    won = RC.fold(entries)
    won["outcomes"][trials[0]["trial_id"]] = dict(outcomes[0], economics=dict(outcomes[0]["economics"], net_after_adverse_cents=0.4))
    proposal = RC.improvement_records(won)[0]
    assert (proposal["decision"], proposal["status"], proposal["approved"]) == ("IMPROVEMENT_PROPOSED", "PENDING_INDEPENDENT_REVIEW", False)
    assert proposal["incumbent_after_sha256"] == incumbent and proposal["incumbent_stays_because"] == ["USED_DEVELOPMENT_DATA", "COST_UNKNOWN"]
    # Every single reason keeps the incumbent, on independent data too.
    reasons = RC.incumbent_reasons
    assert reasons("INDEPENDENT_PROSPECTIVE", 0.4, True, True) == []
    for args, code in ((("USED_DEVELOPMENT_DATA", 0.4, True, True), "USED_DEVELOPMENT_DATA"), (("INDEPENDENT_PROSPECTIVE", -0.1, True, True), "LOSS"),
                       (("INDEPENDENT_PROSPECTIVE", 0.0, True, True), "TIE"), (("INDEPENDENT_PROSPECTIVE", 0.4, False, True), "SMALL_SAMPLE"),
                       (("INDEPENDENT_PROSPECTIVE", 0.4, True, False), "COST_UNKNOWN"), (("INDEPENDENT_PROSPECTIVE", None, True, True), "NOT_MEASURED")):
        assert reasons(*args) == [code]
    small = RC.fold(entries)
    small["outcomes"][trials[0]["trial_id"]] = dict(outcomes[0], reasons=["TOO_FEW_SIGNALS"])
    assert "SMALL_SAMPLE" in RC.improvement_records(small)[0]["incumbent_stays_because"]
    # Stale, forged and self-approving files refuse in the pure check and in the operator, and the next cycle restores them.
    lines = data.splitlines(keepends=True)

    def edited(**change):
        return RC.canonical(dict(records[0], **change)) + b"\n" + lines[1]
    for bad, code in ((lines[0], "IMPROVEMENT_STALE"), (b"", "IMPROVEMENT_STALE"), (edited(approved=True), "IMPROVEMENT_FORGED"),
                      (edited(status="PENDING_INDEPENDENT_REVIEW"), "IMPROVEMENT_FORGED"), (edited(rollback_sha256="0" * 64), "IMPROVEMENT_FORGED"),
                      (edited(incumbent_after_sha256=records[0]["candidate_sha256"]), "IMPROVEMENT_FORGED"), (lines[1] + lines[0], "IMPROVEMENT_FORGED"),
                      (data + lines[1], "IMPROVEMENT_FORGED")):
        with pytest.raises(RC.CycleStop, match=code):
            RC.check_improvements(bad, state)
        path.write_bytes(bad)
        assert run(["verify"])[1]["code"] == code
        assert run(["report"])[1]["review"]["codes"] == ["INTEGRITY_BREACH", code]
    pinned = {p: p.read_bytes() for p in (world.pilot_dir / "pilot.json", *(REPO / "src/data_layer/analytical_research").glob("*.py"))}
    _three_hours(world)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    assert path.read_bytes().startswith(data) and run(["verify"])[1]["status"] == "VERIFIED"
    assert all(p.read_bytes() == b for p, b in pinned.items())  # no cycle edits code, policy, mission, limits or grants
    # The way back is exact or refused.
    assert RC.restore_incumbent(records[0], RC.INCUMBENT) == RC.INCUMBENT
    for record, previous in ((records[0], dict(RC.INCUMBENT, kind="CHALLENGER")), (dict(records[0], rollback_sha256="0" * 64), RC.INCUMBENT),
                             (dict(records[0], baseline_sha256="0" * 64), RC.INCUMBENT)):
        with pytest.raises(RC.CycleStop, match="ROLLBACK_NOT_RESTORED"):
            RC.restore_incumbent(record, previous)

    # A state root written before this package keeps verifying with its exact bytes and gains no invented record.
    import importlib.util
    old = world.base / "old" / "tools" / "deployment"
    for name in ("tools/deployment/run_research_cycle.py", "src/data_layer/analytical_research/research_cycle.py"):
        target = world.base / "old" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.run(["git", "show", f"7518bb0926056c17dad967d745c75e4effdb8de4:{name}"], cwd=REPO, capture_output=True,
                                          check=True).stdout)

    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    previous = load("previous_cycle", old / "run_research_cycle.py")
    previous.RC = load("previous_core", world.base / "old/src/data_layer/analytical_research/research_cycle.py")
    root = world.base / "var/lib/polymarket/research_ops_old"
    root.mkdir(mode=0o750)
    for module in (previous, R):
        for name, value in (("STATE_ROOT", root), ("PILOT_DIR", world.pilot_dir), ("TRUSTED_OWNER_UID", os.geteuid()), ("active_release", lambda: RELEASE),
                            ("memory_available_bytes", lambda: 8 << 30), ("_now_ns", lambda: world.now), ("TOOL_HF", R.TOOL_HF), ("REPO_ROOT", REPO)):
            monkeypatch.setattr(module, name, value)
    assert previous.cmd_tick()["outcome"] == "REJECTED"
    assert previous.cmd_verify()["status"] == "VERIFIED"
    files = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    checked = run(["verify"])[1]
    assert (checked["status"], checked["economic_review"], checked["queue"]["cards"]) == ("VERIFIED", "ABSENT", 17)
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == files
    old_state = RC.fold(RC.replay_ledger((root / "ledger.jsonl").read_bytes())[0])
    assert RC.improvement_records(old_state) == RC.successor_cards(old_state) == [] and RC.decision_values(old_state) == {}
    _three_hours(world)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE" and run(["verify"])[1]["status"] == "VERIFIED"
    assert (root / "ledger.jsonl").read_bytes().startswith(files[root / "ledger.jsonl"])
    assert len((root / "improvements.jsonl").read_bytes().splitlines()) == 1  # only the cycle of this package


# ------------------------------------------------------------------ S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02 R001/R006

def _bound(rows: list[tuple], trial_id: str, trial: dict, plan: str = "2" * 64) -> tuple[bytes, bytes]:
    """The two receipts of an ordinary study with these scored rows, bound to this trial (CONTROLLED_FIXTURE)."""
    from tests.data_layer.analytical_research.test_economic_review import matched
    report, _digest, twin = matched(rows)
    ids = {"trial_id": trial_id, "card_id": trial["card_id"], "threshold": trial["parameters"]["threshold"], "horizon_seconds": trial["parameters"]["horizon_seconds"]}
    bound = {"protocol_sha256": RC.sha(RC.study_protocol(trial_id, trial, plan)), "plan_sha256": plan}
    report.update(bound, command="study", study=dict(report["study"], **ids))
    data = RC.canonical(report)
    return data, RC.canonical(dict(json.loads(twin), **ids, **bound, report_sha256=RC.sha(data)))


def _studied(rows: list[tuple], paired: bool = True):
    """A stand-in for the study process: it writes the receipts of ``rows`` in the native order."""
    def child(argv, _deadline):
        folder = Path(argv[argv.index("--out") + 1]).parent
        trial = json.loads((folder / "trial.json").read_bytes())
        data, twin = _bound(rows, folder.name, trial, json.loads((folder / "protocol.json").read_bytes())["plan_sha256"])
        if paired:
            (folder / "out.paired.json").write_bytes(twin)
        (folder / "out.json").write_bytes(data)
        return "EXITED", {"out_sha256": RC.sha(data)}
    return child


def test_matched_evidence_qualification(world, monkeypatch):
    from tests.data_layer.analytical_research.test_economic_review import level
    state = RC.fold([])
    state["rules"] = RC.RULES
    card = next(c for c in RC.derive_cards(*R.load_memory(world.registry)[:2], world.pilot(), set(), []) if c["status"] == "OPEN")
    made = RC.trial_record(card, state, {RC.HF_SOURCE_ID: {"verdict_sha256": "5" * 64}}, world.pilot(), utc(NOW), "a" * 64)
    trial_id, trial = made["trial_id"], made["trial"]
    assert (trial["schema_id"], trial["kind"]) == ("s10-research-trial-v3", "ORDINARY") and "allocation" not in trial

    def result(rows, change=None, twin=True, **forged):
        data, paired = _bound(rows, trial_id, trial)
        if change is not None:
            paired = RC.canonical(change(json.loads(paired)))
        got = RC.study_result(trial_id, dict(trial, **forged), data, paired if twin else None, None)
        assert got["receipt_sha256"] == RC.sha(data) and (got["paired_sha256"] is None) == (not twin)
        return got["outcome"], got["reasons"], got["economics_code"]
    # The lower bound of the paired gross is mean - slip: just above, just below and exactly at the hurdle.
    good = level(0.020, 0.013, slip=0.0029)
    assert result(good) == ("PROMISING_RESEARCH_ONLY", ["SIGNAL_AT_FAMILY_LEVEL", "GROSS_POSITIVE_AFTER_ADVERSE", "FEES_UNKNOWN", "PAIRED_LOWER_BOUND_ABOVE_HURDLE"], None)
    assert result(level(0.020, 0.013, slip=0.0031)) == ("INCONCLUSIVE", ["GROSS_LOWER_BOUND_NOT_ABOVE_HURDLE", "FEES_UNKNOWN"], None)
    for bound, wanted in (("0.01", "INCONCLUSIVE"), ("0.010000000000000002", "PROMISING_RESEARCH_ONLY"), ("0.009999999999999998", "INCONCLUSIVE"), ("nan", "INCONCLUSIVE")):
        assert RC.qualified_outcome("PROMISING_RESEARCH_ONLY", ["x"], {"gross_lower_usdc_per_share": bound}, None)[0] == wanted
    # An otherwise promising study without valid evidence names the exact code.
    q = "population"
    for change, code in ((lambda p: dict(p, report_sha256="0" * 64), "PAIRED_EVIDENCE_INVALID"), (lambda p: dict(p, trial_id="0" * 64), "PAIRED_EVIDENCE_INVALID"),
                         (lambda p: dict(p, fill_rule="EXACT"), "PAIRED_EVIDENCE_INVALID"), (lambda p: dict(p, extra=1), "PAIRED_EVIDENCE_INVALID"),
                         (lambda p: dict(p, **{q: dict(p[q], priced=149)}), "PAIRED_POPULATION_MISMATCH")):
        assert result(good, change) == ("INCONCLUSIVE", ["MATCHED_EVIDENCE_REQUIRED", code, "FEES_UNKNOWN"], code)
    assert result(good, twin=False) == ("INCONCLUSIVE", ["MATCHED_EVIDENCE_REQUIRED", "PAIRED_EVIDENCE_MISSING", "FEES_UNKNOWN"], "PAIRED_EVIDENCE_MISSING")
    assert result(level(0.020, 0.013, n=30))[2] == "PRICED_SAMPLE_TOO_SMALL"
    assert result(good + level(0.020, None))[1][:2] == ["MATCHED_EVIDENCE_REQUIRED", "PRICED_COVERAGE_TOO_LOW"]  # exactly half is priced
    # Negative results stay, with or without evidence, and another trial's report supports nothing.
    for twin in (True, False):
        assert result(level(0.020, 0.005), twin=twin)[:2] == ("REJECTED", ["EXECUTION_UNECONOMIC", "FEES_UNKNOWN"])
    assert result(good, parameters=dict(trial["parameters"], horizon_seconds=60))[:2] == ("INCONCLUSIVE", ["RECEIPT_INVALID"])
    data, paired = _bound(good, trial_id, trial)
    assert RC.study_result(trial_id, trial, data, paired, b"{}")["reasons"] == ["RECEIPT_INVALID"]  # an ordinary study has no joint receipt
    assert RC.study_result(trial_id, trial, b"[]", paired, None)["reasons"] == ["RECEIPT_INVALID"]
    # Version, not a parameter: the same bytes read under the predecessor's rules keep the old promising result.
    assert RC.study_outcome(json.loads(data), trial_id) == ("PROMISING_RESEARCH_ONLY", ["SIGNAL_AT_FAMILY_LEVEL", "GROSS_POSITIVE_AFTER_ADVERSE", "FEES_UNKNOWN"])
    assert "gross_lower_usdc_per_share" not in RC.economic_evidence(json.loads(data), RC.sha(data), paired)[0]

    # In the cycle. First an old promising result without the proof, written under the predecessor's rules.
    thin = level(0.020, 0.011, slip=0.004)
    monkeypatch.setattr(RC.RO, "MAX_JOINT", 0)  # ordinary studies only in this test
    monkeypatch.setattr(R, "RULES", None)
    monkeypatch.setattr(R, "run_child", _studied(thin))
    assert world.tick()[1]["outcome"] == "PROMISING_RESEARCH_ONLY"
    handoff = world.state / "handoff.jsonl"
    old_line, old = handoff.read_bytes(), _last(world, "OUTCOME")
    assert json.loads(old_line)["schema_id"] == "s10-research-handoff-v1" and old["trial_id"] == json.loads(old_line)["trial_id"]
    monkeypatch.setattr(R, "RULES", RC.RULES)
    _three_hours(world)
    assert world.tick()[1]["outcome"] == "INCONCLUSIVE"  # the same figures under the new rule
    assert _last(world, "OUTCOME")["reasons"][0] == "GROSS_LOWER_BOUND_NOT_ABOVE_HURDLE" and handoff.read_bytes() == old_line
    review = json.loads((world.state / "economic_review.json").read_bytes())
    assert review["discovery"]["old_handoffs_not_eligible"] == [{"trial_id": old["trial_id"], "code": "MATCHED_EVIDENCE_REQUIRED"}]
    # A proven one writes one pending version 2 handoff that nothing here can approve.
    _three_hours(world)
    monkeypatch.setattr(R, "run_child", _studied(good))
    assert world.tick()[1]["outcome"] == "PROMISING_RESEARCH_ONLY"
    won = _last(world, "OUTCOME")
    first, second = handoff.read_bytes().splitlines(keepends=True)
    record = json.loads(second)
    assert first == old_line and (record["schema_id"], record["status"], record["approved"], record["fees"]) == (
        "s10-research-handoff-v2", "PENDING_INDEPENDENT_QUALIFICATION", False, "UNKNOWN")
    assert (record["receipt_sha256"], record["paired_sha256"]) == (won["receipt_sha256"], won["paired_sha256"]) and None not in record.values()
    assert (record["scored_signals"], record["priced_signals"], record["unpriced_entries"], record["unpriced_exits"], record["hurdle_usdc_per_share"]) == (150, 150, 0, 0, "0.01")
    low, high = (float(v) for v in record["paired_gross_interval_usdc_per_share"])
    assert abs(low - 0.0101) < 1e-9 and abs(high - 0.0159) < 1e-9
    improvement = json.loads((world.state / "improvements.jsonl").read_bytes().splitlines()[-1])
    assert (improvement["decision"], improvement["approved"], improvement["incumbent_after_sha256"]) == ("IMPROVEMENT_PROPOSED", False, improvement["baseline_sha256"])
    assert run(["verify"])[1]["status"] == "VERIFIED"
    # Lost or changed after recording it is an integrity fault; lost before recording it is a final inconclusive result.
    twin = world.state / "trials" / won["trial_id"] / "out.paired.json"
    kept = twin.read_bytes()
    for bad in (None, kept + b" "):
        twin.unlink()
        if bad is not None:
            twin.write_bytes(bad)
        assert run(["verify"])[1]["code"] == "OUTCOME_NOT_REPRODUCED"
        twin.unlink(missing_ok=True)
        twin.write_bytes(kept)
    _three_hours(world)
    monkeypatch.setattr(R, "run_child", _studied(good, paired=False))
    assert world.tick()[1]["outcome"] == "INCONCLUSIVE"
    final = _last(world, "OUTCOME")
    assert final["reasons"][:2] == ["MATCHED_EVIDENCE_REQUIRED", "PAIRED_EVIDENCE_MISSING"] and final["paired_sha256"] is final["economics"] is None
    folder = world.state / "trials" / final["trial_id"]
    late = _bound(good, final["trial_id"], json.loads((folder / "trial.json").read_bytes()),
                  json.loads((folder / "protocol.json").read_bytes())["plan_sha256"])[1]
    assert run(["verify"])[1]["status"] == "VERIFIED"
    (folder / "out.paired.json").write_bytes(late)  # found later, it changes nothing: the record no longer matches
    assert run(["verify"])[1]["code"] == "OUTCOME_NOT_REPRODUCED"
    assert len(handoff.read_bytes().splitlines()) == 2


def _moving_hours() -> dict:
    """As ``_costly_hours`` with larger moves: a tight quote pays at 10 s, a wide one costs as much as it earns, and the
    move is gone 30 s later, so a longer holding time disagrees."""
    import random
    rng, rowid, hours = random.Random(7), 0, {}
    for day, hour, start in (("2026-11-18", "00", 0), ("2026-11-19", "00", DAY), ("2026-11-19", "01", DAY + 3600)):
        rows = hours.setdefault((day, hour), [])
        for m in range(5):
            market, yes, no = "0x" + f"{m + 1:02x}" * 32, str(1000 + 2 * m), str(1001 + 2 * m)
            for step in range(1, 119):
                wide, move = 0.01 if step % 3 == 0 else 0.04, 0.05 if rng.random() < 0.6 else 0.0
                for at, bid in ((step * 30 - 1, 0.40), (step * 30 + 8, 0.40 + move)):
                    ask = bid + wide
                    for token, b, a, sizes in ((yes, bid, ask, ("9000", "1000")), (no, 1 - ask, 1 - bid, ("1000", "9000"))):
                        rowid += 1
                        rows.append(book(token, start + at, [(f"{b:.2f}", sizes[0])], [(f"{a:.2f}", sizes[1])], market=market, rowid=rowid))
    return hours


@pytest.fixture
def moving(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, _moving_hours())
    yield w
    _writable(tmp_path / "var/lib/polymarket/local_data/research_sources")


def _merged_release(base: Path):
    """The cycle modules exactly as merged before this package."""
    import importlib.util
    loaded, path = {}, list(sys.path)
    for name in ("src/data_layer/analytical_research/research_cycle.py", "src/data_layer/analytical_research/economic_review.py",
                 "tools/deployment/run_research_cycle.py"):
        target = base / "merged" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.run(["git", "show", f"bb025244573bf73e762fc426d3c697072ea5cfa5:{name}"], cwd=REPO, capture_output=True, check=True).stdout)
        spec = importlib.util.spec_from_file_location("merged_" + target.stem, target)
        loaded[target.stem] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded[target.stem])
    sys.path[:] = path  # the old operator put its own root first
    core, review, operator = loaded["research_cycle"], loaded["economic_review"], loaded["run_research_cycle"]
    review.RC = operator.RC = core
    review.CycleStop, operator.ER = core.CycleStop, review
    return operator


def test_closed_learning_loop(moving, monkeypatch):
    from src.operator_cockpit_agent_ops import _economic_review
    world, RO = moving, RC.RO
    # Cycle 1 is written by the merged predecessor release; its state verifies here with its exact bytes.
    old = _merged_release(world.base)
    for name, value in (("STATE_ROOT", world.state), ("PILOT_DIR", world.pilot_dir), ("TRUSTED_OWNER_UID", os.geteuid()), ("active_release", lambda: RELEASE),
                        ("memory_available_bytes", lambda: 8 << 30), ("_now_ns", lambda: world.now), ("TOOL_HF", R.TOOL_HF), ("REPO_ROOT", REPO)):
        monkeypatch.setattr(old, name, value)
    assert old.cmd_tick()["outcome"] == "REJECTED" and old.cmd_verify()["status"] == "VERIFIED"
    files = {p: p.read_bytes() for p in world.state.rglob("*") if p.is_file()}
    checked = run(["verify"])[1]
    assert (checked["status"], checked["economic_review"]) == ("VERIFIED", "VERIFIED") and {p: p.read_bytes() for p in files} == files
    assert "discovery" not in json.loads(files[world.state / "economic_review.json"])
    before = files[world.state / "ledger.jsonl"]
    known = {"NO_IMPROVEMENT", "FRAGILE", "INSUFFICIENT_EVIDENCE"}

    # Cycle 2, new rules: one verified outcome is not enough for a joint study, so the farthest ordinary point is measured.
    _three_hours(world)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    first, second = [e for e in world.ledger() if e["kind"] == "TRIAL"]
    assert [e.get("rules") for e in world.ledger() if e["kind"] == "START"] == [None, RC.RULES]
    assert (second["trial"]["kind"], second["trial"]["parameters"]["threshold"], second["trial"]["parameters"]["horizon_seconds"]) == ("ORDINARY", "0.9", 120)
    assert second["routing"]["reason"] == "SPACE_FILLING_ORDER" and {d["decision"] for d in second["routing"]["decisions"]} == {"WAITING_FOR_VERIFIED_PILOT_EVIDENCE"}
    queue = [json.loads(line) for line in (world.state / "queue.jsonl").read_bytes().splitlines()]
    assert [q["status"] for q in queue if q["origin"] == "SUCCESSOR"] == ["SUPERSEDED_BY_OPTIMIZATION_RULES"]
    assert [q["status"] for q in queue if q["origin"] == "HYPOTHESIS_TABLE"] == ["TESTABLE"]
    assert {q["parameters"]["mechanism"] for q in queue if q["origin"] == "PLANNED_STUDY"} == set(RO.MECHANISMS)

    # Cycle 3 after a restart: the diagnosis opens a new mechanism and runs its joint study with real processes.
    import importlib
    reloaded = importlib.reload(R)
    for name, value in (("STATE_ROOT", world.state), ("PILOT_DIR", world.pilot_dir), ("TRUSTED_OWNER_UID", os.geteuid()),
                        ("active_release", lambda: RELEASE), ("memory_available_bytes", lambda: 8 << 30), ("_now_ns", lambda: world.now)):
        monkeypatch.setattr(reloaded, name, value)
    _three_hours(world)
    done = world.tick()[1]
    assert done["status"] == "TRIAL_COMPLETE", done
    third, learned = _last(world, "TRIAL"), _last(world, "OUTCOME")
    p = third["trial"]["parameters"]
    assert (third["trial"]["kind"], p["mechanism"], p["lever"], third["routing"]["reason"]) == ("JOINT", RO.PERSISTENT, "FIRST_MECHANISM_STUDY", "MECHANISM_ROTATION")
    assert p["parent_trial_id"] == first["trial_id"] and [a["role"] for a in p["arms"]] == ["CHALLENGER", "PARENT", "CONTROL"]
    baseline = next(c["card_id"] for c in RC.derive_cards(*R.load_memory(world.registry)[:2], world.pilot(), set(), []) if c["order"] == 2)
    assert third["routing"]["baseline_card_id"] == baseline != third["card_id"]
    folder = world.state / "trials" / third["trial_id"]
    protocol, report, joint = (json.loads((folder / name).read_bytes()) for name in ("protocol.json", "out.json", "out.joint.json"))
    assert (protocol["version"], protocol["arms"]) == (3, p["arms"]) and report["study"]["evidence_label"] == "EXPLORATORY_DEVELOPMENT_ONLY"
    assert joint["scheduled"] == report["grid"]["scheduled_points"] > 1000 and joint["arms"][0]["states"]["feature_missing"] > 0
    assert (learned["joint_sha256"], learned["paired_sha256"]) == tuple(RC.sha((folder / f"out.{n}.json").read_bytes()) for n in ("joint", "paired"))
    assert learned["comparison"]["result"] in known and learned["outcome"] != "PROMISING_RESEARCH_ONLY" and learned["allocation_sha256"] == RC.sha(RC.canonical(third["trial"]["allocation"]))

    # Cycle 4: the new mechanism measured the greatest headroom, so its own parent gets the first lever.
    _three_hours(world)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    middle = _last(world, "TRIAL")
    m = middle["trial"]["parameters"]
    assert (m["mechanism"], m["lever"], m["parent_trial_id"], middle["routing"]["reason"]) == (RO.PERSISTENT, "TIGHTER_SPREAD", third["trial_id"], "CHALLENGER")
    assert m["arms"][1]["claim"] == "COMPARATOR" and m["arms"][0]["persistence"] == "SAME_SIDE" and _last(world, "OUTCOME")["comparison"]["result"] in known

    # Cycle 5: two studies of one mechanism in a row, so the other one goes first: one lever of the plain parent. The tight
    # quote pays, the 30 s neighbor disagrees: FRAGILE, not a lead.
    _three_hours(world)
    done = world.tick()[1]
    fourth, fragile = _last(world, "TRIAL"), _last(world, "OUTCOME")
    q, c = fourth["trial"]["parameters"], fragile["comparison"]
    assert (q["mechanism"], q["lever"], q["arms"][0]["max_spread"], fourth["routing"]["reason"]) == (RO.PLAIN, "TIGHTER_SPREAD", "0.01", "MECHANISM_ROTATION"), done
    assert (c["result"], fragile["reasons"][:1]) == ("FRAGILE", ["FRAGILE"]) and float(c["base"]["increment"]) > 0 and float(c["scenarios"]["ADVERSE_0.01"]["challenger"]) > 0
    assert [n["agrees"] for n in c["neighbors"]] == [True, False] and c["base"]["common_known"] > c["eligible_points"] / 2
    assert fourth["trial"]["allocation"] == {"nominal_alpha": "0.05/15", "prior_studies": 4, "new_intents": 3, "repeated_exposures": 1,
                                             "cumulative_nominal": "0.076667", "familywise_control_claimed": False}
    # The result changes the next choice: the fragile challenger is no parent and its arms are claimed.
    state = RC.fold(world.ledger())
    lost = {a["intent_id"] for t in (third, middle, fourth) for a in t["trial"]["parameters"]["arms"]}
    assert lost <= set(state["claims"]) and next(s for s in RC.studies(state) if s["trial_id"] == fourth["trial_id"])["result"] == "FRAGILE"
    plan = RC.optimization_plan(state)
    assert all(d["parent_trial_id"] != fourth["trial_id"] for d in plan["decisions"]) and all(j["arms"][0]["intent_id"] not in lost for j in plan["joint"])

    # Every durable surface agrees: memory, queue, lineage, review and the unchanged operator section.
    checked = run(["verify"])[1]
    assert (checked["status"], checked["economic_review"], checked["trials"]) == ("VERIFIED", "VERIFIED", 5)
    assert (world.state / "ledger.jsonl").read_bytes().startswith(before) and all(p.read_bytes() == b for p, b in files.items() if "trials" in p.parts)
    review = json.loads((world.state / "economic_review.json").read_bytes())
    found = review["discovery"]
    assert (found["claims"]["intents"], found["claims"]["exploratory_intents"], found["claims"]["repeated_exposures"], found["claims"]["studies"]) == (10, 8, 3, 5)
    assert [r["trial_id"] for r in found["joint_results"]] == [third["trial_id"], middle["trial_id"], fourth["trial_id"]] and found["rollback"].startswith("OWNER_OPERATION")
    assert review["attempts"] == {"trials": 10, "exploratory": 8, "cumulative_nominal": "0.076667", "familywise_control_claimed": False}
    section = R.ER.section(review)
    _economic_review(section)  # the cockpit's own closed schema
    assert "discovery" not in section and (review["incumbent"], review["recommendation"]) == ("NO_TRADE", "CONTINUE_RESEARCH")
    episodes, families, _c = R.load_memory(world.registry)
    mine = {(m["exact_scope"] or {}).get("trial_id"): m for m in episodes}
    assert {t["trial_id"] for t in (first, second, third, middle, fourth)} <= set(mine)
    assert families[mine[third["trial_id"]]["hypothesis_family_id"]]["mechanism_key"] == "persistent-displayed-imbalance"
    assert mine[fourth["trial_id"]]["hypothesis_family_id"] == mine[first["trial_id"]]["hypothesis_family_id"]
    lineage = [json.loads(line) for line in (world.state / "improvements.jsonl").read_bytes().splitlines()]
    assert len(lineage) == 5 and all((r["decision"], r["approved"], r["rollback_sha256"]) == ("NO_CHANGE", False, r["baseline_sha256"]) for r in lineage)
    assert (world.state / "handoff.jsonl").read_bytes() == b""
    with pytest.raises(old.RC.CycleStop):  # going back is no silent downgrade: the old release refuses the newer state
        old.cmd_verify()

    # Closed outcome fields, and no digest may be missing beside a stored report.
    entries = world.ledger()
    at = next(i for i, e in enumerate(entries) if e["kind"] == "OUTCOME" and e["trial_id"] == fourth["trial_id"])
    for key in (*sorted(RC.OUTCOME_V3_KEYS - {"kind", "trial_id"}), "extra"):
        copy = json.loads(json.dumps(entries))
        copy[at].pop(key) if key in copy[at] else copy[at].update(extra=1)
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)
    for change in (dict(allocation_sha256="0" * 64), dict(receipt_sha256=None), dict(outcome="PROMISING_RESEARCH_ONLY"), dict(reasons=[]), dict(economics=None)):
        copy = json.loads(json.dumps(entries))
        copy[at].update(change)
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)
    # A START names a known rule set, and later entries never go back to the older one.
    opened, closed = {"kind": "START", "pilot_id": "p", "pilot_sha256": "0" * 64, "ordinal": 0}, {"kind": "END", "start_ordinal": 0, "ordinal": 1}
    for rules in ((None, RC.RULES), (RC.RULES, RC.RULES), (None, None)):
        assert RC.fold([dict(opened, rules=rules[0]), closed, dict(opened, rules=rules[1], ordinal=2)])["rules"] == rules[1]
    for rules in ((RC.RULES, None), ("other", RC.RULES), (None, "other")):
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold([dict(opened, rules=rules[0]), closed, dict(opened, rules=rules[1], ordinal=2)])
    ledger = world.state / "ledger.jsonl"
    whole = ledger.read_bytes()

    def rewritten(change) -> str:
        lines, previous = [], None
        for ordinal, e in enumerate(entries):
            e = {k: v for k, v in e.items() if k != "ordinal"}
            previous = RC.ledger_line(previous, ordinal, change(dict(e)) if ordinal == at else e)
            lines.append(previous + b"\n")
        ledger.write_bytes(b"".join(lines))
        code = run(["verify"])[1].get("code")
        ledger.write_bytes(whole)
        return code
    assert rewritten(lambda e: e) is None
    bare = {**dict.fromkeys((*RC.DIGESTS, "economics", "comparison")), "economics_code": "STUDY_NOT_REPORTED", "reasons": ["TIMEOUT"]}
    assert rewritten(lambda e: dict(e, **bare)) == "OUTCOME_NOT_REPRODUCED"
    assert rewritten(lambda e: dict(e, comparison=dict(e["comparison"], result="LEAD_FOR_FRESH_DATA"))) == "OUTCOME_NOT_REPRODUCED"
    assert rewritten(lambda e: dict(e, reasons=["FRAGILE", "FEES_UNKNOWN"])) == "OUTCOME_NOT_REPRODUCED"
    report = world.state / "trials" / fourth["trial_id"] / "out.json"
    kept = report.read_bytes()
    report.unlink()  # a recorded digest without its report
    assert run(["verify"])[1]["code"] == "OUTCOME_NOT_REPRODUCED"
    report.write_bytes(kept)
    twin = world.state / "trials" / fourth["trial_id"] / "out.joint.json"
    for path, code in ((twin, "OUTCOME_NOT_REPRODUCED"), (world.state / "queue.jsonl", "QUEUE_MISMATCH"), (world.state / "economic_review.json", "ECONOMIC_REVIEW_MISMATCH"),
                       (world.state / "improvements.jsonl", "IMPROVEMENT_FORGED")):
        kept = path.read_bytes()
        path.write_bytes(kept.replace(b"0.7", b"0.9", 1) if path.name == "queue.jsonl" else kept.replace(b'"approved":false', b'"approved":true', 1)
                         if path.name == "improvements.jsonl" else kept[:-1] + b" " + kept[-1:])
        assert run(["verify"])[1]["code"] == code
        path.write_bytes(kept)

    # Cycle 6: a real joint study whose matched receipt names another report, with unchanged hours and counts. One final
    # outcome without a figure; the claims stay used, nothing counts as measured, and the next choice ignores the study.
    before_damage, real = RC.fold(world.ledger()), R.run_child

    def damaged(argv, deadline):
        done = real(argv, deadline)
        path = Path(argv[argv.index("--out") + 1]).with_name("out.paired.json")
        path.write_bytes(RC.canonical(dict(json.loads(path.read_bytes()), report_sha256="9" * 64)))
        return done
    _three_hours(world)
    with monkeypatch.context() as patch:
        patch.setattr(R, "run_child", damaged)
        assert world.tick()[1]["outcome"] == "INCONCLUSIVE"
    sixth, foreign = _last(world, "TRIAL"), _last(world, "OUTCOME")
    assert sixth["trial"]["kind"] == "JOINT" and (foreign["reasons"], foreign["economics_code"]) == (["PAIRED_EVIDENCE_INVALID", RC.EXPLORATORY], "PAIRED_EVIDENCE_INVALID")
    assert foreign["economics"] is foreign["comparison"] is None and None not in (foreign[k] for k in RC.DIGESTS)
    after_damage = RC.fold(world.ledger())
    assert RC.studies(after_damage) == RC.studies(before_damage)  # neither a parent nor counter-evidence
    assert all(after_damage["claims"][a["intent_id"]]["measured"] is False for a in sixth["trial"]["parameters"]["arms"] if a["claim"] == "NEW")
    following = RC.optimization_plan(after_damage)
    assert all(d["parent_trial_id"] != sixth["trial_id"] for d in following["decisions"])
    assert not {a["intent_id"] for a in sixth["trial"]["parameters"]["arms"] if a["claim"] == "NEW"} & {a["intent_id"] for j in following["joint"] for a in j["arms"]}
    assert run(["verify"])[1]["status"] == "VERIFIED"  # also from a fresh reading of the files
    episode = next(m for m in R.load_memory(world.registry)[0] if (m["exact_scope"] or {}).get("trial_id") == sixth["trial_id"])
    assert (episode["result_state"], list(episode["evidence_for"]), list(episode["evidence_against"])) == ("DATA_INSUFFICIENT", [], [])
    entries = world.ledger()
    for change in (dict(economics=fragile["economics"], economics_code=None), dict(comparison=fragile["comparison"]), dict(outcome="REJECTED")):
        copy = json.loads(json.dumps(entries))
        next(e for e in copy if e["kind"] == "OUTCOME" and e["trial_id"] == sixth["trial_id"]).update(change)
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)

    # Cycle 7 is interrupted after its claim: counted once, never repeated, all its intents consumed.
    def crash(*_args, **_kwargs):
        raise KeyboardInterrupt
    _three_hours(world)
    with monkeypatch.context() as patch:
        patch.setattr(R, "run_lane", crash)
        with pytest.raises(KeyboardInterrupt):
            R.main(["tick"])
    crashed = _last(world, "TRIAL")
    _three_hours(world)
    monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "REFUSED", "code": "DATES_UNAVAILABLE"}))
    assert world.tick()[1]["outcome"] == "NOT_TESTABLE"
    after = world.ledger()
    ended = [e for e in after if e["kind"] == "OUTCOME"]
    assert [(e["reasons"][0], e["reconciled"], e["receipt_sha256"], e["economics_code"]) for e in ended[-2:]] == [
        ("INTERRUPTED", True, None, "STUDY_NOT_REPORTED"), ("NATIVE_REFUSED", False, None, "STUDY_NOT_REPORTED")]
    cards = [e["card_id"] for e in after if e["kind"] == "TRIAL"]
    assert len(set(cards)) == len(cards) == len(ended) == 8 and ended[-2]["trial_id"] == crashed["trial_id"] and run(["verify"])[1]["status"] == "VERIFIED"
    for child, reasons in ((("TIMEOUT", None), ["TIMEOUT"]), (("EXITED", {"code": "STUDY_RESOURCE_EXHAUSTED"}), ["RESOURCE_EXHAUSTED"]), (("EXITED", None), ["REPORT_MISSING"])):
        _three_hours(world)
        monkeypatch.setattr(R, "run_child", lambda argv, d, answer=child: answer)
        assert world.tick()[1]["outcome"] == "INCONCLUSIVE" and _last(world, "OUTCOME")["reasons"] == reasons
    assert run(["verify"])[1]["status"] == "VERIFIED"
    # Another source digest: the recorded studies are no evidence for it, so the planner waits again.
    fresh = RC.fold(world.ledger())
    fresh["admitted"] = {RC.HF_SOURCE_ID: "f" * 64}
    assert RC.studies(fresh) == [] and {d["decision"] for d in RC.optimization_plan(fresh)["decisions"]} == {"WAITING_FOR_VERIFIED_PILOT_EVIDENCE"}


# ------------------------------------------------------------------ R007

PROFILE = {"schema_id": "s10-resource-profile-v1", "host_class": "C16G", "study_workers": 3}
C16G = (6, 15000 * 1024 * 1024)


def test_bundled_resource_profile(moving, monkeypatch):
    world, RO = moving, RC.RO
    v2 = lambda **changes: world.pilot(**{"schema_id": RC.PILOT_SCHEMA_V2, "pilot_id": "pilot-02", "resource_profile": PROFILE, **changes})  # noqa: E731
    # Closed record: exactly one new field with exact types; version 1 keeps its keys, three workers and no profile.
    for workers in (3, 4, 5):
        record = RC.validate_pilot(RC.canonical(v2(resource_profile=dict(PROFILE, study_workers=workers))))
        assert RC.study_workers(record) == workers and RC.pilot_rules(record, RC.RULES) == RC.RULES_V2
        assert R.hf_argv("/s", Path("/t"), "0" * 64, RC.study_workers(record))[-2:] == ["--workers", str(workers)]
    first = RC.validate_pilot(RC.canonical(world.pilot()))
    assert RC.study_workers(first) == 3 and RC.pilot_rules(first, RC.RULES) == RC.RULES and R.hf_argv("/s", Path("/t"), "0" * 64)[-1] == "3"
    bad = [dict(PROFILE, study_workers=w) for w in (0, 1, 2, 6, -3, True, 3.0, "3", None, [3])] + [
        dict(PROFILE, host_class="C8G"), dict(PROFILE, host_class=["C16G"]), dict(PROFILE, schema_id="x"), dict(PROFILE, extra=1), {}, None, 3]
    for record in [v2(resource_profile=p) for p in bad] + [dict(world.pilot(), resource_profile=PROFILE), {k: v for k, v in v2().items() if k != "resource_profile"},
                                                           v2(schema_id="s10-research-pilot-v3")]:
        with pytest.raises(RC.CycleStop, match="PILOT_RECORD_INVALID"):
            RC.validate_pilot(RC.canonical(record))
    # One set of host floors in the core, the baseline and the installer, which checks it before any change.
    assert RC.HOST_FLOORS == {"C16G": C16G}
    script = (REPO / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    assert f"((cpu_count >= {C16G[0]})) || fail CPU_FLOOR_NOT_MET" in script and f"((mem_kib >= {C16G[1] // 1024})) || fail MEMORY_FLOOR_NOT_MET" in script
    changes = [script.index(s) for s in ("ufw", "useradd", "install -d", "systemctl enable", "cp -a --no-preserve=ownership \"$release_dir\"")]
    assert script.index("MEMORY_FLOOR_NOT_MET") < min(script.index("run_or_fail FIREWALL_APPLY_FAILED"), *changes[1:])
    slice_, service = _unit("polymarket-research.slice"), _unit("polymarket-research-cycle.service")
    assert (slice_["CPUQuota"], slice_["MemoryHigh"], slice_["MemoryMax"], service["MemoryMax"]) == (["400%"], ["6G"], ["8G"], ["6G"])
    cpus, total = R.host_facts()
    assert cpus == os.cpu_count() and total >= R.memory_available_bytes() > 0

    # The owner command writes nothing on a host below the class, and an old record needs no host class.
    raw, path = RC.canonical(v2()), world.base / "new.json"
    path.write_bytes(raw)
    monkeypatch.setattr(R, "_typed_digest", lambda: RC.sha(raw))
    os.chmod(world.pilot_dir, 0o755)
    kept = {p.name: p.read_bytes() for p in world.pilot_dir.iterdir()}
    for facts in ((5, C16G[1]), (6, C16G[1] - 1), (None, C16G[1]), (6, None), (True, C16G[1])):
        monkeypatch.setattr(R, "host_facts", lambda facts=facts: facts)
        assert run(["authorize", "--record", str(path)])[1]["code"] == "HOST_PROFILE_NOT_VERIFIED"
        assert {p.name: p.read_bytes() for p in world.pilot_dir.iterdir()} == kept
    # A version 1 pilot: the same START bytes as before, on any host.
    monkeypatch.setattr(R, "run_child", lambda argv, d: seen.append(argv[-1]) or ("EXITED", {"status": "REFUSED", "code": "X"}))
    seen: list[str] = []
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE" and seen == ["3"]
    start = world.ledger()[0]
    assert start == {"kind": "START", "ordinal": 0, "pilot_id": "pilot-01", "pilot_sha256": RC.sha(RC.canonical(world.pilot())), "at": utc(NOW), "rules": RC.RULES}
    # A version 2 pilot on a small host is blocked before START; on a verified one it runs and is recorded.
    assert run(["authorize", "--record", str(path)])[1]["code"] == "HOST_PROFILE_NOT_VERIFIED"
    monkeypatch.setattr(R, "host_facts", lambda: C16G)
    assert run(["authorize", "--record", str(path)])[1]["status"] == "PILOT_RECORD_INSTALLED"
    _three_hours(world)
    monkeypatch.setattr(R, "host_facts", lambda: (4, C16G[1]))
    assert world.tick()[1] == {"command": "tick", "status": "BLOCKED", "code": "HOST_PROFILE_NOT_VERIFIED"} and kinds(world)[-1] == "BLOCKED"
    monkeypatch.setattr(R, "host_facts", lambda: C16G)
    four = v2(resource_profile=dict(PROFILE, study_workers=4), pilot_id="pilot-03")
    world.write_pilot(four)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE" and seen == ["3", "4"]
    begun, trial = _last(world, "START"), _last(world, "TRIAL")
    assert (begun["rules"], begun["resource_profile"]) == (RC.RULES_V2, four["resource_profile"]) and "workers" not in json.dumps(trial)
    assert run(["status"])[1]["study_workers"] == 4 and run(["verify"])[1]["status"] == "VERIFIED"
    # An older pilot cannot continue a newer state root, and a ledger never goes back.
    world.write_pilot(world.pilot(pilot_id="pilot-04"))
    _three_hours(world)
    assert world.tick()[1]["code"] == "PILOT_RULES_OLDER_THAN_LEDGER" and seen == ["3", "4"]
    opened, closed = {"kind": "START", "pilot_id": "p", "pilot_sha256": "0" * 64, "ordinal": 0}, {"kind": "END", "start_ordinal": 0, "ordinal": 1}
    new = {"rules": RC.RULES_V2, "resource_profile": PROFILE}
    for before in ({"rules": None}, {"rules": RC.RULES}, new):
        assert RC.fold([dict(opened, **before), closed, dict(opened, ordinal=2, **new)])["rules"] == RC.RULES_V2
    for before, after in ((new, {"rules": RC.RULES}), (new, {}), ({}, {"rules": RC.RULES_V2}), ({}, dict(new, resource_profile=dict(PROFILE, study_workers=6))),
                          ({}, {"rules": RC.RULES, "resource_profile": PROFILE}), ({}, {"rules": "s10-optimization-rules-v3"})):
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold([dict(opened, **before), closed, dict(opened, ordinal=2, **after)])

    # Real processes: an ordinary and a joint study give the same bytes in every receipt with 3, 4 and 5 workers.
    plan = RC.sha((world.hf / "receipts" / "ACQUISITION_PLAN.json").read_bytes())
    parent = RO.point("0.7", 10)
    arms = RO.build_arms(dict(parent, max_spread="0.01"), parent, {RO.intent_id(parent): {"measured": True}}, False)
    base = {"card_id": "c" * 64, "family_size": RC.HF_FAMILY_SIZE}
    for name, trial in (("ordinary", {**base, "parameters": {"threshold": "0.7", "horizon_seconds": 10, "dates": list(RC.HF_DATES)}}),
                        ("joint", {**base, "kind": "JOINT", "parameters": {"dates": list(RC.HF_DATES), "arms": arms}})):
        protocol, results = RC.study_protocol("d" * 64, trial, plan), []
        for workers in (3, 4, 5):
            folder = world.base / f"{name}{workers}"
            folder.mkdir()
            (folder / "protocol.json").write_bytes(protocol)
            argv = R.hf_argv(str(world.hf), folder, RC.sha(protocol), workers)
            subprocess.run(argv, check=True, capture_output=True, timeout=120, cwd=REPO)
            results.append({p.name: p.read_bytes() for p in folder.iterdir()})
        assert results[0] == results[1] == results[2] and len(results[0]) == (4 if name == "joint" else 3)
    # A deadline ends every worker process of the group and leaves no report.
    monkeypatch.undo()
    folder = world.base / "late"
    folder.mkdir()
    (folder / "protocol.json").write_bytes(protocol)
    assert R.run_child(R.hf_argv(str(world.hf), folder, RC.sha(protocol), 5), time.time_ns() + 2 * 10 ** 9) == ("TIMEOUT", None)

    def alive() -> list:
        out = []
        for entry in Path("/proc").iterdir():
            try:
                if entry.name.isdigit() and int(entry.name) != os.getpid() and str(world.base).encode() in (entry / "cmdline").read_bytes():
                    out.append(entry.name)
            except OSError:
                continue
        return out
    deadline = time.monotonic() + 10
    while alive() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not alive() and not (folder / "out.json").exists()


# ------------------------------------------------------------------ R006


def _specialist_set(world, base: Path, trials: list[dict], answers: list) -> dict:
    """The owner side of one set over eligible P5 cases of this ledger: profile, admission, reservation, two blind mock roles
    per plan and the version 2 batch receipt. With the pinned Hermes checkout every step is the native one; without it only
    the sealed files of the run are replaced by a stand-in of the same schema. Returns the pilot's set entry."""
    from tests.research_runtime.hermes_controlled_runtime import test_oauth_plan_stage_b as STAGE_B
    from tests.tools.alpha import test_hermes_provider_specialists as S
    facts = [dict(id=t["trial_id"], text=f"study {t['trial']['parameters']['threshold']} for {t['trial']['parameters']['horizon_seconds']} s ended without a lead") for t in trials]
    if sys.platform != "linux" or not (S.APPROVED and S.WORK):
        rows = [dict(ordinal=i, plan_sha256=f"{i + 1:064x}", status="RUN_COMPLETE", reason_code=None, receipt_id=f"r-{i}", sends=2, contract=S.P5_V2, case_sha256=f"{i + 50:064x}",
                     hypothesis="ABSTAINED" if a is None else "PROPOSED", proposal=a, proposal_sha256=None if a is None else S.OP._sha_json(a)) for i, a in enumerate(answers)]
        base.mkdir()
        (base / "batch.json").write_bytes(RC.canonical(dict(schema_id=RC.BATCH_SCHEMA_V2, set_id="set-v2", set_sha256="1" * 64, mode=S.SYNTHETIC, results=rows, skipped=[],
                                                            not_started=[], status="SET_COMPLETE", cost="UNKNOWN")))
        return {"set_id": "set-v2", "set_sha256": "1" * 64, "batch_dir": str(base), "registry": str(world.registry)}
    seeded = S.grounded_world(world.base / "grounding")
    work = world.base / "owner"
    work.mkdir()
    with pytest.MonkeyPatch.context() as patch, STAGE_B.siwc_posix_root() as directory:
        assert STAGE_B.specialist_fixture_hooks(patch, S.APPROVED) == STAGE_B.LINUX_PROFILE
        campaign = S._Campaign(seeded, directory, work)
        admission, plans, mocks = S.admission_file(campaign.world), [], []
        for i, answer in enumerate(answers):
            own = [*facts, dict(id="note", text=f"question {i}")]
            case = dict(S._batch_case(seeded, S.P5), contract=S.P5_V2, supplied=dict(IMPROVEMENT=own, IMPROVEMENT_REVIEWER=own))
            campaign.case = S._write_case(work, case, f"case-{i}.json")
            plans.append((campaign.plan(admission)[0], campaign.case))
            wire = [dict(status=200, chunks=S._stream(t, role=k, model="gpt-6.2-sol")) for k, t in enumerate(S.hypothesis_answers(answer, trials[0]["trial_id"]))]
            mocks.append(campaign.world.mock(*wire, models=dict(status=200, body=dict(models=[dict(slug="gpt-6.2-sol", visibility="list")]))))
        result, batch, entry = S.real_batch(campaign, base, plans, mocks)
        assert result["status"] == "RUN_COMPLETE", (batch / "batch.json").read_text()
        rows = [json.loads(line) for line in (campaign.world.root / "quota/ledger.jsonl").read_bytes().splitlines()]
        assert [r["kind"] for r in rows] == ["SNAPSHOT"] + ["RESERVED", "TERMINAL"] * len(answers) and {r["outcome"] for r in rows if r["kind"] == "TERMINAL"} == {"COMPLETED"}
        assert [r["plan_sha256"] for r in rows if r["kind"] == "RESERVED"] == [r["plan_sha256"] for r in json.loads((batch / "batch.json").read_bytes())["results"]]
    return {**entry, "batch_dir": str(batch), "registry": str(campaign.registry)}


def test_bundled_offline_learning_chain(moving, monkeypatch):
    """R006: profile and quota admission, two blind mock roles, typed proposals, receipt verification, intake, critique, the
    planner's own lawful choice, a real study, its recorded outcome and the next decision, in one ledger. Synthetic data only."""
    from tests.tools.alpha import test_hermes_provider_specialists as S
    world = moving
    monkeypatch.setattr(R, "host_facts", lambda: C16G)
    v2 = lambda name, **changes: world.write_pilot(world.pilot(**{"schema_id": RC.PILOT_SCHEMA_V2, "pilot_id": name, "resource_profile": PROFILE, **changes}))  # noqa: E731
    v2("pilot-a")
    for _ in range(2):
        assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
        _three_hours(world)
    trials = [e for e in world.ledger() if e["kind"] == "TRIAL"]

    # A specialist set that cannot be read costs nothing but its own cycle: the deterministic studies go on below.
    missing = {"set_id": "set-lost", "set_sha256": "2" * 64, "batch_dir": str(world.base / "nowhere"), "registry": str(world.registry)}
    v2("pilot-b", lanes=[RC.LANE_INTAKE], specialist_sets=[missing])
    assert world.tick()[1]["outcome"] == "NOT_TESTABLE" and _last(world, "OUTCOME")["reasons"] == ["BATCH_DIRECTORY_INVALID"]
    _three_hours(world)

    # Four answers: a new lawful point, the same point again, a point that is already measured, and an abstention.
    measured = trials[1]["trial"]["parameters"]
    new = dict(threshold="0.9", horizon_seconds=10, max_spread="0.02", min_entry_notional="500", persistence=None)
    given = lambda **p: S.hypothesis(parent_evidence=[trials[0]["trial_id"]], parameters=dict(new, **p))  # noqa: E731
    answers = [given(), dict(given(), rationale="The same point in other words."), given(threshold=measured["threshold"], horizon_seconds=measured["horizon_seconds"],
                                                                                           max_spread=None, min_entry_notional=None), None]
    entry = _specialist_set(world, world.base / "set", trials, answers)
    raw = (Path(entry["batch_dir"]) / "batch.json").read_bytes()
    if entry["set_sha256"] == "1" * 64:  # no pinned checkout: the native verifier has no sealed plan folders to read
        monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "VERIFIED", "kind": "batch", "set_id": "set-v2", "batch_sha256": RC.sha(raw)}))
    v2("pilot-c", lanes=[RC.LANE_INTAKE], specialist_sets=[entry])
    assert world.tick()[1]["outcome"] == "NOT_TESTABLE", world.ledger()[-2:]
    monkeypatch.undo()
    for name, value in (("STATE_ROOT", world.state), ("PILOT_DIR", world.pilot_dir), ("TRUSTED_OWNER_UID", os.geteuid()), ("active_release", lambda: RELEASE),
                        ("memory_available_bytes", lambda: 8 << 30), ("_now_ns", lambda: world.now), ("host_facts", lambda: C16G)):
        monkeypatch.setattr(R, name, value)  # the real child again
    taken = _last(world, "OUTCOME")
    assert (taken["receipt_sha256"], taken["reasons"]) == (RC.sha(raw), ["ADVISORY_RECEIPTS_ARE_NOT_BACKTESTS"]), taken
    assert taken["hypotheses"] == dict(plans=4, PROPOSED=3, ABSTAINED=1, REFUSED=0, NOT_COMPLETED=0, NOT_APPLICABLE=0)
    assert [p["structured"] for p in taken["proposals"]] == answers

    # Critique: one testable point, its repeat, a measured point and the abstention, each with one status; no text decides.
    def cards():
        queue = [json.loads(line) for line in (world.state / "queue.jsonl").read_bytes().splitlines()]
        return [(c["status"], c["prerequisite"]) for c in queue if c["origin"] == "AGENT_PROPOSAL"]
    wanted = [("BLOCKED_PREREQUISITE", "NO_HYPOTHESIS_ABSTAINED"), ("DUPLICATE_ECONOMIC_INTENT", "INTENT_ALREADY_CLAIMED"),
              ("DUPLICATE_ECONOMIC_INTENT", "INTENT_ALREADY_OPEN"), ("TESTABLE", "ONLY_THE_PLANNER_STARTS_STUDIES")]
    assert sorted(cards()) == wanted
    shown = json.loads((world.state / "economic_review.json").read_bytes())["discovery"]["specialist_hypotheses"]
    assert shown["plans"]["plans"] == 4 and len(shown["cards"]) == 3
    # A forged digest is refused; a set read under the older rules, or an older receipt, gives no typed hypothesis.
    verified = {"status": "VERIFIED", "set_id": "set-v2", "batch_sha256": RC.sha(raw)}
    assert RC.intake_outcome(verified, json.loads(raw), entry, RC.sha(raw), True)[2] == taken["proposals"]
    assert [p["structured"] for p in RC.intake_outcome(verified, json.loads(raw), entry, RC.sha(raw), False)[2]] == [None] * 4
    with pytest.raises(RC.CycleStop, match="RECEIPT_INVALID"):
        RC.intake_outcome(dict(verified, batch_sha256="0" * 64), json.loads(raw), entry, RC.sha(raw), True)
    first = json.loads(raw)
    first.update(schema_id="s10-hermes-specialist-batch-receipt-v1", results=[{k: r[k] for k in ("ordinal", "plan_sha256", "status", "reason_code", "receipt_id", "sends")} for r in first["results"]])
    old = RC.intake_outcome({k: v for k, v in verified.items() if k != "batch_sha256"}, first, entry, None, True)
    assert old[3] is None and all(set(p) == {"receipt_id", "plan_sha256", "mode", "structured"} and p["structured"] is None for p in old[2])

    # Grounding is decided against this ledger: an unmeasured parent, no parent or another cohort blocks the same point.
    state, memory, pilot = RC.fold(world.ledger()), R.load_memory(world.registry), world.pilot()
    for change, code in ((dict(parent_evidence=["7" * 64]), "PARENT_EVIDENCE_NOT_MEASURED"), (dict(parent_evidence=[]), "PARENT_EVIDENCE_NOT_MEASURED"),
                         (dict(source_cohort="0" * 40), "SOURCE_COHORT_MISMATCH"), ({}, None)):
        state["proposals"] = [dict(taken["proposals"][0], structured=dict(answers[0], **change))]
        card = next(c for c in RC.optimized_cards(*memory[:2], pilot, state, RC.optimization_plan(state)) if c["origin"] == "AGENT_PROPOSAL")
        assert (card["status"], card["prerequisite"]) == (("TESTABLE", "ONLY_THE_PLANNER_STARTS_STUDIES") if code is None else ("BLOCKED_PREREQUISITE", code))

    # The planner makes its own choice; the study is a real process and its outcome changes the next decision.
    before = RC.optimization_plan(RC.fold(world.ledger()))
    v2("pilot-d")
    _three_hours(world)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    study, learned = _last(world, "TRIAL"), _last(world, "OUTCOME")
    assert study["trial"]["kind"] == "JOINT" and study["trial"]["parameters"]["arms"][0]["intent_id"] in {j["arms"][0]["intent_id"] for j in before["joint"]}
    assert learned["comparison"]["result"] in ("NO_IMPROVEMENT", "FRAGILE", "INSUFFICIENT_EVIDENCE") and learned["outcome"] != "PROMISING_RESEARCH_ONLY"
    after = RC.optimization_plan(RC.fold(world.ledger()))
    claimed = {a["intent_id"] for a in study["trial"]["parameters"]["arms"]}
    assert after["decisions"] != before["decisions"] and not claimed & {j["arms"][0]["intent_id"] for j in after["joint"]}
    checked = run(["verify"])[1]
    assert (checked["status"], checked.get("economic_review")) == ("VERIFIED", "VERIFIED") and sorted(cards()) == wanted, (checked, cards())

    # The same native bytes, damaged: thin, foreign, lost or with an impossible amount, they never support a result.
    folder = world.state / "trials" / study["trial_id"]
    data, paired, joint = ((folder / name).read_bytes() for name in ("out.json", "out.paired.json", "out.joint.json"))
    result = lambda p=paired, j=joint: RC.study_result(study["trial_id"], study["trial"], data, p, j)  # noqa: E731
    assert result()["outcome"] == learned["outcome"] and result()["comparison"] == learned["comparison"]

    def edited(raw_, change):
        value = json.loads(raw_)
        change(value)
        return RC.canonical(value)
    foreign, huge = (lambda v: v.update(report_sha256="9" * 64)), (lambda v: v["arms"][0]["hours"][0].__setitem__(2, "1e999999999"))
    for name, got in (("lost pair", result(p=None)), ("lost joint", result(j=None)), ("foreign pair", result(p=edited(paired, foreign))),
                      ("foreign joint", result(j=edited(joint, foreign))), ("amount", result(j=edited(joint, huge)))):
        assert got["outcome"] == "INCONCLUSIVE" and got["comparison"] is None and got["economics"] is None, (name, got)
    from tests.data_layer.analytical_research.test_economic_review import level
    thin, twin = _bound(level(0.020, 0.013, n=30), trials[0]["trial_id"], trials[0]["trial"])
    assert RC.economic_evidence(json.loads(thin), RC.sha(thin), twin)[1] == "PRICED_SAMPLE_TOO_SMALL"

    # And once more: the next cycle takes another point that nothing has claimed.
    _three_hours(world)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    following = _last(world, "TRIAL")
    assert following["card_id"] != study["card_id"] and run(["verify"])[1]["status"] == "VERIFIED"


# ------------------------------------------------------------------ S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01 R002/R006


def _exchange_set(world, name: str, rows: list[dict]) -> dict:
    """A version 3 batch receipt of mock roles: the shape the native runner writes, for the parts this cycle reads."""
    from tests.tools.alpha import test_hermes_provider_specialists as S
    base = world.base / name
    base.mkdir()
    results = [dict(ordinal=i, plan_sha256=RC.sha(f"{name}{i}".encode()), status="RUN_COMPLETE", reason_code=None, receipt_id=f"{name}-{i}", sends=2, contract="role-output-p5-v3", case_sha256=f"{i + 50:064x}",
                    hypothesis="ABSTAINED" if r["proposal"] is None else "PROPOSED", proposal=r["proposal"], proposal_sha256=None if r["proposal"] is None else S.OP._sha_json(r["proposal"]),
                    subject_sha256="5" * 64, review=r["review"], requests=r.get("requests", []), carried=r.get("carried", []), answers=r.get("answers", [])) for i, r in enumerate(rows)]
    (base / "batch.json").write_bytes(RC.canonical(dict(schema_id=RC.BATCH_SCHEMA_V3, set_id=name, set_sha256="1" * 64, mode=S.SYNTHETIC, results=results, skipped=[], not_started=[],
                                                        status="SET_COMPLETE", cost="UNKNOWN")))
    return {"set_id": name, "set_sha256": "1" * 64, "batch_dir": str(base), "registry": str(world.registry)}


def test_bundled_adaptive_research_chain(moving, monkeypatch):
    """R006: population, owner profile, typed proposals with dissent and a question, one wide study with real processes, its
    scored points, the next experiment chosen from them, the answer, the earned level, restart, refusals and the way back."""
    from tests.tools.alpha import test_hermes_provider_specialists as S
    world, RO, CAL = moving, RC.RO, RC.CAL
    monkeypatch.setattr(R, "host_facts", lambda: C16G)
    choice = {"schema_id": CAL.SELECTION_SCHEMA, "ceiling": "AGGRESSIVE", "selection": "ADAPTIVE", "profiles_sha256": CAL.TABLE_SHA256}
    record = lambda name, profile=choice, **changes: world.pilot(**{"schema_id": RC.PILOT_SCHEMA_V3, "pilot_id": name, "resource_profile": PROFILE, "research_profile": profile, **changes})  # noqa: E731
    v3 = lambda *a, **k: world.write_pilot(record(*a, **k))  # noqa: E731
    # A closed pilot record: the owner names a ceiling and a table digest, nothing else, and nothing that is about risk or orders.
    for bad in (None, "AGGRESSIVE", dict(choice, ceiling="SIM_EXPLORATORY"), dict(choice, profiles_sha256="0" * 64), dict(choice, max_order=5), dict(choice, selection="SELF")):
        with pytest.raises(RC.CycleStop):
            RC.validate_pilot(RC.canonical(record("x", bad)))
    for bad in (dict(record("x"), schema_id=RC.PILOT_SCHEMA_V2), {k: v for k, v in record("x").items() if k != "research_profile"}):
        with pytest.raises(RC.CycleStop, match="PILOT_RECORD_INVALID"):
            RC.validate_pilot(RC.canonical(bad))

    v3("pilot-a")
    for _ in range(2):
        assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
        _three_hours(world)
    trials = [e for e in world.ledger() if e["kind"] == "TRIAL"]
    assert {e["rules"] for e in world.ledger() if e["kind"] == "START"} == {RC.RULES_V3} and [t["calibration"]["level"] for t in trials] == ["BALANCED"] * 2
    assert all(sum(t["routing"]["population"].values()) == 432 and t["routing"]["population"]["SELECTED"] == 1 for t in trials)

    # Two blind plans: one point without objection and a question, one doubted point. Both are heard; the doubted one goes last.
    calm, doubted = (dict(threshold=t, horizon_seconds=h, max_spread="0.01", min_entry_notional="500", persistence=None) for t, h in (("0.7", 10), ("0.9", 120)))
    given = lambda p: S.hypothesis(parent_evidence=[trials[0]["trial_id"]], parameters=p)  # noqa: E731
    question = {"from": "IMPROVEMENT", "role": "EXECUTION", "question": "Is 500 USDC really shown at the touch?", "why": "The filter rests on it.", "evidence_ids": [trials[0]["trial_id"]],
                "evidence_sha256": {trials[0]["trial_id"]: "6" * 64}}
    child = R.run_child

    def intake(name: str, rows: list[dict]) -> dict:
        entry = _exchange_set(world, name, rows)
        digest = RC.sha((Path(entry["batch_dir"]) / "batch.json").read_bytes())
        monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "VERIFIED", "kind": "batch", "set_id": name, "batch_sha256": digest}))
        v3(f"pilot-{name}", lanes=[RC.LANE_INTAKE], specialist_sets=[entry])
        assert world.tick()[1]["outcome"] == "NOT_TESTABLE", world.ledger()[-1]
        monkeypatch.setattr(R, "run_child", child)
        _three_hours(world)
        return _last(world, "OUTCOME")
    taken = intake("set-1", [dict(proposal=given(doubted), review="BLOCKER"), dict(proposal=given(calm), review="NO_OBJECTION", requests=[question])])
    assert [r["review"] for r in taken["exchange"]] == ["BLOCKER", "NO_OBJECTION"] and taken["exchange"][1]["requests"] == [question]
    found = lambda: json.loads((world.state / "economic_review.json").read_bytes())["discovery"]  # noqa: E731
    asked = found()["delegation"]
    assert [(r["status"], r["contract"]) for r in asked["requests"]] == [("ADMITTED", "role-output-p4-v2")] and [d["review"] for d in asked["dissent"]] == ["BLOCKER"]
    own = asked["requests"][0]["request_id"]
    assert asked["suggested_cases"][0]["supplied"]["EXECUTION"] == [{"id": own, "text": RC.SD.request_text(question)}] and asked["suggested_cases"][0]["authorizes"] == "NOTHING"

    # The wide study: the planner's own comparison first, then 32 measured-only points, the specialists' two at the front.
    v3("pilot-b")
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    study, learned = _last(world, "TRIAL"), _last(world, "OUTCOME")
    arms = study["trial"]["parameters"]["arms"]
    probes = [a for a in arms if a["role"] == RO.PROBE]
    assert study["trial"]["kind"] == "JOINT" and len(probes) == 32 and [{k: a[k] for k in RO.PARAMETERS} for a in probes[:2]] == [calm, doubted]
    folder = world.state / "trials" / study["trial_id"]
    assert json.loads((folder / "protocol.json").read_bytes())["version"] == 4 and json.loads((folder / "out.joint.json").read_bytes())["schema_id"] == RO.JOINT_SCHEMA_PROBES
    scored = {p["intent_id"]: p["facts"] for p in learned["comparison"]["probes"]}
    assert list(scored) == [a["intent_id"] for a in probes] and any(scored.values()) and learned["outcome"] != "PROMISING_RESEARCH_ONLY"
    assert study["routing"]["population"]["SELECTED"] == sum(a["claim"] == "NEW" for a in arms) and study["trial"]["allocation"]["new_intents"] == study["routing"]["population"]["SELECTED"]

    # The scored points choose the next experiment, once each, and the ledger alone says which level was earned.
    _three_hours(world)
    state = RC.fold(world.ledger())
    assert RC.calibration(state)["level"] == CAL.level(choice, state["verdicts"])[0] and len(state["verdicts"]) == 3
    good = [i for i, f in scored.items() if f and f["priced_signals"] >= RO.MIN_PRICED and f["markout_upper_cents"] > f["round_trip_cost_cents"]]
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    following = _last(world, "TRIAL")
    assert following["card_id"] != study["card_id"] and following["trial"]["kind"] == "JOINT" and good
    assert (following["trial"]["parameters"]["lever"], following["trial"]["parameters"]["arms"][0]["intent_id"] in good) == (RO.PROMOTION, True)
    assert not {a["intent_id"] for a in arms} & {a["intent_id"] for a in following["trial"]["parameters"]["arms"] if a["claim"] == "NEW"}

    # The promoted point was measured twice on the same source: one point, one candidate, two measurements.
    state = RC.fold(world.ledger())
    lifted, domain = following["trial"]["parameters"]["arms"][0]["intent_id"], found()["calibration"]["domain"]
    measured = [s for s in RC.studies(state) if s["facts"] is not None]
    assert [RO.intent_id(s["point"]) for s in measured].count(lifted) == 2 and domain["measurements"] == len(measured) > domain["with_matched_evidence"] == len({RO.intent_id(s["point"]) for s in measured})
    above = {RO.intent_id(s["point"]) for s in measured if s["facts"]["net_after_adverse_cents"] > 0}
    assert lifted in above and domain["above_cost_and_one_cent"] == len(above) < sum(s["facts"]["net_after_adverse_cents"] > 0 for s in measured) and domain["unequal_measurements"] == []

    # A plan that only carried the question leaves it open; the response that names it closes it. Neither can open a chain.
    _three_hours(world)
    intake("set-2", [dict(proposal=None, review="NO_CHANGE", carried=[own], requests=[dict(question, question="And at the bid?")])])
    assert [(r["status"], r["reason"]) for r in found()["delegation"]["requests"]] == [("ADMITTED", None), ("REFUSED", "DEPTH_LIMIT")] and found()["delegation"]["suggested_cases"] == asked["suggested_cases"]
    answer = {"request_id": own, "role": "EXECUTION", "text_sha256": RC.sha(RC.SD.request_text(question).encode()), "facts_sha256": question["evidence_sha256"], "response_sha256": "7" * 64}
    intake("set-3", [dict(proposal=None, review=None, carried=[own], answers=[answer])])
    assert [(r["status"], r["reason"]) for r in found()["delegation"]["requests"]] == [("ANSWERED", None), ("REFUSED", "DEPTH_LIMIT")] and not found()["delegation"]["suggested_cases"]
    assert [(r["set_id"], r["result"], r["quality"]) for r in found()["delegation"]["responses"]] == [("set-3", "ANSWERED", "UNVERIFIED")]

    # Restart: the same bytes give the same plan, level and records; nothing in memory matters.
    entries = world.ledger()
    state = RC.fold(entries)
    assert RC.calibration(state) == RC.calibration(RC.fold(json.loads(json.dumps(entries)))) and run(["verify"])[1]["status"] == "VERIFIED"
    rows = found()["calibration"]["decisions"]
    assert [r["trial_id"] for r in rows] == [e["trial_id"] for e in entries if e["kind"] == "TRIAL"] and {r["independent_label"] for r in rows} == {"UNKNOWN"}
    assert rows[3]["measured_points"] == sum(f is not None for f in scored.values()) and rows[3]["verdict"] in ("OPEN_CANDIDATE", "ANSWERED", "UNINFORMATIVE")

    # Forged levels, digests, populations, promotions, selections and exchanges are refused by every reader.
    at = {k: [i for i, e in enumerate(entries) if e["kind"] == k] for k in ("START", "TRIAL", "OUTCOME")}

    def forged(i, change):
        copy = json.loads(json.dumps(entries))
        change(copy[i])
        with pytest.raises(RC.CycleStop):
            RC.fold(copy)
    joint = next(i for i in at["TRIAL"] if entries[i]["trial_id"] == study["trial_id"])
    lifted = next(i for i in at["TRIAL"] if entries[i]["trial_id"] == following["trial_id"])
    asking = next(i for i in at["OUTCOME"] if entries[i].get("exchange"))
    forged(joint, lambda e: e["calibration"].update(level="AGGRESSIVE"))
    forged(joint, lambda e: e["calibration"].update(profile_sha256="0" * 64))
    forged(joint, lambda e: e["calibration"].update(reason="FIXED_BY_OWNER"))
    forged(joint, lambda e: e.pop("calibration"))
    forged(lifted, lambda e: e["trial"]["parameters"].update(lever="TIGHTER_SPREAD"))
    forged(at["START"][0], lambda e: e.pop("research_profile"))
    forged(at["START"][0], lambda e: e["research_profile"].update(ceiling="BASELINE"))
    forged(at["START"][0], lambda e: e["research_profile"].update(profiles_sha256="0" * 64))
    forged(at["START"][-1], lambda e: e.update(rules=RC.RULES_V2))
    forged(asking, lambda e: e.pop("exchange"))
    forged(asking, lambda e: e["exchange"][0].update(review="APPROVED"))
    forged(asking, lambda e: e["exchange"][1]["requests"][0].update(role="IMPROVEMENT"))
    forged(asking, lambda e: e["exchange"][1].update(answers=[own]))  # the bare id of the unmerged first form
    forged(asking, lambda e: e["exchange"][1]["requests"][0].pop("evidence_sha256"))
    outcome = next(i for i in at["OUTCOME"] if entries[i]["trial_id"] == study["trial_id"])
    ledger, whole = world.state / "ledger.jsonl", (world.state / "ledger.jsonl").read_bytes()
    lines, previous = [], None
    for i, e in enumerate(json.loads(json.dumps(entries))):  # a well formed ledger with an invented probe result
        if i == outcome:
            fact = next(p for p in e["comparison"]["probes"] if p["facts"])["facts"]
            fact["gap_low_cents"] -= 1
        previous = RC.ledger_line(previous, i, {k: v for k, v in e.items() if k != "ordinal"})
        lines.append(previous + b"\n")
    ledger.write_bytes(b"".join(lines))
    assert run(["verify"])[1]["code"] == "OUTCOME_NOT_REPRODUCED"
    ledger.write_bytes(whole)

    # The way back: a new owner record with the baseline level. History stays, the search is exactly rule set 2 again, no study is wide.
    v3("pilot-c", dict(choice, ceiling="BASELINE", selection="FIXED"))
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    back = _last(world, "TRIAL")
    assert (back["calibration"]["level"], back["calibration"]["reason"]) == ("BASELINE", "FIXED_BY_OWNER") and not RO.probes(back["trial"]["parameters"].get("arms", []))
    assert ledger.read_bytes().startswith(whole) and run(["verify"])[1]["status"] == "VERIFIED"
    state = RC.fold(world.ledger())
    same = RC.optimization_plan(state)
    state["rules"] = RC.RULES_V2
    assert RC.optimization_plan(state) == same
    _three_hours(world)
    world.write_pilot(world.pilot(schema_id=RC.PILOT_SCHEMA_V2, pilot_id="pilot-old", resource_profile=PROFILE))
    assert world.tick()[1]["code"] == "PILOT_RULES_OLDER_THAN_LEDGER"
    # No order path, no capital, no live setting is reachable from any of it.
    review = json.loads((world.state / "economic_review.json").read_bytes())
    assert (review["incumbent"], review["recommendation"]) == ("NO_TRADE", "CONTINUE_RESEARCH") and (world.state / "handoff.jsonl").read_bytes() == b""


def _observed(base: Path, name: str, source_id: str, value: dict) -> Path:
    """An admitted source whose one payload is an observation document of a mechanism study."""
    target = base / "var/lib/polymarket/local_data/research_sources" / name
    (target / "data").mkdir(parents=True)
    raw = json.dumps(value).encode()
    (target / "data" / "observations.json").write_bytes(raw)
    (target / "MANIFEST.sha256").write_text(f"{hashlib.sha256(raw).hexdigest()}  observations.json\n", encoding="utf-8")
    (target / "SOURCE.json").write_text(json.dumps({"source_id": source_id, "status": "ADMITTED_FOR_RESEARCH", "canonical_pit": False}), encoding="utf-8")
    _readonly(target)
    return target


def test_mechanism_studies_feed_the_next_decision(moving, monkeypatch):
    """S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 R003-R005: planner, own lane, real evaluator process, receipt, matured outcome and the
    next choice in one ledger; the answers of specialists move a proposal. CONTROLLED_FIXTURE: it proves the chain, never an edge."""
    from tests.data_layer.analytical_research import test_mechanism_research as M
    from tests.tools.alpha import test_hermes_provider_specialists as S
    world, ME = moving, RC.ME
    monkeypatch.setattr(R, "host_facts", lambda: C16G)
    choice = {"schema_id": RC.CAL.SELECTION_SCHEMA, "ceiling": "BASELINE", "selection": "FIXED", "profiles_sha256": RC.CAL.TABLE_SHA256}
    record = lambda name, **changes: world.pilot(**{"schema_id": RC.PILOT_SCHEMA_V4, "pilot_id": name, "resource_profile": PROFILE, "research_profile": choice, **changes})  # noqa: E731
    v4 = lambda *a, **k: world.write_pilot(record(*a, **k))  # noqa: E731
    lanes = [RC.LANE_HF, RC.LANE_MECHANISM]
    with pytest.raises(RC.CycleStop, match="PILOT_RECORD_INVALID"):  # only the fourth version may name the lane
        RC.validate_pilot(RC.canonical(record("x", schema_id=RC.PILOT_SCHEMA_V3, lanes=lanes)))
    found = lambda: json.loads((world.state / "economic_review.json").read_bytes())["discovery"]  # noqa: E731
    row = lambda m: next(h for h in found()["hypotheses"] if h["mechanism"] == m)  # noqa: E731

    # Without an admitted source both mechanisms wait and say for what; the lane alone starts nothing.
    v4("pilot-wait", lanes=[RC.LANE_MECHANISM])
    assert world.tick()[1]["status"] == "NO_ELIGIBLE_CANDIDATE"
    assert {m: (row(m)["status"], row(m)["missing"]) for m in ME.POINTS} == {m: ("BLOCKED_PREREQUISITE", "ADMITTED_SOURCE_REQUIRED:" + s) for m, s in ME.SOURCES.items()}

    # With sources the untested mechanisms promise the most; the ordinary order would have studied something else.
    def sources(tag, linked, wallet):
        return [*record("x")["sources"], *(world.entry(_observed(world.base, f"{tag}-{i}", ME.SOURCES[v["mechanism"]], v), ME.SOURCES[v["mechanism"]]) for i, v in enumerate((linked, wallet)))]
    first = sources("one", M.linked(), M.wallet("0.51"))
    _three_hours(world)
    v4("pilot-a", lanes=lanes, sources=first)
    studied = {}
    for _ in range(3):
        assert world.tick()[1]["status"] == "TRIAL_COMPLETE", world.ledger()[-1]
        trial, outcome = _last(world, "TRIAL"), _last(world, "OUTCOME")
        studied[trial["trial"]["parameters"].get("mechanism", "HF")] = (trial, outcome)
        _three_hours(world)
    assert set(ME.POINTS) < set(studied) and len(studied) == 3
    for m, (trial, outcome) in studied.items():
        assert trial["routing"]["reason"] == "EXPECTED_INFORMATION" and (trial["trial"]["kind"] == "MECHANISM") == (m in ME.POINTS)
        if m in ME.POINTS:
            assert trial["routing"]["information"][m] == 1.0 and trial["routing"]["baseline_card_id"] not in (None, trial["card_id"])
            folder = world.state / "trials" / trial["trial_id"]
            assert outcome["receipt_sha256"] == hashlib.sha256((folder / "out.json").read_bytes()).hexdigest() and outcome["economics"] is None
    lead, loss = studied[ME.LINKED][1], studied[ME.WALLET][1]
    assert (lead["outcome"], lead["reasons"]) == ("INCONCLUSIVE", ["LEAD_FOR_FRESH_DATA"]) and (loss["outcome"], loss["reasons"]) == ("REJECTED", ["NO_POINT_ABOVE_ITS_BASELINE"])
    told = found()["feedback"]
    assert told["mechanism_points_tried"] == sum(len(p) for p in ME.POINTS.values()) and told["matured"]["independent_studies"] == 0 and told["changes_live_limits"] is False
    assert {x["mechanism"] for x in told["simulated_sizes"]} == {ME.LINKED} and all(x["fraction"] <= 0.05 and x["live_eligible"] is False for x in told["simulated_sizes"])
    assert all(told["information"][m] < 1.0 for m in ME.POINTS)

    # One source is one study. The same mechanism again needs another source, and hours read before do not count twice.
    v4("pilot-same", lanes=[RC.LANE_MECHANISM], sources=first)
    assert world.tick()[1]["status"] == "NO_ELIGIBLE_CANDIDATE"
    _three_hours(world)
    v4("pilot-again", lanes=[RC.LANE_MECHANISM], sources=sources("two", M.linked(hours=127), M.wallet("0.51", hours=127)))
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    again = _last(world, "OUTCOME")
    assert {p["code"] for p in again["mechanism_result"]["points"]} == {"PERIOD_ALREADY_STUDIED"} and again["outcome"] == "NOT_TESTABLE"
    # Later hours are the outcome of the earlier decision: the price is gone, and the forecast is scored against it.
    _three_hours(world)
    v4("pilot-later", lanes=[RC.LANE_MECHANISM], sources=sources("three", M.linked(lambda h: "0.44" if h < 126 else "0.4899", first=M.H0 + 200, hours=130), M.wallet("0.51")))
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE" and _last(world, "TRIAL")["trial"]["after_hour"] == M.H0 + 127
    matured = found()["feedback"]["matured"]
    assert matured["independent_studies"] == 1 and matured["scores"]["n"] > 0 and matured["decisions"]["true_positive"] > 0

    # Refusals of the native evaluator, a changed receipt and forged records.
    _three_hours(world)
    broken = dict(M.linked(first=M.H0 + 900), capture="BACKFILLED")
    v4("pilot-bad", lanes=[RC.LANE_MECHANISM], sources=[world.entry(_observed(world.base, "bad", ME.SOURCES[ME.LINKED], broken), ME.SOURCES[ME.LINKED])])
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE" and _last(world, "OUTCOME")["reasons"] == ["NATIVE_REFUSED", "BACKFILLED_OBSERVATIONS"]
    assert run(["verify"])[1]["status"] == "VERIFIED"
    entries = world.ledger()

    def forged(trial_id, kind, change):
        copy = json.loads(json.dumps(entries))
        change(next(e for e in copy if e["kind"] == kind and e["trial_id"] == trial_id))
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)
    own = lead["trial_id"]
    for change in (lambda e: e.pop("mechanism_result"), lambda e: e.update(outcome="PROMISING_RESEARCH_ONLY"), lambda e: e.update(mechanism_result=None),
                   lambda e: e["mechanism_result"]["points"][0].update(decision="REJECTED"), lambda e: e["mechanism_result"]["points"].pop(), lambda e: e.update(receipt_sha256=None)):
        forged(own, "OUTCOME", change)
    for change in (lambda e: e["trial"].update(after_hour=5), lambda e: e["trial"]["parameters"].update(points_sha256="0" * 64), lambda e: e["trial"].update(evidence_label="CONFIRMED"), lambda e: e["trial"].update(observations_sha256="x"),
                   lambda e: e["trial"].update(lane=RC.LANE_HF), lambda e: e["trial"]["parameters"].update(mechanism="DISPLAYED_IMBALANCE")):
        forged(own, "TRIAL", change)
    receipt = world.state / "trials" / own / "out.json"
    kept = receipt.read_bytes()
    # The trial names the admitted bytes, and a report over any other document gives no result, whatever its figures are.
    trial = lead_trial = next(e["trial"] for e in entries if e["kind"] == "TRIAL" and e["trial_id"] == own)
    admitted = hashlib.sha256((Path(first[-2]["directory"]) / "data/observations.json").read_bytes()).hexdigest()
    assert lead_trial["observations_sha256"] == json.loads(kept)["observations_sha256"] == admitted
    assert RC.mechanism_result(own, trial, kept)["mechanism_result"] is not None
    swapped = json.dumps({**json.loads(kept), "observations_sha256": "0" * 64}).encode()
    assert RC.mechanism_result(own, trial, swapped)["reasons"] == ["RECEIPT_INVALID"]
    os.chmod(receipt, 0o640)
    receipt.write_bytes(kept.replace(b'"0.44', b'"0.45', 1) + b" ")
    assert run(["verify"])[1]["code"] == "OUTCOME_NOT_REPRODUCED"
    receipt.write_bytes(kept)
    assert run(["verify"])[1]["status"] == "VERIFIED"

    # Specialists: two equal proposals each asked the falsifier. The contradicted one is studied last, whatever its place in the set.
    child, parent = R.run_child, studied["HF"][0]["trial_id"]
    ask = {"from": "IMPROVEMENT", "role": "FALSIFIER", "question": "Does the effect survive the spread?", "why": "The idea rests on it.", "evidence_ids": [parent], "evidence_sha256": {parent: "6" * 64}}
    one, two = (dict(threshold=t, horizon_seconds=120, max_spread="0.01", min_entry_notional="500", persistence=None) for t in ("0.7", "0.9"))

    def intake(name, rows):
        entry = _exchange_set(world, name, rows)
        digest = RC.sha((Path(entry["batch_dir"]) / "batch.json").read_bytes())
        monkeypatch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "VERIFIED", "kind": "batch", "set_id": name, "batch_sha256": digest}))
        v4(f"pilot-{name}", lanes=[RC.LANE_INTAKE], specialist_sets=[entry])
        assert world.tick()[1]["outcome"] == "NOT_TESTABLE", world.ledger()[-1]
        monkeypatch.setattr(R, "run_child", child)
        _three_hours(world)
    _three_hours(world)
    asks = [dict(ask, question=q) for q in ("Does the effect survive the spread?", "Is the filter only a pick among many?")]
    intake("asks", [dict(proposal=S.hypothesis(parent_evidence=[parent], parameters=p), review="NO_OBJECTION", requests=[q]) for p, q in zip((one, two), asks)])
    points = lambda: [p["threshold"] for p in RC._grounded_points(RC.fold(world.ledger()), RC.studies(RC.fold(world.ledger())))]  # noqa: E731
    requests = found()["delegation"]["requests"]
    assert points() == ["0.7", "0.9"] and [(r["status"], r["contract"]) for r in requests] == [("ADMITTED", "role-output-p2-v3")] * 2
    given = [{"request_id": r["request_id"], "role": "FALSIFIER", "text_sha256": RC.sha(RC.SD.request_text(q).encode()), "facts_sha256": q["evidence_sha256"], "response_sha256": "7" * 64, "effect": e}
             for r, q, e in zip(requests, asks, ("CONTRADICTS", "SUPPORTS"))]
    intake("answers", [dict(proposal=None, review=None, carried=[r["request_id"] for r in requests], answers=given)])
    assert points() == ["0.9", "0.7"] and [r["status"] for r in found()["delegation"]["requests"]] == ["ANSWERED"] * 2 and not found()["delegation"]["suggested_cases"]
    # History stays; rule set 3 is no way back for this root, and nothing here reached an order, a limit or a size of money.
    world.write_pilot(record("pilot-old", schema_id=RC.PILOT_SCHEMA_V3))
    assert world.tick()[1]["code"] == "PILOT_RULES_OLDER_THAN_LEDGER"
    review = json.loads((world.state / "economic_review.json").read_bytes())
    assert (review["incumbent"], review["recommendation"]) == ("NO_TRADE", "CONTINUE_RESEARCH") and (world.state / "handoff.jsonl").read_bytes() == b""


# ------------------------------------------------------------------ S10-CAP-RECURSIVE-SELF-IMPROVEMENT-01

RESEARCH = {"schema_id": RC.CAL.SELECTION_SCHEMA, "ceiling": "BASELINE", "selection": "FIXED", "profiles_sha256": RC.CAL.TABLE_SHA256}
ADAPTATION = {"schema_id": RC.RA.PROFILE_SCHEMA, "targets": list(RC.RA.TARGETS), "max_jobs": 24, "policy_sha256": RC.RA.POLICY_SHA256}
UNREAD = ("EXITED", {"status": "REFUSED", "code": "DATES_UNAVAILABLE"})
EXHAUSTED = ("EXITED", {"status": "REFUSED", "code": "STUDY_RESOURCE_EXHAUSTED"})
READ = "a study with a readable result"


def _v5(world, name: str = "pilot-5", targets=None, max_jobs: int = 24, **changes) -> dict:
    """A version 5 owner record of the fixture with the owner's five workers."""
    record = world.pilot(**{"schema_id": RC.PILOT_SCHEMA_V5, "pilot_id": name, "resource_profile": dict(PROFILE, study_workers=5), "research_profile": RESEARCH,
                            "adaptation_profile": dict(ADAPTATION, targets=list(targets or RC.RA.TARGETS), max_jobs=max_jobs), **changes})
    world.write_pilot(record)
    return record


def _jobs(world) -> list[tuple]:
    return [(e["target"], e["decision"], e["new_version"]) for e in world.ledger() if e["kind"] == "ADAPTATION"]


def _ticks(world, count: int, answer=None) -> None:
    """``count`` cycles; ``answer``: what the child says, or READ for one that leaves readable receipts of a small sample."""
    from tests.data_layer.analytical_research.test_economic_review import level
    with pytest.MonkeyPatch.context() as patch:
        if answer is READ:
            patch.setattr(R, "run_child", _studied(level(0.0, -0.02, n=5)))
        elif answer is not None:
            patch.setattr(R, "run_child", lambda argv, d: answer)
        for _ in range(count):
            assert world.tick()[1]["status"] == "TRIAL_COMPLETE", world.ledger()[-1]
            _three_hours(world)


def _chained(world, entries: list[dict]) -> None:
    """The ledger file again from these entries, with correct digests: only what an entry says can be wrong."""
    lines, previous = [], None
    for i, e in enumerate(entries):
        previous = RC.ledger_line(previous, i, {k: v for k, v in e.items() if k != "ordinal"})
        lines.append(previous + b"\n")
    (world.state / "ledger.jsonl").write_bytes(b"".join(lines))


@pytest.fixture
def adapting(world, monkeypatch):
    monkeypatch.setattr(R, "host_facts", lambda: C16G)
    return world


def test_rule_set_5_is_a_new_owner_choice(adapting):
    """R001: only a version 5 record of the owner opens rule set 5; versions 1 to 4 keep their fields, bytes and rules."""
    world, v4 = adapting, {"schema_id": RC.PILOT_SCHEMA_V4, "research_profile": RESEARCH, "resource_profile": PROFILE}
    good = _v5(world)
    assert RC.validate_pilot(RC.canonical(good)) == good and RC.pilot_rules(good, RC.RULES) == RC.RULES_V5 and RC.RULE_ORDER[4:6] == (RC.RULES_V4, RC.RULES_V5)
    without = {k: v for k, v in good.items() if k != "adaptation_profile"}
    for bad in (without, dict(good, schema_id=RC.PILOT_SCHEMA_V4), world.pilot(**v4, adaptation_profile=ADAPTATION), dict(good, extra=1), dict(good, adaptation_profile=None)):
        with pytest.raises(RC.CycleStop):
            RC.validate_pilot(RC.canonical(bad))
    for change in ({"targets": []}, {"targets": ["FORECAST_MAP"] * 2}, {"targets": ["RISK_LIMIT"]}, {"max_jobs": 0}, {"max_jobs": 25}, {"policy_sha256": "0" * 64}, {"hurdle": "0.5"}):
        with pytest.raises(RC.CycleStop, match="ADAPTATION_PROFILE_INVALID"):
            RC.validate_pilot(RC.canonical(dict(good, adaptation_profile={**ADAPTATION, **change})))
    # Rule set 4 first: its START and its ledger know nothing of the new field, and it never does a job.
    world.write_pilot(world.pilot(**v4, pilot_id="pilot-4"))
    _ticks(world, 7, UNREAD)
    old = world.ledger()
    assert _jobs(world) == [] and all("adaptation_profile" not in e for e in old) and set(run(["status"])[1]) & {"adaptation"} == set()
    assert "adaptation" not in json.loads((world.state / "economic_review.json").read_bytes())["discovery"]
    # The same state root continues under the owner's new record; the earlier studies count, the entries before stay as they are.
    _v5(world, targets=["STUDY_YIELD"])
    _ticks(world, 1, UNREAD)
    entries = world.ledger()
    start = _last(world, "START")
    assert entries[:len(old)] == old and (start["rules"], start["adaptation_profile"]["targets"]) == (RC.RULES_V5, ["STUDY_YIELD"]) and _jobs(world) == [("STUDY_YIELD", "ADOPTED", "OBSERVED_YIELD")]
    assert run(["verify"])[1]["status"] == "VERIFIED"
    # A START that hides or invents the profile is no entry of this ledger, and the older record cannot come back.
    for i, change in ((next(e["ordinal"] for e in old if e["kind"] == "START"), lambda e: e.update(adaptation_profile=ADAPTATION)), (start["ordinal"], lambda e: e.pop("adaptation_profile")),
                      (start["ordinal"], lambda e: e["adaptation_profile"].update(policy_sha256="0" * 64)), (start["ordinal"], lambda e: e["adaptation_profile"].update(targets=[]))):
        copy = json.loads(json.dumps(entries))
        change(copy[i])
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)
    world.write_pilot(world.pilot(**v4, pilot_id="pilot-back"))
    assert world.tick()[1]["code"] == "PILOT_RULES_OLDER_THAN_LEDGER"


def test_adaptation_survives_a_crash_and_refuses_a_forged_entry(adapting, monkeypatch):
    """R002: the due job is worked out from the ledger, so it is adopted once whatever dies, and cannot be written by hand."""
    world, RA = adapting, RC.RA
    _v5(world, targets=["STUDY_YIELD", "FORECAST_MAP"])
    _ticks(world, 6, UNREAD)
    append = R.Ledger.append

    def dies(when):
        def patched(self, entry):
            if entry["kind"] == "ADAPTATION" and when == "before":
                raise KeyboardInterrupt
            written = append(self, entry)
            if entry["kind"] == "ADAPTATION":
                raise KeyboardInterrupt
            return written
        return patched
    for when, jobs in (("before", 0), ("after", 1)):
        with monkeypatch.context() as patch:
            patch.setattr(R.Ledger, "append", dies(when))
            with pytest.raises(KeyboardInterrupt):
                R.main(["tick"])
        assert len(_jobs(world)) == jobs and world.ledger()[-1]["kind"] == ("START" if when == "before" else "ADAPTATION")
        _three_hours(world)
    _ticks(world, 1, UNREAD)
    assert _jobs(world) == [("STUDY_YIELD", "ADOPTED", "OBSERVED_YIELD")]  # once, and used by the study after the restart
    assert _last(world, "TRIAL")["routing"]["information"]["DISPLAYED_IMBALANCE"] == 0.125 and run(["verify"])[1]["status"] == "VERIFIED"

    entries = world.ledger()
    at = next(e["ordinal"] for e in entries if e["kind"] == "ADAPTATION")
    whole = (world.state / "ledger.jsonl").read_bytes()

    def forged(change, i=at, renamed=True):
        copy = json.loads(json.dumps(entries))
        change(copy) if i is None else change(copy[i])
        for e in copy:
            if e["kind"] == "ADAPTATION" and renamed:
                e["job_id"] = RC.sha(RC.canonical({k: v for k, v in e.items() if k not in ("kind", "ordinal", "job_id")}))
        _chained(world, [dict(e, ordinal=n) for n, e in enumerate(copy)])
        try:
            RC.fold(world.ledger())
        except RC.CycleStop as stop:
            return str(stop)
        finally:
            (world.state / "ledger.jsonl").write_bytes(whole)
        return None
    assert forged(lambda e: None) is None  # rewriting alone changes nothing
    for change in (lambda e: e.update(decision="KEPT"), lambda e: e.update(new_version="EVERY_STUDY_COUNTS"), lambda e: e.update(former_version="OBSERVED_YIELD"), lambda e: e.update(role="SCOUT"),
                   lambda e: e.update(evidence_sha256="0" * 64), lambda e: e["figures"].update(mean_gain=0.9), lambda e: e.update(target="FORECAST_MAP"), lambda e: e.update(reason="OWNER_SAID_SO"),
                   lambda e: e.update(at=RC.ns_utc(RC.utc_ns(e["at"]) + 10 ** 9)), lambda e: e.update(pilot_id="pilot-9"), lambda e: e.update(extra=1), lambda e: e.pop("figures")):
        assert forged(change) == "LEDGER_INVALID"
    for change in (lambda e: e["figures"].update(candidates=True), lambda e: e["figures"].update(groups=6.0)):  # equal in Python, but other bytes under the old id
        assert forged(change, renamed=False) == "LEDGER_INVALID"
    assert forged(lambda e: e.update(job_id="0" * 64), renamed=False) == "LEDGER_INVALID"
    assert forged(lambda es: es.insert(at + 1, dict(es[at])), None) == "LEDGER_INVALID"  # a second identical job
    assert forged(lambda es: es.insert(at - 6, es.pop(at)), None) == "LEDGER_INVALID"  # one that was not due yet
    assert forged(lambda es: es.insert(at + 1, es.pop(at)), None) == "LEDGER_INVALID"  # after the choice of the study instead of before it
    # Without history a mechanism counts half, and a choice that the owner leaves out behaves as in rule set 4 although a version was adopted.
    state = RC.fold(entries)
    assert RC.information(state)[RC.ME.LINKED] == 0.5
    state["adapting"][state["pilot_id"]] = (dict(ADAPTATION, targets=["FORECAST_MAP"]), 5)
    assert RC.information(state)["DISPLAYED_IMBALANCE"] == RC.information(state)[RC.ME.LINKED] == 1.0
    # A newer release with another policy object still reads this ledger by the object that its START names; without that object nobody can.
    newer = dict(RA.POLICIES[RA.POLICY_SHA256], window_groups=30, paired={t: dict(p, min_groups=50) for t, p in RA.POLICIES[RA.POLICY_SHA256]["paired"].items()})
    digest = RC.sha(RC.canonical(newer))
    with monkeypatch.context() as patch:
        patch.setattr(RA, "POLICIES", {**RA.POLICIES, digest: newer})
        patch.setattr(RA, "POLICY_SHA256", digest)
        assert len(RC.fold(entries)["jobs"]) == 1
        patch.setattr(RA, "POLICIES", {digest: newer})
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(entries)


def test_adaptation_runs_on_its_own_budget(adapting, monkeypatch):
    """R004: one job for each tick, before the study and never at its cost; after the last start only jobs go on."""
    world = adapting
    _v5(world, max_starts=6)
    _ticks(world, 4, UNREAD)
    _ticks(world, 2, EXHAUSTED)
    assert _jobs(world) == [("STUDY_WORKERS", "STEPPED_DOWN", 4)] and kinds(world)[-5:] == ["START", "ADAPTATION", "TRIAL", "OUTCOME", "END"]
    moved = json.loads(json.dumps(world.ledger()))
    moved[-5:-2] = [moved[-5], moved[-3], moved[-4]]  # the job after the choice of the study instead of before it
    with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
        RC.fold([dict(e, ordinal=n) for n, e in enumerate(moved)])
    state = RC.fold(world.ledger())
    ended = lambda reason: [state["outcomes"][o].update(reasons=[reason]) for o in list(state["outcomes"])[-1:]] and RC.adaptation_view(state)["finished"][-1]["readable"]  # noqa: E731
    assert [ended(r) for r in ("RECEIPT_INVALID", "RECEIPT_MISMATCH", "TIMEOUT", "REPORT_MISSING", "FRAGILE")] == [False] * 4 + [True]
    # No start is left. Two jobs are due: each tick does one, and every guard still comes first.
    before = len(world.ledger())
    for name, value, code in (("memory_available_bytes", lambda: 0, "MEMORY_BELOW_FLOOR"), ("memory_available_bytes", lambda: None, "MEMORY_BELOW_FLOOR")):
        with monkeypatch.context() as patch:
            patch.setattr(R, name, value)
            assert world.tick()[1] == {"command": "tick", "status": "STOPPED", "code": code}
    with monkeypatch.context() as patch:
        patch.setattr(R.shutil, "disk_usage", lambda p: type("U", (), {"free": 0})())
        assert world.tick()[1]["code"] == "DISK_BELOW_FLOOR"
    (world.state / "STOP").touch()
    assert world.tick()[1]["code"] == "STOP_FILE_PRESENT"
    (world.state / "STOP").unlink()
    with monkeypatch.context() as patch:
        patch.setattr(R, "host_facts", lambda: (2, 1))
        assert world.tick()[1]["code"] == "HOST_PROFILE_NOT_VERIFIED"
    assert "ADAPTATION" not in [e["kind"] for e in world.ledger()[before:]]
    paused = {"command": "tick", "status": "PAUSED", "code": "STARTS_EXHAUSTED"}
    # A clock that went back decides nothing, because the entry would make the ledger unreadable. The job is done when the time is right again.
    world.now -= 5 * 3600 * 10 ** 9
    assert world.tick()[1] == paused and kinds(world)[-2:] != ["ADAPTATION", "PAUSED"] and run(["verify"])[1]["status"] == "VERIFIED"
    world.now += 5 * 3600 * 10 ** 9
    assert world.tick()[1] == paused and kinds(world)[-2:] == ["ADAPTATION", "PAUSED"]
    early = json.loads(json.dumps(world.ledger()))
    early[-2]["at"] = RC.ns_utc(RC.utc_ns(early[-2]["at"]) - 6 * 3600 * 10 ** 9)
    early[-2]["job_id"] = RC.sha(RC.canonical({k: v for k, v in early[-2].items() if k not in ("kind", "ordinal", "job_id")}))
    with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
        RC.fold(early)
    review = json.loads((world.state / "economic_review.json").read_bytes())["discovery"]["adaptation"]
    assert review["jobs_used"] == 2 and run(["verify"])[1]["status"] == "VERIFIED"
    _three_hours(world)
    assert world.tick()[1] == paused
    assert _jobs(world) == [("STUDY_WORKERS", "STEPPED_DOWN", 4), ("STUDY_WORKERS", "STEPPED_DOWN", 3), ("STUDY_YIELD", "ADOPTED", "OBSERVED_YIELD")]
    _three_hours(world)
    assert world.tick()[1] == paused and len(_jobs(world)) == 3 and kinds(world).count("START") == 6 == kinds(world).count("TRIAL")
    world.now += 70 * 3600 * 10 ** 9
    assert world.tick()[1]["code"] == "PILOT_EXPIRED"
    # An empty job budget is its own visible reason and stops no study.
    late = {"valid_from": utc(world.now - 10 ** 9), "valid_until": utc(world.now + 60 * 3600 * 10 ** 9)}
    _v5(world, "pilot-small", max_jobs=1, **late)
    _ticks(world, 3, EXHAUSTED)
    small = run(["status"])[1]["adaptation"]
    assert len(_jobs(world)) == 4 and small["jobs_used"] == small["max_jobs"] == 1 and {s["waits_because"] for s in small["subjects"]} == {"ADAPTATION_BUDGET_EXHAUSTED"}
    # Without starts, rule set 1 to 4 still writes exactly one entry and reads no floor.
    assert R._floor(world.state, world.pilot(memory_floor_bytes=1 << 60)) == "MEMORY_BELOW_FLOOR"


def test_older_rules_do_nothing_after_the_last_start(adapting, monkeypatch):
    world = adapting
    world.write_pilot(world.pilot(schema_id=RC.PILOT_SCHEMA_V4, resource_profile=PROFILE, research_profile=RESEARCH, max_starts=1))
    _ticks(world, 1, UNREAD)
    monkeypatch.setattr(R, "memory_available_bytes", lambda: 0)
    count, review = len(world.ledger()), (world.state / "economic_review.json").read_bytes()
    assert world.tick()[1] == {"command": "tick", "status": "PAUSED", "code": "STARTS_EXHAUSTED"}
    assert len(world.ledger()) == count + 1 and (world.state / "economic_review.json").read_bytes() == review


def _later(value, hours: int):
    """One observation document moved to later hours."""
    if type(value) is dict:
        return {k: v + hours * 3_600_000 if k.endswith("_ms") and type(v) is int and v > 10 ** 11 else [h + hours for h in v] if k == "period_hours" else _later(v, hours) for k, v in value.items()}
    return [_later(v, hours) for v in value] if type(value) is list else value


def test_a_tick_adopts_uses_and_takes_back_a_research_choice(adapting, monkeypatch):
    """R005: real evaluator processes, one ledger, the native entry point: outcome, comparison, adoption, use, return."""
    from tests.data_layer.analytical_research import test_mechanism_research as M
    world, ME, wallet = adapting, RC.ME, RC.ME.WALLET
    bits = lambda: _last(world, "TRIAL")["routing"]["information"]  # noqa: E731

    def studied(n: int, gain: str, code: str) -> None:
        source = world.entry(_observed(world.base, f"w{n}", ME.SOURCES[wallet], _later(M.wallet(gain), 200 * n)), ME.SOURCES[wallet])
        _v5(world, f"pilot-{n}", targets=["FORECAST_MAP", "STUDY_YIELD"], lanes=[RC.LANE_MECHANISM], sources=[*world.pilot()["sources"], source])
        _ticks(world, 1)
        assert _last(world, "OUTCOME")["reasons"][0] == code
    good, poor = ("0.60", "LEAD_FOR_FRESH_DATA"), ("0.51", "NO_POINT_ABOVE_ITS_BASELINE")
    for n in range(7):  # each result is the opposite of what the study before it forecast
        studied(n, *(poor if n % 2 else good))
    sure = bits()[wallet]
    assert _jobs(world) == [("STUDY_YIELD", "REJECTED", "EVERY_STUDY_COUNTS")] and sure < 0.01  # every study was readable, so that candidate is refused
    studied(7, *good)
    assert _jobs(world)[1:] == [("FORECAST_MAP", "ADOPTED", "EARLIER_BASE_RATE")] and bits()[wallet] > 0.8  # the next choice already reads the new version
    entries = world.ledger()
    state = RC.fold(entries)
    assert RC.forecast_choice(state)["map"] == "EARLIER_BASE_RATE" == json.loads((world.state / "economic_review.json").read_bytes())["discovery"]["feedback"]["matured"]["map"]["map"]
    assert RC.information(state) == RC.information(RC.fold(json.loads(json.dumps(entries)))) and run(["verify"])[1]["status"] == "VERIFIED"
    # Now the raw forecasts are right twice: the adopted map is worse on what came after it and goes back.
    studied(8, *good)
    studied(9, *good)
    assert _jobs(world)[-1] == ("FORECAST_MAP", "ROLLED_BACK", "AS_ESTIMATED") and RC.forecast_choice(RC.fold(world.ledger()))["map"] == "AS_ESTIMATED" and bits()[wallet] < 0.01
    # The choice orders research and nothing else.
    review = json.loads((world.state / "economic_review.json").read_bytes())
    assert (review["incumbent"], review["recommendation"]) == ("NO_TRADE", "CONTINUE_RESEARCH") and (world.state / "handoff.jsonl").read_bytes() == b""


def test_an_adopted_yield_changes_the_next_study(adapting):
    """R005, the second target: the same ledger chooses another study because of the adopted version, and a mechanism whose
    studies could never be read is still chosen when it leads."""
    from tests.data_layer.analytical_research import test_mechanism_research as M
    world, ME = adapting, RC.ME
    lanes = {"targets": ["STUDY_YIELD"], "lanes": [RC.LANE_HF, RC.LANE_MECHANISM]}
    pair = lambda tag, *names: [*world.pilot()["sources"], *(world.entry(_observed(world.base, f"{tag}-{m}", ME.SOURCES[m], M.linked() if m == ME.LINKED else M.wallet("0.51")), ME.SOURCES[m]) for m in names)]  # noqa: E731
    _v5(world, "pilot-a", **lanes, sources=pair("one", ME.LINKED, ME.WALLET))
    _ticks(world, 6, UNREAD)
    fresh = M.linked(first=M.H0 + 400)
    _v5(world, "pilot-b", **lanes, sources=[*world.pilot()["sources"], world.entry(_observed(world.base, "two", ME.SOURCES[ME.LINKED], fresh), ME.SOURCES[ME.LINKED])])
    _ticks(world, 1)
    trial = _last(world, "TRIAL")
    seen = trial["routing"]["information"]
    assert _jobs(world) == [("STUDY_YIELD", "ADOPTED", "OBSERVED_YIELD")] and trial["trial"]["parameters"]["mechanism"] == ME.LINKED and trial["routing"]["reason"] == "EXPECTED_INFORMATION"
    assert seen["DISPLAYED_IMBALANCE"] == round(1 / 6, 6) and seen[ME.LINKED] == round(1 / 3, 6)
    seen_studies = RC.adaptation_view(RC.fold(world.ledger()))["finished"]
    assert [(s["imbalance"], s["readable"]) for s in seen_studies if s["mechanism"] == ME.LINKED][-1] == (False, True) and {s["imbalance"] for s in seen_studies if s["mechanism"] in RC.RO.MECHANISMS} == {True}
    assert ME.LINKED not in {p["about"] for p in _adaptation(world)["proposals"]} and ME.WALLET in {p["about"] for p in _adaptation(world)["proposals"]}  # only a missing source is a gap
    other = json.loads(json.dumps(world.ledger()))
    job = next(e for e in other if e["kind"] == "ADAPTATION")
    job["pilot_id"] = "pilot-a"
    job["job_id"] = RC.sha(RC.canonical({k: v for k, v in job.items() if k not in ("kind", "ordinal", "job_id")}))
    with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):  # a job inside a start belongs to the pilot of that start
        RC.fold(other)
    # Before the adoption every untested mechanism promised one bit, and then the study of the displayed imbalance came first.
    entries = world.ledger()
    state = RC.fold(entries[:trial["ordinal"]])
    assert RC.information(state)["DISPLAYED_IMBALANCE"] < RC.information(state)[ME.LINKED]
    state["jobs"] = []
    assert RC.information(state)["DISPLAYED_IMBALANCE"] == RC.information(state)[ME.LINKED] == 1.0 and trial["routing"]["baseline_card_id"] != trial["card_id"]
    # Two studies that end with a readable result speak against it, and the simple rule is back; an unreadable one is still possible.
    _v5(world, "pilot-c", targets=["STUDY_YIELD"])
    _ticks(world, 1, READ)
    _ticks(world, 1, UNREAD)
    assert _jobs(world)[1:] == [("STUDY_YIELD", "ROLLED_BACK", "EVERY_STUDY_COUNTS")] and _last(world, "TRIAL")["routing"]["information"]["DISPLAYED_IMBALANCE"] == 1.0
    assert run(["verify"])[1]["status"] == "VERIFIED"


def test_workers_step_down_and_return(adapting, monkeypatch):
    """R006: fewer processes after an exhausted study, one back after enough clean ones, both in the arguments of the child."""
    world, used = adapting, []

    def study(answer):
        def child(argv, _deadline):
            used.append(int(argv[argv.index("--workers") + 1]))
            return answer
        with monkeypatch.context() as patch:
            patch.setattr(R, "run_child", child)
            _ticks(world, 1)
    _v5(world, targets=["STUDY_WORKERS"])
    for answer in (EXHAUSTED, ("TIMEOUT", None), EXHAUSTED, EXHAUSTED, UNREAD):
        study(answer)
    assert used == [5, 4, 4, 3, 3] and _jobs(world) == [("STUDY_WORKERS", "STEPPED_DOWN", 4), ("STUDY_WORKERS", "STEPPED_DOWN", 3)]  # a timeout is no exhaustion, and three stay
    assert run(["status"])[1]["study_workers"] == 3
    # Two steps down so far: six clean studies in a row bring one worker back.
    _ticks(world, 6, READ)
    study(UNREAD)
    assert used[-1] == 4 and _jobs(world)[-1] == ("STUDY_WORKERS", "STEPPED_UP", 4)
    # Another record of the owner starts at the owner's number, and a target that is left out never moves.
    _v5(world, "pilot-next", targets=["STUDY_WORKERS"])
    study(EXHAUSTED)
    _v5(world, "pilot-fixed", targets=["STUDY_YIELD"])
    study(EXHAUSTED)
    study(UNREAD)
    assert used[-3:] == [5, 5, 5] and run(["verify"])[1]["status"] == "VERIFIED"


def _learning_set(world, name: str, rows: list[dict], mode: str = RC.REAL_MODE) -> dict:
    """A version 4 batch receipt in the shape of the native runner, for the parts that this cycle reads (CONTROLLED_FIXTURE)."""
    entry = _exchange_set(world, name, [dict(proposal=None, review=None) for _ in rows])
    path = Path(entry["batch_dir"]) / "batch.json"
    receipt = json.loads(path.read_bytes())
    for result, row in zip(receipt["results"], rows):
        result.update(contract=row["contract"], hypothesis="NOT_APPLICABLE", role_learning={k: v for k, v in row.items() if k != "plan_sha256"})
    receipt.update(schema_id=RC.BATCH_SCHEMA_V4, mode=mode)
    path.write_bytes(RC.canonical(receipt))
    return entry


def _taught(world, monkeypatch, name: str, rows: list[dict], **k) -> None:
    entry = _learning_set(world, name, rows, **k)
    digest = RC.sha((Path(entry["batch_dir"]) / "batch.json").read_bytes())
    _v5(world, f"pilot-{name}", targets=["ROLE_NOTES"], lanes=[RC.LANE_INTAKE], specialist_sets=[entry])
    with monkeypatch.context() as patch:
        patch.setattr(R, "run_child", lambda argv, d: ("EXITED", {"status": "VERIFIED", "kind": "batch", "set_id": name, "batch_sha256": digest}))
        assert world.tick()[1]["outcome"] == "NOT_TESTABLE", world.ledger()[-1]
    _three_hours(world)


def _adaptation(world) -> dict:
    return json.loads((world.state / "economic_review.json").read_bytes())["discovery"]["adaptation"]


def test_a_role_note_is_adopted_only_on_matched_real_pairs(adapting, monkeypatch):
    """R009: refusals of real sets make a candidate, the next cases carry its pair, matched pairs adopt it and later ones take
    it back, each through the intake of a verified set and the next tick."""
    from tests.data_layer.analytical_research import test_research_adaptation as A
    world, first = adapting, A.FIRST
    _taught(world, monkeypatch, "synthetic", A.refused(1, 2), mode="PROTECTED_CUSTODY_SYNTHETIC")
    assert _adaptation(world)["suggested"]["pairs"] == [] and {s["waits_because"] for s in _adaptation(world)["subjects"] if s["target"] == "ROLE_NOTES"} == {"NO_REAL_SET_WAS_READ"}
    _taught(world, monkeypatch, "asks", A.refused(1, 2))
    pair, = _adaptation(world)["suggested"]["pairs"]
    assert (pair["role"], pair["notes_of_both_cases"], pair["authorizes"]) == ("EXECUTION", [{"EXECUTION": first}, {}], "NOTHING")
    assert _adaptation(world)["suggested"]["failures_for_a_lesson"] == [{"id": "failure:EXECUTION:OUTPUT_KEYS_INVALID", "text": "EXECUTION was refused with OUTPUT_KEYS_INVALID in 2 cases"}]
    _taught(world, monkeypatch, "fakes", A.pairs(range(10, 18)), mode="PROTECTED_CUSTODY_SYNTHETIC")
    _taught(world, monkeypatch, "seven", A.pairs(range(10, 17)))
    _taught(world, monkeypatch, "again", A.pairs(range(10, 17)))  # the same cases once more are no new groups
    waiting = next(s for s in _adaptation(world)["subjects"] if s["role"] == "EXECUTION")
    assert _jobs(world) == [] and (waiting["groups"], waiting["groups_needed"], waiting["waits_because"]) == (7, 8, "TOO_FEW_LATER_RESULTS")
    _taught(world, monkeypatch, "eighth", A.pairs([17]))
    _taught(world, monkeypatch, "after", [A.row(90, None, first)])
    assert _jobs(world) == [("ROLE_NOTES", "ADOPTED", first["lesson_id"])] and _last(world, "ADAPTATION")["role"] == "EXECUTION"
    told = _adaptation(world)
    assert told["lessons_in_use"] == {"EXECUTION": first} and told["suggested"]["pairs"][0]["purpose"] == "VERSION_IN_USE_AGAINST_THE_ONE_BEFORE"
    # The next question to this role carries the note as well.
    question = {"from": "IMPROVEMENT", "role": "EXECUTION", "question": "Is the size real?", "why": "The filter rests on it.", "evidence_ids": ["t1"], "evidence_sha256": {"t1": "6" * 64}}
    state = RC.fold(world.ledger())
    state["exchange"].append({"set_id": "x", "at_ns": RC.utc_ns(state["as_of"]), "rows": [dict(plan_sha256="1" * 64, receipt_id="r", subject_sha256="5" * 64, review=None, requests=[question], carried=[], answers=[])]})
    asked, = RC.adaptation_report(state, RC.adaptation_view(state), state["as_of"])["suggested"]["questions"]
    assert asked["notes"] == {"EXECUTION": first} and asked["authorizes"] == "NOTHING"
    # A question that nobody can answer is a gap until its deadline.
    now = RC.utc_ns(state["as_of"])
    with monkeypatch.context() as patch:
        patch.setattr(RC.SD, "route", lambda *a: ([{"status": "UNANSWERABLE", "deadline_ns": now + 10 ** 9, "request_id": "request-1", "reason": "ROLE_LACKS_THE_FACTS", "role": "EXECUTION"}], []))
        gaps = lambda at: [p["blocker"] for p in RC.adaptation_report(state, RC.adaptation_view(state), at)["proposals"] if p["about"] == "request-1"]  # noqa: E731
        assert gaps(RC.ns_utc(now)) == ["ROLE_LACKS_THE_FACTS"] and gaps(RC.ns_utc(now + 10 ** 9)) == []
    assert RC.adaptation_view(state)["finished"] == []  # a set that was read is no study
    # Worse later pairs take the note back.
    _taught(world, monkeypatch, "worse", A.pairs([30, 31], won=False))
    _taught(world, monkeypatch, "last", [A.row(91)])
    assert _jobs(world)[-1] == ("ROLE_NOTES", "ROLLED_BACK", None) and _adaptation(world)["lessons_in_use"] == {}
    assert run(["verify"])[1]["status"] == "VERIFIED"
    # The rows are part of the ledger: without them, or with an open form, nobody reads it.
    entries = world.ledger()
    i = next(e["ordinal"] for e in entries if e["kind"] == "OUTCOME" and e.get("role_learning"))
    for change in (lambda e: e.pop("role_learning"), lambda e: e["role_learning"].update(real="yes"), lambda e: e["role_learning"]["rows"][0].update(review="FINE"),
                   lambda e: e["role_learning"]["rows"][0]["roles"].update(TRADER={"status": "ACCEPTED", "code": None, "tokens": 1})):
        copy = json.loads(json.dumps(entries))
        change(copy[i])
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)


def test_repeated_blocks_become_proposals_only(adapting, monkeypatch):
    """R010: the same block twice in a row is one repair proposal; it goes when the source is back and changes nothing."""
    world, foot = adapting, adapting.foot / "data" / "a.json"
    found = lambda kind: [(p["about"], p["blocker"]) for p in _adaptation(world)["proposals"] if p["kind"] == kind]  # noqa: E731
    _v5(world)
    _ticks(world, 1, UNREAD)
    gaps = dict(found("CAPABILITY_GAP"))
    assert gaps[RC.ME.LINKED] == "ADMITTED_SOURCE_REQUIRED:linked_leg_books" and set(RC.RO.MECHANISMS).isdisjoint(gaps) and found("SOURCE_REPAIR") == []
    kept = foot.read_bytes()
    _writable(world.foot)
    foot.write_bytes(b"changed")
    _readonly(world.foot)
    proposals, ids = [], set()
    for _ in range(4):
        _ticks(world, 1, UNREAD)
        proposals.append(found("SOURCE_REPAIR"))
        ids |= {p["proposal_id"] for p in _adaptation(world)["proposals"] if p["kind"] == "SOURCE_REPAIR"}
    code = _last(world, "END")["sources"]["openfootball_fixture"]
    assert proposals[0] == [] and proposals[-1] == [("openfootball_fixture", code)] and code != "ADMITTED_FOR_RESEARCH" and len(ids) == 1
    # A start that died names no sources and proves nothing.
    with monkeypatch.context() as patch:
        patch.setattr(R, "verify_sources", lambda pilot: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            R.main(["tick"])
    assert len(RC.fold(world.ledger())["ended_starts"]) == 5
    _writable(world.foot)
    foot.write_bytes(kept)
    _readonly(world.foot)
    _three_hours(world)
    _ticks(world, 2, UNREAD)
    assert found("SOURCE_REPAIR") == [] and all(p["changes"] == "NOTHING" for p in _adaptation(world)["proposals"])
    assert run(["verify"])[1]["status"] == "VERIFIED"


def test_status_and_report_show_each_subject_and_why_it_waits(adapting):
    """R011: the owner sees each subject with its version, evidence, last decision and reason, before the first start as well."""
    world = adapting
    _v5(world, targets=["STUDY_YIELD", "STUDY_WORKERS", "ROLE_NOTES"])
    first = run(["status"])[1]["adaptation"]
    subject = lambda told, target: next(s for s in told["subjects"] if s["target"] == target)  # noqa: E731
    assert len(first["subjects"]) == 3 + 8 and all(s["waits_because"] for s in first["subjects"]) and first["jobs_used"] == 0 and first["changes"] == "RESEARCH_CHOICES_ONLY"
    assert subject(first, "FORECAST_MAP")["waits_because"] == "LEFT_OUT_BY_THE_OWNER" and subject(first, "FORECAST_MAP")["version_in_use"] is None
    assert (subject(first, "STUDY_WORKERS")["version_in_use"], subject(first, "STUDY_WORKERS")["waits_because"]) == (5, "AT_THE_NUMBER_OF_THE_OWNER")
    _ticks(world, 6, UNREAD)
    due = subject(run(["status"])[1]["adaptation"], "STUDY_YIELD")
    assert (due["groups"], due["groups_needed"], due["last_decision"], due["waits_because"]) == (6, 6, None, "JOB_IS_DUE")
    _ticks(world, 1, UNREAD)
    told, report = run(["status"])[1]["adaptation"], run(["report"])[1]
    done = subject(told, "STUDY_YIELD")
    assert (done["version_in_use"], done["last_decision"]["decision"], done["groups"]) == ("OBSERVED_YIELD", "ADOPTED", 1) and told["jobs_used"] == 1
    shown = json.loads((world.state / "economic_review.json").read_bytes())["discovery"]["adaptation"]
    assert shown["subjects"] == told["subjects"] and "adaptation" in json.dumps(report)
    # No active role hides that nothing was measured for it.
    assert {s["waits_because"] for s in told["subjects"] if s["role"]} == {"NO_REAL_SET_WAS_READ"} and str(world.base) not in json.dumps(told)


UNCHANGED = {
    "polymarket-host-telemetry.service": "e10fa846b65cd59d22db8d14d66c5ac0abacc56933feee59e26e99df6da54fd2",
    "polymarket-host-telemetry.timer": "c7cb8ce4ef55647b40351d881675b22be300e135c294505aabb0a37ee16373b1",
    "polymarket-research.target": "d440372c357239c70e7db93468a56727fa12993d332a5ff11811dfd17dc95bd7",
    "polymarket-research.slice": "affcb160117d196562396071cb9b070215e42c956cd600915cee578b40c24956",  # C16G ceilings
    "polymarket-execution-critical-probe.service": "fd54168cbdf6ba8bb59a89e23f5453c336393718dbe026007f4b19c81d685b5d",
    "polymarket-critical.slice": "475330a8d8eb401edc7d658d5e49eb917bb5c2b962e55a197027c3c944ce36c8",
}


def _unit(name: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in (SYSTEMD / name).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith(("#", "[")):
            key, _, value = line.partition("=")
            out.setdefault(key, []).append(value)
    return out


def test_research_cycle_units_and_operator_surface(world, tmp_path, monkeypatch):
    service, timer = _unit("polymarket-research-cycle.service"), _unit("polymarket-research-cycle.timer")
    # S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: the one unit with a network writes only the receipts and reads neither records of money nor the ledger.
    broker, daily = _unit("polymarket-source-broker.service"), _unit("polymarket-source-broker.timer")
    for key, value in {"Type": ["oneshot"], "User": ["polymarket"], "Slice": ["polymarket-research.slice"], "NoNewPrivileges": ["true"], "ProtectSystem": ["strict"], "ProtectHome": ["true"], "MemoryMax": ["512M"], "RuntimeMaxSec": ["15min"],
                       "ReadWritePaths": ["/var/lib/polymarket/local_data/source_receipts"], "RestrictAddressFamilies": ["AF_INET AF_INET6 AF_UNIX"], "CapabilityBoundingSet": [""]}.items():
        assert broker[key] == value, key
    assert broker["ExecStart"] == ["/opt/polymarket/current/.venv/bin/python -B /opt/polymarket/current/tools/alpha/run_source_broker.py cycle --needs /etc/polymarket/research-pilot/source_needs.json "
                                   "--store /var/lib/polymarket/local_data/source_receipts --choices /var/lib/polymarket/research_ops/research_choices.json"]
    assert {p.lstrip("-") for p in broker["InaccessiblePaths"][0].split()} == {*RC.INACCESSIBLE_ROOTS, "/var/lib/polymarket/local_data/research_memory", "/var/lib/polymarket/local_data/research_sources"}
    assert "PrivateNetwork" not in broker and "Restart" not in broker and "WantedBy" not in broker and "EnvironmentFile" not in broker and service["PrivateNetwork"] == ["true"]
    assert "169.254.0.0/16" in broker["IPAddressDeny"][0] and daily["Persistent"] == ["false"] and daily["Unit"] == ["polymarket-source-broker.service"] and daily["OnCalendar"] == ["*-*-* 02:15:00 UTC"] and daily["AccuracySec"] == ["1min"]
    expected = {"Type": ["oneshot"], "User": ["polymarket"], "Group": ["polymarket"],
                "Slice": ["polymarket-research.slice"], "KillMode": ["control-group"], "TimeoutStartSec": ["95min"],
                "RuntimeMaxSec": ["95min"], "MemoryMax": ["6G"], "NoNewPrivileges": ["true"], "PrivateTmp": ["true"],
                "PrivateNetwork": ["true"], "ProtectSystem": ["strict"], "ProtectHome": ["true"],
                "ReadWritePaths": ["/var/lib/polymarket/research_ops /var/lib/polymarket/local_data/research_memory"],
                "ReadOnlyPaths": ["/var/lib/polymarket/local_data/research_sources /etc/polymarket/research-pilot"],
                "ExecStart": ["/opt/polymarket/current/.venv/bin/python -B "
                              "/opt/polymarket/current/tools/deployment/run_research_cycle.py tick"]}
    for key, value in expected.items():
        assert service[key] == value, key
    inaccessible = service["InaccessiblePaths"][0].split()
    assert sorted(p.lstrip("-") for p in inaccessible) == sorted(RC.INACCESSIBLE_ROOTS)
    assert "Restart" not in service and "WantedBy" not in service  # oneshot, never a daemon, never auto-started
    assert timer == {"Description": timer["Description"], "OnCalendar": ["*-*-* 00/3:00:00 UTC"],
                     "Persistent": ["false"], "AccuracySec": ["1min"], "Unit": ["polymarket-research-cycle.service"],
                     "WantedBy": ["timers.target"]}
    assert "polymarket-research-cycle" not in (SYSTEMD / "polymarket-research.target").read_text(encoding="utf-8")
    # Existing units are byte-identical.
    for name, digest in UNCHANGED.items():
        assert hashlib.sha256((SYSTEMD / name).read_bytes()).hexdigest() == digest, name
    # Bootstrap installs and verifies both units and never enables, starts or stops the cycle timer.
    script = (REPO / "tools/deployment/bootstrap_ubuntu_24_04.sh").read_text(encoding="utf-8")
    for unit in RB.RESEARCH_CYCLE_UNITS:
        assert f"  {unit} \\" in script and f"/etc/systemd/system/{unit} \\" in script
    for line in script.splitlines():
        if "systemctl" in line:
            assert "research-cycle" not in line and "source-broker" not in line, line
    assert "install -d -o root -g root -m 0755 /etc/polymarket/research-pilot" in script
    assert "/var/lib/polymarket/research_ops" in script
    # Both units are bound to the verified release in host-manifest hashes and strict currentness.
    release = tmp_path / "release"
    shipped = release / "tools/deployment/systemd"
    shipped.mkdir(parents=True)
    installed = tmp_path / "units"
    installed.mkdir()
    RB._require_research_cycle_units(release, installed)  # both absent: consistent
    for unit in RB.RESEARCH_CYCLE_UNITS:
        shutil.copyfile(SYSTEMD / unit, shipped / unit)
    with pytest.raises(RB.BaselineError, match="RESEARCH_CYCLE_UNIT_MISMATCH"):
        RB._require_research_cycle_units(release, installed)
    for unit in RB.RESEARCH_CYCLE_UNITS:
        shutil.copyfile(SYSTEMD / unit, installed / unit)
    RB._require_research_cycle_units(release, installed)
    assert set(RB.RESEARCH_CYCLE_UNITS) <= set(RB._unit_hashes(installed))
    (installed / RB.RESEARCH_CYCLE_UNITS[0]).write_text("[Service]\nExecStart=/bin/sh\n", encoding="utf-8")
    with pytest.raises(RB.BaselineError, match="RESEARCH_CYCLE_UNIT_MISMATCH"):
        RB._require_research_cycle_units(release, installed)
    # Strict currentness itself refuses a cycle unit the verified release does not ship.
    from tests.deployment.test_runtime_baseline import _ExecutionHost, _host_commands
    host = _ExecutionHost(tmp_path / "exec_host")
    binding = host.bind()
    _host_commands(monkeypatch)
    assert host.current(binding, strict=True, ssh_port=2222)["status"] == "EXECUTION_HOST_CURRENT"
    shutil.copyfile(SYSTEMD / RB.RESEARCH_CYCLE_UNITS[1], host.units / RB.RESEARCH_CYCLE_UNITS[1])
    with pytest.raises(RB.BaselineError, match="RESEARCH_CYCLE_UNIT_MISMATCH"):
        host.current(binding, strict=True, ssh_port=2222)
    # Operator surface: status from records only, stop file, offline verify.
    code, status = run(["status"])
    assert code == 0 and status["ledger_entries"] == 0 and status["pilot_id"] == "pilot-01"
    assert status["starts_used"] == 0 and status["window"] == "ACTIVE" and status["next_tick_utc"] == "2027-01-15T09:00:00Z"
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    code, status = run(["status"])
    assert status["starts_used"] == 1 and status["last_outcome"]["outcome"] == "NOT_TESTABLE"
    assert status["deadline_utc"] == world.pilot()["valid_until"] and status["open_start"] is False
    code, verified = run(["verify"])
    assert code == 0 and verified["status"] == "VERIFIED" and verified["trials"] == 1
    assert verified["sources"] == {RC.HF_SOURCE_ID: "ADMITTED_FOR_RESEARCH", "openfootball_fixture": "ADMITTED_FOR_RESEARCH"}
    assert run(["stop"]) == (0, {"command": "stop", "status": "STOP_FILE_PRESENT"})
    assert (world.state / "STOP").exists() and run(["status"])[1]["stop_file"] is True
    for command in ("status", "verify", "tick"):
        assert str(world.base) not in json.dumps(run([command])[1])
    # The CLI runs as a real subprocess with its native argv (usage refusal without a state root).
    proc = subprocess.run([sys.executable, "-B", str(REPO / "tools/deployment/run_research_cycle.py"), "status"],
                          capture_output=True, text=True, timeout=60, cwd=str(tmp_path))
    assert proc.returncode == 1 and json.loads(proc.stdout.strip()) == {"command": "status", "status": "REFUSED",
                                                                       "code": "STATE_ROOT_MISSING"}


# ------------------------------------------------------------------ rule set 6 (S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01)

ADAPTATION_2 = {"schema_id": RC.RA.PROFILE_SCHEMA_V2, "targets": list(RC.RA.TARGETS_V2), "max_jobs": 24, "policy_sha256": RC.RA.POLICY_2_SHA256, "admitted_lessons": []}


def _v6(world, name: str = "pilot-6", paper=None, adaptation=None, **changes) -> dict:
    record = world.pilot(**{"schema_id": RC.PILOT_SCHEMA_V6, "pilot_id": name, "resource_profile": dict(PROFILE, study_workers=5), "research_profile": RESEARCH, "adaptation_profile": {**ADAPTATION_2, **(adaptation or {})},
                            "evidence_profile": {"schema_id": RC.EVIDENCE_SCHEMA, "receipt_store": str(_store(world)), "paper": paper}, **changes})
    world.write_pilot(record)
    return record


def _store(world) -> Path:
    return world.base / "var/lib/polymarket/local_data/source_receipts"


def _receipt(world, n: int = 0, good: bool = True, **changes) -> dict:
    """One sealed answer of the broker with a made network; ``good``: the first source gave a row."""
    from datetime import datetime, timezone
    from tests.tools.alpha import test_source_broker as B
    answers = {"api.github.com": B.github(("v1.0", "2026-12-01T00:00:00Z")) if good else R.SBR.ReadStop("HTTP_REFUSED"), "github.com": R.SBR.ReadStop("HTTP_REFUSED"), "pypi.org": B.feed(("1.0", "x", "Tue, 01 Dec 2026 00:00:00 GMT"))}
    shutil.rmtree(_store(world) / "pace", ignore_errors=True)  # as if the wait after a refusal was over
    with pytest.MonkeyPatch.context() as patch:
        net = B.Net(patch, answers)
        net.now = datetime.fromtimestamp(world.now // 10 ** 9 - 600, timezone.utc)
        return net.read(_store(world), B.need(**{"need_id": f"n{n}", "params": {"repository": f"acme/tool{n}", "package": f"tool{n}"}, "cutoff": "2027-06-01T00:00:00Z", **changes}))


def test_rule_set_6_is_a_new_owner_choice(adapting):
    """Only a version 6 record opens rule set 6. A version 5 pilot ends as it began, and no path of a holdout can be named."""
    world = adapting
    good = _v6(world)
    assert RC.validate_pilot(RC.canonical(good)) == good and RC.pilot_rules(good, RC.RULES) == RC.RULES_V6 == RC.RULE_ORDER[-1]
    profile = good["evidence_profile"]
    paper = {"plan": "/srv/plan.json", "plan_sha256": "a" * 64, "candidates": "/srv/c.json", "market_truth_store": "/srv/m.sqlite3", "max_decisions": 50}
    assert RC.check_evidence_profile(dict(profile, paper=paper), good["sealed_paths"])
    for bad in ({k: v for k, v in good.items() if k != "evidence_profile"}, dict(good, schema_id=RC.PILOT_SCHEMA_V5), dict(good, adaptation_profile=ADAPTATION), *(dict(good, evidence_profile=p) for p in (
            None, {}, dict(profile, extra=1), dict(profile, receipt_store="relative"), dict(profile, receipt_store=RC.SEALED_FIXED[0]), dict(profile, receipt_store="/a/../b"), dict(profile, paper={}),
            *(dict(profile, paper=dict(paper, **c)) for c in (dict(max_decisions=0), dict(max_decisions=201), dict(plan_sha256="x"), dict(candidates=RC.SEALED_FIXED[0]), dict(market_truth_store=1), dict(network=True)))))):
        with pytest.raises(RC.CycleStop):
            RC.validate_pilot(RC.canonical(bad))
    _v5(world)
    _ticks(world, 1, UNREAD)
    old = world.ledger()
    _v6(world)
    _receipt(world)
    _ticks(world, 1, UNREAD)
    now = world.ledger()
    start = _last(world, "START")
    assert now[:len(old)] == old and start["rules"] == RC.RULES_V6 and start["budget"] == {k: good[k] for k in RC.BUDGET_KEYS} and "EVIDENCE" in kinds(world) and run(["verify"])[1]["evidence"] == "REPRODUCED"
    for change in (lambda e: e.pop("budget"), lambda e: e["budget"].update(max_starts=0), lambda e: e["budget"].update(valid_until=e["at"]), lambda e: e.update(rules=RC.RULES_V5), lambda e: e["budget"].update(extra=1)):
        copy = json.loads(json.dumps(now))
        change(copy[start["ordinal"]])
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)
    _v5(world, name="pilot-back")
    assert world.tick()[1]["code"] == "PILOT_RULES_OLDER_THAN_LEDGER"


def test_sealed_receipts_enter_once_and_the_order_is_learned(adapting):
    """The tick opens no connection: it reads what was sealed. After twelve receipts the learned order is in the file that the broker reads."""
    world = adapting
    _v6(world, adaptation={"targets": ["SOURCE_ORDER"]})
    _receipt(world, 0)
    broken = (b"{}", b'{"reads": 5}', b'{"reads": null}', b'{"reads": [5]}', b"[" * 100000, b"\xff")  # each is refused alone and costs no start
    for i, raw in enumerate(broken):
        (_store(world) / "receipts" / (f"{i:064d}.json")).write_bytes(raw)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(R, "run_child", lambda argv, d: UNREAD)
        status = world.tick()[1]
        assert status["evidence"] == {"receipts": 1, "receipts_refused": len(broken), "paper": "NO_PAPER_PROGRAMME"} and kinds(world)[:2] == ["START", "EVIDENCE"]
        _three_hours(world)
        assert world.tick()[1]["evidence"]["receipts"] == 0 and kinds(world).count("EVIDENCE") == 1  # an empty round leaves no entry
        assert json.loads((world.state / R.CHOICES_NAME).read_bytes())["source_order"] == "CATALOG_ORDER"
        for n in range(1, 13):
            _receipt(world, n, good=False)
        _three_hours(world)
        assert world.tick()[1]["evidence"]["receipts"] == 12
    from src import operator_cockpit_agent_ops as shown
    told = shown.load_research_status(world.state / R.STATUS_NAME, utc(world.now), utc(world.now - 21600 * 10 ** 9))
    assert told["condition"] == "RUNNING" and {"target": "SOURCE_ORDER", "role": None, "version": "OBSERVED_ORDER", "last_decision": "ADOPTED"}.items() <= next(v for v in told["status"]["versions"] if v["target"] == "SOURCE_ORDER").items()
    assert "NO_PAPER_PROGRAMME" in told["status"]["open_gates"] and "NO_SOURCE_RECEIPTS" not in told["status"]["open_gates"]
    entries, choices = world.ledger(), R.SBR.choices(world.state / R.CHOICES_NAME)
    assert _jobs(world) == [("SOURCE_ORDER", "ADOPTED", "OBSERVED_ORDER")] and choices[0] == "OBSERVED_ORDER" and choices[1]["github-releases"] < choices[1]["pypi-release-feed"]
    seen = run(["status"])[1]
    assert seen["evidence"]["receipts"] == 13 and seen["evidence"]["roles"]["SCOUT"]["state"] == "NOTHING_SAID" and seen["evidence"]["paper"] == "NO_PAPER_PROGRAMME" and seen["evidence"]["gaps"]
    # The cockpit learns of a stop at once, and of a tick that was blocked, failed or could not read its owner record.
    now = lambda: (lambda s: (s["condition"], s["status"]["tick"]["code"]))(shown.load_research_status(world.state / R.STATUS_NAME, utc(world.now), utc(world.now - 10 ** 9)))  # noqa: E731
    assert run(["stop"])[1]["status"] == "STOP_FILE_PRESENT" and now() == ("STOPPED", "STOP_FILE_PRESENT")
    assert world.tick()[1]["code"] == "STOP_FILE_PRESENT" and now() == ("STOPPED", "STOP_FILE_PRESENT")
    (world.state / "STOP").unlink()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(R, "read_pilot", lambda: (_ for _ in ()).throw(RC.CycleStop("PILOT_CONFIG_MISSING")))
        assert world.tick()[1]["code"] == "PILOT_CONFIG_MISSING" and now() == ("BLOCKED", "PILOT_CONFIG_MISSING")
        patch.setattr(R, "cmd_tick", lambda: (_ for _ in ()).throw(TypeError("x")))
        with pytest.raises(TypeError):
            R.main(["tick"])
        assert now() == ("BLOCKED", "INTERNAL_REFUSAL")
        patch.setattr(R, "cmd_tick", lambda: (_ for _ in ()).throw(RC.CycleStop("LEDGER_INVALID")))
        assert world.tick()[1]["code"] == "LEDGER_INVALID" and now() == ("BLOCKED", "LEDGER_INVALID")
    entries, seen = world.ledger(), run(["status"])[1]
    head = f"{seen['ledger_head']['ordinal']}:{seen['ledger_head']['sha256']}"
    assert run(["verify", "--witness", head])[1]["evidence"] == "REPRODUCED"
    # The owner keeps a head elsewhere: a whole new ledger that agrees with itself no longer holds it.
    for bad in ("0:" + "0" * 64, "x", "9999:" + "0" * 64, "", "-1:" + seen["ledger_head"]["sha256"], "0" * 30 + ":" + "0" * 64):
        assert run(["verify", f"--witness={bad}"])[1]["code"] == "WITNESS_NOT_IN_LEDGER"
    # What the ledger says has to come from the sealed bytes, also when every digest of the ledger was made anew.
    at, whole = next(e["ordinal"] for e in entries if e["kind"] == "EVIDENCE"), (world.state / "ledger.jsonl").read_bytes()
    copy = json.loads(json.dumps(entries))
    copy[at]["receipts"][0]["fields"]["release_version"] = "CONFLICT"
    _chained(world, copy)
    assert run(["verify"])[1]["code"] == "EVIDENCE_NOT_REPRODUCED"
    assert run(["verify", "--witness", head])[1]["code"] == "WITNESS_NOT_IN_LEDGER"
    (world.state / "ledger.jsonl").write_bytes(whole)
    path = world.state / R.CHOICES_NAME
    kept = path.read_bytes()
    path.write_bytes(kept.replace(b"OBSERVED_ORDER", b"CATALOG_ORDER"))
    assert run(["verify"])[1]["code"] == "CHOICES_MISMATCH"
    path.write_bytes(kept)
    raw = next((_store(world) / "raw").glob("*.bin"))
    raw.write_bytes(b"other")
    assert run(["verify"])[1]["status"] == "REFUSED"

    def forged(change, i=at):
        copy = json.loads(json.dumps(entries))
        change(copy) if i is None else change(copy[i])
        try:
            RC.fold([dict(e, ordinal=n) for n, e in enumerate(copy)])
        except RC.CycleStop as stop:
            return str(stop)
        return None
    assert forged(lambda e: None) is None
    for change in (lambda e: e.update(at=utc(world.now + DAY * 10 ** 9)), lambda e: e.update(pilot_id="other"), lambda e: e.update(extra=1), lambda e: e.update(receipts=[]), lambda e: e["receipts"].append(e["receipts"][0]),
                   lambda e: e["receipts"][0].update(known_since="2030-01-01T00:00:00Z"), lambda e: e["receipts"][0]["reads"][0].update(source_id="mine"), lambda e: e["receipts"][0]["reads"][0].update(ok=1),
                   lambda e: e["receipts"][0]["fields"].update(release_version="TRUE"), lambda e: e["receipts"][0].pop("topic"), lambda e: e.update(paper={}), lambda e: e.update(receipts=None)):
        assert forged(change) == "LEDGER_INVALID"
    assert forged(lambda es: es.insert(at + 2, es.pop(at)), None) == "LEDGER_INVALID"


def _facts(plan_sha: str, *ideas, entries: int = 10, explore: int = 1) -> dict:
    return {"plan_sha256": plan_sha, "ledger_head": "h", "snapshot_id": "s", "decisions": len(ideas), "entries": entries, "explore_entries": explore, "explore_share": explore / entries, "shortfall": 0,
            "net": {"STANDARD": "0", "EXPLORE": "0"}, "ideas": list(ideas)}


def _idea(n: int, label=None, **changes) -> dict:
    return {"case": f"case-{n}", "theme": f"theme-{n // 4}", "programme": "EXPLORE", "probability": 0.95, "selected": True, "label": label, "net": None, "cost": None,
            "said": [{"role": "FORECASTER", "prediction": 0.95}, {"role": "FALSIFIER", "prediction": True}], **changes}


def test_the_end_of_an_idea_teaches_and_never_changes(adapting):
    """Every idea of a menu comes back with its later end. The learned map is in the file of the paper programme before the next idea."""
    world, name = adapting, "a" * 64
    paper = {"plan": str(world.base / "plan.json"), "plan_sha256": name, "candidates": str(world.base / "c.json"), "market_truth_store": str(world.base / "m.sqlite3"), "max_decisions": 50}
    _v6(world, paper=paper, adaptation={"targets": ["IDEA_MAP"]})
    told = [_facts(name, *(_idea(n) for n in range(24)))]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(R, "run_child", lambda argv, d: UNREAD)
        patch.setattr(R, "_paper_step", lambda root, state, paper, deadline: (told[0], "PAPER_RECORDED") if told[0] else (None, "PAPER_UNCHANGED"))
        assert world.tick()[1]["evidence"]["paper"] == "PAPER_RECORDED" and _jobs(world) == []
        _three_hours(world)
        told[0] = _facts(name, *(_idea(n, n % 2 == 0) for n in range(23)), _idea(23, "CENSORED"))
        assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
        state = RC.fold(world.ledger())
        assert state["paper"]["entries"] == 10 and len(state["ideas"]) == 24 and sum(type(i["label"]) is bool for i in state["ideas"].values()) == 23
        roles = run(["status"])[1]["evidence"]["roles"]
        assert (roles["FORECASTER"]["known"], roles["FORECASTER"]["censored"], roles["FORECASTER"]["themes"], roles["FORECASTER"]["state"]) == (23, 1, 6, "MEASURED") and roles["FALSIFIER"]["came_true"] is not None
        choices = json.loads((world.state / R.CHOICES_NAME).read_bytes())
        assert "LINKED_COMPLEMENT_CONTRACTS" in choices["open_failures"] and choices["open_failures"] == sorted(choices["open_failures"])  # what a standing need may wait for
        assert choices["idea_labels"] == [12, 23] and choices["idea_map"] == RC.RA.in_use(RC.adaptation_view(state), RC.RA.IDEAS) and [j[0] for j in _jobs(world)] == ["IDEA_MAP"]
        # A report that contradicts a recorded end is refused before the write: the ledger stays readable, and the study and new receipts go on.
        _three_hours(world)
        told[0], before = _facts(name, _idea(0, False)), len(world.ledger())
        _receipt(world, 40)
        said = world.tick()[1]
        assert said["evidence"] == {"receipts": 1, "receipts_refused": 0, "paper": "PAPER_CONTRADICTS_THE_LEDGER"} and said["status"] == "TRIAL_COMPLETE" and len(world.ledger()) > before
        assert next(e for e in reversed(world.ledger()) if e["kind"] == "EVIDENCE")["paper"] is None and run(["status"])[1]["evidence"]["receipts"] == 1
        with pytest.MonkeyPatch.context() as forged:  # the same for receipts that the ledger would not take
            forged.setattr(R, "_new_receipts", lambda *a: ([{"receipt_id": "x"}], 0))
            _three_hours(world)
            assert world.tick()[1]["evidence"] == {"receipts": 0, "receipts_refused": 1, "paper": "PAPER_CONTRADICTS_THE_LEDGER"} and RC.fold(world.ledger())
        told[0] = _facts(name, *(_idea(n, n % 2 == 0) for n in range(23)), _idea(23, "CENSORED"))
        assert world.tick()[1]["evidence"]["paper"] == "PAPER_RECORDED"
        _three_hours(world)
        # The end of an idea, once known, stays; so do its probability, theme and what the roles said.
        for bad in (_idea(0, False), _idea(0, None), _idea(0, "CENSORED"), _idea(0, True, probability=0.5), _idea(0, True, theme="x"), _idea(0, True, said=[]), dict(_idea(0, True), probability=2.0), dict(_idea(0, True), extra=1)):
            entries = world.ledger()
            e = json.loads(json.dumps(next(x for x in reversed(entries) if x["kind"] == "EVIDENCE")))
            start = next(x for x in reversed(entries) if x["kind"] == "START")
            follow = [{**start, "at": utc(world.now)}, {**e, "at": utc(world.now), "receipts": [], "paper": _facts(name, bad)}]
            with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
                RC.fold([*entries, *({**x, "ordinal": len(entries) + i} for i, x in enumerate(follow))])


def test_the_paper_programme_runs_as_one_offline_child(adapting, monkeypatch):
    """The real operator in its own process: a frozen version 2 plan over a sealed market store, read back through its own verification."""
    from datetime import datetime, timezone
    from tests.tools.alpha import test_paper_forward as P
    world, real = adapting, R.run_child
    market = world.base / "market.sqlite3"
    with P.MarketTruthStore(market) as source:
        raw = P._book_raw()
        source.append(raw, P.mt.normalize_websocket_message(raw, book_readiness={}))
    got = int(datetime(2024, 7, 3, 9, 46, 40, tzinfo=timezone.utc).timestamp()) * P.S
    start = got - 60 * P.S
    case = P.Case2(world.base, "paper", P.plan_2(P.binding_args(subject_refs=[P.CONDITION], allowed_market_ids=[P.CONDITION], decision_time_start_ns=start, decision_time_end_ns=start + 3600 * P.S, created_time_ns=start - P.S),
                                                 frozen_at_ns=start - P.S))
    tag = P.idea(known=start)
    tag["hypothesis"]["holding_until_ns"] = start + 7200 * P.S
    rows = [dict(occurrence_id=f"occurrence:{n}", market_id=P.CONDITION, asset_id="7", fair_value="0.60", source_time_ns=got + P.S // 2, decision_time_ns=got + P.S, **tag) for n in ("idea",)]
    candidates, _ = case.files(rows, [])
    paper = {"plan": str(case.plan), "plan_sha256": P.sha_file(case.plan), "candidates": str(candidates), "market_truth_store": str(market), "max_decisions": 50}
    _v6(world, paper=paper)
    calls = []

    def child(argv, deadline, *most):
        if argv[2] != str(R.TOOL_PAPER):
            return UNREAD
        calls.append(argv[3])
        assert most == (R.MAX_PAPER_OUTPUT,) and (argv[3] == "verify" or argv[argv.index("--max-market-events") + 1] == str(R.MAX_NEW_EVENTS) and R.MAX_NEW_EVENTS < P.forward.MAX_NEW_EVENTS)
        return real(argv, deadline, *most)
    monkeypatch.setattr(R, "run_child", child)
    said = world.tick()[1]
    assert said["evidence"]["paper"] == "PAPER_RECORDED" and calls == ["run", "verify"], said
    state = RC.fold(world.ledger())
    (one,) = state["ideas"].values()
    assert one["selected"] is False and one["label"] is None and state["paper"]["decisions"] == 1 and state["paper"]["explore_entries"] == 0
    assert run(["verify"])[1]["evidence"] == "REPRODUCED"
    for change in (lambda f: f.update(decisions=2), lambda f: f["ideas"][0].update(cost=0.5)):  # totals or an open idea that differ are not called reproduced
        facts = R._paper_verified(paper, world.state / R.PAPER_DIR / paper["plan_sha256"][:16], R._now_ns() + R.PAPER_SECONDS * 10 ** 9)
        change(facts)
        with monkeypatch.context() as inner:
            inner.setattr(R, "_paper_verified", lambda *a, facts=facts: facts)
            assert run(["verify"])[1]["evidence"] == "ENDED_IDEAS_REPRODUCED_THE_JOURNAL_HAS_GONE_ON"
    calls.clear()
    _three_hours(world)
    assert world.tick()[1]["evidence"]["paper"] == "PAPER_UNCHANGED" and kinds(world).count("EVIDENCE") == 1
    _three_hours(world)
    held = candidates.read_bytes()
    candidates.write_text("{")
    assert world.tick()[1]["evidence"]["paper"] == "PAPER_REFUSED:CANDIDATES_INVALID"
    candidates.unlink()
    _three_hours(world)
    assert world.tick()[1]["evidence"]["paper"] == "NO_FRESH_PAPER_INPUT"
    candidates.write_bytes(held)
    case.plan.write_bytes(case.plan.read_bytes() + b" ")
    _three_hours(world)
    assert world.tick()[1]["evidence"]["paper"] == "PAPER_PLAN_CHANGED"


def test_the_tick_gets_a_verified_report_from_a_store_with_a_gap(adapting, monkeypatch):
    """A recorded book that nobody can trade on is one named gap for the unchanged tick; a corrupt store is refused by name each time."""
    from tests.tools.alpha import test_paper_forward as P
    world, real = adapting, R.run_child
    case = P.Recorded(world.base, "paper")
    case.plan = case._write("plan.json", P.plan_2(json.loads(case.plan.read_bytes())["binding"], frozen_at_ns=case.START - 61 * P.S))
    case.book(0)
    case.change(1, ("SELL", "0.42", "0"))
    tag = P.idea(known=case.START - P.S)
    tag["hypothesis"]["holding_until_ns"] = case.START + 7200 * P.S
    candidates = case.root / "ideas.json"
    candidates.write_text(json.dumps(dict(schema=P.forward.CANDIDATES_SCHEMA_V2, candidates=[dict(row, **tag) for row in case.rows(2, fair="0.60")])))
    paper = {"plan": str(case.plan), "plan_sha256": P.sha_file(case.plan), "candidates": str(candidates), "market_truth_store": str(case.market), "max_decisions": 50}
    _v6(world, paper=paper)
    monkeypatch.setattr(R, "run_child", lambda argv, deadline, *most: real(argv, deadline, *most) if argv[2] == str(R.TOOL_PAPER) else UNREAD)
    said = world.tick()[1]
    assert said["evidence"]["paper"] == "PAPER_RECORDED", said
    state = RC.fold(world.ledger())
    (one,) = state["ideas"].values()
    assert one["selected"] is False and one["label"] is None and state["paper"]["decisions"] == 1 and state["paper"]["explore_entries"] == 0
    report = json.loads((world.state / R.PAPER_DIR / paper["plan_sha256"][:16] / "report.json").read_bytes())
    assert report["market_gaps"]["added_by_reason"]["EMPTY_ASK"] == 1 and report["market_gaps"]["gapped_assets"] == ["7"] and report["programmes"]["left_out"] == {"EXPLORATION_SHARE_USED": 1}
    assert run(["verify"])[1]["evidence"] == "REPRODUCED"
    _three_hours(world)
    assert world.tick()[1]["evidence"]["paper"] == "PAPER_UNCHANGED" and kinds(world).count("EVIDENCE") == 1
    case.book(3, market="0x" + "b" * 64)  # one asset in two markets is corrupt and no gap
    for _tick in range(2):
        _three_hours(world)
        assert world.tick()[1]["evidence"]["paper"] == "PAPER_REFUSED:MARKET_EVENT_INVALID" and kinds(world).count("EVIDENCE") == 1


def test_a_choice_that_the_owner_leaves_out_is_not_used(adapting):
    """The next record of the owner names other targets: the readers get the first version again, as the status says."""
    world, first = adapting, {"source_order": "CATALOG_ORDER", "idea_map": "AS_ESTIMATED"}
    state = {"rules": RC.RULES_V6, "pilot_id": "p", "evidence": [], "ideas": {}, "ended_starts": []}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(RC, "adaptation_view", lambda s: {})
        patch.setattr(RC.RA, "idea_labels", lambda v: [])
        patch.setattr(RC.RA, "proposals", lambda *a: [])
        patch.setattr(RC, "_waiting", lambda s: [])
        patch.setattr(RC.RA, "in_use", lambda v, t: f"LEARNED_{t}")
        for targets, own in (([], {}), (["SOURCE_ORDER"], {"source_order": "LEARNED_SOURCE_ORDER"}), (["IDEA_MAP"], {"idea_map": "LEARNED_IDEA_MAP"})):
            told = RC.research_choices({**state, "adapting": {"p": [{"targets": targets}]}}, "h")
            assert {k: told[k] for k in first} == {**first, **own}
    # The same with a real ledger.
    _v6(world, adaptation={"targets": ["SOURCE_ORDER"]})
    for n in range(13):
        _receipt(world, n, good=False)
    order = lambda: json.loads((world.state / R.CHOICES_NAME).read_bytes())["source_order"]  # noqa: E731
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(R, "run_child", lambda argv, d: UNREAD)
        world.tick()
        assert order() == "OBSERVED_ORDER"
        _three_hours(world)
        _v6(world, name="pilot-7", adaptation={"targets": ["STUDY_YIELD"]})
        world.tick()
    status = json.loads((world.state / R.STATUS_NAME).read_bytes())
    assert order() == "CATALOG_ORDER" and [v["version"] for v in status["versions"] if v["target"] == "SOURCE_ORDER"] == [None] and run(["verify"])[1]["status"] == "VERIFIED"


def test_the_cockpit_reads_what_the_tick_wrote_after_a_partial_exit(adapting):
    """The real writer with the real reader: a net of 28 digits is shown with six."""
    from src import operator_cockpit_agent_ops as panel
    world, name = adapting, "a" * 64
    _v6(world, paper={"plan": str(world.base / "plan.json"), "plan_sha256": name, "candidates": str(world.base / "c.json"), "market_truth_store": str(world.base / "m.sqlite3"), "max_decisions": 50})
    facts = {**_facts(name, _idea(0)), "net": {"STANDARD": "3.571428571428571428571428571", "EXPLORE": "-0.1234567890123456789012345678"}}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(R, "run_child", lambda argv, d: UNREAD)
        patch.setattr(R, "_paper_step", lambda *a: (facts, "PAPER_RECORDED"))
        world.tick()
    shown = panel.load_research_status(world.state / R.STATUS_NAME, utc(world.now), "2000-01-01T00:00:00Z")
    assert shown["status"]["paper"]["net"] == {"STANDARD": "3.571429", "EXPLORE": "-0.123457"} and RC.fold(world.ledger())["paper"]["net"] == facts["net"]


def test_a_long_report_of_the_paper_programme_is_read_whole():
    line = "import json; print(json.dumps({'x': 'a' * (2 << 20)}))"
    argv, end = [sys.executable, "-B", "-c", line], R._now_ns() + 60 * 10 ** 9
    assert R.run_child(argv, end) == ("EXITED", None) and len(R.run_child(argv, end, R.MAX_PAPER_OUTPUT)[1]["x"]) == 2 << 20


def test_a_clock_that_goes_back_after_a_crash_writes_nothing(adapting, monkeypatch):
    world = adapting
    _v6(world, max_starts=1, adaptation={"targets": ["SOURCE_ORDER"]})
    _ticks(world, 1, UNREAD)
    _receipt(world, 1)
    append = R.Ledger.append

    def dies(self, entry):
        written = append(self, entry)
        if entry["kind"] == "EVIDENCE":
            raise KeyboardInterrupt
        return written
    with monkeypatch.context() as patch:
        patch.setattr(R.Ledger, "append", dies)
        with pytest.raises(KeyboardInterrupt):
            R.main(["tick"])
    held, now = world.ledger(), world.now
    world.now = now - 3600 * 10 ** 9
    assert world.tick()[1]["code"] == "CLOCK_WENT_BACK" and world.ledger() == held
    world.now = now  # the same second is no earlier one
    assert world.tick()[1]["code"] == "STARTS_EXHAUSTED" and kinds(world)[-1] == "PAUSED" and RC.fold(world.ledger())


def test_learning_goes_on_after_the_last_start(adapting, monkeypatch):
    """Rule set 6 outside a start: evidence and one job, then the entry that says why there was no start. A crash in between is read."""
    world = adapting
    _v6(world, max_starts=1, adaptation={"targets": ["SOURCE_ORDER"]})
    _ticks(world, 1, UNREAD)
    for n in range(12):
        _receipt(world, n, good=False)
    append = R.Ledger.append

    def dies(self, entry):
        written = append(self, entry)
        if entry["kind"] == "EVIDENCE":
            raise KeyboardInterrupt
        return written
    with monkeypatch.context() as patch:
        patch.setattr(R.Ledger, "append", dies)
        with pytest.raises(KeyboardInterrupt):
            R.main(["tick"])
    assert kinds(world)[-1] == "EVIDENCE"
    _three_hours(world)
    assert world.tick()[1]["code"] == "STARTS_EXHAUSTED" and kinds(world)[-3:] == ["EVIDENCE", "ADAPTATION", "PAUSED"] and run(["verify"])[1]["evidence"] == "REPRODUCED"
    entries = world.ledger()
    for change in (lambda es: es[-1].update(code="PILOT_EXPIRED", at=es[-2]["at"]), lambda es: es[-1].update(pilot_id="other", at=es[-2]["at"]), lambda es: es[0]["budget"].update(max_starts=2)):
        copy = json.loads(json.dumps(entries))
        change(copy)
        with pytest.raises(RC.CycleStop, match="LEDGER_INVALID"):
            RC.fold(copy)
    world.now -= 4 * 3600 * 10 ** 9
    assert world.tick()[1]["evidence"] == {"code": "CLOCK_WENT_BACK"}
