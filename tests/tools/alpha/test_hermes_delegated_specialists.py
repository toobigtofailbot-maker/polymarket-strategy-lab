"""S10-HERMES-DELEGATED-SPECIALISTS-01 R007-R012: witnessed pinned children -> grounded cooperation -> Alpha episode.

Chain under test (all native, offline): real SRC-01 scratch from the unmodified SRC-01 CLI -> operator
``run`` -> real pinned upstream ``delegate_task`` (two witnessed leaf children, scripted provider
boundary only) -> ``research_cooperation.assess_question`` -> ``build_research_episode`` ->
``append_alpha_factory_records`` -> cold ``load_and_verify_alpha_factory_registry``. The registry is an
isolated copy seeded by the native test helper (one source, one candidate, one family); nothing here
creates a candidate or family. Evidence class OFFLINE_NATIVE_DELEGATION_TEST_ONLY; no research quality,
real provider or Alpha claim is made. The pin comes from ``POLYMARKET_HERMES_PIN_ROOT``; without it the
pinned tests skip.
"""
from __future__ import annotations

import ast
import copy
import json
import os
from pathlib import Path
import shutil
import socket

import pytest

from src.data_layer.analytical_research import alpha_factory as AF
from src.data_layer.analytical_research import alpha_factory_registry as AFR
from src.data_layer.analytical_research import research_cooperation as HC
from src.data_layer.analytical_research import source_grounding as SG
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS
from src.research_runtime.hermes_controlled_runtime import runner as RUNNER
from src.research_runtime.hermes_controlled_runtime.policy import DelegatedSpecialistsPolicy
from tests.data_layer.analytical_research.test_alpha_discovery import _alpha_registry, _pit_store
from tests.tools.alpha.test_source_grounding import AS_OF, QUERIES, RULES, _mid, _pit_records, _policy_mapping, _sha, _source
from tools.alpha import run_hermes_delegated_specialists as OP
from tools.alpha import run_source_grounding as SGCLI

PIN = os.environ.get("POLYMARKET_HERMES_PIN_ROOT")
pinned = pytest.mark.skipif(not PIN, reason="POLYMARKET_HERMES_PIN_ROOT not set: exact pinned Hermes checkout absent")
REPO_ROOT = Path(__file__).resolve().parents[3]
CUTOFF = "2026-06-01T00:00:00Z"
PRO = "the leading indicator moved toward the YES outcome"
CON = "the indicator stalled and points toward NO"
FAKE = "the indicator tripled overnight and settled the question"


def _brief(line):
    filler = "This synthetic briefing paragraph exists only so the archived page passes the length gate. " * 3
    return f"<html><body><h1>Synthetic briefing for cpi</h1><p>Observers say {line}.</p><p>{filler}</p></body></html>".encode()


def _claims(cid, prop, stance, label, excerpt):
    return json.dumps({"claims": [{"claim_id": cid, "proposition_id": prop, "stance": stance,
                                   "text": "Synthetic research claim.",
                                   "citations": [{"source_label": label, "excerpt": excerpt}]}]})


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    """Real SRC-01 scratch plus the seeded native Alpha registry it froze (source + candidate + family)."""
    base = tmp_path_factory.mktemp("w01_inputs")
    pit = _pit_store(base, _pit_records())
    alpha = _alpha_registry(base, [("cpi", None)])

    def put(name, data):
        path = (base / name).resolve()
        path.write_bytes(data)
        return path
    rules = [{"market_id": _mid(s), "file": str(put(f"rule-{s}.txt", t.encode()))} for s, t in RULES.items()]
    sources = [_source(f"cpi-{kind}", "cpi", put(f"cpi-{kind}.html", _brief(line)), _brief(line))
               for kind, line in (("pro", PRO), ("con", CON))]
    late = _brief("a late revision arrived after the morning cutoff")
    sources.append(_source("cpi-late", "cpi", put("cpi-late.html", late), late, source_publish_time="2026-05-31T12:00:00Z",
                           public_available_time="2026-05-31T12:00:00Z", local_first_seen_time="2026-05-31T13:00:00Z",
                           ingestion_time="2026-05-31T13:00:01Z"))
    queries = [{"query_id": q, "text": t, "category_hint": c, "relevant_market_ids": [_mid(s) for s in rel]}
               for q, t, c, rel in QUERIES]
    src_case = {"schema_id": SG.CASE_SCHEMA, "case_label": "w01-grounding", "corpus_class": "SANITIZED_SYNTHETIC",
                "pit_store": str(pit), "alpha_registry": str(alpha), "policy": _policy_mapping(), "as_of": AS_OF,
                "rule_texts": rules, "sources": sources, "queries": queries}
    case_path = base / "src-case.json"
    case_path.write_text(json.dumps(src_case), encoding="utf-8")
    scratch = (tmp_path_factory.mktemp("w01_src") / "grounding").resolve()
    assert SGCLI.main(["run", "--case", str(case_path), "--scratch-dir", str(scratch)]) == 0
    records = {type(e.record).__name__: e.record_id for e in AFR.load_and_verify_alpha_factory_registry(alpha).snapshot.entries}
    receipt = json.loads((scratch / "receipt.json").read_text(encoding="utf-8"))
    return {"scratch": scratch, "registry": alpha, "base": base, "receipt": receipt,
            "candidate": receipt["core"]["alpha_join"]["joined"][0]["candidate_id"],
            "family": records["HypothesisFamily"], "source": records["ResearchSourceReference"]}


def _case(seeded, *, forecaster=None, falsifier=None, allowlist=("cpi-pro", "cpi-con"), cutoff=CUTOFF):
    def script(content):
        return {"mode": "reply", "content": content, "prompt_tokens": 64, "completion_tokens": 64, "seconds": 0}
    return {"schema_id": OP.CASE_SCHEMA,
            "question": {"question_id": "q-w01-cpi", "market_id": _mid("cpi"), "candidate_id": seeded["candidate"],
                         "source_cutoff": cutoff, "rule_sha256": _sha(RULES["cpi"].encode()),
                         "source_allowlist": list(allowlist)},
            "research_question": "Does the admitted public briefing support the cpi market outcome?",
            "hypothesis_family_id": seeded["family"], "source_reference_ids": [seeded["source"]],
            "evidence_lanes": ["FUNDAMENTAL"],
            "scripted_children": {"FORECASTER": script(forecaster or _claims("f1", "p1", "FOR", "cpi-pro", PRO)),
                                  "FALSIFIER": script(falsifier or _claims("x1", "p2", "AGAINST", "cpi-con", CON))}}


