# B5-A learning and next-task routing contract (S10-CAP-LEARNING-ROUTING-01)

W09: the native A8 learning-return and next-task routing loop over one sealed B4 v1 campaign. Offline,
advisory, diagnostic only. Evidence class `OFFLINE_A8_LEARNING_ROUTING_DIAGNOSTIC`. It authorizes nothing: no
strategy, paper, execution, live, scheduler, provider, model, Hermes dispatch, canonical write, order or capital.

## Modules

- `src/data_layer/analytical_research/learning_routing.py`: pure. Holds the closed routing document (selection,
  1-3 linearly chained policies, one review per non-champion version), the A8 handoff selector, the forecast
  re-binding (it calls the native `source_forecast_spine.bind_forecast`), the later-learning facts, the methods
  provenance, the native B4 plan simulation, the decision ids, the accounting and the receipt core. It adds no
  scoring, routing, planning or identity logic of its own. Scores and plans come from the native FE, LEARN-01 and
  B4 functions.
- `tools/alpha/run_learning_routing.py`: the opt-in finite operator `run` / `resume` / `verify`. No native module
  imports it, and it edits no native file.

## Inputs (all caller-named, absolute, outside the repository, non-overlapping, no links or hardlinks)

| Input | Contents | Bound |
|---|---|---|
| `--b4-scratch` | one sealed native B4 v1 scratch (`inputs/`, `journal/`, `plan.json`, `receipt.json`) | native B4 caps; total derived cap 6 GiB before any copy |
| `--methods-scratch` | one sealed B1-B methods-integration scratch | native FMI caps |
| `--outcomes` | one LEARN-01 outcomes packet (`s10-r3-learn01-outcomes-v1`) | native LEARN cap |
| `--routing` | the closed routing document (`side26-b5a-routing-v1`) | strict JSON, 1 MiB, secret scan |
| `--expected-review` (repeatable) | review ids from the external fixture reviewer, in order | never derived from the routing payload |
| `--scratch-dir` | empty absolute output directory | write once |

## Routing document

- `selection`: `b4_receipt_id`, `case_slot`, `b2_receipt_id`. It must name a verified B2 case whose A1-A4 were
  consumed and whose A8/A9 slots are the native `W09_PENDING` / `W10_PENDING` skips. A `SOURCE_REVIEW` campaign is
  refused with `PREREQUISITES_NOT_CONSUMED`.
- Policies use `b5a-route-policy-v1` with version `n` at index `n-1`. Bool is never accepted as an int. Each
  `prior_policy_id` is the digest of the previous policy.
  - v1 `CHAMPION` / `SOURCE_REVIEW`.
  - v2 `CANDIDATE` / `FORECAST_REVIEW` with a closed `binding`: B4 receipt, A8 task, forecast receipt, case,
    target market, category, LEARN receipt, learning cutoff, proposal id and reasons.
  - v3 `ROLLBACK` / `SOURCE_REVIEW` with `restores_policy_id` = v1.
  - Scope is always `DIAGNOSTIC_ATTENTION_ONLY_NOT_MORE_SAMPLES_NOT_BETTER_PERFORMANCE`. The proposer is always
    `B5A_A8_LEARNING_RETURN`.
- Reviews use `b5a-route-review-v1`. Each one binds the policy id, version and prior id. The outcome is
  `APPROVED_DIAGNOSTIC_ONLY` for v2 and `APPROVED_ROLLBACK_TO_CHAMPION` for v3. The reviewer must be
  `EXTERNAL_TEST_FIXTURE` with a non-self id. Each review also carries a distinct `next_decision_key` and a UTC
  validity window that must contain the learning cutoff.
- The only route extension a candidate may add is the atomic A3/A4 pair, with A1/A2 always retained.

## Flow (`run`)

1. Path, overlap, size and strict-JSON checks happen before any copy. The expected review ids must equal the
   canonical review digests. The layout is checked with lstat caps before hashing.
