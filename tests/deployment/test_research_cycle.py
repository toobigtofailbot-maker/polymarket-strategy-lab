"""S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 R001-R007: the bounded autonomous research cycle.

Every test builds the production layout in a temporary tree with production permissions (0750 state
root, read-only 0550/0440 sources, a non-writable record directory), runs the real operator, and runs
the HF-L2 lane as the real ``run_hf_l2_research.py study`` subprocess with its native argv. The uid-0
trust rule is exercised by replacing one module constant in-process; its production value is asserted.
Linux-only (flock, process groups, POSIX permissions); elsewhere the module skips with that reason.
Provider calls do not exist here; the specialist intake lane is exercised with a fixture batch only.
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


def _hf_source(base: Path) -> Path:
    """The native HF-L2 owner layout over both development dates: receipts + raw/<rev>/data/..."""
    tmp = base / "hfbuild"
    day2 = [book(t, DAY + at, b, a, rowid=100 + i) for i, (t, at, b, a) in enumerate([
        (TOKEN_A, 28, [("0.40", "100")], [("0.42", "10")]), (TOKEN_B, 28, [("0.58", "10")], [("0.60", "100")])])]
    files = [write(tmp, default_books(), root_name="src/raw"),
             write(tmp, [trade(TOKEN_A, 40, rowid=1)], table="trades", root_name="src/raw"),
             write(tmp, day2, day="2026-11-19", root_name="src/raw")]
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
    def __init__(self, base: Path, monkeypatch) -> None:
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
        self.hf = _hf_source(base)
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
                       (lambda p: os.link(reserved, p), "SOURCE_ALTERED")):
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

def test_research_memory_queue_and_selection(world):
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
    before = len(AR.load_and_verify_alpha_factory_registry(world.registry).snapshot.entries)
    assert world.tick()[1]["status"] == "TRIAL_COMPLETE"
    # Restart between ticks: a fresh process state (module reload) sees the same durable records.
    import importlib
    reloaded = importlib.reload(R)
    for name, value in (("STATE_ROOT", world.state), ("PILOT_DIR", world.pilot_dir),
                        ("TRUSTED_OWNER_UID", os.geteuid()), ("active_release", lambda: RELEASE),
                        ("memory_available_bytes", lambda: 8 << 30)):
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


# ------------------------------------------------------------------ R007

UNCHANGED = {
    "polymarket-host-telemetry.service": "e10fa846b65cd59d22db8d14d66c5ac0abacc56933feee59e26e99df6da54fd2",
    "polymarket-host-telemetry.timer": "c7cb8ce4ef55647b40351d881675b22be300e135c294505aabb0a37ee16373b1",
    "polymarket-research.target": "d440372c357239c70e7db93468a56727fa12993d332a5ff11811dfd17dc95bd7",
    "polymarket-research.slice": "98d46016d65eb5169fb5a37039ef63dc725c71a7e2d26ec1672c4f13c922991c",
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
    expected = {"Type": ["oneshot"], "User": ["polymarket"], "Group": ["polymarket"],
                "Slice": ["polymarket-research.slice"], "KillMode": ["control-group"], "TimeoutStartSec": ["95min"],
                "RuntimeMaxSec": ["95min"], "MemoryMax": ["4G"], "NoNewPrivileges": ["true"], "PrivateTmp": ["true"],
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
            assert "research-cycle" not in line, line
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
