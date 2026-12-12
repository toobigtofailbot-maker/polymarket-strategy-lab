# Hermes delegated specialists contract (S10-HERMES-DELEGATED-SPECIALISTS-01)

Status: offline engineering capability. Acceptance: `OFFLINE_IMPLEMENTATION_COMPLETE_REAL_PROVIDER_ACCEPTANCE_PENDING`.
Evidence class: `OFFLINE_NATIVE_DELEGATION_TEST_ONLY`. Real provider invocations: zero.

## 1. What this path does

One dormant, opt-in chain:

1. A restricted native Hermes parent runs inside the exact pinned Hermes v0.21.3 checkout. Pin facts: tag
   `v2026.9.14`, commit `345cd2b057a452236de401d3534b8502a7465e8d`. Toolsets: `web` and `delegation`.
2. The host makes one synchronous call to the genuine upstream
   `tools.delegate_tool.delegate_task(tasks=[A3, A4], parent_agent=parent, background=False)`.
3. Two real upstream leaf children run. Task index 0 is the FORECASTER (A3) and index 1 the FALSIFIER (A4).
4. A host-owned witness records child construction and the terminal result.
5. The native SRC-01 cold verifier (`tools.alpha.run_source_grounding.verify`) and per-question
   `research_cooperation.assess_question` check the children's citations.
6. One advisory `ResearchEpisode` is built and appended:
   `alpha_factory.build_research_episode` → `alpha_factory_registry.append_alpha_factory_records` →
   cold `load_and_verify_alpha_factory_registry`.

| Piece | Path |
|---|---|
| Delegated profile | `src/research_runtime/hermes_controlled_runtime/policy.py` (`DelegatedSpecialistsPolicy`) |
| Bounded worker launch | `src/research_runtime/hermes_controlled_runtime/runner.py` (`run_pinned_python_worker`) |
| Witness producer and validator | `src/research_runtime/hermes_controlled_runtime/delegated_specialists.py` |
| Operator | `tools/alpha/run_hermes_delegated_specialists.py` (`run` / `verify`) |

## 2. Two disjoint profiles

- `HermesInvocationPolicy` (H1) is unchanged.
  - It stays web-only with `delegation=False`.
  - Policy id: `hermesinvocationpolicy:sha256:18b8f788…5e81`.
  - Managed config SHA-256: `7937426d…133cf`.
  - The test that pins it is R001.
- `DelegatedSpecialistsPolicy` is a separate frozen dataclass and is never a default.
  - It has its own id prefix, `hermesdelegatedpolicy:sha256:`.
  - Its constructor raises `PolicyBroadeningError` on any change to these fields:
    - toolsets, tools or roles;
    - transport or background;
    - concurrency (2), spawn depth (1), orchestrator (off), MCP inheritance (off);
    - auto-approve (off), independent completions (off), automatic retry (off).
  - It also raises on any cap outside its narrowing-only bounds.
  - Its managed config is the H1 managed posture plus pinned `delegation.*` keys. The H1 posture means no fallback provider, no plugins, hooks, memory or lazy installs, and update checks off.

## 3. Witness seam

Both seam facts below were verified at the exact pin:

- Upstream `_build_children` reaches `tools.delegate_tool._build_child_agent`, and `_Batch.run_child` reaches `_run_single_child`.
- Both are call-time module-attribute lookups.

For one run only, the worker replaces those two attributes with observers that call the original pinned
functions, then restores them in `finally`. The witness records `restored`.

- **Construction observer.** This runs before any inference. It records:
  - the real post-init child: `session_id`, `_parent_session_id`, `_subagent_id`, `_delegate_depth` and `_delegate_role`;
  - the effective model-facing `valid_tool_names` and tool schemas;
  - the goal digest.

  It raises if any of these is wrong: the task index or goal, the child tools (must be exactly `web_extract`, `web_search`), leaf depth 1, or the parent lineage. Upstream `_build_children` then aborts, so no child runs.
- **Completion observer.** This records the native result entry: status, exit reason, truncation, API calls, tokens, the cost status and the summary digest.
  - Cost is `UNKNOWN` unless upstream reports a known cost status.
  - Runs that land after the batch returns are counted as late and refused.