def _write_case(tmp_path, case, name="case.json"):
    path = (tmp_path / name).resolve()
    path.write_text(json.dumps(case), encoding="utf-8")
    return path


def _registry_copy(seeded, tmp_path, name="target.sqlite3"):
    target = (tmp_path / name).resolve()
    shutil.copyfile(seeded["registry"], target)
    return target


def _rows(path):
    return AFR.load_and_verify_alpha_factory_registry(path).snapshot.total_rows


def _cli(*argv):
    return OP.main([str(a) for a in argv])


@pytest.fixture(scope="module")
def delivered(seeded, tmp_path_factory):
    """One real operator run: pinned delegation -> grounding -> Alpha append, then stdout result."""
    work = tmp_path_factory.mktemp("w01_run")
    registry = _registry_copy(seeded, work)
    case_path = _write_case(work, _case(seeded))
    scratch = (work / "scratch").resolve()
    rows_before = _rows(registry)
    result = OP.run(case_path, seeded["scratch"], registry, scratch, Path(PIN))
    return {"result": result, "registry": registry, "case": case_path, "scratch": scratch, "rows_before": rows_before,
            "receipt": json.loads((scratch / "receipt.json").read_text(encoding="utf-8")), "work": work}


def _ground_ctx(seeded, tmp_path):
    scratch = (tmp_path / "frozen").resolve()
    OP.freeze(seeded["scratch"], _write_case(tmp_path, _case(seeded), "frozen-case.json"), scratch)
    return OP.ground(scratch)


def _rebody(body, index, summary):
    """A self-consistent witness body whose child ``index`` returned ``summary`` (as a real child could)."""
    body = copy.deepcopy(body)
    child = body["children"][index]
    child["summary"], child["summary_sha256"] = summary, SG.sha256_hex(summary.encode("utf-8"))
    body["stable_binding"] = DS._stable_binding(DelegatedSpecialistsPolicy(), body, body["children"])
    return body


@pinned
def test_existing_grounded_cooperation_citations_are_reused(delivered, seeded, tmp_path):
    result, receipt = delivered["result"], delivered["receipt"]
    assert result["status"] == "RUN_COMPLETE" and result["cooperation_outcome"] == "CITATIONS_VERIFIED_REVIEW_REQUIRED"
    assert SGCLI.verify(seeded["scratch"])["status"] == "VERIFIED"
    assert receipt["core"]["grounding_receipt_id"] == seeded["receipt"]["receipt_id"]
    coop = receipt["core"]["cooperation"]["cooperation"]
    assert {c["status"] for c in coop["claims"]} == {HC.SUPPORTED}
    assert all(x["quote_verified"] is True for c in coop["claims"] for x in c["citations"])
    roles = receipt["core"]["cooperation"]["roles"]
    assert [r["role"] for r in roles] == ["FORECASTER", "FALSIFIER"] and {r["status"] for r in roles} == {"ROLE_ADMITTED"}
    # The historical 40-case synthetic operator is untouched and not reused as research quality.
    assert HC.BENCHMARK_MIN_CASES == 40 and HC.SPECIALIST_ORIGIN == "CALLER_SUPPLIED_NOT_INDEPENDENTLY_VERIFIED"
    assert "benchmark" not in receipt["core"]
    # Native checker rejects a fabricated quote, a non-allowlisted source and a post-cutoff source.
    case, ctx, grounding_id, _ = _ground_ctx(seeded, tmp_path)
    body = receipt["core"]["witness_body"]
    for index, summary, reason in (
            (0, _claims("f1", "p1", "FOR", "cpi-pro", FAKE), "COOPERATION_NOT_GROUNDED:INCONCLUSIVE"),
            (1, _claims("x1", "p2", "AGAINST", "cpi-late", "a late revision arrived"), "COOPERATION_NOT_GROUNDED:INCONCLUSIVE"),
            (0, '{"claims": [], "role": "FALSIFIER"}', "CHILD_OUTPUT_SCHEMA_INVALID"),
            (1, "not json at all", "CHILD_OUTPUT_NOT_JSON")):
        with pytest.raises(SG.GroundingStop, match=reason):
            OP.derive(_rebody(body, index, summary), case, ctx, grounding_id)
    late_case = dict(case, question=dict(case["question"], source_allowlist=["cpi-pro", "cpi-con", "cpi-late"],
                                         source_cutoff="2026-05-31T06:00:00Z"))
    late_body = _rebody(dict(body, source_binding_sha256=OP.source_binding(late_case, grounding_id)), 1,
                        _claims("x1", "p2", "AGAINST", "cpi-late", "a late revision arrived"))
    with pytest.raises(HC.CoopStop, match="COOPERATION_NOT_GROUNDED:INCONCLUSIVE"):
        OP.derive(late_body, late_case, ctx, grounding_id)


@pinned
def test_actual_alpha_registry_consumer_append_and_cold_replay(delivered, seeded, tmp_path):
    result, registry = delivered["result"], delivered["registry"]
    assert result["append_status"] == "REGISTRY_APPEND_COMMITTED"
    cold = AFR.load_and_verify_alpha_factory_registry(registry)
    assert cold.is_valid and cold.snapshot.total_rows == delivered["rows_before"] + 1
    head = cold.snapshot.entries[-1]
    assert head.record_id == result["episode_id"] and head.record_kind == "RESEARCH_EPISODE"
    assert cold.snapshot.head_entry_hash == delivered["receipt"]["core"]["registry_head_after"]
    episode = head.record
    assert episode.candidate_id == seeded["candidate"] and episode.hypothesis_family_id == seeded["family"]
    assert episode.source_reference_ids == (seeded["source"],)
    assert seeded["receipt"]["receipt_id"] in episode.deterministic_evidence_refs
    assert episode.producer_receipt_ref == delivered["receipt"]["core"]["witness_body"]["stable_binding"]
    # Second full run (new scratch, new native child sessions) yields the same episode: idempotent append.
    again = OP.run(delivered["case"], seeded["scratch"], registry, (tmp_path / "scratch2").resolve(), Path(PIN))
    assert again["status"] == "RUN_COMPLETE" and again["append_status"] == "REGISTRY_APPEND_IDEMPOTENT"
    assert again["episode_id"] == result["episode_id"] and again["witness_id"] != result["witness_id"]
    assert _rows(registry) == delivered["rows_before"] + 1
    # Repeat over the same scratch: cold-verified, nothing re-run or re-written.
    repeat = OP.run(delivered["case"], seeded["scratch"], registry, delivered["scratch"], Path(PIN))
    assert repeat["status"] == "IDEMPOTENT_VERIFIED" and _rows(registry) == delivered["rows_before"] + 1
    assert OP.verify(delivered["scratch"], registry)["status"] == "VERIFIED"


