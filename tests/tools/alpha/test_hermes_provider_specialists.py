"""S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE (W14B) R001-R007: provider-route specialists, offline only.

Chain under test: the W13 frozen SRC-01 grounding -> genuine pinned ``delegate_task`` with two tool-free leaf children
on upstream's own codex_responses streaming path and the genuine SDK Responses client, sending the approved route's
exact body shape into an in-memory SSE mock behind one atomic gate -> exact recomputation -> native
``assess_question`` -> advisory ``build_research_episode`` -> ``append_alpha_factory_records`` -> cold read. Nothing
here can reach a provider, read a credential or place an order. Pinned positives need the approved runtime profile
(``POLYMARKET_HERMES_APPROVED_PIN_ROOT``) and a neutral work root (``POLYMARKET_HERMES_NEUTRAL_WORK_ROOT``); without
them they skip and only the unpinned checks run.
"""
# ruff: noqa: F811 - pytest fixtures imported from the W13 operator tests are re-used as parameters
from __future__ import annotations

import ast
import datetime
import json
import os
from pathlib import Path
import shutil
import socket

import pytest

from src.data_layer.analytical_research import alpha_factory_registry as AFR
from src.data_layer.analytical_research import research_cooperation as HC
from src.data_layer.analytical_research import source_grounding as SG
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS
from src.research_runtime.hermes_controlled_runtime import oauth_plan_stage_b as SIWC
from src.research_runtime.hermes_controlled_runtime import real_provider_stage_b as H1
from src.research_runtime.hermes_controlled_runtime.policy import DelegatedSpecialistsPolicy
from tests.tools.alpha.test_hermes_delegated_specialists import (  # noqa: F401 - module fixture reuse
    CON, FAKE, PRO, _case, _claims, _registry_copy, _rows, _write_case, seeded)
from tools.alpha import run_hermes_delegated_specialists as W13
from tools.alpha import run_hermes_provider_specialists as OP

APPROVED = os.environ.get("POLYMARKET_HERMES_APPROVED_PIN_ROOT")
WORK = os.environ.get("POLYMARKET_HERMES_NEUTRAL_WORK_ROOT")
REPO_ROOT = Path(__file__).resolve().parents[3]
WINDOWS_PROFILE = "75e3bcea7af741fe599594a744eeb043d494973f79a5291286e60b325a17e4a8"


def _need_pin():
    if not (APPROVED and WORK):
        pytest.skip("approved-profile pin or neutral work root not set: provider-route positives skipped")


def _args(command, **kwargs):
    return type("A", (), dict(command=command, **kwargs))()


def _mock(case_path, seeded, registry, scratch):
    return OP.run_safe(_args("run-provider-mock", case=case_path, grounding_scratch=seeded["scratch"], registry=registry,
                             scratch_dir=Path(scratch).resolve(), pin_root=Path(APPROVED or "C:/absent-pin"),
                             work_root=Path(WORK or "C:/absent-work")))


def _verify(scratch, registry):
    return OP.run_safe(_args("verify-provider-mock", scratch_dir=Path(scratch).resolve(), registry=registry))


@pytest.fixture(scope="module")
def provider_run(seeded, tmp_path_factory):
    """One genuine provider-route operator run over an isolated registry copy; None without the approved pin."""
    if not (APPROVED and WORK):
        return None
    work = tmp_path_factory.mktemp("w14b_run")
    registry, case_path = _registry_copy(seeded, work), _write_case(work, _case(seeded))
    scratch = (work / "scratch").resolve()
    rows_before = _rows(registry)
    result = _mock(case_path, seeded, registry, scratch)
    assert result["status"] == "RUN_COMPLETE", result
    return {"result": result, "registry": registry, "case": case_path, "scratch": scratch, "rows_before": rows_before,
            "receipt": json.loads((scratch / "receipt.json").read_text(encoding="utf-8")), "work": work}


def _tasks(nonce="0123456789abcdef"):
    return DS.wire_tasks(("forecast it", "falsify it"), "shared admissible context", nonce)