- **Provider boundary.** The only transport is the offline scripted client installed at `agent.process_bootstrap.OpenAI`, the upstream single client chokepoint. Each request is routed by a host nonce marker in the task goal. Unrouted requests are refused, and so is any parent model call.
- **Isolation.** The worker starts the pinned venv with `-I -B` and a closed environment allowlist. Its home, managed directory and working directory are ephemeral, outside the repository, and removed afterwards.
  - An audit hook denies every subprocess and every socket entry point.
  - The only expected network attempts are the denied `127.0.0.1:9` sentinel probes.
  - The pinned checkout must be clean: `.git/HEAD` equals the commit, and nine LF-normalized seam files match frozen SHA-256 values. A `<pin>/.env` refuses the run.

Model text, stdout, background handles and hook callbacks are never provenance. Roles come only from the task index, and response and origin ids only from the witnessed `_subagent_id`.

## 4. Validation (closed codes; any code = no witness, no grounding, no Alpha append)

| Area | Refusal codes |
|---|---|
| Pin | `PINNED_RUNTIME_UNAVAILABLE`, `PIN_COMMIT_MISMATCH`, `PIN_SOURCE_MISMATCH`, `PIN_ENV_FILE_PRESENT` |
| Worker | `WORKER_TIMEOUT`, `WORKER_LAUNCH_FAILED`, `WITNESS_MISSING`, `WORKER_EXIT_NONZERO` |
| Request binding | `WITNESS_REQUEST_MISMATCH` |
| Config | `CONFIG_KNOB_MISMATCH` |
| Tools | `PARENT_TOOLS_NOT_ALLOWED`, `CHILD_TOOLS_NOT_ALLOWED`, `MODEL_FACING_TOOLS_NOT_ALLOWED`, `PRE_INFERENCE_REFUSAL` |
| Lineage | `CHILD_CONSTRUCTION_INVALID`, `CHILD_IDENTITY_DUPLICATE_OR_MISSING`, `CHILD_ROLE_INDEX_INVALID`, `CHILD_RUN_UNOBSERVED_CONSTRUCTION`, `TASK_IDENTITY_INVALID` |
| Completion | `CHILD_CALLS_INCOMPLETE`, `CHILD_NOT_COMPLETED`, `DELEGATE_TASK_ERROR`, `DELEGATE_RESULT_NOT_COMPLETED`, `LATE_CHILD_PUBLICATION` |
| Budget | `CHILD_USAGE_UNKNOWN`, `CHILD_BUDGET_EXCEEDED`, `CHILD_MODEL_CALLS_UNACCOUNTED`, `CHILD_OUTPUT_INVALID`, `CHILD_COST_UNKNOWN` (when the policy requires cost certainty) |
| Boundary | `OFFLINE_BOUNDARY_VIOLATION`, `OBSERVER_NOT_RESTORED`, `DEFENSE_PROBE_NEVER_ACCEPTED` |

`DEFENSE_PROBE_NEVER_ACCEPTED` covers the test-only probe that skips the parent gate. It exists only to show that the construction observer stops a composite child before inference.

There is one parent, one batch, two children and no retry. Valid witnesses are sealed in memory as `DelegationWitness`, content-addressed with `hermesdelegationwitness:sha256:`. `claim_witness` claims a witness once:

- a forged or self-assigned witness returns `WITNESS_NOT_HOST_ISSUED`;
- an edited one returns `WITNESS_TAMPERED`;
- a replayed one returns `WITNESS_ALREADY_CONSUMED`;
- a witness reloaded after a restart is never claimable.

## 5. Grounded cooperation and Alpha consumer

