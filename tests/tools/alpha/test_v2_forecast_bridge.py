"""V2 forecast bridge: exact input binding, verified native receipts, and one whole offline campaign through the real native fixture path.

The provider is synthetic, the delegate, custody, grounding, registry and cooperation code is the native code. No socket can open
to the outside. The custody tests need Linux and the approved pin, exactly like the native specialist suite."""
from __future__ import annotations

import copy
from datetime import datetime
import json
from pathlib import Path
import socket

import pytest

from tests.data_layer import test_v2_prospective_campaign as T
from tests.tools.alpha import test_hermes_provider_specialists as W14
from tests.tools.alpha import test_v2_prospective_campaign as V
from tests.tools.alpha.test_hermes_delegated_specialists import CON, PRO, _brief, _claims
from tools.alpha import run_v2_forecast_bridge as B

C, N, PS, R, IC, SG = B.C, B.N, B.PS, B.R, B.IC, B.SG
NS, START, refuses = V.NS, V.START, V.refuses
DELIVERED = "CITATIONS_VERIFIED_REVIEW_REQUIRED"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for name in ("getaddrinfo", "create_connection"):
        monkeypatch.setattr(socket, name, lambda *a, **k: pytest.fail("network"))


def campaign(tmp_path, monkeypatch, *, frozen: bool = True) -> V.World:
    """A frozen second-version campaign whose release is this commit, because the native plan names its own source commit."""
    head = W14.STAGE_B.specialist_release(W14.STAGE_B.LINUX_PROFILE)[0]
    method = {"method_id": IC.SPECIALIST_METHOD, "method_sha256": B.method(PS.FIXTURE)}
    world = V.second(tmp_path, monkeypatch, release=head, native={"release": head, "method": method})
    world.admit(*V.SCOPES)
    if frozen:
        world.study("freeze", world.protocol)
    return world


def enrolled(world: V.World, i: int, seconds: float, **changes) -> str:
    world.at(seconds)
    world.pages = [[V.market(i, seconds + 3600, question=f"Will the Reds win match {i}?", description=f"Resolves Yes if the Reds win match {i}.\nOtherwise No.",
                             **{**V.YES_NO, **changes})]]
    assert world.chunk()["counts"] == {"USABLE": 1}
    world.study("enrol")
    return f"event:{i}"


def sources(world: V.World, **changes) -> dict:
    """Two local briefings with an owner rights basis. They were public before the decision."""
    rows = []
    for kind, line in (("pro", PRO), ("con", CON)):
        path = world.dir / f"brief-{kind}.html"  # a bare "con" is a device name on Windows
        path.write_bytes(_brief(line))
        rows.append({"label": f"cpi-{kind}", "file": str(path), "url": f"https://example.test/{kind}", "http_status": 200, "media_type": "text/html",
                     "source_publish_time": T.at(-9000), "public_available_time": T.at(-9000), "local_first_seen_time": T.at(-8000),
                     "ingestion_time": T.at(-8000), "rights_basis_sha256": "6" * 64, "provider_transfer_allowed": True, **changes})
    return {"rights_statement": "Synthetic briefing text written for this test; no third-party rights.", "sources": rows}


def prepared(world: V.World, group: str, name: str = "case") -> Path:
    out = world.dir / f"{name}-{group.split(':')[1]}"
    made = B.prepare(world.root, group, world.file(sources(world)), out)
    assert (made["status"], made["contract"], made["proposition"], made["provider_calls"]) == ("CASE_PREPARED", C.P2_CONTRACT, "INDEX_0_YES", 0)
    assert str(world.dir) not in json.dumps(made)
    return out


def answers(p_yes: str = "0.9", low: str = "0.8", high: str = "0.95") -> tuple:
    first, second = json.loads(_claims("f1", "p1", "FOR", "cpi-pro", PRO)), json.loads(_claims("x1", "p2", "AGAINST", "cpi-con", CON))
    return tuple(json.dumps(x) for x in (dict(first, p_yes=p_yes, p_low=low, p_high=high), dict(second, p_yes="0.4", p_low="0.3", p_high="0.6")))


