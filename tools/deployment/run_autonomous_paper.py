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
import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
import time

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
STOPPED_PAUSE = 10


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


def seals() -> list[tuple[Path, dict, str]]:
    """Every sealed segment in its order; a missing, changed or doubled link is refused."""
    out, before = [], None
    for number, path in enumerate(segments(), 1):
        _require(path.name == f"{number:06d}", "SEAL_CHAIN_BROKEN")
        if not (path / "seal.json").exists():
            _require(number == len(segments()), "SEAL_CHAIN_BROKEN")
            break
        raw = (path / "seal.json").read_bytes()
        out.append((path, AP.check_seal(AP.strict(raw, "SEAL_INVALID"), number, before), sha(raw)))
        before = out[-1][2]
    return out


def _read_only(store: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{store.resolve().as_uri()}?mode=ro", uri=True)


def _store_facts(store: Path) -> tuple[int, int | None]:
    """(events, time of the last row) of one closed store."""
    with closing(_read_only(store)) as db:
        rows = sum(db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("normalized_occurrences", "gap_events"))
        last = max((r[0] for t in ("raw_occurrences", "normalized_occurrences", "gap_events", "session_events")
                    for r in db.execute(f"SELECT MAX(received_at) FROM {t}") if r[0] is not None), default=None)
    return rows, None if last is None else _micro_ns(last)


def ends_in(store: Path, markets: list[dict]) -> list[dict]:
    """The proven ends of these markets in one closed store, each from the first raw row that shows it. Two winners are a conflict."""
    named, found = {m["market_id"]: m for m in markets}, {}
    with closing(_read_only(store)) as db:
        for body, digest, at in db.execute("SELECT raw_bytes, raw_sha256, received_at FROM raw_occurrences WHERE source_kind='GAMMA' ORDER BY archive_sequence"):
            _require(sha(body) == digest, "RAW_CHANGED")
            for row in AP.catalogue_rows(body):
                names = named.get(str(row.get("id"))) if type(row) is dict else None
                winner = AP.resolution(row, names) if names else None
                if winner is not None:
                    first = found.setdefault(names["market_id"], {"market_id": names["market_id"], "winner_asset_id": winner, "receive_time_ns": _micro_ns(at), "raw_sha256": digest})
                    _require(first["winner_asset_id"] == winner, "RESOLUTION_CONFLICT")
    return [found[k] for k in sorted(found)]


# ------------------------------------------------------------------ collect

NOTHING_SOON, GATE_SECONDS, FREE_BYTES, SEGMENT_BYTES = 600, 5, 2 << 30, 2 << 30
PAGE, WATCHED = 100, 5


class PageStop(Exception):
    """A catalogue page that did not come. The code says why."""


class Collector:
    """Public pages, one stream and typed source needs. It reads no credential, no owner folder and no paper store."""

    def __init__(self, gate: Gate, world: World) -> None:
        self.gate, self.world, self.folder = gate, world, _folder("collect")
        self.heard: list[tuple[int, str]] = []
        self.reader, self.reading = ThreadPoolExecutor(1), None  # type: ThreadPoolExecutor, Future | None
        path = self.folder / "state.json"
        self.state = _load(path, "COLLECT_STATE_INVALID") if path.exists() else {"offset": 0, "failures": 0, "refused": 0, "watched": 0, "reason": None, "next_ns": 0}
        _require(set(self.state) == {"offset", "failures", "refused", "watched", "reason", "next_ns"}, "COLLECT_STATE_INVALID")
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

    def _seal(self, path: Path, reason: str, before: str | None) -> dict:
        store, chosen, now = path / "store.sqlite3", path / "selection.json", self.world.clock()
        opened = _load(chosen, "SELECTION_INVALID")["opened_ns"] if chosen.exists() else now
        rows, last = 0, None
        if store.exists():
            if reason == "INTERRUPTED":
                with MarketTruthStore(store, self._limits(self.gate.first.record)):
                    pass  # the store ends its own open write
            try:
                rows, last = _store_facts(store)
            except sqlite3.Error:
                pass  # killed before the store had its tables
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
        """Remove the oldest finished stores without a trade when the bytes or days are reached; False when that is not enough."""
        used = lambda: sum(p.stat().st_size for p in STATE_ROOT.rglob("*") if p.is_file())  # noqa: E731
        enough = lambda: used() + SEGMENT_BYTES <= record["storage"]["max_bytes"] and shutil.disk_usage(STATE_ROOT).free >= FREE_BYTES + SEGMENT_BYTES  # noqa: E731
        oldest = self.world.clock() - record["storage"]["max_days"] * 86_400 * AP.NS
        for path, sealed, _ in seals():
            store = path / "store.sqlite3"
            if sealed["number"] in removable and store.exists() and (sealed["ended_ns"] < oldest or not enough()):
                if not (path / "removed.json").exists():
                    _write_new(path / "removed.json", canonical({"status": "REMOVED_BY_RETENTION", "store_sha256": sealed["store_sha256"], "at_ns": self.world.clock()}))
                store.unlink()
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
        return records and AP.catalogue_rows(raw.raw_bytes), {"url": self.heard[-1][1], "page_sha256": raw.raw_sha256, "page_bytes": raw.byte_length, "read_at_ns": _micro_ns(raw.received_at)}

    def _scan(self, client: object, store: MarketTruthStore, record: dict, request: dict, number: int, entries: bool) -> tuple[list[dict], dict]:
        """The rows of the held markets, of some that wait for their end, of the wanted ones and of the next catalogue pages."""
        universe, read, pages, stopped, offset = record["universe"], [], 0, None, self.state["offset"]
        watch = request["watch"]
        turn = [watch[(self.state["watched"] + i) % len(watch)]["market_id"] for i in range(min(WATCHED, len(watch)))]
        self.state["watched"] = (self.state["watched"] + len(turn)) % max(1, len(watch))
        wanted = (request["signals"] + request["waiting"])[:universe["markets_per_segment"]] if entries else []
        held = [m["market_id"] for m in request["held"]]
        try:
            for market in dict.fromkeys(held + turn + wanted):
                rows, page = self._page(client, store, "market-by-id", {"id": market})
                if market in held or market in wanted:
                    read += [AP.market_facts(row, record, page) for row in rows]
            while entries and pages < universe["pages_per_scan"]:
                rows, page = self._page(client, store, "markets", {"limit": PAGE, "offset": offset, "active": True, "closed": False})
                read += [AP.market_facts(row, record, page) for row in rows]
                pages, offset = pages + 1, offset + PAGE if len(rows) == PAGE and offset < 100_000 else 0
                if offset == 0:
                    break
        except PageStop as stop:
            stopped = str(stop)
        self.state["offset"] = offset
        if stopped == "SOURCE_REFUSED":
            return [], {"pages": pages, "markets_read": len(read), "reasons": {}, "stopped": stopped}
        chosen, counts = AP.select_markets(read, request, number, universe["markets_per_segment"] if entries else len(held))
        return chosen, {"pages": pages, "markets_read": len(read), "reasons": counts, "stopped": stopped}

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
        _require(not known or opened >= known[-1][1]["ended_ns"], "CLOCK_WENT_BACK")
        path = _folder("collect", "segments", f"{number:06d}")
        limits = self._limits(record)
        store = MarketTruthStore(path / "store.sqlite3", limits)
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
        self._seal(path, reason, before)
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
            self.reading = self.reader.submit(self._ask, need, path)
            return

    def _ask(self, need: dict, path: Path) -> None:
        store = _folder("collect", "sources")
        try:
            receipt = (self.world.broker or BR.read)(need, store)
            out = {"status": "READ", "reason": None, "receipt": f"{receipt['receipt_id'].rpartition(':')[2]}.json"}
        except Exception as error:  # noqa: BLE001 - a lost read is a counted result with a closed code; it is not repeated
            out = {"status": "FAILED", "reason": str(error) if isinstance(error, CycleStop) else "SOURCE_READ_FAILED", "receipt": None}
        _write_new(path, canonical({"ordinal": int(path.stem), **out}))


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
