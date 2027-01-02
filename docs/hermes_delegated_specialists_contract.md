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
- the gate refuses any request whose model-visible strings contain a host-private canary: user names, home, repository root or host name. The one name left out is `polymarket`, exactly: it is the service account of the host and also the public name of the venue, which every question contains. Its home folder stays private. Another host path that holds only this name, such as the installation folder, is no longer caught by it; the resolved repository folder is.

The cold verifier cannot re-check host-private canaries. It re-checks the body structure and the peer-blind first pass. The sanitized request bytes are in the evidence for direct review.

### 8.3 Evidence and consumer

The plan, requests, SSE responses and commitments use the v2 layout (`plan.json` binds profile, route, body, bounds, work root and canary count). Each part is recomputed before the claim, before the append, before the seal and by every cold verification.

Upstream accepts a `response.failed` or unterminated stream as a completed child. The host recomputation refuses it (`PROVIDER_STREAM_NOT_COMPLETED`).

The consumer chain is v2's, with its own prefixes (`hermesprovider*`). It produces one advisory `DATA_INSUFFICIENT` episode. Evidence class: `OFFLINE_NATIVE_DELEGATION_PROVIDER_ROUTE_MOCK_TEST_ONLY`; acceptance status: `PROVIDER_ROUTE_MOCK_ONLY_REAL_ACCEPTANCE_BLOCKED`.

### 8.4 Real lane

The stub described here by W14B (a grant check that always ended in `REAL_CREDENTIAL_BRIDGE_NOT_AUTHORIZED`) is replaced by the protected custody lane of section 9. The mock lane above is unchanged: it reads no credential and contacts no provider.

## 9. Protected custody lane (S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01)

The certified prompt `docs/wp_specs/S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01/wp_prompt.txt`, section 5A (C1 to C13), owns every number, name and order. This section explains how the code follows it.

### 9.1 Where things run

- `run_custody_specialists` builds the same worker request as section 8 and hands the launch to a caller-supplied launcher. The launcher is `SpecialistCustody.launch` in `oauth_plan_stage_b.py`: it starts the pinned custody child, which runs the same `_worker` in-process while it holds the slot lock.
- The worker gets three injected functions: `reserve`, `forward` and `egress`. The SDK client keeps a placeholder key and an in-memory transport. Only `forward` attaches the bearer, inside the custody module. `delegated_specialists.py` imports no custody, OAuth or credential module, and the operator imports it in one function used only by `plan_real` and `run_real`.
- Order per role: atomic gate, `CUSTODY_BOUNDS`, durable one-use send record, forward, strict parse (`custody_response`), write-once response, commitment. The first material failure stops every send that is not yet reserved.
- The content type of an answer is not judged: the plan route may leave it out. Status, encoding, size, events and time are judged while the answer is received, and `custody_response` alone decides whether the body is an answer. The conversation reads its answers through the same two functions.
- Modes `PROTECTED_CUSTODY_SYNTHETIC` and `PROTECTED_CUSTODY_REAL` have separate policy ids, witness, binding and receipt prefixes. The command line can only select the real mode; the synthetic mode needs a Python caller and an in-memory provider.

### 9.2 Operator

`tools/alpha/run_hermes_provider_specialists.py`, Linux target host only:

1. `plan-real` freezes the case and the grounding, reads the private selection file only to bind its digest, and writes one canonical `operator_plan.json`. It prints the plan digest, KEY and the two derived aliases. The plan carries the outcome table: what each outcome consumes and whether the plan may run again.
2. The owner issues, under the approved private storage root, the one-use grant and the two operator records for that plan.
3. `run-real` re-derives the plan from the frozen inputs, checks registry lineage, then admits, preflights and runs one campaign. A refusal returns a stable code and honest counters, never a path, value or exception text. Nothing retries.
4. `verify-real` is read-only and offline. Its best grade is `CONSISTENT_AS_RECORDED`.

The real case schema is `s10-hermes-specialist-real-case-v1`: the W13 question fields without any scripted answer, plus `rights_statement` and `control_plane_refresh` (0 or 1).

### 9.3 Limits that stay open