def native_batch(out: Path, base: Path, replies: tuple | None = None) -> tuple[Path, Path]:
    """The exact prepared case through synthetic custody and the pinned delegate -> (receipt folder, its registry)."""
    W14._need_custody()
    base.mkdir()
    case = json.loads((out / "case.json").read_bytes())
    seeded = {"scratch": out / "grounding", "registry": out / "alpha.sqlite3", "candidate": case["question"]["candidate_id"],
              "family": case["hypothesis_family_id"], "source": case["source_reference_ids"][0]}
    with pytest.MonkeyPatch.context() as patch, W14.STAGE_B.siwc_posix_root() as directory:
        assert W14.STAGE_B.specialist_fixture_hooks(patch, W14.APPROVED) == W14.STAGE_B.LINUX_PROFILE
        native = W14._Campaign(seeded, directory, base, life=60)
        native.case = out / "case.json"
        plan, _ = native.plan()
        result, scratch = native.run(plan, *(dict(status=200, chunks=W14._stream(a, role=i)) for i, a in enumerate(replies or answers())))
        assert result["status"] == "RUN_COMPLETE", result
    return scratch, native.registry


def accepted(scratch: Path, **changes) -> dict:
    """The native fixture-only acceptance. It can never count as an independent one."""
    receipt = json.loads((scratch / "receipt.json").read_bytes())
    return {"schema_id": IC.FIXTURE_ACCEPTANCE_SCHEMA, "receipt_id": receipt["receipt_id"], "reviewer": "FIXTURE_ONLY", "decision": "ACCEPTED",
            "rubric_commitment": receipt["core"]["custody"]["rubric_commitment"], **changes}


def given(group: str, scratch: Path, registry: Path, **changes) -> dict:
    return {"forecasts": [{"event_group": group, "batch": str(scratch), "registry": str(registry), "specialist_acceptance": accepted(scratch),
                           "acceptance": None, **changes}]}


# ------------------------------------------------------------------ R003