@pinned
def test_alpha_rejects_forged_witness_or_broken_lineage(delivered, seeded, tmp_path):
    case, ctx, grounding_id, frozen_registry = _ground_ctx(seeded, tmp_path)
    registry = _registry_copy(seeded, tmp_path)
    rows = _rows(registry)
    body = delivered["receipt"]["core"]["witness_body"]
    forged = DS.DelegationWitness(delivered["receipt"]["core"]["witness_id"], json.dumps(body, sort_keys=True))
    with pytest.raises(HC.CoopStop, match="WITNESS_NOT_HOST_ISSUED|WITNESS_TAMPERED|WITNESS_ALREADY_CONSUMED"):
        OP.consume_witness(forged, case, ctx, grounding_id, registry, frozen_registry)
    with pytest.raises(HC.CoopStop, match="WITNESS_NOT_HOST_ISSUED"):
        OP.consume_witness(body, case, ctx, grounding_id, registry, frozen_registry)  # self-assigned receipt
    digest_changed = copy.deepcopy(body)
    digest_changed["children"][1]["summary_sha256"] = "0" * 64  # event/output digest tamper
    tampered = (
        ("WITNESS_SOURCE_BINDING_MISMATCH", dict(body, source_binding_sha256="0" * 64)),
        ("WITNESS_ROLE_LINEAGE_INVALID", dict(body, children=[dict(body["children"][0], role="FALSIFIER"),
                                                              body["children"][1]])),
        ("WITNESS_ROLE_LINEAGE_INVALID", digest_changed),
        ("WITNESS_STABLE_BINDING_MISMATCH", dict(body, stable_binding=DS.BINDING_PREFIX + "0" * 64)),
        ("WITNESS_BODY_INVALID", dict(body, policy_id="hermesdelegatedpolicy:sha256:" + "0" * 64)),
    )
    for code, bad in tampered:
        with pytest.raises(HC.CoopStop, match=code):
            OP.derive(bad, case, ctx, grounding_id)
    bad_case = {"CANDIDATE_NOT_IN_LINEAGE": dict(case, question=dict(case["question"], candidate_id="alphacandidate:sha256:" + "0" * 64)),
                "FAMILY_NOT_IN_LINEAGE": dict(case, hypothesis_family_id="alphafamily:sha256:" + "0" * 64),
                "SOURCE_REFERENCE_NOT_IN_LINEAGE": dict(case, source_reference_ids=["alphasource:sha256:" + "0" * 64])}
    for code, changed in bad_case.items():
        with pytest.raises(HC.CoopStop, match=code):
            OP._registry_lineage(registry, frozen_registry, changed, ctx)
    outsider = (tmp_path / "outsider.sqlite3").resolve()
    assert AFR.initialize_alpha_factory_registry(outsider).is_valid
    with pytest.raises(HC.CoopStop, match="REGISTRY_LINEAGE_MISMATCH"):
        OP._registry_lineage(outsider, frozen_registry, case, ctx)
    with pytest.raises(HC.CoopStop, match="REGISTRY_LINEAGE_MISMATCH"):
        OP._registry_lineage(registry, None, case, ctx)  # missing predecessor registry
    # Through the public run path: an outsider registry is refused after a genuine witnessed run, with no write.
    outsider_rows = _rows(outsider)
    refused = OP.run_safe(type("A", (), {"command": "run", "case": delivered["case"], "grounding_scratch": seeded["scratch"],
                                          "registry": outsider, "scratch_dir": (tmp_path / "s-out").resolve(),
                                          "pin_root": Path(PIN)})())
    assert refused == {"status": "STOPPED", "reason_code": "REGISTRY_LINEAGE_MISMATCH"}
    assert _rows(outsider) == outsider_rows and _rows(registry) == rows


@pinned
def test_engineering_only_no_product_network_or_credentials(delivered, monkeypatch, tmp_path):
    core = delivered["receipt"]["core"]
    assert core["provider_invocations"] == "ZERO_REAL_PROVIDER_INVOCATIONS"
    assert core["delegation_receipt"]["network_attempts_denied"] >= 1 and core["witness_body"]["transport"] == \
        "OFFLINE_SCRIPTED_PROVIDER_BOUNDARY"
    assert delivered["result"]["network_attempts"] == 0
    # The worker env is a closed allowlist; nothing (credentials included) is inherited from the host.
    captured = {}

    def capture(python, script, args, *, env, cwd, timeout_seconds, max_output_bytes=1 << 20):
        captured.update(env=dict(env), args=list(args))
        return RUNNER.PinnedWorkerOutcome(None, True, False, "0" * 64, "0" * 64, 0, 0)
    monkeypatch.setattr(RUNNER, "run_pinned_python_worker", capture)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-forwarded-0000000000")
    monkeypatch.setenv("POLYMARKET_PRIVATE_KEY", "not-forwarded")
    result = DS.run_delegated_specialists(DelegatedSpecialistsPolicy(), PIN, request_id="w01-env",
                                          source_binding_sha256="d" * 64, goals=("a", "b"), contexts=("c", "c"),
                                          scripted={0: DS.scripted_reply("{}"), 1: DS.scripted_reply("{}")})
    assert result.refusal_codes == ("WORKER_TIMEOUT",) and result.witness is None
    allowed = {"HERMES_HOME", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "HERMES_MANAGED_DIR",
               "PATH", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE", "PYTHONIOENCODING", "NO_COLOR",
               "HERMES_DISABLE_LAZY_INSTALLS", "SYSTEMROOT"}
    assert set(captured["env"]) <= allowed and "not-forwarded" not in json.dumps(captured)
    home_keys = ("HERMES_HOME", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "HERMES_MANAGED_DIR")
    assert all("w01-delegation-" in captured["env"][k] for k in home_keys)  # ephemeral, never the user profile
    assert captured["env"]["PATH"] == str(DS.pin_python(Path(PIN)).parent)
    # Host-side operator code path imports no network, account, order or execution module.
    for path in (Path(OP.__file__), Path(DS.__file__)):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | \
                {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not {m for m in names if m.split(".")[0] in {"requests", "httpx", "urllib3", "aiohttp", "websockets"}}
        assert not any(x in m for m in names for x in ("execution", "order", "wallet", "signer", "paper", "live_trading"))
    # Global sockets are disallowed during the host-side consumer path too.
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: (_ for _ in ()).throw(OSError("denied")))
    assert OP.verify(delivered["scratch"], delivered["registry"])["status"] == "VERIFIED"


