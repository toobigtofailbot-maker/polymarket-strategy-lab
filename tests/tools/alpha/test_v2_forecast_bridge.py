"""V2 forecast bridge: exact input binding, verified native receipts, and one whole offline campaign through the real native fixture path.

The provider is synthetic, the delegate, custody, grounding, registry and cooperation code is the native code. No socket can open
to the outside. The custody tests need Linux and the approved pin, exactly like the native specialist suite."""
from __future__ import annotations

import copy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import socket
import time

import pytest

from tests.data_layer import test_v2_prospective_campaign as T
from tests.tools.alpha import test_hermes_provider_specialists as W14
from tests.tools.alpha import test_v2_prospective_campaign as V
from tests.tools.alpha.test_hermes_delegated_specialists import CON, PRO, _brief, _claims
from tests.tools.alpha.test_operational_completion import OPS, terminal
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


# ------------------------------------------------------------------ third version: the forecast is committed before the price exists


def predecision(tmp_path, monkeypatch, **native) -> V.World:
    """A frozen third-version campaign of this commit, inside its window."""
    head = W14.STAGE_B.specialist_release(W14.STAGE_B.LINUX_PROFILE)[0]
    method = {"method_id": IC.SPECIALIST_METHOD, "method_sha256": B.method(PS.FIXTURE)}
    world = V.third(tmp_path, monkeypatch, release=head, native={"release": head, "method": method, **native})
    world.admit(*V.SCOPES)
    world.study("freeze", world.protocol)
    return world


def reserved(world: V.World, seconds: float, *ids: int) -> list[str]:
    world.at(seconds)
    world.pages = [[V.market(i, seconds + 3600, question=f"Will the Reds win match {i}?", description=f"Resolves Yes if the Reds win match {i}.\nOtherwise No.",
                             **V.YES_NO) for i in ids]]
    assert world.reserve()["counts"] == {"RESERVED": len(ids)}
    world.study("reserve")
    return [f"event:{i}" for i in ids]


def prepared_set(world: V.World, groups: list, name: str) -> Path:
    out = world.dir / name
    made = B.prepare_set(world.root, world.file({"events": {g: sources(world) for g in groups}}), out)
    assert (made["status"], made["cases"], made["safe_plans"], made["native_plan_limit"], made["provider_calls"]) == ("SET_PREPARED", len(groups), 2, 8, 0)
    assert str(world.dir) not in json.dumps(made)
    return out


def native_set(world: V.World, prepared: Path, base: Path, *, replies: dict | None = None, spoil: int | None = None) -> tuple[dict, dict, Path]:
    """The owner's part, played by the native synthetic owner: exact plans, one grant and two records per plan, one typed set digest, and the
    unchanged native batch. ``spoil`` gives that plan a grant that ends inside the native margin."""
    W14._need_custody()
    with pytest.MonkeyPatch.context() as patch, W14.STAGE_B.siwc_posix_root() as directory:
        assert W14.STAGE_B.specialist_fixture_hooks(patch, W14.APPROVED) == W14.STAGE_B.LINUX_PROFILE
        owner = W14.STAGE_B.SpecialistWorld(directory, pin=W14.APPROVED, release=W14.STAGE_B.specialist_release(W14.STAGE_B.LINUX_PROFILE))
        made = B.plans(world.root, prepared, W14.APPROVED, W14.WORK, owner.selection, base)
        assert (made["status"], made["approved"], made["provider_calls"], made["operator_records_needed"]) == ("PLANS_WRITTEN", False, 0, 2 * made["plans"])
        unsigned, inputs, mocks, listed = json.loads((base / "checklist.json").read_bytes()), {}, {}, []
        for number, row in enumerate(unsigned["plans"]):
            raw = Path(row["inputs"]["plan"]).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == row["plan_sha256"]
            owned = owner.owner_files(raw, **({"grant_path": owner.grant(raw, valid_until_ns=time.time_ns() + 100 * NS)} if number == spoil else {}))
            inputs[row["plan_sha256"]] = {**row["inputs"], "grant": str(owned["grant_path"]), "preflight_record": str(owned["preflight_record"]),
                                          "specialist_record": str(owned["specialist_record"])}
            mocks[row["plan_sha256"]] = owner.mock(*(dict(status=200, chunks=W14._stream(a, role=i, response_id=f"resp_synthetic_{number}_{i}"))
                                                     for i, a in enumerate((replies or {}).get(row["event_group"]) or answers())))
            listed.append({"plan_sha256": row["plan_sha256"], "contract": row["contract"],
                           "rubric_commitment": json.loads(owned["grant_path"].read_bytes())["rubric_commitment"]})
        (base / "sets").mkdir()
        blank = unsigned["batch_set"]
        whole = {**blank, "set_id": "fixture-set", "approved_by": "synthetic owner", "host_id": owner.host, "set_root": str(base / "sets"),
                 "valid_until_ns": time.time_ns() + 800 * NS, "plans": listed}
        (base / "inputs.json").write_text(json.dumps(inputs), encoding="utf-8")
        patch.setattr(OPS, "_release", lambda: world.plan["release"])
        (base / "blank.json").write_text(json.dumps(blank), encoding="utf-8")
        with pytest.raises(B.HC.CoopStop, match="^SET_INVALID$"):  # the unsigned list itself is never an approval
            B.OP._batch_admit(base / "blank.json", base / "inputs.json", base / "batch")
        path = base / "set.json"
        path.write_text(json.dumps(whole), encoding="utf-8")
        registry = Path(unsigned["registry"])
        with terminal(hashlib.sha256(path.read_bytes()).hexdigest()):
            result = B.OP.run_real_batch(path, base / "inputs.json", registry, Path(W14.APPROVED), Path(W14.WORK), base / "batch",
                                         mode=B.DS.CUSTODY_SYNTHETIC, mocks=mocks)
    receipts = {row["event_group"]: base / "batch" / f"plan-{i:02d}" for i, row in enumerate(unsigned["plans"])}
    return result, {g: p for g, p in receipts.items() if (p / "receipt.json").exists()}, registry


