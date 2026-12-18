"""S10-CAP-OPERATIONAL-SCALING-01: bounded capture sessions, frozen cohorts, the study driver and the authority boundary.

Every transport here is injected, so every receipt is a CONTROLLED_FIXTURE by the product's own code path. Nothing in
this file is market evidence, a result or a reason to trade.
"""
from __future__ import annotations

import ast
import asyncio
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from src.data_layer.analytical_research import operational_research_session as ORS
from src.data_layer.analytical_research import prospective_study as PS
from src.data_layer.analytical_research import source_grounding as SG
from src.data_layer.polymarket import market_truth as MT
from tests.data_layer.analytical_research.test_forecast_methods_integration import bound_forecast  # noqa: F401
from tests.tools.alpha.test_forecast_evaluation import world  # noqa: F401
from tests.tools.alpha.test_forecast_wp170_binding import full_registry, grounding, nm  # noqa: F401
from tests.tools.alpha.test_run_forecast_methods_integration import methods_run  # noqa: F401
from tests.tools.alpha import test_near_term_market_screener as NT
from tests.tools.alpha import test_operational_completion as T
from tools.alpha import run_operational_completion as OPS

stopped, terminal = T.stopped, T.terminal
CEILINGS = {"requests": 60, "bytes": 1 << 24, "rows": 1000, "reconnects": 2, "retries": 1, "runtime_seconds": 2}


def found(i: int) -> dict:
    """The native identity the screener fixture gives market ``i``."""
    return {"market_id": str(i), "condition_id": "0x" + format(i, "064x"), "token_ids": [str(i * 2 + 100), str(i * 2 + 101)]}


def frames(market: dict, at: str = T.BOOK_AT) -> tuple:
    stamp = int(PS.when(at).timestamp()) * 1000
    token = market["token_ids"][0]
    return ((at, {"event_type": "book", "asset_id": token, "market": market["condition_id"], "timestamp": str(stamp),
                  "bids": [{"price": "0.58", "size": "40"}], "asks": [{"price": "0.6", "size": "40"}]}),
            (T.DELTA_AT, {"event_type": "price_change", "market": market["condition_id"], "timestamp": str(stamp + 1000),
                          "price_changes": [{"asset_id": token, "price": "0.57", "size": "5", "side": "BUY"}]}))


def transports(markets: list, *, page_status: int = 200, on_socket=None, calls: list | None = None, rows: bool = True) -> dict:
    """Native injection points for a session over several markets; ``wait`` never sets the stop, so a run ends by duration."""
    by_id = {m["market_id"]: m for m in markets}
    by_token = {t: m for m in markets for t in m["token_ids"]}
    calls = [] if calls is None else calls

    def data(url, headers, timeout):
        calls.append(url)
        if "gamma-api" in url:
            return page_status, {}, json.dumps(T.gamma(by_id[url.rstrip("/").split("/")[-1].split("?")[0]], negRisk=False)).encode()
        if "/book" in url:
            token = url.split("token_id=")[1]
            return 200, {}, json.dumps(dict(NT.book({"conditionId": by_token[token]["condition_id"]}, token),
                                            timestamp=str(int(PS.when(T.BOOK_AT).timestamp()) * 1000))).encode()
        return 200, {}, b"{}"

    base = T.seams(markets[0], T.gamma(markets[0]))

    async def socket(asset_ids, store, stop, *, limits=None, **_):
        market = by_token[asset_ids[0]]
        session = "00000000-0000-4000-8000-000000000001"
        found = frames(market, T.BOOK_AT) if rows else ()
        if found:
            store.mark_session(session, "STREAMING", OPS._stamp(int(PS.when(found[0][0]).timestamp()) * 10**9 - 1000))
        ready: dict = {}
        for number, (received, body) in enumerate(found):
            raw = MT.make_raw_envelope("WS", "polymarket:market-ws", f"ws:{session}:frame:{number}", received,
                                       json.dumps(body, separators=(",", ":")).encode(), occurrence_sequence=number)
            store.append(raw, MT.normalize_websocket_message(raw, book_readiness=ready))
            ready = {asset_ids[0]: True}
        if on_socket is not None:
            await on_socket(stop)
        return store.receipt("STOPPED", (), "CALLER_STOP")

    async def wait(seconds, stop):
        await asyncio.sleep(min(seconds, 0.2))
        return stop.is_set()
    return dict(base, data_transport=data, websocket_runner=socket, wait_fn=wait)


class Lab:
    """One operator: a frozen screener cohort, session records outside every output folder, and one state root."""

    def __init__(self, operator: T.World, tmp: Path, ids: tuple = (1, 2, 3), markets=None):
        self.world, self.tmp, self.ids = operator, tmp, ids
        (tmp / "discovery").mkdir(parents=True)
        root, result, _, _ = NT.execute(tmp / "discovery", [[NT.market(i) for i in ids]])
        assert result["status"] == "COMPLETED"
        self.discovery, self.cohort, self.records = root, tmp / "cohort", tmp / "owner"
        tmp.mkdir(exist_ok=True)
        self.records.mkdir()
        assert OPS.cohort_freeze("SCREENER", root, self.cohort)["status"] == "RUN_COMPLETE"
        self.cohort_id = OPS.open_cohort(self.cohort)["cohort_id"]
        self.markets = [found(i) if markets is None else markets[i] for i in ids]
        self.count = 0

    def record(self, **over) -> Path:
        self.count += 1
        value = {"schema_id": ORS.SESSION_SCHEMA, "record_id": f"session-{self.count}", "approver": "Fixture Operator",
                 "operation": "PUBLIC_CAPTURE_SESSION", "purpose": "DECISION", "release": T.RELEASE, "hosts": list(PS.HOSTS),
                 "rights": {"statement": "Fixture text only.", "source": f"fixture session {self.count}"}, "cohort": self.cohort_id,
                 "chunk": {"start": 0, "end": len(self.ids)}, "state_root": str(self.world.root / "state"),
                 "valid_from": "2026-12-10T00:00:00Z", "valid_until": "2026-12-16T00:00:00Z", "per_attempt": dict(CEILINGS),
                 "max_attempts": 2 * len(self.ids), "max_retries_per_market": 1, "cost_ceiling_usd": 0,
                 "budget": {"budget_id": "fixture", "total_requests": 10**6, "total_bytes": 1 << 40, "total_seconds": 10**6},
                 "rolling": {"window_seconds": 3600, "requests": 10**6}}
        value.update(over)
        path = self.records / f"{self.count}.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def run(self, record: Path, seams: dict | None = None, typed: str | None = None, allow: bool = True) -> dict:
        with terminal(typed or hashlib.sha256(record.read_bytes()).hexdigest()):
            return OPS.session_run(record, self.cohort, allow, seams or transports(self.markets))

    def export(self, record: Path, name: str = "export") -> Path:
        target = self.tmp / f"{name}-{len(list(self.tmp.glob(name + '-*')))}"
        assert OPS.session_export(record, self.world.root / "state", target)["status"] == "RUN_COMPLETE"
        return target


