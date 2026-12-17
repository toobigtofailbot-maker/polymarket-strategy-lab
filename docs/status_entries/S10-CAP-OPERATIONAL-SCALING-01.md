# S10-CAP-OPERATIONAL-SCALING-01

Bounded capture sessions, frozen cohorts, a causal Hunter study producer, a study driver and a specialist batch set.
The evidence is offline fixtures only, on exactly eighteen paths. This record is not an independent PASS; it accepts no
capability or edge, and it opens no operating gate.

## Identity

- WP ID: S10-CAP-OPERATIONAL-SCALING-01
- Branch: claude/s10-cap-operational-scaling-01
- PR: see the GitHub PR metadata and PR body.
- Base commit: bec312789b5a796cba34ee44fa8b1f560629369d (merge of PR #296)
- Frozen pair (R4): prompt sha256 eeeae2505bcfe2cbb964d3e8a12622b15b885ee2e2e263108bda7aeab1b56d42, spec sha256 0f3ca09884deed0fd27b9063771b55b05e6954d063368d359f608ff3ef2d7318
- Independent certificate (Side27, R4): sha256 56c3eedef1963af11d0a34931c34ecfa18203ad47b000cb4b98461a0ad6118ec
- Validated implementation commit, test counts and hosted results: recorded in the PR body. This fragment is stable
  and does not refer to itself.
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md)

## Authority Posture

- Package class: L / PROTECTED / Risk 4. Implementation authority: YES, through Karl's chat authorization and the R4
  certificate.
- Merge, acceptance, credentials, provider calls, real capture, study operation, paper, live and capital: NO; each is
  separately authorized. Accepted edges: 0. `PRODUCTION_METHODS` is empty. LIVE DISABLED.
- Network: workflow only (git fetch/push, PR publication, hosted CI). There is no runtime, provider, API or account
  network.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): the execution gateway, risk engine, paper engine,
  strategy lifecycle, custody, live authorization, workflows, configuration, locks and dependencies are byte-unchanged.
  The one certified protected exception is `src/live_pilot/hunter_cycle.py`: a pure `entry_choice` was factored out,
  and the live cycle's behaviour is unchanged.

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
- src/data_layer/analytical_research/operational_research_session.py
- src/data_layer/analytical_research/prospective_study.py
- src/live_pilot/hunter_cycle.py
- tests/live_pilot/test_hunter_cycle.py
- tests/tools/alpha/test_hermes_provider_specialists.py
- tests/tools/alpha/test_operational_completion.py
- tests/tools/alpha/test_operational_research_session.py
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
  - Rule v2 binds the native pipeline and the decision-rule digests. The HUNTER producer is accepted only under
    rule v2.
- R005: `study advance`. It enrols the ordered prefix from session exports and records an exhausted market once. It
  forecasts and executes Hunter decisions, all or none at the producer's own size, and reports its waiting states.
- R006: recovery. A lost receipt becomes a retry with a new ordinal. Unprovable history, a foreign entry, a gap or a
  changed receipt stops the run. A run reads only the canonical history.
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

R001, R002 and R005 to R007 need Linux, because the typed digest needs a real terminal and the locks need `fcntl`.
Elsewhere they skip with the reason.

## Open before real operation

See docs/deferred_items_log.md, section S10-CAP-OPERATIONAL-SCALING-01. Full system state: `INTEGRATION_INCOMPLETE`.

## Skill ledger

The 55-skill ledger is in the external return archive (04_REVIEW).

## Canonical Truth Impact

`docs/project_status.md` and `docs/repo_truth_index.md` each gain one appended section, and
`docs/deferred_items_log.md` gains one prepended section. The qualification contract gains section 10, and the
autonomous pilot contract gains one section. LIVE DISABLED.