2. A byte-identical frozen copy is made under `inputs/`, then compared again with the caller trees.
3. The frozen layouts are checked again by lstat (`inputs/`, `inputs/b4`, `inputs/methods`; `INPUT_LAYOUT_INVALID`)
   and every frozen byte becomes one scratch-relative witness. The witness also commits the exact directory set
   of each captured tree, because an empty directory has no file to hash. It stays in memory and never enters the
   sealed inventory. The unmodified native verifiers run on the frozen
   copies: B4 `verify`, then the nested B2 / spine / W01 lineage, FE `verify` on the nested B1-A forecast, and FMI
   `verify` on the methods scratch. Each receipt then read must be exactly the byte witnessed before the call and
   carry the id the verifier returned (`EVIDENCE_CHANGED_AFTER_CAPTURE`, `B4_RECEIPT_ID_MISMATCH`,
   `FORECAST_RECEIPT_ID_MISMATCH`, `METHODS_RECEIPT_ID_MISMATCH`). Afterwards the frozen trees must still equal the
   witness. Then `select_handoff`, `bind_forecast`, `require_pre_outcome` and `methods_provenance` run.
   `require_pre_outcome` requires the selected target in the verified forecast's frozen cases to have a strictly
   null outcome, the native original denominator to be exactly one `UNRESOLVED` case, and the decision to be
   strictly before the original scoring cutoff (`ORIGINAL_NOT_PRE_OUTCOME`). Unscored is not pre-outcome: a frozen
   label known only after the cutoff (`OUTCOME_AFTER_SCORING_CUTOFF`) refuses before any intent or LEARN run. No
   availability is inferred from receipt timestamps.
4. A durable `intent.json` is written before the first native run (one attempt, no automatic retry).
5. Native LEARN-01 `run` scores the frozen forecast against the later packet under the native rules. It then gets
   native `verify` plus a strict seam check. Native verify uses Python equality, so a rehashed `False` -> `0`
   passes it. B5 recomputes with the native evaluator and requires exact canonical and serialized bytes
   (`LEARNING_RECEIPT_NONCANONICAL` / `LEARNING_RECEIPT_BYTES_NONCANONICAL`). A legacy LEARN identity is refused
   (`LEARNING_CODE_IDENTITY_NOT_CURRENT`). Before any LEARN fact is used, the cross-boundary join holds: the
   layout is exactly `learn/inputs/{forecast, outcomes.json}` + `learn/receipt.json` (no optional Alpha registry,
   nothing foreign; `LEARNING_LAYOUT_INVALID`). The nested `inputs/forecast` tree and `inputs/outcomes.json` must
   equal the witnessed outer frozen forecast copy and the committed outcomes bytes, and the native
   `core.inputs.file_sha256` must name exactly those hashes (`LEARNING_INPUT_MISMATCH`). The native run's id must
   equal the verified receipt id (`LEARNING_RECEIPT_ID_MISMATCH`).
6. `decide_routes` returns exactly one of `NO_CHANGE_NO_APPROVED_CANDIDATE`, `CANDIDATE_CONSUMED` or
   `ROLLED_BACK_TO_CHAMPION`. The champion is always planned. An approved candidate runs only when its binding is
   exact, the case is `SCORABLE`, and the proposal carries `INSUFFICIENT_SAMPLE` without
   `RESOLUTION_EVIDENCE_MISSING` / `SOURCE_RULE_REVIEW`. A rollback is planned only after an approved candidate.
7. Every decision gets the native B4 plan id, campaign id and task ids from `NR.build_plan` over the same verified
   B2 tree and the exact manifest bytes. The copied next evidence first passes the native B4 closed case layout
   (`CASE_LAYOUT_INVALID`, including champion-only runs that never call B4 `run`). It then must hash to the
   witnessed frozen case (`NEXT_EVIDENCE_MISMATCH`). Only the candidate executes: exactly one native B4 `run`, then native `verify` on
   a snapshot taken before the call, the receipt read bound to that snapshot, and the run, verify and receipt ids
   equal, then `check_candidate`. A1-A4 must be consumed and A5-A7 `NOT_REQUESTED`. The champion and the
   rollback are `PLANNED_ONLY`. An identical native plan for the champion and the rollback is legitimate, and
   their logical decision ids stay distinct.