def _body(index, tasks, nonce="0123456789abcdef", **change):
    own = tasks[index]
    body = dict(DS.PROVIDER_BODY, input=[{"role": "user", "content": own["goal"]}], prompt_cache_key="pck_" + "a" * 24,
                instructions=f"preamble\nYOUR TASK:\n{own['goal']}\n\nCONTEXT:\n{own['context']}\n\nWORKSPACE PATH:\nC:/n")
    body.update(change)
    return json.dumps(body).encode("utf-8")


def _fixtures(kind0="reply", kind1="reply"):
    return {0: DS.wire_fixture(_claims("f1", "p1", "FOR", "cpi-pro", PRO), kind=kind0),
            1: DS.wire_fixture(_claims("x1", "p2", "AGAINST", "cpi-con", CON), kind=kind1)}


def _direct(seeded, tmp_path, fixtures, *, timeout=None, name="direct"):
    """One direct provider-route batch over the frozen W13 inputs (no consumer, no append)."""
    scratch = (tmp_path / name).resolve()
    W13.freeze(seeded["scratch"], _write_case(tmp_path, _case(seeded), f"{name}.json"), scratch)
    case, ctx, grounding_id, _ = W13.ground(scratch)
    inputs = dict(OP.provider_inputs(case, ctx, W13.source_binding(case, grounding_id)), fixtures=fixtures)
    return DS.run_provider_specialists(OP.policy(), APPROVED, evidence_dir=scratch / "wire", work_root=Path(WORK),
                                       timeout_seconds=timeout, **inputs), scratch


# ============================================================================ R001


def test_w14b_profile_and_route(provider_run, seeded, tmp_path, monkeypatch):
    # The admitted route is the approved official-plan Responses route, byte-for-byte; H1 is never admitted.
    assert DS.PROVIDER_ROUTE == SIWC.ROUTE and DS.PROVIDER_URL == "https://" + SIWC.API_HOST + SIWC.RESPONSES_PATH
    keys = set(DS.PROVIDER_BODY) | {"input", "instructions", "prompt_cache_key"}
    assert SIWC.BODY_REQUIRED <= keys == SIWC.BODY_ALLOWED
    assert DS.PROVIDER_BODY["stream"] is True and DS.PROVIDER_BODY["store"] is False
    assert H1.ROUTE["provider"] != DS.PROVIDER_ROUTE["provider"] and H1.ROUTE != DS.PROVIDER_ROUTE
    assert OP.CONDITIONS["H1_OPENAI_CODEX_ROUTE"] == "PROFILE_OR_ROUTE_BLOCKED_NOT_ADMISSIBLE"
    assert WINDOWS_PROFILE in DS.approved_profile_ids() and len(DS.approved_profile_ids()) == 2
    # W01/W13 defaults are unchanged; the provider policy only narrows tools and adds the route identity.
    base = DelegatedSpecialistsPolicy()
    assert base.parent_toolsets == ("web", "delegation") and DS.WIRE_URL.startswith(DS.SENTINEL_BASE_URL)
    assert DS.PIN_SDK["python"] == "3.11.9" and DS.WIRE_PROFILE_STATUS == "PROFILE_MISMATCH"
    policy = OP.policy()
    assert (policy.parent_toolsets, policy.parent_tools, policy.child_tools) == (("delegation",), ("delegate_task",), ())
    assert policy.policy_id.startswith(DS.PROVIDER_POLICY_PREFIX) and policy.policy_id != base.policy_id
    assert policy.managed_config_bytes() == base.managed_config_bytes() and policy.max_spawn_depth == 1
    with pytest.raises(TypeError):
        DS.ProviderSpecialistsPolicy(object())
    common = dict(evidence_dir=tmp_path / "ev", work_root=tmp_path, request_id="r", source_binding_sha256="a" * 64,
                  scope={}, goals=("a", "b"), context="c", fixtures=_fixtures())
    assert DS.run_provider_specialists(base, APPROVED, **common).refusal_codes == ("PROVIDER_POLICY_REQUIRED",)
    assert DS.run_provider_specialists(policy, tmp_path / "absent", **common).refusal_codes == ("PINNED_RUNTIME_UNAVAILABLE",)
    w13 = dict(common, wire_dir=common["evidence_dir"])
    w13.pop("evidence_dir"), w13.pop("work_root")
    assert DS.run_wire_specialists(policy, APPROVED, **w13).refusal_codes == ("DELEGATED_POLICY_REQUIRED",)
    # Profile mismatch, bad fixtures and a private work root all refuse before any plan or worker exists.
    launched = []
    monkeypatch.setattr(DS, "execute_worker", lambda *a, **k: launched.append(1))
    monkeypatch.setattr(DS, "verify_pin", lambda root: None)
    bad = dict(common, fixtures={0: DS.wire_fixture("x", kind="bogus"), 1: DS.wire_fixture("y")})
    assert DS.run_provider_specialists(policy, "pin", **bad).refusal_codes == ("WIRE_FIXTURE_INVALID",)
    monkeypatch.setattr(DS, "provider_profile", lambda root: (None, "PROFILE_MISMATCH"))
    assert DS.run_provider_specialists(policy, "pin", **common).refusal_codes == ("PROVIDER_PROFILE_PROFILE_MISMATCH",)
    monkeypatch.setattr(DS, "provider_profile", lambda root: (WINDOWS_PROFILE, "PROFILE_MATCH"))
    private = dict(common, work_root=Path.home())
    assert DS.run_provider_specialists(policy, "pin", **private).refusal_codes == ("PROVIDER_WORK_ROOT_NOT_NEUTRAL",)
    assert not launched and not (tmp_path / "ev").exists()
    monkeypatch.undo()
    _need_pin()
    profile_id, status = DS.provider_profile(APPROVED)
    assert status == DS.PROVIDER_PROFILE_STATUS and profile_id in DS.approved_profile_ids()
    assert DS.wire_profile_status(APPROVED) == "PROFILE_MATCH"
    assert DS.run_wire_specialists(base, APPROVED, **w13).refusal_codes == ("WIRE_PROFILE_UNEXPECTED",)  # W13 stays mock-only
    plan = json.loads((provider_run["scratch"] / "wire" / "plan.json").read_bytes())
    assert plan["profile_id"] == profile_id and plan["route"] == DS.PROVIDER_ROUTE and plan["sdk"] == DS.PROVIDER_SDK
    for i in (0, 1):  # the actual provider-specific wire shape, not the chat mock
        sent = json.loads((provider_run["scratch"] / "wire" / f"request-{i}.json").read_bytes())
        assert set(sent) == SIWC.BODY_ALLOWED and sent["stream"] is True and sent["store"] is False
        assert sent["model"] == DS.PROVIDER_ROUTE["model"] and "tools" not in sent and "messages" not in sent


