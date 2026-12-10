# S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE

W14B: genuine Hermes specialist provider-route integration and the separately gated real lane. Offline software only,
exactly ten paths. This record is not an independent PASS, accepts no capability row and claims no real inference.

## Identity

- WP ID: S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE
- Branch: claude/s10-hermes-delegated-specialists-real-acceptance
- PR: see GitHub PR metadata and PR body.
- Base commit: 1d44c494501b0f6c471a2f987616fb1f2b67e91c (merge of PR #292, head fb00ac87c1b5560b4929499900deca3ae597cbd1)
- Frozen pair commit: a108b0c49e2facec92c447e83a83c6b80bd5f10e (prompt sha256
  5875741e6021cf4fd98df9fc4ad7a167e47a02469b607681191c7a26d6f7b18a, spec sha256
  cdcbfce52db9126b6543d595e685c2a69896b25bb27418cfb2e26677cf0d9b9f), committed before any product edit.
- Validated implementation commit: recorded in the PR body (this fragment is stable and non-self-referential).
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md)

## Authority Posture

- Package class: L / RUNTIME / Risk 3. Native readiness: IMPLEMENTATION_READY, no certificate required.
- Implementation authority: YES, Karl's chat authorization of 2026-12-09 for the W14B software package. Merge,
  acceptance, provider/account/credential use, spending and live operations: NO (separately authorized).
- Network: workflow only (git fetch/push, PR publication, hosted CI). No runtime, provider, API or account network.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): all untouched, including the OAuth custody, Stage B,
  policy, runner and profile verifier. PR #268 is open, separate and untouched.

## Scope Boundary

Changed files (required == allowed):

- src/research_runtime/hermes_controlled_runtime/delegated_specialists.py
- tools/alpha/run_hermes_provider_specialists.py
- tests/tools/alpha/test_hermes_provider_specialists.py
- docs/hermes_delegated_specialists_contract.md
- docs/project_status.md
- docs/repo_truth_index.md
- docs/deferred_items_log.md
- docs/status_entries/S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE.md
- docs/wp_specs/S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE/wp_prompt.txt
- docs/wp_specs/S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE/wp_spec.json

## Software terminal state

`BLOCKED` on `PROTECTED_CREDENTIAL_BRIDGE_AMENDMENT_REQUIRED`. Every prerequisite that RUNTIME authority can reach is
built and verified offline. The real lane needs, in this order:

1. a PROTECTED amendment that bridges the existing OAuth custody into the delegated worker, with Karl's grant and a
   separate independent certificate (D001);
2. the approved Linux profile, installed and verified under a host grant (D002);
3. the Side27 rubric commitment and case (D005);
4. an owner-accepted enforceable budget statement (D007);
5. a one-use operational grant bound to the `plan-real` output.

## Results (offline mock transport; no model reasoning)

- R001: the unmodified `verify_runtime_profile` returns the approved Windows digest on the externally rebuilt approved
  environment (`PROFILE_MATCH`); the old W13 pin stays `PROFILE_MISMATCH`. The H1 `openai-codex` route is
  `PROFILE_OR_ROUTE_BLOCKED`. The approved official-plan route body is exactly `BODY_ALLOWED`. v1/v2 defaults unchanged.
- R002: one genuine `delegate_task` batch, two distinct tool-free leaf children; the gate admits one request per role,
  only the own frozen task, nothing of the peer, no host-private canary; neutral home/cwd and UTC clock; both first-pass
  commitments recomputed before any reveal.
- R003: atomic pre-send gate with request, response, SSE event, attempt and deadline caps; every adverse transport
  class (timeout, connect error, redirect, tool call, event flood, oversize, hang, failed and unterminated stream,
  wrong model, missing or bad usage) refuses. Grant matrix: absent, malformed, secret-bearing, expired, over-long,
  replayed, plan/release/profile/route/budget mismatch and missing rubric commitment all refuse before any worker;
  a valid grant is consumed write-once and the lane stops at `REAL_CREDENTIAL_BRIDGE_NOT_AUTHORIZED`.
- R004: usage, model, response id and timing come from the recomputed SSE bytes; missing usage is `UNKNOWN` and refused;
  cost `UNKNOWN` (pricing lookup suppressed and counted). Upstream's acceptance of a failed stream is caught by host
  recomputation (`PROVIDER_STREAM_NOT_COMPLETED`, D006).
- R005: one advisory `DATA_INSUFFICIENT` episode through grounding, `assess_question` and the native registry; refusals
  leave rows and head unchanged; a second run on the same binding is refused or idempotently verified; v2/v3 receipts
  are refused by each other's verifiers.
- R006: effects closed (0 real requests, 0 credential reads, 0 sockets, 0 orders); conditions closed; no execution,
  order, wallet, qualification, paper or strategy import.
- R007: cold verification from the witnessed bytes; tamper matrix; `plan-real` binds code identity, pin, profile,
  route, body, bounds, case and custody statement; CLI usage errors fail closed.

## Requirement-to-evidence traceability

| Req | Node (tests/tools/alpha/test_hermes_provider_specialists.py) |
|---|---|
| R001 | test_w14b_profile_and_route |
| R002 | test_w14b_blind_specialist_commitments |
| R003 | test_w14b_transport_and_grant_bounds |
| R004 | test_w14b_provenance_and_quality |
| R005 | test_w14b_native_advisory_integration |
| R006 | test_w14b_evidence_and_authority |
| R007 | test_w14b_release_and_replay |

Each node runs its contract, gate, grant and refusal parts everywhere. Its pinned positive part needs
POLYMARKET_HERMES_APPROVED_PIN_ROOT and POLYMARKET_HERMES_NEUTRAL_WORK_ROOT and is skipped otherwise, including in
hosted CI (D004).

## Mutation check

Eight hand mutants of the critical checks (attempt cap, canary check, route URL, peer visibility, fixed body values,
grant expiry, grant replay, grant profile) were each killed by the unpinned parts of the seven nodes.

## Follow-ups

Deferred rows: docs/deferred_items_log.md, section S10-HERMES-DELEGATED-SPECIALISTS-REAL-ACCEPTANCE. B4 linkage of v3
receipts has no compatible existing seam inside the ten paths; listed for W15/W16.

## Skill ledger

The 55-skill ledger plus the Spec Kit row is in the external report-back (SIDE27_W14B_CC_REPORT_BACK.md). First invoked
skill: `ponytail` (LITE); second: the pinned Spec Kit on an external projection of the frozen pair.

## Canonical Truth Impact

`docs/project_status.md` and `docs/repo_truth_index.md` gain one appended section each; `docs/deferred_items_log.md`
gains one prepended section; the contract gains section 8. No earlier record is rewritten. LIVE DISABLED.
