"""S10-CAP-FINAL-CONTROL-CENTER-01 R003-R006: the verified view of one paper store. Every price here is invented."""
from __future__ import annotations

import asyncio
import contextlib
from decimal import Decimal
import io
import json
import os
import random
import shutil
import sqlite3
import threading
import time

import pytest

import src.operator_cockpit as cockpit
from src import operator_cockpit_paper as paper
from src.paper_trading import PaperEngine, PaperStore, engine
from src.paper_trading.accounting import mark_account
from tests.test_operator_cockpit import _asgi_call, _experiment_store, _get, _market_store, _paper_store
from tests.tools.alpha import test_paper_forward as runs

UNAVAILABLE = (503, {"error": {"code": "SOURCE_UNAVAILABLE"}})


@pytest.fixture
def checks(monkeypatch):
    """The number of full checks since the start of the test, with an empty memory at the start."""
    counted, real = [], paper._full_check
    monkeypatch.setattr(paper, "_kept", None)
    monkeypatch.setattr(paper, "_failed", None)
    monkeypatch.setattr(paper, "_full_check", lambda connection: counted.append(1) or real(connection))
    return counted


@pytest.fixture(scope="module")
def gapped(tmp_path_factory):
    """A real run of the paper runner: standard and uncertain entries, a source gap, books that nobody can trade on."""
    tmp_path = tmp_path_factory.mktemp("gapped")
    rows, events = runs.tape("SSSSE")
    m = runs.MARKETS
    events += [*(runs.quote(60, market=x) for x in m[:5]), runs.quote("60.5", *runs.CASES["LOCKED"], market=m[0]), runs.quote("60.6", [], runs.ASK, market=m[3]),
               runs.gap(m[1], "60.7"), *(runs.quote(62, market=x) for x in m[:3])]
    events.sort(key=lambda e: e["receive_time_ns"])
    case = runs.Case2(tmp_path, "gap", runs.wide())
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        code = runs.forward.main(case.argv(rows, events))
    result = json.loads(said.getvalue())
    assert code == 0, result
    report = case.run_dir / "report.json"
    report.write_bytes(json.dumps(result["report"]).encode())
    return case, report, result["report"]


def _change(path, *sql) -> None:
    connection = sqlite3.connect(path)
    for statement in sql:
        connection.execute(statement)
    connection.commit()
    connection.close()


# ------------------------------------------------------------------ R003

def test_an_unchanged_store_is_checked_once_and_every_other_one_again(tmp_path, checks, monkeypatch) -> None:
    store = _paper_store(tmp_path)
    first = paper.verified_paper(store)
    assert paper.verified_paper(store) is first and len(checks) == 1
    # Age: at five minutes it is still good, after that and when the clock goes back it is not.
    now = paper._monotonic()
    for ahead, count in ((299, 1), (301, 2), (-5, 3)):
        monkeypatch.setattr(paper, "_monotonic", lambda ahead=ahead: now + ahead)
        paper.verified_paper(store)
        assert len(checks) == count, ahead
    monkeypatch.setattr(paper, "_monotonic", time.monotonic)
    paper.verified_paper(store)
    done = len(checks)
    # A touched, a copied over and a grown store are checked again; so is one with a file of a write beside it.
    os.utime(store, ns=(1, 1))
    paper.verified_paper(store)
    copy = tmp_path / "other.sqlite3"
    shutil.copy2(store, copy)
    os.replace(copy, store)
    paper.verified_paper(store)
    assert len(checks) == done + 2
    with PaperStore(store) as writable:
        PaperEngine.open(writable).process_market_event(engine.PaperMarketEvent(
            "BOOK", "market:a", "asset:a", 101, 102, "cockpit:book:102", (("0.49", "2"),), (("0.51", "2"),)))
    grown = paper.verified_paper(store)
    assert len(checks) == done + 3 and len(grown.events) == len(first.events) + 1
    second = tmp_path / "second.sqlite3"
    shutil.copy2(store, second)
    assert paper.verified_paper(second).state == grown.state and len(checks) == done + 4  # one path is kept, not two