# ============================================================================ R002


def test_w14b_blind_specialist_commitments(provider_run, seeded, tmp_path):
    tasks, nonce = _tasks(), "0123456789abcdef"
    refusal = DS.provider_body_refusal
    assert refusal(0, tasks, "PEER-OUT", nonce, _body(0, tasks), ["secretuser"]) is None
    matrix = {
        "WIRE_REQUEST_MALFORMED": b'{"input": [}',
        "WIRE_REQUEST_FIELDS_NOT_ALLOWED": _body(0, tasks, tools=[{"type": "function", "name": "web_search"}]),
        "WIRE_PEER_CONTENT_VISIBLE": _body(0, tasks, instructions=_body(0, tasks).decode() + tasks[1]["goal"]),
        "WIRE_FIRST_PASS_CONTEXT_INVALID": _body(0, tasks, input=[{"role": "user", "content": "earlier turn"},
                                                                  {"role": "user", "content": tasks[0]["goal"]}]),
        "PROVIDER_PRIVATE_CONTEXT_VISIBLE": _body(0, tasks, instructions=json.loads(_body(0, tasks))["instructions"]
                                                  + "User home directory: C:\\Users\\SecretUser\\x"),
    }
    for code, body in matrix.items():
        assert refusal(0, tasks, "PEER-OUT", nonce, body, ["secretuser"]) == code, code
    for change in ({"stream": False}, {"store": True}, {"model": "gpt-other"}, {"prompt_cache_key": 7},
                   {"include": []}, {"reasoning": {"effort": "high", "summary": "auto"}}):
        assert refusal(0, tasks, "", nonce, _body(0, tasks, **change)) == "WIRE_REQUEST_FIELDS_NOT_ALLOWED", change
    peer_answer = _body(0, tasks, instructions=json.loads(_body(0, tasks))["instructions"] + "PEER-OUT")
    assert refusal(0, tasks, "PEER-OUT", nonce, peer_answer) == "WIRE_PEER_CONTENT_VISIBLE"
    gate = dict(canaries=[], tasks=tasks, outputs={0: "", 1: ""}, bounds=DS.PROVIDER_BOUNDS, nonce=nonce, admitted=[],
                caller_role=0, method="POST", url=DS.PROVIDER_URL, body=_body(0, tasks), elapsed=0.0)
    assert DS.provider_gate(**gate) == (0, None)
    for code, change in (("WIRE_ROUTE_NOT_ALLOWED", {"url": DS.PROVIDER_URL + "/x"}),
                         ("WIRE_ROUTE_NOT_ALLOWED", {"method": "GET"}),
                         ("WIRE_ROUTE_NOT_ALLOWED", {"url": "https://chatgpt.com/backend-api/codex/responses"}),
                         ("WIRE_DEADLINE_EXCEEDED", {"elapsed": 61.0}),
                         ("WIRE_REQUEST_OVERSIZE", {"body": b"x" * (DS.PROVIDER_BOUNDS["max_request_bytes"] + 1)}),
                         ("UNROUTED_MODEL_REQUEST", {"caller_role": 1}),
                         ("WIRE_ATTEMPT_CAP_EXCEEDED", {"admitted": [0]}),
                         ("WIRE_ATTEMPT_CAP_EXCEEDED", {"admitted": [1, 1]})):
        assert DS.provider_gate(**dict(gate, **change))[1] == code, code
    # A neutral work root names nothing private and is a real directory outside the repository.
    canaries = DS.private_canaries()
    assert str(Path.home()) in canaries and str(REPO_ROOT) in canaries
    assert DS.work_root_refusal(Path.home(), canaries) == "PROVIDER_WORK_ROOT_NOT_NEUTRAL"
    assert DS.work_root_refusal(REPO_ROOT, canaries) == "PROVIDER_WORK_ROOT_NOT_NEUTRAL"
    assert DS.work_root_refusal(tmp_path / "missing", []) == "PROVIDER_WORK_ROOT_NOT_NEUTRAL"
    assert DS.work_root_refusal(tmp_path, []) is None
    _need_pin()
    wire_dir, body = provider_run["scratch"] / "wire", provider_run["receipt"]["core"]["witness_body"]
    assert DS.wire_events_ok(body["wire"]["events"])  # both first passes committed before the batch returned
    children = body["children"]
    assert len({c["session_id"] for c in children} | {body["parent_session_id"]}) == 3
    assert children[0]["subagent_id"] != children[1]["subagent_id"] and all(c["effective_tools"] == [] for c in children)
    for i in (0, 1):
        sent = json.loads((wire_dir / f"request-{i}.json").read_bytes())
        text = "\n".join(DS._strings(sent)).replace("\\", "/").casefold()
        assert not [c for c in canaries if c.replace("\\", "/").casefold() in text]
        assert "(utc, utc+00:00)" in text and sent["input"] == [{"role": "user", "content": json.loads(
            (wire_dir / "plan.json").read_bytes())["tasks"][i]["goal"]}]
        assert DS.task_marker(1 - i, body["wire"]["nonce"]) not in text