@pytest.fixture
def lab(tmp_path, monkeypatch) -> Lab:
    (tmp_path / "world").mkdir()
    return Lab(T.World(tmp_path.resolve() / "world", monkeypatch), tmp_path.resolve())


def home(lab: Lab, record: Path) -> Path:
    return lab.world.root / "state" / f"session-{hashlib.sha256(record.read_bytes()).hexdigest()}"


# ------------------------------------------------------------------ R001


SESSION_CASES = {
    "operation": ({"operation": "PUBLIC_CAPTURE"}, "SESSION_RECORD_INVALID"),
    "purpose": ({"purpose": "TRADE"}, "SESSION_RECORD_INVALID"),
    "hosts": ({"hosts": list(PS.HOSTS)[:-1]}, "CAPTURE_HOSTS_MISMATCH"),
    "chunk_order": ({"chunk": {"start": 2, "end": 2}}, "SESSION_RECORD_INVALID"),
    "chunk_size": ({"chunk": {"start": 0, "end": 501}}, "SESSION_RECORD_INVALID"),
    "validity": ({"valid_until": "2026-12-18T00:00:00Z"}, "SESSION_RECORD_INVALID"),
    "retries": ({"max_retries_per_market": 3}, "SESSION_RECORD_INVALID"),
    "cost": ({"cost_ceiling_usd": 1}, "CAPTURE_PAID_SOURCE_REFUSED"),
    "rolling": ({"rolling": {"window_seconds": 60, "requests": 10}}, "SESSION_RECORD_INVALID"),
    "extra": ({"query": "anything"}, "SESSION_RECORD_INVALID"),
    "ceiling": ({"per_attempt": dict(CEILINGS, requests=0)}, "CAPTURE_CEILING_INVALID"),
}


def test_bounded_capture_session(lab):
    first = lab.record()
    base = json.loads(first.read_text())
    for name, (over, code) in SESSION_CASES.items():
        assert stopped(ORS.validate_session, {**base, **over}) == code, name
    calls: list = []
    assert stopped(lab.run, lab.record(max_attempts=10), transports(lab.markets, calls=calls)) == "SESSION_RECORD_INVALID" and not calls
    assert stopped(lab.run, first, typed="0" * 64) == "CAPTURE_DIGEST_MISMATCH"
    assert stopped(lab.run, first, allow=False) == "NETWORK_NOT_ALLOWED"
    # one market at a time in chunk order; every child is a native capture that ends by its own duration
    done = lab.run(first)
    assert done["status"] == "SESSION_COMPLETE" and done["markets"] == {"CAPTURED_BOUNDED": 3}
    assert [c["ordinal"] for c in done["children_written"]] == [0, 1, 2]
    children = sorted(home(lab, first).glob("child-*"))
    assert [OPS.open_capture(c)[0]["market"] for c in children] == lab.markets
    native = OPS.open_capture(children[0])[0]["native"]
    assert (native["page"]["status"], native["runtime"]["status"], native["runtime"]["stop_reason"], native["stopped_by"]) == (
        "OK", "STOPPED", "DURATION_EXPIRED", "NONE")
    again = lab.run(first)  # the canonical history is complete: nothing is read twice
    assert again["status"] == "SESSION_COMPLETE" and again["children_written"] == []
    export = lab.export(first)
    checked = OPS.session_verify(first, lab.world.root / "state", lab.cohort, export)
    assert checked["status"] == "VERIFIED" and checked["children"] == 3 and checked["unknown"] == 0
    # one acquisition per state root, for any plan, budget or session
    import fcntl
    with open(lab.world.root / "state" / "acquire.lock", "ab") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert stopped(lab.run, lab.record()) == "CAPTURE_ACQUISITION_BUSY"
        assert stopped(lab.world.capture, T.market(), T.forbidden(calls)) == "CAPTURE_ACQUISITION_BUSY" and not calls
    # common caps: a session's rolling cap holds for a v1 capture of another budget too
    tight = lab.record(rolling={"window_seconds": 3600, "requests": 250})  # 180 reserved already: one more child fits
    assert stopped(lab.run, tight) == "CAPTURE_ROLLING_EXHAUSTED"
    assert len(list(home(lab, tight).glob("child-*"))) == 1
    other = {"budget_id": "another", "total_requests": 10**6, "total_bytes": 1 << 40, "total_seconds": 10**6}
    assert stopped(lab.world.capture, T.market(), T.forbidden(calls), lab.world.files(T.market(), None, {"budget": other})) == \
        "CAPTURE_ROLLING_EXHAUSTED" and not calls
    lab.world.at("2026-12-10T14:00:00Z")  # the rolling window has passed; the totals never reset
    # the kill file stops before any request, and inside the runtime through the 1-second poll
    (lab.world.root / "state" / "KILL").write_text("stop")
    assert stopped(lab.run, lab.record(), transports(lab.markets, calls=calls)) == "SESSION_KILLED" and not calls
    (lab.world.root / "state" / "KILL").unlink()

    async def kill(stop):
        (lab.world.root / "state" / "KILL").write_text("stop")
        await asyncio.wait_for(stop.wait(), 5)
    killed_record = lab.record()
    killed = lab.run(killed_record, transports(lab.markets, on_socket=kill))
    assert killed["status"] == "SESSION_STOPPED" and killed["stopped_by"] == "KILL" and killed["children_written"][0]["state"] == "KILLED"
    (lab.world.root / "state" / "KILL").unlink()
    resumed = lab.run(killed_record)  # a later run, kill removed: one new child with retry_of, then the rest
    assert resumed["status"] == "SESSION_COMPLETE" and resumed["markets"] == {"CAPTURED_BOUNDED": 3}
    marker = json.loads((lab.world.root / "state" / ORS.marker_name(hashlib.sha256(killed_record.read_bytes()).hexdigest(), 1)).read_text())
    assert marker["retry_of"] == 0 and marker["market_id"] == "1"
    # a failed page is retried once and then exhausted; a normal end is never retried
    lab.world.at("2026-12-10T16:00:00Z")
    failing = lab.record(max_retries_per_market=0, max_attempts=3)
    result = lab.run(failing, transports(lab.markets, page_status=500))
    assert result["status"] == "SESSION_COMPLETE" and result["markets"] == {"EXHAUSTED": 3}
    # a legacy marker without its owner witness can never be proven stopped
    legacy = sorted((lab.world.root / "state").glob("acquire-attempt-*"))[0]
    legacy.unlink()
    assert stopped(lab.run, lab.record(), transports(lab.markets, calls=calls)) in ("CAPTURE_LEGACY_UNPROVEN", "SESSION_EVIDENCE_INVALID")
    assert not calls