- Origin is what the provider reported over the transport that custody recorded. It is not cryptographic proof, and a hostile owner account is outside the trust boundary.
- No provider-side token or money cap exists on this route. Output usage is checked after the response; cost stays `UNKNOWN`.
- Replay protection holds for one slot under the trusted-owner model. Cross-host replay is not claimed.
- Raw responses (with opaque reasoning content) stay in protected local evidence; the receipt carries digests.
- Software evidence is synthetic. Real specialist acceptance needs a separate owner grant and Side27's independent grading.

## 10. Model profiles, typed proposals and quota admission (S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01)

The certified prompt `docs/wp_specs/S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01/wp_prompt.txt` (D4 to D8, R002, R004, R005) owns the rules. Everything here is proven with an in-memory provider only. No model, effort or allowance of the real account is known or claimed.

### 10.1 Version 2 contracts and plans

- `role-output-p1-v2` to `p5-v2` keep the role pairs and checks of version 1 with compact instructions. Only `p5-v2` has a new field: `proposal`, null or exactly the native hypothesis fields. The reviewer has no such field and never sees the proposal.
- Both roles of `p5-v2` receive the same read-only text of the native domain: cohort, mechanisms, parameter values and the point already rejected.
- A proposal is refused for a wrong field set, an id outside the case, another cohort, a point outside the grid, unsafe or long text. A known or new mechanism without an evaluator is accepted as advice and becomes a blocked card.
- A version 2 contract needs plan schema `s10-hermes-specialist-plan-v2`, and the reverse. The plan adds one field, `reasoning`. Route, body and home config follow from the profile in `delegated_specialists.py`; host and custody child derive them separately and compare. The provider must answer with exactly the requested model.
- Version 1 plans, contracts, policies and receipts keep their bytes. The existing batch consumers refuse version 2 with `ROLE_CONTRACT_INVALID`; only the research intake reads `p5-v2`.
- A set with a `p5-v2` plan writes `s10-hermes-specialist-batch-receipt-v2`: one row for every planned question, also those a stop left untouched. `verify-real-batch` recomputes each completed row from the sealed plan folders and returns the receipt digest.

### 10.2 Selection

`reasoning_policy.select` is a pure function of contract, one optional closed escalation condition, eligibility and policy.

| Contract | Profile |
|---|---|
| p1, p4 | LOW tier only with a recorded quality approval for that exact profile and contract, else MEDIUM |
| p2, p3, p5 | MEDIUM tier |
| any, with an escalation condition | ESCALATION tier, work class ESCALATION |

Escalation conditions: `MATERIAL_CONTRADICTION`, `REVIEWER_BLOCKER_UNRESOLVED`, `REPEATED_FAILURE_SAME_CAUSE`, `MATERIAL_ECONOMIC_DECISION`. High effort and Astra exist only in that tier. An unavailable choice returns `DEFERRED_*` and no plan; nothing weaker replaces it.

### 10.3 Quota directory

One private owner directory (mode 0700, outside the repository) holds:

| File | Content |
|---|---|
| `eligibility.json` | account digest, verified profiles with evidence digests, low-effort quality approvals |
| `policy.json` | CALIBRATION or ROUTINE, budgets, tiers, one upper-bound charge per profile for each window, daily campaign cap of 1 to 4 |
| `snapshot.json` | remaining basis points, start and reset of the five-hour and the weekly window, optional model limits, plan digests the reading already includes |
| `ledger.jsonl` | created empty by the owner; chained rows SNAPSHOT, RESERVED, TERMINAL |

- `plan-real --admission FILE` names the directory and the escalation condition. It writes nothing there and prints what admission would say now.
- `run-real` and `run-real-batch` reserve inside the custody object, after its host checks and before its first child, so neither path reaches a provider without a reservation. A plan is reserved once, ever.
- For each window: used + unresolved + new charge at most 5000 (calibration) or 8500 (routine), at least 1500 left, and at most the even pace plus one largest plan. Class caps: 6500 core, 2000 escalation. All values are integers.
- A reservation counts until a newer reading names it. A crash leaves it counted with an unknown end. A reading is valid for 1800 seconds and before both resets; a missing clock admits nothing.
- A usage-limit answer pauses until a newer reading, a 403 until a new eligibility record, a 503 for 900 seconds (after three in a row until a newer reading). No reset time is read from an error.
- A refusal here stops specialist work only. The offline research cycle has no dependency on it.

