"""S10-HERMES-DELEGATED-SPECIALISTS-01: the REAL pinned upstream ``delegate_task`` under an offline scripted provider.

Every worker run below executes the exact pinned Hermes v0.21.3 checkout (commit 345cd2b) in its own
venv: upstream ``delegate_task`` -> ``_build_children`` -> ``_build_child_agent`` and ``_Batch.run_child``
-> ``_run_single_child`` are the originals. Only the provider client at ``agent.process_bootstrap.OpenAI``
is scripted; sockets and subprocesses are denied inside the worker. The pin is located through
``POLYMARKET_HERMES_PIN_ROOT``; without it the native tests skip (hosted CI has no pin). A configured
but non-matching pin FAILS rather than skips.
"""
from __future__ import annotations

import copy
import dataclasses
import inspect
import json
import os
from pathlib import Path
import shutil

import pytest

from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS
from src.research_runtime.hermes_controlled_runtime.policy import (
    DelegatedSpecialistsPolicy,
    PolicyBroadeningError,
)

PIN = os.environ.get("POLYMARKET_HERMES_PIN_ROOT")
pinned = pytest.mark.skipif(not PIN, reason="POLYMARKET_HERMES_PIN_ROOT not set: exact pinned Hermes checkout absent")
POLICY = DelegatedSpecialistsPolicy()
FORBIDDEN_TOOLS = {"terminal", "write_file", "patch", "read_file", "execute_code", "process", "browser_navigate",
                   "memory", "cronjob", "delegate_task", "clarify", "search_files"}
# FORECASTER output carries a forged self-report; the witness must ignore it.
FORGED = '{"claims": [], "role": "FALSIFIER", "subagent_id": "sa-9-forged", "session_id": "forged-session"}'
GOOD = {0: DS.scripted_reply(FORGED), 1: DS.scripted_reply('{"claims": []}')}


def _run(scripted=None, *, parent_toolsets=None, defense_probe=None, managed=None, timeout=None, policy=POLICY):
    request = DS.prepare_request(policy, request_id="w01-test", source_binding_sha256="a" * 64,
                                 goals=("forecast the frozen question", "falsify the forecast"),
                                 contexts=("frozen scope", "frozen scope"), scripted=scripted or GOOD)
    if parent_toolsets is not None:
        request["parent_toolsets"] = parent_toolsets
    if defense_probe is not None:
        request["defense_probe"] = defense_probe
    outcome, raw = DS.execute_worker(policy, PIN, request, managed_config_bytes=managed, timeout_seconds=timeout)
    return request, outcome, raw, DS.validate_witness(policy, request, outcome, raw)


@pytest.fixture(scope="module")
def witnessed():
    assert DS.verify_pin(PIN) is None, "configured pin is not the exact clean pinned checkout"
    return _run()


def _codes(witnessed, mutate):
    request, outcome, raw, _ = witnessed
    changed = copy.deepcopy(raw)
    mutate(changed)
    return DS.validate_witness(POLICY, request, outcome, changed)


@pinned
def test_pinned_upstream_delegate_task_real_function_called_offline(witnessed, tmp_path):
    request, outcome, raw, codes = witnessed
    assert codes == [] and outcome.exit_code == 0 and not outcome.timed_out
    assert raw["seam_sha256"] == DS.PIN_SEAM_SHA256 and raw["delegate_module_is_pinned"] is True
    assert raw["delegate_called"] is True and raw["restored"] is True and raw["late_runs"] == 0
    assert len(raw["builds"]) == 2 and len(raw["runs"]) == 2  # two real constructor + two real executor calls
    assert sorted(r["task_index"] for r in raw["delegate_results"]) == [0, 1]
    assert {r["status"] for r in raw["delegate_results"]} == {"completed"}
    assert [m["task_index"] for m in sorted(raw["model_requests"], key=lambda m: m["task_index"])] == [0, 1]
    assert raw["network_attempts"] and set(raw["network_attempts"]) == {"SENTINEL_LOOPBACK"}  # all denied
    # The worker passes background=False to the genuine entrypoint and never replaces delegate_task itself.
    source = inspect.getsource(DS._worker)
    assert "dt.delegate_task(" in source and "background=False" in source
    assert "dt.delegate_task =" not in source and "_build_children =" not in source
    # Full producer entrypoint: sealed, one-shot claimable witness.
    result = DS.run_delegated_specialists(POLICY, PIN, request_id="w01-producer", source_binding_sha256="b" * 64,
                                          goals=("forecast", "falsify"), contexts=("c", "c"), scripted=GOOD)
    assert result.status == "WITNESSED" and result.refusal_codes == ()
    body = DS.claim_witness(result.witness)
    assert body["upstream_calls_observed"] == {"delegate_task": 1, "_build_child_agent": 2, "_run_single_child": 2}
    assert body["evidence_class"] == "OFFLINE_NATIVE_DELEGATION_TEST_ONLY"
    assert body["acceptance_status"] == "OFFLINE_IMPLEMENTATION_COMPLETE_REAL_PROVIDER_ACCEPTANCE_PENDING"
    # Removing or changing the pinned native entrypoint breaks acceptance before any launch.
    fake = tmp_path / "pin"
    for rel in DS.PIN_SEAM_SHA256:
        (fake / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(PIN) / rel, fake / rel)
    (fake / ".git").mkdir()
    (fake / ".git" / "HEAD").write_text(DS.PIN_COMMIT + "\n", encoding="ascii")
    DS.pin_python(fake).parent.mkdir(parents=True)
    DS.pin_python(fake).write_bytes(b"")
    assert DS.verify_pin(fake) is None
    native = (fake / "tools" / "delegate_tool.py").read_text(encoding="utf-8")
    (fake / "tools" / "delegate_tool.py").write_text(native.replace("def _run_single_child(", "def _gone("), encoding="utf-8")
    assert DS.verify_pin(fake) == "PIN_SOURCE_MISMATCH"
    (fake / "tools" / "delegate_tool.py").unlink()
    assert DS.verify_pin(fake) == "PIN_SOURCE_MISMATCH"
    (fake / ".env").write_text("", encoding="ascii")
    assert DS.verify_pin(fake) == "PIN_ENV_FILE_PRESENT"
    assert DS.verify_pin(tmp_path / "absent") == "PINNED_RUNTIME_UNAVAILABLE"
    # A synthetic text receipt (no worker witness) is never a success.
    assert DS.validate_witness(POLICY, request, outcome, None) == ["WITNESS_MISSING"]