# ------------------------------------------------------------------ R002


def test_native_discovery_frozen_cohort(lab, tmp_path):
    cohort = OPS.open_cohort(lab.cohort)
    assert [e["market"] for e in cohort["eligible"]] == lab.markets
    assert cohort["external_universe"] == "UNPROVEN" and cohort["evidence_origin"] == "CONTROLLED_FIXTURE"
    assert cohort["pagination_complete"] is True and cohort["coverage"]["native"]["stop_reason"] == "PAGE_BOUND_REACHED"
    sealed = json.loads((lab.cohort / "cohort.json").read_text())
    manifest = hashlib.sha256((lab.discovery / "op-000001" / "manifest.json").read_bytes()).hexdigest()
    acceptance = {"schema_id": ORS.ACCEPTANCE_SCHEMA, "acceptance_id": "independent-1", "accepted_by": "Independent Reviewer",
                  "subject_kind": "SCREENER_MANIFEST", "subject_sha256": manifest, "release": T.RELEASE,
                  "evidence_origin": "RECORDED_CAPTURE", "accepted_at": "2026-12-09T00:00:00Z"}
    for over, origin in (({}, "RECORDED_CAPTURE"), ({"subject_sha256": "0" * 64}, "CONTROLLED_FIXTURE"),
                         ({"subject_kind": "HUNTER_TERMINAL"}, "CONTROLLED_FIXTURE"), ({"extra": 1}, "CONTROLLED_FIXTURE")):
        path = tmp_path / f"acceptance-{len(list(tmp_path.glob('acceptance-*')))}.json"
        path.write_text(json.dumps({**acceptance, **over}))
        out = tmp_path / f"cohort-{path.stem}"
        assert OPS.cohort_freeze("SCREENER", lab.discovery, out, acceptance=path)["evidence_origin"] == origin
    # a rehashed or altered cohort, or a changed source, refuses before any effect
    forged = copy.deepcopy(sealed)
    forged["core"]["eligible"].append({"market": found(99)})
    forged["cohort_id"] = ORS.cohort_id(forged["core"])
    for change in (lambda d: (d / "cohort.json").write_bytes(SG.canonical_bytes(forged)),
                   lambda d: (d / "source" / "op-000001" / "manifest.json").write_text("{}"),
                   lambda d: (d / "extra.json").write_text("{}")):
        copy_ = tmp_path / f"tampered-{len(list(tmp_path.glob('tampered-*')))}"
        shutil.copytree(lab.cohort, copy_)
        change(copy_)
        assert stopped(OPS.open_cohort, copy_) == "COHORT_INVALID"
    assert stopped(OPS.cohort_freeze, "SCREENER", lab.discovery, tmp_path / "x", "op-000001") == "COHORT_INPUT_INVALID"
    # the study's universe is the whole frozen cohort; policy v1 stays valid and diagnostic
    lab.world.at(T.FROZEN_AT)
    v2 = {"schema_id": PS.POLICY_V2, "selection": PS.SELECTION, "universe": [m["market_id"] for m in lab.markets],
          "cohort_id": lab.cohort_id, "pagination_complete": True, "observed_complete": cohort["observed_complete"]}
    body = T.protocol(discovery_policy=v2, discovery_policy_sha256=PS.digest(v2))
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps(body))
    assert stopped(OPS.study, "freeze", tmp_path / "s0", input_path=path) == "STUDY_INPUT_INVALID"
    wrong = dict(v2, universe=v2["universe"][:2])
    path.write_text(json.dumps(T.protocol(discovery_policy=wrong, discovery_policy_sha256=PS.digest(wrong))))
    assert stopped(OPS.study, "freeze", tmp_path / "s1", input_path=path, cohort=lab.cohort) == "STUDY_COHORT_MISMATCH"
    path.write_text(json.dumps(body))
    assert OPS.study("freeze", tmp_path / "s2", input_path=path, cohort=lab.cohort)["status"] == "STEP_RECORDED"
    assert OPS.verify_study(tmp_path / "s2")["status"] == "VERIFIED"
    assert (tmp_path / "s2" / "evidence" / "cohort" / lab.cohort_id.rsplit(":", 1)[-1] / "cohort.json").exists()
    # a Hunter PIT cohort comes from one natively verified operation, with pagination unproven
    from tests.tools.alpha import test_alpha_hunter as AHT
    (tmp_path / "h").mkdir()
    hunter_root, _, _ = AHT.run(tmp_path / "h")
    pit = OPS.cohort_freeze("HUNTER_PIT", hunter_root, tmp_path / "pit", "op-000001")
    assert pit["status"] == "RUN_COMPLETE" and pit["pagination_complete"] is False
    assert OPS.open_cohort(tmp_path / "pit")["coverage"]["pagination"] == "UNPROVEN"


# ------------------------------------------------------------------ R005


def _hunter_protocol(lab: Lab, **over) -> dict:
    v2 = {"schema_id": PS.POLICY_V2, "selection": PS.SELECTION, "universe": [m["market_id"] for m in lab.markets],
          "cohort_id": lab.cohort_id, "pagination_complete": True, "observed_complete": OPS.open_cohort(lab.cohort)["observed_complete"]}
    rule = {"schema_id": PS.RULE_V2, "rule": PS.HUNTER_RULE, "pipeline_values": {"margin": "0"}, "execution_pipeline_sha256": T.PIPELINE,
            "execution_decision_rule_sha256": "4" * 64, "mapping": {"ranking": "(-stress, deadline, token)", "fill": "FOK at ask"}}
    return T.protocol(discovery_policy=v2, discovery_policy_sha256=PS.digest(v2), decision_rule=rule,
                      decision_rule_sha256=PS.digest(rule), **over)


