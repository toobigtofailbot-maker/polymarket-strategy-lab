"""S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 R002/R003: the operator tool of the registered comparison and of the mechanism studies.

CONTROLLED_FIXTURE: synthetic files and prices, the registration of the source that a later package has to make, the finished
ledgers of both arms and the matched receipts of the confirmation. Inventory, digests, views, order of records and refusals
are the real ones. That a real arm can search such a source is not shown here: this release refuses every other revision."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json

import pytest

from src.data_layer.analytical_research import mechanism_evaluators as ME
from src.data_layer.analytical_research import prospective_protocol as PP
from src.data_layer.analytical_research import research_cycle as RC
from src.data_layer.analytical_research import research_optimization as RO
from tests.data_layer.analytical_research import test_mechanism_research as M
from tools.alpha import run_prospective_research as T

FEEDS = ("crypto/books", "sports/books")
POINT = RO.point("0.3", 10)
REAL_REGISTERED = T._registered
FACTS = {"gap_low_cents": -4.0, "gap_cents": -3.0, "priced_signals": 150}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A capture folder with 240 hours of two feeds and a clock that the test moves."""
    clock = {"at": M.at(300)}
    monkeypatch.setattr(T, "_now", lambda: clock["at"])
    monkeypatch.setattr(T, "_release", lambda: "c" * 40)
    monkeypatch.setattr(T, "_registered", lambda: clock.get("registered", M.REGISTERED))
    root = tmp_path / "root"
    for i in range(240):
        for feed in FEEDS:
            path = root / "raw" / "r1" / feed / M.hour(i)[:10] / f"{M.hour(i)[11:]}.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"{feed} {i}".encode())

    def run(capsys, *argv):
        code = T.main([str(a) for a in argv])
        out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert code == (1 if out["status"] == "REFUSED" else 0) and str(tmp_path) not in json.dumps(out)
        return out.get("code") or out
    (tmp_path / "read.json").write_text("[]")
    return type("W", (), {"root": root, "tmp": tmp_path, "clock": clock, "run": staticmethod(run), "inventory": tmp_path / "inventory.json"})


def accrue(world, capsys, at=(130, 245)):
    """The capture runs beside the feed; what is seen for the first time a week later is no fresh evidence."""
    for i in at:
        world.clock["at"] = M.at(i)
        out = _accrue(world, capsys)
    world.clock["at"] = M.at(300)
    return out


def _accrue(world, capsys):
    return world.run(capsys, "accrue", "--root", world.root, "--inventory", world.inventory, "--source-id", "fresh", "--revision", "r1")


def test_accrual_resumes_and_names_what_is_missing(world, capsys):
    last = world.root / "raw/r1" / FEEDS[1] / M.hour(239)[:10] / f"{M.hour(239)[11:]}.parquet"
    kept = last.read_bytes()
    last.rename(last.with_suffix(".part-1"))  # an unfinished download
    sealed = world.root / "raw/r1" / FEEDS[0] / "2026-11-20" / "05.parquet"
    sealed.parent.mkdir()
    sealed.write_bytes(b"never read")
    early = accrue(world, capsys, (130,))
    assert (early["added"], early["not_ended"]) == (130, 110)
    first = accrue(world, capsys, (245,))
    assert (first["added"], first["repeated"], first["incomplete"], first["sealed_not_opened"], first["feeds"]) == (109, 130, 2, 1, 2)
    ready = lambda: world.run(capsys, "readiness", "--inventory", world.inventory, "--read-hours", world.tmp / "read.json")  # noqa: E731
    assert set(ready()["codes"]) == {"CONSECUTIVE_UNREAD_HOURS_MISSING", "RIGHTS_UNRESOLVED", "FEES_UNKNOWN"} and ready()["hours_still_needed"] == 1
    last.with_suffix(".part-1").rename(last)
    before = world.inventory.read_bytes()
    second = accrue(world, capsys, (246,))
    assert (second["added"], second["repeated"], second["hours"]) == (1, 239, 240) and _accrue(world, capsys)["added"] == 0
    assert json.loads(world.inventory.read_bytes())["hours"][:239] == json.loads(before)["hours"]
    last.write_bytes(b"other bytes")
    kept_inventory = world.inventory.read_bytes()
    assert _accrue(world, capsys) == "CAPTURED_HOUR_CHANGED" and world.inventory.read_bytes() == kept_inventory
    last.write_bytes(kept)
    assert world.run(capsys, "accrue", "--root", world.root, "--inventory", world.inventory, "--source-id", "other", "--revision", "r1") == "INVENTORY_OF_ANOTHER_SOURCE"