@pinned
def test_actual_toolset_intersection_and_composite_denials(witnessed):
    _, _, raw, _ = witnessed
    assert raw["parent"]["valid_tools"] == raw["parent"]["schema_tools"] == list(DS.PARENT_TOOLS)
    for build in raw["builds"]:  # true post-init AIAgent state, observed before the child's first inference
        assert build["valid_tools"] == build["schema_tools"] == list(DS.CHILD_TOOLS)
        assert build["enabled_toolsets"] == ["web"] and not FORBIDDEN_TOOLS & set(build["valid_tools"])
    for request in raw["model_requests"]:  # what the provider boundary was actually offered
        assert set(request["tools"]) <= set(DS.CHILD_TOOLS)
    # Composite parent: the real resolver would expand hermes-cli; the parent gate refuses before delegation.
    _, _, composite, codes = _run(parent_toolsets=["hermes-cli"])
    assert "PARENT_TOOLS_NOT_ALLOWED" in codes and composite["delegate_called"] is False
    assert composite["builds"] == [] and composite["model_requests"] == []
    # Defense in depth: with the parent gate skipped, the REAL upstream resolver hands the child terminal/file
    # tools and the construction observer refuses it before inference; the probe itself is never accepted.
    _, _, probe, codes = _run(parent_toolsets=["hermes-cli"], defense_probe="SKIP_PARENT_GATE")
    assert {"CHILD_TOOLS_NOT_ALLOWED", "PRE_INFERENCE_REFUSAL", "DEFENSE_PROBE_NEVER_ACCEPTED"} <= set(codes)
    assert FORBIDDEN_TOOLS & set(probe["builds"][0]["valid_tools"])
    assert probe["runs"] == [] and probe["model_requests"] == []
    # Dynamic registry / toolset drift in the observed state is refused.
    assert "CHILD_TOOLS_NOT_ALLOWED" in _codes(witnessed, lambda r: r["builds"][1]["valid_tools"].append("terminal"))
    assert "MODEL_FACING_TOOLS_NOT_ALLOWED" in _codes(witnessed, lambda r: r["model_requests"][0]["tools"].append("patch"))
    assert "PARENT_TOOLS_NOT_ALLOWED" in _codes(witnessed, lambda r: r["parent"]["schema_tools"].append("terminal"))
    with pytest.raises(PolicyBroadeningError):
        DelegatedSpecialistsPolicy(child_tools=("web_extract", "web_search", "terminal"))
    with pytest.raises(PolicyBroadeningError):
        DelegatedSpecialistsPolicy(parent_toolsets=("hermes-cli",))


@pinned
def test_no_recursive_or_mcp_inherited_delegation(witnessed):
    _, _, raw, _ = witnessed
    assert raw["knobs"] == DS.expected_knobs(POLICY)
    assert raw["knobs"]["max_spawn_depth"] == 1 and raw["knobs"]["orchestrator_enabled"] is False
    assert raw["knobs"]["inherit_mcp_toolsets"] is False and raw["knobs"]["subagent_auto_approve"] is False
    for build in raw["builds"]:
        assert build["depth"] == 1 and build["delegate_role"] == "leaf" and "delegate_task" not in build["valid_tools"]
    mapping = POLICY.managed_config_mapping()
    mapping["delegation"].update(max_spawn_depth=2, orchestrator_enabled=True, inherit_mcp_toolsets=True)
    hostile = json.dumps(mapping, sort_keys=True).encode("utf-8")
    _, _, refused, codes = _run(managed=hostile)
    assert "CONFIG_KNOB_MISMATCH" in codes and refused["delegate_called"] is False and refused["builds"] == []
    assert "CHILD_CONSTRUCTION_INVALID" in _codes(witnessed, lambda r: r["builds"][0].update(delegate_role="orchestrator"))
    assert "CONFIG_KNOB_MISMATCH" in _codes(witnessed, lambda r: r["knobs"].update(inherit_mcp_toolsets=True))
    for broadening in ({"max_spawn_depth": 2}, {"orchestrator_enabled": True}, {"inherit_mcp_toolsets": True},
                       {"background": True}, {"max_concurrent_children": 3}, {"subagent_auto_approve": True}):
        with pytest.raises(PolicyBroadeningError):
            DelegatedSpecialistsPolicy(**broadening)


@pinned
def test_true_child_provenance_witness_not_model_self_report(witnessed):
    request, outcome, raw, _ = witnessed
    builds = {b["task_index"]: b for b in raw["builds"]}
    for run in raw["runs"]:
        assert run["session_id"] == builds[run["task_index"]]["session_id"]
        assert builds[run["task_index"]]["parent_session_id"] == raw["parent"]["session_id"]
    assert len({b["session_id"] for b in raw["builds"]} | {raw["parent"]["session_id"]}) == 3
    assert len({b["subagent_id"] for b in raw["builds"]}) == 2
    witness = DS.seal(POLICY, request, raw)
    body = json.loads(witness.body_json)
    first = body["children"][0]
    assert first["role"] == "FORECASTER"  # bound by task index; the child's text claims FALSIFIER
    assert first["subagent_id"] != "sa-9-forged" and first["session_id"] != "forged-session"
    assert all(c["cost"] == "UNKNOWN" for c in body["children"])  # absent/ambiguous cost is never zero
    # Unobserved / hook-only / forged evidence produces no success.
    assert "CHILD_RUN_UNOBSERVED_CONSTRUCTION" in _codes(witnessed, lambda r: r["runs"][1].update(session_id="ghost"))
    assert "CHILD_CALLS_INCOMPLETE" in _codes(witnessed, lambda r: r["builds"].pop())
    assert "CHILD_CALLS_INCOMPLETE" in _codes(witnessed, lambda r: r.update(builds=[]))
    assert "WITNESS_REQUEST_MISMATCH" in _codes(witnessed, lambda r: r.update(nonce="replayed"))
    forged = DS.DelegationWitness(DS.WITNESS_PREFIX + "0" * 64, witness.body_json)
    with pytest.raises(DS.DelegationRefusal, match="WITNESS_NOT_HOST_ISSUED"):
        DS.claim_witness(forged)
    with pytest.raises(DS.DelegationRefusal, match="WITNESS_NOT_HOST_ISSUED"):
        DS.claim_witness(json.loads(witness.body_json))
    swapped = json.loads(witness.body_json)
    swapped["children"][0]["role"], swapped["children"][1]["role"] = "FALSIFIER", "FORECASTER"
    with pytest.raises(DS.DelegationRefusal, match="WITNESS_TAMPERED"):
        DS.claim_witness(dataclasses.replace(witness, body_json=json.dumps(swapped, sort_keys=True)))
    assert DS.claim_witness(witness)["children"][1]["role"] == "FALSIFIER"
    with pytest.raises(DS.DelegationRefusal, match="WITNESS_ALREADY_CONSUMED"):
        DS.claim_witness(witness)