def test_v2_readiness_p2_input_binding(tmp_path, monkeypatch):
    world = campaign(tmp_path, monkeypatch)
    one, two = enrolled(world, 1, 600), enrolled(world, 2, 1200)
    out = prepared(world, one)
    c = R.load(world.root)
    event, facts = c["state"]["events"][one], B._event(c, one)
    case = json.loads((out / "case.json").read_bytes())
    grounding = B.SP.load_grounding(out / "grounding")

    # The forecaster sees the exact question and the whole rule, at the decision instant, for outcome index 0.
    assert "".join(x["text"] for x in case["supplied"]["FORECASTER"]) == facts["rule"] and case["supplied"]["FALSIFIER"] == []
    assert SG.sha256_hex(facts["rule"].encode()) == event["rule_text_sha256"] and facts["question"] in case["research_question"]
    assert 'outcome index 0, labeled "Yes", wins' in case["research_question"]
    assert case["question"]["source_cutoff"] == grounding["as_of"] == facts["as_of"]
    assert datetime.fromisoformat(facts["as_of"]) == PS.when(event["decided_at"])
    target = B._target(facts, grounding, case)
    assert target["grounding_receipt_id"] == grounding["receipt_id"]
    assert target["discovery"]["target"]["condition_id"] == event["market"]["condition_id"]
    assert case["hypothesis_family_id"] == target["discovery"]["target"]["hypothesis_family_id"]
    # The native universe sorts the labels, so their order is proved from the retained record and not from that view.
    assert B._payload(facts)["outcome_labels"] == ["Yes", "No"]
    assert [t.rsplit(":", 1)[1] for t in B._payload(facts)["token_ids"]] == event["market"]["token_ids"]

    # Any other question, rule, clock, candidate, family, order or event is a different case.
    for change in (lambda x: x.update(research_question=x["research_question"].replace("index 0", "index 1")),
                   lambda x: x["supplied"]["FORECASTER"][0].update(text="Resolves Yes always."), lambda x: x["supplied"].update(FORECASTER=[]),
                   lambda x: x["question"].update(source_cutoff=T.at(1)), lambda x: x["question"].update(rule_sha256="0" * 64),
                   lambda x: x["question"].update(candidate_id="other"), lambda x: x.update(hypothesis_family_id="other"),
                   lambda x: x["question"].update(source_allowlist=["cpi-pro"]), lambda x: x.update(contract="role-output-p1-v1")):
        changed = copy.deepcopy(case)
        change(changed)
        refuses("CASE_NOT_THIS_EVENT", B._target, facts, grounding, changed)
    swapped = copy.deepcopy(facts)
    swapped["event"]["market"]["token_ids"].reverse()
    refuses("ORDERED_POSITIONS_MISMATCH", B._target, swapped, grounding, case)
    other = B._event(c, two)
    refuses("GROUNDING_TARGET_REFUSED", B._target, other, grounding, case)
    refuses("GROUNDING_NOT_THIS_EVENT", B._target, {**facts, "as_of": other["as_of"]}, grounding, case)
    refuses("CAPTURE_ROW_MISMATCH", B._facts, {**event, "question_sha256": "0" * 64}, {"question": facts["question"], "description": facts["rule"],
                                                                                      "conditionId": event["market"]["condition_id"]}, {})
    assert B._alpha_records(facts) == B._alpha_records(facts) and B._alpha_records(facts)[1] != B._alpha_records(other)[1]

    # Eligibility was declared before any price: only Yes then No, and only a rule the native case can carry whole.
    for labels, question, rule, reason in ((["Yes", "No"], "q", "r", None), (["No", "Yes"], "q", "r", C.P2_INELIGIBLE), (["Reds", "Blues"], "q", "r", C.P2_INELIGIBLE),
                                           (["yes", "no"], "q", "r", C.P2_INELIGIBLE), (["Yes", "No"], "q", "r" * 3001, C.P2_RULE_REASON),
                                           (["Yes", "No"], "q", "r" * 300 + " " * 300, C.P2_RULE_REASON), (["Yes", "No"], "q", "é" * 1501, C.P2_RULE_REASON),
                                           (["Yes", "No"], "q", "see 0x" + "a" * 64, C.P2_RULE_REASON)):
        assert C.p2_ineligible(labels, question, rule) == reason
    assert "".join(x["text"] for x in C.rule_items("ab\n" * 900)) == "ab\n" * 900 and len(C.rule_items("ab\n" * 900)) == 9

    # The sources need a rights basis that allows sending them to the provider, and must predate the decision.
    for code, change in (("SOURCE_RIGHTS_UNRESOLVED", dict(provider_transfer_allowed=False)), ("SOURCE_RIGHTS_UNRESOLVED", dict(rights_basis_sha256="chat"))):
        refuses(code, B.prepare, world.root, one, world.file(sources(world, **change)), world.dir / "refused")
        assert not (world.dir / "refused").exists()
    late = dict(public_available_time=T.at(700), local_first_seen_time=T.at(700), ingestion_time=T.at(700))
    refuses("SOURCE_NOT_GROUNDED", B.prepare, world.root, one, world.file(sources(world, **late)), world.dir / "late")
    assert not (world.dir / "late/case.json").exists()
    refuses("SOURCES_INVALID", B.prepare, world.root, one, world.file({"rights_statement": "x", "sources": []}), world.dir / "none")
    refuses("OUTPUT_OVERLAPS_INPUT", B.prepare, world.root, one, world.file(sources(world)), world.root / "inside")
    refuses("OUTPUT_OVERLAPS_INPUT", B.prepare, world.root, one, world.file(sources(world)), out)
    refuses("EVENT_NOT_ENROLLED", B.prepare, world.root, "event:99", world.file(sources(world)), world.dir / "unknown")
    refuses("EVIDENCE_ORIGIN_INVALID", B.method, "CHAT")
    assert B.method(PS.FIXTURE) != B.method(PS.CAPTURED)


# ------------------------------------------------------------------ R004


