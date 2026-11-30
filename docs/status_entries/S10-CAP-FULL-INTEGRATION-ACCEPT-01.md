# S10-CAP-FULL-INTEGRATION-ACCEPT-01

B7/W12 full-system acceptance candidate. Test and documentation only, exactly eight paths. Stage decision produced by
the package: **`INTEGRATION_INCOMPLETE`**. This record is not an independent PASS.

## Identity

- WP ID: S10-CAP-FULL-INTEGRATION-ACCEPT-01
- Title: B7/W12 independent full-system acceptance candidate
- Branch: claude/s10-cap-full-integration-accept-01
- PR: see GitHub PR metadata and PR body.
- Base commit: 442984e793ae8149c176a60a36541d0ed9d425e6 (merge of PR #289, head 36d078e6fab60318713c0085fe5e9c5fbbc8afdf)
- Validated implementation commit: recorded in the PR body (this fragment is stable and non-self-referential).
- Current live PR head: see GitHub PR metadata and the PR body. This fragment does not encode dynamic PR metadata or the SHA of the commit that contains it.
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md from the posted-body verifier result)

## Authority Posture

- Package class: M / FAST / Risk 2, test and documentation only.
- Implementation authority: YES, Karl's authorization of the frozen package. Report/export authority: YES (one PR and the report-back).
- Merge and acceptance authority: NO. Karl alone merges, after Side27's independent review.
- Paper authority: NO. Execution authority: NO. Live authority: NO. Credential authority: NO.
- Runtime/scheduler authority: NO. Dependency-change authority: NO. Provider, model and account authority: NO.
- Canonical evidence authority: test and documentation evidence only; generated evidence stays outside the repository.
- Network authority: none for runtime, product, source or provider APIs. Workflow network only: git fetch/push, GitHub PR publication and hosted CI.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): all untouched. PR #268 is open, separately owned and untouched.

## Scope Boundary

Changed files (required == allowed):

- tests/tools/alpha/test_full_system_integration_acceptance.py
- docs/full_system_integration_acceptance_contract.md
- docs/status_entries/S10-CAP-FULL-INTEGRATION-ACCEPT-01.md
- docs/project_status.md
- docs/repo_truth_index.md
- docs/deferred_items_log.md
- docs/wp_specs/S10-CAP-FULL-INTEGRATION-ACCEPT-01/wp_prompt.txt
- docs/wp_specs/S10-CAP-FULL-INTEGRATION-ACCEPT-01/wp_spec.json

Forbidden and untouched: src/, tools/, frontend, existing tests, config, locks, workflows, .gitleaksignore, roadmaps and prior WP specs.

## Requirement-to-evidence traceability

All nodes are in tests/tools/alpha/test_full_system_integration_acceptance.py.

| Req | Node |
|---|---|
| R001 | test_w12_frozen_release_and_authority |
| R002 | test_w12_pinned_source_to_specialists |
| R003 | test_w12_forecast_and_methods_parity |
| R004 | test_w12_relations_wallet_economics_chain |
| R005 | test_w12_multicycle_learning_improvement |
| R006 | test_w12_interruption_and_effect_boundary |
| R007 | test_w12_readside_and_protected_interfaces |
| R008 | test_w12_exact_36_capability_dispositions |
| R009 | test_w12_predeclared_improvement_evaluation |
| R010 | test_w12_portable_evidence_and_decision_gate |

## Gate ledger (CC technical observation, evidence class ENGINEERED_OFFLINE unless stated)

| Gate | Observation | Limit |
|---|---|---|
| Nine real roles | INCONCLUSIVE | scripted A3/A4 children; the other seven are deterministic consumers |
| Hermes A3/A4 | INCONCLUSIVE | no real provider; no separate pre-reveal commitment protocol |
| Market/source/PIT | INCONCLUSIVE | synthetic corpus; source rights and V2 currentness absent |
| Multi-source specialists | FAIL | 20 of 36 rows have no linked producer, consumer and call |
| Forecast/WP170 interface | PASS | fixture cohort only |
| WP172/WP173/read economics | PASS | diagnostic replay; fee currentness and continuity open |
| Risk/OMS/reconciliation | INCONCLUSIVE | fixture nodes pass separately; no linked edge |
| Learning and improvement | PASS | one synthetic outcome; no improvement demonstrated |
| Coordinator recovery | PASS | trusted local storage |
| Control Center/host | INCONCLUSIVE | recorded projection; no deployed-host currentness |
| Source/rights | FAIL | provider and rights rows have no witness or owner substitute |
| Independent governance | INCONCLUSIVE (PRESENT_CODE) | independent stage review pending |

## Capability accounting (36 IDs, 0 status changes, 0 owner-accepted)

- Original upstream callable executed offline (5): R3-01-SOURCE_ARCHIVE, R3-03, R3-03-FEES, R3-05, R3-23.
- Original callable executed locally, golden-pinned (4): R3-12, R3-12-SAMPLER, R3-20, R3-22.
- Native adaptation or port consumed offline (7): R3-02, R3-04, R3-05-CITATIONS, R3-06, R3-10-WANG, R3-11, R3-19.
- Native but not linked in this chain (1): R3-27.
- Concept or static inspection only (4): R3-21, R3-24, R3-25, R3-29.
- Provider or rights blocked (11): R3-01, R3-07, R3-07-ROUTER, R3-08, R3-09, R3-09-BOOK_GAPS, R3-10, R3-13, R3-14, R3-18, R3-28.
- Lane B, separately owned (4): R3-15, R3-16, R3-17, R3-26.

## Negative matrix

The negatives of each node are listed in the contract. Each runs on a fresh copy or a copied value; the positive trees
are witnessed (files and directories) before and after. The decision helpers, row checker, release delta, child witness,
gate derivation and envelope have unconditional negatives that need no pin.

## Follow-ups

Deferred rows: docs/deferred_items_log.md, section S10-CAP-FULL-INTEGRATION-ACCEPT-01. No production defect was found
by this package. No successor WP is started.

## Skill ledger

The full 55-skill ledger with phase, disposition and evidence is in the external report-back
(SIDE27_W12_CC_REPORT_BACK.md). First invoked skill: `ponytail` (LITE).

## Canonical Truth Impact

`docs/project_status.md` and `docs/repo_truth_index.md` gain one appended section each; `docs/deferred_items_log.md`
gains one prepended section. PR #289 is recorded as merged. No earlier record is rewritten.