@pytest.mark.parametrize("damage", (
    "UPDATE paper_journal SET event_hash='0' WHERE sequence=1",
    "UPDATE paper_journal SET event_time_ns=event_time_ns+1 WHERE sequence=2",
    "UPDATE paper_checkpoint SET state_hash='0'",
    "UPDATE paper_checkpoint SET last_sequence=last_sequence-1",
    "DELETE FROM paper_checkpoint",
    "DELETE FROM paper_journal WHERE sequence=1",
    "PRAGMA user_version=99",
    "PRAGMA application_id=5",
    "ALTER TABLE paper_journal ADD COLUMN extra",
))
def test_a_damaged_store_never_answers_from_an_earlier_check(tmp_path, checks, damage) -> None:
    store = _paper_store(tmp_path)
    app = cockpit.create_app(cockpit.CockpitConfig(None, None, store))
    assert _get(app, "/api/paper/summary")[0] == 200
    good = store.read_bytes()
    connection = sqlite3.connect(store)
    for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
        connection.execute(f"DROP TRIGGER {name}")
    connection.commit()
    connection.close()
    assert _get(app, "/api/paper/summary")[0] == 200  # the triggers alone are no damage
    _change(store, damage)
    for route in ("summary", "orders", "fills", "positions", "risk", "audit", "performance"):
        assert _get(app, f"/api/paper/{route}") == UNAVAILABLE, route
    assert paper._kept is None
    store.write_bytes(good)
    assert _get(app, "/api/paper/summary")[0] == 200