def test_v2_readiness_p2_verified_receipt(tmp_path, monkeypatch):
    world = campaign(tmp_path, monkeypatch)
    one = enrolled(world, 1, 600)
    scratch, registry = native_batch(prepared(world, one), world.dir / "native")
    c = R.load(world.root)
    made = B.verified(c, one, scratch, registry, accepted(scratch))
    producer = made["producer"]
    assert (made["p0"], made["method_sha256"]) == ("0.9", B.method(PS.FIXTURE))  # the maker's number; the falsifier's 0.4 is never averaged in
    assert producer["specialist_state"] == "FIXTURE_ACCEPTANCE_NOT_INDEPENDENT" and producer["as_of"] == c["state"]["events"][one]["decided_at"]
    assert producer["receipt_id"] == json.loads((scratch / "receipt.json").read_bytes())["receipt_id"]

    # The acceptance is the native one and names this receipt and this rubric.
    for change in (dict(decision="REJECTED"), dict(receipt_id="other"), dict(rubric_commitment="sha256:" + "0" * 64), dict(reviewer="SIDE27"),
                   dict(schema_id="integrated-specialist-acceptance-v1"), dict(extra=1)):
        with pytest.raises(PS.StudyStop):
            B.verified(c, one, scratch, registry, accepted(scratch, **change))
    refuses("SPECIALIST_NOT_ACCEPTED", world.study, "forecast", given(one, scratch, registry, specialist_acceptance=None))

    # A fixture batch is not a recorded one, and another release is another producer.
    promoted = dict(c, plan={**c["plan"], "evidence_origin": PS.CAPTURED})
    with pytest.raises(PS.StudyStop):
        B.verified(promoted, one, scratch, registry, accepted(scratch))
    with pytest.raises(PS.StudyStop):
        B.verified(dict(c, plan={**c["plan"], "release": "f" * 40}), one, scratch, registry, accepted(scratch))

    # Every retained byte is checked again by the native reader.
    for name in ("receipt.json", "inputs/case.json", "wire/plan.json", "inputs/grounding/receipt.json", "inputs/grounding/frozen_case.json"):
        path = scratch / name
        saved = path.read_bytes()
        path.chmod(0o600)
        path.write_bytes(saved.replace(b'"', b"'", 1) if name != "receipt.json" else saved.replace(b"0.9", b"0.8"))
        with pytest.raises(PS.StudyStop):
            B.verified(c, one, scratch, registry, accepted(scratch))
        path.write_bytes(saved)
    blank = world.dir / "blank.sqlite3"
    blank.write_bytes(b"")
    with pytest.raises(PS.StudyStop):
        B.verified(c, one, scratch, blank, accepted(scratch))

    # The subject an independent reviewer names does not depend on the folder it will be kept in, and asking writes nothing.
    before = sorted(p.name for p in world.root.iterdir())
    named = B.subject(world.root, one, scratch, registry, world.file(accepted(scratch)))
    assert (named["status"], named["reviewer"], named["receipt_id"]) == ("AWAITING_INDEPENDENT_ACCEPTANCE", "SIDE27", producer["receipt_id"])
    assert sorted(p.name for p in world.root.iterdir()) == before

    # A batch for one event never answers another one.
    world.study("forecast", given(one, scratch, registry))
    entry = next(e["body"] for e in R.load(world.root)["entries"] if e["kind"] == "FORECAST_P2")
    assert named["subject_sha256"] == C.forecast_subject(entry) and entry["p0"] == "0.9"
    two = enrolled(world, 2, 1200)
    with pytest.raises(PS.StudyStop):
        world.study("forecast", given(two, scratch, registry))
    # A refused maker leaves no forecast: the native role output was rejected, and nothing replaces it.
    broken = native_batch(prepared(world, two), world.dir / "broken", answers("1", "0.8", "0.95"))
    with pytest.raises(PS.StudyStop):
        world.study("forecast", given(two, *broken))
    found = world.verify()
    assert found["forecast_attempts"]["admitted"] == 1 and sum(found["forecast_attempts"]["not_admitted"].values()) == 3
    assert found["report"]["missing_forecasts"] == [PS.digest(two)]


# ------------------------------------------------------------------ R008