## 11. Reviewer verdict and bounded questions (S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01)

This section adds one contract and one receipt version. Contracts, plans and receipts of versions 1 and 2 are unchanged.

### 11.1 Contract `role-output-p5-v3`

The same blind pair as p5-v2 with the same proposal and checks. Each role may also return at most two `requests`, each with `role`,
`question`, `why` and `evidence_ids` from its own case. Neither role sees the other's text. A question is text, never an instruction.
The task text names the three roles that can answer now and asks for a question of at most 160 characters.

### 11.2 Batch receipt `s10-hermes-specialist-batch-receipt-v3`

Written when a plan of the set uses p5-v3 or a case supplies a request id. It is version 2 plus these fields for each plan:

| Field | Content |
|---|---|
| `subject_sha256` | digest of the question fields of the case |
| `review` | the reviewer verdict |
| `requests` | the questions, with the text digest of every fact they rest on |
| `carried` | the request ids that the case supplied |
| `answers` | one row for each statement that names a carried request id together with a supplied fact |

Carrying a question is not answering it, and neither is an accepted output that does not name it. An answer row holds the request id, the role and
the digests of the question text, of each cited fact and of the statement. `verify-real-batch` recomputes all fields from the sealed plan
folders. The case is checked before a send; writing the receipt refuses nothing afterwards. The first form of this version, with bare ids as
answers, existed only before the merge and is refused; the task text of p5-v3 changed in the same way before the merge.

### 11.3 Routing

`specialist_delegation.route` is a pure function of the recorded sets. Every question gets one status.

| Status | Meaning |
|---|---|
| ADMITTED | open; its text appears as a suggested case |
| DEFERRED | over 4 in one set or 8 open |
| DEFERRED, `ROLE_CANNOT_ANSWER` | SCOUT, RESEARCHER, FORECASTER, FALSIFIER, RELATIONS: their contracts have no field for an answer |
| DEFERRED, `QUESTION_TOO_LONG` | the question does not fit one supplied fact of 300 characters |
| DUPLICATE | the same context is already open or answered, or the plan was read before |
| REFUSED | the case of the asking plan carried a question: one step, never a chain |
| EXPIRED | 72 hours passed without an answer |
| ANSWERED | a response named this occurrence; `quality` stays UNVERIFIED |

Context: role, wording without case and spacing, subject, and the ids and text digests of the evidence. The same words about other evidence are
another question. A request id names one occurrence: the context, the asking plan and the asking role. Asked again later, it gets a new id.

Every response gets one result, and only the first of them closes a question.

| Result | Meaning |
|---|---|
| ANSWERED | the asked role named the open question, unchanged, and at least one fact it rests on (same id and text) |
| REPEATED | the question was already answered |
| LATE | at or after the deadline; it stays EXPIRED and may be asked again |
| UNBOUND | `UNKNOWN_REQUEST`, `WRONG_ROLE`, `QUESTION_CHANGED`, `EVIDENCE_NOT_CITED` or `NOT_ADMITTED`; closes nothing |

ANSWERED says that a bound response exists. It does not say that the response is right or settles the question: it may say that the facts do not decide
it, or name CHANCE. LATE is measured by the time at which the batch was recorded in the research ledger, not by the time the answer was sealed.

A suggested case holds the question text and `copy_facts`: the facts of the asking case that go with it unchanged. Questions whose facts
share an id but not the text get separate cases. A suggested case authorizes nothing. The owner approves every set, and the quota admission of section 10 applies as before. Without an
answer the deterministic research continues. A `BLOCKER` or `NO_CHANGE` verdict puts that proposal behind the others; it does not veto it.
The id of a question is no evidence: an answer that names only such ids is refused, and a case without another fact is skipped.

### 11.4 Which role answers what

| Owner's name | Asked as | Contract | Used by |
|---|---|---|---|
| A1 Scout | SCOUT | p1 | source review |
| A2 Research | RESEARCHER | p1 | source review |
| A3 Forecaster | FORECASTER | p2 | forecast review |
| A4 Falsifier | FALSIFIER | p2 | blind partner of A3 |
| A5 Relations | RELATIONS | p3 | relation review |
| A6 Wallet | WALLET | p3 | wallet review; answers questions, except with `INSUFFICIENT` |
| A7 Execution economics | EXECUTION | p4 | cost review; answers questions |
| A8 Learning | LEARNING | p4 | outcome review; answers questions |
| A9 Improvement | cannot be asked | p5 | proposes; its reviewer is blind |

