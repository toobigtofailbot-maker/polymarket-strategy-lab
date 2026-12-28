"""Operator and services of the autonomous paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01).

  template                       print a record with empty owner values; it grants nothing
  authorize --record FILE        root, at a terminal: check the record, take the typed SHA-256, install it
  status | verify                read only
  stop                           any operator: no part begins anything new
  resume | revoke                root: take the stop away | end the installed record for good
  collect | step | models        the three services, each until the record ends

One root-owned record in /etc/polymarket/autonomous-paper allows recurring paper cycles, research calls and conversations inside
its own limits. Nothing here writes, renews or widens that record, places an order at a venue or knows a wallet. ``collect`` is
the only part with the public network, ``models`` the only one that can reach the custody folder, and ``step`` has no network.
The parts exchange files only. The rules are in ``src/research_runtime/autonomous_paper.py``.

Output: one JSON object with closed codes. Exit codes: 0 done or nothing to do, 1 refused, 2 usage.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import stat
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import research_adaptation as RA  # noqa: E402
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha  # noqa: E402
from src.research_runtime import autonomous_paper as AP  # noqa: E402
from tools.alpha import run_paper_forward as PF  # noqa: E402
from tools.deployment import run_research_cycle as RR  # noqa: E402
from tools.deployment import runtime_baseline as RB  # noqa: E402

RECORD_DIR = Path("/etc/polymarket/autonomous-paper")
RECORD_NAME, REVOKED_NAME = "authorization.json", "revoked.json"
STATE_ROOT = Path("/var/lib/polymarket/autonomous_paper")
TRUSTED_OWNER_UID = 0
REVOKED_SCHEMA = "s10-paper-standing-revocations-v1"
STOP_MARK, REFUSED_MARK = "stop", "source_refused"
PARTS = ("collect", "step", "models")
STOPPED_PAUSE = 10


@dataclass
class World:
    """What a service meets outside this process. Only a Python caller can give another one, and then only for a fixture record."""
    fixture: bool = False
    clock: Callable[[], int] = time.time_ns
    sleep: Callable[[float], None] = time.sleep
    transport: object = None
    connection: object = None
    broker: object = None
    custody: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Standing:
    record: dict
    sha256: str
    allows: str
    final: bool


# ------------------------------------------------------------------ the record and its ends


def _trusted(path: Path, missing: str, code: str) -> bytes | None:
    """Bytes of one file that only root can have written, in a folder that only root can change. None when it is not there."""
    for at, folder in ((path.parent, True), (path, False)):
        try:
            info = os.lstat(at)
        except FileNotFoundError:
            return None
        except OSError:
            raise CycleStop(missing) from None
        _require((stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                 and info.st_uid == TRUSTED_OWNER_UID and not info.st_mode & 0o022, code)
    try:
        with open(path, "rb") as handle:
            now = os.fstat(handle.fileno())
            _require((now.st_dev, now.st_ino) == (info.st_dev, info.st_ino), code)
            return handle.read(AP.MAX_RECORD_BYTES + 1)
    except OSError:
        raise CycleStop(missing) from None


def host_sha256() -> str:
    try:
        return sha(RB.MACHINE_ID_PATH.read_bytes().strip())
    except OSError:
        raise CycleStop("HOST_IDENTITY_UNAVAILABLE") from None


def release() -> str:
    try:
        return RR.active_release()
    except Exception:  # noqa: BLE001 - closed code only
        raise CycleStop("RELEASE_IDENTITY_UNAVAILABLE") from None


def _bound(raw: bytes) -> dict:
    record = AP.check_record(raw, _exploration_ok)
    refused = AP.binding_refusal(record, release(), host_sha256())
    _require(refused is None, str(refused))
    return record


def _exploration_ok(value: object) -> bool:
    try:
        return PF._exploration_ok(value)
    except PF.ForwardStop:
        return False


def _revoked() -> set[str]:
    raw = _trusted(RECORD_DIR / REVOKED_NAME, "REVOCATIONS_UNREADABLE", "REVOCATIONS_UNTRUSTED")
    if raw is None:
        return set()
    value = AP.closed(AP.strict(raw, "REVOCATIONS_INVALID"), {"schema_id", "revoked"}, "REVOCATIONS_INVALID")
    _require(value["schema_id"] == REVOKED_SCHEMA and type(value["revoked"]) is list and all(map(AP.hexed, value["revoked"])), "REVOCATIONS_INVALID")
    return set(value["revoked"])


def read_standing(world: World, now_ns: int | None = None) -> Standing:
    """Read and check everything again, each time. Any doubt is a closed code and nothing runs."""
    raw = _trusted(RECORD_DIR / RECORD_NAME, "RECORD_MISSING", "RECORD_UNTRUSTED")
    _require(raw is not None, "RECORD_MISSING")
    record = _bound(raw)
    _require(AP.is_fixture(record) == world.fixture, "FIXTURE_AND_REAL_MIXED")
    digest = sha(raw)
    allows, final = AP.standing(record, digest, _revoked(), (STATE_ROOT / STOP_MARK).exists(), world.clock() if now_ns is None else now_ns)
    return Standing(record, digest, allows, final)


class Gate:
    """The one question that every service asks before each of its next steps."""

    def __init__(self, world: World) -> None:
        self.world, self.first = world, read_standing(world)

    def now(self) -> Standing:
        found = read_standing(self.world)
        _require(found.sha256 == self.first.sha256, "RECORD_CHANGED")
        return found

    def open(self) -> Standing | None:
        """What is allowed now, or None when nothing may begin. A stop is looked at again later, an end is an end."""
        found = self.now()
        if found.final:
            raise CycleStop(found.allows)
        return found if found.allows in ("ACTIVE", "EXITS_ONLY") else None


def _root_only() -> None:
    _require(hasattr(os, "geteuid") and os.geteuid() == TRUSTED_OWNER_UID, "OWNER_ROOT_REQUIRED")


def _install(name: str, raw: bytes) -> None:
    RECORD_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)
    os.chmod(RECORD_DIR, 0o755)
    tmp = RECORD_DIR / f".{name}.{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, raw)
        os.fchmod(fd, 0o644)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, RECORD_DIR / name)
    RR._fsync_dir(RECORD_DIR)


def cmd_template() -> dict:
    exploration = {"schema_id": PF.EXPLORATION_SCHEMA, "target_percent": 10, "upper_percent": 20, "window": 100, "standard_first": 4, "thesis_percent": "1",
                   "aggregate_percent": "5", "daily_loss_percent": "2", "comparator_percent": 20, "min_edge": "0.02", "seed": ""}
    return AP.template(release(), host_sha256(), exploration, next(k for k, p in RA.POLICIES.items() if "review" in p["lesson"]))


def cmd_authorize(path: Path) -> dict:
    _root_only()
    try:
        raw = path.read_bytes()
    except OSError:
        raise CycleStop("RECORD_MISSING") from None
    record = _bound(raw)
    _require(not AP.is_fixture(record), "FIXTURE_AND_REAL_MIXED")
    allows, final = AP.standing(record, sha(raw), _revoked(), False, time.time_ns())
    _require(not final, allows)
    _require(RR._typed_digest() == sha(raw), "TYPED_DIGEST_MISMATCH")
    _install(RECORD_NAME, raw)
    return {"status": "RECORD_INSTALLED", "authorization_id": record["authorization_id"], "record_sha256": sha(raw), "valid_until": record["valid_until"]}


def cmd_stop() -> dict:
    _require(STATE_ROOT.is_dir(), "STATE_ROOT_MISSING")
    try:
        RR._write_once(STATE_ROOT / STOP_MARK, b"")
    except FileExistsError:
        return {"status": "ALREADY_STOPPED"}
    return {"status": "STOPPED"}


def cmd_resume() -> dict:
    _root_only()
    found = [name for name in (STOP_MARK, REFUSED_MARK) if (STATE_ROOT / name).exists()]
    for name in found:
        (STATE_ROOT / name).unlink()
    RR._fsync_dir(STATE_ROOT)
    return {"status": "RESUMED", "taken_away": found}


def cmd_revoke() -> dict:
    """Works for every installed record, also one that this release would refuse."""
    _root_only()
    raw = _trusted(RECORD_DIR / RECORD_NAME, "RECORD_MISSING", "RECORD_UNTRUSTED")
    _require(raw is not None, "RECORD_MISSING")
    _install(REVOKED_NAME, canonical({"schema_id": REVOKED_SCHEMA, "revoked": sorted(_revoked() | {sha(raw)})}))
    return {"status": "REVOKED", "record_sha256": sha(raw)}


# ------------------------------------------------------------------ services


def serve(part: str, begin: Callable[[Gate, World], Callable[[Standing], float]], world: World) -> dict:
    """One service until the record ends. ``begin`` prepares it and gives its step; a step says how long to wait."""
    with RR._lock(_folder("locks", part)) as held:
        _require(held, "ALREADY_RUNNING")
        gate = Gate(world)
        if gate.now().final:
            return {"status": "ENDED", "reason": gate.now().allows}
        work = begin(gate, world)
        while True:
            try:
                found = gate.open()
            except CycleStop as stop:
                close = getattr(work, "close", None)
                if close is not None:
                    close(str(stop))
                return {"status": "ENDED", "reason": str(stop)}
            world.sleep(STOPPED_PAUSE if found is None else work(found))


def _folder(*names: str) -> Path:
    path = STATE_ROOT.joinpath(*names)
    path.mkdir(mode=0o750, parents=True, exist_ok=True)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("template", "stop", "resume", "revoke"):
        commands.add_parser(name)
    commands.add_parser("authorize").add_argument("--record", required=True, type=Path)
    args = parser.parse_args(argv)
    run = {"template": cmd_template, "stop": cmd_stop, "resume": cmd_resume, "revoke": cmd_revoke, "authorize": lambda: cmd_authorize(args.record)}
    try:
        out, code = run[args.command](), 0
    except CycleStop as stop:
        out, code = {"status": "REFUSED", "reason": str(stop)}, 1
    except Exception as error:  # noqa: BLE001 - the kind of the error only, never its text
        out, code = {"status": "REFUSED", "reason": "COMMAND_FAILED", "kind": type(error).__name__}, 1
    print(json.dumps(out, sort_keys=True, indent=2 if args.command == "template" else None))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