def test_v2_predecision_native_batch_preparation(tmp_path, monkeypatch, capsys):
    world = predecision(tmp_path, monkeypatch)
    groups = reserved(world, 600, 1, 2)
    out = prepared_set(world, groups, "set")
    c, listed = R.load(world.root), json.loads((out / "set.json").read_bytes())["events"]
    assert [e["event_group"] for e in listed] == groups and V.books_of(world) == 0

    # Each case is the exact reserved market, at the reservation instant, with the whole rule and without any price.
    for item in listed:
        event, facts = c["state"]["events"][item["event_group"]], B._event(c, item["event_group"])
        folder = out / item["folder"]
        case, grounding = json.loads((folder / "case.json").read_bytes()), B.SP.load_grounding(folder / "grounding")
        assert datetime.fromisoformat(facts["as_of"]) == PS.when(event["reserved_at"]) and case["question"]["source_cutoff"] == grounding["as_of"] == facts["as_of"]
        assert "".join(x["text"] for x in case["supplied"]["FORECASTER"]) == facts["rule"] and 'outcome index 0, labeled "Yes"' in case["research_question"]
        assert B._target(facts, grounding, case)["grounding_receipt_id"] == item["grounding_receipt_id"]
        text = (folder / "case.json").read_text(encoding="utf-8") + (folder / "grounding_case.json").read_text(encoding="utf-8")
        assert not any(word in text for word in ("reference_p0", "best_bid", "midpoint", "bestAsk"))
        B.OP.parse_real_case((folder / "case.json").read_bytes())
    first, second = (B._event(c, g) for g in groups)
    with pytest.raises(PS.StudyStop):
        B._target(second, B.SP.load_grounding(out / "event-01/grounding"), json.loads((out / "event-01/case.json").read_bytes()))
    # Both cases stand in one registry, so one native set can append to it plan after plan.
    records = B.AFR.load_and_verify_alpha_factory_registry(out / "alpha.sqlite3").snapshot
    assert {first["market_id"], second["market_id"]} <= set(re.findall(r"market:polymarket:\d+", repr(records)))

    # Missing rights, an old or a later source, an unknown market or too many markets stop before any native file exists.
    def refused(code: str, value: object, root=None) -> None:
        refuses(code, B.prepare_set, root or world.root, world.file(value), world.dir / "refused")
        assert not (world.dir / "refused").exists()
    refused("SOURCE_RIGHTS_UNRESOLVED", {"events": {groups[0]: sources(world, provider_transfer_allowed=False)}})
    refused("SOURCE_STALE", {"events": {groups[0]: sources(world, local_first_seen_time=T.at(600 - 86_401))}})
    refused("EVENT_NOT_WAITING", {"events": {"event:9": sources(world)}})
    refused("EVENT_NOT_WAITING", {"events": {}})
    refused("SOURCES_INVALID", {"events": {groups[0]: {"sources": []}}})
    late = dict(public_available_time=T.at(700), local_first_seen_time=T.at(700), ingestion_time=T.at(700))
    refuses("SOURCE_NOT_GROUNDED", B.prepare_set, world.root, world.file({"events": {groups[0]: sources(world, **late)}}), world.dir / "late")
    refuses("OUTPUT_OVERLAPS_INPUT", B.prepare_set, world.root, world.file({"events": {groups[0]: sources(world)}}), world.root / "inside")
    head = world.plan["release"]
    develop = V.third(tmp_path, monkeypatch, release=head, native={"release": head})  # without a frozen workflow only one plan at a time is safe
    develop.admit("DISCOVERY", "CAPTURE")
    develop.pages = [[V.market(i, 0, question=f"Will it rain on day {i}?", description="Resolves Yes if it rains.", **V.YES_NO) for i in (1, 2)]]
    develop.reserve()
    both = {g: sources(develop, public_available_time=T.at(-9000), local_first_seen_time=T.at(-8000)) for g in ("event:1", "event:2")}
    refuses("SET_ABOVE_CAPACITY", B.prepare_set, develop.root, develop.file({"events": both}), develop.dir / "two")
    assert B.prepare_set(develop.root, develop.file({"events": {"event:1": both["event:1"]}}), develop.dir / "one")["without_sources"] == 1

    # The plans come from the native command. What only the owner can add stays empty, and no software fills it in.
    made, seen = iter(("1" * 64, "2" * 64)), []

    def plan_real(case, grounding, scratch, pin, work, selection, *, mode):
        assert mode == B.DS.CUSTODY_SYNTHETIC and case.parent == grounding.parent
        scratch.mkdir()
        (scratch / "operator_plan.json").write_bytes(b"{}")
        seen.append(case.parent.name)
        digest = next(made)
        return {"status": "PLAN_WRITTEN", "plan_sha256": digest, "preflight_alias": f"sp-{digest[:32]}-p", "specialist_alias": f"sp-{digest[:32]}-g",
                "source_commit": world.plan["release"], "runtime_profile_sha256": "3" * 64, "code_identity": "code"}
    with monkeypatch.context() as patch:
        patch.setattr(B.OP, "plan_real", plan_real)
        answer = B.plans(world.root, out, world.dir, world.dir, world.dir / "selection.json", world.dir / "plans")
    assert (answer["owner_grants_needed"], answer["operator_records_needed"], answer["approved"], seen) == (2, 4, False, ["event-01", "event-02"])
    unsigned = json.loads((world.dir / "plans/checklist.json").read_bytes())
    assert unsigned["status"] == "UNSIGNED_NOTHING_APPROVED" and [p["event_group"] for p in unsigned["plans"]] == groups
    blank = unsigned["batch_set"]
    assert [k for k, v in blank.items() if v is None] and {k for k, v in blank.items() if v is None} == {"set_id", "approved_by", "host_id", "set_root", "valid_until_ns"}
    assert all(p["rubric_commitment"] is None for p in blank["plans"])
    assert all(p["inputs"][k] is None for p in unsigned["plans"] for k in ("grant", "preflight_record", "specialist_record"))
    refuses("SET_INVALID", B.ORS.validate_batch_set, blank)
    assert (unsigned["limits"]["safe_plans"], unsigned["limits"]["grant_seconds"], unsigned["limits"]["seconds_left_at_each_admission"]) == (2, 900, 300)

    # A changed case, another campaign or a market that is already disposed of gets no plan.
    case = out / "event-01/case.json"
    saved = case.read_bytes()
    case.chmod(0o600)
    case.write_bytes(saved.replace(b"Reds", b"Blue"))
    refuses("PREPARED_SET_INVALID", B.plans, world.root, out, world.dir, world.dir, world.dir / "s", world.dir / "changed")
    case.write_bytes(saved)
    listing = out / "set.json"
    listing.chmod(0o600)
    kept = listing.read_bytes()
    listing.write_bytes(N.canonical({**json.loads(kept), "plan_sha256": "0" * 64}) + b"\n")
    refuses("PREPARED_SET_INVALID", B.plans, world.root, out, world.dir, world.dir, world.dir / "s", world.dir / "foreign")
    listing.write_bytes(kept)
    world.study("missing")
    refuses("EVENT_NOT_WAITING", B.plans, world.root, out, world.dir, world.dir, world.dir / "s", world.dir / "late-plans")
    old = campaign(tmp_path, monkeypatch)
    refuses("THIRD_VERSION_ONLY", B.prepare_set, old.root, old.file({"events": {}}), old.dir / "x")
    for argv in (["prepare-set", "--root", "x"], ["plans", "--root", "x"]):
        assert B.main(argv) == 1 and json.loads(capsys.readouterr().out) == {"status": "REFUSED", "reason": "USAGE"}