The nine names are the receipts of `nine_role_coordination.py`, not nine running agents. A provider plan always holds one pair.

### 11.5 Blind comparison with a real account (not run)

Fixed before any call: 12 closed cases from used development studies, one p5-v2 and one p5-v3 plan each, in random order, same model
and effort. A grader who sees neither version nor role scores grounding, whether the proposed test can refute the claim, and new information.
Report tokens, latency, refusals and window use beside the scores. Keep v3 only if grounding is not worse and at least one more case in four
gives a testable new point. It needs the owner's calibration approval and stays inside half of both windows. Result: UNKNOWN.

## 12. Every asked role can answer (S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01)

This section adds four contracts. Versions 1 to 3 are unchanged. Only a ledger with rule set 4 admits questions to the five roles that could not answer
before.

| Contract | Roles | Difference from the version before |
|---|---|---|
| `role-output-p1-v3` | SCOUT, RESEARCHER | adds `responses` |
| `role-output-p2-v3` | FORECASTER, FALSIFIER | adds `responses` |
| `role-output-p3-v3` | RELATIONS, WALLET | adds `responses` for RELATIONS; WALLET answers with its own field as before |
| `role-output-p5-v4` | IMPROVEMENT, IMPROVEMENT_REVIEWER | the task text no longer says that only three roles can answer, and names the two further mechanisms as waiting for a source |

EXECUTION and LEARNING keep `role-output-p4-v2`. A9 Improvement and its reviewer cannot be asked, because they propose and judge.

`responses` holds exactly one object for each supplied question, else it is `[]`:

| Field | Content |
|---|---|
| `request_id` | the supplied question |
| `effect` | `SUPPORTS`, `CONTRADICTS` or `CANNOT_ANSWER` for the idea behind the question |
| `fact_ids` | supplied facts that decide it, never a question; empty only with `CANNOT_ANSWER` |
| `text` | at most 300 characters |

A missing, repeated or foreign question id, an unknown fact or a question as its own evidence refuses the role. `CANNOT_ANSWER` closes the question as
`UNANSWERABLE`. All other rules of section 11 stay, also the quality UNVERIFIED.

Effect on research. An answer that contradicts the plan which asked puts its proposal behind all others. One that supports it moves the proposal
forward among those with the same reviewer verdict. No answer changes an evidence rule, starts a study or qualifies anything.

Older readers. A consumer that expects version 1 or 2 receives a later batch as the exact projection to its own fields, with the identity of the sealed output
kept. A consumer of a later version refuses an older batch. `read_batch` is the one place that does this.

Cost. By bytes divided by four, the task text of a pair grows from 234 to 439 tokens (p1), 318 to 523 (p2) and 233 to 335 (p3). It is sent once for each
plan. Use the version 3 contracts only for a set that carries a question; the version 2 text stays for all others. Low effort may also serve p1-v3
under the same recorded quality approval.

Whether real answers are good is not measured. The blind comparison of section 11.5 applies to these contracts as well. Result: UNKNOWN.

### 12.1 What each role receives

Checked in F01 for all nine roles and the reviewer. The deterministic nine-role chain (`src/data_layer/analytical_research/nine_role_coordination.py`) uses no
prompt; its roles read typed receipts. A model role receives one task text, one context of supplied facts, and no tool.

| Role | Contract | Task text, bytes | Reads | Output | Its check |
|---|---|---|---|---|---|
| SCOUT / RESEARCHER | p1-v2; p1-v3 with a question | 486 / 450; 896 / 860 | markets; admitted sources | ranking; claims | every id once; exact quotes |
| FORECASTER / FALSIFIER | p2-v2; p2-v3 | 647 / 628; 1057 / 1038 | the same admitted sources | claims, range | quotes; ordered range; neither sees the other |
| RELATIONS / WALLET | p3-v2; p3-v3 | 459 / 473; 869 / 473 | rule texts; wallet facts | relations; reading | known ids; closed words |
| EXECUTION / LEARNING | p4-v2 | 405 / 458 | execution facts; scored cases | notes; diagnoses | known ids; no number changed |
| IMPROVEMENT / IMPROVEMENT_REVIEWER | p5-v4 | 1158 / 851 | supplied facts and tried points | finding, proposal; verdict | closed domain; reviewer works alone |

