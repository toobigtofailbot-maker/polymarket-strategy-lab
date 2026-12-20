# S10-CAP-V2-PREDECISION-01 status entry

## Identity and authority

- WP ID: S10-CAP-V2-PREDECISION-01
- Branch: codex/s10-cap-v2-predecision-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 4f28c92d45a0c28d129d60ca15a820c5946c17ee (PR #303, accepted head e24f7f25f6610501e1b87e9447a5e19d4ee9babb).
- Supplied prompt SHA-256 75d1d18cefd0cb21cef5dac3b33b41081a00facc5b78a124c0ba310e35958e8e; committed prompt
  c26039f5b01c06981374a2249755bf87366ba981aba5c767f4e94824c8caeb69.
- Supplied spec SHA-256 4326399e9551ec64d18d5c2cba47d1085ea38bffe7f751ee78412724d6e49e65; committed spec
  476f07090b406c266169f0b330e9bb2436caac737969190d328af6c5f40b6c0d. Only the predecessor merge binding and trailing spaces changed.
- Native deterministic RUNTIME readiness: IMPLEMENTATION_READY; certificate required false.
- Final suite, security and hosted result: see exact-head PR body.
- Merge and independent acceptance: pending Karl and Side27; no merge authority.

Exact twelve paths in the frozen pair. No native provider, custody, grant, grounding, registry, study, pipeline, workflow, config,
dependency, credential, scheduler, paper or trade file changed. Workflow network only for Git synchronization, publication and CI.
Actual runtime, venue, chain, provider and account network effects none. No order, zero capital, LIVE DISABLED,
`PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / controlled evidence |
|---|---|
| R001 | Version 3 plan, protocol and journal freeze the order, both ages, set size, workflow, exclusions and cost rule. Every reserved market has one end state. The same 223 events score the same as version 1. `test_v2_predecision_protocol`. |
| R002 | `reserve` reads only Gamma pages and seals at most one set of markets per event group in a fixed order. A crash is a counted failure; nothing is retried or replaced. `test_v2_predecision_reservation`. |
| R003 | `prepare-set` and `plans` build exact native cases and plans at the reservation instant and one unsigned private list. Owner fields stay null. Safe set size comes from the native times. `test_v2_predecision_native_batch_preparation`. |
| R004 | A real native batch through synthetic custody, cold-verified, accepted and committed with no price. Wrong, changed, foreign, late, repeated and refused receipts give no forecast. `test_v2_predecision_immutable_forecast`. |
| R005 | `decide` prices the next market once, after every forecast is settled, and only if its terms are unchanged. Stale, late, stopped and crashed attempts are spent. `test_v2_predecision_fresh_decision_capture`. |
| R006 | One private cost receipt gives an evidenced allocation and a separate bound. The journal takes no figure and the native gate stays UNKNOWN. `test_v2_predecision_cost_evidence`. |
| R007 | A private review packet and one prerequisite list. Continuity stays BLOCKED and the holdout needs an outside review of the order. `test_v2_predecision_continuity_and_admission`. |
| R008 | Whole offline workflow: two-plan native set, a set stopped by an expiring grant, a changed rule, a missing forecast, payout, one look and cold replay, plus the 223-event scenario. `test_v2_predecision_integrated_workflow`. |

All market, book, chain, provider and review evidence in the tests is controlled fixture evidence. The command tests of R002, R005 and
R007 replace the native verifier with a stand-in, and R003 the native plan command; R004 and R008 use the real ones.

### Stage A5

Not run: BLOCKED_RIGHTS, zero requests.

### Known limits and deferred items

- Access and retention rights are unresolved for all four sources.
- The new order needs a separate independent review. Until then only development use is possible with recorded evidence.
- Provider cost is UNKNOWN in the native receipt, so the native cost gate cannot pass. A cost receipt is only a proposal.
- Times for preparation, approval, overhead and review are assumptions. Only fixture time was measured.
- Two plans per typed set, so about 112 attended sets for 223 events. The native limit of 8 cannot be reached.
- A withheld forecast is counted as missing; its motive cannot be proven. `used_elsewhere` is declared, not verified.
- Raw Gamma pages contain indicative prices. Selection, case and journal do not read them.
- The kept copy of a refused forecast attempt is counted but not opened again by `verify`.
- Deferred: source determinations, Stage A5 and A6 operations, native V2 continuity, the review of the order and of the point-in-time
  proposal, a provider cost record, and the fee review after 2026-12-26.
- Open PR #268 was not touched.

### ADOPT and remaining gates

KEEP versions 1 and 2, the native thresholds and fail-closed evidence. ADOPT the native plan, batch set, cold verifier and acceptance
unchanged. CONNECT them to a reservation. ADAPT only the order of forecast and price. DEFER every operation, provider call, Hunter,
paper and live. REJECT a longer native cadence, self-written grants, typed cost and a claim of a lossless stream.

Ponytail LITE first. Spec Kit has no `specify` executable and no TokenEconomizer skill exists on this host; R001-R008 were mapped
manually and the repo token-efficiency model was followed. No copied external code or new tooling.
