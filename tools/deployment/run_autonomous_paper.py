"""Operator and services of the autonomous paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01).

  template                       print a record with empty owner values; it grants nothing
  authorize --record FILE        root, at a terminal: check the record, take the typed SHA-256, install it
  status                         read only: what the step service last wrote
  verify                         read only: every seal, row, store, opening, choice and claim worked out again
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
import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import traceback
import zlib

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import research_adaptation as RA  # noqa: E402
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha  # noqa: E402
from src.data_layer.analytical_research import source_broker as SB  # noqa: E402
from src.data_layer.polymarket import market_truth_data_api as DA  # noqa: E402
from src.data_layer.polymarket import market_truth_websocket as WS  # noqa: E402
from src.data_layer.polymarket.market_truth import AcquisitionLimits, MarketTruthError  # noqa: E402
from src.data_layer.polymarket.market_truth_store import MarketTruthStore  # noqa: E402
from src import operator_cockpit_agent_ops as VIEW  # noqa: E402
from src import status_envelope as envelope  # noqa: E402
from src.research_runtime import autonomous_paper as AP  # noqa: E402
from tools.alpha import run_paper_forward as PF  # noqa: E402
from tools.alpha import run_source_broker as BR  # noqa: E402
from tools.deployment import run_research_cycle as RR  # noqa: E402
from tools.deployment import runtime_baseline as RB  # noqa: E402

RECORD_DIR = Path("/etc/polymarket/autonomous-paper")
RECORD_NAME, REVOKED_NAME = "authorization.json", "revoked.json"
STATE_ROOT = Path("/var/lib/polymarket/autonomous_paper")
TRUSTED_OWNER_UID = 0
REVOKED_SCHEMA = "s10-paper-standing-revocations-v1"
STOP_MARK, REFUSED_MARK = "stop", "source_refused"
PARTS = ("collect", "step", "models")
STOPPED_PAUSE, LONGEST_WAIT = 10, 900  # seconds; the second one is the longest that wait_after gives


@dataclass
class World:
    """What a service meets outside this process. Only a Python caller can give another one, and then only for a fixture record."""
    fixture: bool = False
    clock: Callable[[], int] = time.time_ns
    sleep: Callable[[float], None] = time.sleep
    nap: Callable[[float], object] = asyncio.sleep
    transport: object = None
    connection: object = None
    broker: object = None
    custody: dict = field(default_factory=dict)
    release: str | None = None  # asked once: a process never changes the release that it runs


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


def _bound(raw: bytes, own_release: str) -> dict:
    record = AP.check_record(raw, _exploration_ok)
    refused = AP.binding_refusal(record, own_release, host_sha256())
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
    world.release = world.release or release()
    record = _bound(raw, world.release)
    _require(AP.is_fixture(record) == world.fixture, "FIXTURE_AND_REAL_MIXED")
    digest = sha(raw)
    allows, final = AP.standing(record, digest, _revoked(), (STATE_ROOT / STOP_MARK).exists(), world.clock() if now_ns is None else now_ns)
    return Standing(record, digest, allows, final)


class Gate:
    """The one question that every service asks before each of its next steps."""

    def __init__(self, world: World) -> None:
        self.world, self.first = world, read_standing(world)
        self.allows = self.first.allows

    def now(self) -> Standing:
        found = read_standing(self.world)
        _require(found.sha256 == self.first.sha256, "RECORD_CHANGED")
        self.allows = found.allows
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
    exploration = {"schema_id": PF.EXPLORATION_SCHEMA, "target_percent": 10, "upper_percent": 20, "window": AP.POLICY_WINDOW, "standard_first": 4, "thesis_percent": "1",
                   "aggregate_percent": "5", "daily_loss_percent": "2", "comparator_percent": 20, "min_edge": AP.PP.KNOBS["exploration_min_edge"][0], "seed": ""}
    return AP.template(release(), host_sha256(), exploration, next(k for k, p in RA.POLICIES.items() if "review" in p["lesson"]))


def cmd_authorize(path: Path) -> dict:
    _root_only()
    try:
        raw = path.read_bytes()
    except OSError:
        raise CycleStop("RECORD_MISSING") from None
    record = _bound(raw, release())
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
    """One service until the record ends. ``begin`` prepares it and gives its step; a step says how long to wait.
    Without a valid record this is a normal end with its reason, so that systemd does not start it again."""
    with RR._lock(_folder("locks", part)) as held:
        _require(held, "ALREADY_RUNNING")
        try:
            gate = Gate(world)
        except CycleStop as stop:
            return {"status": "NOT_ALLOWED", "reason": str(stop)}
        if (over := gate.now()).final:
            out = {"status": "ENDED", "reason": over.allows}
            if getattr(begin, "ends_open_work", False):  # a seal or a frozen cycle that a crash left open just before the end
                try:
                    begin(gate, world).close(over.allows)
                except CycleStop as stop:
                    out["left_open"] = str(stop)
            return out
        work = begin(gate, world)
        while True:
            try:
                found = gate.open()
            except CycleStop as stop:
                close = getattr(work, "close", None)
                if close is not None:
                    close(str(stop))
                return {"status": "ENDED", "reason": str(stop)}
            if found is None and (idle := getattr(work, "idle", None)) is not None:
                idle(gate.allows)
            world.sleep(STOPPED_PAUSE if found is None else work(found))


def _folder(*names: str) -> Path:
    path = STATE_ROOT.joinpath(*names)
    path.mkdir(mode=0o750, parents=True, exist_ok=True)
    return path


def _write_new(path: Path, data: bytes) -> None:
    """One whole file, once. A name that exists is never written again."""
    if path.exists():
        raise FileExistsError(path.name)
    RR._atomic_write(path, data)


def _load(path: Path, code: str) -> dict:
    try:
        return AP.strict(path.read_bytes(), code)
    except OSError:
        raise CycleStop(code) from None


def _file_sha256(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _utc_micro(ns: int) -> str:
    whole, rest = divmod(ns, AP.NS)
    return datetime.fromtimestamp(whole, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{rest // 1000:06d}Z"


def _micro_ns(text: str) -> int:
    whole, _, rest = text.rstrip("Z").partition(".")
    return AP.utc_ns(whole + "Z") + int((rest or "0").ljust(9, "0")[:9])


def segments() -> list[Path]:
    return sorted(p for p in _folder("collect", "segments").iterdir() if p.is_dir() and p.name.isdigit())


def agreeing_origins(fields: dict) -> list[str]:
    """The sources whose fact was delivered and that say the same as its first voice; one that disagrees corroborates nothing."""
    return sorted({v["origin"] for name, f in fields.items() if f["state"] in SB.DELIVERED for v in f["voices"] if SB._same(name, v["value"]) == SB._same(name, f["voices"][0]["value"])})


def packed(folder: Path) -> Path:
    return folder / "store.sqlite3.gz"


def unpack(folder: Path, out: object) -> str:
    """Write the packed store of one segment to ``out``; the digest of what came out."""
    digest = hashlib.sha256()
    try:
        with gzip.open(folder, "rb") as handle:
            while block := handle.read(1 << 20):
                digest.update(block)
                out.write(block)
    except (EOFError, zlib.error, gzip.BadGzipFile):
        raise CycleStop("SEGMENT_CHANGED") from None
    return digest.hexdigest()


def _unpacks_to(path: Path, digest: str) -> bool:
    with open(os.devnull, "wb") as nowhere:
        try:
            return unpack(path, nowhere) == digest
        except CycleStop:
            return False


def pack(folder: Path, sealed: dict) -> bool:
    """Put the packed form in the place of a finished store. The store goes only after the packed bytes on the disk gave the
    sealed digest again; whatever fails before that leaves it where it is."""
    store, end = folder / "store.sqlite3", packed(folder)
    part = end.with_suffix(".part")
    try:
        if not end.exists() or not _unpacks_to(end, sealed["store_sha256"]):  # nothing yet, or a packed form that broke on the disk
            part.unlink(missing_ok=True)  # left by a kill
            with open(store, "rb") as raw, open(part, "wb") as out:
                with gzip.GzipFile(filename="", mode="wb", compresslevel=6, fileobj=out, mtime=0) as made:
                    shutil.copyfileobj(raw, made, 1 << 20)
                out.flush()
                os.fsync(out.fileno())
            _require(_unpacks_to(part, sealed["store_sha256"]), "SEGMENT_CHANGED")
            part.chmod(0o440)
            os.replace(part, end)
            RR._fsync_dir(folder)
    except (OSError, CycleStop):
        part.unlink(missing_ok=True)
        return False
    store.unlink()
    return True


def stand_again(folder: Path, sealed: dict) -> None:
    """The plain store of a sealed segment from its packed form. A restored backup can hold only that one, when the cycle ended and
    the store was packed after the journal had been copied."""
    store = folder / "store.sqlite3"
    if store.exists() or not packed(folder).exists():
        return
    part = store.with_suffix(".part")
    part.unlink(missing_ok=True)  # one that a kill left can be read-only
    with open(part, "wb") as out:
        same = unpack(packed(folder), out) == sealed["store_sha256"]
        out.flush()
        os.fsync(out.fileno())
    _require(same, "SEGMENT_CHANGED")
    part.chmod(0o440)
    os.replace(part, store)
    RR._fsync_dir(folder)


_SEALS: dict[Path, tuple] = {}  # checked seals of this process: (time, size and place of the file, the seal before, seal, digest)


def seals() -> list[tuple[Path, dict, str]]:
    """Every sealed segment in its order; a missing, changed or doubled link is refused. A file that has not changed is read once."""
    out, before = [], None
    for number, path in enumerate(segments(), 1):
        _require(path.name == f"{number:06d}", "SEAL_CHAIN_BROKEN")
        if not (path / "seal.json").exists():
            _require(number == len(segments()), "SEAL_CHAIN_BROKEN")
            break
        info = (path / "seal.json").stat()
        state = (info.st_mtime_ns, info.st_ctime_ns, info.st_size, info.st_ino, before)
        if path not in _SEALS or _SEALS[path][0] != state:
            raw = (path / "seal.json").read_bytes()
            _SEALS[path] = state, AP.check_seal(AP.strict(raw, "SEAL_INVALID"), number, before), sha(raw)
        out.append((path, *_SEALS[path][1:]))
        before = out[-1][2]
    return out


def _read_only(store: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{store.resolve().as_uri()}?mode=ro", uri=True)


def _store_facts(store: Path) -> tuple[int, int | None, int | None, bool]:
    """(events, time of the last row, time of the last market event, whether the stream was away at the end) of one closed store."""
    with closing(_read_only(store)) as db:
        rows = sum(db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("normalized_occurrences", "gap_events"))
        last = max((r[0] for t in ("raw_occurrences", "normalized_occurrences", "gap_events", "session_events")
                    for r in db.execute(f"SELECT MAX(received_at) FROM {t}") if r[0] is not None), default=None)
        heard = db.execute("SELECT MAX(received_at) FROM normalized_occurrences").fetchone()[0]
        cut = db.execute("SELECT MAX(received_at) FROM gap_events WHERE state='OPEN' AND reason='DISCONNECT'").fetchone()[0]
    return rows, None if last is None else _micro_ns(last), None if heard is None else _micro_ns(heard), heard is None or cut is not None and _micro_ns(cut) >= _micro_ns(heard)


def ends_in(store: Path, markets: list[dict]) -> list[dict]:
    """The proven ends of these markets in one closed store, each from the first raw row that shows it. Two winners are a conflict.
    A market that ended without a clear winner is there without one."""
    named, found = {m["market_id"]: m for m in markets}, {}
    with closing(_read_only(store)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='raw_occurrences'").fetchall():
            return []  # killed before the store had its tables
        for body, digest, at in db.execute("SELECT raw_bytes, raw_sha256, received_at FROM raw_occurrences WHERE source_kind='GAMMA' ORDER BY archive_sequence"):
            _require(sha(body) == digest, "RAW_CHANGED")
            for row in AP.catalogue_rows(body):
                names = named.get(str(row.get("id"))) if type(row) is dict else None
                if names is None or not AP.over(row, names):
                    continue
                winner = AP.resolution(row, names)
                first = found.setdefault(names["market_id"], {"market_id": names["market_id"], "winner_asset_id": winner, "receive_time_ns": _micro_ns(at), "raw_sha256": digest})
                _require(first["winner_asset_id"] == winner, "RESOLUTION_CONFLICT")
    return [found[k] for k in sorted(found)]


# ------------------------------------------------------------------ collect

NOTHING_SOON, GATE_SECONDS, FREE_BYTES, SEGMENT_BYTES = 600, 5, 2 << 30, 2 << 30
PAGE, WATCHED = 100, 5


class PageStop(Exception):
    """A catalogue page that did not come. The code says why."""


class SegmentStore(MarketTruthStore):
    """The merged store with running totals. It counts and sums all its rows several times for each frame, so a long segment would
    fall behind its stream. A segment has one writer and rows are only added, so only the rows after the last look are counted."""

    TOTALS = {"raw_occurrences": ("byte_length", "1"), "normalized_occurrences": ("LENGTH(CAST(canonical_payload_json AS BLOB))", "status='ACCEPTED'")}

    def _look(self, connection: object) -> dict:
        """For each table: newest row, rows, bytes, accepted rows."""
        seen = self.__dict__.setdefault("_totals", {name: (0, 0, 0, 0) for name in self.TOTALS})
        for name, (size, good) in self.TOTALS.items():
            new = connection.execute(f"SELECT MAX(rowid), COUNT(*), SUM({size}), SUM({good}) FROM {name} WHERE rowid>?", (seen[name][0],)).fetchone()
            if new[1]:
                seen[name] = (new[0], *(old + more for old, more in zip(seen[name][1:], new[1:])))
        return seen

    def _row_count(self, connection: object) -> int:
        return sum(one[1] for one in self._look(connection).values())

    def _store_bytes(self, connection: object) -> int:
        return sum(one[2] for one in self._look(connection).values())

    def _counts(self, connection: object) -> tuple[int, int, int, int]:
        raw, rows = self._look(connection).values()
        opened, healed = connection.execute("SELECT COALESCE(SUM(state='OPEN'),0), COALESCE(SUM(state='HEALED'),0) FROM gap_events").fetchone()
        return raw[1], rows[3], rows[1] - rows[3], max(0, opened - healed)


class Collector:
    """Public pages, one stream and typed source needs. It reads no credential, no owner folder and no paper store."""

    ends_open_work = True

    def __init__(self, gate: Gate, world: World) -> None:
        self.gate, self.world, self.folder = gate, world, _folder("collect")
        self.heard: list[tuple[int, str]] = []
        self.reader, self.reading = ThreadPoolExecutor(1), None  # type: ThreadPoolExecutor, Future | None
        path = self.folder / "state.json"
        self.state = _load(path, "COLLECT_STATE_INVALID") if path.exists() else {"after": None, "window": None, "tag": None, "failures": 0, "refused": 0, "watched": 0, "reason": None, "next_ns": 0}
        _require(set(self.state) == {"after", "window", "tag", "failures", "refused", "watched", "reason", "next_ns"}, "COLLECT_STATE_INVALID")
        known = seals()
        if len(known) < len(segments()):  # a crash left the last one open
            self._seal(segments()[-1], "INTERRUPTED", known[-1][2] if known else None)
        for begun in _folder("collect", "needs").glob("*.begun"):
            if not begun.with_suffix(".json").exists():  # nobody knows whether it was asked, so it is not asked again
                _write_new(begun.with_suffix(".json"), canonical({"ordinal": int(begun.stem), "status": "INTERRUPTED", "reason": "OUTCOME_UNKNOWN", "receipt": None}))

    def close(self, _reason: str) -> None:
        self.reader.shutdown(wait=False, cancel_futures=True)

    def _save(self, **change) -> None:
        self.state.update(change)
        RR._atomic_write(self.folder / "state.json", canonical(self.state))

    def _back(self) -> None:
        self._save(reason="CLOCK_WENT_BACK")
        raise CycleStop("CLOCK_WENT_BACK")

    def _seal(self, path: Path, reason: str, before: str | None) -> dict:
        store, chosen, now = path / "store.sqlite3", path / "selection.json", self.world.clock()
        opened = _load(chosen, "SELECTION_INVALID")["opened_ns"] if chosen.exists() else now
        rows, last, lost = 0, None, False
        if store.exists():
            if reason == "INTERRUPTED":
                with MarketTruthStore(store, self._limits(self.gate.first.record)):
                    pass  # the store ends its own open write
            try:
                rows, last, _heard, lost = _store_facts(store)
            except sqlite3.Error:
                pass  # killed before the store had its tables
        if reason == "SEGMENT_TIME" and lost:
            reason = "STREAM_LOST"  # it ran its time, but nobody was speaking at its end
        ended = max(opened, (last or opened) if reason == "INTERRUPTED" else now)
        value = AP.seal(int(path.name), opened, ended, reason, rows, store.stat().st_size if store.exists() else 0, _file_sha256(store) if store.exists() else None,
                        _file_sha256(chosen) if chosen.exists() else None, before)
        if store.exists():
            store.chmod(0o440)
        _write_new(path / "seal.json", canonical(value))
        return value

    def _limits(self, record: dict) -> AcquisitionLimits:
        return AcquisitionLimits(max_store_rows=record["universe"]["rows_per_segment"], max_store_bytes=SEGMENT_BYTES, max_retries=2, gamma_calls_per_10_seconds=20)

    # -------------------------------------------------------------- room

    def _room(self, record: dict, removable: list[int]) -> bool:
        """Pack the oldest finished stores when the bytes or days are reached; nothing is lost. False when that is not enough: then
        collection waits for the owner."""
        enough = lambda: used_bytes() + SEGMENT_BYTES <= record["storage"]["max_bytes"] and shutil.disk_usage(STATE_ROOT).free >= FREE_BYTES + SEGMENT_BYTES  # noqa: E731
        oldest = self.world.clock() - record["storage"]["max_days"] * 86_400 * AP.NS
        for path, sealed, _ in seals():
            if sealed["number"] in removable and (path / "store.sqlite3").exists() and (sealed["ended_ns"] < oldest or not enough()):
                pack(path, sealed)
        return enough()

    # -------------------------------------------------------------- catalogue

    def _transport(self, url: str, headers: object, timeout: object) -> tuple:
        status, given, body = (self.world.transport or DA._default_transport)(url, headers, timeout)
        self.heard.append((status, url))
        return status, given, body

    def _page(self, client: object, store: MarketTruthStore, endpoint: str, params: dict) -> tuple[list, dict]:
        self.heard.clear()
        try:
            result = client.get_page(endpoint, params)
        except DA.NetworkBudgetExhausted:
            raise PageStop("NETWORK_CALL_LIMIT") from None
        except MarketTruthError:
            raise PageStop("PAGE_REFUSED") from None
        said = self.heard[-1][0] if self.heard else None
        self.state["refused"] = self.state["refused"] + 1 if said == 403 else 0
        records, raw, bad = DA.archive_page_attempts(store, endpoint, result, params.get("limit", 1), client._limits)
        if said == 451 or self.state["refused"] >= 2:
            RR._atomic_write(STATE_ROOT / REFUSED_MARK, canonical({"status": said, "at_ns": self.world.clock()}))
            raise PageStop("SOURCE_REFUSED")
        if said == 404 and endpoint == "market-by-id":
            return [], {}  # the source no longer has this market; the others are still read
        if bad is not None:
            raise PageStop("RATE_LIMITED" if said == 429 else "HTTP_REFUSED" if said == 403 else (bad.error_codes or ("PAGE_FAILED",))[0])
        try:
            self.next = AP.next_cursor(raw.raw_bytes) if endpoint == "markets-keyset" else None
        except CycleStop:
            raise PageStop("RESPONSE_INVALID") from None
        return records and AP.catalogue_rows(raw.raw_bytes), {"url": self.heard[-1][1], "page_sha256": raw.raw_sha256, "page_bytes": raw.byte_length, "read_at_ns": _micro_ns(raw.received_at)}

    def _one(self, client: object, store: MarketTruthStore, endpoint: str, params: dict) -> tuple[list, dict]:
        """The rows about one market. A bad answer about it leaves out this market alone; a refusal of the source still ends the scan."""
        try:
            return self._page(client, store, endpoint, params)
        except PageStop as stop:
            if str(stop) != "RESPONSE_INVALID":
                raise
            return [None], {}

    def _scan(self, client: object, store: MarketTruthStore, record: dict, request: dict, number: int, entries: bool) -> tuple[list[dict], dict]:
        """The rows of the held markets, of some that wait for their end, of the wanted ones and of the next catalogue pages."""
        universe, read, pages, stopped, after, window = record["universe"], [], 0, None, self.state["after"], self.state["window"]
        lists = universe["tag_ids"] or [None]  # one list for each tag, or the whole one
        at, after = (lists.index(self.state["tag"]), after) if self.state["tag"] in lists else (0, None)  # a place belongs to its list
        watch = request["watch"]
        turn = [watch[(self.state["watched"] + i) % len(watch)]["market_id"] for i in range(min(WATCHED, len(watch)))]
        self.state["watched"] = (self.state["watched"] + len(turn)) % max(1, len(watch))
        wanted = (request["signals"] + request["waiting"])[:universe["markets_per_segment"]] if entries else []
        held = [m["market_id"] for m in request["held"]]
        try:
            for market in dict.fromkeys(held + turn):  # this address also gives a closed market with its end, but since 2026 no event
                rows, page = self._one(client, store, "market-by-id", {"id": market})
                if market in held:
                    read += [AP.market_facts(row, record, page) for row in rows]
            for market, closed in ((m, c) for m in dict.fromkeys(held + wanted) for c in ((False, True) if m in held else (False,))):  # a held one may have closed
                rows, page = self._one(client, store, "markets-keyset", {"limit": 1, "closed": closed, "id": market, **({"include_tag": True} if AP.is_third(record) else {})})
                read[:0] = [AP.market_facts(row, record, page) for row in rows]  # first, so that a held market that is refused keeps its event too
            while entries and pages < universe["pages_per_scan"]:
                if after is None:  # one list keeps its first and last end
                    window = [f"{_utc_micro(self.world.clock() + universe[k] * 3600 * AP.NS)[:19]}Z" for k in ("min_hours_to_end", "max_hours_to_end")]
                rows, page = self._page(client, store, "markets-keyset", {"limit": PAGE, "active": True, "closed": False, "end_date_min": window[0], "end_date_max": window[1], **({"include_tag": True} if AP.is_third(record) else {}),
                                                                          **({"tag_id": lists[at]} if lists[at] else {}), **({"after_cursor": after} if after else {})})
                read += [AP.market_facts(row, record, page) for row in rows]
                pages, after = pages + 1, self.next if self.next != after else None
                if after is None:
                    at = (at + 1) % len(lists)
                    if at == 0:
                        break
        except PageStop as stop:
            stopped = str(stop)
            if stopped == "RESPONSE_INVALID":  # a place that the source refuses is not asked again
                after, at = None, (at + (after is None)) % len(lists)  # a list that is refused at its beginning lets the next one go first
        self.state.update(after=after, window=window, tag=lists[at])
        if stopped == "SOURCE_REFUSED":
            return [], {"pages": pages, "markets_read": len(read), "reasons": {}, "stopped": stopped}
        chosen, counts = AP.select_markets(read, request, number, universe["markets_per_segment"] if entries else len(held))
        return chosen, {"pages": pages, "markets_read": len(read), "reasons": counts, "stopped": stopped, **({"survey": AP.survey(read)} if AP.is_third(record) else {})}

    # -------------------------------------------------------------- one segment

    def request(self, sha256: str) -> dict:
        path = STATE_ROOT / "requests.json"
        if not path.exists():
            return dict(AP.EMPTY_REQUEST)
        try:
            found = AP.check_request(path.read_bytes())
        except CycleStop as stop:
            self._save(reason=str(stop))
            raise
        return found if found["standing_sha256"] == sha256 else {**found, "needs": []}

    def __call__(self, found: Standing) -> float:
        if (STATE_ROOT / REFUSED_MARK).exists():
            self._save(reason="SOURCE_REFUSED")
            return STOPPED_PAUSE
        left = self.state["next_ns"] - self.world.clock()
        if left > LONGEST_WAIT * AP.NS:
            self._back()
        if left > 0:
            return min(STOPPED_PAUSE, left / AP.NS)
        record, request, entries = found.record, self.request(found.sha256), found.allows == "ACTIVE"
        if not self._room(record, request["removable"]):
            self._save(reason="STORAGE_LIMIT")
            return NOTHING_SOON
        if not entries and not request["held"]:
            self._save(reason="NO_POSITION_TO_END")
            return NOTHING_SOON
        known = seals()
        number, opened, before = len(known) + 1, self.world.clock(), known[-1][2] if known else None
        if known and opened < known[-1][1]["ended_ns"]:
            self._back()
        path = _folder("collect", "segments", f"{number:06d}")
        limits = self._limits(record)
        store = SegmentStore(path / "store.sqlite3", limits)
        store.initialize()
        try:
            client = DA.PublicMarketDataClient(limits, self._transport, lambda: _utc_micro(self.world.clock()))
            client._sleeper = self.world.sleep
            client._rate_limiter = DA.RateLimiter(limits, sleeper=self.world.sleep, monotonic=lambda: self.world.clock() / AP.NS)
            chosen, scan = self._scan(client, store, record, request, number, entries)
            _write_new(path / "selection.json", canonical({
                "schema_id": AP.SELECTION_SCHEMA, "number": number, "opened_ns": opened, "standing_sha256": found.sha256, "ends_at_ns": opened + record["timing"]["segment_seconds"] * AP.NS,
                "scan": scan, "markets": chosen}))
            reason = "NO_MARKET" if not chosen else asyncio.run(self._stream(store, chosen, opened + record["timing"]["segment_seconds"] * AP.NS, limits, client._rate_limiter, found))
        finally:
            store.close()
        reason = self._seal(path, reason, before)["reason"]
        good = reason in ("SEGMENT_TIME", "ROWS_REACHED") and scan["stopped"] is None
        failures = 0 if good else self.state["failures"] + 1
        wait = AP.wait_after(failures) if reason not in ("STOPPED",) else 0
        self._save(failures=failures, reason=scan["stopped"] or reason, next_ns=self.world.clock() + wait * AP.NS)
        return 0

    async def _stream(self, store: MarketTruthStore, chosen: list[dict], end_ns: int, limits: AcquisitionLimits, limiter: object, found: Standing) -> str:
        stop, why, looked = asyncio.Event(), [], [self.world.clock()]

        async def watch() -> None:
            try:
                while not stop.is_set():
                    now = self.world.clock()
                    if now >= end_ns:
                        why.append("SEGMENT_TIME")
                    elif now - looked[0] >= GATE_SECONDS * AP.NS:
                        looked[0] = now
                        try:
                            why.extend([] if self.gate.open() else ["STOPPED"])
                        except CycleStop as ended:
                            why.append(str(ended) if str(ended) in AP.SEAL_REASONS else "RECORD_DOUBTFUL")
                    if why:
                        return
                    self.sources(found)
                    await self.world.nap(1)
            finally:
                stop.set()  # a stream without its watcher would never end

        watcher = asyncio.ensure_future(watch())
        try:
            receipt = await WS._run_market_websocket([t for m in chosen for t in m["token_ids"]], store, stop, limits=limits, connection_factory=self.world.connection,
                                                     now=lambda: _utc_micro(self.world.clock()), rate_limiter=limiter)
        finally:
            stop.set()
            await watcher
        if why:
            return why[0]
        return "ROWS_REACHED" if "STORE_LIMIT_EXCEEDED" in receipt.error_codes else "STREAM_LOST"

    # -------------------------------------------------------------- public sources

    def sources(self, found: Standing) -> None:
        """One typed need at a time through the merged source broker. A need is asked once, whatever becomes of it."""
        if self.reading is not None and not self.reading.done():
            return
        self.reading = None
        try:
            request = self.request(found.sha256)
        except CycleStop:
            return
        folder = _folder("collect", "needs")
        used = {int(p.stem) for p in folder.iterdir()}
        for item in request["needs"]:
            ordinal = item.get("ordinal") if AP.whole(item.get("ordinal"), 1, 1 << 40) else 0
            if ordinal in used:
                continue
            path = folder / f"{ordinal:06d}.json"
            try:
                receipt = AP.check_child(item, found.record, found.sha256, "SOURCE_NEED", used, self.world.clock())
                need = SB.check_need(AP.closed(receipt["body"], {"need"}, "NEED_INVALID")["need"])
                _require({c["source_id"] for c in SB.select(need, {})[:need["max_requests"]]} <= set(found.record["sources"]["cards"]), "SOURCE_NOT_ADMITTED")
            except CycleStop as stop:
                if not path.exists():
                    _write_new(path, canonical({"ordinal": int(path.stem), "status": "REFUSED", "reason": str(stop), "receipt": None}))
                continue
            RR._write_once(path.with_suffix(".begun"), b"")
            self.reading = self.reader.submit(self._ask, need, path, self._pause if AP.is_third(found.record) else None)
            return

    def _pause(self, seconds: float) -> bool:
        """The short pause that one card keeps between two questions is waited out; a longer one is not."""
        if seconds > SHORT_PAUSE:
            return False
        self.world.sleep(seconds)
        return True

    def _ask(self, need: dict, path: Path, pause: Callable | None = None) -> None:
        store = _folder("collect", "sources")
        try:
            receipt = self.world.broker(need, store) if self.world.broker else BR.read(need, store, pause=pause)
            out = {"status": "READ", "reason": None, "receipt": f"{receipt['receipt_id'].rpartition(':')[2]}.json"}
        except Exception as error:  # noqa: BLE001 - a lost read is a counted result with a closed code; it is not repeated
            out = {"status": "FAILED", "reason": str(error) if isinstance(error, CycleStop) else "SOURCE_READ_FAILED", "receipt": None}
        _write_new(path, canonical({"ordinal": int(path.stem), **out}))


# ------------------------------------------------------------------ step

STEP_PAUSE, STATUS_SECONDS, SEAL_LOOKS, SHORT_PAUSE = 5, 60, 60, 10
CYCLE_FILES = ("plan", "candidates", "choices", "opening")


def forward(command: str, **options: object) -> dict:
    """The merged paper runner in this process, without any network."""
    argv = [command, *(str(x) for k, v in options.items() if v is not None for x in ("--" + k.replace("_", "-"), v))]
    args = PF._parser().parse_args(argv)
    with PF.no_network() as attempts:
        try:
            out = getattr(PF, command)(args)
        except (PF.ForwardStop, PF.PaperTradingError, PF.ProofStop) as stop:
            raise CycleStop(f"PAPER_{stop}") from None
    _require(not attempts, "NETWORK_ATTEMPTED")
    return out


def cycle_dir(number: int) -> Path:
    return _folder("cycles") / f"{number:06d}"


def selection_of(path: Path) -> dict:
    found = _load(path / "selection.json", "SELECTION_INVALID")
    _require(found.get("schema_id") == AP.SELECTION_SCHEMA and found["number"] == int(path.name), "SELECTION_INVALID")
    return found


def freeze(book: AP.Book, record: dict, selection: dict, opening: dict, segment: int, frozen_ns: int, allows: str) -> tuple[dict[str, bytes], dict]:
    """(the four files of the next cycle, its row in the journal), worked out from what stands before that row alone."""
    cycle = len(book.cycles) + 1
    decision, early = AP.decision_time(selection["opened_ns"], frozen_ns, record["timing"]["segment_seconds"])
    rows, assets, reasons = AP.cycle_rows(book, record, selection, opening, cycle, decision, early, allows)
    research = sorted(AP.research_only(book, record, sorted({r["market_id"] for r in rows if r["kind"] == AP.ENTRY})))
    files = {"candidates": {"schema": PF.CANDIDATES_SCHEMA_V4 if book.knobs else PF.CANDIDATES_SCHEMA_V3, "candidates": rows}, "choices": book.choices(), "opening": opening}
    raw = {k: canonical(v) + b"\n" for k, v in files.items()}
    plan = AP.cycle_plan(record, selection, segment, cycle, frozen_ns, decision, assets, {"opening_sha256": sha(raw["opening"]), "choices_sha256": sha(raw["choices"])}, book.knobs, research)
    raw["plan"] = canonical(plan) + b"\n"
    topics = {t: s[0] for t, s in book.topics(decision).items()}
    return raw, {"cycle": cycle, "segment": segment, "frozen_ns": frozen_ns, "decision_ns": decision, "allows": allows, "rows": len(rows), "entries": sorted({r["market_id"] for r in rows if r["kind"] == AP.ENTRY}),
                 "reasons": reasons, "idea_map": files["choices"]["idea_map"], "topics": topics, "sha256": {k: sha(raw[k]) for k in CYCLE_FILES}, **({"knobs": dict(book.knobs)} if book.knobs else {}), **({"research": research} if AP.is_third(record) else {})}


def opening_after(cycle: int, policy: bool) -> dict:
    """The portfolio that this cycle leaves to the next one; before the first one an empty portfolio."""
    return PF.closing_state(cycle_dir(cycle) / "run", policy) if cycle else PF.first_opening(policy)


def check_cycle_files(cycle: dict) -> None:
    for name in CYCLE_FILES:
        _require(_file_sha256(cycle_dir(cycle["cycle"]) / f"{name}.json") == cycle["sha256"][name], "CYCLE_FILE_CHANGED")


def run_paths(number: int, store: Path | None) -> dict:
    folder = cycle_dir(number)
    return {"plan": folder / "plan.json", "run_dir": folder / "run", "market_truth_store": store, "ends": folder / "ends.json", "previous_run": cycle_dir(number - 1) / "run" if number > 1 else None}


def source_row(asked: dict, ordinal: int, third: bool = False) -> dict:
    """What the receipt of one need proves; the words of the collector decide nothing. ``third``: also a digest of what its origins say, without any time."""
    store = STATE_ROOT / "collect" / "sources"
    said = AP.closed(_load(STATE_ROOT / "collect" / "needs" / f"{ordinal:06d}.json", "SOURCE_RESULT_INVALID"), {"ordinal", "status", "reason", "receipt"}, "SOURCE_RESULT_INVALID")
    out = {"ordinal": ordinal, "status": said["status"], "reason": said["reason"], "delivered": False, "known_ns": 0, "receipt": said["receipt"]}
    if said["receipt"] is not None:
        try:
            receipt = BR.verify_receipt(store / "receipts" / said["receipt"], store)
            _require(all(receipt["need"][k] == asked[k] for k in ("market_id", "rule_sha256")), "RECEIPT_OF_ANOTHER_NEED")
            out.update(delivered=all(f["state"] in SB.DELIVERED for f in receipt["fields"].values()), known_ns=AP.utc_ns(receipt["known_since"]))
            out["reason"] = None if out["delivered"] else "FIELD_NOT_DELIVERED"
            if third:
                out["says"] = sha(canonical({k: [f["state"], sorted([v["origin"], v["value"]] for v in f["voices"])] for k, f in receipt["fields"].items()}))
        except (CycleStop, OSError) as stop:
            out.update(status="REFUSED", reason=str(stop) if isinstance(stop, CycleStop) else "RECEIPT_MISSING", receipt=None)
    return out


def result_row(book: AP.Book, task: dict) -> dict:
    """Only what the native reader accepts again from the sealed scratch counts; the words of the result file decide nothing."""
    ordinal = task["ordinal"]
    said = AP.closed(_load(STATE_ROOT / "results" / f"{ordinal:06d}.json", "RESULT_INVALID"), {"ordinal", "status", "reason", "scratch"}, "RESULT_INVALID")
    _require(said["ordinal"] == ordinal and said["status"] in AP.RESULTS, "RESULT_INVALID")
    body = Stepper.empty(ordinal, said["status"], said["reason"])
    if said["scratch"] is not None:
        try:
            batch = read_batch(task, STATE_ROOT / said["scratch"], AP.is_fixture(book.record))
            body.update(result_sha256=batch["result_sha256"], receipt_id=batch["receipt_id"], plan_sha256=batch["plan_sha256"], roles=batch["roles"],
                        exchange=AP.exchange(task, batch["plan_sha256"], batch["receipt_id"], batch["roles"]))
            body["status"] = "ACCEPTED" if any(r["status"] == "ACCEPTED" for r in batch["roles"]) else "REFUSED"
        except Exception as error:  # noqa: BLE001 - every native reader has its own kind of stop; none of them leaves a result
            body = Stepper.empty(ordinal, "REFUSED", str(error) if AP.text_of(str(error), r"[A-Z][A-Z0-9_]{2,60}") else "RESULT_NOT_VERIFIED")
    return body


class Stepper:
    """The coordinator. It alone writes the journal; it has no network and starts nothing at a venue."""

    ends_open_work = True

    def __init__(self, gate: Gate, world: World) -> None:
        self.gate, self.world, self.book, self.refused = gate, world, AP.Book(), {}
        self.path = _folder("step") / "journal.jsonl"
        for row in AP.read_journal(self.path.read_bytes() if self.path.exists() else b""):
            self.book.add(row)
        self.told_ns, self.told = 0, None
        self._opening: tuple[tuple[int, bool], dict] | None = None
        self._heard: tuple[int, int | None] = (0, None)
        self._tuned: tuple[int, ...] = ()
        _folder("tasks")
        _folder("results")

    def add(self, kind: str, body: dict, before_ns: int | None = None) -> None:
        now = self.world.clock()
        _require(now >= self.book.at_ns, "CLOCK_WENT_BACK")
        _require(before_ns is None or now < before_ns, "FREEZE_TOOK_TOO_LONG")
        row = AP.journal_row(self.book.seq + 1, self.book.head, kind, now, body)
        line, size = canonical(row) + b"\n", self.path.stat().st_size if self.path.exists() else 0
        try:
            RR._append_durable(self.path, line)
        except OSError:  # a full disk may have taken a part of the line
            os.truncate(self.path, size)
            raise
        self.book.add(json.loads(line))

    def part(self, name: str, work: Callable[[], None]) -> None:
        """One part after the other. A stop or a full disk in one is told and leaves the others alone."""
        try:
            work()
            self.refused.pop(name, None)
        except CycleStop as stop:
            self.refused[name] = str(stop)
        except OSError:
            self.refused[name] = "WRITE_OR_READ_FAILED"

    def __call__(self, found: Standing) -> float:
        self.part("record", lambda: self.use_record(found))
        if self.book.record_sha256 == found.sha256:
            for name, work in (("sources", self.take_sources), ("roles", self.take_results), ("segments", self.take_segments), ("paper", lambda: self.freeze_next(found)),
                               ("learning", self.learn), ("coordinator", lambda: self.coordinate(found))):
                self.part(name, work)
        self.part("status", lambda: self.tell(found))
        return STEP_PAUSE

    def close(self, reason: str) -> None:
        """At an end the frozen cycle of the last segment is worked out up to its seal, and the page is told. The collector
        seals it a moment later, so this waits for it, but not for ever: a new start of both services does what is left."""
        for _ in range(SEAL_LOOKS):
            if self.book.record_sha256 != self.gate.first.sha256 or not any(c["finished"] is None and not (_folder("collect", "segments") / f"{c['segment']:06d}" / "seal.json").exists()
                                                                            for c in self.book.cycles.values()):
                break
            self.part("status", lambda: self.tell(None, reason))
            self.world.sleep(STEP_PAUSE)
        self.idle(reason)

    def idle(self, reason: str) -> None:
        if reason in ("STOPPED", "NOT_YET_VALID"):  # it is the record that waits, so the page names this one and no earlier one
            self.part("record", lambda: self.use_record(self.gate.first))
        if self.book.record_sha256 == self.gate.first.sha256:
            self.part("segments", self.take_segments)
        self.part("status", lambda: self.tell(None, reason))

    # -------------------------------------------------------------- what others left

    def use_record(self, found: Standing) -> None:
        if self.book.record_sha256 == found.sha256:
            return
        raw = (RECORD_DIR / RECORD_NAME).read_bytes()
        _require(sha(raw) == found.sha256, "RECORD_CHANGED")
        if self.book.record is not None:
            _require(AP.is_fixture(self.book.record) == AP.is_fixture(found.record), "FIXTURE_AND_REAL_MIXED")
            _require(not self.book.cycles or Decimal(self.book.record["paper"]["risk_limits"]["initial_cash"]) == Decimal(found.record["paper"]["risk_limits"]["initial_cash"]), "INITIAL_CASH_CHANGED")
            _require(self.book.knobs is None or AP.has_policy(found.record), "POLICY_TAKEN_AWAY")  # what the bootstrap has used would be forgotten
            _require(not AP.is_third(self.book.record) or AP.is_third(found.record), "RECORD_OLDER_THAN_THE_LAST")  # an earlier form has no place for what may be held now
        self.add("RECORD", {"text": raw.decode("utf-8"), "sha256": found.sha256})

    def take_sources(self) -> None:
        for ordinal in sorted(set(self.book.needs) - set(self.book.sources)):
            path = STATE_ROOT / "collect" / "needs" / f"{ordinal:06d}.json"
            if not path.exists():
                if self.world.clock() > self.book.needs[ordinal]["at_ns"] + 2 * AP.CHILD_LIFE:  # its receipt has ended, so nobody asks it any more
                    self.add("SOURCE", {"ordinal": ordinal, "status": "FAILED", "reason": "NOBODY_ASKED_IN_TIME", "delivered": False, "known_ns": 0, "receipt": None})
                continue
            self.add("SOURCE", source_row(self.book.needs[ordinal], ordinal, AP.is_third(self.book.record)))

    def take_results(self) -> None:
        for ordinal, task in sorted(self.book.tasks.items()):
            if ordinal in self.book.results:
                continue
            path = STATE_ROOT / "results" / f"{ordinal:06d}.json"
            if path.exists():
                self.add("RESULT", result_row(self.book, task))
            elif (reason := self._gone(task)) is not None and self._drop(ordinal):
                self.add("RESULT", self.empty(ordinal, "DROPPED", reason))
        for ordinal, result in sorted(self.book.results.items()):  # also those of a result whose joins a crash left out
            for join in AP.new_joins(self.book, self.book.tasks[ordinal], result["roles"]):
                self.add("JOINED", join)

    @staticmethod
    def empty(ordinal: int, status: str, reason: str) -> dict:
        return {"ordinal": ordinal, "status": status, "reason": reason, "result_sha256": None, "receipt_id": None, "plan_sha256": None, "roles": [], "exchange": None}

    def _gone(self, task: dict) -> str | None:
        """Why a task that nobody has begun is not wanted any more."""
        market = self.book.markets[task["market_id"]]
        if self.world.clock() >= task["not_after_ns"]:
            return "TASK_EXPIRED"
        if market["condition_id"] in self.book.ended:
            return "MARKET_ENDED"
        return None if market["rule_sha256"] == task["rule_sha256"] else "RULE_CHANGED"

    def _drop(self, ordinal: int) -> bool:
        """The first one to write this name has the task: this service to drop it, or the models service to begin it."""
        try:
            RR._write_once(STATE_ROOT / "tasks" / f"{ordinal:06d}" / "taken", b"DROPPED")
        except FileExistsError:
            return (STATE_ROOT / "tasks" / f"{ordinal:06d}" / "taken").read_bytes() in (b"DROPPED", b"")
        return True

    # -------------------------------------------------------------- segments and cycles

    def take_segments(self) -> None:
        done = {c["segment"] for c in self.book.cycles.values() if c["finished"]} | set(self.book.passed)
        for path, sealed, digest in seals():
            number = sealed["number"]
            if number in done:
                continue
            if sealed["selection_sha256"] is not None:
                _require(_file_sha256(path / "selection.json") == sealed["selection_sha256"], "SELECTION_CHANGED")
                self.see(path)
            cycle = next((c for c in self.book.cycles.values() if c["segment"] == number), None)
            ends = []
            if sealed["store_sha256"] is not None:
                stand_again(path, sealed)
                _require((path / "store.sqlite3").exists() and _file_sha256(path / "store.sqlite3") == sealed["store_sha256"], "SEGMENT_CHANGED")
                ends = ends_in(path / "store.sqlite3", list(self.book.markets.values()))
            closed_run = None if cycle is None else self.finish(path, sealed, cycle, [e for e in ends if e["winner_asset_id"] is not None])
            for end in ends:
                condition = self.book.markets[end["market_id"]]["condition_id"]
                if condition not in self.book.ended:
                    self.add("ENDED", {**{k: end[k] for k in ("winner_asset_id", "receive_time_ns", "raw_sha256")}, "market_id": end["market_id"], "condition_id": condition})
            if cycle is None:
                self.add("PASSED", {"segment": number, "seal_sha256": digest, "reason": "NO_MARKET" if sealed["reason"] == "NO_MARKET" else "SEALED_BEFORE_A_FREEZE"})
            else:
                self.add("FINISHED", {"cycle": cycle["cycle"], "segment": number, "seal_sha256": digest, **closed_run})

    def see(self, path: Path) -> dict:
        """The names and rules of the markets of one selection go into the journal once."""
        selection, number = selection_of(path), int(path.name)
        if number not in self.book.selected:
            keys = ("market_id", "condition_id", "token_ids", "question", "topic", "event_id", "end_ns", "rule_sha256")
            new = [{k: m["facts"][k] for k in keys} for m in selection["markets"] if m["facts"] is not None]
            self.add("SELECTED", {"segment": number, "selection_sha256": _file_sha256(path / "selection.json"), "opened_ns": selection["opened_ns"], "ends_at_ns": selection["ends_at_ns"],
                                  "chosen": len(selection["markets"]), "scan": selection["scan"], "markets": [m for m in new if self.book.markets.get(m["market_id"]) != m]})
        return selection

    def heard(self, sealed: dict) -> int | None:
        """The time of the last market event in this sealed store. None when it holds none."""
        if self._heard[0] != sealed["number"]:
            try:
                at = _store_facts(_folder("collect", "segments", f"{sealed['number']:06d}") / "store.sqlite3")[2]
            except (sqlite3.Error, OSError):
                at = None
            self._heard = (sealed["number"], at)
        return self._heard[1]

    def finish(self, path: Path, sealed: dict, cycle: dict, ends: list[dict]) -> dict:
        """Run one frozen cycle over its sealed segment and read it again from the start. After a crash the runner goes on by itself."""
        folder = cycle_dir(cycle["cycle"])
        check_cycle_files(cycle)
        raw = canonical({"schema": PF.ENDS_SCHEMA, "ends": [{**e, "market_id": self.book.markets[e["market_id"]]["condition_id"]} for e in ends]}) + b"\n"
        if not (folder / "ends.json").exists():
            _write_new(folder / "ends.json", raw)
        _require((folder / "ends.json").read_bytes() == raw, "CYCLE_FILE_CHANGED")
        run = folder / "run"
        if run.exists() and not ((run / PF.LEDGER).exists() and (run / PF.LEDGER).stat().st_size):
            run.rename(run.with_name(f"run.unused-{self.world.clock()}"))  # killed before its first row, so nothing was decided in it
        shared = run_paths(cycle["cycle"], path / "store.sqlite3")
        report = forward("run", candidates=folder / "candidates.json", opening=folder / "opening.json", choices=folder / "choices.json", max_decisions=100, max_market_events=PF.MAX_NEW_EVENTS,
                         finish_time_ns=max(sealed["ended_ns"], sealed["opened_ns"] + 1), **shared)
        again = forward("verify", **shared)
        _require(canonical(again["report"]) == canonical(report), "CYCLE_NOT_REPRODUCED")
        RR._atomic_write(folder / "report.json", canonical(report) + b"\n")  # one from before a crash names an earlier end of the same run
        facts = PF.cycle_facts(folder / "run")
        return {**facts, "report_sha256": sha(canonical(report))}

    def opening(self) -> dict:
        """The closing state of the last finished cycle, or an empty first one."""
        key = max((n for n, c in self.book.cycles.items() if c["finished"]), default=0), self.book.knobs is not None
        if self._opening is None or self._opening[0] != key:
            self._opening = (key, opening_after(*key))
        return self._opening[1]

    def freeze_next(self, found: Standing) -> None:
        paths = segments()
        if not paths or (paths[-1] / "seal.json").exists() or not (paths[-1] / "selection.json").exists():
            return
        number = int(paths[-1].name)
        ready = {c["segment"] for c in self.book.cycles.values() if c["finished"]} | set(self.book.passed)
        if number in {c["segment"] for c in self.book.cycles.values()} or not set(range(1, number)) <= ready:
            return
        selection = self.see(paths[-1])
        if not selection["markets"]:
            return  # it is sealed at once and passed
        if self.world.clock() <= self.book.at_ns:
            return  # a freeze at the very moment of the last row would read what is not older than itself
        raw, body = freeze(self.book, found.record, selection, self.opening(), number, self.world.clock(), found.allows)
        folder = cycle_dir(body["cycle"])
        if folder.exists():  # written before a crash and never named in the journal: it is kept aside and decides nothing
            folder.rename(folder.with_name(f"{folder.name}.unused-{self.world.clock()}"))
        tmp = folder.with_name(f".{folder.name}.{self.world.clock()}")
        tmp.mkdir()
        for name in CYCLE_FILES:
            RR._write_once(tmp / f"{name}.json", raw[name])
        tmp.rename(folder)
        RR._fsync_dir(folder.parent)
        self.add("FROZEN", body, before_ns=body["decision_ns"])  # too late: the next look keeps these files aside and freezes anew

    def learn(self) -> None:
        while (entry := RA.due(self.book.view(), _day_time(max(self.world.clock(), self.book.at_ns)))) is not None:
            self.add("ADAPTED", entry)
        looked = tuple(map(len, (self.book.cycles, self.book.closed, self.book.ended)))
        while self._tuned != looked and (step := AP.tuning(self.book, max(self.world.clock(), self.book.at_ns))) is not None:
            self.add("TUNED", step)
        self._tuned = looked  # nothing new can be said before the next cycle or end

    # -------------------------------------------------------------- what is asked of others

    def names(self, condition_id: str) -> dict:
        return {k: self.book.market(condition_id)[k] for k in ("market_id", "condition_id", "token_ids")}

    def model_wait(self, record: dict) -> str | None:
        """Why no role is asked now, as the models service itself has told it."""
        if record["provider"]["route"] == AP.ROUTE_OFF:
            return "PROVIDER_OFF"
        path = STATE_ROOT / "models" / "state.json"
        said = _load(path, "MODELS_STATE_INVALID") if path.exists() else {}
        now, seen = self.world.clock(), said.get("at_ns")
        if AP.whole(said.get("until_ns"), 0, 1 << 63) and said["until_ns"] > now:
            return said.get("reason")
        late = AP.is_third(record) and AP.whole(seen, 1, 1 << 63) and now > seen + (TELL_LATE if said.get("running_task") is None else CAMPAIGN_LATE)
        return "MODELS_SERVICE_SILENT" if late else None  # a task that nobody takes would only expire

    def models_left(self, record: dict) -> int | None:
        """How many more batches the provider's own rules take today, as the models service has told it."""
        path = STATE_ROOT / "models" / "state.json"
        usage = _load(path, "MODELS_STATE_INVALID").get("usage") if AP.is_third(record) and record["provider"]["route"] != AP.ROUTE_OFF and path.exists() else None
        return None if usage is None else max(0, usage["campaigns_per_day"] - usage["campaigns_today"])

    def coordinate(self, found: Standing) -> None:
        book, record, now, paths = self.book, found.record, self.world.clock(), segments()
        selection = selection_of(paths[-1]) if paths and (paths[-1] / "selection.json").exists() else None
        if selection is not None:
            self.see(paths[-1])
        held = [e["market_id"] for e in self.opening()["entries"]]
        coming = [m for c in book.cycles.values() if not c["finished"] for m in c["entries"] if m not in c.get("research", ())]  # each of them may be bought before the next segment begins
        if found.allows == "ACTIVE":
            wanted = AP.work(book, record, selection, now, held, self.model_wait(record), self.models_left(record))
            for market in wanted["needs"]:
                self.need(found, market, now)
            for batch in wanted["batches"]:
                if not self.task(found, batch, selection):
                    wanted["skipped"][batch["contract"]] = "NEEDS_FACTS_FOR_BOTH_ROLES"
        else:
            wanted = {"waiting": [], "skipped": dict.fromkeys(AP.PAIRS, "ENTRIES_CLOSED")}
        self.skipped = wanted["skipped"]
        topics, asking, signals = book.topics(now), book.asks_about(now), []
        for condition in dict.fromkeys(s["condition_id"] for s in book.signals):
            signal = book.signal(condition)
            if signal["reason"] is None and now < signal["valid_until_ns"] and condition not in held and condition not in book.ended and signal["market_id"] not in asking \
                    and topics.get(book.markets[signal["market_id"]]["topic"], (AP.ACTIVE,))[0] != AP.QUARANTINED:
                signals.append(signal["market_id"])
        busy = {c["segment"]: c for c in book.cycles.values() if c["finished"]}
        open_needs = [n["receipt"] for o, n in sorted(book.needs.items()) if o not in book.sources and n["receipt"]["not_after_ns"] > now]
        value = {"schema_id": AP.REQUEST_SCHEMA, "standing_sha256": found.sha256, "held": [self.names(c) for c in list(dict.fromkeys(held + coming))[:AP.PP.MAX_IN_PLAY]],
                 "signals": signals[:AP.MAX_WANTED], "waiting": wanted["waiting"][:AP.MAX_WANTED],
                 "watch": [self.names(c) for c in dict.fromkeys(s["condition_id"] for s in book.signals) if c not in book.ended and c not in held][-AP.MAX_WANTED:], "needs": open_needs,
                 "removable": sorted([*book.passed, *busy])}
        raw = canonical(value)
        AP.check_request(raw)
        path = STATE_ROOT / "requests.json"
        if not path.exists() or path.read_bytes() != raw:
            RR._atomic_write(path, raw)

    def need(self, found: Standing, market_id: str, now: int) -> None:
        market, ordinal = self.book.markets[market_id], len(self.book.needs) + 1
        topic = next(t for t in found.record["sources"]["topics"] if t["topic_id"] == market["topic"])
        need = AP.topic_need(topic, f"need-{ordinal:06d}", AP._line(market["question"]), market_id, market["rule_sha256"], _day_time(now))
        self.add("NEED", {"ordinal": ordinal, "market_id": market_id, "rule_sha256": market["rule_sha256"], "receipt": AP.child(found.record, found.sha256, "SOURCE_NEED", ordinal, {"need": need}, now)})

    def task(self, found: Standing, batch: dict, selection: dict | None) -> bool:
        """One native case in a folder of its own: exact rule, admitted sources, facts of earlier roles and the questions that go along.
        A new segment has no selection while its markets are still being chosen; then no case is made."""
        book, record, now, ordinal = self.book, found.record, self.world.clock(), len(self.book.tasks) + 1
        facts = {m["market_id"]: m["facts"] for m in (selection or {"markets": []})["markets"] if m["facts"] is not None}
        market = batch["market_id"]
        if market not in facts:
            return False
        store = STATE_ROOT / "collect" / "sources"
        receipts = {m: BR.verify_receipt(store / "receipts" / s["receipt"], store) for m in batch["markets"] if (s := AP.fresh_source(book, record, m, now)) is not None}
        items, carried = AP.supplied(book, batch, {m: f["rule"] for m, f in facts.items() if f["rule"]}, {m: r["facts"] for m, r in receipts.items()}, now)
        if not all(items.values()):
            return False
        folder = STATE_ROOT / "tasks" / f"{ordinal:06d}"
        if folder.exists():  # begun before a crash or a full disk and never named in the journal, so nobody was asked
            shutil.rmtree(folder)
        folder.mkdir()
        try:
            case_sha256, refused = build_case(folder, batch["contract"], facts[market], items, receipts[market], store, record, now), None
        except CycleStop as stop:  # a case that the native parts refuse is an ended task: nobody is asked, and the others go on
            case_sha256, refused = "0" * 64, str(stop)
        source = AP.utc_ns(receipts[market]["known_since"])
        more = {} if book.knobs is None else {"origins": agreeing_origins(receipts[market]["fields"]), "reviews": batch.get("reviews")}
        body = {"ordinal": ordinal, "contract": batch["contract"], "market_id": market, "markets": batch["markets"], "condition_id": facts[market]["condition_id"], "rule_sha256": facts[market]["rule_sha256"],
                "why": batch["why"], "facts": list({i["id"]: i for role in items.values() for i in role}.values()), "facts_of": {r: [i["id"] for i in v] for r, v in items.items()}, "carried": carried,
                "source_ns": source, "receipts": [receipts[market]["receipt_id"]], "case_sha256": case_sha256, **more}
        receipt = AP.child(record, found.sha256, "MODEL_TASK", ordinal, {k: body[k] for k in ("ordinal", "contract", "market_id", "case_sha256", "why")}, now)
        RR._write_once(folder / "task.json", canonical(receipt))
        self.add("TASK", {**body, "not_after_ns": receipt["not_after_ns"]})
        if refused is not None:
            self.add("RESULT", self.empty(ordinal, "REFUSED", refused))
            return True
        RR._write_once(folder / "ready", b"")  # only a task that stands in the journal may begin
        return True

    # -------------------------------------------------------------- the view

    def tell(self, found: Standing | None, ended: str | None = None) -> None:
        value = status_of(self, found, ended)
        same = {"store": {**value["store"], "used_bytes": None, "free_bytes": None}, "parts": {**value["parts"], "step": {**value["parts"]["step"], "next_ns": None}}}  # these change with every look
        shown = canonical({**value, "at": None, **same})
        now = self.world.clock()
        if shown == self.told and 0 <= now - self.told_ns < STATUS_SECONDS * AP.NS // 2:
            return
        RR._atomic_write(STATE_ROOT / "status.json", canonical(value))
        self.told, self.told_ns = shown, now