def test_v2_predecision_immutable_forecast(tmp_path, monkeypatch):
    world = predecision(tmp_path, monkeypatch)
    one, two = reserved(world, 600, 1, 2)
    scratch, registry = native_batch(prepared(world, one), world.dir / "native")
    c = R.load(world.root)
    event, made = c["state"]["events"][one], B.verified(c, one, scratch, registry, accepted(scratch))
    producer = made["producer"]
    assert (made["p0"], producer["as_of"], producer["reservation_sha256"]) == ("0.9", event["reserved_at"], event["chunk_sha256"])
    assert PS.when(producer["oldest_source_at"]) == PS.when(T.at(-8000)) and producer["specialist_state"] == "FIXTURE_ACCEPTANCE_NOT_INDEPENDENT"

    # The reviewer's subject exists before any price, names the reservation through its source, and asking for it writes nothing.
    before = sorted(p.name for p in world.root.iterdir())
    named = B.subject(world.root, one, scratch, registry, world.file(accepted(scratch)))
    assert named["status"] == "AWAITING_INDEPENDENT_ACCEPTANCE" and sorted(p.name for p in world.root.iterdir()) == before

    # Another market, another rule, a native rejection, a missing acceptance or a changed byte gives no forecast.
    for call in (lambda: B.verified(c, two, scratch, registry, accepted(scratch)), lambda: B.verified(c, one, scratch, registry, None) or pytest.fail("x"),
                 lambda: B.verified(c, one, scratch, registry, accepted(scratch, decision="REJECTED")),
                 lambda: B.verified(c, one, scratch, registry, accepted(scratch, rubric_commitment="sha256:" + "0" * 64)),
                 lambda: B.verified(dict(c, plan={**c["plan"], "evidence_origin": PS.CAPTURED}), one, scratch, registry, accepted(scratch)),
                 lambda: B.verified(dict(c, plan={**c["plan"], "release": "f" * 40}), one, scratch, registry, accepted(scratch))):
        with pytest.raises(PS.StudyStop):
            call()
    receipt = scratch / "receipt.json"
    saved = receipt.read_bytes()
    receipt.chmod(0o600)
    receipt.write_bytes(saved.replace(b"0.9", b"0.8"))
    with pytest.raises(PS.StudyStop):
        B.verified(c, one, scratch, registry, accepted(scratch))
    receipt.write_bytes(saved)

    # Once journaled it is final, and it holds no price. A later batch for the same market is refused before it is even kept.
    world.tick(240)
    world.study("forecast", given(one, scratch, registry))
    entry = R.load(world.root)["entries"][-1]
    assert entry["kind"] == "FORECAST_COMMIT" and set(entry["body"]) == {"event_group", "p0", "source_sha256", "method_sha256", "cost_usd", "acceptance", "producer"}
    assert named["subject_sha256"] == C.forecast_subject(entry["body"]) and entry["body"]["cost_usd"] is None
    kept = len(list((world.root / "forecasts").iterdir()))
    refuses("FORECAST_REPEATED", world.study, "forecast", given(one, scratch, registry))
    assert len(list((world.root / "forecasts").iterdir())) == kept and V.books_of(world) == 0
    refuses("FORECASTS_NOT_COMMITTED", world.decide)

    # A refused maker gives no number, and nothing replaces it: the market is stated missing with that reason.
    broken = native_batch(prepared(world, two), world.dir / "broken", answers("1", "0.8", "0.95"))
    with pytest.raises(PS.StudyStop):
        world.study("forecast", given(two, *broken))
    world.study("missing")
    assert R.load(world.root)["entries"][-1]["body"] == {"event_group": two, "reason": "FORECAST_REFUSED"}
    refuses("FORECAST_REPEATED", world.study, "forecast", given(two, *broken))
    for _ in range(2):
        world.tick(1)
        world.decide()
        world.study("decide")

    # A good forecast that arrives after its bound is late, and a late forecast is a missing one.
    three = reserved(world, 2000, 3)[0]
    late = native_batch(prepared(world, three), world.dir / "late")
    world.tick(3001)
    refuses("FORECAST_LATE", world.study, "forecast", given(three, *late))
    world.study("missing")
    found = world.verify()
    assert found["forecast_attempts"]["admitted"] == 1 and sum(found["forecast_attempts"]["not_admitted"].values()) == 2
    assert found["report"]["sequence"]["committed_before_price"] == 1 and found["report"]["sequence"]["stated_missing"] == 2