8. The caller inputs are checked unchanged. The exact layouts are checked again, and the whole bounded scratch
   inventory must equal the consumed witness (frozen inputs, intent, verified LEARN tree, next evidence, manifest
   and verified candidate tree; `SCRATCH_CHANGED_BEFORE_SEAL`). The comparison covers both file bytes and every
   directory. A directory-only change at a closed native layout therefore refuses: the prior B4 journal, the
   candidate B4 root, or the copied case. The same holds after a native verifier accepted the tree
   (`EVIDENCE_CHANGED_AFTER_CAPTURE`). Changed bytes are never adopted by hashing them anew. Then one write-once
   `b5areceipt:sha256:` receipt is written over the canonical core, which includes that witness's file hashes as
   the sealed inventory. The receipt id is never part of the core.

Any failure after the intent writes one closed `quarantine.json` (`NETWORK_ATTEMPT_BLOCKED`, the stop code,
`NATIVE_EXCEPTION` or `INTERRUPTED_IN_FLIGHT`) and nothing is retried. One sticky blocked-attempt signal covers
every nested native `no_network` guard (B4 `_guarded`). A caught nested socket attempt therefore still stops the
run.

## `resume` and `verify`

- `resume` on a sealed scratch runs `verify` (`SEALED_VERIFIED`). With `active.lock` present it returns
  `WRITER_LOCK_PRESENT` and the lock is never stolen. With a quarantine record it returns `QUARANTINED`. With only
  an intent it writes the quarantine (`INTERRUPTED_IN_FLIGHT`). It never runs a native producer again.
- `verify` is read-only. It reruns the native cold verifiers and the pure recompute over the frozen inputs and the
  sealed native outputs, and it never re-executes the logical run. It repeats the same capture, join and witness
  checks against what it actually consumed. The on-disk inventory must equal that witness
  (`RECOMPUTE_REFUSED:SEALED_INVENTORY_MISMATCH`), and the final layout and inventory recheck uses the same rules,
  directories included. A sealed tree whose closed native layout gained a member is refused by the native layout
  check, even when every file is byte-identical. A directory added while verify runs is also refused.
  Failures: `CORE_MISMATCH`, `RECEIPT_ID_MISMATCH`, `RECEIPT_BYTES_NONCANONICAL`, `RECOMPUTE_REFUSED:<code>`,
  `SCRATCH_CHANGED_DURING_VERIFY`. The scratch is never mutated, even on failure. These are bounded
  integrity checks of a single writer. They give no protection against a privileged OS adversary and add no lock,
  storage or global replay; hard-kill repair remains W11/W12.

## Methods provenance (R005)

The sealed B1-B methods receipt is cold-verified and reported as `SEPARATE_FIXTURE_NOT_BOUND`. Its corpus is never
attached to the one-target B4 fixture. The R3-06 / R3-20 / R3-22 parity counts must be exactly `MATCH`. R3-06 stays
`SOURCE_PORT_UPSTREAM_NOT_EXECUTED` / `BLOCKED`: a fake invocation claim is refused, and there is no upstream rerun
and no rights or value claim.

## Accounting and claims (R011)

- The prior B4 nine slots are kept as an unchanged historical denominator, with the A8/A9 skips.
- The A8 successor is reported as a verified advisory computation, not a forecast improvement.
- Each decision records its requested and consumed roles and whether it was planned or executed.
- Outcome, score, paired and sample denominators come from the native receipt. New independent samples are 0:
  the candidate is a repeat use of sealed evidence.
- Elapsed time and cost are `UNKNOWN_NOT_MEASURED`.
- New provider, model, Hermes, network, order and capital activity is 0.
- Every claim is false: forecast improved, calibration, edge or OOS lift, profit, nine autonomous agents,
  qualification, paper release and live release.

## Capability reconciliation

All 36 roadmap IDs keep their historical status and there are 0 status changes. R3-06 / R3-20 / R3-22 carry only
W09 diagnostic-integration scope annotations, with no upstream promotion. R3-21 / R3-29 stay owner-pending
concepts. The other 33 are unchanged.

## Successors

W10 (A9 bot improvement) stays separately gated (B5-B). Real learning quality is unverified at n=1. Real outcomes,
a real settlement witness, a larger cohort and any automatic promotion all need their own authority.