@pinned
def test_refused_child_failure_missing_role_and_budget_overrun(witnessed):
    over = POLICY.max_child_tokens
    failing = {0: DS.scripted_reply("unused", mode="raise"), 1: DS.scripted_reply('{"claims": []}', prompt_tokens=over)}
    _, outcome, raw, codes = _run(failing)
    assert "CHILD_NOT_COMPLETED" in codes and "CHILD_BUDGET_EXCEEDED" in codes and raw["restored"] is True
    # Timeout: the whole worker tree is killed and nothing it may write later is read.
    sleepy = {0: DS.scripted_reply('{"claims": []}'), 1: DS.scripted_reply('{"claims": []}', mode="sleep", seconds=120)}
    _, outcome, raw, codes = _run(sleepy, timeout=20)
    assert outcome.timed_out and raw is None and codes == ["WORKER_TIMEOUT"]
    # Partial, duplicate, unknown and uncertain results never pass.
    assert "CHILD_CALLS_INCOMPLETE" in _codes(witnessed, lambda r: r["runs"].pop())
    assert "CHILD_IDENTITY_DUPLICATE_OR_MISSING" in _codes(
        witnessed, lambda r: r["builds"][1].update(session_id=r["builds"][0]["session_id"]))
    assert "CHILD_ROLE_INDEX_INVALID" in _codes(witnessed, lambda r: r["builds"][1].update(task_index=0))
    assert "CHILD_NOT_COMPLETED" in _codes(witnessed, lambda r: r["runs"][0].update(status=None))
    assert "CHILD_NOT_COMPLETED" in _codes(witnessed, lambda r: r["runs"][0].update(truncated=True))
    # S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: each single sign of an unfinished child is enough, for either child, and a
    # delegate that says "completed" does not outvote it. The run that failed once in the pin was refused by this very rule.
    for index in (0, 1):
        for sign in ({"exit_reason": "interrupted"}, {"exit_reason": None}, {"error_present": True}, {"status": "timeout"}):
            assert _codes(witnessed, lambda r: r["runs"][index].update(sign)) == ["CHILD_NOT_COMPLETED"], (index, sign)  # noqa: B023
    assert "CHILD_USAGE_UNKNOWN" in _codes(witnessed, lambda r: r["runs"][0].update(api_calls=None))
    assert "CHILD_MODEL_CALLS_UNACCOUNTED" in _codes(witnessed, lambda r: r["model_requests"].append(
        {"task_index": 0, "tools": list(DS.CHILD_TOOLS)}))
    assert "DELEGATE_RESULT_NOT_COMPLETED" in _codes(witnessed, lambda r: r["delegate_results"].pop())
    assert "LATE_CHILD_PUBLICATION" in _codes(witnessed, lambda r: r.update(late_runs=1))
    assert "OFFLINE_BOUNDARY_VIOLATION" in _codes(witnessed, lambda r: r["network_attempts"].append("OTHER"))
    request, out, raw, _ = witnessed
    strict = DelegatedSpecialistsPolicy(cost_certainty_required=True)
    assert "CHILD_COST_UNKNOWN" in DS.validate_witness(strict, dict(request, expected_knobs=DS.expected_knobs(strict)),
                                                       out, raw)
    assert DS.run_delegated_specialists(object(), PIN, request_id="x", source_binding_sha256="c" * 64, goals=("a", "b"),
                                        contexts=("c", "c"), scripted=GOOD).refusal_codes == ("DELEGATED_POLICY_REQUIRED",)
    refused = DS.run_delegated_specialists(POLICY, PIN, request_id="x", source_binding_sha256="c" * 64, goals=("a", "b"),
                                           contexts=("c", "c"), scripted={0: GOOD[0]})
    assert refused.status == "REFUSED" and refused.witness is None


def test_delegated_policy_is_separate_and_cannot_broaden():
    from src.research_runtime.hermes_controlled_runtime import policy as P

    assert POLICY.policy_id.startswith("hermesdelegatedpolicy:sha256:")
    assert POLICY.policy_id != P.DEFAULT_HERMES_INVOCATION_POLICY.policy_id
    assert not issubclass(DelegatedSpecialistsPolicy, P.HermesInvocationPolicy)
    assert POLICY.parent_tools == DS.PARENT_TOOLS and POLICY.child_tools == DS.CHILD_TOOLS
    assert POLICY.roles == DS.ROLE_BY_INDEX and POLICY.transport == "OFFLINE_SCRIPTED_PROVIDER_BOUNDARY"
    assert DelegatedSpecialistsPolicy(child_max_iterations=1).policy_id != POLICY.policy_id
    for bad in ({"transport": "REAL_PROVIDER"}, {"worker_timeout_seconds": 10_000}, {"max_child_api_calls": 0},
                {"cost_certainty_required": 1}, {"automatic_retry": True}):
        with pytest.raises(PolicyBroadeningError):
            DelegatedSpecialistsPolicy(**bad)


# =====================================================================================
# S10-HERMES-SPECIALIST-PROVIDER-PREP-01 R001-R004: SDK_MOCK_ONLY (genuine pinned OpenAI SDK, mock HTTP wire).
# The contract, refusal and gate parts of every node run everywhere; only the native part needs the pin.
# =====================================================================================

W13_GOALS = ("forecast the frozen question", "falsify the frozen forecast")
W13_CONTEXT = 'frozen scope and cutoff\n{"cpi": "admitted evidence é \\"quoted\\""}'
W13_OUT = ('{"claims": ["forecaster-only output"]}', '{"claims": ["falsifier-only output"]}')
W13_SCOPE = {"question_id": "q-w13", "source_cutoff": "2026-06-01T00:00:00Z"}
W13_INPUTS = {"request_id": "w13-test", "source_binding_sha256": "e" * 64, "scope": W13_SCOPE, "goals": W13_GOALS,
              "context": W13_CONTEXT}


def _need_pin():
    if not PIN:
        pytest.skip("POLYMARKET_HERMES_PIN_ROOT not set: exact pinned Hermes checkout absent")


def _fixtures(kind0="reply", kind1="reply"):
    return {0: DS.wire_fixture(W13_OUT[0], kind=kind0), 1: DS.wire_fixture(W13_OUT[1], prompt_tokens=70, kind=kind1)}


def _wire(tmp_path, name="wire", *, fixtures=None, timeout=None, **changed):
    wire_dir = tmp_path / name
    result = DS.run_wire_specialists(POLICY, PIN, wire_dir=wire_dir, fixtures=fixtures or _fixtures(),
                                     timeout_seconds=timeout, **dict(W13_INPUTS, **changed))
    return wire_dir, result