def test_v2_predecision_integrated_workflow(tmp_path, monkeypatch):
    """Reservation, native cases, exact plans, one native set, both fixture reviews, commitment, fresh prices, payout, one look, cold replay."""
    W14._need_custody()
    world, spent = predecision(tmp_path, monkeypatch), {}

    def timed(name: str, call, *args, **kwargs):
        begun = time.monotonic()
        result = call(*args, **kwargs)
        spent[name] = round(time.monotonic() - begun, 2)
        return result
    groups = timed("reserve_and_journal", reserved, world, 600, 1, 2)
    out = timed("prepare_set_of_2", prepared_set, world, groups, "set")
    result, receipts, registry = timed("plans_and_native_set_of_2", native_set, world, out, world.dir / "native")
    assert (result["status"], result["plans_run"], sorted(receipts)) == ("RUN_COMPLETE", 2, groups)
    native = {p: p.read_bytes() for path in receipts.values() for p in sorted(path.rglob("*")) if p.is_file()}
    world.tick(900)
    refuses("FORECASTS_NOT_COMMITTED", world.decide)  # a finished native set is not a commitment
    both = {"forecasts": [given(g, receipts[g], registry)["forecasts"][0] for g in groups]}
    crossed = {"forecasts": [{**both["forecasts"][0], "batch": both["forecasts"][1]["batch"]}]}
    with pytest.raises(PS.StudyStop):
        world.study("forecast", crossed)  # one market's receipt never answers the other
    timed("verify_and_commit_2", world.study, "forecast", both)
    assert {p: p.read_bytes() for p in native} == native and V.books_of(world) == 0
    for n in (1, 2):
        world.tick(5)
        timed(f"decide_{n}", world.decide)
        timed(f"journal_decision_{n}", world.study, "decide")
    entries = R.load(world.root)["entries"]
    commits, decisions = ([e for e in entries if e["kind"] == k] for k in ("FORECAST_COMMIT", "DECIDE"))
    assert max(PS.when(e["at"]) for e in commits) <= min(PS.when(e["body"]["started_at"]) for e in decisions)
    assert all(e["body"]["measure"]["decision"] == "TRADE" for e in decisions)

    # A grant that ends inside the native margin stops its set. The plan before it keeps its receipt; the market behind it is missing.
    later = reserved(world, 4000, 3, 4)
    stopped, some, book = native_set(world, prepared_set(world, later, "later"), world.dir / "stopped", spoil=1)
    assert (stopped["status"], stopped["reason_code"], list(some)) == ("STOPPED", "SET_STOPPED", later[:1])
    world.study("forecast", given(later[0], some[later[0]], book))
    world.study("missing")
    world.tick(10)
    # The rule of the first market changed after its forecast, and it is not priced. The other one is priced without a measurement.
    world.pages = [[{**m, "description": m["description"] + " Amended."} if m["id"] == 3 or str(m["id"]) == "3" else m for m in world.pages[0]]]
    for state in ("TERMS_CHANGED", "USABLE"):
        assert world.decide()["counts"] == {state: 1}
        world.study("decide")
        world.tick(1)

    world.at(3 * 86400)
    world.study("close")
    world.chain.events = [(T.condition(i), (1_000_000, 0), START + 10_000 * NS, i) for i in (1, 2, 3, 4)]
    assert world.settle()["counts"] == {"FINAL_FULL": 4}
    world.at(3 * 86400 + 7200 + 86400)
    world.study("release")
    assert world.study("result")["evidence_class"] == "TECHNICAL_FIXTURE_MEASUREMENT"
    found = timed("cold_replay", world.verify)
    report = found["report"]
    assert (found["operations"], found["uncertain"]) == ({"DECISION": 4, "RESERVATION": 2, "SETTLEMENT": 1}, 0)
    assert report["sequence"] == {"reserved": 4, "committed_before_price": 3, "stated_missing": 1, "priced": 3, "undecided": 0, "review_recorded": False,
                                  "proposal": "PROPOSED_NOT_ACCEPTED", "without_measurement": {"FORECAST_MISSING": 1, "TERMS_CHANGED": 1}}
    assert (report["counts"]["enrolled"], report["counts"]["missing_forecast"], report["measurement"]["counts"]["enrolled"]) == (4, 2, 4)
    assert {"COST_UNKNOWN", "DECISION_MISSING"} <= set(report["measurement"]["blockers"]) and report["measurement"]["status"] != "PASS"
    gates = {g["gate"]: g["state"] for g in report["gates"]}
    assert (gates["EVIDENCE_ORIGIN"], gates["NATIVE_CONTINUITY"], gates["CANONICAL_STUDY_ACCEPTANCE"], gates["ALL_COSTS_AND_EXACT_FEES"]) == ("MISSING",) * 4
    assert (report["study_accepted"], report["hunter_or_p2"], report["paper_or_live"]) == (False, False, False)

    # Every kept native byte, commitment and reservation is checked again offline.
    commit = next(p for p in sorted((world.root / "journal").iterdir()) if json.loads(p.read_bytes())["kind"] == "FORECAST_COMMIT")
    for path, old_text, new_text in ((world.root / f"forecasts/{commits[0]['body']['producer']['evidence']:04d}/batch/receipt.json", b"0.9", b"0.8"),
                                     (commit, b'"p0":"0.9"', b'"p0":"0.8"'), (world.root / "reservations/0001/manifest.json", b'"terms_sha256":"', b'"terms_sha256":"0')):
        saved = path.read_bytes()
        assert old_text in saved
        path.chmod(0o600)
        path.write_bytes(saved.replace(old_text, new_text))
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(world.root)
        path.write_bytes(saved)
    assert world.verify() == found

    # What 223 markets would need. With sets of two it is 112 typed sets and 223 exact grants; eight per set is only the native ceiling.
    plan = C.predecision_plan(223, 9, 10, "1", T.WORKFLOW_V3)
    assert (plan["basis"], plan["set"]["safe_plans"], plan["set"]["native_plan_limit"], plan["blockers"]) == ("SCENARIO_NOT_FORECAST", 2, 8, [])
    assert (plan["reserved"]["NATIVE_P2_BATCH"]["sets"], plan["reserved"]["NATIVE_P2_BATCH"]["owner_grants"],
            plan["reserved"]["NATIVE_P2_BATCH"]["operator_records"]) == (112, 223, 446)
    assert plan["reserved"]["RESERVATION"]["operations"] + plan["reserved"]["DECISION"]["operations"] == 335 and plan["spend_usd"] == 0
    assert "OPERATIONS_ABOVE_CEILING" in C.predecision_plan(223, 9, 10, "1", {**T.WORKFLOW_V3, "approve_seconds": 400})["blockers"]
    assert "SCORED_COVERAGE_NOT_REACHED" in C.predecision_plan(223, 1, 2, "1", T.WORKFLOW_V3)["blockers"]
    assert "CAPTURE_SLOWER_THAN_PLANNED" in C.predecision_plan(223, 9, 10, "3", T.WORKFLOW_V3)["blockers"]
    print(json.dumps({"fixture_rehearsal_seconds": spent}))