@pytest.mark.parametrize("forge", ("previous", "state"))
def test_a_store_with_right_hashes_and_a_wrong_course_is_refused(tmp_path, checks, forge) -> None:
    """The last event is written anew with hashes that fit it, once after another event and once with cash that no event gave."""
    import hashlib
    store = _paper_store(tmp_path)
    connection = sqlite3.connect(store)
    connection.row_factory = sqlite3.Row
    for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
        connection.execute(f"DROP TRIGGER {name}")
    last = connection.execute("SELECT * FROM paper_journal ORDER BY sequence DESC LIMIT 1").fetchone()
    payload, previous = json.loads(last["payload_json"]), last["previous_event_hash"]
    if forge == "previous":
        previous = "f" * 64
    else:
        payload["state_after"]["account"]["cash"] = "123456"
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    state = json.dumps(payload["state_after"], sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    new = PaperStore._event_hash(last["sequence"], last["event_id"], last["event_type"], last["event_time_ns"], text, previous)
    connection.execute("UPDATE paper_journal SET payload_json=?, previous_event_hash=?, event_hash=? WHERE sequence=?", (text, previous, new, last["sequence"]))
    connection.execute("UPDATE paper_checkpoint SET state_json=?, state_hash=?, last_event_hash=?", (state, hashlib.sha256(state.encode()).hexdigest(), new))
    connection.commit()
    connection.close()
    with pytest.raises(paper.PaperUnavailable):
        paper.verified_paper(store)


def test_a_store_that_changes_during_its_check_is_not_kept(tmp_path, checks, monkeypatch) -> None:
    store = _paper_store(tmp_path)
    real = paper._full_check

    def touched(connection):
        result = real(connection)
        os.utime(store, ns=(5, 5))
        return result

    monkeypatch.setattr(paper, "_full_check", touched)
    paper.verified_paper(store)
    assert paper._kept is None
    monkeypatch.setattr(paper, "_full_check", real)
    paper.verified_paper(store)
    assert len(checks) == 2 and paper._kept is not None
    store.unlink()
    with pytest.raises(paper.PaperUnavailable):
        paper.verified_paper(store)
    assert paper._kept is None


def test_requests_at_the_same_time_share_one_check(tmp_path, checks) -> None:
    store, got = _paper_store(tmp_path), []
    threads = [threading.Thread(target=lambda: got.append(paper.verified_paper(store))) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(checks) == 1 and len(got) == 8 and all(found is got[0] for found in got)


def test_requests_that_wait_for_a_failing_check_take_its_failure(tmp_path, monkeypatch) -> None:
    store, begun, go_on, said = _paper_store(tmp_path), threading.Event(), threading.Event(), []
    monkeypatch.setattr(paper, "_kept", None)
    monkeypatch.setattr(paper, "_failed", None)
    checks = []

    def broken(connection):
        checks.append(1)
        begun.set()
        assert go_on.wait(20)
        raise ValueError("damaged")

    def ask() -> None:
        try:
            paper.verified_paper(store)
        except paper.PaperUnavailable:
            said.append("UNAVAILABLE")

    monkeypatch.setattr(paper, "_full_check", broken)
    came, lock = [], threading.Lock()

    class Door:
        def __enter__(self) -> None:
            came.append(1)
            lock.acquire()

        def __exit__(self, *_error) -> None:
            lock.release()

    monkeypatch.setattr(paper, "_LOCK", Door())
    monkeypatch.setattr(paper, "_monotonic", lambda: 5.0)  # a coarse clock gives the same time to many requests
    threads = [threading.Thread(target=ask) for _ in range(6)]
    threads[0].start()
    assert begun.wait(20)
    for thread in threads[1:]:
        thread.start()
    until = time.monotonic() + 20
    while len(came) < 6 and time.monotonic() < until:
        time.sleep(0.001)
    go_on.set()
    for thread in threads:
        thread.join()
    assert said == ["UNAVAILABLE"] * 6 and len(checks) == 1
    ask()  # a later request checks again
    assert len(checks) == 2 and len(said) == 7


# ------------------------------------------------------------------ R004

def _replayed(run) -> list[tuple]:
    """Cash and results after each event, from a new replay of the journal up to that event."""
    with PaperStore(run) as store:
        events = store.events()
    states = [engine._replay_journal(events[:n]) for n in range(1, len(events) + 1)]
    rows = []
    for event, state in zip(events, states):
        marked = mark_account(state.account, engine.valid_marks(state))
        rows.append((event.sequence, event.event_time_ns, state.account.cash, state.account.realized_pnl, marked["unrealized_pnl"], marked["equity"]))
    return rows


def test_performance_equals_an_independent_replay_and_keeps_its_gaps(gapped) -> None:
    case, _report, _ = gapped
    store = case.run_dir / runs.forward.PAPER
    app = cockpit.create_app(cockpit.CockpitConfig(None, None, store))
    status, body = _get(app, "/api/paper/performance")
    assert status == 200 and body["simulated_paper_only"] is True and body["unit"] == "pUSD" and body["thinned"] is False
    expected = []
    replayed = _replayed(store)
    for row in replayed:
        if not expected or row is replayed[-1] or row[2:] != expected[-1][2:]:
            expected.append(row)
    keys = ("sequence", "time_ns", "cash", "realized", "unrealized", "equity")
    assert [tuple(p[k] for k in keys) for p in body["points"]] == expected and body["point_count"] == len(expected)
    unknown = [p for p in body["points"] if p["equity"] is None]
    assert unknown and all(p["unrealized"] is None and p["reason"] == "HELD_POSITION_WITHOUT_PRICE" for p in unknown)
    assert all(p["reason"] is None for p in body["points"] if p["equity"] is not None)
    known, top, fall = [Decimal(p["equity"]) for p in body["points"] if p["equity"] is not None], Decimal(0), Decimal(0)
    for value in known:
        top = max(top, value)
        fall = max(fall, top - value)
    drawdown = body["drawdown"]
    assert Decimal(drawdown["amount"]) == fall and drawdown["state"] == "LOWER_BOUND"
    assert (drawdown["known_points"], drawdown["unknown_points"]) == (len(known), len(unknown))
    assert body["head"]["sequence"] == replayed[-1][0] and body["run_report"] is None and body["run_report_reason"] == "NOT_CONFIGURED"
    assert _get(app, "/api/paper/performance?limit=1") == (400, {"error": {"code": "INVALID_INPUT"}})
    # The summary, the last point and the native engine agree.
    summary = _get(app, "/api/paper/summary")[1]
    assert (summary["equity"], summary["realized_pnl"], summary["unrealized_pnl"]) == (body["points"][-1]["equity"], body["points"][-1]["realized"], body["points"][-1]["unrealized"])


def _line(values) -> tuple:
    return tuple({"sequence": n, "time_ns": n, "cash": "1", "realized": "0", "unrealized": v and "0", "equity": v, "reason": None if v else paper.NO_PRICE}
                 for n, v in enumerate(values, 1))


def test_thinning_and_drawdown_hide_no_unknown_point() -> None:
    draw = random.Random(7)
    for size in (0, 1, 1999, 2000, 2001, 4000, 5003):
        values = [None if draw.random() < 0.004 else str(draw.randint(1, 10**6)) for _ in range(size)]
        points = _line(values)
        kept = paper.thin(points)
        assert len(kept) == min(size, 2000)
        if size:
            assert kept[-1]["sequence"] == points[-1]["sequence"]
        before = 0
        for point in kept:
            run = values[before:point["sequence"]]
            assert (point["equity"] is None) == (None in run) and (point["equity"] is None or point["equity"] == run[-1])
            assert point["reason"] == (paper.NO_PRICE if None in run else None) and (point["equity"] is None) == (point["unrealized"] is None)
            before = point["sequence"]
        if size > 2000:
            sizes = [b["sequence"] - a["sequence"] for a, b in zip(kept, kept[1:])]
            assert max(sizes) - min(sizes) <= 1
        assert all(p["equity"] == v for p, v in zip(points, values))  # the points themselves stay
    assert paper.drawdown(_line([None, None])) is None and paper.drawdown(()) is None
    assert paper.drawdown(_line(["100", "80", "120", "90"])) == {"state": "COMPLETE", "amount": "30", "share": "0.25000000", "known_points": 4, "unknown_points": 0}
    assert paper.drawdown(_line(["100", "80", "200", "190"]))["share"] == "0.20000000"  # of the high that it fell from, not of a later one
    assert paper.drawdown(_line(["1000000", "999999.9"]))["share"] == "0.00000010"
    assert paper.drawdown(_line(["100", None, "110"])) == {"state": "LOWER_BOUND", "amount": "0", "share": "0.00000000", "known_points": 2, "unknown_points": 1}
    assert paper.drawdown(_line(["0", "-5"]))["share"] is None and paper.drawdown(_line(["0", "-5"]))["amount"] == "5"


# ------------------------------------------------------------------ R005

def test_gaps_and_report_agree_with_the_native_runner(gapped, tmp_path) -> None:
    case, report, native = gapped
    store = case.run_dir / runs.forward.PAPER
    assert (paper.GAP_RULE, paper.ADDED, paper.GAP_REASONS) == (runs.forward.GAP_RULE, runs.forward.ADDED, tuple(runs.forward.GAP_REASONS))
    assert set(paper.REPORT_SCHEMAS) == {runs.forward.REPORT_SCHEMA, runs.forward.REPORT_SCHEMA_V2, runs.forward.REPORT_SCHEMA_V3, runs.forward.REPORT_SCHEMA_V4}
    app = cockpit.create_app(cockpit.CockpitConfig(None, None, store, paper_report_path=report))
    body = _get(app, "/api/paper/performance")[1]
    gaps, found = body["gaps"], body["run_report"]
    assert {k: gaps[k] for k in native["market_gaps"]} == native["market_gaps"]
    assert gaps["source_gaps"] == 1 and sum(gaps["added_by_reason"].values()) >= 2 and gaps["orders_blocked"] is True
    assert found["state"] == "MATCHES_STORE" and body["run_report_reason"] is None
    assert found["programmes"] == {k: native["programmes"][k] for k in found["programmes"]}
    assert set(found["programmes"]) == {"entries", "explore_entries", "target_percent", "upper_percent", "explore_share", "window_share", "shortfall", "net", "closed", "worst_result", "left_out"}
    assert found["programmes"]["target_percent"] != found["programmes"]["explore_share"]  # the wish and what came of it are two values
    assert found["funnel"] == native["funnel"] and found["labels"] == native["labels"] and found["claims"] == native["claims"] and found["ledger_head"] == native["ledger_head"]
    assert "ideas" not in json.dumps(found) and "Synthetic claim" not in json.dumps(body)

    def told(**changes) -> dict:
        path = tmp_path / "report.json"
        path.write_bytes(json.dumps({**native, **changes}).encode())
        return paper.run_report(path, paper.verified_paper(store))

    snapshot = paper.verified_paper(store)
    earlier = snapshot.events[4]
    assert told(paper_head=dict(event_hash=earlier.event_hash, sequence=5))["state"] == "OLDER_THAN_STORE"
    for head in (dict(event_hash="0" * 64, sequence=len(snapshot.events)), dict(event_hash=earlier.event_hash, sequence=6), dict(event_hash=earlier.event_hash, sequence=len(snapshot.events) + 1)):
        assert told(paper_head=head) == {"state": "FOREIGN"}
    for bad in (dict(schema="x"), dict(paper_head=None), dict(paper_head=dict(event_hash=earlier.event_hash, sequence=True)), dict(labels={"a": "<script>"}), dict(funnel=[]),
                dict(claims={"real_money": 1}), dict(programmes={}), dict(programmes=dict(native["programmes"], net=dict(STANDARD=None, EXPLORE="0"))), dict(market_gaps=5),
                dict(programmes=dict(native["programmes"], explore_share=2))):
        assert told(**bad) == {"state": "UNREADABLE"}, bad
    assert told(programmes=None)["programmes"] is None and paper.run_report(tmp_path / "missing.json", snapshot) == {"state": "UNREADABLE"}
    (tmp_path / "big.json").write_bytes(b" " * (1 << 21))
    assert paper.run_report(tmp_path / "big.json", snapshot) == {"state": "UNREADABLE"}


def test_a_lineage_that_only_looks_like_an_added_gap_is_not_counted(gapped) -> None:
    case, _report, _ = gapped
    snapshot = paper.verified_paper(case.run_dir / runs.forward.PAPER)
    from dataclasses import replace

    for lineage in ("book-gap-v1:", "book-gap-v1:LOCKED", "book-gap-v1:LOCKED:SNAPSHOT:", "book-gap-v1:OTHER:SNAPSHOT:x", "book-gap-v1:LOCKED:NOW:x"):
        with pytest.raises(paper.PaperUnavailable):
            paper.gaps(replace(snapshot, gap_lineages=(lineage,)))
    plain = paper.gaps(replace(snapshot, gap_lineages=("synthetic:gap", "xbook-gap-v1:LOCKED:SNAPSHOT:x")))
    assert plain["source_gaps"] == 2 and plain["rule"] is None and not any(plain["added_by_reason"].values())


# ------------------------------------------------------------------ R006

def test_a_slow_check_does_not_hold_other_reads(tmp_path, monkeypatch) -> None:
    store, market = _paper_store(tmp_path), _market_store(tmp_path)
    app = cockpit.create_app(cockpit.CockpitConfig(market, _experiment_store(tmp_path), store))
    before = {path: path.read_bytes() for path in (store, market)}
    entered, go_on, real = threading.Event(), threading.Event(), paper._full_check

    def held(connection):
        entered.set()
        assert go_on.wait(30)
        return real(connection)

    monkeypatch.setattr(paper, "_kept", None)
    monkeypatch.setattr(paper, "_full_check", held)

    async def both() -> tuple:
        slow = asyncio.create_task(_asgi_call(app, "/api/paper/summary"))
        while not entered.is_set():
            await asyncio.sleep(0.01)
        try:
            others = [await asyncio.wait_for(_asgi_call(app, path), 10) for path in ("/api/stream/status", "/api/market-truth/recent")]
            waiting = not slow.done()
        finally:
            go_on.set()
        return others, waiting, await slow

    others, waiting, slow = asyncio.run(both())
    assert waiting and [status for status, _body in others] == [200, 200] and slow[0] == 200
    assert {path: path.read_bytes() for path in before} == before
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith("paper")) == ["paper.sqlite3"]
