# S10-CAP-OPERATIONAL-SCALING-01

Bounded capture sessions, frozen cohorts, a causal Hunter study producer, a study driver and a specialist batch set.
The evidence is offline fixtures only, on exactly twenty paths. This record is not an independent PASS; it accepts no
capability or edge, and it opens no operating gate.

## Identity

- WP ID: S10-CAP-OPERATIONAL-SCALING-01
- Branch: claude/s10-cap-operational-scaling-01
- PR: see the GitHub PR metadata and PR body.
- Base commit: a5f7c2b7bfc48b7b91930519c41685bc378a7eec (merge of PR #298). PR #296 remains in ancestry.
- Frozen pair (R6): prompt sha256 44778bcdcebb1d03b6700bc3fe8cc4678daea223891ebc0df77283d02018cfd3, spec sha256 d6a09cf0a693330fcd53da62897aef61ae12be28c7a83aeff166086541eca625
- Independent certificate (Side27, R6): sha256 b0c83349f75e185db7518c54f7a66924bc72b7e36a3dd2943fb59645da67f63f. R4, R5 and original R6 remain in Git history. F04 independently rebinds R6 after deleting exactly two whitespace-only spaces.
- Validated implementation commit, test counts and hosted results: recorded in the PR body. This fragment is stable
  and does not refer to itself.
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md)

## Authority Posture

- Package class: L / PROTECTED / Risk 4. Implementation authority: YES, through Karl's authorization and the R6
  certificate.
- Merge, acceptance, credentials, provider calls, real capture, study operation, paper, live and capital: NO; each is
  separately authorized. Accepted edges: 0. `PRODUCTION_METHODS` is empty. LIVE DISABLED.
- Network: workflow only (git fetch/push, PR publication, hosted CI). There is no runtime, provider, API or account
  network.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): the execution gateway, risk engine, paper engine,
  strategy lifecycle, custody, live authorization, workflows, configuration, locks and dependencies are byte-unchanged.
  The certified `src/live_pilot/hunter_cycle.py` change factors out pure `entry_choice` and preserves the live
  cycle's behavior. R5 additionally permits the exact clock conversion in the B3 real-economics lane.

## Scope Boundary

Changed files (required == allowed):

- docs/autonomous_live_pilot_contract.md
- docs/deferred_items_log.md
- docs/integrated_research_qualification_contract.md
- docs/project_status.md
- docs/repo_truth_index.md
- docs/status_entries/S10-CAP-OPERATIONAL-SCALING-01.md
- docs/wp_specs/S10-CAP-OPERATIONAL-SCALING-01/draftability_certificate.json
- docs/wp_specs/S10-CAP-OPERATIONAL-SCALING-01/wp_prompt.txt
- docs/wp_specs/S10-CAP-OPERATIONAL-SCALING-01/wp_spec.json
- src/data_layer/analytical_research/execution_economics_spine.py
- src/data_layer/analytical_research/operational_research_session.py
- src/data_layer/analytical_research/prospective_study.py
- src/live_pilot/hunter_cycle.py
- tests/live_pilot/test_hunter_cycle.py
- tests/tools/alpha/test_hermes_provider_specialists.py
- tests/tools/alpha/test_operational_completion.py
- tests/tools/alpha/test_operational_research_session.py
- tests/tools/alpha/test_run_nine_role_coordination.py
- tools/alpha/run_hermes_provider_specialists.py
- tools/alpha/run_operational_completion.py

## What was built

- R001: a bounded capture session.
  - It reads one ordered slice of one frozen cohort, one market at a time; each child is a native v1 capture.
  - A root-wide acquisition lock covers v1 captures and sessions. The budget and rolling caps are common to the root,
    and markers carry owner witnesses.
  - A kill file is polled every second. Page and runtime terminals are recorded separately.
  - Retries keep an exact `retry_of` history. `session export` and `session verify` are offline.
- R002: a frozen cohort from a natively verified screener or Hunter PIT discovery. The external universe stays
  unproven, and the origin comes only from an independent acceptance record. Discovery policy v2 binds the study to
  the cohort.
- R003: a specialist batch set of at most 8 exact plans, admitted once. Each plan runs through the unchanged
  `run-real`; the first stop ends the set, and the log is append-only.