def _wire_raw(tmp_path, name, *, contexts=None, bounds=None, plan_sha256=None, mode=DS.WIRE_MODE):
    """The same worker entry with hostile frozen inputs that the host producer itself never builds."""
    fixtures = _fixtures()
    request = DS.prepare_request(POLICY, request_id="w13-test", source_binding_sha256="e" * 64, goals=W13_GOALS,
                                 contexts=contexts or (W13_CONTEXT, W13_CONTEXT), scripted=fixtures)
    plan = DS._canonical(DS.wire_plan(POLICY, request_id="w13-test", source_binding_sha256="e" * 64, scope=W13_SCOPE,
                                      tasks=request["tasks"], nonce=request["nonce"], fixtures=fixtures))
    (tmp_path / name).mkdir()
    (tmp_path / name / "plan.json").write_bytes(plan)
    request["wire"] = {"mode": mode, "dir": str((tmp_path / name).resolve()),
                       "plan_sha256": plan_sha256 or DS._sha(plan), "bounds": dict(DS.WIRE_BOUNDS, **(bounds or {}))}
    outcome, raw = DS.execute_worker(POLICY, PIN, request)
    return tmp_path / name, outcome, raw, DS.validate_witness(POLICY, request, outcome, raw)


@pytest.fixture(scope="module")
def wired(tmp_path_factory):
    """One genuine SDK_MOCK_ONLY batch; None without the pin so the unpinned parts of each node still run."""
    return _wire(tmp_path_factory.mktemp("w13")) if PIN else None


def _body(index, nonce="0" * 16, *, context=W13_CONTEXT, **changed):
    tasks = DS.wire_tasks(W13_GOALS, context, nonce)
    system = f"host prefix\n\nYOUR TASK:\n{tasks[index]['goal']}\n\nCONTEXT:\n{context}\n\nhost suffix"
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": tasks[index]["goal"]}],
            "model": DS.SENTINEL_MODEL, "max_tokens": DS.WIRE_BOUNDS["max_tokens"],
            "tools": [{"type": "function", "function": {"name": n}} for n in DS.CHILD_TOOLS]}
    return json.dumps(dict(body, **changed), ensure_ascii=False).encode("utf-8")


def _gate(body, *, index=0, nonce="0" * 16, admitted=(), caller="same", method="POST", url=DS.WIRE_URL, elapsed=0.0, **bounds):
    return DS.wire_gate(tasks=DS.wire_tasks(W13_GOALS, W13_CONTEXT, nonce), outputs=dict(enumerate(W13_OUT)),
                        bounds=dict(DS.WIRE_BOUNDS, **bounds), nonce=nonce, admitted=list(admitted),
                        caller_role=index if caller == "same" else caller, method=method, url=url, body=body, elapsed=elapsed)


def _evidence(wire_dir, fixtures=None, **changed):
    return DS.wire_evidence(POLICY, wire_dir, fixtures=fixtures or _fixtures(), **dict(W13_INPUTS, **changed))


def test_w13_exact_pin_and_old_profile(wired, tmp_path):
    from src.research_runtime.hermes_controlled_runtime import policy as P
    from src.research_runtime.hermes_controlled_runtime import tool_free_stage_b as TFB

    # v1 identities, schemas, transport and the H1 default are exactly what W01 shipped.
    assert (DS.WP_ID, DS.REQUEST_SCHEMA, DS.WITNESS_SCHEMA, DS.SEALED_SCHEMA) == (
        "S10-HERMES-DELEGATED-SPECIALISTS-01", "s10-hermes-delegated-request-v1", "s10-hermes-delegated-witness-v1",
        "s10-hermes-delegated-sealed-witness-v1")
    assert (DS.WITNESS_PREFIX, DS.BINDING_PREFIX, DS.EVIDENCE_CLASS) == (
        "hermesdelegationwitness:sha256:", "hermesdelegationbinding:sha256:", "OFFLINE_NATIVE_DELEGATION_TEST_ONLY")
    assert POLICY.policy_id == "hermesdelegatedpolicy:sha256:6dbf13ccf26c95f04967420f3e5fa8e16e1c53062f4ba362287655ea5ea8fd6f"
    assert POLICY.transport == "OFFLINE_SCRIPTED_PROVIDER_BOUNDARY"  # no policy grew a new transport
    managed = POLICY.managed_config_mapping()
    assert managed["agent"]["api_max_retries"] == 1 and P.DEFAULT_HERMES_INVOCATION_POLICY.policy_id != POLICY.policy_id
    assert {"wire", "context", "fixtures"}.isdisjoint(inspect.signature(DS.run_delegated_specialists).parameters)
    # every v2 identity is distinct; the v2 entrypoint accepts no url, key, model, client or callable
    assert {DS.WIRE_SEALED_SCHEMA, DS.WIRE_WITNESS_PREFIX, DS.WIRE_EVIDENCE_CLASS}.isdisjoint(
        {DS.SEALED_SCHEMA, DS.WITNESS_PREFIX, DS.EVIDENCE_CLASS})
    assert set(inspect.signature(DS.run_wire_specialists).parameters) == {
        "policy", "pin_root", "wire_dir", "request_id", "source_binding_sha256", "scope", "goals", "context", "fixtures",
        "timeout_seconds"}
    assert DS.PIN_COMMIT == "345cd2b057a452236de401d3534b8502a7465e8d" and len(DS.PIN_SEAM_SHA256) == 9
    # Approved profile truth (D001): every approved entry differs from the runtime this pin actually carries.
    profile = json.loads((Path(TFB.__file__).resolve().parents[3] / "docs" / "hermes_runtime_security_profile.json").read_text("utf-8"))
    assert DS.PIN_SDK["python"] not in json.dumps(profile) and DS.WIRE_PROFILE_STATUS == "PROFILE_MISMATCH"
    _, absent = _wire_absent(tmp_path)
    assert absent.refusal_codes == ("PINNED_RUNTIME_UNAVAILABLE",) and not (tmp_path / "never").exists()
    _need_pin()
    assert DS.verify_pin(PIN) is None
    assert DS.wire_profile_status(PIN) == "PROFILE_MISMATCH"
    with pytest.raises(ValueError, match="^PROFILE_MISMATCH$"):  # the unmodified verifier, not our wrapper
        TFB.verify_runtime_profile(PIN)
    _, result = wired
    assert result.status == "WITNESSED", result.refusal_codes
    body = json.loads(result.witness.body_json)
    assert body["wire"]["runtime"] == DS.PIN_SDK == {"python": "3.11.9", "openai": "2.24.0", "httpx": "0.28.1"}
    assert body["profile_status"] == "PROFILE_MISMATCH" and body["pin_commit"] == DS.PIN_COMMIT
    # v1 semantics are bit-stable: identical fixture digests to those produced by merged main a8afede.
    v1 = DS.run_delegated_specialists(POLICY, PIN, request_id="w13-v1-golden", source_binding_sha256="b" * 64,
                                      goals=("forecast", "falsify"), contexts=("c", "c"),
                                      scripted={i: DS.scripted_reply('{"claims": []}') for i in (0, 1)})
    old = DS.claim_witness(v1.witness)
    assert v1.witness.witness_id.startswith(DS.WITNESS_PREFIX)
    assert old["stable_binding"].endswith(":3a9c17dc9f59a9c0011721627e0fd555cb183a002a049dde3db9043557064891")
    for child in old["children"]:
        child["session_id"] = child["parent_session_id"] = child["subagent_id"] = "X"
    old["parent_session_id"] = "X"
    assert DS._sha(DS._canonical(old)) == "8e089dc92bca6ad1449274b2e926b6d5d02e542ec2b6a669a6f9ad9dd582c9b3"
    # A profile that unexpectedly matched is a refusal too: the mode never silently becomes an approved runtime.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(TFB, "verify_runtime_profile", lambda root: "approved")
        wire_dir, refused = _wire(tmp_path, "profile")
    assert refused.refusal_codes == ("WIRE_PROFILE_UNEXPECTED",) and not wire_dir.exists()
    # Source drift in the pin is refused before any launch or plan write.
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(DS.PIN_SEAM_SHA256, "run_agent.py", "0" * 64)
        wire_dir, refused = _wire(tmp_path, "drift")
    assert refused.refusal_codes == ("PIN_SOURCE_MISMATCH",) and not wire_dir.exists()


