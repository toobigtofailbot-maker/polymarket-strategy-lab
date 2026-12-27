"""S10-CAP-FINAL-CONTROL-CENTER-01 verified read-only view of one native paper store.

One full native check (identity, integrity, columns, every hash, replay, checkpoint) gives one snapshot in memory.
It is given again only while the store files and the head are unchanged and the check is not older than five minutes.
A failed check is never kept and never answered from an older snapshot. Every value comes from the native accounting;
nothing here writes, submits, resumes or repairs anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from types import SimpleNamespace
from typing import Any

from src import operator_cockpit_agent_ops as agent_ops
from src.paper_trading.accounting import mark_account
from src.paper_trading.engine import (
    PaperState,
    _replay_journal,
    account_from_mapping,
    state_from_mapping,
    state_to_mapping,
    valid_marks,
)
from src.paper_trading.models import (
    PAPER_APPLICATION_ID,
    PAPER_USER_VERSION,
    PaperTradingError,
    content_id,
)
from src.paper_trading.store import JournalEvent, PaperStore


CHECK_SECONDS = 300
MAX_POINTS = 2000
NO_PRICE = "HELD_POSITION_WITHOUT_PRICE"
REPORT_SCHEMAS = ("s10-paper-forward-report-v1", "s10-paper-forward-report-v2")
# The names of the gap rule of tools/alpha/run_paper_forward.py; a test keeps both equal.
GAP_RULE, ADDED = "s10-paper-book-gap-v1", "book-gap-v1:"
GAP_REASONS = ("EMPTY_BOOK", "EMPTY_BID", "EMPTY_ASK", "CROSSED", "LOCKED", "AWAITING_SNAPSHOT", "HEAL_HELD")

_COLUMNS = {
    "paper_journal": ("sequence", "event_id", "event_type", "event_time_ns", "payload_json", "previous_event_hash", "event_hash"),
    "paper_checkpoint": ("singleton", "last_sequence", "last_event_hash", "state_json", "state_hash"),
}
_CHECKPOINT = "SELECT last_sequence,last_event_hash,state_json,state_hash FROM paper_checkpoint WHERE singleton=1"
_JOURNAL = ("SELECT sequence,event_id,event_type,event_time_ns,payload_json,previous_event_hash,event_hash"
            " FROM paper_journal ORDER BY sequence")


class PaperUnavailable(Exception):
    """Closed, payload-free failure (served as SOURCE_UNAVAILABLE)."""

    def __init__(self) -> None:
        super().__init__("SOURCE_UNAVAILABLE")


@dataclass(frozen=True)
class PaperEventHead:
    sequence: int
    event_id: str
    event_type: str
    event_time_ns: int
    event_hash: str


@dataclass(frozen=True)
class PaperSnapshot:
    state: PaperState
    events: tuple[PaperEventHead, ...]
    points: tuple[dict[str, Any], ...]
    gap_lineages: tuple[str, ...]
    verified_at_ns: int


@dataclass(frozen=True)
class _Kept:
    path: Path
    identity: tuple
    head: tuple
    checked: float
    snapshot: PaperSnapshot


_LOCK = threading.Lock()
_kept: _Kept | None = None
_failed: tuple[Path, tuple | None] | None = None  # path and identity of the last failed check, a new object each time
_monotonic = time.monotonic


def _need(condition: bool) -> None:
    if not condition:
        raise PaperUnavailable()


def _identity(path: Path) -> tuple:
    """Device, file number, size and times of the store and of the two files that a write may leave beside it."""
    found = []
    for suffix in ("", "-wal", "-journal"):
        try:
            info = os.lstat(f"{path}{suffix}")
        except FileNotFoundError:
            found.append(None)
        else:
            found.append((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    return tuple(found)


def _head(connection: sqlite3.Connection) -> tuple:
    last = connection.execute("SELECT sequence,event_hash FROM paper_journal ORDER BY sequence DESC LIMIT 1").fetchone()
    checkpoint = connection.execute(_CHECKPOINT).fetchone()
    _need(last is not None and checkpoint is not None)
    return (*last, checkpoint[0], checkpoint[1], hashlib.sha256(checkpoint[2].encode("utf-8")).hexdigest(), checkpoint[3])


def _point(event: JournalEvent) -> dict[str, Any]:
    """Cash and results after one event, as the native accounting gives them."""
    raw = event.state_after
    account = account_from_mapping(raw["account"])
    marked = mark_account(account, valid_marks(SimpleNamespace(
        last_market_receive_ns=raw["last_market_receive_ns"], mark_times=raw["mark_times"], gapped_assets=raw["gapped_assets"],
        marks=raw["marks"], binding=SimpleNamespace(max_data_age_ns=raw["binding"]["max_data_age_ns"]))))
    return {"sequence": event.sequence, "time_ns": event.event_time_ns, "cash": account.cash, "realized": account.realized_pnl,
            "unrealized": marked["unrealized_pnl"], "equity": marked["equity"], "reason": NO_PRICE if marked["equity"] is None else None}


def _points(events: tuple[JournalEvent, ...]) -> tuple[dict[str, Any], ...]:
    points: list[dict[str, Any]] = []
    for event in events:
        point = _point(event)
        if not points or event is events[-1] or any(point[k] != points[-1][k] for k in ("cash", "realized", "unrealized", "equity")):
            points.append(point)
    return tuple(points)


def _full_check(connection: sqlite3.Connection) -> PaperSnapshot:
    _need(connection.execute("PRAGMA application_id").fetchone()[0] == PAPER_APPLICATION_ID)
    _need(connection.execute("PRAGMA user_version").fetchone()[0] == PAPER_USER_VERSION)
    _need(connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
    for table, expected in _COLUMNS.items():
        _need(tuple(row[1] for row in connection.execute(f"PRAGMA table_info({table})")) == expected)
    rows = connection.execute(_JOURNAL).fetchall()
    previous, last_state, events = None, None, []
    for number, row in enumerate(rows, 1):
        _need(row["sequence"] == number and row["previous_event_hash"] == previous)
        _need(row["event_hash"] == PaperStore._event_hash(row["sequence"], row["event_id"], row["event_type"], row["event_time_ns"],
                                                          row["payload_json"], row["previous_event_hash"]))
        payload = json.loads(row["payload_json"])
        _need(row["event_id"] == content_id("paperevent:sha256:", {
            "event_type": row["event_type"], "event_time_ns": row["event_time_ns"], "data": payload["data"]}))
        events.append(JournalEvent(row["sequence"], row["event_id"], row["event_type"], row["event_time_ns"], payload["data"],
                                   payload["state_after"], row["previous_event_hash"], row["event_hash"]))
        previous, last_state = row["event_hash"], payload["state_after"]
    checkpoint = connection.execute(_CHECKPOINT).fetchone()
    _need(bool(rows) and checkpoint is not None)
    _need(checkpoint["last_sequence"] == len(rows) and checkpoint["last_event_hash"] == previous
          and checkpoint["state_json"] == json.dumps(last_state, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
          and checkpoint["state_hash"] == hashlib.sha256(checkpoint["state_json"].encode("utf-8")).hexdigest())
    stored = json.loads(checkpoint["state_json"])
    _need(state_to_mapping(_replay_journal(tuple(events))) == stored)
    return PaperSnapshot(
        state_from_mapping(stored), tuple(PaperEventHead(e.sequence, e.event_id, e.event_type, e.event_time_ns, e.event_hash) for e in events),
        _points(tuple(events)),
        tuple(str(e.data["lineage"]) for e in events if e.event_type == "MARKET_EVENT" and e.data["kind"] == "GAP_OPEN"),
        time.time_ns())


def verified_paper(path: Path) -> PaperSnapshot:
    """The checked state of the store at ``path``. Requests at the same time wait for one check."""
    global _kept, _failed
    seen, before = _failed, None  # the last failure that was known when this request came; clocks can be too coarse
    with _LOCK:
        kept, _kept = _kept, None  # whatever fails below leaves nothing behind
        connection: sqlite3.Connection | None = None
        try:
            before = _identity(path)
            # Who waited for a check that failed takes its answer; a request that came after it checks again.
            _need(_failed is seen or _failed != (path, before))
            connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only=ON")
            connection.execute("BEGIN")  # the head and the whole journal are read from one state of the file
            head = _head(connection)
            if (kept is None or (kept.path, kept.identity, kept.head) != (path, before, head)
                    or not 0 <= _monotonic() - kept.checked <= CHECK_SECONDS):
                checked = _monotonic()
                kept = _Kept(path, before, head, checked, _full_check(connection))
            if _identity(path) == before:
                _kept = kept
            return kept.snapshot
        except PaperUnavailable:
            if _failed is seen:
                _failed = (path, before)
            raise
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, IndexError, AttributeError, ArithmeticError,
                RecursionError, PaperTradingError):
            _failed = (path, before)
            raise PaperUnavailable() from None
        finally:
            if connection is not None:
                connection.close()


def thin(points: tuple[dict[str, Any], ...], most: int = MAX_POINTS) -> list[dict[str, Any]]:
    """The last point of each of ``most`` runs; a run that holds an unknown equity stays unknown."""
    if len(points) <= most:
        return [dict(p) for p in points]
    kept = []
    for i in range(most):
        run = points[i * len(points) // most:(i + 1) * len(points) // most]
        unknown = any(p["equity"] is None for p in run)
        kept.append(dict(run[-1], equity=None, unrealized=None, reason=NO_PRICE) if unknown else dict(run[-1]))
    return kept


def drawdown(points: tuple[dict[str, Any], ...]) -> dict[str, Any] | None:
    known = [Decimal(p["equity"]) for p in points if p["equity"] is not None]
    if not known:
        return None
    top, amount, base = known[0], Decimal(0), known[0]
    for value in known:
        top = max(top, value)
        if top - value > amount:
            amount, base = top - value, top
    unknown = len(points) - len(known)
    return {"state": "LOWER_BOUND" if unknown else "COMPLETE", "amount": format(amount, "f"),
            "share": format(amount / base, ".8f") if base > 0 else None, "known_points": len(known), "unknown_points": unknown}


def gaps(snapshot: PaperSnapshot) -> dict[str, Any]:
    """The same counts as the native gap report of the paper runner. None of them is a result."""
    names = []
    for lineage in snapshot.gap_lineages:
        name, _, rest = lineage.removeprefix(ADDED).partition(":")
        flag, _, source = rest.partition(":")
        if not lineage.startswith(ADDED):
            names.append(None)
        else:
            _need(name in GAP_REASONS and flag in ("SNAPSHOT", "CHANGE") and bool(source))
            names.append(name)
    state, marks = snapshot.state, valid_marks(snapshot.state)
    unpriced = [p.asset_id for p in state.account.positions if p.asset_id not in marks]
    return {"rule": GAP_RULE if any(names) else None, "added_by_reason": {r: names.count(r) for r in GAP_REASONS},
            "source_gaps": names.count(None), "gapped_assets": list(state.gapped_assets), "positions_without_price": unpriced,
            "orders_blocked": bool(unpriced)}


_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_MONEY = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,40})?")
_SHARES = ("entries", "explore_entries", "target_percent", "upper_percent", "shortfall")


def _words(value: object) -> dict[str, str | None]:
    _need(isinstance(value, dict) and len(value) <= 16 and all(_WORD.fullmatch(k) and (v is None or type(v) is str and _WORD.fullmatch(v)) for k, v in value.items()))
    return dict(value)


def _counts(value: object) -> dict[str, int]:
    _need(isinstance(value, dict) and len(value) <= 64 and all(_WORD.fullmatch(k) and type(v) is int and v >= 0 for k, v in value.items()))
    return dict(value)


def _amounts(value: object, *, unknown: bool = False) -> dict[str, str | None]:
    _need(isinstance(value, dict) and set(value) == {"STANDARD", "EXPLORE"}
          and all(unknown and v is None or type(v) is str and _MONEY.fullmatch(v) for v in value.values()))
    return dict(value)


def _programmes(value: object) -> dict[str, Any] | None:
    """Shares and simulated results of the two programmes; ideas and their texts are left where they are."""
    if value is None:
        return None
    _need(isinstance(value, dict))
    shares = {k: value[k] for k in ("explore_share", "window_share")}
    _need(all(v is None or type(v) in (int, float) and 0 <= v <= 1 for v in shares.values()))
    return {**_counts({k: value[k] for k in _SHARES}), **shares, "net": _amounts(value["net"]),
            "closed": _counts(value["closed"]), "worst_result": _amounts(value["worst_result"], unknown=True), "left_out": _counts(value["left_out"])}


def run_report(path: Path, snapshot: PaperSnapshot) -> dict[str, Any]:
    """The closed part of a report file of the paper runner, as far as it belongs to this store."""
    try:
        data = agent_ops._strict(agent_ops._read(path))
        _need(isinstance(data, dict) and data["schema"] in REPORT_SCHEMAS)
        head, funnel, claims = data["paper_head"], data["funnel"], data["claims"]
        _need(isinstance(head, dict) and type(head["sequence"]) is int and head["sequence"] > 0 and type(head["event_hash"]) is str
              and isinstance(claims, dict) and len(claims) <= 16 and all(_WORD.fullmatch(k) and type(v) is bool for k, v in claims.items()))
        if head["sequence"] > len(snapshot.events) or snapshot.events[head["sequence"] - 1].event_hash != head["event_hash"]:
            return {"state": "FOREIGN"}
        numbers = {k: v for k, v in funnel.items() if k != "by_class"}
        found = data.get("market_gaps")
        _need(found is None or isinstance(found, dict))
        names = _words({k: data[k] for k in ("snapshot_id", "ledger_head")})
        return {"state": "MATCHES_STORE" if head["sequence"] == len(snapshot.events) else "OLDER_THAN_STORE", "schema": data["schema"],
                "sequence": head["sequence"], **names, "labels": _words(data["labels"]), "claims": dict(claims),
                "funnel": {**_counts(numbers), "by_class": _counts(funnel["by_class"])},
                "market_gaps": None if found is None else {
                    "source_gaps": _counts({"n": found["source_gaps"]})["n"], "added_by_reason": _counts(found["added_by_reason"]),
                    "gapped_assets": len(found["gapped_assets"]), "positions_without_price": len(found["positions_without_price"])},
                "programmes": _programmes(data.get("programmes"))}
    except (agent_ops.AgentOpsUnavailable, PaperUnavailable, KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return {"state": "UNREADABLE"}


def performance(path: Path, report: Path | None = None) -> dict[str, Any]:
    """Recorded course of the simulated account: points, largest fall, gaps and the run report beside it."""
    snapshot = verified_paper(path)
    last = snapshot.events[-1]
    points = thin(snapshot.points)
    return {
        "simulated_paper_only": True, "unit": "pUSD",
        "head": {"sequence": last.sequence, "event_hash": last.event_hash, "event_time_ns": last.event_time_ns,
                 "session_id": snapshot.state.session_id, "verified_at_ns": snapshot.verified_at_ns, "read_at_ns": time.time_ns()},
        "points": points, "point_count": len(snapshot.points), "thinned": len(points) < len(snapshot.points),
        "drawdown": drawdown(snapshot.points), "gaps": gaps(snapshot),
        "run_report": None if report is None else run_report(report, snapshot),
        "run_report_reason": "NOT_CONFIGURED" if report is None else None,
    }
