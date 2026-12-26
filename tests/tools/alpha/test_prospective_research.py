"""S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 R002/R003: the operator tool of the registered comparison and of the mechanism studies.

CONTROLLED_FIXTURE: synthetic files and prices, the registration of the source that a later package has to make, the finished
ledgers of both arms and, in the long test, the figures of the evaluator. Inventory, digests, views, order of records and
refusals are the real ones, and one test runs the real evaluator on its native fixture. That a real arm can search such a source is not shown here: this release refuses every other revision."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os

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


def _accrue(world, capsys, feeds=FEEDS, **changes):
    args = {"source-id": "fresh", "revision": "r1", "inventory": world.inventory, **changes}
    return world.run(capsys, "accrue", "--root", world.root, *(x for k, v in args.items() for x in (f"--{k}", v)), *(x for f in feeds for x in ("--feed", f)))


def owner(world, kind, **changes):
    """An owner record and its document, as the arguments of ``facts``."""
    name = kind.lower()
    document, record = world.tmp / f"{name}.txt", world.tmp / f"{name}.json"
    document.write_text(f"{name} document")
    value = {"schema_id": PP.OWNER_SCHEMA, "kind": kind, "decision": PP.DECISIONS[kind], "record_id": f"{name}-1", "approver": "owner", "source_id": "fresh", "revision": "r1", "statement": "decided on this document",
             "document_sha256": hashlib.sha256(document.read_bytes()).hexdigest(), "decided_at": M.at(1), **({"rate": "0.02", "exponent": 1, "from": M.hour(0), "to": M.hour(400)} if kind == "FEES" else {}), **changes}
    record.write_text(json.dumps(value))
    return ("--inventory", world.inventory, f"--{name}-record", record, f"--{name}-document", document)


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
    assert _accrue(world, capsys, **{"source-id": "other"}) == "INVENTORY_OF_ANOTHER_SOURCE"
    # A feed that never arrived is a gap and not a smaller source; one that nobody declared is counted and not taken.
    assert _accrue(world, capsys, feeds=FEEDS[:1]) == "FEEDS_CHANGED" and _accrue(world, capsys, feeds=())["repeated"] == 240
    short = _accrue(world, capsys, feeds=(*FEEDS, "politics/books"), inventory=world.tmp / "three.json")
    assert (short["added"], short["feeds"], short["hours_still_needed"] if "hours_still_needed" in short else 240) == (0, 3, 240) and short["incomplete"] >= 240
    one = _accrue(world, capsys, feeds=FEEDS[:1], inventory=world.tmp / "one.json")
    assert (one["added"], one["undeclared_feeds"]) == (240, 1) and _accrue(world, capsys, feeds=(), inventory=world.tmp / "zero.json") == "PROSPECTIVE_SOURCE_INVALID"
    twin = last.with_suffix(".json")
    twin.write_bytes(b"second file of one hour")
    assert _accrue(world, capsys) == "HOUR_HELD_TWICE"


def test_inventory_edited_by_hand_refuses(world, capsys):
    """First-seen times decide what is fresh, so only the bytes that the tool wrote last count."""
    accrue(world, capsys)
    ready = lambda: world.run(capsys, "readiness", "--inventory", world.inventory, "--read-hours", world.tmp / "read.json")  # noqa: E731
    kept, log = world.inventory.read_bytes(), world.inventory.with_name("inventory.json.log")
    chain = json.loads(log.read_bytes())
    assert [e["inventory_sha256"] for e in chain][-1] == hashlib.sha256(kept).hexdigest() and chain[0]["previous_sha256"] is None and len(chain) == 3
    late = json.loads(kept)
    late["hours"][0]["first_seen"] = M.at(200)
    world.inventory.write_text(json.dumps(late))
    assert ready() == _accrue(world, capsys) == "INVENTORY_ALTERED"
    world.inventory.write_bytes(kept)
    for broken in ([], chain[1:], [chain[0], {**chain[1], "previous_sha256": "0" * 64}], chain[::-1], [{**chain[0], "at": M.at(999)}, chain[1]], [{**chain[0], "facts": 1}, *chain[1:]]):
        log.write_text(json.dumps(broken))
        assert ready() == "INVENTORY_LOG_INVALID"
    log.unlink()
    assert ready() == "INVENTORY_LOG_MISSING"
    # Interrupted between the log and the inventory: only the capture itself goes on from the older state.
    log.write_text(json.dumps([*chain, {"at": M.at(250), "facts": False, "previous_sha256": chain[-1]["inventory_sha256"], "inventory_sha256": "e" * 64}]))
    assert ready() == world.run(capsys, "facts", *owner(world, "RIGHTS")) == "INVENTORY_ALTERED"
    assert _accrue(world, capsys)["repeated"] == 240 and ready()["held_hours"] == 240
    # A copy from before a withdrawal does not bring the rights back; only the withdrawal itself can be repeated.
    assert world.run(capsys, "facts", *owner(world, "RIGHTS"))["rights"] == "RESOLVED"
    before, withdrawn = world.inventory.read_bytes(), owner(world, "RIGHTS", decision="WITHDRAWN", decided_at=M.at(251))
    assert world.run(capsys, "facts", *withdrawn)["rights"] == "UNKNOWN"
    after = world.inventory.read_bytes()
    world.inventory.write_bytes(before)
    assert ready() == _accrue(world, capsys) == world.run(capsys, "facts", *owner(world, "FEES")) == "INVENTORY_ALTERED"
    withdrawn = owner(world, "RIGHTS", decision="WITHDRAWN", decided_at=M.at(251))
    assert world.run(capsys, "facts", *withdrawn)["rights"] == "UNKNOWN" and world.inventory.read_bytes() == after and _accrue(world, capsys)["repeated"] == 240
    world.inventory.unlink()
    assert _accrue(world, capsys) == "INVENTORY_MISSING"  # a lost inventory does not start again with new first-seen times
    # Lost before the first hour was in it: only the same declaration goes on, never one with fewer feeds.
    log.write_text(json.dumps(chain[:1]))
    assert _accrue(world, capsys, feeds=FEEDS[:1]) == "INVENTORY_MISSING" and not world.inventory.exists()
    assert _accrue(world, capsys)["added"] == 240 and json.loads(world.inventory.read_bytes())["feeds"] == sorted(FEEDS)


def test_registered_comparison_from_capture_to_result(world, capsys, monkeypatch):
    run, tmp, study = world.run, world.tmp, world.tmp / "study"
    accrue(world, capsys)
    args = ("--inventory", world.inventory, "--read-hours", tmp / "read.json")
    freeze = lambda: run(capsys, "freeze", *args, "--study", study, "--seed", 3)  # noqa: E731
    assert freeze() == "RIGHTS_UNRESOLVED" and not (study / "plan.json").exists()
    facts = lambda *a: run(capsys, "facts", *a)  # noqa: E731
    assert facts(*owner(world, "FEES", rate="free")) == "PROSPECTIVE_SOURCE_INVALID" and facts(*owner(world, "FEES", source_id="other")) == "OWNER_RECORD_OF_ANOTHER_SOURCE"
    assert facts(*owner(world, "RIGHTS")[:4]) == "RECORD_AND_DOCUMENT_REQUIRED"
    assert facts(*owner(world, "RIGHTS", document_sha256="0" * 64)) == "OWNER_RECORD_OF_ANOTHER_DOCUMENT"
    assert facts(*owner(world, "RIGHTS"))["fees"] == "UNKNOWN" and facts(*owner(world, "FEES"))["fees"] == "VERIFIED"
    (tmp / "read.json").write_text(json.dumps([M.hour(200)]))
    real, world.clock["registered"] = REAL_REGISTERED(), REAL_REGISTERED()
    (tmp / "none.json").write_text("[]")
    assert facts(*owner(world, "RIGHTS", decision="RESEARCH_USE_DENIED", decided_at=M.at(2)))["rights"] == "UNKNOWN" and freeze() == "RIGHTS_UNRESOLVED"
    assert facts(*owner(world, "RIGHTS")) == "OWNER_RECORD_NOT_LATER" and facts(*owner(world, "RIGHTS", decided_at=M.at(3)))["rights"] == "RESOLVED"
    blocked = run(capsys, "readiness", "--inventory", world.inventory, "--read-hours", tmp / "none.json")
    assert real["dates"] == list(RO.DATES) and (blocked["status"], blocked["codes"]) == ("BLOCKED", ["EVALUATOR_NOT_REGISTERED_FOR_THIS_SOURCE"])
    del world.clock["registered"]
    assert freeze() == "CONSECUTIVE_UNREAD_HOURS_MISSING"  # an hour somebody read is not fresh
    (tmp / "read.json").write_text("[]")
    # Interrupted between the marker and the plan: the same call ends with the plan it had, no other folder and no other seed.
    write = T._write_new

    def stopped(path, value):
        if path.name == "plan.json":
            raise OSError
        return write(path, value)
    monkeypatch.setattr(T, "_write_new", stopped)
    assert freeze() == "INPUT_INVALID" and not (study / "plan.json").exists()
    monkeypatch.setattr(T, "_write_new", write)
    assert run(capsys, "freeze", *args, "--study", study, "--seed", 4) == "INVENTORY_ALREADY_FROZEN"
    assert freeze()["search_hours"] == 120 and freeze() == "INVENTORY_ALREADY_FROZEN"
    assert run(capsys, "freeze", *args, "--study", tmp / "second", "--seed", 4) == "INVENTORY_ALREADY_FROZEN" and not (tmp / "second").exists()

    # The search view has exactly the first 120 hours. The other part needs both choices and the recorded opening.
    search, confirm = tmp / "search", tmp / "confirm"
    own = ("--study", study, "--inventory", world.inventory)
    choices = ("--search-view", search, "--baseline-state", tmp / "BASELINE", "--adaptive-state", tmp / "ADAPTIVE")
    view = lambda part, out, more=(): run(capsys, "view", "--root", world.root, *own, "--out", out, "--part", part, *(more or (choices if part == "confirmation" else ())))  # noqa: E731
    assert view("search", search)["files"] == 240 and view("search", search) == "OUTPUT_EXISTS"
    acquired = search / "receipts/ACQUISITION_PLAN.json"
    seen = {p.relative_to(search).as_posix() for p in search.rglob("*") if p.is_file()}
    assert not any(M.hour(i)[:10] in name and name.endswith(f"/{M.hour(i)[11:]}.parquet") for i in range(120, 240) for name in seen)
    assert view("confirmation", confirm) == "STUDY_RECORD_MISSING" and not confirm.exists()

    # Each arm's finished ledger. Its studies must have read this view and nothing else.
    from tools.deployment import run_research_cycle as RT
    plan_sha256 = lambda folder: hashlib.sha256((folder / "receipts/ACQUISITION_PLAN.json").read_bytes()).hexdigest()  # noqa: E731
    entries = [{"kind": "START"}, {"kind": "END"}]
    points, states = {"BASELINE": POINT, "ADAPTIVE": RO.point("0.7", 60)}, {}

    def arm(name, **changes):
        state = {"rules": RC.RULES_V3, "selection": {"schema_id": "x", **PP.RULES["arms"][name]}, "open_start": None, "trials": {name: {}}, "starts_total": 24, **changes}
        folder = tmp / name / "trials" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "out.json").write_text(json.dumps({"plan_sha256": changes.get("read", plan_sha256(search))}))
        states[name] = state
        monkeypatch.setattr(RT, "_verified_records", lambda: (type("L", (), {"entries": entries}), states[RT.STATE_ROOT.name]))
        monkeypatch.setattr(RC, "studies", lambda s: [{"trial_id": n, "point": points[n], "facts": FACTS} for n in s["trials"]])
        return run(capsys, "nominate", *own, "--arm", name, "--state-root", tmp / name, "--view", search, "--cpu-seconds", 60)
    whole = acquired.read_bytes()
    listed = json.loads(whole)
    for change in ({"files": [{**listed["files"][0], "sha256": "0" * 64}, *listed["files"][1:]]}, {"files": listed["files"][1:]}, {"part": "confirmation"}, {"study_plan_sha256": "0" * 64}, {"source": {"id": "other@r1"}}):
        acquired.write_text(json.dumps({**listed, **change}))
        assert arm("BASELINE") == "SEARCH_VIEW_INVALID"
    acquired.write_bytes(whole)
    assert arm("BASELINE", read="0" * 64) == "STUDY_READ_ANOTHER_SOURCE" and arm("BASELINE", rules=RC.RULES_V4) == arm("BASELINE", open_start=3) == "ARM_NOT_AS_REGISTERED"
    assert arm("BASELINE", selection={**PP.RULES["arms"]["ADAPTIVE"]}) == "ARM_NOT_AS_REGISTERED"
    world.clock["at"] = M.at(310)
    opened = lambda: run(capsys, "open", *own, "--read-hours", tmp / "read.json", *choices)  # noqa: E731
    assert arm("BASELINE")["nominated"] is True and opened() == "STUDY_RECORD_MISSING"
    # A choice written by hand opens nothing, also when every field has the right form: it is computed again from the ledger.
    other = study / "nomination-adaptive.json"
    states["ADAPTIVE"] = {**states["BASELINE"], "selection": {"schema_id": "x", **PP.RULES["arms"]["ADAPTIVE"]}, "trials": {}}
    for forged in ({**json.loads((study / "nomination-baseline.json").read_bytes()), "arm": "ADAPTIVE"},
                   {"schema_id": PP.NOMINATION_SCHEMA, "arm": "ADAPTIVE", "plan_sha256": json.loads((study / "nomination-baseline.json").read_bytes())["plan_sha256"], "at": M.at(310), "point_id": "1" * 64}):
        other.write_text(json.dumps(forged))
        assert opened() == "NOMINATION_ALTERED"
        # Not with a matching opening written by hand either, beside the inventory or not.
        plan = json.loads((study / "plan.json").read_bytes())
        by_hand = PP.open_confirmation(plan, T._nominations(study), T._inventory(world.inventory), M.at(310))
        for place in (study / "opening.json", world.inventory.with_name("inventory.json.opened")):
            place.write_text(json.dumps(by_hand))
        assert view("confirmation", confirm) == run(capsys, "conclude", *own, *choices, "--view", search) == "NOMINATION_ALTERED" and not confirm.exists()
        for place in (study / "opening.json", world.inventory.with_name("inventory.json.opened")):
            place.unlink()
    other.unlink()
    assert arm("ADAPTIVE")["nominated"] is True and arm("ADAPTIVE") == "OUTPUT_EXISTS"  # a choice is made once
    world.clock["at"] = M.at(320)
    entries.append({"kind": "PAUSED"})  # the next tick finds no start left; the choice stays the same
    plan_file = study / "plan.json"
    kept = plan_file.read_bytes()
    plan_file.write_text(json.dumps({**json.loads(kept), "fees": {**json.loads(kept)["fees"], "rate": "0"}}))
    assert opened() == "PLAN_ALTERED" and not (study / "opening.json").exists()
    plan_file.write_bytes(kept)
    (tmp / "read.json").write_text(json.dumps([M.hour(200)]))
    assert opened() == "CONFIRMATION_HOURS_READ_BEFORE_OPENING"  # somebody read one of the sealed hours after the freeze
    (tmp / "read.json").write_text(json.dumps([M.hour(5)]))
    kept_inventory = {p: p.read_bytes() for p in (world.inventory, world.inventory.with_name("inventory.json.log"))}
    assert facts(*owner(world, "RIGHTS", decision="WITHDRAWN", decided_at=M.at(9)))["rights"] == "UNKNOWN" and opened() == view("search", tmp / "again") == arm("BASELINE") == "OWNER_FACTS_CHANGED"
    for path, raw in kept_inventory.items():
        path.write_bytes(raw)
    assert facts(*owner(world, "RIGHTS", record_id="renewed", decided_at=M.at(8)))["rights"] == "RESOLVED"  # the same permission again changes nothing
    assert opened()["opened_hours"] == 120 and opened() == "OUTPUT_EXISTS"
    (tmp / "read.json").write_text(json.dumps([M.hour(200)]))  # from now on these hours are read on purpose
    first_opening = (study / "opening.json").read_bytes()
    (study / "opening.json").unlink()
    world.clock["at"] = M.at(330)
    assert opened()["opened_hours"] == 120 and (study / "opening.json").read_bytes() == first_opening  # there is one opening of an inventory
    other_choice = (study / "nomination-adaptive.json").read_bytes()
    (study / "nomination-adaptive.json").write_text(json.dumps({**json.loads(other_choice), "point_id": "1" * 64}))
    assert view("confirmation", confirm) == "NOMINATION_ALTERED"
    (study / "nomination-adaptive.json").write_bytes(other_choice)
    assert view("confirmation", confirm, ("--search-view", search)) == "CHOICES_REQUIRED" and not confirm.exists()
    copy, calls = T.shutil.copyfile, []
    monkeypatch.setattr(T.shutil, "copyfile", lambda a, b: calls.append(a) or (copy(a, b) if len(calls) < 5 else (_ for _ in ()).throw(OSError())))
    assert view("confirmation", confirm) == "INPUT_INVALID" and not confirm.exists()  # an interrupted view leaves no half folder of that name
    monkeypatch.setattr(T.shutil, "copyfile", copy)
    assert view("confirmation", confirm)["hours"] == 120

    # The evaluator runs here, on the opened hours, once for each nominated point. Nobody can hand in a report.
    from tools.alpha import run_hf_l2_research as HF
    gross, calls = {PP.imbalance_point_id(points["BASELINE"]): "0.01", PP.imbalance_point_id(points["ADAPTIVE"]): "0.05"}, []

    def evaluator(root, protocol_path, protocol_sha256, out, workers):
        raw = protocol_path.read_bytes()
        protocol, first = json.loads(raw), int(M.START.timestamp()) // 3600
        assert hashlib.sha256(raw).hexdigest() == protocol_sha256 and protocol["plan_sha256"] == plan_sha256(root) and protocol["dates"] == sorted({M.hour(i)[:10] for i in range(120, 240)})
        RO.check_claims(protocol["arms"])
        own = PP.imbalance_point_id(protocol["arms"][0])
        calls.append((own, workers))
        return {"study": {"arms": protocol["arms"]}}, {"hours": [[first + i, 1, "0.1", gross[own]] for i in range(120, 240)],
                                                       "population": {"scored": 120, "priced": 120, "unpriced_entry": 0, "unpriced_exit": 0}}, {}
    monkeypatch.setattr(HF, "cmd_study", evaluator)
    conclude = lambda folder=confirm: run(capsys, "conclude", *own, *choices, "--view", folder)  # noqa: E731
    with pytest.raises(SystemExit):
        T.main(["conclude", *map(str, (*own, *choices)), "--view", str(confirm), "--report", "x.json"])
    capsys.readouterr()
    assert conclude(search) == "CONFIRMATION_VIEW_INVALID" and run(capsys, "conclude", *own, *choices) == "CONFIRMATION_VIEW_INVALID"
    listed = json.loads((confirm / "receipts/ACQUISITION_PLAN.json").read_bytes())
    kept_plan = (confirm / "receipts/ACQUISITION_PLAN.json").read_bytes()
    (confirm / "receipts/ACQUISITION_PLAN.json").write_text(json.dumps({**listed, "files": [{**listed["files"][0], "sha256": "0" * 64}, *listed["files"][1:]]}))
    assert conclude() == "CONFIRMATION_VIEW_INVALID" and not calls
    (confirm / "receipts/ACQUISITION_PLAN.json").write_bytes(kept_plan)
    opening = (study / "opening.json").read_bytes()
    for change in ({"points": ["9" * 64]}, {"alpha": "0.050000"}, {"files": json.loads(opening)["files"][1:]}, {"at": M.at(329)}):
        (study / "opening.json").write_text(json.dumps({**json.loads(opening), **change}))
        assert conclude() == "OPENING_INVALID"
    (study / "opening.json").write_bytes(opening)
    # A receipt that lies there already, with other figures and an intact reference to its report, is found and never read.
    forged = study / f"confirmation-{PP.imbalance_point_id(points['BASELINE'])[:16]}.paired.json"
    forged.write_text(json.dumps({"hours": [[int(M.START.timestamp()) // 3600 + i, 1, "0.1", "0.40"] for i in range(120, 240)]}))
    assert conclude() == "RECEIPT_ALTERED" and not (study / "result.json").exists()
    forged.unlink()
    done = conclude()
    assert done["arms"] == {"BASELINE": "NOT_CONFIRMED", "ADAPTIVE": "SURVIVED"} and {c[0] for c in calls} == set(gross) and {c[1] for c in calls} == {3}
    kept = json.loads(forged.read_bytes())
    assert kept["report_sha256"] == hashlib.sha256(forged.with_name(forged.name.replace(".paired", "")).read_bytes()).hexdigest()
    result = json.loads((study / "result.json").read_bytes())
    assert result["changes_live_limits"] is False and result["reported"]["ADAPTIVE"] | {"drawdown_cents": 0} == {
        "starts": 24, "points_measured": 1, "cpu_seconds": 60, "priced": 120, "unpriced": 0, "drawdown_cents": 0, "worst_hour_cents": 3.0, "turnover_usdc": 24000, "capacity": "DISPLAYED_LEVELS_FOR_100_USDC_ONLY"}
    gross.update(dict.fromkeys(gross, "0.5"))
    assert conclude() == "OUTPUT_EXISTS"
    # There is no second try: a deleted result is measured again and must be the recorded one, whoever wrote that record.
    first, recorded = (study / "result.json").read_bytes(), world.inventory.with_name("inventory.json.result")
    (study / "result.json").unlink()
    assert conclude() == "RECEIPT_ALTERED"  # other figures than at the first time
    gross.update({PP.imbalance_point_id(points["BASELINE"]): "0.01", PP.imbalance_point_id(points["ADAPTIVE"]): "0.05"})
    world.clock["at"] = M.at(900)
    recorded.write_text(json.dumps({**json.loads(first), "status": "NO_SURVIVOR"}))
    assert conclude() == "RESULT_INVALID" and not (study / "result.json").exists()
    recorded.write_bytes(first)
    assert conclude()["record_sha256"] == hashlib.sha256(first).hexdigest() and (study / "result.json").read_bytes() == first
    kept_inventory = {p: p.read_bytes() for p in (world.inventory, world.inventory.with_name("inventory.json.log"))}
    assert facts(*owner(world, "RIGHTS", decision="WITHDRAWN", decided_at=M.at(899)))["rights"] == "UNKNOWN" and view("confirmation", tmp / "again") == conclude() == "OWNER_FACTS_CHANGED"
    for path, raw in kept_inventory.items():
        path.write_bytes(raw)
    # A changed evaluator cannot continue a frozen study, and changed bytes of the source are never shown.
    monkeypatch.setattr(T, "evaluator_sha256", lambda: "0" * 64)
    assert view("search", tmp / "again") == "EVALUATOR_CHANGED"
    monkeypatch.undo()
    monkeypatch.setattr(T, "_release", lambda: "d" * 40)
    assert view("search", tmp / "again") == "EVALUATOR_CHANGED"  # another release may differ in any file
    monkeypatch.setattr(T, "_release", lambda: "c" * 40)
    next((world.root / "raw/r1" / FEEDS[0] / M.hour(3)[:10]).glob("03.parquet")).write_bytes(b"changed")
    assert view("search", tmp / "again") == "SOURCE_ALTERED"


def test_study_without_a_point_ends_as_no_trade(world, capsys, monkeypatch):
    """Both arms find nothing: the sealed hours stay closed and the result is a recorded zero, not an error."""
    from tools.deployment import run_research_cycle as RT
    accrue(world, capsys)
    run, tmp, own = world.run, world.tmp, ("--study", world.tmp / "study", "--inventory", world.inventory)
    choices = ("--search-view", tmp / "search", "--baseline-state", tmp / "BASELINE", "--adaptive-state", tmp / "ADAPTIVE")
    for kind in ("RIGHTS", "FEES"):
        run(capsys, "facts", *owner(world, kind))
    run(capsys, "freeze", *own, "--read-hours", tmp / "read.json", "--seed", 3)
    run(capsys, "view", "--root", world.root, *own, "--out", tmp / "search", "--part", "search")
    monkeypatch.setattr(RT, "_verified_records", lambda: (type("L", (), {"entries": []}), {
        "rules": RC.RULES_V3, "selection": PP.RULES["arms"][RT.STATE_ROOT.name], "open_start": None, "trials": {}, "starts_total": 24}))
    monkeypatch.setattr(RC, "studies", lambda state: [])
    for arm in PP.ARMS:
        assert run(capsys, "nominate", *own, "--arm", arm, "--state-root", tmp / arm, "--view", tmp / "search")["nominated"] is False
    out = run(capsys, "open", *own, "--read-hours", tmp / "read.json", *choices)
    assert (out["points"], out["opened_hours"]) == (0, 0)
    assert run(capsys, "view", "--root", world.root, *own, *choices, "--out", tmp / "confirm", "--part", "confirmation") == "NOTHING_NOMINATED"
    done = run(capsys, "conclude", *own, *choices)
    assert (done["status"], done["arms"]) == ("NO_SURVIVOR", {"BASELINE": "NO_TRADE", "ADAPTIVE": "NO_TRADE"}) and run(capsys, "conclude", *own, *choices) == "OUTPUT_EXISTS"


def test_native_evaluator_measures_the_nominated_point(tmp_path, monkeypatch):
    """The real evaluator on its own two-day fixture: the matched evidence is the one of the nominated point, whatever stands
    beside it; changed bytes and dates that this release does not accept refuse."""
    from tests.deployment.test_research_cycle import _hf_source
    from tools.alpha import run_hf_l2_research as HF
    root, dates, view = _hf_source(tmp_path), list(HF.STUDY_DATES), None
    view = hashlib.sha256((root / "receipts/ACQUISITION_PLAN.json").read_bytes()).hexdigest()
    seen = {}
    for name, point in (("a", RO.point("0.3", 10)), ("b", RO.point("0.3", 10, "0.02", None, RO.SAME))):
        study = tmp_path / name
        study.mkdir()
        own = PP.imbalance_point_id(point)
        paired, digest = T.measure(root, view, own, dates, "1" * 64, study, 1)
        again = T.measure(root, view, own, dates, "1" * 64, study, 1)  # an interrupted conclusion is simply repeated
        assert again == (paired, digest) and paired["intent_id"] == RO.intent_id(point) and (paired["threshold"], paired["horizon_seconds"]) == ("0.3", 10)
        assert paired["population"]["scheduled"] > 0 and len(list(study.iterdir())) == 3
        seen[name] = paired
        with pytest.raises(RO.CycleStop, match="RECEIPT_ALTERED"):
            (study / f"confirmation-{own[:16]}.paired.json").write_bytes(b"{}")
            T.measure(root, view, own, dates, "1" * 64, study, 1)
    assert seen["a"]["opportunities_sha256"] != seen["b"]["opportunities_sha256"] or seen["a"]["population"] != seen["b"]["population"]
    first = RO.domain
    monkeypatch.setattr(RO, "domain", lambda: [first()[5], *first()])  # another point beside the same nominated one
    (tmp_path / "c").mkdir()
    other, _digest = T.measure(root, view, PP.imbalance_point_id(RO.point("0.3", 10)), dates, "1" * 64, tmp_path / "c", 1)
    assert {k: other[k] for k in ("hours", "population", "opportunities_sha256")} == {k: seen["a"][k] for k in ("hours", "population", "opportunities_sha256")}
    monkeypatch.undo()
    for call, code in (((root, view, own, ["2026-11-20"]), "CHALLENGE_LOCKED"), ((root, "0" * 64, own, dates), "PLAN_DIGEST_MISMATCH")):
        (tmp_path / code).mkdir()
        with pytest.raises(RO.CycleStop, match=code):
            T.measure(*call, "1" * 64, tmp_path / code, 1)
    book = next(p for p in root.rglob("*.parquet") if "books" in p.as_posix())
    os.chmod(book, 0o640)
    book.write_bytes(book.read_bytes()[:-1] + b"x")
    (tmp_path / "d").mkdir()
    with pytest.raises(RO.CycleStop, match="HF_L2"):
        T.measure(root, view, own, dates, "1" * 64, tmp_path / "d", 1)


def test_mechanism_study_command(tmp_path, capsys):
    def study(value, name="a", **changes):
        raw = value if type(value) is bytes else json.dumps(value).encode()
        (tmp_path / "observations.json").write_bytes(raw)
        protocol = json.dumps({"schema_id": ME.PROTOCOL_SCHEMA, "card_id": "1" * 64, "trial_id": "2" * 64, "mechanism": ME.LINKED, "points_sha256": ME.points_sha256(ME.LINKED), "source_sha256": "3" * 64,
                               "observations_sha256": hashlib.sha256(raw).hexdigest(), **changes}).encode()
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
    assert study(good, "b", observations_sha256="0" * 64) == "OBSERVATIONS_NOT_ADMITTED"  # another document than the admitted one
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


def test_every_module_belongs_to_the_evaluator(tmp_path, monkeypatch):
    """The digest of a plan covers all code below src and tools, so a changed helper far from the evaluator counts too."""
    for name in ("src/a/helper.py", "tools/b.py", "docs/c.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x = 1\n")
    monkeypatch.setattr(T, "REPO", tmp_path)
    first = T.evaluator_sha256()
    (tmp_path / "docs/c.py").write_bytes(b"x = 2\n")
    (tmp_path / "tools/b.py").write_bytes(b"x = 1\r\n")
    assert T.evaluator_sha256() == first
    (tmp_path / "src/a/helper.py").write_bytes(b"x = 2\n")
    changed = T.evaluator_sha256()
    (tmp_path / "src/new.py").write_bytes(b"")
    assert len({first, changed, T.evaluator_sha256()}) == 3