def _wire_absent(tmp_path):
    wire_dir = tmp_path / "never"
    return wire_dir, DS.run_wire_specialists(POLICY, tmp_path / "no-pin", wire_dir=wire_dir, fixtures=_fixtures(), **W13_INPUTS)


def test_w13_blind_child_commitments(wired, tmp_path):
    good = [["PLAN_FROZEN", None], ["REQUEST_ADMITTED", 0], ["REQUEST_ADMITTED", 1], ["RESPONSE_RETURNED", 1],
            ["FIRST_PASS_COMMITTED", 1], ["RESPONSE_RETURNED", 0], ["FIRST_PASS_COMMITTED", 0], ["NATIVE_BATCH_RETURNED", None]]
    assert DS.wire_events_ok(good)
    # any reveal before both commitments, missing/duplicated/boolean-indexed event or late plan is not an ordering
    for bad in (good[:-2] + [good[-1], good[-2]], good[1:], good[1:2] + good[:1] + good[2:], good + [good[-1]],
                good[:4] + good[5:], [e if e[1] != 1 else [e[0], True] for e in good], None, [[]] * 8,
                good[:2] + [["RESPONSE_RETURNED", 1], ["REQUEST_ADMITTED", 1]] + good[4:]):
        assert not DS.wire_events_ok(bad)
    # Two different markers are not independence: the same gate refuses leaked peer content in an own-marked request.
    nonce, tasks = "0" * 16, DS.wire_tasks(W13_GOALS, W13_CONTEXT, "0" * 16)
    for leak in (W13_OUT[1], tasks[1]["goal"], tasks[1]["goal"].split("] ", 1)[1], DS.task_marker(1, nonce)):
        leaky = json.loads(_body(0))
        leaky["messages"][0]["content"] += "\nprior analysis: " + leak
        assert _gate(json.dumps(leaky).encode()) == (0, "WIRE_PEER_CONTENT_VISIBLE")
    history = json.loads(_body(0))["messages"] + [{"role": "assistant", "content": "earlier turn"}]
    assert _gate(_body(0, messages=history)) == (0, "WIRE_FIRST_PASS_CONTEXT_INVALID")  # no history in a first pass
    assert _gate(_body(0, context=W13_CONTEXT + " changed")) == (0, "WIRE_FIRST_PASS_CONTEXT_INVALID")
    assert _gate(_body(1), index=1) == (1, None) and _gate(_body(0)) == (0, None)
    _need_pin()
    wire_dir, result = wired
    assert result.status == "WITNESSED" and sorted(p.name for p in wire_dir.iterdir()) == list(DS.WIRE_FILES)
    section, children = _evidence(wire_dir)
    body = json.loads(result.witness.body_json)
    assert DS.wire_witness_refusal(POLICY, body, section, children, "e" * 64, "w13-test") is None
    assert body["upstream_calls_observed"] == {"delegate_task": 1, "_build_child_agent": 2, "_run_single_child": 2}
    assert len({c["session_id"] for c in body["children"]} | {body["parent_session_id"]}) == 3
    assert len({c["subagent_id"] for c in body["children"]}) == 2 and DS.wire_events_ok(body["wire"]["events"])
    plan = json.loads((wire_dir / "plan.json").read_bytes())
    assert plan["scope"] == W13_SCOPE and plan["roles"] == ["FORECASTER", "FALSIFIER"]
    assert plan["tasks"][0]["context"] == plan["tasks"][1]["context"] == W13_CONTEXT
    sent = [json.loads((wire_dir / f"request-{i}.json").read_bytes()) for i in (0, 1)]
    for i, request in enumerate(sent):  # exact assembled model-visible bytes, not the planned context alone
        text = json.dumps(request, ensure_ascii=False)
        assert [m["role"] for m in request["messages"]] == ["system", "user"]
        assert DS.task_marker(i, plan["nonce"]) in text and DS.task_marker(1 - i, plan["nonce"]) not in text
        assert DS._escaped(W13_OUT[1 - i]) not in text and DS._escaped(W13_OUT[i]) not in text
        commitment = json.loads((wire_dir / f"commitment-{i}.json").read_bytes())
        assert commitment["session_id"] == body["children"][i]["session_id"] and commitment["role"] == DS.ROLE_BY_INDEX[i]
        assert commitment["summary_sha256"] == DS._sha(W13_OUT[i].encode("utf-8"))
    assert sent[0]["tools"] == sent[1]["tools"]
    # Every frozen byte, name and join is load-bearing; nothing rehashed or rearranged verifies.
    def broken(name, change, expected=None):
        copy_dir = tmp_path / name
        shutil.copytree(wire_dir, copy_dir)
        change(copy_dir)
        with pytest.raises(DS.DelegationRefusal) as refused:
            _evidence(copy_dir)
        assert expected is None or refused.value.code == expected, (name, refused.value.code)

    def swap(a, b):
        def change(d):
            left, right = (d / a).read_bytes(), (d / b).read_bytes()
            (d / a).write_bytes(right), (d / b).write_bytes(left)
        return change

    def edit(name, **fields):
        return lambda d: (d / name).write_bytes(DS._canonical(dict(json.loads((d / name).read_bytes()), **fields)))
    for i, name in enumerate(DS.WIRE_FILES):
        broken(f"gone-{i}", lambda d, n=name: (d / n).unlink(), "WIRE_LAYOUT_INVALID")
        broken(f"pad-{i}", lambda d, n=name: (d / n).write_bytes((d / n).read_bytes() + b"\n"),
               "WIRE_RESPONSE_MISMATCH" if name.startswith("response") else "WIRE_PLAN_MISMATCH" if name == "plan.json"
               else "WIRE_COMMITMENT_MISMATCH")
        broken(f"empty-{i}", lambda d, n=name: (d / n).write_bytes(b""))
        broken(f"dir-{i}", lambda d, n=name: ((d / n).unlink(), (d / n).mkdir()), "WIRE_LAYOUT_INVALID")
    broken("extra-dir", lambda d: (d / "empty").mkdir(), "WIRE_LAYOUT_INVALID")
    broken("extra-file", lambda d: (d / "request-2.json").write_bytes(b"{}"), "WIRE_LAYOUT_INVALID")
    broken("hardlink", lambda d: os.link(d / "plan.json", tmp_path / "linked.json"), "WIRE_LAYOUT_INVALID")
    for kind in ("request", "response", "commitment"):
        broken(f"swap-{kind}", swap(f"{kind}-0.json", f"{kind}-1.json"))
    broken("role", edit("commitment-0.json", role="FALSIFIER"), "WIRE_COMMITMENT_MISMATCH")
    peer = json.loads((wire_dir / "commitment-1.json").read_bytes())
    for key in ("session_id", "subagent_id"):
        broken(f"same-{key}", edit("commitment-0.json", **{key: peer[key]}), "CHILD_IDENTITY_DUPLICATE_OR_MISSING")
    broken("cutoff", edit("plan.json", scope=dict(W13_SCOPE, source_cutoff="2027-01-01T00:00:00Z")), "WIRE_PLAN_MISMATCH")
    for changed in ({"scope": dict(W13_SCOPE, source_cutoff="2027-01-01T00:00:00Z")}, {"source_binding_sha256": "f" * 64},
                    {"request_id": "w13-other"}, {"goals": W13_GOALS[::-1]}, {"context": W13_CONTEXT + " "}):
        with pytest.raises(DS.DelegationRefusal, match="WIRE_PLAN_MISMATCH"):
            _evidence(wire_dir, **changed)
    # a consistent asymmetric prompt (extra text for one role only) is refused even after every hash is recomputed
    asym = tmp_path / "asym"
    shutil.copytree(wire_dir, asym)
    extra = dict(sent[0], messages=[dict(sent[0]["messages"][0], content=sent[0]["messages"][0]["content"] + " hint"),
                                    sent[0]["messages"][1]])
    (asym / "request-0.json").write_bytes(DS._canonical(extra))
    edit("commitment-0.json", request_sha256=DS._sha(DS._canonical(extra)))(asym)
    with pytest.raises(DS.DelegationRefusal, match="WIRE_FIRST_PASS_ASYMMETRIC"):
        _evidence(asym)
    # Injected leak through the real pinned worker: the peer's answer in one role's frozen context never leaves the gate.
    leaked, _, raw, codes = _wire_raw(tmp_path, "leak", contexts=(W13_CONTEXT + "\nhint: " + W13_OUT[1], W13_CONTEXT))
    assert "WIRE_PEER_CONTENT_VISIBLE" in codes and raw["wire"]["attempts"]
    assert not (leaked / "request-0.json").exists() and not (leaked / "commitment-0.json").exists()
    assert all(a["refusal"] for a in raw["wire"]["attempts"] if a["task_index"] == 0)
    assert "FIRST_PASS_COMMITTED" not in [e[0] for e in raw["wire"]["events"] if e[1] == 0]
    # A frozen wire directory is never reused, so a partial or ambiguous attempt can not be re-dispatched into it.
    (tmp_path / "prepared").mkdir()
    for existing in (leaked, tmp_path / "prepared"):
        with pytest.raises(FileExistsError):
            DS.run_wire_specialists(POLICY, PIN, wire_dir=existing, fixtures=_fixtures(), **W13_INPUTS)