def _day_time(ns: int) -> str:
    return datetime.fromtimestamp(ns // AP.NS, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SHORTER = (700, 500, 350)  # readable characters of a source text beside a long rule; under 200 it would not be admitted


def _piece(SB, source: str, raw: bytes, most: int | None) -> bytes | None:
    """What of one source goes into a case. ``most`` is None under an older record, whose cases keep their bytes."""
    card = SB.card(source)
    if most is None:
        return SB.part(card, raw)
    return SB.part(card, raw, SB.MAX_PART if most == SB.FEED_PART else most) or SB.feed_part(card, raw, most)


def build_case(folder: Path, contract: str, facts: dict, items: dict, receipt: dict, store: Path, record: dict, now_ns: int) -> str:
    """The merged grounding and the native case of one batch in ``folder``. A source is admitted by its card, which the owner named."""
    from src.data_layer.analytical_research import economic_review as ER
    from src.data_layer.analytical_research import prospective_study as PS
    from tools.alpha import run_hermes_provider_specialists as OP
    from tools.alpha import run_v2_forecast_bridge as VB
    whole, _, rest = _utc_micro(now_ns)[:-1].partition(".")
    market, now = f"market:polymarket:{facts['market_id']}", f"{whole}.{rest}".rstrip("0").rstrip(".") + "Z" if rest.strip("0") else f"{whole}Z"  # the native form of a time has no zeros at its end
    told = {"event": {"market": {k: facts[k] for k in ("market_id", "condition_id", "token_ids")}, "labels": ["Yes", "No"], "cutoff": _day_time(facts["end_ns"] or now_ns), "rule_text_sha256": facts["rule_sha256"],
                      "question_sha256": sha(facts["question"].encode("utf-8"))},
            "question": facts["question"], "rule": facts["rule"], "received_at": _utc_micro(facts["read_at_ns"]), "page_sha256": facts["page_sha256"], "page_bytes": facts["page_bytes"], "url": facts["url"],
            "category": facts["category"].casefold(), "as_of": now, "market_id": market, "event_id": f"event:polymarket:{facts['event_id']}"}
    entries, rights, pieces = [], [record["sources"]["market"]["rights_statement"]], {}
    reads = list({r["raw_sha256"]: r for r in receipt["reads"] if r["raw_sha256"] is not None and r["outcome"] in ("OK", "NOT_MODIFIED")}.values())
    if AP.has_policy(record):  # a whole page is longer than a case may be: its one piece around the table goes in, and a page of links only while nothing else stands there
        room = OP.room_for_sources(contract, facts["question"], items) if AP.is_third(record) else None
        for most in (SB.FEED_PART, *SHORTER) if room is not None else (None,):
            pieces = {r["source_id"]: p for r in reads if (p := _piece(SB, r["source_id"], (store / "raw" / f"{r['raw_sha256']}.bin").read_bytes(), most)) is not None}
            if room is None or sum(OP._wire(SB._visible_text(p) or "") for p in pieces.values()) <= room:
                break  # else the texts get shorter; what is too long after the last step is refused by the plan, before any claim
        reads = [r for r in reads if r["source_id"] in pieces or SB.card(r["source_id"])["method"] != "HTML"] or reads
    for read in reads:
        basis = f"{read['source_id']}: {SB.card(read['source_id'])['rights']}"
        rights.append(basis)
        entries.append({"source_label": read["source_id"], "market_id": market, "file": str(store / "raw" / f"{read['raw_sha256']}.bin"), "url": read["url"], "http_status": 200, "media_type": read["media_type"] or "text/plain",
                        "source_publish_time": None, "public_available_time": None, "local_first_seen_time": read["first_seen_at"], "ingestion_time": read["received_at"], "revision_time": None,
                        "capture_mode": "PROSPECTIVE_LOCAL_CAPTURE", "declared_sha256": read["raw_sha256"]})
        if read["source_id"] in pieces:
            piece = folder / f"part-{read['source_id']}.html"
            RR._write_once(piece, pieces[read["source_id"]])
            entries[-1].update(file=str(piece), declared_sha256=_file_sha256(piece))
    try:
        VB._registry(folder / "alpha.sqlite3", [told])
        VB._case({"plan": {"evidence_origin": PS.FIXTURE if AP.is_fixture(record) else PS.CAPTURED}}, told, entries, " ".join(rights)[:1000], folder, folder / "alpha.sqlite3", last=False)
        case = {**json.loads((folder / "case.json").read_bytes()), "schema_id": OP.MISSION_CASE_SCHEMA, "mission_sha256": ER.MISSION_SHA256, "contract": contract, "supplied": items}
        if AP.has_policy(record) and OP.guided(contract):
            case.update(schema_id=OP.LONG_CASE_SCHEMA if AP.is_third(record) else OP.GUIDED_CASE_SCHEMA, citing=sorted(set(case["question"]["source_allowlist"])))
        raw = canonical(case)
        OP.parse_real_case(raw)
    except CycleStop:
        raise
    except Exception as error:  # noqa: BLE001 - each native part has its own kind of stop; its closed code is kept
        raise CycleStop(str(error) if AP.text_of(str(error), r"[A-Z][A-Z0-9_]{2,60}") else "CASE_NOT_BUILT") from None
    RR._write_once(folder / "role_case.json", raw)
    return sha(raw)


def read_batch(task: dict, scratch: Path, fixture: bool) -> dict:
    """What the native verifier accepts from one sealed run of exactly this case."""
    from tools.alpha import run_hermes_provider_specialists as OP
    folder = STATE_ROOT / "tasks" / f"{task['ordinal']:06d}"
    _require(scratch.resolve().is_relative_to(STATE_ROOT.resolve()) and _file_sha256(scratch / "inputs" / "case.json") == task["case_sha256"], "RESULT_OF_ANOTHER_TASK")
    found = OP.read_batch(scratch, folder / "alpha.sqlite3", task["contract"], "CONTROLLED_FIXTURE" if fixture else "RECORDED_CAPTURE")
    return {"receipt_id": found["receipt_id"], "plan_sha256": _file_sha256(scratch / "wire" / "plan.json"), "result_sha256": _file_sha256(scratch / "receipt.json"),
            "roles": [{k: r.get(k) for k in ("role", "status", "reason", "output", *(["detail"] if "detail" in r else []))} for r in found["roles"]]}


# ------------------------------------------------------------------ models

CHAT_PAUSE, MODEL_PAUSE, LOOK_AGAIN_NS, WINDOW_NS = 0.2, 2, 600 * AP.NS, 890 * AP.NS
NOW_ONLY = ("ANOTHER_CLAIM_OPEN", "QUOTA_BUSY")  # these pass by themselves, so nobody has to be told
FOR_EVER = 1 << 62


class Models:
    """The one service that can reach the custody folder: one process, one model call at a time, each under a claim of its own.

    ``world.custody`` names the private paths: pin_root, selection, work_root and chat_directory. A fixture world adds the
    in-memory provider: mock (for the pairs) and chat_mock."""

    def __init__(self, gate: Gate, world: World) -> None:
        from src import operator_cockpit_chat as chat
        from src.research_runtime.hermes_controlled_runtime import oauth_plan_stage_b as custody
        self.gate, self.world, self.chat, self.custody, self.paths = gate, world, chat, custody, world.custody
        self.mode = custody.SPECIALIST_SYNTHETIC if world.fixture else custody.SPECIALIST_REAL
        self.hand = chat.HandOver(Path(self.paths["chat_directory"])) if self.paths.get("chat_directory") else None
        self.offer = sha(canonical({"record": gate.first.sha256, "opened_ns": world.clock()}))  # the name under which this process takes questions
        self.window = self.told = self.offered = self.root = None
        # Custody and ledger run on the clock of the computer. Only a fixture world with a clock of its own has two of them.
        self.clock = self.paths["clock"] if world.fixture and "clock" in self.paths else world.clock
        self.reason, self.until_ns, self.ordinal = None, 0, 0
        _folder("models", "scratch")
        _folder("results")
        self.recover()

    # -------------------------------------------------------------- what may run

    def recover(self) -> None:
        """What a dead process left open: its tasks end as interrupted, its claims as unknown, and nothing is asked again by itself."""
        for folder in self.tasks("BEGUN"):
            self.result(int(folder.name), "FAILED", "INTERRUPTED")
        record = self.gate.first.record
        if record["provider"]["route"] == AP.ROUTE_OFF:
            return
        try:
            if self.selection(record)[2]:
                self.policy().end_lost_claims(record["provider"]["quota_root"], self.clock())
        except (self.custody.SpecialistRefused, self.policy().PolicyStop, CycleStop, OSError):
            pass  # the next admission names it
        for left in Path(self.root).glob("standing-*.json") if self.root else ():
            left.unlink()  # derived documents of a dead process: their claims have just ended

    @staticmethod
    def policy():
        from src.research_runtime.hermes_controlled_runtime import reasoning_policy as RP
        return RP

    def selection(self, record: dict) -> tuple[dict, str, bool]:
        """The private selection of the owner, only when the record names exactly it."""
        found = self.custody.standing_selection(self.paths["selection"], self.paths["pin_root"])
        _require(found[1] == record["provider"]["selection_sha256"], "SELECTION_NOT_OF_THE_RECORD")
        self.root = found[0]["approved_storage_root"]
        return found

    def refusal(self, found: Standing, need: dict) -> str | None:
        """Why such a claim would not be admitted now."""
        try:
            free = self.selection(found.record)[2]
            said = self.policy().claim_view(found.record["provider"]["quota_root"], need, AP.model_bounds(found.record, found.sha256), free, self.clock())
        except (self.custody.SpecialistRefused, self.policy().PolicyStop, CycleStop) as stop:
            return str(stop)
        if said == "ADMISSIBLE_NOW":  # a folder with a private name in its path would fail every task, so none is begun
            DS = self.custody.DS
            said = DS.work_root_refusal(self.paths["work_root"], DS.private_canaries())
        return said

    def rows(self, record: dict) -> list[dict]:
        try:
            return self.policy().parse_ledger((Path(record["provider"]["quota_root"]) / "ledger.jsonl").read_bytes())
        except (OSError, self.policy().PolicyStop):
            return []

    def until(self, found: Standing, reason: str) -> int:
        """How long a reason lasts: the end of the own pause, for ever until a new record, or till the next look."""
        now = self.clock()
        paused = self.policy().pause(self.rows(found.record), AP.utc_ns(found.record["issued"]), now)
        if paused and paused[0] == reason:
            return FOR_EVER if paused[1] is None else self.world.clock() + paused[1] - now
        return self.world.clock() + LOOK_AGAIN_NS

    def next_ordinal(self, record_sha256: str, record: dict) -> int:
        used = [r["claim_ordinal"] for r in self.rows(record) if r["kind"] == "CLAIMED" and r["standing_sha256"] == record_sha256]
        self.ordinal = max([self.ordinal, *used]) + 1
        return self.ordinal

    def documents(self, found: Standing, lane: str, **more: object) -> dict[str, Path]:
        """The derived files of one claim in the private folder, each written once. Their readers check the record again."""
        record, now = found.record, self.clock()
        selection = self.selection(record)[0]
        until = min(now + WINDOW_NS, AP.utc_ns(record["valid_until"]))
        ordinal = self.next_ordinal(found.sha256, record)
        made = self.custody.standing_documents(lane, standing={"path": str(RECORD_DIR / RECORD_NAME), "sha256": found.sha256, "ordinal": ordinal}, selection=selection,
                                               pin_root=self.paths["pin_root"], now_ns=now, until_ns=until, **more)
        out = {}
        for name, raw in made.items():
            out[name] = Path(selection["approved_storage_root"]) / f"standing-{ordinal:06d}-{secrets.token_hex(4)}-{name}.json"
            with os.fdopen(os.open(out[name], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
        return out

    # -------------------------------------------------------------- one turn of the service

    def __call__(self, found: Standing) -> float:
        record = found.record
        if record["provider"]["route"] == AP.ROUTE_OFF:
            return self.wait_all("PROVIDER_DISABLED", FOR_EVER, found)
        need = {"lane": "SPECIALIST", "contract": AP.P2, "profile_id": None, "turns": None}
        if self.talk(found):
            self.tell(found)
            return CHAT_PAUSE
        refused = "ENTRIES_CLOSED" if found.allows != "ACTIVE" else self.refusal(found, need)
        if refused is not None and refused not in NOW_ONLY:
            return self.wait_all(refused, self.until(found, refused), found)
        self.reason, self.until_ns = (None, 0) if refused is None or not AP.is_third(record) else (refused, self.world.clock() + SHORT_PAUSE * AP.NS)  # no new task is made in that moment
        folder = None if refused else self.next_task(record)
        if folder is not None:
            self.publish(found, busy="CAMPAIGN")
            self.tell(found, running=folder.name)
            self.campaign(found, folder)
            self.publish(found)
        self.tell(found)
        return MODEL_PAUSE if folder is None else 0

    def wait_all(self, reason: str, until_ns: int, found: Standing) -> float:
        """Nothing may be asked now: the open tasks go back unasked and the step service learns why and how long."""
        self.reason, self.until_ns = reason, until_ns
        for folder in self.tasks("READY"):
            if self.take(folder, b"DROPPED"):
                self.result(int(folder.name), "DROPPED", reason)
        self.tell(found)
        return MODEL_PAUSE

    def idle(self, reason: str) -> None:
        self.end_window(reason)
        self.withdraw(reason)
        self.reason, self.until_ns = reason, self.world.clock() + LOOK_AGAIN_NS
        self.tell(None)

    def close(self, reason: str) -> None:
        self.end_window(reason)
        self.withdraw(reason)
        if self.hand is not None:
            self.hand.directory.release()
        self.reason, self.until_ns = reason, FOR_EVER
        self.tell(None)

    def tell(self, found: Standing | None, running: str | None = None) -> None:
        """The own state file. What the account used elsewhere and what it has left is not known here."""
        value = {"reason": self.reason, "until_ns": self.until_ns, "running_task": running, "usage": None, "chat": None if self.offered is None else self.offered["waits"] or self.offered["busy"] or "READY"}
        if found is not None and found.record["provider"]["route"] != AP.ROUTE_OFF:
            rows, now, provider = self.rows(found.record), self.clock(), found.record["provider"]
            day = [r for r in rows if r["kind"] == "CLAIMED" and now - r["at_ns"] < 86_400 * AP.NS]
            value["usage"] = {"charged_bp": self.policy().rolling(rows, now), "allowance_bp": provider["allowance_bp"], "campaigns_today": sum(r["lane"] == "SPECIALIST" for r in day),
                              "campaigns_per_day": provider["campaigns_per_day"], "turns_today": sum(r["turns"] or 0 for r in day), "turns_per_day": provider["turns_per_day"], "account_remaining": "UNKNOWN"}
        if value != self.told or self.world.clock() - self.told_ns >= STATUS_SECONDS * AP.NS // 2:
            self.told, self.told_ns = value, self.world.clock()
            RR._atomic_write(STATE_ROOT / "models" / "state.json", canonical({**value, "at_ns": self.told_ns}))

    # -------------------------------------------------------------- role pairs

    def tasks(self, state: str) -> list[Path]:
        """The folders of tasks without a result that are READY, or that somebody has BEGUN."""
        out = []
        for folder in sorted((STATE_ROOT / "tasks").glob("[0-9]" * 6)) if (STATE_ROOT / "tasks").exists() else []:
            taken = folder / "taken"
            now = (taken.read_bytes().decode("ascii", "replace") if taken.exists() else "READY") if (folder / "ready").exists() else "NOT_YET"
            if now == state and not (STATE_ROOT / "results" / f"{folder.name}.json").exists():
                out.append(folder)
        return out

    @staticmethod
    def take(folder: Path, word: bytes) -> bool:
        try:
            RR._write_once(folder / "taken", word)
        except FileExistsError:
            return False
        return True

    @staticmethod
    def result(ordinal: int, status: str, reason: str | None, scratch: Path | None = None) -> None:
        _write_new(STATE_ROOT / "results" / f"{ordinal:06d}.json", canonical({"ordinal": ordinal, "status": status, "reason": reason, "scratch": None if scratch is None else scratch.relative_to(STATE_ROOT).as_posix()}))

    def next_task(self, record: dict) -> Path | None:
        """A repeat for a held market goes first, then a forecast (under a record of version 3 also its second look), then the other pairs in the order in which they were made."""
        rank = {"REPEAT_FOR_A_POSITION": 0, "NEW_FORECAST": 1, **({"DISAGREEMENT_REVIEW": 1} if AP.is_third(record) else {})}
        ready = [(rank.get(_load(f / "task.json", "TASK_INVALID")["body"].get("why"), 2), f.name, f) for f in self.tasks("READY")]
        return min(ready)[2] if ready else None

    def campaign(self, found: Standing, folder: Path) -> None:
        """One pair through the native plan and the native custody path. Whatever happens, the task has exactly one end."""
        from tools.alpha import run_hermes_provider_specialists as OP
        ordinal, scratch, files = int(folder.name), STATE_ROOT / "models" / "scratch" / folder.name, {}
        try:
            receipt = AP.check_child(_load(folder / "task.json", "TASK_INVALID"), found.record, found.sha256, "MODEL_TASK", set(), self.world.clock())
            _require(receipt["ordinal"] == ordinal == receipt["body"].get("ordinal") and _file_sha256(folder / "role_case.json") == receipt["body"].get("case_sha256"), "TASK_INVALID")
        except CycleStop as stop:
            if self.take(folder, b"DROPPED"):
                self.result(ordinal, "DROPPED", str(stop))
            return
        if not self.take(folder, b"BEGUN"):
            return
        status, reason, sealed = "FAILED", "CAMPAIGN_FAILED", None
        try:
            admission = folder / "admission.json"
            RR._write_once(admission, canonical({"schema_id": OP.ADMISSION_SCHEMA, "quota_root": found.record["provider"]["quota_root"], "escalation": None}))
            common = (Path(self.paths["pin_root"]), Path(self.paths["work_root"]))
            planned = OP.plan_real(folder / "role_case.json", folder / "grounding", scratch / "plan", *common, Path(self.paths["selection"]), admission, mode=self.mode)
            if planned["status"] != "PLAN_WRITTEN":
                status, reason = "SKIPPED" if planned["status"] == "BATCH_SKIPPED" else "FAILED", planned["reason_code"]
                return
            plan = scratch / "plan" / "operator_plan.json"
            raw = plan.read_bytes()
            files = self.documents(self.gate.now(), "SPECIALIST", subject=raw, facts=None, refresh=bool(json.loads(raw)["control_plane"]["refresh"]))
            mock = self.paths["mock"](folder, raw) if self.world.fixture else None
            ran = OP.run_real(plan, files["grant"], Path(self.paths["selection"]), files["preflight-only"], files["specialist-dispatch"], folder / "role_case.json", folder / "grounding", folder / "alpha.sqlite3",
                              scratch / "run", *common, mode=self.mode, mock=mock)
            if ran["status"] == "RUN_COMPLETE":
                status, reason, sealed = "ACCEPTED", None, scratch / "run"  # the step service reads and judges the answers itself
            else:
                status, reason = "FAILED", ran["reason_code"]
        except (CycleStop, self.custody.SpecialistRefused) as stop:
            reason = str(stop)
        except Exception as error:  # noqa: BLE001 - the native parts have their own kinds of stop; only a closed code is kept
            reason = str(error) if AP.text_of(str(error), r"[A-Z][A-Z0-9_]{2,60}") else "CAMPAIGN_FAILED"
        finally:
            for path in files.values():
                path.unlink(missing_ok=True)
            if ":" in (reason or ""):  # the closed codes of the runtime behind this class, for the journal of the service only
                print(json.dumps({"task": ordinal, "reason": reason}), flush=True)
            self.result(ordinal, status, reason if reason is None else reason.partition(":")[0], sealed)

    # -------------------------------------------------------------- the owner's questions

    def talk(self, found: Standing) -> bool:
        """Answer what the owner asks. True while a window is open: its provider stays with the conversation until it ends."""
        if self.hand is None or not self.hand.directory.hold():
            return False
        chat, provider = found.record["provider"]["chat"], found.record["provider"]
        RP, DS = self.policy(), self.custody.DS
        if self.window is None:
            left = provider["turns_per_day"] - sum(r["turns"] or 0 for r in self.rows(found.record) if r["kind"] == "CLAIMED" and self.clock() - r["at_ns"] < 86_400 * AP.NS)
            turns = max(1, min(chat["turns_per_claim"], left))  # the last claim of a day takes what is left; with nothing left it is refused
            try:
                need = {"lane": "CHAT", "contract": None, "turns": turns, "profile_id": DS.reasoning_profile_id(DS.reasoning_profile(chat["model"], chat["effort"]))}
                refused = self.refusal(found, need)
            except (RP.PolicyStop, DS.DelegationRefusal):
                refused = "DEFERRED_PROFILE_NOT_ELIGIBLE"
            self.publish(found, waits=refused)
            request = self.asked()
            if request is None:
                return False
            code = refused if refused is not None else self.open_window(found, turns)
            if code is not None:
                self.answer(request, code)
                return False
            self.window.pending = request
        self.window.step()
        if self.window.used >= self.window.custody.grant["max_turns"]:
            self.window.close("TURNS_USED")  # its claim ends with its last turn, so that a waiting pair is not held up
        self.publish(found)
        if self.window.closed is not None:
            self.end_window(self.window.closed)
            return False
        return True

    def asked(self) -> dict | None:
        from tools.alpha import run_control_center_chat as window
        request = window.take(self.hand, self.offer, self.chat.MAX_WAIT_NS, lambda *a, **k: None)
        if request is not None and self.hand.cancelled(request["request_id"]):
            self.answer(request, None)  # taken back before anything of it began
            return None
        return request

    def answer(self, request: dict, code: str | None) -> None:
        """An end without a turn: refused with its reason, or cancelled."""
        self.hand.put("answer", {"schema": self.chat.ANSWER_SCHEMA, "window_id": self.offer, "request_id": request["request_id"], "nonce": request["nonce"], "message_sha256": sha(request["message"].encode("utf-8")),
                                 "state": "CANCELLED" if code is None else "FAILED", "code": code, "reply": None, "reply_sha256": None, "witness_id": None})
        self.hand.drop(f"cancel-{request['request_id']}")

    def open_window(self, found: Standing, turns: int) -> str | None:
        """One claim, one derived grant, one preflight. The closed reason when it does not open."""
        from src.research_runtime.hermes_controlled_runtime import conversation
        from tools.alpha import run_control_center_chat as window
        chat, files, own = found.record["provider"]["chat"], {}, self
        custody = None

        class StandingWindow(window.ChatWindow):
            """The merged window, inside a service that keeps the directory and its own name for all its windows."""
            pending: dict | None = None
            window_id = own.offer

            def enter(self) -> None:
                pass

            clear = leave = enter

            def _publish(self) -> None:
                pass  # the service shows one state for all its windows

            def _taken(self) -> dict | None:
                request, self.pending = self.pending, None
                return request or own.asked()
        try:
            facts = self.custody.specialist_plan_facts(self.paths["selection"], self.paths["pin_root"])
            owner = found.record["owner"]["owner_id"]
            files = self.documents(self.gate.now(), "CHAT", subject=None, refresh=True, facts=dict(
                facts, owner_id=owner, worker_sha256=conversation.worker_digest(), mode=self.mode, model=chat["model"], effort=chat["effort"], max_turns=turns))
            custody = self.custody.ChatCustody(self.paths["pin_root"], selection_path=self.paths["selection"], grant_path=files["grant"], preflight_record=files["preflight-only"], chat_record=files["chat-dispatch"],
                                               owner_id=owner, mode="mock" if self.world.fixture else "real", mock=self.paths["chat_mock"] if self.world.fixture else None)
            made = StandingWindow(custody, self.hand.directory.path, work_root=self.paths["work_root"], tell=lambda *a, **k: None)
            made.hand = self.hand
            made.open()
        except (CycleStop, self.custody.SpecialistRefused) as stop:
            if custody is not None:
                custody.finish()
            for path in files.values():
                path.unlink(missing_ok=True)
            return str(stop)
        self.window, self.window_files = made, files
        return None

    def end_window(self, reason: str) -> None:
        if self.window is None:
            return
        made, self.window = self.window, None
        made.closed = made.closed or reason
        made.custody.finish()
        for path in self.window_files.values():
            path.unlink(missing_ok=True)

    def publish(self, found: Standing, waits: str | None = None, busy: str | None = None) -> None:
        """What the web server may show: one standing offer, and whether a question is answered now, waits or is refused."""
        from src.research_runtime.hermes_controlled_runtime import conversation
        if self.hand is None or not self.hand.directory.hold():
            return
        record, provider, now = found.record, found.record["provider"], self.clock()
        used = sum(r["turns"] or 0 for r in self.rows(record) if r["kind"] == "CLAIMED" and r["lane"] == "CHAT" and now - r["at_ns"] < 86_400 * AP.NS)
        left = self.window.custody.grant["max_turns"] - self.window.used if self.window is not None else 0
        if waits in NOW_ONLY:
            waits, busy = None, "CAMPAIGN"
        value = {"schema": self.chat.STANDING_WINDOW_SCHEMA, "window_id": self.offer, "owner_id": record["owner"]["owner_id"], "mode": self.mode, "model": provider["chat"]["model"], "effort": provider["chat"]["effort"],
                 "ends_at_ns": AP.utc_ns(record["valid_until"]), "turns_allowed": provider["turns_per_day"], "turns_used": max(0, used - left), "worker_sha256": conversation.worker_digest(), "closed": None,
                 "waits": waits, "paused_until_ns": None if waits is None else self.until(found, waits), "busy": busy}
        if self.offered is None or any(value[k] != self.offered[k] for k in value if k != "paused_until_ns"):
            self.hand.put("window", value)
            self.offered = value

    def withdraw(self, reason: str) -> None:
        if self.hand is None or self.offered is None or not self.hand.directory.hold():
            return
        request = self.asked()
        if request is not None:
            self.answer(request, reason)
        self.hand.put("window", dict(self.offered, waits=reason, busy=None, paused_until_ns=None))
        self.offered = None


# ------------------------------------------------------------------ the view of the whole system

STATUS_SCHEMA = "s10-autonomous-paper-status-v2"


def _shown(name: str) -> dict:
    """The own state file of another service, or nothing."""
    path = STATE_ROOT / name / "state.json"
    try:
        return AP.strict(path.read_bytes(), "STATE_INVALID") if path.exists() else {}
    except (CycleStop, OSError):
        return {"reason": "STATE_UNREADABLE"}


def _told(text: str | None) -> str | None:
    """Text of a market or a role for the page, which refuses a whole file with words in the form of a secret."""
    return None if text is None else "TEXT_WITHHELD" if VIEW.SECRET_RE.search(json.dumps(text, ensure_ascii=False)) else AP._line(text)


BAD_COLLECT = ("SOURCE_REFUSED", "STORAGE_LIMIT", "CLOCK_WENT_BACK", "STATE_UNREADABLE", "REQUEST_INVALID")
TELL_LATE, CAMPAIGN_LATE = 180 * AP.NS, 2 * AP.CHILD_LIFE


def parts_of(step: Stepper, sealed: list[dict], ended: str | None, now: int) -> dict:
    """For each service its state, reason, last and next time and the kind of its data. A service that has not written in time is STALE."""
    book, record, collect, models = step.book, step.book.record, _shown("collect"), _shown("models")
    kind = "UNKNOWN" if record is None else "FIXTURE" if AP.is_fixture(record) else "REAL_PUBLIC_DATA"
    last = sealed[-1]["ended_ns"] if sealed else None
    opened = max((s["ends_at_ns"] for n, s in book.selected.items() if n > len(sealed)), default=0)  # the segment that is open now
    due = max(last or 0, opened, collect.get("next_ns") or 0)
    late = record is not None and now > due + (record["timing"]["segment_seconds"] + LONGEST_WAIT) * AP.NS
    collecting = "UNKNOWN" if not collect and not due else "REFUSED" if collect.get("reason") in BAD_COLLECT else "STALE" if late else ended and "ENDED" or ("WAITING" if (collect.get("next_ns") or 0) > now else "RUNNING")
    off = record is not None and record["provider"]["route"] == AP.ROUTE_OFF
    seen = models.get("at_ns")
    asking = "OFF" if off else "UNKNOWN" if type(seen) is not int else "STALE" if now > seen + (TELL_LATE if models.get("running_task") is None else CAMPAIGN_LATE) else "WAITING" if models.get("reason") else "RUNNING"
    own = "UNKNOWN" if record is None else "ENDED" if ended else "REFUSED" if step.refused else "RUNNING"
    label = lambda state, right: state if state in ("STALE", "UNKNOWN") else right  # noqa: E731
    return {"collect": {"state": collecting, "label": label(collecting, kind), "reason": collect.get("reason"), "last_ns": last, "next_ns": collect.get("next_ns") or None},
            "step": {"state": own, "label": label(own, "FIXTURE" if kind == "FIXTURE" else "SIMULATED_EXECUTION"), "reason": ended or next(iter(step.refused.values()), None), "refused": dict(sorted(step.refused.items())),
                     "last_ns": book.at_ns or None, "next_ns": None if ended else now + STEP_PAUSE * AP.NS},
            "models": {"state": asking, "label": label(asking, kind), "reason": models.get("reason"), "last_ns": seen, "next_ns": until if AP.whole(until := models.get("until_ns"), 1, 1 << 61) else None,
                       "for_ever": models.get("until_ns") == FOR_EVER, "usage": models.get("usage"), "chat": models.get("chat")}}


def role_counts(book: AP.Book, skipped: dict) -> dict:
    out = {r: {"asked": 0, "accepted": 0, "refused": 0, "failed": 0, "waiting": 0, "last_ns": None, "skipped": skipped.get(c)} for c, pair in AP.PAIRS.items() for r in pair}
    for ordinal, task in book.tasks.items():
        result = book.results.get(ordinal)
        if result is not None and result["status"] in ("DROPPED", "SKIPPED"):
            continue
        said = {r["role"]: r for r in result["roles"]} if result else {}
        for role in AP.PAIRS[task["contract"]]:
            one = out[role]
            one["asked"] += 1
            one["last_ns"] = task["at_ns"]
            one["waiting" if result is None else "failed" if role not in said else "accepted" if said[role]["status"] == "ACCEPTED" else "refused"] += 1
    return out


def used_bytes() -> int:
    total = 0
    for folder, _names, files in os.walk(STATE_ROOT):
        for name in files:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except FileNotFoundError:  # another service has just moved or removed it
                pass
    return total


def _policy_told(book: AP.Book, record: dict | None, opening: dict | None, now_ns: int) -> dict | None:
    """The signed policy as it is in use: its values, how much of the bootstrap is used, and what the bounded learning tried."""
    if record is None or book.knobs is None:
        return None
    limits, state = record["policy"]["bootstrap"], (opening or {}).get("bootstrap")
    return {"adaptation": record["policy"]["adaptation"], "knobs": dict(book.knobs), "signed": dict(record["policy"]["knobs"]), "judged": len(book.cases), "second_looks_open": book.waiting_reviews(now_ns),
            "bootstrap": {"known": opening is not None, "attempts": state["attempts"] if state else 0, "max_attempts": limits["max_attempts"], "fills": len(state["fills"]) if state else 0, "max_fills": limits["max_fills"],
                          "ends_ns": state["ends_ns"] if state else None, "closed": state["closed"] if state else None},
            "tried": [{k: t[k] for k in ("at_ns", "action", "knob", "value", "before", "reason")} for t in book.tuned[-5:]]}


def _checked_told() -> dict | None:
    try:
        value = _load(STATE_ROOT / "verified.json", "CHECK_INVALID") if (STATE_ROOT / "verified.json").exists() else None
    except CycleStop:
        value = {"status": "REFUSED", "reason": "CHECK_INVALID"}
    return None if value is None else {k: value.get(k) for k in CHECKED}


def status_of(step: Stepper, found: Standing | None, ended: str | None) -> dict:
    """Everything the page may show, from the journal and the own state files. What is not known is UNKNOWN and never zero."""
    book, now, unknown = step.book, step.world.clock(), "UNKNOWN"
    record = book.record
    sealed = [s for _, s, _ in seals()] if "segments" not in step.refused else []
    finished = [c for _, c in sorted(book.cycles.items()) if c["finished"]]
    last = finished[-1]["finished"] if finished else None
    try:
        opening = step.opening()
    except (CycleStop, PF.ForwardStop, OSError):
        opening = None
    cash0 = record["paper"]["risk_limits"]["initial_cash"] if record else None
    money = {"initial_cash": cash0 or unknown, "cash": unknown, "realized": unknown, "unrealized": unknown, "fees": unknown, "equity": unknown}
    if record and not finished:
        money.update(cash=cash0, realized="0", unrealized="0", fees="0", equity=cash0)
    elif last:
        money.update({k: last[k] for k in ("cash", "realized", "unrealized")}, fees=format(sum((Decimal(c["finished"]["fees"]) for c in finished), Decimal(0)), "f"))  # each cycle counts its own fees
        if last["unrealized"] != unknown:
            money["equity"] = format(Decimal(cash0) + Decimal(last["realized"]) + Decimal(last["unrealized"]), "f")
    topics = {t: {"state": s, "changes_ns": at, "ended_entries": sum(e["topic"] == t for e in book.closed)} for t, (s, at) in book.topics(now).items()} if record else {}
    learning = RA.overview(book.view(), _day_time(max(now, book.at_ns))) if record else None
    signals = [book.signal(c) for c in dict.fromkeys(s["condition_id"] for s in book.signals)]
    asking = book.asks_about(now) if record else {}
    totals = {k: sum(c["finished"][k] for c in finished) for k in ("orders", "fills", "settled", "risk_denied", "exits_refused")}
    segment = segments()[-1] if segments() else None
    return {
        "schema_id": STATUS_SCHEMA, "at": _day_time(now), "source_label": unknown if record is None else "FIXTURE" if AP.is_fixture(record) else "REAL_PUBLIC_DATA", "result_label": "SIMULATED_EXECUTION",
        "evidence_label": "NON_CONFIRMATORY_RESEARCH_PAPER",
        "record": None if record is None else {"authorization_id": record["authorization_id"], "sha256": book.record_sha256, "allows": found.allows if found else ended or unknown,
                                               "entries_until": record["entries_until"], "valid_until": record["valid_until"], "release": record["release"]},
        "parts": parts_of(step, sealed, ended, now),
        "feed": {"segments_sealed": len(sealed), "open_segment": int(segment.name) if segment is not None and not (segment / "seal.json").exists() else None, "last_reason": sealed[-1]["reason"] if sealed else None,
                 "rows": sealed[-1]["rows"] if sealed else None, "last_event_ns": step.heard(sealed[-1]) if sealed else None, "passed": len(book.passed),
                 "scan": book.selected[max(book.selected)]["scan"] if book.selected else None, "markets_known": len(book.markets), "markets_ended": len(book.ended)},
        "cycles": {"frozen": len(book.cycles), "finished": len(finished), "last": None if not finished else {k: finished[-1][k] for k in ("cycle", "segment", "decision_ns", "rows", "reasons", "idea_map")} |
                   {"finished_ns": last["at_ns"], "outcomes": last["reasons"]}, **totals},
        "paper": {**money, "positions": [{**{k: e[k] for k in ("market_id", "asset_id", "programme", "theme", "topic", "quantity", "holding_until_ns")}, "cost": e["basis"],
                                          "state": "HELD_UNMANAGED" if ended else "HELD",
                                          "question": _told((book.market(e["market_id"]) or {}).get("question"))} for e in opening["entries"]] if opening else [],
                  "entries": len(opening["tags"]) if opening else None, "explore_entries": sum(t != PF.STANDARD for t in opening["tags"]) if opening else None, "closed_entries": len(book.closed)},
        "roles": role_counts(book, getattr(step, "skipped", {})),
        "signals": [{"market_id": s["market_id"], "question": _told(book.markets[s["market_id"]]["question"]), "p_low": s["p_low"], "p_yes": s["p_yes"], "p_high": s["p_high"], "valid_until_ns": s["valid_until_ns"],
                     "state": "MARKET_ENDED" if s["condition_id"] in book.ended else s["reason"] or ("SIGNAL_EXPIRED" if now >= s["valid_until_ns"] else "QUESTION_WAITS" if s["market_id"] in asking else "USABLE")}
                    for s in signals if s][-16:],
        "policy": _policy_told(book, record, opening, now), "checked": _checked_told(),
        "store": {"used_bytes": used_bytes(), "max_bytes": record["storage"]["max_bytes"] if record else None, "free_bytes": shutil.disk_usage(STATE_ROOT).free,
                  "packed": sum(packed(p).exists() for p, _, _ in seals()) if "segments" not in step.refused else None},
        "sources": {"asked": len(book.needs), "delivered": sum(s["delivered"] for s in book.sources.values()), "refused": sum(not s["delivered"] for s in book.sources.values())},
        "learning": None if learning is None else {"idea_map": learning["subjects"][0]["version_in_use"] or RA.FIRST[RA.IDEAS], "forecasts": len(book.signals), "labels": len(book.ideas), "censored": sum(i["label"] == "CENSORED" for i in book.ideas),
                                                   "jobs_used": learning["jobs_used"], "max_jobs": learning["max_jobs"], "waits_because": learning["subjects"][0]["waits_because"], "groups": learning["subjects"][0]["groups"],
                                                   "groups_needed": learning["subjects"][0]["groups_needed"], "topics": topics, "families": AP.scores(book) if AP.is_third(record) else {}, "joined_themes": len(book.joins),
                                                   "proposed_lessons": [{k: _told(r["output"]["lesson"][k]) for k in ("role", "trigger", "text")} for x in book.results.values() for r in x["roles"] if r["output"] and r["output"].get("lesson")][-3:]}}


def cmd_envelope() -> dict:
    """The last status as the small read-only envelope of ``src.status_envelope``."""
    path = STATE_ROOT / "status.json"
    _require(path.exists(), "NOTHING_TOLD_YET")
    told, own = _load(path, "STATUS_INVALID"), release()
    _require(told["record"] is not None and told["record"]["release"] == own, "STATUS_OF_ANOTHER_RELEASE")  # after a deployment the last status may be older than the release
    return envelope.of_status(told, own)


def cmd_status() -> dict:
    """The last status file with its age; what is not there is not made up."""
    path = STATE_ROOT / "status.json"
    if not path.exists():
        return {"status": "NOTHING_TOLD_YET"}
    value = _load(path, "STATUS_INVALID")
    return {"status": "TOLD", "seconds_old": max(0, time.time_ns() - AP.utc_ns(value["at"])) // AP.NS, "stopped": (STATE_ROOT / STOP_MARK).exists(), "told": value}


class _Stores:
    """The closed stores of a check: each is read where it stands, or unpacked into a folder that goes with the check."""

    def __init__(self, sealed: dict, place: Path) -> None:
        self.sealed, self.place, self.held, self.packed, self.removed, self.unproven = sealed, place, None, [], [], 0

    def stands(self, number: int, read: bool) -> None:
        """Note how one store stands; ``read``: also its bytes. What an earlier check has read only has to be there."""
        folder, one, _ = self.sealed[number]
        if packed(folder).exists():  # asked first: the collector packs a store before it takes the first form away
            self.packed.append(number)
        elif not (folder / "store.sqlite3").exists():
            gone = _load(folder / "removed.json", "SEGMENT_MISSING")
            _require(gone.get("status") == "REMOVED_BY_RETENTION" and gone.get("store_sha256") == one["store_sha256"], "SEGMENT_MISSING")
            self.removed.append(number)
            return
        if read:
            self.use(number, lambda _store: None)

    def path(self, number: int) -> Path | None:
        """The checked store of one segment, None when it was removed. One unpacked store is held at a time."""
        folder, one, _ = self.sealed[number]
        if number in self.removed or one["store_sha256"] is None:
            return None
        if number not in self.packed:
            _require(_file_sha256(folder / "store.sqlite3") == one["store_sha256"], "SEGMENT_CHANGED")
            return folder / "store.sqlite3"
        out = self.place / "store.sqlite3"
        if self.held != number:
            self.held = None
            with open(out, "wb") as handle:
                _require(unpack(packed(folder), handle) == one["store_sha256"], "SEGMENT_CHANGED")
            self.held = number
        return out

    def use(self, number: int, read: object) -> object:
        """``read`` over the store. The collector may pack a store at any moment; then the same is read again from its packed form."""
        try:
            return read(self.path(number))
        except Exception:
            folder = self.sealed[number][0]
            if number in self.packed or (folder / "store.sqlite3").exists() or not packed(folder).exists():
                raise
            self.packed.append(number)
            return read(self.path(number))

    def proves(self, body: dict, market: dict) -> None:
        """An end has to stand in the store of its time. Only an end that was read into a removed store may lack its bytes."""
        end = {k: body[k] for k in ("market_id", "winner_asset_id", "receive_time_ns", "raw_sha256")}
        around, before = [], 0  # from the end of the store before: a scan that was killed leaves rows from before the opening that its seal names
        for number, (_, one, _) in sorted(self.sealed.items()):
            if one["store_sha256"] is not None and before <= end["receive_time_ns"] <= one["ended_ns"]:
                around.append(number)
            before = one["ended_ns"]
        if any(self.use(n, lambda store: store is not None and end in ends_in(store, [market])) for n in around):
            return
        _require(any(n in self.removed for n in around), "END_NOT_PROVEN")
        self.unproven += 1


def _rows_again(rows: list[dict], book: AP.Book, sealed: dict, stores: _Stores, skip: int) -> dict:
    """Fold the journal and work out every row after the first ``skip`` ones; the number of rows of each kind."""
    last, counts = 0, {}
    for row in rows:
        kind, body = row["kind"], row["body"]
        counts[kind.lower()] = counts.get(kind.lower(), 0) + 1
        last = body["cycle"] if kind == "FINISHED" else last
        if row["seq"] < skip:
            pass  # an earlier check of this release has worked it out
        elif kind == "RECORD":
            _require(sha(body["text"].encode("utf-8")) == body["sha256"], "RECORD_CHANGED")
        elif kind == "SELECTED":
            _require(_file_sha256(STATE_ROOT / "collect" / "segments" / f"{body['segment']:06d}" / "selection.json") == body["selection_sha256"], "SELECTION_CHANGED")
        elif kind == "FROZEN":
            selection = selection_of(STATE_ROOT / "collect" / "segments" / f"{body['segment']:06d}")
            _require(freeze(book, book.record, selection, opening_after(last, book.knobs is not None), body["segment"], body["frozen_ns"], body["allows"])[1] == body, "CYCLE_NOT_REPRODUCED")
            _require(row["at_ns"] < body["decision_ns"], "FROZEN_AFTER_THE_DECISION")
            check_cycle_files(body)
        elif kind == "FINISHED":
            number, folder = body["cycle"], cycle_dir(body["cycle"])
            _require(book.cycles[number]["segment"] == body["segment"] and sealed[body["segment"]][2] == body["seal_sha256"], "SEAL_CHANGED")
            report = canonical(stores.use(body["segment"], lambda store: forward("verify", **run_paths(number, store)))["report"])
            _require(sha(report) == body["report_sha256"] and (folder / "report.json").read_bytes() == report + b"\n", "CYCLE_NOT_REPRODUCED")
            _require({k: body[k] for k in body if k not in ("cycle", "segment", "seal_sha256", "report_sha256")} == json.loads(canonical(PF.cycle_facts(folder / "run"))), "CYCLE_NOT_REPRODUCED")
        elif kind == "ENDED":
            stores.proves(body, book.markets[body["market_id"]])
        elif kind == "SOURCE":
            _require(body["reason"] == "NOBODY_ASKED_IN_TIME" or source_row(book.needs[body["ordinal"]], body["ordinal"], AP.is_third(book.record)) == body, "SOURCE_NOT_REPRODUCED")
        elif kind == "RESULT":
            _require(body["result_sha256"] is None or json.loads(canonical(result_row(book, book.tasks[body["ordinal"]]))) == body, "RESULT_NOT_REPRODUCED")
        elif kind == "JOINED":
            _require(body in AP.new_joins(book, book.tasks[body["ordinal"]], book.results[body["ordinal"]]["roles"]), "JOIN_NOT_REPRODUCED")
        elif kind == "ADAPTED":
            _require(json.loads(canonical(RA.due(book.view(), body["at"]))) == body, "LEARNING_NOT_REPRODUCED")
        elif kind == "TUNED":
            _require(body["at_ns"] <= row["at_ns"] and json.loads(canonical(AP.tuning(book, body["at_ns"]))) == body, "LEARNING_NOT_REPRODUCED")
        book.add(row)
    return counts


FULL_AGAIN_NS = 7 * 86_400 * AP.NS


def _builds_on(known: object, rows: list[dict], release: str, now: int) -> int:
    """How many rows an earlier answer of this same release has already proven; 0 when everything has to be worked out."""
    keys = {"status": str, "release": str, "journal_head": str, "rows": int, "segments": int, "full_at_ns": int}
    if type(known) is not dict or any(type(known.get(k)) is not t for k, t in keys.items()) or known["status"] != "VERIFIED" or known["release"] != release:
        return 0
    whole = 1 <= known["rows"] <= len(rows) and rows[known["rows"] - 1]["hash"] == known["journal_head"]
    return known["rows"] if whole and 0 <= now - known["full_at_ns"] < FULL_AGAIN_NS else 0


CHECKED = ("status", "reason", "scope", "at_ns", "full_at_ns", "rows", "segments", "cycles")


def cmd_check() -> dict:
    """The regular check of the timer: ``verify`` on top of its own last answer, kept in one file for the next one and for the page.
    A refusal is kept too, and after it everything is worked out again."""
    path = STATE_ROOT / "verified.json"
    try:
        known = _load(path, "CHECK_INVALID") if path.exists() else None
    except CycleStop:
        known = None
    try:
        told = cmd_verify(known)
    except Exception as error:  # every failure of a check is a refusal and stands on the page
        RR._atomic_write(path, canonical({"status": "REFUSED", "reason": str(error) if isinstance(error, CycleStop) else "CHECK_FAILED", "at_ns": time.time_ns()}))
        raise
    RR._atomic_write(path, canonical(told))
    return told


def cmd_verify(known: object = None) -> dict:
    """One answer about everything that stands: nothing is written, and the journal is folded again from its first row. ``known``:
    the earlier answer on which a regular check builds. It works out the rows and stores that came since; everything is worked out
    at least once a week, for a new release and whenever the earlier answer does not fit.

    Each row is worked out from what stood before it: the frozen files of a cycle, its run, the ends of markets, the answers of
    the roles, the joined themes and what was learned. A packed store is unpacked for its check. A store that an earlier release
    removed is named; its cycle is then checked by its seal and paper store only."""
    path = STATE_ROOT / "step" / "journal.jsonl"
    _require(path.exists(), "NOTHING_TO_VERIFY")
    _SEALS.clear()  # everything is read again
    rows, book, sealed, now, own = AP.read_journal(path.read_bytes()), AP.Book(), {s["number"]: (p, s, d) for p, s, d in seals()}, time.time_ns(), release()
    skip = _builds_on(known, rows, own, now)
    seen = known["segments"] if skip else 0
    with tempfile.TemporaryDirectory(prefix="pm-verify-") as place:
        stores = _Stores(sealed, Path(place))
        for number, (folder, one, _) in sealed.items():
            _require(one["selection_sha256"] is None or _file_sha256(folder / "selection.json") == one["selection_sha256"], "SELECTION_CHANGED")
            if one["store_sha256"] is not None:
                stores.stands(number, number > seen)
        counts = _rows_again(rows, book, sealed, stores, skip)
    return {"status": "VERIFIED", "scope": "SINCE_THE_LAST" if skip else "EVERYTHING", "release": own, "at_ns": now, "full_at_ns": known["full_at_ns"] if skip else now,
            "journal_head": book.head, "rows": len(rows), "counts": dict(sorted(counts.items())), "segments": len(sealed), "cycles": sum(c["finished"] is not None for c in book.cycles.values()),
            "open_cycles": sum(c["finished"] is None for c in book.cycles.values()), "stores_packed": stores.packed, "stores_removed": stores.removed, "ends_without_store": stores.unproven,
            "claims": _claims(rows, book),
            "source_label": "UNKNOWN" if book.record is None else "FIXTURE" if AP.is_fixture(book.record) else "REAL_PUBLIC_DATA", "result_label": "SIMULATED_EXECUTION"}


def _claims(rows: list[dict], book: AP.Book) -> dict:
    """The claims of every record of the journal: each has one ordinal, and no accepted answer is without its completed claim."""
    from src.research_runtime.hermes_controlled_runtime import reasoning_policy as RP
    records = {r["body"]["sha256"]: json.loads(r["body"]["text"]) for r in rows if r["kind"] == "RECORD"}
    asked = {k: r for k, r in records.items() if r["provider"]["route"] != AP.ROUTE_OFF}
    answered = sum(r["result_sha256"] is not None for r in book.results.values())
    ledger = []
    for root in sorted({r["provider"]["quota_root"] for r in asked.values()}):
        path = Path(root) / "ledger.jsonl"
        try:
            ledger += RP.parse_ledger(path.read_bytes()) if path.exists() else []
        except RP.PolicyStop as stop:
            raise CycleStop(str(stop)) from None
    mine = [r for r in ledger if r["kind"] == "CLAIMED" and r["standing_sha256"] in asked]
    ended = {r["plan_sha256"]: r["outcome"] for r in ledger if r["kind"] == "TERMINAL"}
    _require(len({(r["standing_sha256"], r["claim_ordinal"]) for r in mine}) == len(mine), "CLAIM_DOUBLED")
    done = sum(r["lane"] == "SPECIALIST" and ended.get(r["plan_sha256"]) == "COMPLETED" for r in mine)
    _require(answered <= done, "ANSWER_WITHOUT_CLAIM")
    return {"made": len(mine), "open": sum(r["plan_sha256"] not in ended for r in mine), "specialist_completed": done, "answers": answered}


PRIVATE = ("pin_root", "selection", "work_root", "chat_directory")


def places_of(error: BaseException) -> list[str]:
    """Where an error arose: file, line and function of the last own frames. Its text and every value stay out, they may hold what nobody should read."""
    frames = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).is_relative_to(REPO_ROOT)]
    return [f"{Path(f.filename).relative_to(REPO_ROOT).as_posix()}:{f.lineno} {f.name}" for f in frames[-4:]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("template", "status", "envelope", "verify", "check", "stop", "resume", "revoke", "collect", "step"):
        commands.add_parser(name)
    models = commands.add_parser("models")
    for name in PRIVATE:
        models.add_argument("--" + name.replace("_", "-"), required=True, type=Path)
    commands.add_parser("authorize").add_argument("--record", required=True, type=Path)
    args = parser.parse_args(argv)
    run = {"template": cmd_template, "status": cmd_status, "envelope": cmd_envelope, "verify": cmd_verify, "check": cmd_check, "stop": cmd_stop, "resume": cmd_resume, "revoke": cmd_revoke, "authorize": lambda: cmd_authorize(args.record),
           "collect": lambda: serve("collect", Collector, World()), "step": lambda: serve("step", Stepper, World()),
           "models": lambda: serve("models", Models, World(custody={k: str(getattr(args, k)) for k in PRIVATE}))}
    try:
        out, code = run[args.command](), 0
    except CycleStop as stop:
        out, code = {"status": "REFUSED", "reason": str(stop)}, 1
    except Exception as error:  # noqa: BLE001 - the kind of the error only, never its text
        out, code = {"status": "REFUSED", "reason": "COMMAND_FAILED", "kind": type(error).__name__, "at": places_of(error)}, 1
    print(json.dumps(out, sort_keys=True, indent=2 if args.command == "template" else None))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
