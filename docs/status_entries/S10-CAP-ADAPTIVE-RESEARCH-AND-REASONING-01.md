# S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01 status entry

## Identity and authority

- WP ID: S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01
- Branch: claude/s10-cap-adaptive-research-and-reasoning-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 112e2e2886f4a0412c5c94e259a5d198359c0a37 (PR #310 merge).
- Committed prompt SHA-256 d28c8ea02aacee0fa5dcafdaf681033928951dac03052f4f954d3c801be977db.
- Committed spec SHA-256 07144f3d4729d41ab417b8aa12be74bbd4da9d18733460316a80dd8dda2321c2.
- Independent certificate SHA-256 b477a05e423e626b2ca438ea9f3d340ae4ee0a93469b2d4c4bb3b4ebeb46f27a, result PASS. It was written by a separate review
  session that this session started; the file was copied unchanged from that session's commit. A first pair was REFUSED by another separate session
  (existing consumers would have accepted version 2, and one wrong retry rule); both points were corrected and frozen again.
- The product work was done under the first PASS (prompt 09078636…21eb, certificate 499a5aee…8b8d). After it, two trailing spaces were removed from
  prompt lines 135 and 139, because `git diff --check` and the exact-scope helper refuse them. The same review session certified the new bytes; no
  other byte of the pair changed. That second certificate is later than the code, and neither certificate reviews the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: Karl alone. No self-certification, no deployment, no account or provider contact.

Exact thirty-three paths of the frozen pair. No workflow, dependency, lock, timer, venue, order, paper or execution file changed. Workflow
network: Git synchronization, PR publication and CI. Runtime network: none. No order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / evidence |
|---|---|
| R001 | Pilot version 2, host floors before any write or START, 3 to 5 workers with equal receipt bytes, group kill at the deadline, C16G unit limits. `tests/deployment/test_research_cycle.py::test_bundled_resource_profile`. |
| R002 | `role-output-p5-v2`, batch receipt version 2 and typed intake with the full denominator. `tests/tools/alpha/test_hermes_provider_specialists.py::test_bundled_structured_hypothesis`. |
| R003 | Directed search beside the recorded earlier choice; 300 random histories keep gates, levers and number of starts. `tests/data_layer/analytical_research/test_research_optimization.py::test_bundled_evidence_directed_search`. |
| R004 | One closed profile table; route, body, home config and answering model compared by host and child. `tests/research_runtime/hermes_controlled_runtime/test_oauth_plan_stage_b.py::test_bundled_profile_binding`. |
| R005 | Selection, two-window arithmetic against an independent statement over 4000 random states, ledger damage, crash, race and pauses. `tests/research_runtime/hermes_controlled_runtime/test_reasoning_policy.py::test_bundled_quota_admission`. |
| R006 | One ledger from profile and reservation over two blind mock roles, receipt, intake and critique to the planner's own study and next decision. `tests/deployment/test_research_cycle.py::test_bundled_offline_learning_chain`. |

Direct defect repaired: `verify` refused a whole state root with TRIAL_CARD_UNKNOWN once a later pilot no longer named a specialist set that had
already been read. The recorded intake now keeps its card. It was found by the R006 chain and is covered there.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| Worker count | 0, 1, 2, 6, boolean, text, float, list | PILOT_RECORD_INVALID |
| Host | 5 CPUs, 15000 MiB less one byte, unknown | HOST_PROFILE_NOT_VERIFIED, nothing written |
| Rule order | older pilot or START on a newer ledger | PILOT_RULES_OLDER_THAN_LEDGER, LEDGER_INVALID |
| Proposal | missing or extra field, unknown or double id, other cohort, off the grid, instruction text, oversize | role REFUSED with one code |
| Batch receipt | changed proposal, digest, status, order, case, contract, denominator, schema | BATCH_PLAN_NOT_CONSISTENT or refusal |
| Intake | other digest, older rules, version 1 receipt, missing directory | RECEIPT_INVALID, untyped, or own cycle only |
| Plan binding | other route, body, home config, charge, roles, version, directory; model not listed | refused, no request |
| Budget | one basis point over in either window, exactly 15 percent left, pace, class, model, daily cap | DEFERRED_*, or admitted at the limit |
| Snapshot | 1801 s old, future, after reset, other account, missing clock, dropped or unknown attempt | closed refusal |
| Ledger | torn, reordered, edited, repeated, removed row; missing file; link; group access | closed refusal, bytes kept |
| Repeat | same plan twice, eight at once for one place, crash after reservation | one reservation, still counted |
| Provider answers | 429, usage limit in a stream, 403, 503, three 503, killed child | pause, stop or UNKNOWN |
| Joint evidence | lost, foreign, thin receipt; amount 1e999999999 | INCONCLUSIVE without figures |

## Not tested empirically

No real provider, account catalogue, allowance, host or market source was used. The tests prove binding, arithmetic and refusals. They do not
show that a model is better or cheaper, that four workers are faster on the host, or that any strategy earns money.

## Successor kit instructions

Order: the unchanged bb02524 kit and its first two real ticks come first, after Karl confirms the host upgrade. Then, for this package:

1. Verify the merge commit and tree; build the release from it. Do not build against this branch head.
2. Archive the state root and verify the backup. A state root that has used rule set 2 cannot return to the older release; going back means
   restoring that backup with the older release.
3. Install only after the postcheck shows at least 6 CPUs and 15000 MiB. The installer refuses otherwise.
4. Write a version 2 pilot with 3 workers. Compare 3, 4 and 5 on the host before changing it. Keep the timer.
5. Specialists stay off until the owner records eligibility, a CALIBRATION policy, a fresh usage reading and an empty ledger in a private
   directory, and approves one calibration campaign.

## Deferred

S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01-D001 to D006 in `docs/deferred_items_log.md`.
