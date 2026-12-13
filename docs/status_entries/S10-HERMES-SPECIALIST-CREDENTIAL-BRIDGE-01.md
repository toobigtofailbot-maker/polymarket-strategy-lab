# S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01

W14B protected completion: the bridge from the existing OAuth custody to the delegated specialists. Software and
synthetic offline evidence only, exactly fifteen paths. This record is not an independent PASS, accepts no capability
row and claims no real inference.

## Identity

- WP ID: S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01
- Branch: claude/s10-hermes-specialist-credential-bridge-01
- PR: see GitHub PR metadata and PR body.
- Base commit: 3351ee600e1e10c83a54ca7912e3200df47d5ccb (merge of PR #293)
- Certified pair (committed before any product edit, at 81669c2): prompt sha256
  eaa8cbb6b7a50431cc3e737bb9c095faa8ecdae8f9b0753503febd53e2efd38e, spec sha256
  fcc8871bd92e21a5283a4a7d31c786875b97924867ddd9c640c9ea397a9b2b99, certificate sha256
  b31d152b6ebbbb61698ce039158f4ad75a2f66382904bf0ee1dec1dab652974e
- Validated implementation commit, test counts and hosted results: recorded in the PR body (this fragment is stable
  and non-self-referential).
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md)

## Authority Posture

- Package class: L / PROTECTED / Risk 4. Readiness basis: independent Side27 certificate.
- Implementation authority: YES, Karl's chat authorization of the certified fifteen-path package. Merge, acceptance,
  real credential use, provider calls, host activation and economic operations: NO (separately authorized).
- Network: workflow only (git fetch/push, PR publication, hosted CI). No runtime, provider, API or account network.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): the OAuth custody module is changed as certified. All
  others are untouched, including execution, risk, live, policy, runner and profile verifier. PR #268 is separate.

## Scope Boundary

Changed files (required == allowed):

- src/research_runtime/hermes_controlled_runtime/oauth_plan_stage_b.py
- src/research_runtime/hermes_controlled_runtime/delegated_specialists.py
- tools/alpha/run_hermes_provider_specialists.py
- tests/research_runtime/hermes_controlled_runtime/test_oauth_plan_stage_b.py
- tests/tools/alpha/test_hermes_provider_specialists.py
- docs/hermes_real_provider_stage_b_contract.md
- docs/hermes_delegated_specialists_contract.md
- docs/project_status.md
- docs/repo_truth_index.md
- docs/deferred_items_log.md
- docs/security_tooling_status.md
- docs/status_entries/S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01.md
- docs/wp_specs/S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01/wp_prompt.txt
- docs/wp_specs/S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01/wp_spec.json
- docs/wp_specs/S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01/draftability_certificate.json

## What was built

- R001: one custody operation and child phase, `specialist-dispatch`. The pinned delegation worker runs inside the
  custody child under the slot lock; the bearer is attached only to the final request and never leaves the child.
- R002: admission binds plan, private selection, grant and two operator records in the host and again in the child.
  The preflight marker and the campaign journal make a plan one-use.
- R003: one request per role through the atomic gate; egress only on the thread holding a reserved send.
- R004: size, time, event and usage bounds; strict response parsing; counters are integers or `UNKNOWN`.
- R005: one advisory `DATA_INSUFFICIENT` episode through the native grounding and registry; no append on refusal;
  read-only cold verification with best grade `CONSISTENT_AS_RECORDED`.
- R006: `plan-real`, `run-real` and `verify-real` with a closed outcome table and no mock, URL, model or force flag.

## Side27 F01 correction

- F1 (R001, R002): both children now require the exact grant bytes the host accepted, through the private launch
  payload; the certified three-key admission object is unchanged. Before, a different valid grant with the same expiry
  could replace the accepted one, and the campaign record and the receipt could name different grants.
- F2 (R001, R002): the generation child checks the campaign and the preflight marker before it reads the credential, and
  uses one snapshot for the observation, the native checks and the forwarder. Before, it read the file three to five times.
- The regressions are part of the R001 and R002 nodes and count physical reads with a test-only wrapper.

## Requirement-to-evidence traceability

| Req | Node |
|---|---|
| R001 | tests/research_runtime/hermes_controlled_runtime/test_oauth_plan_stage_b.py::test_w14bc_protected_custody |
| R002 | tests/tools/alpha/test_hermes_provider_specialists.py::test_w14bc_campaign_admission |
| R003 | tests/tools/alpha/test_hermes_provider_specialists.py::test_w14bc_real_transport_boundary |
| R004 | tests/tools/alpha/test_hermes_provider_specialists.py::test_w14bc_budget_and_provenance |
| R005 | tests/tools/alpha/test_hermes_provider_specialists.py::test_w14bc_real_advisory_and_cold_verify |
| R006 | tests/tools/alpha/test_hermes_provider_specialists.py::test_w14bc_operator_handoff_and_authority |

The child positives need Linux, POLYMARKET_HERMES_APPROVED_PIN_ROOT and POLYMARKET_HERMES_NEUTRAL_WORK_ROOT. They run
locally on the approved Linux profile and skip in hosted CI with a stated reason (D006).

Three existing assertions changed, as certified: the single custody importer in the operator's authority test, the
blocked-stub and v1-grant assertions (replaced by real admission refusals), and the refresh-forbidden operation set.

## Open before a real run

Target-host profile (D002), case and rubric (D003), owner acceptance of unknown subscription cost (D004), then one
separately granted campaign and Side27's independent grade (D005). All rows: docs/deferred_items_log.md, section
S10-HERMES-SPECIALIST-CREDENTIAL-BRIDGE-01.

## Skill ledger

The 55-skill ledger plus the Spec Kit row is in the external report-back (SIDE27_W14B_PROTECTED_CC_REPORT_BACK.md, and
SIDE27_W14B_PROTECTED_CC_REPORT_BACK_F01.md for the correction).

## Canonical Truth Impact

`docs/project_status.md`, `docs/repo_truth_index.md` and `docs/security_tooling_status.md` gain one appended section
each; `docs/deferred_items_log.md` gains one prepended section; both contracts gain one section, and the superseded
W14B stub description in section 8.4 now points to section 9. LIVE DISABLED.