- Kept: one owner of the shared rules (`_LIMITS`, `_ESTIMATE`, `_REQUESTS`, `_RESPONSES`), separate tasks for the blind pairs, versions 1 to 4 unchanged.
  Each text names the input, the exact output and the limit, which is what the ICM review asks of a step. No text was changed.
- Not given to a role: repository instructions, developer skills, memory, the answer of the other role, paths or credentials. The parent starts with
  `skip_context_files=True`, `skip_memory=True` and no child tools.
- The largest addition is the answer block of 410 bytes. It is used only for a set that carries a question.

### 12.2 Pinned runtimes in tests

| Variable | Runtime | Lanes |
|---|---|---|
| `POLYMARKET_HERMES_PIN_ROOT` | the older pin with Python 3.11.9 | delegated specialist tests of sections 1 to 6 |
| `POLYMARKET_HERMES_APPROVED_PIN_ROOT` with `POLYMARKET_HERMES_NEUTRAL_WORK_ROOT` | the approved pin with Python 3.12.3 | provider lanes of sections 7 to 12 |

A variable that points at the other runtime gives failures that look like defects of the product. Four failures recorded earlier had this cause.

## 13. Working notes and lessons (S10-CAP-RECURSIVE-SELF-IMPROVEMENT-01)

A role that is refused twice for the same reason can get one short working note, and the note stays only if matched real answers are better with it. This changes how a
role works, never what counts as a fact or as proof. Earlier cases, contexts, plans, contracts and receipts keep their bytes.

### 13.1 The note

- Case `s10-hermes-role-batch-case-v3` is the mission case with one more field, `notes`: for none, one or both roles an object `{lesson_id, trigger, text}`. The id is the
  digest of role, trigger and text. Another field, role, id, a digit, a link, a secret, a supplied id or a known phrase of an instruction in the text refuses with
  `ROLE_NOTE_INVALID`. This checks form, not meaning: a text such as "always give a high probability" passes. **Read every lesson that does not come from the catalog before you
  approve a set with it.**
- The note belongs to a contract with a reasoning profile. It is part of the plan's one attempt and stands after the facts as advice that must not be cited.
- Receipt `s10-hermes-specialist-batch-receipt-v4` is written when a set has such a case or a p5-v5 plan. Each row adds `role_learning`: the digest of the case without its notes,
  contract, profile, grounding receipt, the notes, each role's native result code and tokens, and the proposed lesson with the reviewer's verdict.
  `verify-real-batch` works all of it out again from the sealed plan folders.

### 13.2 Where a lesson comes from

- A closed catalog in `research_adaptation.py`, one text for each of 14 refusal codes. Two adapt the idea of a reviewed skill and name its commit, digest and license.
- Contract `role-output-p5-v5`: p5-v4 with the field `lesson`, `null` or `{role, trigger, text, evidence_ids}`. It rests on a supplied fact of one closed form: id
  `failure:ROLE:CODE`, text `ROLE was refused with CODE in N cases`, N from 2 to 999. Task texts are 1474 / 851 bytes. The proposer cannot name itself or its reviewer. The
  reviewer sees neither proposal nor lesson, and its `BLOCKER` holds the lesson back. Under the first policy a review that was itself refused does not. Under the second policy of
  a version 6 record only `NO_OBJECTION` counts, and the owner must have read the lesson.

### 13.3 How a lesson is tested

Two different cases of one role refused with one code make a candidate. `report` then suggests one pair for this role: the same case, contract, profile and grounding, once with
and once without the lesson, in one set. Use one grounding for both plans, or the pair does not count. The score is the native acceptance check. It says that an answer
is well formed and grounded, and nothing about truth. Eight such cases from real sets are the least evidence; synthetic, unpaired and repeated rows count for nothing. The rule, the return and
the budget are in the [runtime contract](research_platform_runtime_baseline_contract.md), "Recorded Learning Of Research Choices". The loop calls no role: Karl approves each set.

### 13.4 What is measured for each role

