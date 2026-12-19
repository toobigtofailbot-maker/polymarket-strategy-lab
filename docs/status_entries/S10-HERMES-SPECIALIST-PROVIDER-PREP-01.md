# S10-HERMES-SPECIALIST-PROVIDER-PREP-01

W13: blind Hermes specialist commitments and bounded SDK transport preparation. Offline software only, exactly fourteen
paths (eleven plus two frontend dependency files and one pin test line by Karl's F02 amendments). This record is not an independent PASS and accepts no capability row.

## Identity

- WP ID: S10-HERMES-SPECIALIST-PROVIDER-PREP-01
- Branch: claude/s10-hermes-specialist-provider-prep-01
- PR: see GitHub PR metadata and PR body.
- Base commit: a8afedebf751fd16b0626802c6408dcf3da43a67 (merge of PR #290, head 2ddfa70f83ca0ccd7e1454f83a52c7b911219f4e)
- Validated implementation commit: recorded in the PR body (this fragment is stable and non-self-referential).
- Current live PR head: see GitHub PR metadata and the PR body.
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md from the posted-body verifier result)

## Authority Posture

- Package class: L / RUNTIME / Risk 3, bounded offline runtime software.
- Implementation authority: YES, Karl's standing authorization of the frozen package. Report/export authority: YES (one PR and the report-back).
- Merge and acceptance authority: NO. Karl alone merges, after Side27's independent review.
- Paper authority: NO. Execution authority: NO. Live authority: NO. Credential authority: NO.
- Scheduler, host, profile and policy change authority: NO. Dependency authority: only the F02 react-router pin and npm lock
  (Karl, 2026-12-07); package-registry reads and isolated validation installs only. Provider, model and account authority: NO.
- Network authority: none for runtime, product, source or provider APIs. Workflow network only: git fetch/push, GitHub PR publication and hosted CI.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): all untouched. PR #268 is open, separately owned and untouched.

## Scope Boundary

Changed files (required == allowed):

- src/research_runtime/hermes_controlled_runtime/delegated_specialists.py
- tools/alpha/run_hermes_delegated_specialists.py
- tests/research_runtime/hermes_controlled_runtime/test_delegated_specialists.py
- tests/tools/alpha/test_hermes_delegated_specialists.py
- docs/hermes_delegated_specialists_contract.md
- docs/deferred_items_log.md
- docs/project_status.md
- docs/repo_truth_index.md
- docs/status_entries/S10-HERMES-SPECIALIST-PROVIDER-PREP-01.md
- docs/wp_specs/S10-HERMES-SPECIALIST-PROVIDER-PREP-01/wp_prompt.txt
- docs/wp_specs/S10-HERMES-SPECIALIST-PROVIDER-PREP-01/wp_spec.json
- src/operator_cockpit_frontend/package.json (F02)
- src/operator_cockpit_frontend/package-lock.json (F02)
- tests/test_operator_cockpit.py (F02, react-router pin expectation only)

## Requirement-to-evidence traceability

| Req | Node | Module |
|---|---|---|
| R001 | test_w13_exact_pin_and_old_profile | tests/research_runtime/hermes_controlled_runtime/test_delegated_specialists.py |
| R002 | test_w13_blind_child_commitments | same |
| R003 | test_w13_actual_sdk_mock_wire_and_budgets | same |
| R004 | test_w13_refuses_and_never_retries | same |
| R005 | test_w13_frozen_grounded_native_consumer | tests/tools/alpha/test_hermes_delegated_specialists.py |
| R006 | test_w13_cold_verify_and_compatibility | same |
| R007 | test_w13_evidence_classes_and_authority | same |

## Evidence classes

Upstream delegation: genuine pinned execution. Model client: genuine installed SDK over an in-memory mock wire. Real
model inference: not performed, UNKNOWN. Provider requests, external sockets and orders: 0. Cost: UNKNOWN.
Runtime profile: `PROFILE_MISMATCH`, open. `R3-05` and `R3-05-CITATIONS`: closure candidates, not accepted.

## Negative-test matrix

- R001: absent pin, seam drift, unexpectedly matching profile, v1 digest drift.
- R002: peer marker, goal or output in a request, history, changed context, every missing, padded, emptied, swapped or
  replaced wire file, extra file or directory, hard link, role/session/subagent/cutoff/source changes, asymmetric prompt.
- R003: route, method, size, deadline, model, stream, token limit, field, tool, duplicate key, unrouted caller, cap; all
  729 six-step interleavings; foreign route or key; plan and mode drift in the real worker.
- R004: 429, 500, redirect, malformed, read timeout, connect error, tool call, empty, truncated, oversized, missing and
  inconsistent usage, foreign model, hang; corrupted worker counters.
- R005: post-cutoff, unknown and foreign-market sources, fabricated quote, outsider registry, duplicate binding, evidence
  changed after the worker, partial scratch.
- R006: every input and wire file changed or removed, empty directories and files, v1/v2 spoofing, recompounded
  promotions, changed cutoff, replay, restart, other registry.
- F01 (R002/R005/R006, `test_w13_f01_*` in tests/tools/alpha/test_hermes_delegated_specialists.py, no pin needed): unexpected,
  missing or wrongly typed entries at every level, changed or swapped bytes, and directory, file and receipt aliases with
  identical bytes, each after the worker, before the append, after the append and in cold verification, with real claim,
  consumer, append, row and head assertions; unsealed late faults; linked scratch root; oversize; idempotent repeat.
- R007: environment, proxy and credential forwarding, command-line surface, local paths in receipts.

## F02 inherited frontend audit (dependency-only)

The first hosted run on the F01 head failed only at `npm audit --audit-level=high` in `cockpit-frontend`; the two frontend
files are byte-identical on main. react-router 8.4.0 -> 8.5.3 (exact pin; GHSA-2rq8-3rm6-2w8f, GHSA-qhgm-jj2j-75wj fixed
from 8.5.1) and, in the lock only, ws 8.22.0 -> 8.23.1 (GHSA-37g9-w4hg-h9qr) and glob 13.0.6 -> 13.0.7 (GHSA-3g3m-2fjr-6pw4).
No override, force, threshold or workflow change. Node 24.18.0 and all other direct pins unchanged. Remaining moderate
glob and minimatch advisories need glob 14 and minimatch 11, which the pinned Storybook docgen plugin excludes (D011).
The existing guard `test_dependency_pins_security_and_historical_guards` pins react-router exactly, so Karl granted a
fourteenth path limited to that one expectation ("8.4.0" -> "8.5.3"); no other assertion changed.

## Follow-ups

Deferred rows: docs/deferred_items_log.md, section S10-HERMES-SPECIALIST-PROVIDER-PREP-01. W14 (real provider acceptance) stays separately gated.

## Skill ledger

The full 55-skill ledger is in the external report-back (SIDE27_W13_CC_REPORT_BACK_F02.md). First invoked skill: `ponytail` (LITE).

## Canonical Truth Impact

`docs/project_status.md` and `docs/repo_truth_index.md` gain one appended section each; `docs/deferred_items_log.md`
gains one prepended section. PR #290 is recorded as merged. No earlier record is rewritten.