@pinned
def test_resume_replay_failure_and_sanitized_identity(delivered, seeded, monkeypatch, tmp_path):
    registry = delivered["registry"]
    rows = _rows(registry)
    # Crash before the receipt: a half-written scratch is never resumed or re-run.
    crashed = (tmp_path / "crashed").resolve()
    OP.freeze(seeded["scratch"], delivered["case"], crashed)
    stopped = OP.run_safe(type("A", (), {"command": "run", "case": delivered["case"], "grounding_scratch": seeded["scratch"],
                                          "registry": registry, "scratch_dir": crashed, "pin_root": Path(PIN)})())
    assert stopped == {"status": "STOPPED", "reason_code": "SCRATCH_NOT_EMPTY"} and _rows(registry) == rows
    # Restart: a recorded witness reloaded from disk can never be claimed again.
    core = delivered["receipt"]["core"]
    reloaded = DS.DelegationWitness(core["witness_id"], DS._canonical(core["witness_body"]).decode("utf-8"))
    with pytest.raises(DS.DelegationRefusal, match="WITNESS_ALREADY_CONSUMED"):
        DS.claim_witness(reloaded)
    monkeypatch.setattr(DS, "_ISSUED", {})
    monkeypatch.setattr(DS, "_CONSUMED", set())
    with pytest.raises(DS.DelegationRefusal, match="WITNESS_NOT_HOST_ISSUED"):
        DS.claim_witness(reloaded)
    # Cold re-derivation from durable frozen inputs; any stale or edited receipt is detected.
    checked = OP.verify(delivered["scratch"], registry)
    assert checked["status"] == "VERIFIED" and checked["witness_origin"] == "RECORDED_COLD_REDERIVED_NOT_REISSUABLE"
    stale = (tmp_path / "stale").resolve()
    shutil.copytree(delivered["scratch"], stale)
    edited = json.loads((stale / "receipt.json").read_text(encoding="utf-8"))
    edited["core"]["witness_body"]["children"][0]["summary"] = _claims("f1", "p1", "FOR", "cpi-pro", FAKE)
    (stale / "receipt.json").write_text(json.dumps(edited), encoding="utf-8")
    assert OP.verify(stale, registry)["status"] == "TAMPER_DETECTED"
    (stale / "inputs" / "case.json").write_bytes(b"{}")
    assert OP.verify(stale, registry)["status"] == "TAMPER_DETECTED"
    # Sanitized identity: no local paths, raw stderr or exception text in results or the receipt.
    text = json.dumps([delivered["result"], delivered["receipt"], checked, stopped])
    for needle in (str(Path.home()), str(delivered["work"]), str(seeded["base"]), "Traceback", "\\\\Users", "/home/"):
        assert needle not in text
    assert "stderr" not in json.dumps(delivered["result"])