def _freeze(lab: Lab, tmp: Path, body: dict, name: str) -> Path:
    lab.world.at(T.FROZEN_AT)
    path = tmp / f"{name}.json"
    path.write_text(json.dumps(body))
    assert OPS.study("freeze", tmp / name, input_path=path, cohort=lab.cohort)["status"] == "STEP_RECORDED"
    return tmp / name


def _inputs(tmp: Path, *exports: Path, **extra) -> Path:
    folder = tmp / f"inputs-{len(list(tmp.glob('inputs-*')))}"
    (folder / "sessions").mkdir(parents=True)
    for index, export in enumerate(exports):
        shutil.copytree(export, folder / "sessions" / f"s{index}")
    for name in extra:  # one opaque entry: the driver only waits on whether such an input exists
        (folder / name / "entry").mkdir(parents=True)
    return folder


def test_batched_study_evidence_and_costs(lab, tmp_path):
    record = lab.record()
    lab.world.at(T.ENROL)
    lab.run(record)
    export = lab.export(record)
    study = _freeze(lab, tmp_path, T.protocol(**{k: v for k, v in _hunter_protocol(lab).items()
                                                   if k in ("discovery_policy", "discovery_policy_sha256")}), "research")
    lab.world.at("2026-12-10T12:00:30Z")
    assert stopped(OPS.advance, study, _inputs(tmp_path, export, junk=True)) == "INPUTS_LAYOUT_INVALID"
    first = OPS.advance(study, _inputs(tmp_path, export))
    assert first["wrote"] == ["ENROL"] and first["waiting"] == ["WAITING_FOR_GRANT"]
    state, entries = OPS._load_study(study)
    assert len(state["events"]) + len(state["refused"]) == 3 and entries[-1]["body"]["captures"] == sorted(
        c["receipt_id"] for c in OPS.open_export(export)["children"])
    assert OPS.advance(study, _inputs(tmp_path, export, specialist=True))["waiting"] == ["WAITING_FOR_INDEPENDENT_ACCEPTANCE"]
    assert OPS.advance(study, _inputs(tmp_path, export))["wrote"] == []  # an existing entry is never written twice
    assert OPS.verify_study(study)["status"] == "VERIFIED"
    # Raw HTTP failures can look exactly like markets. Never treat them as successful Gamma observations.
    lab2 = Lab(lab.world, tmp_path / "second", ids=(4, 5))
    failing = lab2.record(max_retries_per_market=0, max_attempts=1, chunk={"start": 0, "end": 1})
    lab2.world.at(T.ENROL)
    lab2.run(failing, transports(lab2.markets, page_status=500, rows=False))
    stalled = _freeze(lab2, tmp_path, T.protocol(**{k: v for k, v in _hunter_protocol(lab2).items()
                                                    if k in ("discovery_policy", "discovery_policy_sha256")}), "stalled")
    lab2.world.at("2026-12-10T12:00:30Z")
    failed = lab2.export(failing)
    child = OPS.open_export(failed)["children"][0]
    assert child["core"]["native"]["page"]["status"] == "FAILED"
    assert OPS.raw_rows(child["folder"]) and child["core"]["counts"]["accepted"] == 0
    assert OPS._gamma_event(child["folder"], lab2.markets[0], "2026-12-10T12:00:30Z", 30 * 86400)[1] is not None
    report = OPS.advance(stalled, _inputs(tmp_path, failed))
    assert report["wrote"] == ["CAPTURE_FAILURE"] and report["waiting"] == ["STOPPED_AT_UNDISPOSED_MARKET"]
    assert OPS.advance(stalled, _inputs(tmp_path, lab2.export(failing)))["wrote"] == []
    assert OPS._load_study(stalled)[0]["failures"] == 1 and OPS._load_study(stalled)[0]["events"] == {}
    # rule v2: the producer's own quantity, all or none; the measure is per fixed reference share
    producer = {"kind": "HUNTER", "intended_shares": "7.5", "fee_bound": "0.05"}
    body = {"filled": "7", "principal": "4.2", "fee": "0.01"}
    assert OPS._fok(body, producer) == {"filled": "0", "principal": "0", "fee": "0"}
    assert OPS._fok({"filled": "7.5", "principal": "4.5", "fee": "0.01"}, producer)["fee"] == "0.05"
    assert OPS._fok(body, {"kind": "RESEARCH"}) == body
    v2 = _hunter_protocol(lab)
    rows = [dict(T.event(i), decision="TRADE", filled="7.5", principal="4.5", fee="0.05") for i in range(3)] + [
        dict(T.event(3), **T.REFUSED)]
    found_ = PS.evaluate(v2, rows)
    assert found_["smallest_passing_shares"] is None and found_["counts"]["filled"] == 3 and found_["counts"]["partly_filled"] == 0
    assert Decimal(found_["reported_only"]["fill_rate"]) == 1


@pytest.mark.parametrize("labels,reason", [(["Yes", "No"], None), (["A", "B"], "NOT_A_YES_NO_MARKET")])
def test_archived_gamma_after_stop(lab, tmp_path, monkeypatch, labels, reason):
    page = T.gamma
    monkeypatch.setattr(T, "gamma", lambda m, **kw: page(m, outcomes=json.dumps(labels), **kw))
    kill_path = lab.world.root / "state" / "KILL"

    async def kill(stop):
        kill_path.write_text("stop")
        await asyncio.wait_for(stop.wait(), 5)

    lab.world.at(T.ENROL)
    record = lab.record()
    assert lab.run(record, transports(lab.markets, on_socket=kill))["stopped_by"] == "KILL"
    kill_path.unlink()
    export = lab.export(record)
    child = OPS.open_export(export)["children"][0]
    assert child["state"] == ORS.KILLED and child["core"]["native"]["page"]["status"] == "OK"
    study = _freeze(lab, tmp_path, _hunter_protocol(lab), "archived")
    lab.world.at("2026-12-10T12:00:30Z")
    assert OPS.advance(study, _inputs(tmp_path, export))["wrote"] == ["ENROL"]
    state, journal = OPS._load_study(study)
    assert journal[-1]["body"]["captures"] == [child["receipt_id"]] and state["failures"] == 0
    assert len(state["events"]) == int(reason is None)
    assert [r["reason"] for r in journal[-1]["body"]["refused"]] == ([] if not reason else [reason])