| Role | Measured in the cycle | Used next by | Not measured, and what would open it |
|---|---|---|---|
| SCOUT | acceptance, code, answers to questions | its working note; order of proposals | whether its ranking was right; a study of a ranked market |
| RESEARCHER | acceptance, code, answers to questions | its working note; order of proposals | whether its claims were useful; a resolved forecast that cites them |
| FORECASTER | acceptance, code, answers to questions | its working note; order of proposals | calibration; a forecast record with a resolution in the ledger |
| FALSIFIER | acceptance, code, answers to questions | its working note; order of proposals | whether an objection was right; the resolution of the same forecast |
| RELATIONS | acceptance, code, answers to questions | its working note; order of proposals | whether a relation held; an admitted source of linked legs |
| WALLET | acceptance, code, answers to questions | its working note; closes the question | whether a reading held; an admitted wallet source |
| EXECUTION | acceptance, code, answers to questions | its working note; closes the question | whether a cost note held; a fill or a dated fee |
| LEARNING | acceptance, code, answers to questions | its working note; closes the question | whether a diagnosis was right; a later study that tests it |
| IMPROVEMENT | acceptance, and the later study of its proposal | choice of the next study | the value of its lessons; 20 decided lessons from p5-v5 |
| IMPROVEMENT_REVIEWER | acceptance and verdict | order of proposals; holds a lesson back | whether a verdict was right; the later study of the same proposal |

Order of proposals: an answer that contradicts or supports a plan moves the proposal of that plan in the queue. Three roles answer without such an effect.
All of it is `CONTROLLED_FIXTURE` until a real set is read. Until then `status` says `NO_REAL_SET_WAS_READ` for each of the eight roles.

### 13.5 Whether a role was right (S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01)

An idea of the paper programme carries what each role said before the decision, in one typed form. Its later end is the label. Acceptance of the answer is something else and is never used here.

| Role | Form | Right when |
|---|---|---|
| SCOUT | rank 1 to 16 | the better place won against another idea of the same theme |
| RESEARCHER, RELATIONS, WALLET | yes or no | the idea ended that way |
| FORECASTER | probability | Brier score and log loss |
| FALSIFIER | objection yes or no | the idea failed |
| EXECUTION | cost of one piece above the quoted price | error against the simulated fill |
| LEARNING | yes or no | stays open: no later record names the true cause of a failure |
| IMPROVEMENT | its lesson | the matched pairs of real sets adopted it and it was not taken back later |
| IMPROVEMENT_REVIEWER | verdict | the same decision agrees with it |

One theme is one test. Before six themes ended the state is `TOO_FEW_KNOWN_THEMES`; an end that can never be known is `CENSORED`; the paper programme never
claims that by itself, because a market without a winner may still get one. No figure ranks a role or changes a route. Today every role
says `NOTHING_SAID`.

### 13.6 Facts from the source broker

`run_source_broker.py supply` puts the settled fields of one verified receipt into a role case as supplied facts, with the receipt as their source and the time from which they were known. A
receipt that is younger than the cutoff of the case is refused. The role gets text of at most 300 characters and no tool, address or raw page.

## 14. Labels of a citation and the reason of a refusal (S10-XL-FINAL-PAPER-ACTIVATION-03)

- A case of schema `s10-hermes-role-batch-case-v4` names in `citing` the only labels that a citation may use, and the task text says how the host checks an excerpt. It is used for contracts with claims under a record of version 2. The check itself is unchanged.
- When a claim of such a case is refused as `CLAIM_NOT_GROUNDED`, the role row has `detail`: the closed codes of the checks that refused, never what was said.
- An answer that release 2a4946e sealed keeps its two code digests and is worked out again under them (`SEALED_BY`). Another digest is refused as before.

## 15. The versions of the standing record (S10-PAPER-RECORD-V2-CUSTODY-01)

The custody process reads the standing record itself. It takes version 1 and version 2 of `s10-paper-standing-authorization` and no other; every further check of release, host, route, time, statements, revocation and stop is the same for both. It does not read the policy of version 2, which the paper service checks before a task is made. At merged main b6fad79 only version 1 was taken, so every model task and every question under a version 2 record ended as `STANDING_INVALID`. Since S10-XL-BROAD-MARKET-RESEARCH-01 version 3 is taken with the same checks.