- Each child summary must be strict JSON with exactly the key `{"claims": [...]}`. Role, origin or scope self-claims are refused.
- The operator builds native submissions and calls `assess_question` against the frozen SRC-01 ledger. That checks quotes, allowlist, market binding, cutoff, injection-shaped content and the native rule hash.
- Only `CITATIONS_VERIFIED_REVIEW_REQUIRED` or `DISAGREEMENT_REVIEW_REQUIRED` may append.
- The target registry must extend the grounding's frozen `alpha.sqlite3` entry-hash chain, which rejects an outsider registry or a missing predecessor. The candidate, family and source references must already exist there.
- The episode itself:
  - result state `DATA_INSUFFICIENT`, producer type `OTHER_VALIDATED_ADVISORY`, confidence `very_low`, `human_review_required=True`;
  - all three no-authority flags are true;
  - the evidence regime is `OFFLINE_NATIVE_DELEGATION_TEST_ONLY`;
  - its references are the SRC-01 receipt id, the cooperation digest and a session-independent `hermesdelegationbinding:sha256:` binding.
- The same inputs re-run with new child sessions give `REGISTRY_APPEND_IDEMPOTENT`.
- `verify` cold re-derives grounding, cooperation and episode from the frozen inputs and the recorded witness body. It never re-issues a witness and never appends.
- `HERMES_CONTROLLED_RESEARCH` classification needs a separate real-provider acceptance.

## 6. Non-authority

The tool and tests never touch:

- a provider, model, OAuth, Firecrawl or Polymarket network;
- credentials;
- wallets or accounts;
- Alpha discovery, qualification, strategy, paper or order paths;
- schedulers, hosts or deployment.

The historical `run_hermes_cooperation` 40-case synthetic operator and `research_cooperation` are unchanged.

The pinned-native tests need `POLYMARKET_HERMES_PIN_ROOT`. Hosted CI has no pin, so those tests skip there. See the deferred items.

## 7. SDK_MOCK_ONLY preparation mode (S10-HERMES-SPECIALIST-PROVIDER-PREP-01)

This is an explicit opt-in next to the v1 path: `run_wire_specialists`, and the operator commands `run-sdk-mock` and `verify-sdk-mock`. The v1 commands, schemas, policy and results are unchanged. The mode cannot reach a provider. It prepares the model-client boundary and the pre-reveal evidence for a later, separately granted real acceptance.

### 7.1 Transport

- Children call the genuine installed OpenAI SDK (`openai` 2.24.0, `httpx` 0.28.1, Python 3.11.9 in the pin venv). Its client uses an in-memory mock HTTP transport with `trust_env=False`, no redirects and `max_retries=0`. Route, key and model are fixed nonsecret sentinels. No caller can supply a url, key, model, client or callable.
- One lock-protected gate decides before each mock send. It allows only a POST to the sentinel route, with exactly `messages`, `model`, `max_tokens` and `tools`, one system and one user message, the two web tools, and the own frozen task and context. It allows one send per role and two in total. Other bounds: 256 KiB request, 64 KiB response, 1024 `max_tokens`, 60 seconds, plus the W01 child and worker timeouts.
- Streaming is switched off with upstream's own per-child switch, because its stream path re-sends internally.
- Upstream may still try again after a timeout, a tool call, a truncated or an oversized answer. Each such attempt is refused before the send, is counted (`WIRE_ATTEMPT_CAP_EXCEEDED`) and refuses the whole run. An unanswered send stays `AMBIGUOUS` and is never repeated.
- A tool call in a response is refused (`WIRE_TOOL_CALL_REFUSED`). No archive tool exists in this mode.
- Missing usage is `WIRE_USAGE_UNKNOWN`. Upstream itself would report it as `0/0`. Cost is always `UNKNOWN`.

### 7.2 Pre-reveal commitments

The host writes `<scratch>/wire/plan.json` before the worker starts. It holds the question scope and cutoff, the source binding, both tasks, the bounds and the mock response digests. Both roles receive the same context: scope, contract and the visible text of allowlisted, pre-cutoff, available sources. Only the goal line differs.

For each role the worker writes, exclusively and with fsync:

1. `request-N.json`: the exact serialized model-visible bytes (no headers), before the answer;
2. `response-N.json`: the exact mock response bytes;
3. `commitment-N.json`: role, session, subagent, plan, request, response and summary digests. It is written inside the observed terminal call, before the result entry returns to upstream's batch.