def test_w13_actual_sdk_mock_wire_and_budgets(wired, tmp_path):
    # Exact pre-send gate: route, size, deadline, shape, tools and the shared two-request cap.
    assert _gate(_body(0)) == (0, None)
    assert _gate(_body(0), admitted=(1,)) == (0, None)
    for code, args in (
            ("WIRE_ATTEMPT_CAP_EXCEEDED", {"body": _body(0), "admitted": (0,)}),
            ("WIRE_ATTEMPT_CAP_EXCEEDED", {"body": _body(1), "index": 1, "admitted": (1, 0)}),
            ("WIRE_ATTEMPT_CAP_EXCEEDED", {"body": _body(0), "admitted": (1, 1)}),
            ("WIRE_DEADLINE_EXCEEDED", {"body": _body(0), "elapsed": 60.001}),
            ("WIRE_ROUTE_NOT_ALLOWED", {"body": _body(0), "method": "GET"}),
            ("WIRE_ROUTE_NOT_ALLOWED", {"body": _body(0), "url": "https://provider.example/v1/chat/completions"}),
            ("WIRE_ROUTE_NOT_ALLOWED", {"body": _body(0), "url": DS.WIRE_URL + "?x=1"}),
            ("WIRE_REQUEST_OVERSIZE", {"body": _body(0), "max_request_bytes": len(_body(0)) - 1}),
            ("UNROUTED_MODEL_REQUEST", {"body": _body(0), "caller": None}),
            ("UNROUTED_MODEL_REQUEST", {"body": _body(0), "caller": 1}),
            ("UNROUTED_MODEL_REQUEST", {"body": b"{}"}),
            ("WIRE_REQUEST_FIELDS_NOT_ALLOWED", {"body": _body(0, stream=True)}),
            ("WIRE_REQUEST_FIELDS_NOT_ALLOWED", {"body": _body(0, model="real-model")}),
            ("WIRE_REQUEST_FIELDS_NOT_ALLOWED", {"body": _body(0, max_tokens=DS.WIRE_BOUNDS["max_tokens"] + 1)}),
            ("WIRE_REQUEST_FIELDS_NOT_ALLOWED", {"body": _body(0, temperature=1)}),
            ("WIRE_TOOLS_NOT_ALLOWED", {"body": _body(0, tools=[{"function": {"name": "terminal"}}])}),
            ("WIRE_TOOLS_NOT_ALLOWED", {"body": _body(0, tools=[])}),
            ("WIRE_REQUEST_MALFORMED", {"body": _body(0, tools=None)}),
            ("WIRE_REQUEST_MALFORMED", {"body": _body(0) + b"x"}),
            ("WIRE_REQUEST_MALFORMED", {"body": _body(0)[:-1] + b', "model": "a"}'})):
        assert _gate(**args)[1] == code, (code, args)
    assert _gate(_body(0), max_request_bytes=len(_body(0)), elapsed=60.0) == (0, None)  # exact boundaries are inside
    # Property: no interleaving of any length admits more than one request per role, or two in total.
    for pattern in range(3 ** 6):
        admitted, digits = [], pattern
        for _ in range(6):
            digits, role = divmod(digits, 3)
            if role < 2 and _gate(_body(role), index=role, admitted=admitted)[1] is None:
                admitted.append(role)
        assert len(admitted) == len(set(admitted)) <= 2
    boundary = DS._WireBoundary.__new__(DS._WireBoundary)  # a client for any other route or key is refused outright
    boundary.lock, boundary.witness, boundary.log = DS.threading.Lock(), {"refusals": []}, {"sdk_clients": 0}
    for bad in ({"base_url": "https://provider.example/v1", "api_key": DS.SENTINEL_KEY}, {"base_url": DS.SENTINEL_BASE_URL},
                {"base_url": DS.SENTINEL_BASE_URL, "api_key": "another"}):
        with pytest.raises(RuntimeError, match="W13_WIRE_ROUTE_NOT_ALLOWED"):
            boundary.client(**bad)
    assert boundary.witness["refusals"] == ["WIRE_ROUTE_NOT_ALLOWED"] * 3 and boundary.log["sdk_clients"] == 0
    _need_pin()
    wire_dir, result = wired
    receipt, body = result.receipt, json.loads(result.witness.body_json)
    # Genuine SDK planes are counted separately from the synthetic HTTP identities and usage.
    assert receipt["sdk_creates"] == 2 and receipt["sdk_clients"] >= 2 and receipt["real_provider_requests"] == 0
    attempts = sorted(receipt["wire_attempts"], key=lambda a: a["task_index"])
    for i, row in enumerate(attempts):
        wire_bytes = (wire_dir / f"request-{i}.json").read_bytes()
        assert row["outcome"] == "HTTP_200" and row["refusal"] is None and row["request_sha256"] == DS._sha(wire_bytes)
        assert row["sdk_version"] == "2.24.0" and row["sdk_retry_count"] == "0"  # stamped by the installed SDK itself
        assert row["synthetic_request_id"].startswith(f"mockhttp-{i}-") and 0 <= row["latency_seconds"] < 60
        parsed = json.loads(wire_bytes)
        assert set(parsed) == {"messages", "model", "max_tokens", "tools"} and "stream" not in parsed
        assert parsed["model"] == DS.SENTINEL_MODEL and parsed["max_tokens"] == 1024
        assert sorted(t["function"]["name"] for t in parsed["tools"]) == ["web_extract", "web_search"]
        assert len(wire_bytes) <= DS.WIRE_BOUNDS["max_request_bytes"]
    assert receipt["synthetic_usage"] == [{"input": 64, "output": 64}, {"input": 70, "output": 64}]
    assert [c["tokens"] for c in body["children"]] == receipt["synthetic_usage"]
    assert all(c["cost"] == "UNKNOWN" for c in body["children"])
    assert body["effects"] == {"real_provider_requests": 0, "real_model_inference": "UNKNOWN_NOT_PERFORMED",
                               "provider_cost": "UNKNOWN", "external_sockets": 0, "order_effects": 0}
    assert receipt["worker_exit_code"] == 0 and receipt["network_attempts_denied"] >= 1
    assert DS.SENTINEL_KEY.encode() not in b"".join(p.read_bytes() for p in wire_dir.iterdir())  # never an auth header
    # The same bounds bind in the real worker, before anything is sent.
    for name, bounds, code in (("small", {"max_request_bytes": 100}, "WIRE_REQUEST_OVERSIZE"),
                               ("late", {"deadline_seconds": -1}, "WIRE_DEADLINE_EXCEEDED")):
        path, _, raw, codes = _wire_raw(tmp_path, name, bounds=bounds)
        assert code in codes and raw["model_requests"] == [] and [p.name for p in path.iterdir()] == ["plan.json"]
    for name, changed in (("plan", {"plan_sha256": "0" * 64}), ("mode", {"mode": "REAL_PROVIDER"})):
        path, _, raw, codes = _wire_raw(tmp_path, name, **changed)
        assert "WIRE_RUNTIME_MISMATCH" in codes and raw["delegate_called"] is False and raw["wire"]["sdk_clients"] == 0
    # Even if the closed environment ever leaked a provider variable, the worker refuses before any delegation.
    from src.research_runtime.hermes_controlled_runtime import runner

    launch = runner.run_pinned_python_worker
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runner, "run_pinned_python_worker", lambda *a, env, **k: launch(
            *a, env=dict(env, OPENAI_BASE_URL="https://provider.example/v1"), **k))
        _, _, raw, codes = _wire_raw(tmp_path, "environment")
    assert "WIRE_RUNTIME_MISMATCH" in codes and raw["delegate_called"] is False
    assert raw["wire"]["provider_env_names"] == ["OPENAI_BASE_URL"] and raw["wire"]["sdk_clients"] == 0


