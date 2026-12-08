# S10-ADAPTIVE-WORKFLOW-EVALUATION-01

W14A: development workflow and offline skill/context optimization. Offline software and developer tooling only,
exactly nine paths. This record is not an independent PASS, adopts nothing and accepts no capability row.

## Identity

- WP ID: S10-ADAPTIVE-WORKFLOW-EVALUATION-01
- Branch: claude/s10-adaptive-workflow-evaluation-01
- PR: see GitHub PR metadata and PR body.
- Base commit: 32f8884403fadb959220c7eb9a299045a2e34f6e (merge of PR #291, head 50106d2140ee81e5e65f2eb0c1dd729a597a4cca)
- Validated implementation commit: recorded in the PR body (this fragment is stable and non-self-referential).
- Current live PR head: see GitHub PR metadata and the PR body.
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md)

## Authority Posture

- Package class: ADAPTIVE_WORKFLOW_EVALUATION, L / RUNTIME / Risk 3 (dev tooling with isolated upstream install).
- Implementation authority: YES, Karl's chat authorization of 2026-12-07 for this exact package, including isolated
  installation and evaluation of the pinned Spec Kit, TokenEconomizer and SkillOpt. Merge and acceptance: NO.
- Dependency and network authority: audited public source/registry retrieval into isolated developer environments
  outside the repository only. No tracked dependency, lock or runtime change. Workflow network: git fetch/push, PR
  publication and hosted CI.
- Provider, model, paid evaluation, credential, host, scheduler, Alpha, paper, execution and live authority: NO.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): all untouched. PR #268 is open, separate and untouched.

## Scope Boundary

Changed files (required == allowed):

- docs/ai/codex/README.md
- tools/alpha/evaluate_adaptive_workflow.py
- tests/tools/alpha/test_evaluate_adaptive_workflow.py
- docs/project_status.md
- docs/repo_truth_index.md
- docs/deferred_items_log.md
- docs/status_entries/S10-ADAPTIVE-WORKFLOW-EVALUATION-01.md
- docs/wp_specs/S10-ADAPTIVE-WORKFLOW-EVALUATION-01/wp_prompt.txt
- docs/wp_specs/S10-ADAPTIVE-WORKFLOW-EVALUATION-01/wp_spec.json

## Upstream pins (external, isolated, Python 3.11.9 venvs)

| Tool | Commit | Version | License | Use |
|---|---|---|---|---|
| Spec Kit (github/spec-kit) | 902ee5facce8791560e8e5a5eafbe9dee37cd2ea | 1.4.9.dev0 | MIT | init in an empty external folder; plan/tasks/analyze on a projection of the frozen WP |
| TokenEconomizer (microsoft/TokenEconomizer) | 7993da53b42288263e2837c96707a2fc30f90066 | 0.1.0 | MIT | hook/controller/accounting exercise, sockets and process starts denied |
| SkillOpt (microsoft/SkillOpt) | 1729976294d07511131d391063da5fce22353d60 | 0.2.0 | MIT | sleep mock consolidate and stage on sanitized records |

Every transitive dependency is permissive (MIT, BSD, Apache-2.0, ISC, PSF; MPL-2.0 for pathspec and certifi, unmodified).
The exact inventories and archive hashes are in the external evidence.

## Results (offline, mock or fixture; no model reasoning)

- R001: projection of the frozen pair equals the native requirement set, nine paths and seven nodes; no git, branch,
  extension, constitution or repository file from Spec Kit. Permanent startup step added to docs/ai/codex/README.md.
- R002: TokenEconomizer `INCONCLUSIVE`, stays disabled (`TE_DISABLE=1`). Zero matched actual usage pairs (the only
  observation is an aggregate context count without a per-call breakdown or price). Upstream defaults enable tool pruning
  and the loop-guard judge; with every mechanism off the enabled plugin still tries to start detached `te` processes on
  session start and end (denied and recorded).