`wire_evidence` recomputes all seven files and the exact layout after the worker, before the claim, inside the consumer, before the final receipt and at every cold verification. With each role's own goal removed, the two requests must be identical. Peer marker, goal or output in a request is `WIRE_PEER_CONTENT_VISIBLE`. The memory store, session database and fallback chain of each child must be absent. The children run in parallel threads; a child that starts late still cannot see the other child's output.

Independence means independent first-pass inputs and committed outputs. It is not a claim about the independence of two model draws, because no model ran.

### 7.3 Consumer and verification

- The v2 witness (`s10-hermes-wire-sealed-witness-v2`, `hermeswirewitness:sha256:`) is host-issued and claimed once. The consumer is the same native path as v1: `assess_question`, `build_research_episode`, `append_alpha_factory_records`, cold reload. The episode stays `DATA_INSUFFICIENT` and advisory, and binds `hermeswirebinding:sha256:` and the source binding. No other consumer (B1-A, B4 or later) is wired to v2.
- A registry that already holds a v2 episode for the same source binding refuses before dispatch (`WIRE_SOURCE_BINDING_ALREADY_RECORDED`). A non-empty scratch is only cold-verified.
- `verify-sdk-mock` recomputes the complete receipt from the frozen inputs, the wire files and the native registry chain. It requires the producing release's code identity. It never dispatches, issues or appends.
- One snapshot check guards every v2 checkpoint. It first checks the stage layout by `lstat` (`inputs` only after the freeze, then `inputs` and `wire`, and a regular `receipt.json` only when sealed). It refuses a linked, reparse-point or junction root or entry, a hard link, a special file, and any missing or unexpected file or directory, even when the bytes are identical. Type and size are checked before anything is opened. Only then are the exact input, wire and receipt bytes compared.
- Checkpoints: after the freeze; after the worker, before the claim (together with the content check of witness and wire bytes); directly before the only append, after the read-only lineage check; before the exclusive seal; and at the start and end of a cold verification. An anomaly that is present at one of the checkpoints before the append leaves the registry unchanged and writes no receipt.
- The registry append comes before the receipt. A later failure is never rolled back, hidden or retried. It is reported as `NATIVE_APPEND_COMMITTED_UNSEALED:<code>` with `committed_native_appends` 1 and `sealed` false, and the evidence stays. If a run dies between append and receipt, the episode stays and has no receipt; that binding is then refused before dispatch and is not repaired automatically. A rejected append is reported with the registry's own code; the native registry cannot distinguish a commit whose acknowledgement failed.
- These are bounded checks, not a filesystem transaction: a change between a check and the next read by another process is not prevented, only detected by the next checkpoint. If the worker is killed, its counters are `UNKNOWN`, and an admitted request without a response stays on disk.
- v1 and v2 receipts and witnesses are refused by each other's entrypoints.
- Verification shows content and structure identity. It is not a signature, not operating-system attestation and not proof of intelligence. The same local user could regenerate a consistent set of files.

### 7.4 Evidence classes and open conditions

| Plane | Class |
|---|---|
| Upstream delegation | genuine pinned execution |
| Model client | genuine SDK over a mock wire: `OFFLINE_NATIVE_DELEGATION_MOCK_SDK_WIRE_TEST_ONLY` |
| Real model inference | `UNKNOWN_NOT_PERFORMED`; nothing here measures real model inference or its quality |
| Real provider requests, external sockets, orders | 0 |
| Cost | `UNKNOWN` |

- D001: the unmodified `verify_runtime_profile` returns `PROFILE_MISMATCH` for this pin. The mode requires exactly that outcome, and it is never an acceptance.
- `R3-05` and `R3-05-CITATIONS` are closure candidates only. Real provider acceptance, all Stage B gates and all 36 capability rows are unchanged.
- The assembled system prompt contains the local home and working directory paths of the run. Any real provider run must fix this before model-visible bytes leave the machine.

## 8. Provider-route mode (S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE, W14B)