# ------------------------------------------------------------------ development version: the same order from an empty root, without a holdout


def development(tmp_path, monkeypatch, *, origin: str = PS.FIXTURE, **native) -> V.World:
    """An admitted, empty development root of this commit. It has no protocol yet, and no holdout document is made anywhere."""
    head = W14.STAGE_B.specialist_release(W14.STAGE_B.LINUX_PROFILE)[0]
    method = {"method_id": IC.SPECIALIST_METHOD, "method_sha256": B.method(origin)}
    return V.development(tmp_path, monkeypatch, release=head, evidence_origin=origin, native={"release": head, "method": method, "evidence_origin": origin, **native})


def clocked(world: V.World, monkeypatch) -> R.Ports:
    """The real ports, whose transports stay blocked by ``offline``, read at this world's fixed time."""
    native = R.Ports.now
    monkeypatch.setattr(R.Ports, "now", lambda self: world.ns if self.read is None else native(self))
    return R.Ports()


def test_v2_development_rehearsal_forecast(tmp_path, monkeypatch, capsys):
    # With recorded evidence nothing is reserved before every approval and the outside review of this exact plan and protocol stand.
    real = development(tmp_path, monkeypatch, origin=PS.CAPTURED)
    ports = clocked(real, monkeypatch)
    refuses("MIXED_EVIDENCE_ORIGIN", real.admit, "DISCOVERY")  # fixture transports never admit a recorded plan
    real.admit("DISCOVERY", ports=ports)
    real.at(600)
    refuses("REHEARSAL_NOT_STARTED", R.reserve, real.root, ports, True)
    start = {"protocol": real.protocol, "review": None}
    refuses("SCOPE_NOT_ADMITTED", R.study, real.root, "start", real.file(start), ports)
    for scope in ("CAPTURE", "STUDY", "SETTLEMENT", "CHANNEL"):
        real.admit(scope, ports=ports)
    refuses("DEVELOPMENT_REVIEW_MISSING", R.study, real.root, "start", real.file(start), ports)
    packet = real.dir / "packet.json"
    refuses("USAGE", R.review, real.root, packet)
    named = R.review(real.root, packet, real.file(real.protocol))
    raw = N.digest(N.read_bytes(real.root / "plan.json"))
    assert named["subject_sha256"] == C.development_subject(raw, real.protocol) and (named["subject_kind"], named["accepted"]) == (C.DEVELOPMENT_REVIEW, False)
    good = {**T.acceptance(C.DEVELOPMENT_REVIEW, named["subject_sha256"], T.at(500)), "release": real.plan["release"]}
    for code, review in (("DEVELOPMENT_REVIEW_INVALID", {**good, "subject_sha256": "0" * 64}), ("REVIEWER_NOT_INDEPENDENT", {**good, "accepted_by": "Fixture Owner"}),
                         ("DEVELOPMENT_REVIEW_INVALID", {**good, "accepted_at": T.at(700)}), ("DEVELOPMENT_REVIEW_INVALID", {**good, "evidence_origin": PS.FIXTURE})):
        refuses(code, R.study, real.root, "start", real.file({**start, "review": review}), ports)
    changed = copy.deepcopy(real.protocol)
    changed["native"]["decision_rule"]["min_edge"] = "0.25"  # an approval or review of one protocol is not one of another
    refuses("DEVELOPMENT_REVIEW_INVALID", R.study, real.root, "start", real.file({"protocol": changed, "review": good}), ports)
    again = {**good, "subject_sha256": C.development_subject(raw, changed)}
    refuses("PROTOCOL_NOT_APPROVED", R.study, real.root, "start", real.file({"protocol": changed, "review": again}), ports)
    assert not (real.root / "markers").exists() and not (real.root / "journal").exists()
    R.study(real.root, "start", real.file({**start, "review": good}), ports)
    facts = R._reservation_check(R.load(real.root), real.ns)  # now, and only now, the first set of one could be read
    assert (facts["role"], facts["limits"]["max_markets"], facts["cohort"]) == ("DEVELOPMENT", 1, "UP_TO_2H")
    refuses("MIXED_EVIDENCE_ORIGIN", real.reserve)
    real.at(8 * 86400)
    with pytest.raises(PS.StudyStop):  # after the rights, the fee review or the window ends there is no reservation
        R._reservation_check(R.load(real.root), real.ns)

    # A fixture root: reservation, then the native cases and the unsigned plan list, for one market and from nothing else.
    world = development(tmp_path, monkeypatch)
    V.begun(world)
    one = reserved(world, 600, 1)[0]
    event = R.load(world.root)["state"]["events"][one]
    out = prepared_set(world, [one], "first")
    facts = B._event(R.load(world.root), one)
    case = json.loads((out / "event-01/case.json").read_bytes())
    assert datetime.fromisoformat(case["question"]["source_cutoff"]) == PS.when(event["reserved_at"])
    assert "".join(x["text"] for x in case["supplied"]["FORECASTER"]) == facts["rule"] and V.books_of(world) == 0
    typed = {"event_group": one, "p0": "0.9", "cost_usd": "0"}
    for code, value in (("INPUT_INVALID", {"forecasts": [typed]}), ("INPUT_INVALID", {"forecasts": []})):  # a number typed by hand has no way in
        refuses(code, world.study, "forecast", value)
    refuses("SOURCE_RIGHTS_UNRESOLVED", B.prepare_set, world.root, world.file({"events": {one: sources(world, provider_transfer_allowed=False)}}), world.dir / "no")

    # The native set, its verified receipt and both reviews. Every attempt is kept, refused ones too.
    result, receipts, registry = native_set(world, out, world.dir / "native")
    assert (result["status"], list(receipts)) == ("RUN_COMPLETE", [one])
    world.tick(700)
    scratch = receipts[one]
    with pytest.raises(PS.StudyStop):
        world.study("forecast", given(one, scratch, registry, specialist_acceptance=accepted(scratch, decision="REJECTED")))
    cut = world.dir / "cut"
    _copy(scratch, cut)
    (cut / "receipt.json").chmod(0o600)
    (cut / "receipt.json").write_bytes((cut / "receipt.json").read_bytes().replace(b"0.9", b"0.8"))
    with pytest.raises(PS.StudyStop):
        world.study("forecast", given(one, cut, registry, specialist_acceptance=accepted(scratch)))
    assert world.verify()["refused_attempts"] == {"REFUSED_AGAIN_FOR_THE_SAME_REASON": 2}
    world.study("forecast", given(one, scratch, registry))
    refuses("FORECAST_REPEATED", world.study, "forecast", given(one, scratch, registry))
    found = world.verify()
    assert (found["forecast_attempts"]["admitted"], found["refused_attempts"]) == (1, {"REFUSED_AGAIN_FOR_THE_SAME_REASON": 2})
    entry = next(e["body"] for e in R.load(world.root)["entries"] if e["kind"] == "FORECAST_COMMIT")
    assert entry["p0"] == "0.9" and entry["producer"]["reservation_sha256"] == event["chunk_sha256"] and entry["cost_usd"] is None

    # A refused attempt whose kept copy is incomplete cannot be checked and is counted as that; one whose reason changed stops verification.
    first = world.root / "forecasts/0001"
    record, reason = first / "record.json", first / "refused.json"
    saved = record.read_bytes()
    record.unlink()
    assert world.verify()["refused_attempts"] == {"REFUSED_AGAIN_FOR_THE_SAME_REASON": 1, "UNVERIFIABLE_INCOMPLETE_COPY": 1}
    record.write_bytes(saved)
    kept = reason.read_bytes()
    reason.chmod(0o600)
    reason.write_bytes(kept.replace(json.loads(kept)["reason"].encode(), b"ANOTHER_REASON"))
    refuses("REFUSAL_MISMATCH", world.verify)
    reason.write_bytes(kept)
    assert world.verify() == found