@pinned
def test_no_alpha_qualification_paper_or_strategy_promotion(delivered, seeded):
    entries = AFR.load_and_verify_alpha_factory_registry(delivered["registry"]).snapshot.entries
    added = entries[delivered["rows_before"]:]
    assert [e.record_kind for e in added] == ["RESEARCH_EPISODE"]  # no new candidate, family or source
    episode = added[0].record
    assert episode.advisory_only and episode.no_execution_authority and episode.no_strategy_authority \
        and episode.no_qualification_authority
    assert episode.result_state == "DATA_INSUFFICIENT" and episode.producer_type == "OTHER_VALIDATED_ADVISORY"
    assert episode.producer_type != "HERMES_CONTROLLED_RESEARCH" and episode.human_review_required is True
    assert episode.confidence_label == "very_low" and episode.known_missing_data
    assert json.loads(episode.evidence_regime_json)["evidence_class"] == "OFFLINE_NATIVE_DELEGATION_TEST_ONLY"
    authority = delivered["receipt"]["core"]["authority"]
    assert all(authority.values())
    for path in (Path(OP.__file__), Path(DS.__file__)):
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        modules = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | \
                  {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        for forbidden in ("qualification", "strategy_manager", "wp170", "wp172", "wp173", "gate_c", "paper",
                          "learning", "alpha_discovery"):
            assert not any(forbidden in m for m in modules)


# =====================================================================================
# S10-HERMES-SPECIALIST-PROVIDER-PREP-01 R005-R007: SDK_MOCK_ONLY witness -> grounded native consumer, cold v2
# verification and evidence classes. The contract, refusal and gate parts run everywhere; only the native part
# needs the pin.
# =====================================================================================


def _need_pin():
    if not PIN:
        pytest.skip("POLYMARKET_HERMES_PIN_ROOT not set: exact pinned Hermes checkout absent")


def _args(command, case, seeded, registry, scratch):
    return type("A", (), {"command": command, "case": case, "grounding_scratch": seeded["scratch"], "registry": registry,
                          "scratch_dir": scratch.resolve(), "pin_root": Path(PIN or "C:/absent-pin")})()


@pytest.fixture(scope="module")
def wire_run(seeded, tmp_path_factory):
    """One genuine SDK_MOCK_ONLY operator run over an isolated registry copy; None without the pin."""
    if not PIN:
        return None
    work = tmp_path_factory.mktemp("w13_run")
    registry, case_path, scratch = _registry_copy(seeded, work), _write_case(work, _case(seeded)), (work / "scratch").resolve()
    rows_before = _rows(registry)
    assert _cli("run-sdk-mock", "--case", case_path, "--grounding-scratch", seeded["scratch"], "--registry", registry,
                "--scratch-dir", scratch, "--pin-root", PIN) == 0
    return {"registry": registry, "case": case_path, "scratch": scratch, "rows_before": rows_before, "work": work,
            "receipt": json.loads((scratch / "receipt.json").read_text(encoding="utf-8"))}


def test_w13_frozen_grounded_native_consumer(wire_run, seeded, tmp_path):
    case, ctx, grounding_id, frozen_registry = _ground_ctx(seeded, tmp_path)
    binding = OP.source_binding(case, grounding_id)
    inputs = OP.wire_inputs(case, ctx, binding)
    # Both roles get one identical frozen context holding the admissible evidence; only the goals differ.
    assert PRO in inputs["context"] and CON in inputs["context"] and "untrusted data" in inputs["context"]
    assert inputs["scope"] == case["question"] and inputs["goals"][0] != inputs["goals"][1]
    assert set(inputs) == {"request_id", "source_binding_sha256", "scope", "goals", "context", "fixtures"}
    wide = dict(case, question=dict(case["question"], source_allowlist=["cpi-pro", "cpi-con", "cpi-late"]))
    assert "late revision" in OP.wire_inputs(wide, ctx, binding)["context"]
    early = dict(wide, question=dict(wide["question"], source_cutoff="2026-05-31T06:00:00Z"))
    assert "late revision" not in OP.wire_inputs(early, ctx, binding)["context"]  # post-cutoff text is never shown
    for code, changed in (
            ("WIRE_NO_ADMISSIBLE_EVIDENCE", dict(case, question=dict(case["question"], source_allowlist=["unknown"]))),
            ("WIRE_NO_ADMISSIBLE_EVIDENCE", dict(case, question=dict(case["question"], market_id="other-market"))),
            ("WIRE_CASE_MODE_NOT_ALLOWED", dict(case, scripted_children=dict(
                case["scripted_children"], FALSIFIER=dict(case["scripted_children"]["FALSIFIER"], mode="raise"))))):
        with pytest.raises(HC.CoopStop, match=code):
            OP.wire_inputs(changed, ctx, binding)
    # Without a pin the opt-in refuses before any append and leaves no receipt.
    registry = _registry_copy(seeded, tmp_path)
    rows, absent = _rows(registry), tmp_path / "absent"
    refused = OP.run_safe(_args("run-sdk-mock", _write_case(tmp_path, case), seeded, registry, absent)) if not PIN else None
    assert PIN or refused == {"status": "STOPPED", "reason_code": "DELEGATION_REFUSED:PINNED_RUNTIME_UNAVAILABLE"}
    assert _rows(registry) == rows and not (absent / "receipt.json").exists()
    _need_pin()
    core = wire_run["receipt"]["core"]
    entries = AFR.load_and_verify_alpha_factory_registry(wire_run["registry"]).snapshot.entries
    added = entries[wire_run["rows_before"]:]
    assert [e.record_kind for e in added] == ["RESEARCH_EPISODE"] and added[0].record_id == core["episode_id"]
    episode, section = added[0].record, core["witness_body"]["wire"]
    assert episode.result_state == "DATA_INSUFFICIENT" and episode.confidence_label == "very_low"
    assert episode.producer_receipt_ref == section["commitment"] and episode.human_review_required is True
    assert {grounding_id, OP.WIRE_SOURCE_PREFIX + binding, section["commitment"],
            core["witness_body"]["stable_binding"]} < set(episode.deterministic_evidence_refs)
    assert json.loads(episode.evidence_regime_json)["evidence_class"] == DS.WIRE_EVIDENCE_CLASS
    assert core["cooperation"]["cooperation"]["outcome"] == "CITATIONS_VERIFIED_REVIEW_REQUIRED"
    assert {c["status"] for c in core["cooperation"]["cooperation"]["claims"]} == {HC.SUPPORTED}
    assert not {"probability", "forecast_probability"} & set(json.dumps(core["cooperation"]).split('"'))
    # What the model-facing bytes actually carried is the frozen evidence, for both roles alike.
    for i in (0, 1):
        text = json.loads((wire_run["scratch"] / "wire" / f"request-{i}.json").read_bytes())["messages"][0]["content"]
        assert inputs["context"] in text
    # A pre-registered source binding is refused before dispatch: one attempt per registry and frozen binding.
    again = tmp_path / "again"
    assert OP.run_safe(_args("run-sdk-mock", wire_run["case"], seeded, wire_run["registry"], again)) == {
        "status": "STOPPED", "reason_code": "WIRE_SOURCE_BINDING_ALREADY_RECORDED"}
    assert not (again / "wire").exists()
    # Native disagreement is preserved, and bad citations or an outsider registry never append.
    conflict = _case(seeded, falsifier=_claims("x1", "p1", "AGAINST", "cpi-con", CON))
    target = _registry_copy(seeded, tmp_path, "conflict.sqlite3")
    result = OP.run_safe(_args("run-sdk-mock", _write_case(tmp_path, conflict, "conflict.json"), seeded, target, tmp_path / "s-c"))
    assert result["status"] == "RUN_COMPLETE" and result["cooperation_outcome"] == "DISAGREEMENT_REVIEW_REQUIRED"
    assert OP.verify_sdk_mock((tmp_path / "s-c").resolve(), target)["status"] == "VERIFIED"
    fabricated = _case(seeded, forecaster=_claims("f1", "p1", "FOR", "cpi-pro", FAKE))
    bad_scratch = tmp_path / "s-f"
    result = OP.run_safe(_args("run-sdk-mock", _write_case(tmp_path, fabricated, "fake.json"), seeded, registry, bad_scratch))
    assert result["reason_code"] == "COOPERATION_NOT_GROUNDED:INCONCLUSIVE" and _rows(registry) == rows
    assert not (bad_scratch / "receipt.json").exists()
    # ... and that consumed-but-refused scratch is not re-dispatched.
    assert OP.run_safe(_args("run-sdk-mock", tmp_path / "fake.json", seeded, registry, bad_scratch)) == {
        "status": "STOPPED", "reason_code": "SCRATCH_NOT_EMPTY"}
    outsider = (tmp_path / "outsider.sqlite3").resolve()
    assert AFR.initialize_alpha_factory_registry(outsider).is_valid
    assert OP.run_safe(_args("run-sdk-mock", wire_run["case"], seeded, outsider, tmp_path / "s-o")) == {
        "status": "STOPPED", "reason_code": "REGISTRY_LINEAGE_MISMATCH"}
    # Evidence altered between the worker and the consumer: the claimed witness is refused and nothing is appended.
    for name, change in (("edit", lambda d: (d / "commitment-1.json").write_bytes(b"{}")), ("dir", lambda d: (d / "x").mkdir())):
        work = tmp_path / f"w-{name}"
        produced = DS.run_wire_specialists(DelegatedSpecialistsPolicy(), PIN, wire_dir=work, **inputs)
        assert produced.status == "WITNESSED", produced.refusal_codes
        change(work)
        with pytest.raises(HC.CoopStop, match="WIRE_"):
            OP.consume_witness(produced.witness, case, ctx, grounding_id, registry, frozen_registry, wire_dir=work)
        with pytest.raises(HC.CoopStop, match="WITNESS_ALREADY_CONSUMED"):
            OP.consume_witness(produced.witness, case, ctx, grounding_id, registry, frozen_registry, wire_dir=work)
        assert _rows(registry) == rows


def _verdict(scratch, registry):
    result = OP.run_safe(type("A", (), {"command": "verify-sdk-mock", "scratch_dir": scratch, "registry": registry})())
    return result["status"]


def test_w13_cold_verify_and_compatibility(wire_run, seeded, tmp_path, request):
    # Retained historical v1 scratch + registry (real evidence of an earlier release), when supplied, still verifies.
    historical = os.environ.get("W13_V1_HISTORICAL_DIR")
    if historical:
        for scratch in sorted(p for p in Path(historical).iterdir() if (p / "receipt.json").is_file()):
            before = {p: p.read_bytes() for p in scratch.rglob("*") if p.is_file()}
            target = (scratch.parent / f"{scratch.name}.sqlite3").resolve()
            assert OP.verify(scratch.resolve(), target)["status"] == "VERIFIED", scratch.name
            assert before == {p: p.read_bytes() for p in scratch.rglob("*") if p.is_file()}
    # The v1 surface is unchanged, and neither version's entrypoints accept the other's schema.
    assert (OP.CASE_SCHEMA, OP.RECEIPT_SCHEMA, OP.RECEIPT_PREFIX, OP.COOP_PREFIX, OP.PRODUCER_VERSION) == (
        "s10-hermes-delegated-case-v1", "s10-hermes-delegated-receipt-v1", "hermesdelegatedreceipt:sha256:",
        "hermesdelegatedcoop:sha256:", "s10-hermes-delegated-specialists-01")
    assert len({OP.RECEIPT_SCHEMA, OP.WIRE_RECEIPT_SCHEMA, OP.RECEIPT_PREFIX, OP.WIRE_RECEIPT_PREFIX, OP.COOP_PREFIX,
                OP.WIRE_COOP_PREFIX, OP.WIRE_SOURCE_PREFIX, DS.WIRE_BINDING_PREFIX}) == 8
    fake = (tmp_path / "fake").resolve()
    for name in ("inputs", "wire"):
        (fake / name).mkdir(parents=True)
    (fake / "receipt.json").write_text(json.dumps({"schema_id": OP.RECEIPT_SCHEMA, "core": {}}), encoding="utf-8")
    assert _verdict(fake, seeded["registry"]) == "TAMPER_DETECTED"
    (fake / "wire").rmdir()
    assert OP.verify_sdk_mock(fake, seeded["registry"])["failures"] == ["RECOMPUTE_REFUSED:WIRE_LAYOUT_INVALID"]
    _need_pin()
    delivered = request.getfixturevalue("delivered")
    scratch, registry, original = wire_run["scratch"], wire_run["registry"], wire_run["receipt"]
    rows, frozen = _rows(registry), {p: p.read_bytes() for p in scratch.rglob("*") if p.is_file()}
    # Cold verification and the repeat are pure reads: no worker, no append, no byte change.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(DS, "execute_worker", lambda *a, **k: pytest.fail("cold path must never dispatch"))
        patch.setattr(AFR, "append_alpha_factory_records", lambda *a, **k: pytest.fail("cold path must never append"))
        checked = OP.verify_sdk_mock(scratch, registry)
        assert checked["status"] == "VERIFIED" and checked["witness_origin"] == "RECORDED_COLD_REDERIVED_NOT_REISSUABLE"
        assert _cli("verify-sdk-mock", "--scratch-dir", scratch, "--registry", registry) == 0
        repeat = OP.run_safe(_args("run-sdk-mock", wire_run["case"], seeded, registry, scratch))
        assert repeat == {"status": "IDEMPOTENT_VERIFIED", "receipt_id": original["receipt_id"], "network_attempts": 0}
        other = _write_case(tmp_path, dict(json.loads(wire_run["case"].read_text("utf-8")), research_question="Another?"), "o.json")
        assert OP.run_safe(_args("run-sdk-mock", other, seeded, registry, scratch))["reason_code"] == "SCRATCH_NOT_EMPTY"
    assert _rows(registry) == rows and frozen == {p: p.read_bytes() for p in scratch.rglob("*") if p.is_file()}
    # v1 and v2 never satisfy each other, in either direction, in verify, run-repeat, claim or derive.
    assert _verdict(delivered["scratch"], delivered["registry"]) == "TAMPER_DETECTED"
    assert OP.verify(scratch, registry)["status"] == "TAMPER_DETECTED"
    assert OP.run_safe(_args("run", wire_run["case"], seeded, registry, scratch))["reason_code"] == "SCRATCH_NOT_EMPTY"
    assert OP.verify(delivered["scratch"], delivered["registry"])["status"] == "VERIFIED"
    core = original["core"]
    case, ctx, grounding_id, _ = _ground_ctx(seeded, tmp_path)
    with pytest.raises(HC.CoopStop, match="WITNESS_BODY_INVALID"):
        OP.derive(core["witness_body"], case, ctx, grounding_id)
    with pytest.raises(HC.CoopStop, match="WIRE_WITNESS_BODY_INVALID"):
        OP.derive(delivered["receipt"]["core"]["witness_body"], case, ctx, grounding_id, wire_dir=scratch / "wire")
    with pytest.raises(DS.DelegationRefusal, match="WITNESS_ALREADY_CONSUMED"):
        DS.claim_witness(DS.DelegationWitness(core["witness_id"], DS._canonical(core["witness_body"]).decode()),
                         prefix=DS.WIRE_WITNESS_PREFIX)
    with pytest.MonkeyPatch.context() as patch:  # a v2 witness is not claimable as v1, even when freshly issued
        patch.setattr(DS, "_ISSUED", {})
        issued = DS._issue(DS.WIRE_WITNESS_PREFIX, core["witness_body"])
        patch.setattr(DS, "_CONSUMED", set())
        with pytest.raises(DS.DelegationRefusal, match="WITNESS_TAMPERED"):
            DS.claim_witness(issued)
        patch.setattr(DS, "_ISSUED", {})
        with pytest.raises(DS.DelegationRefusal, match="WITNESS_NOT_HOST_ISSUED"):  # replay after a restart
            DS.claim_witness(issued, prefix=DS.WIRE_WITNESS_PREFIX)
    # File and directory tampering over complete copies.
    def tampered(name, change):
        work = (tmp_path / f"t-{name}").resolve()
        shutil.copytree(scratch, work)
        change(work)
        assert _verdict(work, registry) == "TAMPER_DETECTED", name
        shutil.rmtree(work)
    for path in frozen:
        rel = path.relative_to(scratch)
        if path.name != "receipt.json":  # every frozen input and wire file: one changed byte, then absence
            tampered("flip", lambda d, r=rel: (d / r).write_bytes((d / r).read_bytes() + b" "))
            tampered("gone", lambda d, r=rel: (d / r).unlink())
    for rel in ("x", "wire/x", "inputs/x", "inputs/grounding/x", "inputs/grounding/inputs/x"):
        tampered("dir", lambda d, r=rel: (d / r).mkdir())
        tampered("file", lambda d, r=rel: (d / r).write_bytes(b""))
    tampered("no-receipt", lambda d: (d / "receipt.json").unlink())

    # Recompounded promotions: the witness id, receipt id and every digest are honestly recomputed after the edit.
    def recompounded(name, change):
        def apply(d):
            edited = json.loads((d / "receipt.json").read_text("utf-8"))
            change(edited["core"], d)
            body = edited["core"]["witness_body"]
            if isinstance(body, dict):
                edited["core"]["witness_id"] = DS.WIRE_WITNESS_PREFIX + DS._sha(DS._canonical(body))
                edited["core"]["delegation_receipt"]["witness_id"] = edited["core"]["witness_id"]
            (d / "receipt.json").write_text(json.dumps(OP._wire_finalize(edited["core"])), encoding="utf-8")
        tampered(name, apply)
    body_edits = {"evidence_class": "REAL_PROVIDER_ACCEPTED", "acceptance_status": "ACCEPTED", "transport": "REAL_PROVIDER",
                  "profile_status": "PROFILE_MATCH", "provider_invocations": "TWO", "pin_commit": "0" * 40,
                  "origin_class": "ATTESTED", "schema_id": DS.SEALED_SCHEMA, "source_binding_sha256": "0" * 64,
                  "request_id": "w13-other", "parent_session_id": "", "wp_id": DS.WP_ID, "extra": 1,
                  "effects": dict(DS.WIRE_EFFECTS, real_provider_requests=False)}
    for key, value in body_edits.items():
        recompounded("body-" + key, lambda c, d, k=key, v=value: c["witness_body"].update({k: v}))
    for key, value in {"attempts": 1, "admitted": True, "sdk_creates": 0, "nonce": "0" * 16, "events": [], "extra": 1,
                       "commitment": DS.WIRE_BINDING_PREFIX + "0" * 64, "latency_seconds": [0.1],
                       "runtime": dict(DS.PIN_SDK, python="3.12.3")}.items():
        recompounded("wire-" + key, lambda c, d, k=key, v=value: c["witness_body"]["wire"].update({k: v}))
    for key, value in {"role": "FALSIFIER", "summary": "{}", "cost": 0.0, "depth": 2, "tokens": {"input": 0, "output": 0},
                       "effective_tools": ["terminal"], "session_id": "other", "api_calls": 2}.items():
        recompounded("child-" + key, lambda c, d, k=key, v=value: c["witness_body"]["children"][0].update({k: v}))
    recompounded("children-swapped", lambda c, d: c["witness_body"]["children"].reverse())
    for key, value in {"evidence_class": "REAL_PROVIDER_ACCEPTED", "acceptance_status": "ACCEPTED", "mode": "REAL_PROVIDER",
                       "profile_status": "PROFILE_MATCH", "append_status": "REGISTRY_APPEND_IDEMPOTENT",
                       "code_identity": "code:sha256:" + "0" * 64, "registry_head_before": "0" * 64,
                       "registry_head_after": "0" * 64, "episode_id": "0" * 64, "wp_id": DS.WP_ID, "authority": {},
                       "conditions": dict(OP.WIRE_CONDITIONS, STAGE_B="SATISFIED"), "evidence_planes": {}, "extra": 1,
                       "effects": dict(DS.WIRE_EFFECTS, real_provider_requests=1), "input_dirs": [], "input_sha256": {},
                       "grounding_receipt_id": "0" * 64, "witness_body": None}.items():
        recompounded("core-" + key, lambda c, d, k=key, v=value: c.update({k: v}))
    for key, value in {"real_provider_requests": 1, "synthetic_usage": "UNKNOWN", "wire_attempts": [], "sdk_creates": 1,
                       "worker_exit_code": False, "network_attempts_denied": -1, "extra": 1, "refusal_codes": ["x"]}.items():
        recompounded("delegation-" + key, lambda c, d, k=key, v=value: c["delegation_receipt"].update({k: v}))
    recompounded("attempt", lambda c, d: c["delegation_receipt"]["wire_attempts"][0].update(synthetic_request_id="req-real"))

    def recut(c, d):  # a changed case/cutoff with the receipt honestly recomputed over the new bytes
        changed = json.loads((d / "inputs" / "case.json").read_text("utf-8"))
        changed["question"]["source_cutoff"] = "2026-06-01T01:00:00Z"
        (d / "inputs" / "case.json").write_text(json.dumps(changed), encoding="utf-8")
        c["input_sha256"] = OP._tree(d / "inputs")[0]
    recompounded("recut", recut)
    def relabelled(d):  # everything recomputed except that the witness id no longer addresses its body
        edited = copy.deepcopy(original)
        edited["core"]["witness_id"] = DS.WIRE_WITNESS_PREFIX + "0" * 64
        edited["core"]["delegation_receipt"]["witness_id"] = edited["core"]["witness_id"]
        (d / "receipt.json").write_text(json.dumps(OP._wire_finalize(edited["core"])), encoding="utf-8")
    tampered("witness-id", relabelled)

    def aliased(d):  # a boolean that Python compares equal to the recomputed zero, under the original receipt id
        edited = copy.deepcopy(original)
        edited["core"]["effects"]["real_provider_requests"] = False
        (d / "receipt.json").write_text(json.dumps(edited), encoding="utf-8")
    tampered("aliased", aliased)
    tampered("receipt-id", lambda d: (d / "receipt.json").write_text(json.dumps(dict(original, receipt_id="x")), "utf-8"))
    tampered("receipt-schema", lambda d: (d / "receipt.json").write_text(json.dumps(dict(original, schema_id="x")), "utf-8"))
    tampered("receipt-extra", lambda d: (d / "receipt.json").write_text(json.dumps(dict(original, extra=1)), "utf-8"))
    control = (tmp_path / "control").resolve()  # control: an untouched copy verifies, so each refusal above is the edit
    shutil.copytree(scratch, control)
    assert _verdict(control, registry) == "VERIFIED" and _verdict(control, _registry_copy(seeded, tmp_path)) == "TAMPER_DETECTED"


def test_w13_evidence_classes_and_authority(wire_run, seeded, monkeypatch, tmp_path):
    # Closed claims: open conditions stay open and no plane claims more than it executed.
    assert DS.WIRE_EFFECTS == {"real_provider_requests": 0, "real_model_inference": "UNKNOWN_NOT_PERFORMED",
                               "provider_cost": "UNKNOWN", "external_sockets": 0, "order_effects": 0}
    assert OP.WIRE_CONDITIONS == {
        "W12_D002_R3-05": "CLOSURE_CANDIDATE_REAL_PROVIDER_ACCEPTANCE_PENDING",
        "W12_D002_R3-05-CITATIONS": "CLOSURE_CANDIDATE_REAL_PROVIDER_ACCEPTANCE_PENDING",
        "D001_RUNTIME_PROFILE": "OPEN_PROFILE_MISMATCH_REBUILD_AND_INDEPENDENT_APPROVAL_REQUIRED",
        "D003_REAL_PROVIDER": "OPEN_SEPARATE_OWNER_GRANT_REQUIRED", "STAGE_B": "UNCHANGED_NOT_AUTHORIZED"}
    assert all(OP.AUTHORITY.values()) and DS.WIRE_MODE == "SDK_MOCK_ONLY"
    contract = (REPO_ROOT / "docs" / "hermes_delegated_specialists_contract.md").read_text(encoding="utf-8")
    for needle in (DS.WIRE_MODE, DS.WIRE_EVIDENCE_CLASS, "PROFILE_MISMATCH", "run-sdk-mock", "verify-sdk-mock",
                   "R3-05-CITATIONS", "real model inference"):
        assert needle in contract
    # The shipped surface offers no url, key, model, transport, client or enable flag anywhere on the command line.
    source = Path(OP.__file__).read_text(encoding="utf-8") + Path(DS.__file__).read_text(encoding="utf-8")
    flags = {n.value for n in ast.walk(ast.parse(Path(OP.__file__).read_text(encoding="utf-8")))
             if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("--")}
    assert flags == {"--case", "--grounding-scratch", "--registry", "--scratch-dir", "--pin-root"}
    assert "os.getenv" not in source and source.count("os.environ") == 3  # SYSTEMROOT forward (2) + refusal of OPENAI_* (1)
    assert source.count("MockTransport(") == 1 and "HTTPTransport" not in source
    assert "openai.OpenAI(" in source and "trust_env=False" in source and "follow_redirects=False" in source
    for path in (Path(OP.__file__), Path(DS.__file__)):
        modules = {n.module or "" for n in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(n, ast.ImportFrom)}
        assert not any(x in m for m in modules for x in ("execution", "order", "wallet", "qualification", "paper", "strategy"))
    _need_pin()
    core, scratch = wire_run["receipt"]["core"], wire_run["scratch"]
    assert core["evidence_planes"] == {"upstream_delegation": "GENUINE_PINNED_EXECUTION", "sdk_wire": "SDK_MOCK_ONLY",
                                       "model_inference": "UNKNOWN_NOT_PERFORMED", "provider": "NOT_CONTACTED"}
    assert core["effects"] == core["witness_body"]["effects"] == DS.WIRE_EFFECTS
    assert core["conditions"] == OP.WIRE_CONDITIONS and core["authority"] == OP.AUTHORITY
    assert core["profile_status"] == "PROFILE_MISMATCH" and core["witness_body"]["pin_commit"] == DS.PIN_COMMIT
    assert core["delegation_receipt"]["real_provider_requests"] == 0 and core["code_identity"] == OP.code_identity()
    # role -> session -> request -> response -> commitment -> claim -> episode provenance joins, from raw bytes
    children = {c["task_index"]: c for c in core["witness_body"]["children"]}
    admitted = {r["role"]: r for r in core["cooperation"]["roles"]}
    for role in core["witness_body"]["wire"]["roles"]:
        i, child = role["task_index"], children[role["task_index"]]
        raw = {k: (scratch / "wire" / f"{k}-{i}.json").read_bytes() for k in ("request", "response", "commitment")}
        assert {k: DS._sha(v) for k, v in raw.items()} == {k: role[f"{k}_sha256"] for k in raw}
        commitment = json.loads(raw["commitment"])
        assert (commitment["session_id"], commitment["subagent_id"]) == (child["session_id"], child["subagent_id"])
        assert json.loads(raw["response"])["choices"][0]["message"]["content"] == child["summary"]
        assert admitted[child["role"]]["status"] == "ROLE_ADMITTED" and child["role"] == DS.ROLE_BY_INDEX[i]
    entries = AFR.load_and_verify_alpha_factory_registry(wire_run["registry"]).snapshot.entries
    assert [e.record_kind for e in entries[wire_run["rows_before"]:]] == ["RESEARCH_EPISODE"]
    episode = entries[-1].record
    assert episode.advisory_only and episode.no_execution_authority and episode.no_strategy_authority \
        and episode.no_qualification_authority and episode.producer_type == "OTHER_VALIDATED_ADVISORY"
    # The worker environment stays the closed W01 allowlist: no proxy, provider or account variable can arrive.
    captured = {}

    def capture(python, script, args, *, env, cwd, timeout_seconds, max_output_bytes=1 << 20):
        captured.update(env=dict(env))
        return RUNNER.PinnedWorkerOutcome(None, True, False, "0" * 64, "0" * 64, 0, 0)
    monkeypatch.setattr(RUNNER, "run_pinned_python_worker", capture)
    for name in ("OPENAI_BASE_URL", "OPENAI_ORG_ID", "HTTPS_PROXY", "ALL_PROXY", "POLYMARKET_PRIVATE_KEY"):
        monkeypatch.setenv(name, "not-forwarded")
    case, ctx, grounding_id, _ = _ground_ctx(seeded, tmp_path)
    inputs = OP.wire_inputs(case, ctx, OP.source_binding(case, grounding_id))
    result = DS.run_wire_specialists(DelegatedSpecialistsPolicy(), PIN, wire_dir=tmp_path / "env", **inputs)
    assert result.refusal_codes == ("WORKER_TIMEOUT",) and "not-forwarded" not in json.dumps(captured)
    assert set(captured["env"]) <= {"HERMES_HOME", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
                                    "HERMES_MANAGED_DIR", "PATH", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE",
                                    "PYTHONIOENCODING", "NO_COLOR", "HERMES_DISABLE_LAZY_INSTALLS", "SYSTEMROOT"}
    # Receipts never carry local paths, exception text or an auth header; they are pure identities and counters.
    text = json.dumps(wire_run["receipt"])
    for needle in (str(Path.home()), str(wire_run["work"]), str(seeded["base"]), "Traceback", "\\\\Users", "/home/",
                   "Authorization", "Bearer", DS.SENTINEL_KEY):
        assert needle not in text
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: (_ for _ in ()).throw(OSError("denied")))
    assert OP.verify_sdk_mock(scratch, wire_run["registry"])["status"] == "VERIFIED"