def test_gamma_retry_eligibility_is_rederived(lab, tmp_path):
    """A successful retry may describe another market. An earlier matching error body earns no credit."""
    kill_path = lab.world.root / "state" / "KILL"
    requests = []

    async def kill(stop):
        kill_path.write_text("stop")
        await asyncio.wait_for(stop.wait(), 5)

    seams = transports(lab.markets, on_socket=kill)
    data = seams["data_transport"]

    def retry(url, headers, timeout):
        if "gamma-api" not in url:
            return data(url, headers, timeout)
        requests.append(url)
        if len(requests) == 1:
            return 503, {"Retry-After": "0"}, json.dumps(T.gamma(lab.markets[0])).encode()
        return 200, {}, json.dumps(T.gamma(lab.markets[1])).encode()

    seams["data_transport"] = retry
    lab.world.at(T.ENROL)
    record = lab.record(max_retries_per_market=0, max_attempts=1, chunk={"start": 0, "end": 1})
    assert lab.run(record, seams)["stopped_by"] == "KILL"
    kill_path.unlink()
    assert len(requests) == 2
    export = lab.export(record)
    child = OPS.open_export(export)["children"][0]
    core, rid = child["core"], child["receipt_id"]
    assert core["native"]["page"]["status"] == "OK" and len(OPS.raw_rows(child["folder"])) == 2
    at = "2026-12-10T12:00:30Z"
    assert OPS._gamma_event(child["folder"], lab.markets[0], at, 30 * 86400)[1] is not None
    study = _freeze(lab, tmp_path, _hunter_protocol(lab), "foreign-success")
    lab.world.at(at)
    inputs = _inputs(tmp_path, export)
    assert OPS.advance(study, inputs)["wrote"] == ["CAPTURE_FAILURE"]
    assert OPS.advance(study, inputs)["waiting"] == ["STOPPED_AT_UNDISPOSED_MARKET"]
    assert OPS.verify_study(study)["status"] == "VERIFIED"
    state, entries = OPS._load_study(study)
    assert state["events"] == {} and state["refused"] == [] and state["failures"] == 1

    # A legacy direct enrollment can derive this from raw bytes. On current policy v2, even a
    # structurally valid retained journal with those bytes must fail the live and cold checks.
    archived = {rid: (child["folder"], core)}
    assert stopped(OPS.study, "enrol", study, captures=[child["folder"]]) == "GAMMA_ROW_MISSING"
    policy = state["protocol"]["discovery_policy"]
    legacy = dict(state, protocol=dict(state["protocol"], discovery_policy=dict(policy, schema_id=PS.POLICY_SCHEMA)))
    forged = OPS._enrolment(legacy, archived, at)
    assert len(forged["events"]) == 1
    OPS._keep(study, "enrolment", rid, child["folder"])
    OPS._append(study, entries, "ENROL", forged, at)
    assert len(OPS._load_study(study)[0]["events"]) == 1
    assert stopped(OPS.verify_study, study) == "GAMMA_ROW_MISSING"


@pytest.mark.parametrize("text", [
    "2026-12-10T12:00:00.1234567890Z", "2026-12-10T12:00:00.1Z", "2026-12-10T12:00:00+00:00",
    "2026-02-29T12:00:00Z", "2026-12-10T12:00:60Z", "2026-12-10T24:00:00Z",
    "2026-12-10T24:00:00.000000Z", "2026-12-10T24:00:00.000000001Z", "2026-12-10T25:00:00Z", "2026-12-10T12:60:00Z",
])
def test_precise_b3_rejects_malformed_clock(text):
    assert stopped(PS.exact_utc_ns, text) == "TIMESTAMP_INVALID"
    case = _clock_case(T.DECIDED)
    for section, key in (("decision", "decided_at"), ("forecast", "cutoff")):
        altered = dict(case, **{section: dict(case[section], **{key: text})})
        assert stopped(OPS.B3.XE.validate_real_case, altered) == "REAL_CASE_CLOCK_INVALID"


def _clock_case(clock):
    market = T.market()
    return {"schema_id": OPS.B3.XE.REAL_CASE_SCHEMA, "capture_receipt_id": "capture:fixture", "market": market,
            "token_id": market["token_ids"][0], "outcome_label": "Yes", "yes_label": "Yes",
            "window": {"start": T.BOOK_AT, "end": T.WINDOW_END}, "forecast": {
                "source_receipt_id": "hunter:sha256:" + "a" * 64, "method_sha256": "b" * 64,
                "p_yes": "0.8", "market_p_yes": "0.59", "cutoff": clock},
            "decision": {"decided_at": clock, "shares": "10", "limit_price": "0.6"},
            "cost_model": T.COST_MODEL, "costs": {"operating_usd": None, "provider_usd": None}, "experiment_id": None}