- R004: the Hunter study producer.
  - The shared `entry_choice` sets the causal decision clock. H is sealed before B3, the order is H, then B, then the
    study, and it is verified cold.
  - The causal integer clock reaches B3, the forecast and execution without losing nanoseconds. Cold replay checks
    the canonical timestamp and the exact producer and economics receipt.
  - Rule v2 binds the native pipeline and the decision-rule digests. The HUNTER producer is accepted only under
    rule v2.
- R005: `study advance` enrols the ordered prefix using Gamma observations linked to the successful native page.
  Cold replay checks the same raw occurrence and market. An exhausted market without eligible Gamma records one capture failure.
  It advances one native RESEARCH campaign target per finite call. A verified specialist and matching acceptance,
  capture, registry and cost model feed B3 and the campaign's research command, then FORECAST and EXECUTION.
  Hunter uses the same retained producer and B3 identity chain for a TRADE, and records secondary refusal when
  the candidate's market and archived terms are proven. Hunter execution is all or none at the producer's size.
- R006: a lost receipt becomes a retry with a new ordinal. Native learning and A9 were exercised with a finished
  verified fixture study. Native accounting reverified its receipts across all 36 dispositions and 12 gates.
  The study stayed inconclusive, the champion stayed in place and independent acceptance stayed pending.
- R007: the activation boundary. The new modules import no gateway, signer, account or order path. Every new offline
  command runs under the no-network guard and never echoes its input. The v1 capture receipt is unchanged.

## Requirement-to-evidence traceability

| Req | Node |
|---|---|
| R001 | tests/tools/alpha/test_operational_research_session.py::test_bounded_capture_session |
| R002 | tests/tools/alpha/test_operational_research_session.py::test_native_discovery_frozen_cohort |
| R003 | tests/tools/alpha/test_hermes_provider_specialists.py::test_bounded_specialist_session_and_roles |
| R004 | tests/live_pilot/test_hunter_cycle.py::test_hunter_study_producer |
| R005 | tests/tools/alpha/test_operational_research_session.py::test_batched_study_evidence_and_costs |
| R006 | tests/tools/alpha/test_operational_research_session.py::test_research_session_recovery_and_learning |
| R007 | tests/tools/alpha/test_operational_research_session.py::test_operational_activation_boundary |
| R008 | tests/tools/alpha/test_run_nine_role_coordination.py::test_b4_native_predecessor_compatibility |
| R008 historical | tests/tools/alpha/test_run_nine_role_coordination.py::test_b4_historical_origin_and_current_refusal |
| R004/R005 exact clock and cold Hunter chain | tests/live_pilot/test_hunter_cycle.py::test_hunter_fixture_advance |
| R005 F01 cold RESEARCH chain | tests/tools/alpha/test_operational_research_session.py::test_research_advance_native |
| R005 stopped capture | tests/tools/alpha/test_operational_research_session.py::test_archived_gamma_after_stop |
| R005 Gamma retry and cold replay | tests/tools/alpha/test_operational_research_session.py::test_gamma_retry_eligibility_is_rederived |
| R004/R005 exact B3 boundaries | tests/tools/alpha/test_operational_research_session.py::test_precise_b3_observation_and_window_boundaries |
| R004/R005 malformed B3 clock | tests/tools/alpha/test_operational_research_session.py::test_precise_b3_rejects_malformed_clock |
| R006 F01 accounting | tests/tools/alpha/test_operational_research_session.py::test_verified_session_accounting |

R001, R002 and R005 to R007 need Linux, because the typed digest needs a real terminal and the locks need `fcntl`.
Elsewhere they skip with the reason.

## Open before real operation

PR #298 resolved D009 on the merged base. R5 implements the D010 exact clock and D011 Gamma observation checks.
R6 resolves the D012 shared B3 current identity pin under the independent certificate. The two retired B3 digests stay distinct and historical verification requires their originating releases. Current B4 refuses retired B3 evidence without role credit. Use the posted PR body for current validation and review evidence. F04 closes this package's D013 prompt whitespace blocker with the independent certificate. F05 applies the separately cleared D014 strict hour-range correction in the existing R6 clock parser and tests; B3 code identity and frozen artifacts stay unchanged. Operating permissions remain separate.
Full system state: `INTEGRATION_INCOMPLETE`.

## Skill ledger

The 55-skill ledger is in the external return archive (04_REVIEW).

## Canonical Truth Impact

`docs/project_status.md` and `docs/repo_truth_index.md` each gain one appended section, and
`docs/deferred_items_log.md` gains one prepended section. The qualification contract gains section 10, and the
autonomous pilot contract gains one section. LIVE DISABLED.