# ============================================================================ R003


def _plan(tmp_path):
    plan = {"schema_id": OP.OPERATOR_PLAN_SCHEMA, "code_identity": OP.code_identity(), "profile_id": WINDOWS_PROFILE,
            "route": dict(DS.PROVIDER_ROUTE), "bounds": OP.real_bounds()}
    path = tmp_path / "operator_plan.json"
    path.write_bytes(json.dumps(plan, sort_keys=True).encode("utf-8"))
    return plan, path, SG.sha256_hex(path.read_bytes())


def _grant(plan_sha, plan, **change):
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    grant = {"schema_id": OP.GRANT_SCHEMA, "grant_id": "w14b-grant-0001", "issued_by": "Karl",
             "issued_at": (now - datetime.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "expires_at": (now + datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "plan_sha256": plan_sha, "code_identity": plan["code_identity"], "profile_id": plan["profile_id"],
             "route": dict(plan["route"]), "bounds": dict(plan["bounds"]), "max_attempts": 1,
             "rubric_commitment": "sha256:" + "c" * 64}
    grant.update(change)
    return json.dumps(grant).encode("utf-8")


def test_w14b_transport_and_grant_bounds(seeded, tmp_path, monkeypatch):
    plan, plan_path, plan_sha = _plan(tmp_path)
    ledger = (tmp_path / "ledger").resolve()
    ledger.mkdir()
    now = datetime.datetime.now(datetime.timezone.utc)
    check = lambda raw, **k: OP.grant_refusal(raw, plan, plan_sha, ledger, profile_id=k.get("profile", WINDOWS_PROFILE),  # noqa: E731
                                              now=k.get("now", now))
    assert check(_grant(plan_sha, plan)) is None
    future = now + datetime.timedelta(hours=2)
    for code, raw, extra in (
            ("GRANT_ABSENT", None, {}), ("GRANT_INVALID", b"{", {}), ("GRANT_INVALID", b"", {}),
            ("GRANT_INVALID", _grant(plan_sha, plan, extra_scope="all"), {}),
            ("GRANT_INVALID", _grant(plan_sha, plan, issued_by="CC"), {}),
            ("GRANT_INVALID", _grant(plan_sha, plan, max_attempts=2), {}),
            ("GRANT_INVALID", _grant(plan_sha, plan, expires_at="2099-01-01T00:00:00Z"), {}),
            ("GRANT_EXPIRED", _grant(plan_sha, plan), {"now": future}),
            ("GRANT_PLAN_MISMATCH", _grant("0" * 64, plan), {}),
            ("GRANT_RELEASE_MISMATCH", _grant(plan_sha, plan, code_identity="code:sha256:" + "0" * 64), {}),
            ("GRANT_PROFILE_MISMATCH", _grant(plan_sha, plan), {"profile": None}),
            ("GRANT_ROUTE_MISMATCH", _grant(plan_sha, plan, route=dict(H1.ROUTE)), {}),
            ("GRANT_BUDGET_MISMATCH", _grant(plan_sha, plan, bounds=dict(plan["bounds"], max_requests=3)), {}),
            ("GRANT_RUBRIC_COMMITMENT_MISSING", _grant(plan_sha, plan, rubric_commitment=""), {}),
            ("GRANT_SECRET_MATERIAL", _grant(plan_sha, plan, grant_id="w14b-0001", note="api_key=sk-" + "a" * 40), {})):
        assert check(raw, **extra) == code, code
    # The real lane: grant first, a durable attempt record, then the credential-bridge blocker. Nothing launches.
    launched = []
    monkeypatch.setattr(DS, "execute_worker", lambda *a, **k: launched.append("worker"))
    monkeypatch.setattr(DS, "provider_profile", lambda root: (WINDOWS_PROFILE, "PROFILE_MATCH"))
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: launched.append("socket"))
    grant_path = tmp_path / "grant.json"
    run = lambda: OP.run_safe(_args("run-real", plan=plan_path, grant=grant_path, ledger_dir=ledger, pin_root=tmp_path))  # noqa: E731
    assert run() == {"status": "STOPPED", "reason_code": "GRANT_ABSENT"} and not os.listdir(ledger)
    grant_path.write_bytes(_grant(plan_sha, plan, expires_at="2001-01-01T00:00:00Z", issued_at="2000-12-31T23:00:00Z"))
    assert run()["reason_code"] == "GRANT_EXPIRED" and not os.listdir(ledger)
    grant_path.write_bytes(_grant(plan_sha, plan))
    assert run() == {"status": "BLOCKED", "reason_code": "REAL_CREDENTIAL_BRIDGE_NOT_AUTHORIZED",
                     "blocker": OP.REAL_BLOCKER, "grant_consumed": True, "worker_launches": 0,
                     "real_provider_requests": 0, "credential_reads": 0}
    record = json.loads((ledger / "w14b-grant-0001.attempt.json").read_bytes())
    assert record["attempted"] == 1 and record["sent"] == record["completed"] == record["credential_reads"] == 0
    assert run()["reason_code"] == "GRANT_REPLAYED" and not launched  # one use: never a second attempt
    assert OP.main(["run-real", "--plan", str(plan_path), "--grant", str(grant_path), "--ledger-dir", str(ledger),
                    "--pin-root", str(tmp_path)]) == 1
    monkeypatch.undo()
    # Mock fixtures for every transport failure class are closed and bounded at the transport.
    nonce = "0123456789abcdef"
    for kind in DS.PROVIDER_KINDS:
        status, data = DS.provider_response(0, DS.wire_fixture("ok", kind=kind), nonce)
        assert status in (200, 307, 429, 500)
        if kind == "reply":
            assert DS._sse_final(data)["usage"]["total_tokens"] == 128
        elif kind in ("failed", "no_completed"):
            with pytest.raises(DS.DelegationRefusal, match="PROVIDER_STREAM_NOT_COMPLETED"):
                DS._sse_final(data)
        elif kind == "event_flood":
            assert data.count(b"\n\n") > DS.PROVIDER_BOUNDS["max_sse_events"]
        elif kind == "oversize":
            assert len(data) > DS.PROVIDER_BOUNDS["max_response_bytes"]
    _need_pin()
    for kind, timeout, expected in (("read_timeout", None, "WIRE_ATTEMPT_CAP_EXCEEDED"),
                                    ("event_flood", None, "PROVIDER_STREAM_EVENT_CAP"),
                                    ("tool_call", None, "WIRE_TOOL_CALL_REFUSED"),
                                    ("hang", 25, "WORKER_TIMEOUT")):
        result, scratch = _direct(seeded, tmp_path, _fixtures(kind0=kind), timeout=timeout, name=kind)
        assert result.status == "REFUSED" and expected in result.refusal_codes and result.witness is None, kind
        receipt = result.receipt
        assert receipt["real_provider_requests"] == 0
        if kind == "hang":  # a killed worker never publishes counters as zero
            assert receipt["network_attempts_denied"] == "UNKNOWN" == receipt["wire_attempts"]
        else:
            assert receipt["network_attempts_denied"] == 0
            admitted = [a for a in receipt["wire_attempts"] if a["refusal"] is None]
            assert len(admitted) <= 2 and all(a["sdk_retry_count"] == "0" for a in admitted)
            assert all(a["task_index"] in (0, 1) for a in receipt["wire_attempts"])


# ============================================================================ R004


def test_w14b_provenance_and_quality(provider_run, seeded, tmp_path):
    for kind in ("no_usage", "bad_usage", "wrong_model"):
        status, data = DS.provider_response(1, DS.wire_fixture("ok", kind=kind), "0123456789abcdef")
        final = DS._sse_final(data)
        assert ("usage" not in final) if kind == "no_usage" else (
            final["model"] == "other-model" if kind == "wrong_model" else
            final["usage"]["total_tokens"] != final["usage"]["input_tokens"] + final["usage"]["output_tokens"])
    _need_pin()
    core = provider_run["receipt"]["core"]
    body, delegation = core["witness_body"], core["delegation_receipt"]
    roles = body["wire"]["roles"]
    assert [r["synthetic_usage"] for r in roles] == delegation["synthetic_usage"] == [{"input": 64, "output": 64}] * 2
    assert [c["tokens"] for c in body["children"]] == [r["synthetic_usage"] for r in roles]  # from the stream, not 0
    assert all(c["cost"] == "UNKNOWN" for c in body["children"]) and core["evidence_planes"]["cost"] == "UNKNOWN"
    assert type(delegation["pricing_lookups_suppressed"]) is int and delegation["pricing_lookups_suppressed"] >= 1
    assert [r["synthetic_response_id"] for r in roles] == [f"resp_mock_{i}_{body['wire']['nonce']}" for i in (0, 1)]
    assert core["evidence_class"] == DS.PROVIDER_EVIDENCE_CLASS != DS.WIRE_EVIDENCE_CLASS
    assert core["acceptance_status"] == "PROVIDER_ROUTE_MOCK_ONLY_REAL_ACCEPTANCE_BLOCKED"
    claims = core["cooperation"]["cooperation"]["claims"]
    assert core["cooperation"]["cooperation"]["outcome"] == "CITATIONS_VERIFIED_REVIEW_REQUIRED"
    assert {c["status"] for c in claims} == {HC.SUPPORTED} and {c["stance"] for c in claims} == {"FOR", "AGAINST"}
    assert not {"probability", "forecast_probability"} & set(json.dumps(core["cooperation"]).split('"'))
    # Upstream treats a failed or unterminated stream as a completed child; the host recomputation refuses it.
    result, _ = _direct(seeded, tmp_path, _fixtures(kind1="failed"), name="failed")
    assert result.status == "REFUSED" and "PROVIDER_STREAM_NOT_COMPLETED" in result.refusal_codes
    # Fabricated quotes are not grounded: nothing is appended and no receipt is sealed.
    registry = _registry_copy(seeded, tmp_path)
    rows = _rows(registry)
    fake = _write_case(tmp_path, _case(seeded, forecaster=_claims("f1", "p1", "FOR", "cpi-pro", FAKE)), "fake.json")
    assert _mock(fake, seeded, registry, tmp_path / "s-f")["reason_code"] == "COOPERATION_NOT_GROUNDED:INCONCLUSIVE"
    assert _rows(registry) == rows and not (tmp_path / "s-f" / "receipt.json").exists()


# ============================================================================ R005


def test_w14b_native_advisory_integration(provider_run, seeded, tmp_path):
    registry = _registry_copy(seeded, tmp_path)
    rows = _rows(registry)
    if not (APPROVED and WORK):  # without the pin the opt-in refuses before any append and leaves no receipt
        result = _mock(_write_case(tmp_path, _case(seeded)), seeded, registry, tmp_path / "absent")
        assert result == {"status": "STOPPED", "reason_code": "DELEGATION_REFUSED:PINNED_RUNTIME_UNAVAILABLE"}
        assert _rows(registry) == rows and not (tmp_path / "absent" / "receipt.json").exists()
    _need_pin()
    core = provider_run["receipt"]["core"]
    entries = AFR.load_and_verify_alpha_factory_registry(provider_run["registry"]).snapshot.entries
    added = entries[provider_run["rows_before"]:]
    assert [e.record_kind for e in added] == ["RESEARCH_EPISODE"] and added[0].record_id == core["episode_id"]
    episode, section = added[0].record, core["witness_body"]["wire"]
    assert episode.result_state == "DATA_INSUFFICIENT" and episode.human_review_required is True
    assert episode.producer_receipt_ref == section["commitment"] and section["commitment"].startswith(DS.PROVIDER_BINDING_PREFIX)
    case = json.loads(provider_run["case"].read_bytes())
    binding = W13.source_binding(case, core["grounding_receipt_id"])
    assert {OP.SOURCE_PREFIX + binding, section["commitment"], core["witness_body"]["stable_binding"]} \
        < set(episode.deterministic_evidence_refs)
    assert json.loads(episode.evidence_regime_json)["evidence_class"] == DS.PROVIDER_EVIDENCE_CLASS
    # One attempt per registry and binding; an existing scratch is only cold-verified, never re-dispatched.
    again = tmp_path / "again"
    assert _mock(provider_run["case"], seeded, provider_run["registry"], again) == {
        "status": "STOPPED", "reason_code": "PROVIDER_SOURCE_BINDING_ALREADY_RECORDED"}
    assert not (again / "wire").exists()
    repeat = _mock(provider_run["case"], seeded, provider_run["registry"], provider_run["scratch"])
    assert repeat["status"] == "IDEMPOTENT_VERIFIED" and _rows(provider_run["registry"]) == provider_run["rows_before"] + 1
    # v2 and v3 never accept each other's scratch or witness.
    assert W13.verify_sdk_mock(provider_run["scratch"], provider_run["registry"])["status"] == "TAMPER_DETECTED"
    with pytest.raises(DS.DelegationRefusal):
        DS.claim_witness(DS.DelegationWitness(core["witness_id"], json.dumps(core["witness_body"])),
                         prefix=DS.WIRE_WITNESS_PREFIX)


# ============================================================================ R006


def test_w14b_evidence_and_authority(provider_run):
    assert DS.PROVIDER_EFFECTS["real_provider_requests"] == 0 and DS.PROVIDER_EFFECTS["credential_reads"] == 0
    assert DS.PROVIDER_EFFECTS["provider_cost"] == "UNKNOWN" and DS.PROVIDER_EFFECTS["order_effects"] == 0
    assert OP.CONDITIONS["REAL_PROVIDER"] == "BLOCKED_PROTECTED_CREDENTIAL_BRIDGE_AMENDMENT_REQUIRED"
    assert OP.CONDITIONS["TE"] == "DISABLED_NOT_RECOMMENDED" and OP.CONDITIONS["STAGE_B"] == "UNCHANGED_NOT_AUTHORIZED"
    assert set(W13.AUTHORITY.values()) == {True} and "no_execution_authority" in W13.AUTHORITY
    # Neither the operator nor the shared worker module imports or names any credential, OAuth, order or venue code.
    for path in (Path(OP.__file__), Path(DS.__file__)):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not {m for m in names - {"secrets"} if any(w in m for w in (  # stdlib nonce source only
            "oauth", "credential", "secret", "keyring", "execution", "order", "wallet", "requests", "socket", "httpx"))}
    source = Path(OP.__file__).read_text(encoding="utf-8") + Path(DS.__file__).read_text(encoding="utf-8")
    assert "auth.json" not in source and "OPENAI_API_KEY" not in source and "import oauth" not in source
    _need_pin()
    core = provider_run["receipt"]["core"]
    assert core["evidence_planes"]["provider"] == "NOT_CONTACTED" and core["effects"] == DS.PROVIDER_EFFECTS
    assert core["conditions"] == OP.CONDITIONS and core["authority"] == W13.AUTHORITY
    assert core["delegation_receipt"]["network_attempts_denied"] == 0 and core["route"] == DS.PROVIDER_ROUTE


# ============================================================================ R007


def test_w14b_release_and_replay(provider_run, seeded, tmp_path, capsys):
    with pytest.raises(SystemExit) as usage:
        OP.main(["run-real", "--plan"])
    assert usage.value.code == 2
    assert json.loads(capsys.readouterr().out) == {"status": "USAGE_ERROR", "reason_code": "USAGE_INVALID"}
    identity = OP.code_identity()
    assert {Path(DS.__file__), Path(W13.__file__), Path(OP.__file__)} <= set(OP.CODE_FILES) and identity.startswith("code:")
    _need_pin()
    scratch, registry = provider_run["scratch"], provider_run["registry"]
    assert _verify(scratch, registry)["status"] == "VERIFIED"
    for name, change in (("request", lambda d: (d / "wire" / "request-1.json").write_bytes(
                              (d / "wire" / "request-1.json").read_bytes().replace(b'"store":false', b'"store":true '))),
                         ("receipt", lambda d: (d / "receipt.json").write_bytes(
                             (d / "receipt.json").read_bytes().replace(b'"worker_exit_code": 0', b'"worker_exit_code": 1'))),
                         ("extra", lambda d: (d / "wire" / "extra.json").write_bytes(b"{}"))):
        copy = (tmp_path / f"t-{name}").resolve()
        shutil.copytree(scratch, copy)
        change(copy)
        verdict = _verify(copy, registry)
        assert verdict["status"] in ("TAMPER_DETECTED", "STOPPED"), name
    # The exact offline operator plan is written for a separate grant; the software state stays BLOCKED.
    planned = OP.run_safe(_args("plan-real", case=provider_run["case"], grounding_scratch=seeded["scratch"],
                                scratch_dir=(tmp_path / "plan").resolve(), pin_root=Path(APPROVED), work_root=Path(WORK)))
    assert planned["status"] == "PLAN_WRITTEN" and planned["software_terminal_state"] == "BLOCKED"
    plan = json.loads((tmp_path / "plan" / "operator_plan.json").read_bytes())
    assert plan["code_identity"] == identity and plan["profile_id"] in DS.approved_profile_ids()
    assert plan["route"] == DS.PROVIDER_ROUTE and plan["bounds"] == OP.real_bounds()
    assert plan["blocker"] == OP.REAL_BLOCKER and str(Path.home()) not in json.dumps(plan)