def test_registered_comparison_from_capture_to_result(world, capsys, monkeypatch):
    run, tmp, study = world.run, world.tmp, world.tmp / "study"
    accrue(world, capsys)
    args = ("--inventory", world.inventory, "--read-hours", tmp / "read.json")
    freeze = lambda: run(capsys, "freeze", *args, "--study", study, "--seed", 3)  # noqa: E731
    assert freeze() == "RIGHTS_UNRESOLVED" and not (study / "plan.json").exists()
    (tmp / "rights.txt").write_text("licence text")
    (tmp / "fees.json").write_text(json.dumps({"rate": "0.02", "exponent": 1, "from": M.hour(0), "to": M.hour(400)}))
    (tmp / "bad.json").write_text(json.dumps({"rate": "free", "exponent": 1, "from": M.hour(0), "to": M.hour(400)}))
    assert run(capsys, "facts", "--inventory", world.inventory, "--fees", tmp / "bad.json") == "PROSPECTIVE_SOURCE_INVALID"
    assert run(capsys, "facts", "--inventory", world.inventory, "--rights-evidence", tmp / "rights.txt", "--fees", tmp / "fees.json")["fees"] == "VERIFIED"
    (tmp / "read.json").write_text(json.dumps([M.hour(200)]))
    real, world.clock["registered"] = REAL_REGISTERED(), REAL_REGISTERED()
    (tmp / "none.json").write_text("[]")
    blocked = run(capsys, "readiness", "--inventory", world.inventory, "--read-hours", tmp / "none.json")
    assert real["dates"] == list(RO.DATES) and (blocked["status"], blocked["codes"]) == ("BLOCKED", ["EVALUATOR_NOT_REGISTERED_FOR_THIS_SOURCE"])
    del world.clock["registered"]
    assert freeze() == "CONSECUTIVE_UNREAD_HOURS_MISSING"  # an hour somebody read is not fresh
    (tmp / "read.json").write_text("[]")
    assert freeze()["search_hours"] == 120 and freeze() == "INVENTORY_ALREADY_FROZEN"
    assert run(capsys, "freeze", *args, "--study", tmp / "second", "--seed", 4) == "INVENTORY_ALREADY_FROZEN" and not (tmp / "second").exists()

    # The search view has exactly the first 120 hours. The other part needs both choices and the recorded opening.
    view = lambda part, out: run(capsys, "view", "--root", world.root, "--study", study, "--out", out, "--part", part)  # noqa: E731
    search, confirm = tmp / "search", tmp / "confirm"
    assert view("search", search)["files"] == 240 and view("search", search) == "OUTPUT_EXISTS"
    seen = {p.relative_to(search).as_posix() for p in search.rglob("*") if p.is_file()}
    assert not any(M.hour(i)[:10] in name and name.endswith(f"/{M.hour(i)[11:]}.parquet") for i in range(120, 240) for name in seen)
    assert view("confirmation", confirm) == "STUDY_RECORD_MISSING" and not confirm.exists()

    # Each arm's finished ledger. Its studies must have read this view and nothing else.
    from tools.deployment import run_research_cycle as RT
    plan_sha256 = lambda folder: hashlib.sha256((folder / "receipts/ACQUISITION_PLAN.json").read_bytes()).hexdigest()  # noqa: E731
    points = {"BASELINE": POINT, "ADAPTIVE": RO.point("0.7", 60)}

    def arm(name, **changes):
        state = {"rules": RC.RULES_V3, "selection": {"schema_id": "x", **PP.RULES["arms"][name]}, "open_start": None, "trials": {name: {}}, "starts_total": 24, **changes}
        folder = tmp / name / "trials" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "out.json").write_text(json.dumps({"plan_sha256": changes.get("read", plan_sha256(search))}))
        monkeypatch.setattr(RT, "_verified_records", lambda: (type("L", (), {"last": b"x"}), state))
        monkeypatch.setattr(RC, "studies", lambda s: [{"trial_id": name, "point": points[name], "facts": FACTS}])
        return run(capsys, "nominate", "--study", study, "--arm", name, "--state-root", tmp / name, "--view", search, "--cpu-seconds", 60)
    assert arm("BASELINE", read="0" * 64) == "STUDY_READ_ANOTHER_SOURCE" and arm("BASELINE", rules=RC.RULES_V4) == arm("BASELINE", open_start=3) == "ARM_NOT_AS_REGISTERED"
    assert arm("BASELINE", selection={**PP.RULES["arms"]["ADAPTIVE"]}) == "ARM_NOT_AS_REGISTERED"
    world.clock["at"] = M.at(310)
    assert arm("BASELINE")["nominated"] is True and run(capsys, "open", "--study", study, "--inventory", world.inventory) == "STUDY_RECORD_MISSING"
    assert arm("ADAPTIVE")["nominated"] is True and arm("ADAPTIVE") == "OUTPUT_EXISTS"  # a choice is made once
    world.clock["at"] = M.at(320)
    assert run(capsys, "open", "--study", study, "--inventory", world.inventory)["opened_hours"] == 120
    assert view("confirmation", confirm)["hours"] == 120

    # One matched receipt per nominated point, over the opened hours only.
    def receipt(name, gross, folder=confirm):
        path = tmp / f"{name}.json"
        path.write_text(json.dumps({"plan_sha256": plan_sha256(folder), "study": {**points[name], "arms": [points[name]]}}))
        first = int((M.START - M.timedelta(0)).timestamp()) // 3600
        path.with_name(f"{name}.paired.json").write_text(json.dumps({"plan_sha256": plan_sha256(folder), "report_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                                                     "hours": [[first + i, 1, "0.1", gross] for i in range(120, 240)], "population": {"unpriced_entry": 0, "unpriced_exit": 0}}))
        return path
    conclude = lambda *paths: run(capsys, "conclude", "--study", study, "--view", confirm, *(a for p in paths for a in ("--report", p)))  # noqa: E731
    assert conclude(receipt("BASELINE", "0.01")) == "OPENING_INVALID" and conclude(receipt("BASELINE", "0.01", search), receipt("ADAPTIVE", "0.05")) == "STUDY_READ_ANOTHER_SOURCE"
    # A point that nobody nominated, and one that is reported twice
    points["OTHER"] = RO.point("0.5", 120)
    assert conclude(receipt("OTHER", "0.05")) == conclude(receipt("BASELINE", "0.01"), receipt("BASELINE", "0.01")) == "POINT_NOT_NOMINATED"
    done = conclude(receipt("BASELINE", "0.01"), receipt("ADAPTIVE", "0.05"))
    assert done["arms"] == {"BASELINE": "NOT_CONFIRMED", "ADAPTIVE": "SURVIVED"}
    result = json.loads((study / "result.json").read_bytes())
    assert result["changes_live_limits"] is False and result["reported"]["ADAPTIVE"] | {"drawdown_cents": 0} == {
        "starts": 24, "points_measured": 1, "cpu_seconds": 60, "priced": 120, "unpriced": 0, "drawdown_cents": 0, "worst_hour_cents": 3.0, "turnover_usdc": 24000, "capacity": "DISPLAYED_LEVELS_FOR_100_USDC_ONLY"}
    assert conclude(receipt("BASELINE", "0.5"), receipt("ADAPTIVE", "0.5")) == "OUTPUT_EXISTS"
    # A changed evaluator cannot continue a frozen study, and changed bytes of the source are never shown.
    monkeypatch.setattr(T, "evaluator_sha256", lambda: "0" * 64)
    assert view("search", tmp / "again") == "EVALUATOR_CHANGED"
    monkeypatch.undo()
    monkeypatch.setattr(T, "_release", lambda: "d" * 40)
    assert view("search", tmp / "again") == "EVALUATOR_CHANGED"  # another release may differ in any file
    monkeypatch.setattr(T, "_release", lambda: "c" * 40)
    next((world.root / "raw/r1" / FEEDS[0] / M.hour(3)[:10]).glob("03.parquet")).write_bytes(b"changed")
    assert view("search", tmp / "again") == "SOURCE_ALTERED"


def test_mechanism_study_command(tmp_path, capsys):
    def study(value, name="a", **changes):
        raw = value if type(value) is bytes else json.dumps(value).encode()
        (tmp_path / "observations.json").write_bytes(raw)
        protocol = json.dumps({"schema_id": ME.PROTOCOL_SCHEMA, "card_id": "1" * 64, "trial_id": "2" * 64, "mechanism": ME.LINKED, "points_sha256": ME.points_sha256(ME.LINKED), "source_sha256": "3" * 64, **changes}).encode()
        (tmp_path / "protocol.json").write_bytes(protocol)
        code = T.main(["mechanism-study", "--observations", str(tmp_path / "observations.json"), "--protocol", str(tmp_path / "protocol.json"), "--protocol-sha256",
                       "0" * 64 if name == "digest" else hashlib.sha256(protocol).hexdigest(), "--out", str(tmp_path / f"{name}.json")])
        out = json.loads(capsys.readouterr().out)
        assert (code == 1) == (out["status"] == "REFUSED")
        return out.get("code") or out
    good = M.linked(hours=2)
    done = study(good)
    assert done["out_sha256"] == hashlib.sha256((tmp_path / "a.json").read_bytes()).hexdigest() and done["priced"] == 2 and study(good) == "OUTPUT_EXISTS"
    assert study(good, "digest") == "PROTOCOL_DIGEST_MISMATCH" and study(good, "b", points_sha256="0" * 64) == study(good, "b", mechanism="X") == study(good, "b", extra=1) == "PROTOCOL_INVALID"
    assert study(b"{", "b") == study(M.wallet(hours=1), "b") == study([], "b") == "OBSERVATIONS_INVALID" and study(dict(good, capture="BACKFILLED"), "b") == "BACKFILLED_OBSERVATIONS"
    sealed = int(datetime(2026, 11, 20, tzinfo=timezone.utc).timestamp()) // 3600
    assert study(M.linked(hours=2, first=sealed + 23), "b") == study(M.linked(hours=2, first=sealed - 1), "b") == "SEALED_PERIOD"
    assert study(M.linked(hours=1, first=sealed - 1), "c")["priced"] == 1
    assert not (tmp_path / "b.json").exists()


def test_complement_observations_from_development_books(tmp_path):
    """The adapter on the native HF-L2 fixture: both tokens of the binary market, books only where a closed point can look."""
    from tests.deployment.test_research_cycle import _hf_source
    root = _hf_source(tmp_path)
    value = T.complement_observations(root, ["2026-11-18T00"], None)
    assert ME.check_observations(value) and [len(f["legs"]) for f in value["families"]] == [2, 2] and {b["leg"] for b in value["books"]} == {x for f in value["families"] for x in f["legs"]}
    assert all(b["event_ms"] <= b["received_ms"] for b in value["books"]) and set(value["fees"].values()) == {None}
    found = ME.result(ME.study(value, trial_id=M.D, protocol_sha256=M.D, observations_sha256=M.D), M.D, ME.LINKED, 0, M.D)
    assert ME.outcome(found) == ("NOT_TESTABLE", ["FEE_UNKNOWN"])
    for hours, code in ((["2026-11-20T00"], "HOURS_NOT_DEVELOPMENT_DATA"), (["2026-11-18T00", "2026-11-18T02"], "HOURS_NOT_CONSECUTIVE")):
        with pytest.raises(RO.CycleStop, match=code):
            T.complement_observations(root, hours, None)