- R003: SkillOpt `CHAMPION_RETAINED`. The upstream gate accepted the whole edit bundle (`accept_new_best`) including the
  known-harmful mock edit, because no validation task exercised its rule; the W14A earned-edit check rejects it
  (`UNEARNED_EDIT:__harmful__`). Holdout never reached the optimizer; the staged candidate was not adopted; the live copy
  kept its prior bytes.
- R004: native A9 cold verify (re-verifying B5-A and the nested B4) and the native intake check run before any
  appendix is derived; forged, stale, mismatched and layout-invalid inputs are refused. Native policy unchanged.
- R005: over a sealed native B4 run, nine roles: the simulated folder-only arm reads every peer (leaks, no
  independence); the hybrid per-role folder equals the native packets exactly and passes the native lstat walk; the
  native baseline is retained (no measurable byte gain). Token counts are labelled byte estimates. No mount.
- R006: one predeclared gate for every comparison; champion retained unless zero critical regressions, no quality loss,
  equal denominator and the predeclared gain. Nothing is ever promoted.
- R007: evidence sealed by an external manifest; 55-skill ledger checked; matrix sha256 ecea9023... unchanged (36 rows).

## Requirement-to-evidence traceability

| Req | Node (tests/tools/alpha/test_evaluate_adaptive_workflow.py) |
|---|---|
| R001 | test_w14a_pinned_startup_projection |
| R002 | test_w14a_token_accounting_and_no_side_effect |
| R003 | test_w14a_skillopt_staged_candidate |
| R004 | test_w14a_actual_a8_a9_intake_binding (positive needs POLYMARKET_HERMES_PIN_ROOT) |
| R005 | test_w14a_context_parity_and_isolation |
| R006 | test_w14a_evaluation_gate_and_rollback |
| R007 | test_w14a_truth_and_authority |

## Negative-test matrix

- R001: missing, changed or extra requirement; added or removed path; changed test mapping; hash drift; authority claim;
  git, extension, in-repo init or missing plan/tasks/analyze; startup order reversed.
- R002: automation on (prune, history import, local model), disable ineffective, disabled hook writing state, side effect
  not denied, injection with mechanisms off, hidden overhead, real home written, pin drift, cost-only pair, estimates as
  actual, overhead-eaten saving, quality regression.
- R003: holdout as optimizer input, family/content/flag leakage, chronology, stale id, raw session path, non-native label,
  auto-adopt, no-regression off, real backend, identity drift, rollback drift, adoption, predeclaration drift, lost
  mandatory text, holdout regression, unearned edit.
- R004: fake B5-A-shaped tree, stale receipt id, mismatched intake id, forged intake status, extra entry in a sealed copy.
- R005: wrong expected B4 id, wrong role, changed task, changed source/cutoff, peer leak, wider packet, changed
  prerequisites, extra entry, hard link.
- R006: candidate before predeclaration, denominator mismatch, missing quality, predeclaration drift, split overlap,
  rollback byte drift; fault injection (refusal removed: leaked holdout passes).
- R007: missing skill, applicable SOURCE_READ_ONLY, empty reason, startup order, revenue or reasoning claim, provider call,
  matrix change, manifest inside the evidence, tampered manifest, changed evidence, hard link.

## Follow-ups

Deferred rows: docs/deferred_items_log.md, section S10-ADAPTIVE-WORKFLOW-EVALUATION-01. W14B (real specialist witness)
stays separately gated.

## Skill ledger

The full 55-skill ledger (plus Spec Kit) is in the external report-back (SIDE27_W14A_CC_REPORT_BACK.md). First invoked
skill: `ponytail` (LITE); second: the pinned Spec Kit.

## Canonical Truth Impact

`docs/project_status.md` and `docs/repo_truth_index.md` gain one appended section each; `docs/deferred_items_log.md`
gains one prepended section; docs/ai/codex/README.md gains the permanent startup step. PR #291 is recorded as merged.
No earlier record is rewritten. LIVE DISABLED.