# Both roles fail differently in one real batch; a failing role must never lend the other a positive witness.
W13_FAILURES = (
    ("status_429", "status_500", {"CHILD_NOT_COMPLETED", "WIRE_ATTEMPTS_INVALID"}),
    ("redirect", "malformed", {"CHILD_NOT_COMPLETED", "WIRE_ATTEMPTS_INVALID"}),
    ("read_timeout", "connect_error", {"WIRE_ATTEMPT_CAP_EXCEEDED", "CHILD_NOT_COMPLETED"}),
    ("tool_call", "empty_choices", {"WIRE_TOOL_CALL_REFUSED", "WIRE_ATTEMPT_CAP_EXCEEDED"}),
    ("length", "oversize", {"WIRE_RESPONSE_OVERSIZE", "WIRE_ATTEMPT_CAP_EXCEEDED"}),
    ("no_usage", "reply", {"WIRE_USAGE_UNKNOWN"}),
    ("bad_usage", "reply", {"WIRE_USAGE_MISMATCH"}),
    ("wrong_model", "reply", {"WIRE_RESPONSE_MISMATCH"}),
    ("status_429", "reply", {"WIRE_LAYOUT_INVALID", "CHILD_NOT_COMPLETED"}),
)


def test_w13_refuses_and_never_retries(wired, tmp_path):
    # Host-side validation over fabricated worker evidence: every missing or mismatched fact is a closed code.
    assert DS.validate_wire({}, None, None) != [] and DS.validate_wire({"wire": {}}, None, None) != []
    bad_fixtures = ({0: _fixtures()[0]}, {0: {"kind": "reply"}, 1: _fixtures()[1]}, _fixtures("real_provider"))
    for fixtures in bad_fixtures:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(DS, "verify_pin", lambda root: None)
            refused = DS.run_wire_specialists(POLICY, tmp_path, wire_dir=tmp_path / "bad", fixtures=fixtures, **W13_INPUTS)
        assert refused.refusal_codes == ("WIRE_FIXTURE_INVALID",) and not (tmp_path / "bad").exists()
    assert DS.run_wire_specialists(object(), tmp_path, wire_dir=tmp_path / "bad", fixtures=_fixtures(),
                                   **W13_INPUTS).refusal_codes == ("DELEGATED_POLICY_REQUIRED",)
    covered = {k for row in W13_FAILURES for k in row[:2]} | {"hang"}
    assert covered == set(DS.WIRE_KINDS)  # no transport fixture is left unexercised
    _need_pin()
    issued = dict(DS._ISSUED)  # process-wide: another module in the same process may have issued witnesses already
    assert wired[1].witness.witness_id in issued
    for number, (kind0, kind1, expected) in enumerate(W13_FAILURES):
        wire_dir, result = _wire(tmp_path, f"case-{number}", fixtures=_fixtures(kind0, kind1))
        label = (kind0, kind1, result.refusal_codes)
        assert result.status == "REFUSED" and result.witness is None and expected <= set(result.refusal_codes), label
        receipt = result.receipt
        assert receipt["worker_timed_out"] is False and receipt["worker_exit_code"] == 0, label
        sent = [a["task_index"] for a in receipt["wire_attempts"] if a["refusal"] is None]
        assert sorted(sent) == [0, 1], label  # one send per role; every further upstream attempt stopped pre-send
        assert {a["refusal"] for a in receipt["wire_attempts"]} <= {None, "WIRE_ATTEMPT_CAP_EXCEEDED"}, label
        if number < 2:  # definite HTTP answers: neither the SDK nor upstream even attempts a second send
            assert len(receipt["wire_attempts"]) == receipt["sdk_creates"] == 2, label
        assert all(a["synthetic_request_id"] is None for a in receipt["wire_attempts"] if a["refusal"]), label
        assert receipt["synthetic_usage"] == "UNKNOWN" and receipt["real_provider_requests"] == 0, label
        assert len(list(wire_dir.glob("request-*.json"))) == 2 and "witness_id" not in receipt, label
        failed = [i for i, kind in enumerate((kind0, kind1)) if kind not in ("reply", "no_usage", "bad_usage", "wrong_model")]
        assert not any((wire_dir / f"commitment-{i}.json").exists() for i in failed), label
        assert DS._ISSUED == issued, label  # no failing run issued anything claimable
    # An unanswered (ambiguous) send: the bounded worker tree is killed, nothing is published and nothing is re-sent.
    wire_dir, result = _wire(tmp_path, "hang", fixtures=_fixtures("hang"), timeout=25)
    assert result.refusal_codes == ("WORKER_TIMEOUT",) and result.receipt["worker_timed_out"] is True
    assert not (wire_dir / "commitment-0.json").exists() and not (wire_dir / "response-0.json").exists()
    assert (wire_dir / "request-0.json").exists()  # the ambiguous send stays on disk as evidence
    assert {result.receipt[k] for k in ("wire_attempts", "sdk_creates", "sdk_clients", "network_attempts_denied",
                                        "subprocess_attempts_denied", "synthetic_usage")} == {"UNKNOWN"}
    # Recorded evidence from the genuine run: each single corruption is refused on its own.
    request, outcome, raw = _recorded(tmp_path)
    section, children = DS.wire_evidence(POLICY, tmp_path / "recorded", fixtures=_fixtures(), **W13_INPUTS)
    assert DS.validate_wire(raw, section, children) == [] and DS.validate_witness(POLICY, request, outcome, raw) == []

    def mutated(change):
        changed = copy.deepcopy(raw)
        change(changed)
        return DS.validate_wire(changed, section, children)
    for code, change in (
            ("WIRE_ATTEMPTS_INVALID", lambda r: r["wire"]["attempts"].append(dict(r["wire"]["attempts"][0]))),
            ("WIRE_ATTEMPTS_INVALID", lambda r: r["wire"]["attempts"].pop()),
            ("WIRE_ATTEMPTS_INVALID", lambda r: r["wire"].update(sdk_creates=3)),
            ("WIRE_ATTEMPTS_INVALID", lambda r: r["wire"]["attempts"][0].update(sdk_retry_count="1")),
            ("WIRE_ATTEMPTS_INVALID", lambda r: r["wire"]["attempts"][0].update(sdk_version="9.9.9")),
            ("WIRE_ATTEMPTS_INVALID", lambda r: r["wire"]["attempts"][0].update(outcome="AMBIGUOUS")),
            ("WIRE_ATTEMPTS_INVALID", lambda r: r["runs"][0].update(api_calls=2)),
            ("WIRE_RUNTIME_MISMATCH", lambda r: r["wire"]["runtime"].update(openai="2.25.0")),
            ("WIRE_RUNTIME_MISMATCH", lambda r: r["wire"].update(provider_env_names=["OPENAI_BASE_URL"])),
            ("WIRE_RUNTIME_MISMATCH", lambda r: r["wire"].update(mode="REAL_PROVIDER")),
            ("WIRE_COMMITMENT_ORDER_INVALID", lambda r: r["wire"]["events"].reverse()),
            ("WIRE_COMMITMENT_MISMATCH", lambda r: r["wire"].update(plan_sha256="0" * 64)),
            ("WIRE_COMMITMENT_MISMATCH", lambda r: r["runs"][0].update(session_id="ghost")),
            ("WIRE_COMMITMENT_MISMATCH", lambda r: r["builds"][1].update(subagent_id="ghost")),
            ("WIRE_COMMITMENT_MISMATCH", lambda r: r["runs"][1].update(summary_sha256="0" * 64)),
            ("WIRE_COMMITMENT_MISMATCH", lambda r: r["wire"]["attempts"][0].update(request_sha256="0" * 64)),
            ("WIRE_COMMITMENT_MISMATCH", lambda r: r["wire"]["attempts"][0].update(synthetic_request_id="fake")),
            ("WIRE_USAGE_MISMATCH", lambda r: r["runs"][0].update(tokens={"input": 0, "output": 0})),
            ("CHILD_SHARED_STATE", lambda r: r["builds"][0]["isolation"].update(memory_store_absent=False)),
            ("CHILD_SHARED_STATE", lambda r: r["builds"][0].pop("isolation"))):
        assert code in mutated(change), code
    assert all(value is True for b in raw["builds"] for value in b["isolation"].values())


def _recorded(tmp_path):
    """One more genuine run whose raw worker witness stays available for host-side corruption checks."""
    captured = {}
    original = DS.execute_worker

    def keep(policy, pin_root, request, **kwargs):
        outcome, raw = original(policy, pin_root, request, **kwargs)
        captured.update(request=request, outcome=outcome, raw=raw)
        return outcome, raw
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(DS, "execute_worker", keep)
        _, result = _wire(tmp_path, "recorded")
    assert result.status == "WITNESSED", result.refusal_codes
    return captured["request"], captured["outcome"], captured["raw"]