def test_precise_b3_observation_and_window_boundaries():
    xe = OPS.B3.XE
    last = "2026-12-10T23:59:59.999999999Z"
    midnight = "2026-12-11T00:00:00Z"
    assert PS.exact_utc_ns(midnight) - PS.exact_utc_ns(last) == 1
    for clock in (last, midnight, "2026-12-10T12:00:00.000001Z", "2026-12-10T12:00:00.000001001Z"):
        assert PS.exact_utc_stamp(PS.exact_utc_ns(clock)) == clock
    instant = PS.exact_utc_ns(T.DECIDED) + 1001
    for ns in [-(10**9 + 1), -1, 0, 1, instant, instant + 999998999]:
        assert PS.exact_utc_ns(PS.exact_utc_stamp(ns)) == ns
    cutoff = PS.exact_utc_stamp(instant)
    case = _clock_case(cutoff)
    assert xe.validate_real_case(case) == case
    with pytest.raises(PS.StudyStop, match="TIMESTAMP_INVALID"):
        PS.when(cutoff)  # the legacy grammar is unchanged
    rows = [dict(source_kind="GAMMA", occurrence_id=str(offset), received_at=PS.exact_utc_stamp(instant + offset),
                 body=json.dumps(T.gamma(case["market"])).encode()) for offset in (-1, 0, 1)]
    assert xe.gamma_facts(rows, case)["raw_occurrence_id"] == "0"
    assert xe.gamma_facts(rows[::2], case)["raw_occurrence_id"] == "-1"
    assert stopped(xe.gamma_facts, rows[-1:], case) == "MARKET_FACTS_NOT_CAPTURED"
    fee_boundary = instant - xe.MAX_FEE_AGE_SECONDS * PS.NS_PER_SECOND
    assert xe.gamma_facts([dict(rows[0], received_at=PS.exact_utc_stamp(fee_boundary))], case)["raw_occurrence_id"] == "-1"
    assert stopped(xe.gamma_facts, [dict(rows[0], received_at=PS.exact_utc_stamp(fee_boundary - 1))], case) == "FEE_EVIDENCE_STALE"
    assert stopped(xe.validate_real_case, dict(case, forecast=dict(case["forecast"], cutoff=rows[-1]["received_at"]))) == "REAL_CASE_CLOCK_INVALID"
    assert stopped(xe.validate_real_case, dict(case, window=dict(case["window"], end="2026-12-10T12:00:00.000001Z"))) == "REAL_CASE_CLOCK_INVALID"
    assert xe.validate_real_case(dict(case, window=dict(case["window"], end="2026-12-10T12:00:00.000002Z")))
    old_case = dict(case, forecast=dict(case["forecast"], source_receipt_id="legacy", cutoff=T.DECIDED),
                    decision=dict(case["decision"], decided_at=T.DECIDED))
    assert xe.validate_real_case(old_case) == old_case
    assert stopped(xe.validate_real_case, dict(old_case, decision=case["decision"])) == "REAL_CASE_CLOCK_INVALID"


def _campaign_input(base, campaign, target, patch):
    """Re-key the existing B1/B2 fixture inputs before native discovery, never the sealed evidence."""
    b1, b2 = campaign.B1, campaign.T
    old = b1.TARGET
    if target != old:
        for module in (b1, b2):
            patch.setattr(module, "TARGET", target)
            patch.setattr(module, "MARKETS", tuple((target, *m[1:]) if m[0] == old else m for m in module.MARKETS))
        patch.setattr(b2, "MODELS", json.loads(json.dumps(b2.MODELS).replace(old, target)))
        venue, build = b2.venue_entries, b1.build_world
        patch.setattr(b2, "venue_entries", lambda where: venue(where, [(target if m == old else m, s, p) for m, s, p in b2.VENUE]))
        patch.setattr(b1, "build_world", lambda where, **kw: build(where, registry_markets=(target,), **kw))
    return campaign.real_package(base)


def _research_inputs(base, campaign, target):
    b1, w, ic = campaign.B1, campaign.W14, campaign.IC
    with pytest.MonkeyPatch.context() as patch:
        built = _campaign_input(base / "built", campaign, target, patch)
    inputs = _inputs(base)
    done = campaign._cli("run", inputs=built["root"], pin_root=Path(campaign.PIN), scratch_dir=inputs / "campaign")
    assert done["status"] == "RUN_COMPLETE", done
    pro = json.loads(w._claims("f1", "p1", "FOR", "cpi-pro", b1.PRO))["claims"]
    con = json.loads(w._claims("x1", "p2", "AGAINST", "cpi-con", b1.CON))["claims"]
    answers = (json.dumps(dict(claims=pro, p_yes="0.62", p_low="0.5", p_high="0.7")),
               json.dumps(dict(claims=con, p_yes="0.41", p_low="0.3", p_high="0.6")))
    batch, registry, plan = w.run_batch(built["world"], base / "p2", w.P2, ((), ()), answers)
    read = w.OP.read_batch(batch, registry, w.P2, "CONTROLLED_FIXTURE")
    shutil.copytree(batch, inputs / "specialist" / "p2")
    (inputs / "registry").mkdir()
    shutil.copyfile(registry, inputs / "registry" / "registry.sqlite3")
    acceptance = dict(schema_id=ic.FIXTURE_ACCEPTANCE_SCHEMA, receipt_id=read["receipt_id"], reviewer="FIXTURE_ONLY",
                      decision="ACCEPTED", rubric_commitment=read["core"]["custody"]["rubric_commitment"])
    (inputs / "acceptance").mkdir()
    (inputs / "acceptance" / (ic.sha_json(acceptance) + ".json")).write_text(json.dumps(acceptance))
    (inputs / "cost_model.json").write_text(json.dumps(T.COST_MODEL))
    return inputs, built["world"]["market"], read, plan["source_commit"]


