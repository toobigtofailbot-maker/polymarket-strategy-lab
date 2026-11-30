# Full-System Integration Acceptance Contract (B7 / W12)

WP `S10-CAP-FULL-INTEGRATION-ACCEPT-01`. Test and documentation only: no product source, tool, dependency, workflow
or configuration changes. The package measures the merged W01-W11 chain. It accepts nothing.

## Decision

- The only labels the package can emit are `INTEGRATION_INCOMPLETE` and
  `CLAIMED_COMPLETE_PENDING_INDEPENDENT_REVIEW`. The second needs all 12 gates and all 36 rows; today the result is
  **`INTEGRATION_INCOMPLETE`**.
- Executor approval, waiver, promotion above `ENGINEERED_OFFLINE` and a tenth role are refused by the decision helper.
- Side27 reviews independently. Karl alone decides acceptance and merges. Nothing here unlocks Alpha, paper or live.

## Native chain under test

One spine and one shared point-in-time case. Every edge is an exact native id, cold-verified by its own verifier:

1. Pinned W01 (scripted offline provider boundary) -> one advisory registry episode -> B1-A spine (A1-A4) -> B2 (A5, A6).
2. B2 -> B4 campaign one (A1-A6 consumed, A7 `B3_NOT_SUPPLIED`, A8/A9 pending).
3. The same B2 -> B3: point feasibility, then WP167/168/172 diagnostic replay and the WP173 refusal, with the
   unmodified nested B2 verifier -> B4 campaign two, together with a natively refused B2 (foreign wallet).
4. Campaign one -> later synthetic outcome -> LEARN -> B5-A (v1/v2/v3; only the candidate executes) -> A9 -> pending intake.
5. Both campaigns, A9, intake and a recovery inspection -> pinned projection -> opt-in read-only cockpit route.

B5-A never consumes B3. The method fixture is a separate forecast and is never joined to the B4 forecast. A8 and A9
returns are linked overlays: they never change the original nine slots or the delivered count.

## Requirements

| Req | Node | What fails it |
|---|---|---|
| R001 | `test_w12_frozen_release_and_authority` | any ninth/extra changed path, code identity drift, stale/foreign/stronger claim |
| R002 | `test_w12_pinned_source_to_specialists` | swapped child, expanded tools, missing usage, post-cutoff source, second append |
| R003 | `test_w12_forecast_and_methods_parity` | denominator gap, unexecuted method called executed, foreign forecast, changed bytes |
| R004 | `test_w12_relations_wallet_economics_chain` | wrong leg, foreign B2, stubbed nested verify, fabricated continuity |
| R005 | `test_w12_multicycle_learning_improvement` | recount mismatch, role swap, overlay double count, foreign reviewer or policy |
| R006 | `test_w12_interruption_and_effect_boundary` | stolen lock, retried unknown attempt, replayed or late-raced continuation |
| R007 | `test_w12_readside_and_protected_interfaces` | wrong pin, forged counter, write method, changed default routes |
| R008 | `test_w12_exact_36_capability_dispositions` | missing/duplicate id, changed status, uninvoked method, unreferenced exception |
| R009 | `test_w12_predeclared_improvement_evaluation` | regression guard not separating the two heads, lost baseline row |
| R010 | `test_w12_portable_evidence_and_decision_gate` | changed/missing/extra/duplicate file or directory, stale head, promotion, approval |

All nodes are in `tests/tools/alpha/test_full_system_integration_acceptance.py`.

## Running it

- Unconditional parts run everywhere. Pin-dependent parts need `POLYMARKET_HERMES_PIN_ROOT` and skip with a reason
  without it (D001). The final local run has the pin and zero skips.
- `W12_RELEASE_BASE` (a commit) turns on the exact-scope and clean-tree check. `W12_EVIDENCE_DIR` (an existing new
  directory outside the repository) receives copies of the native trees and the result ledgers. Neither is set in CI.
- `POLYMARKET_HERMES_PIN_ROOT` points to the existing approved checkout. Nothing is installed or downloaded.

## Evidence rules

- The ZIP manifest lists raw file hashes and every directory, empty ones included. The archive digest, expected head,
  roles and ids are held outside the archive. Native verifiers remain authoritative after extraction.
- Gate results are CC technical observations. A `PASS` survives only while every observation it rests on is true in
  the same run; otherwise it becomes `INCONCLUSIVE`.
- A capability row may be graded as executed only when a sealed receipt of the run records the call. A source path, an
  import or a test name is a pointer, not a call.
- The evaluation protocol is frozen in the module, and its digest is recorded before anything is evaluated. Its holdout
  was chosen by the executor, so it is not independent; Side27 can add a variant of the same shape.

## Known limits

- A3/A4 are children of the pinned upstream runtime behind a scripted provider boundary. No model ran. The host records
  each child's summary hash, but there is no separate pre-reveal commitment protocol.
- All inputs are synthetic or sanitized fixtures. Fee currentness, book continuity and real fills are unproven.
- Risk, OMS, Gate B/C and paper fixture nodes pass separately. No research output is connected to them.
- The nested B1-A forecast receipt is compared as JSON, so a whitespace-only edit is native-tolerated. The portable
  envelope binds the raw bytes.
- Local recovery assumes trusted local storage. There is no global lock and no proof of writer death.