def test_v2_readiness_integrated_rehearsal(tmp_path, monkeypatch, capsys):
    """Plan, admission, freeze, capture, grounding, native batch, fixture acceptance, forecast, payout, one look, cold replay."""
    # A root of the first version keeps its own shape: no policy, no decision record, no new report field.
    old = V.World(tmp_path, monkeypatch)
    old.admit("DISCOVERY", "CAPTURE")
    old.pages = [[V.market(1, 0)]]
    old.chunk()
    past = old.verify()
    assert not {"fee_policy", "decision_evidence", "forecast_attempts"} & set(past)
    manifest = old.manifest("chunks")
    assert set(N.read_record(old.root / "chunks/0001/started.json")["facts"]) == {"role", "limits", "excluded_groups", "excluded_markets"}
    assert "decision" not in manifest["core"]["markets"][0] and C.P2_INELIGIBLE not in manifest["core"]["selection"]["unselected"]

    world = campaign(tmp_path, monkeypatch)
    one = enrolled(world, 1, 600)
    decision = world.manifest("chunks")["core"]["markets"][0]["decision"]
    assert (decision["grade"], decision["native_continuity_gate"], len(decision["books"])) == ("POINT_IN_TIME_PAIR", "BLOCKED", 2)
    out = prepared(world, one)
    world.tick(180)
    scratch, registry = native_batch(out, world.dir / "native")
    before = {p: p.read_bytes() for p in sorted(scratch.rglob("*")) if p.is_file()}
    world.study("forecast", given(one, scratch, registry))
    assert {p: p.read_bytes() for p in before} == before  # the producer's own evidence is only read

    # The second event has no forecast and the third is late: both stay enrolled and are named as missing.
    two, three = enrolled(world, 2, 1200), enrolled(world, 3, 1800)
    again = native_batch(prepared(world, three), world.dir / "late")
    world.at(1800 + 320)
    refuses("FORECAST_LATE", world.study, "forecast", given(three, *again))
    # Stale or failed books never become an event, and their selection stays counted.
    world.at(2400)
    world.pages = [[V.market(4, 6000, question="Will the Reds win match 4?", **V.YES_NO)]]
    world.change = lambda b, n: dict(b, timestamp=str(world.ns // 10**6 - 60_000))
    assert world.chunk()["counts"] == {"STALE_AT_RECEIPT": 1}
    world.study("enrol")

    world.at(3 * 86400)
    world.study("close")
    world.chain.events = [(T.condition(i), (1_000_000, 0), START + 10_000 * NS, i) for i in (1, 2, 3)]
    assert world.settle()["counts"] == {"FINAL_FULL": 3}
    world.at(3 * 86400 + 7200 + 86400)
    world.study("release")
    result = world.study("result")
    assert result["evidence_class"] == "TECHNICAL_FIXTURE_MEASUREMENT"

    found = world.verify()
    report = found["report"]
    assert found["operations"] == {"CHUNK": 4, "SETTLEMENT": 1} and found["uncertain"] == 0
    assert (report["counts"]["selected"], report["counts"]["enrolled"], report["counts"]["refused"], report["counts"]["missing_forecast"]) == (4, 3, 1, 2)
    assert report["missing_forecasts"] == sorted(PS.digest(x) for x in (two, three))
    assert report["measurement"]["counts"]["enrolled"] == 3 and report["measurement"]["status"] != "PASS"
    gates = {g["gate"]: g["state"] for g in report["gates"]}
    assert (gates["EVIDENCE_ORIGIN"], gates["NATIVE_CONTINUITY"], gates["CANONICAL_STUDY_ACCEPTANCE"]) == ("MISSING",) * 3
    assert (report["study_accepted"], report["hunter_or_p2"], report["paper_or_live"]) == (False, False, False)

    # One swapped number in the kept native receipt, the journal or the plan's fee policy is found without any network.
    kept = world.root / "forecasts/0001/batch/receipt.json"
    journal = next(p for p in sorted((world.root / "journal").iterdir()) if json.loads(p.read_bytes())["kind"] == "FORECAST_P2")
    for path, old_text, new_text in ((kept, b'0.9', b'0.8'), (journal, b'"p0":"0.9"', b'"p0":"0.8"'),
                                     (world.root / "plan.json", b"fixture-fee-review", b"another-fee-review")):
        saved = path.read_bytes()
        assert old_text in saved
        path.chmod(0o600)
        path.write_bytes(saved.replace(old_text, new_text))
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(world.root)
        path.write_bytes(saved)
    assert world.verify() == found
    refuses("MIXED_EVIDENCE_ORIGIN", world.chunk, ports=R.Ports())

    # The commands refuse without naming a path, and the plan after merge starts nothing.
    for argv, reason in ((["prepare"], "USAGE"), (["subject", "--root", "x", "--event", "event:1"], "USAGE"), (["order"], "INPUT_REFUSED"),
                         (["prepare", "--root", "relative/private", "--event", "e", "--sources", "s", "--out", "o"], "INPUT_REFUSED")):
        assert B.main(argv) == 1
        assert json.loads(capsys.readouterr().out) == {"status": "REFUSED", "reason": reason}
    assert B.main(["method", "--origin", PS.CAPTURED]) == 0
    assert json.loads(capsys.readouterr().out)["method_sha256"] == B.method(PS.CAPTURED)
    assert R.main(["sources"]) == 0
    assert json.loads(capsys.readouterr().out)["blocked"] == list(C.SOURCES)
    plan = C.forecast_plan(200, 1, 2, "1", T.WORKFLOW)
    assert (plan["status"], plan["basis"], plan["spend_usd"], plan["reserved"]["CHUNK"]["operations"]) == (
        "NOT_STARTED_NOT_AUTHORIZED", "SCENARIO_NOT_FORECAST", 0, 400)
    text = Path(B.__file__).read_text(encoding="utf-8").casefold()
    assert not any(word in text for word in ("place_order", "private_key", "urlopen", "requests.", "grant_path", "signer"))