def test_research_advance_native(tmp_path, monkeypatch):
    from tests.tools.alpha import test_integrated_research_campaign as campaign
    campaign.W14._need_custody()
    campaign.B4T._need_pin()
    targets = ("560001", "560000")
    cases = [_research_inputs(tmp_path / target, campaign, target) for target in targets]
    markets = {int(m["market_id"]): m for _, m, _, _ in cases}
    release = cases[0][3]
    for key, value in dict(campaign.SAME_DAY, FROZEN_AT="2026-05-31T00:00:00Z", HORIZON="2026-06-20T00:00:00Z",
                           RELEASE=release).items():
        monkeypatch.setattr(T, key, value)
    original = NT.market

    def page(i):
        row = original(i)
        return dict(row, conditionId=markets[i]["condition_id"], clobTokenIds=json.dumps(markets[i]["token_ids"]))

    monkeypatch.setattr(NT, "market", page)
    (tmp_path / "world").mkdir()
    lab = Lab(T.World(tmp_path / "world", monkeypatch), tmp_path, tuple(sorted(markets)), markets)
    policy = _hunter_protocol(lab)["discovery_policy"]
    protocol = T.protocol(discovery_policy=policy, discovery_policy_sha256=PS.digest(policy),
                          method={"method_id": "p2-specialist", "method_sha256": campaign.IC.specialist_method(cases[0][2])},
                          pipeline_sha256=campaign.CLI.code_identity().split(":")[-1],
                          window=dict(starts_at="2026-06-01T00:00:00Z", ends_at="2026-07-01T00:00:00Z",
                                      longest_horizon_seconds=30 * 86400, grace_seconds=86400))
    study = _freeze(lab, tmp_path, protocol, "p2-study")
    gamma = T.gamma
    row = campaign.B1.MARKETS[0]
    monkeypatch.setattr(T, "gamma", lambda m, **kw: gamma(m, question=row[3], description=row[5], **kw))

    def capture(at, with_books):
        lab.world.at(at)
        record = lab.record(valid_from="2026-06-01T00:00:00Z", valid_until="2026-06-06T00:00:00Z")
        seams = transports(lab.markets, rows=with_books)
        seams["clock"] = lambda: at
        lab.run(record, seams)
        return lab.export(record)

    early = capture("2026-06-01T12:00:05.000000Z", False)
    lab.world.at(T.ENROL)
    assert OPS.advance(study, _inputs(tmp_path, early))["wrote"] == ["ENROL"]
    assert len(OPS._load_study(study)[0]["events"]) == len(cases)
    books = capture(T.GAMMA_AT, True)
    lab.world.at("2026-06-01T12:01:00Z")
    for inputs, market, read, _ in cases:
        shutil.copytree(books, inputs / "sessions" / "books")
        if market == cases[0][1]:
            acceptance = next((inputs / "acceptance").iterdir())
            foreign = next((cases[1][0] / "acceptance").iterdir())
            original = acceptance.read_bytes()
            acceptance.write_bytes(foreign.read_bytes())
            assert stopped(OPS.advance, study, inputs) == "STUDY_PRODUCER_UNVERIFIED"
            acceptance.write_bytes(original)
            receipt = inputs / "specialist" / "p2" / "receipt.json"
            original = receipt.read_bytes()
            receipt.write_bytes(b"{}")
            assert stopped(OPS.advance, study, inputs) == "STUDY_PRODUCER_UNVERIFIED"
            receipt.write_bytes(original)
            model = inputs / "cost_model.json"
            model.write_text(json.dumps(dict(T.COST_MODEL, latency_ns=20)))
            assert stopped(OPS.advance, study, inputs) == "STUDY_COST_MODEL_MISMATCH"
            model.write_text(json.dumps(T.COST_MODEL))
            assert all(e["forecast"] is None for e in OPS._load_study(study)[0]["events"].values())
        with OPS.SGCLI.no_network() as attempts:
            if market == cases[0][1]:
                append = OPS._append

                def before_execution(root, entries, kind, body, at):
                    if kind == "EXECUTION":
                        raise InterruptedError("fixture stop before execution entry")
                    return append(root, entries, kind, body, at)

                with pytest.MonkeyPatch.context() as patch:
                    patch.setattr(OPS, "_append", before_execution)
                    with pytest.raises(InterruptedError, match="before execution entry"):
                        OPS.advance(study, inputs)
                partial_state, _ = OPS._load_study(study)
                partial = partial_state["events"][OPS._event_of(partial_state, market)]
                assert partial["forecast"]["decision"] == "TRADE" and partial["execution"] is None
                result = OPS.advance(study, _inputs(tmp_path))
                assert result["wrote"] == ["EXECUTION"], result
            else:
                result = OPS.advance(study, inputs)
                assert result["wrote"] == ["FORECAST", "EXECUTION"], result
            assert OPS.advance(study, inputs)["wrote"] == []
            assert not attempts
        state, _ = OPS._load_study(study)
        event = state["events"][OPS._event_of(state, market)]
        execution, producer = event["execution"], event["forecast"]["producer"]
        assert execution["economics_receipt_id"] == producer["economics_receipt_id"]
        assert execution["source_receipt_id"] == read["receipt_id"] == producer["source_receipt_id"]
        assert producer["acceptance"] == "FIXTURE_ACCEPTANCE_NOT_INDEPENDENT"
        assert execution["fee"] == "0.072" and execution["filled"] == "10" and execution["cost_usd"] is None
        shutil.rmtree(inputs)
    assert OPS.verify_study(study)["status"] == "VERIFIED"


# ------------------------------------------------------------------ R006


def _finished_session(lab, tmp_path):
    record = lab.record()
    sha = hashlib.sha256(record.read_bytes()).hexdigest()

    def crash(*_):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        lab.run(record, {**transports(lab.markets), "data_transport": crash})
    state = lab.world.root / "state"
    assert (state / ORS.marker_name(sha, 0)).exists() and (state / ("acquire-" + ORS.marker_name(sha, 0))).exists()
    assert not (home(lab, record) / "child-00000" / "receipt.json").exists()
    checked = OPS.session_verify(record, state, lab.cohort)
    assert checked["unknown"] == 1 and checked["markets"] == {"NOT_REACHED": 2, "RETRYABLE": 1}
    resumed = lab.run(record)  # the lost receipt is a retry with a new ordinal, never a resumed child
    assert resumed["status"] == "SESSION_COMPLETE" and resumed["children_written"][0]["ordinal"] == 1
    assert json.loads((state / ORS.marker_name(sha, 1)).read_text())["retry_of"] == 0
    export = lab.export(record)
    shutil.rmtree(export)  # a run reads only the canonical history, never an export
    assert lab.run(record)["children_written"] == []
    # unprovable history stops: a foreign entry, a tampered receipt, a gap in the ordinals
    (home(lab, record) / "foreign").mkdir()
    assert stopped(OPS.session_verify, record, state, lab.cohort) == "SESSION_EVIDENCE_INVALID"
    (home(lab, record) / "foreign").rmdir()
    receipt = home(lab, record) / "child-00001" / "receipt.json"
    saved = receipt.read_bytes()
    receipt.write_bytes(saved.replace(b'"accepted"', b'"accepted" '))
    assert stopped(OPS.session_verify, record, state, lab.cohort) == "SESSION_EVIDENCE_INVALID"
    assert stopped(lab.run, record) == "SESSION_EVIDENCE_INVALID"
    receipt.write_bytes(saved)
    marker = state / ORS.marker_name(sha, 1)
    kept = marker.read_bytes()
    marker.unlink()
    assert stopped(OPS.session_verify, record, state, lab.cohort) == "CAPTURE_LEDGER_INVALID"
    marker.write_bytes(kept)
    other = lab.export(record, "again")
    assert OPS.session_verify(record, state, lab.cohort, other)["status"] == "VERIFIED"
    (other / "session.json").write_text("{}")
    assert stopped(OPS.session_verify, record, state, lab.cohort, other) == "SESSION_EXPORT_MISMATCH"
    from tests.tools.alpha import test_run_bot_improvement as a9
    from tests.tools.alpha import test_run_learning_routing as learning

    policy = _hunter_protocol(lab)["discovery_policy"]
    study = _freeze(lab, tmp_path, T.protocol(discovery_policy=policy, discovery_policy_sha256=PS.digest(policy)), "study")
    lab.world.at(T.COMMIT)
    assert OPS.advance(study, _inputs(tmp_path, lab.export(record)))["wrote"] == ["ENROL"]
    with pytest.raises(learning.CLI.STOPS, match="STUDY_NOT_COMPLETE"):
        learning.CLI._study(study, None)
    lab.world.at("2027-01-10T00:00:00Z")
    OPS.study("close", study)
    settled = [T.settle_capture(lab.world, m, 0) for m in lab.markets]
    lab.world.at(T.DUE)
    OPS.study("release", study, captures=settled)
    assert OPS.study("evaluate", study, captures=settled)["result"] == "INCONCLUSIVE"
    assert OPS.verify_study(study)["phase"] == "COMPLETE"
    acceptance, expected = learning._accept(tmp_path / "fixture.json", [study])
    learned, improved = tmp_path / "learning", tmp_path / "improvement"
    result = learning.CLI.run_real(study, settled, acceptance, expected, learned)
    assert result["decision"] == "KEEP_CHAMPION"
    checked = learning.CLI.verify_real(learned, settled)
    assert checked["settlement_bytes"] == "RECHECKED" and checked["receipt_id"] == result["receipt_id"]
    core = checked["core"]
    assert core["evidence_ceiling"] == "TECHNICAL_ONLY" and core["rollback"] is None and core["policies"]["proposed"] is None
    assert not core["acceptance"]["independent"] and not core["real_improvement_established"]
    quiet = a9.packet(tmp_path / "quiet", [a9._row("log-release-probe"), a9._row("source-release")])
    outcome = a9.CLI.run_real(learned, checked["receipt_id"], quiet, improved)
    assert outcome["outcome"] == "NO_CHANGE"
    assert a9.CLI.verify_real(improved)["status"] == "VERIFIED"
    return study, learned, improved