def _copy(source: Path, target: Path) -> None:
    for path in sorted(source.rglob("*")):
        place = target / path.relative_to(source)
        if path.is_file():
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(path.read_bytes())


def test_v2_development_integrated_development(tmp_path, monkeypatch, capsys):
    """Empty root, census, start, a set of one, a set of two with a missing and a refused market, finite end, payouts, cold verification."""
    world = development(tmp_path, monkeypatch)
    empty = world.root
    for call in (lambda: R.study(empty, "reserve", None, world.ports), lambda: R.reserve(empty, world.ports, True), lambda: R.verify(empty)):
        with pytest.raises((PS.StudyStop, N.Refused, OSError, ValueError)):
            call()
    world.admit(*V.SCOPES)
    world.at(-600)
    world.pages = [[V.market(i, 3000, **V.YES_NO) for i in (1, 2, 3)]]
    R._attempt(world.root, "CENSUS", world.ports, True, "UP_TO_2H")
    world.study("start", {"protocol": world.protocol, "review": None})

    def never_a_holdout() -> None:
        """Every entrypoint that could turn this root into a study refuses, in every phase."""
        v3 = V.third(world.dir, monkeypatch, release=world.plan["release"], native={"release": world.plan["release"]})
        monkeypatch.setattr(R, "_release", lambda: world.plan["release"])
        for step, value in (("freeze", v3.protocol), ("witness", {}), ("enrol", None), ("close", None), ("release", None), ("result", None)):
            refuses("DEVELOPMENT_NEVER_QUALIFIES", world.study, step, value)
        refuses("DEVELOPMENT_NEVER_QUALIFIES", R.develop, world.root, world.file({}), world.dir / "rows.json")
        for call in (world.chunk, world.settle):  # the older price-first operation, and payouts for a holdout
            with pytest.raises(PS.StudyStop):
                call()
        refuses("PLAN_CHANGED", world.admit, "DISCOVERY", plan=v3.plan)
        refuses("SCOPE_ALREADY_ADMITTED", world.admit, "DISCOVERY")
    never_a_holdout()
    if B.os.name != "posix":
        W14._need_custody()

    # One market first: reservation, case, native plan, grant, two records, typed set, receipt, commitment, one fresh price.
    one = reserved(world, 600, 1)[0]
    result, receipts, registry = native_set(world, prepared_set(world, [one], "first"), world.dir / "native-1")
    assert (result["status"], result["plans_run"]) == ("RUN_COMPLETE", 1)
    world.tick(700)
    refuses("FORECASTS_NOT_COMMITTED", world.decide)
    world.study("forecast", given(one, receipts[one], registry))
    world.tick(5)
    assert world.decide()["counts"] == {"USABLE": 1}
    world.study("decide")
    refuses("WINDOW_OPEN", world.study, "finish")

    # Then two. The second plan's grant ends inside the native margin, so its market has no receipt and is stated missing.
    later = reserved(world, 4000, 2, 3)
    stopped, some, book = native_set(world, prepared_set(world, later, "second"), world.dir / "native-2", spoil=1)
    assert (stopped["status"], stopped["reason_code"], list(some)) == ("STOPPED", "SET_STOPPED", later[:1])
    world.tick(700)
    with pytest.raises(PS.StudyStop):
        world.study("forecast", given(later[1], some[later[0]], book))  # one market's receipt never answers the other
    world.study("forecast", given(later[0], some[later[0]], book))
    world.study("missing")
    world.tick(5)
    world.pages = [[{**m, "description": m["description"] + " Amended."} if str(m["id"]) == "2" else m for m in world.pages[0]]]
    assert world.decide()["counts"] == {"TERMS_CHANGED": 1}
    world.study("decide")
    world.tick(1)
    world.change = lambda body, n: {**body, "timestamp": str(int(body["timestamp"]) - 31_000)}
    assert world.decide()["counts"] == {"STALE_AT_RECEIPT": 1}
    world.change = lambda body, n: body
    world.study("decide")
    refuses("REHEARSAL_SETS_USED", world.reserve)
    never_a_holdout()
    world.study("finish")
    never_a_holdout()

    world.at(3 * 3600)
    world.chain.events = [(T.condition(i), (1_000_000, 0), START + 10_000 * NS, i) for i in (1, 2, 3)]
    world.settle(True)
    found = world.verify()
    report = found["report"]
    assert found["operations"] == {"CENSUS": 1, "DECISION": 3, "RESERVATION": 2, "SETTLEMENT": 1} and found["uncertain"] == 0
    assert (report["status"], report["phase"], report["counts"]["enrolled"], report["counts"]["traded"]) == ("DEVELOPMENT_ONLY", "REHEARSED", 3, 1)
    assert report["sequence"] == {"reserved": 3, "committed_before_price": 2, "stated_missing": 1, "priced": 1, "undecided": 0,
                                  "without_measurement": {"STALE_AT_RECEIPT": 1, "TERMS_CHANGED": 1}}
    assert found["settlements"] == {"FINAL_FULL": 3} and not any(report[k] for k in ("qualifies_for_holdout", "study_accepted", "hunter_or_p2", "paper_or_live"))
    assert found["refused_attempts"] == {"REFUSED_AGAIN_FOR_THE_SAME_REASON": 1} and "gates" not in report and "measurement" not in report
    assert R.next_step(world.root, world.ports)["step"] == "VERIFY"

    # The packet for a reviewer: what was seen, what is missing, which events later roots must leave out. It accepts nothing.
    out = world.dir / "packet.json"
    made = R.review(world.root, out)
    packet = json.loads(out.read_bytes())
    assert (made["accepted"], packet["status"], packet["qualifies_for_holdout"]) == (False, "AWAITING_INDEPENDENT_REVIEW", False)
    assert packet["groups_for_used_elsewhere"] == ["event:1", "event:2", "event:3", "event:elsewhere"] and packet["continuity"]["native_continuity_gate"] == "BLOCKED"
    assert packet["supply"]["cohorts"]["UP_TO_2H"]["eligible_groups"] == 3 and packet["power"]["targets"][0]["enrolled"] == 223
    refuses("OUTPUT_OVERLAPS_INPUT", R.review, world.root, out)
    assert {r["item"] for r in R.checklist(world.root, world.ports)["items"]} and str(world.dir) not in json.dumps(made)

    # Its journal, plan or protocol inside another root, or under another name, is refused; so is any changed kept byte.
    start = next(p for p in sorted((world.root / "journal").iterdir()) if json.loads(p.read_bytes())["kind"] == "START")
    commits = [e["body"]["producer"]["evidence"] for e in R.load(world.root)["entries"] if e["kind"] == "FORECAST_COMMIT"]
    for path, old_text, new_text in ((world.root / "plan.json", C.PLAN_SCHEMA_DEVELOPMENT.encode(), C.PLAN_SCHEMA_V3.encode()),
                                     (world.root / "plan.json", C.DEVELOPMENT_PURPOSE.encode(), C.PURPOSE.encode()),
                                     (start, C.PROTOCOL_SCHEMA_DEVELOPMENT.encode(), C.PROTOCOL_SCHEMA_V3.encode()), (start, b'"START"', b'"FREEZE"'),
                                     (world.root / f"forecasts/{commits[0]:04d}/batch/receipt.json", b"0.9", b"0.8"),
                                     (world.root / "census/0001/manifest.json", b'"ROWS":3', b'"ROWS":4'),
                                     (world.root / "decisions/0001/manifest.json", b'"USABLE"', b'"TERMS_CHANGED"')):
        saved = path.read_bytes()
        assert old_text in saved, path.name
        path.chmod(0o600)
        path.write_bytes(saved.replace(old_text, new_text))
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(world.root)
        path.write_bytes(saved)
    assert world.verify() == found
    holdout = V.third(tmp_path, monkeypatch, release=world.plan["release"], native={"release": world.plan["release"]})
    holdout.admit(*V.SCOPES)
    for step in ("start", "finish"):
        refuses("DEVELOPMENT_PLAN_ONLY", holdout.study, step, {"protocol": world.protocol, "review": None} if step == "start" else None)
    refuses("DEVELOPMENT_NEVER_QUALIFIES", holdout.study, "freeze", world.protocol)
    (holdout.root / "journal").mkdir(mode=0o700)
    (holdout.root / "journal" / start.name).write_bytes(start.read_bytes())
    with pytest.raises(PS.StudyStop):
        R.load(holdout.root)

    # The commands of a later, separately approved rehearsal, in their order; each refuses here without a root, a file or the network flag.
    for argv in (["census", "--root", str(world.root), "--cohort", "UP_TO_2H"], ["reserve", "--root", str(world.root)], ["decide", "--root", str(world.root)]):
        assert R.main(argv) == 1 and json.loads(capsys.readouterr().out)["reason"] == "NETWORK_NOT_ENABLED"
    assert R.main(["verify", "--root", str(world.root)]) == 0 and json.loads(capsys.readouterr().out)["qualifies_for_holdout"] is False