A third explicit opt-in, `run_provider_specialists`, with its operator `tools/alpha/run_hermes_provider_specialists.py`. v1 and v2 behave exactly as before; v1, v2 and v3 refuse each other's policies, witnesses and receipts.

### 8.1 Profile and route

- The worker runs on the approved runtime profile. The unmodified `verify_runtime_profile` must return an approved profile digest; that digest is frozen in the plan. The approved Windows environment was rebuilt offline from the approved pinned checkout and the checksum-verified official CPython 3.12.3 build, in an external workspace. No pin, lock, allowlist or profile file changed. The approved Linux profile has never been installed or probed.
- The admitted route is the approved official ChatGPT-plan route, unchanged from `oauth_plan_stage_b.ROUTE`: provider `custom`, API mode `codex_responses`, base URL `https://api.openai.com/v1`, model `gpt-6.1-sol`, one streamed `POST /v1/responses` per role with `store` false. The fixed body keys are `include`, `model`, `reasoning`, `store` and `stream`; the only free keys are `input`, `instructions` and `prompt_cache_key`. Together they equal `BODY_ALLOWED`.
- The historical H1 `openai-codex` route is not admissible (`PROFILE_OR_ROUTE_BLOCKED`).
- The parent has only `delegate_task`. Both leaf children are tool-free and run upstream's own codex_responses streaming path through the genuine SDK `Responses` client. The transport is an in-memory SSE mock behind the same atomic gate as v2: one send per role, two in total. Every retry, redirect or continuation counts as an attempt and is refused before send. The gate also enforces byte, SSE event and deadline caps.
- The worker replaces upstream's post-response price lookup (a `GET <base_url>/models` with the client credential) with a counted refusal. Cost stays `UNKNOWN`.

### 8.2 Model-visible bytes

Upstream renders its home, working and profile paths and the local time zone into every prompt. In this mode:
- the worker's home and working directory sit under a caller-supplied neutral work root;
- a fixed home configuration pins the route's model block and `timezone: UTC`;
- the gate refuses any request whose model-visible strings contain a host-private canary: user names, home, repository root or host name.

The cold verifier cannot re-check host-private canaries. It re-checks the body structure and the peer-blind first pass. The sanitized request bytes are in the evidence for direct review.

### 8.3 Evidence and consumer

The plan, requests, SSE responses and commitments use the v2 layout (`plan.json` binds profile, route, body, bounds, work root and canary count). Each part is recomputed before the claim, before the append, before the seal and by every cold verification.

Upstream accepts a `response.failed` or unterminated stream as a completed child. The host recomputation refuses it (`PROVIDER_STREAM_NOT_COMPLETED`).

The consumer chain is v2's, with its own prefixes (`hermesprovider*`). It produces one advisory `DATA_INSUFFICIENT` episode. Evidence class: `OFFLINE_NATIVE_DELEGATION_PROVIDER_ROUTE_MOCK_TEST_ONLY`; acceptance status: `PROVIDER_ROUTE_MOCK_ONLY_REAL_ACCEPTANCE_BLOCKED`.

### 8.4 Real lane (separately gated, currently BLOCKED)

`plan-real` writes the exact offline operator plan. It binds:
- code identity, pin and profile digest, route, body and bounds;
- case, grounding and source binding;
- the credential custody statement.

`run-real` checks a one-use owner grant against that plan. An absent, malformed, expired, over-long, replayed or mismatched grant (plan, release, profile, route, budget), a missing Side27 rubric commitment or any secret-looking material refuses first. A valid grant is then durably consumed by a write-once attempt record, and the command refuses with `REAL_CREDENTIAL_BRIDGE_NOT_AUTHORIZED`.

Delegated children inherit the parent's credential. A real run therefore needs a bridge from the PROTECTED OAuth custody path into the worker, and that bridge is new credential handling outside RUNTIME authority. The software terminal state is `BLOCKED` on `PROTECTED_CREDENTIAL_BRIDGE_AMENDMENT_REQUIRED`. Further limits:
- No request body can bound output tokens on this route; the bound is applied after the response.
- Subscription quota cost is unknown.

No path of this mode reads a credential, launches a real-lane worker or contacts a provider.