def test_research_session_recovery_and_learning(lab, tmp_path):
    _finished_session(lab, tmp_path)


def test_verified_session_accounting(lab, tmp_path, request):
    """The existing account command reopens the finished chain against the historical readiness receipt."""
    from tests.tools.alpha import test_integrated_research_campaign as campaign
    campaign.B4T._need_pin()
    cli = campaign.CLI
    historical = campaign.learned(request)
    q, ready = tmp_path / "qualification", tmp_path / "ready"
    cli.qualify(campaign.campaign()["scratch"], campaign.protocol(tmp_path), None, q)
    cli.readiness(historical["scratch"], q, None, ready)
    study, learned, improved = _finished_session(lab, tmp_path)
    account = tmp_path / "account"
    result = cli.account(ready, account, study=study, learning=learned, improvement=improved)
    assert result["real_evidence"] == result["accepted"] == 0
    assert cli.verify(account, kind="account")["status"] == "VERIFIED"
    core = cli._core(account)["core"]
    assert {r["kind"] for r in core["receipts"]} == {"STUDY", "LEARNING", "IMPROVEMENT"}
    assert len(core["rows"]) == 36 and len(core["gates"]) == 12
    assert all(row["owner_acceptance"] == row["side27_acceptance"] == "PENDING"
               for row in [*core["rows"], *core["gates"].values()])


# ------------------------------------------------------------------ R007


def test_operational_activation_boundary(lab, tmp_path, capsys):
    from src.live_pilot import edge_qualifier as EQ
    assert EQ.PRODUCTION_METHODS == {}
    forbidden = ("src.execution_gateway", "polymarket", "eth_account", "src.live_pilot.pilot", "requests", "httpx", "urllib")
    for module in (ORS.__file__,):
        tree = ast.parse(Path(module).read_text())
        names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)] + [
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        assert not [n for n in names if n.startswith(forbidden)], module
    source = Path(OPS.__file__).read_text()
    added = source[source.index("# ------------------------------------------------------------------ S10-CAP-OPERATIONAL-SCALING-01"):
                   source.index("# ------------------------------------------------------------------ cycle")]
    for word in ("live_orch", "canary(", "exit_sell", "venue_fetcher", "secret_provider", "SecureClient", "sign_order", "post_order"):
        assert word not in added, word
    # only session run may connect; every other new command runs under the no-network guard and never echoes input
    secret = str(tmp_path / "private-name-xyz")
    for argv in (["session", "export", "--record", secret, "--state-root", secret, "--to", secret],
                 ["session", "verify", "--record", secret, "--state-root", secret, "--cohort", secret],
                 ["cohort", "freeze", "--source", "SCREENER", "--in", secret, "--out", secret],
                 ["hunter", "verify", "--receipt-dir", secret], ["study", "--step", "advance", "--study-dir", secret, "--inputs", secret],
                 ["session", "run", "--record", secret, "--cohort", secret]):
        assert OPS.main(argv) == 1
        out = capsys.readouterr().out
        assert "private-name-xyz" not in out and json.loads(out)["status"] == "STOPPED"
    for argv in (["hunter", "produce", "--allow-network"], ["cohort", "freeze", "--allow-network"], ["study", "--step", "advance", "--allow-network"]):
        with pytest.raises(SystemExit) as usage:
            OPS.main(argv)
        assert usage.value.code == 2 and json.loads(capsys.readouterr().out)["status"] == "USAGE_ERROR"
    # the single v1 capture keeps its receipt shape: three native fields, no session fields
    single = lab.world.capture(T.market(), T.seams(T.market(), T.gamma(T.market()), frames=T.book(T.market())))
    assert set(OPS.open_capture(single)[0]["native"]) == {"status", "error_codes", "stop_reason"}
    # a v1 capture now leaves its owner witness beside its unchanged marker
    marker = next((lab.world.root / "state").glob("attempt-*.json"))
    assert set(json.loads(marker.read_text())) == set(PS.V1_MARKER.split())
    assert json.loads((marker.parent / ("acquire-" + marker.name)).read_text())["owner"] == "ACQUIRE_LOCK"
