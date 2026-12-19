# S10-CAP-V2-RESEARCH-PIPELINE-01 status entry

## Identity and authority

- WP ID: S10-CAP-V2-RESEARCH-PIPELINE-01
- Branch: codex/s10-cap-v2-research-pipeline-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: de29d0c3af91c2514f025a10f262aa7884ddad29 (PR #300, accepted head 6e292345d0a05769462955ca95440c7945557d11).
- Committed prompt SHA-256: aac6d90c0e2293ae118a786c3be516275cd800707892b6ee921b9e99b58d9244. One nonsemantic privacy
  edit of the supplied prompt (7d567f9fc91241b1dafd656b992fce9354a6fef5fd521cec838d0d9c4f64d1b4): a phrase naming a
  personal attribute of the owner became "Owner jurisdiction status", because this repository is public.
- Frozen spec SHA-256: a557180a9a8093cb141b95b6ba97cb7578dc39f579be5112fb56dd6683b71684 (unchanged).
- Native deterministic RUNTIME readiness: IMPLEMENTATION_READY; certificate required false.
- Final suite, security and hosted result: see exact-head PR body.
- Merge and independent acceptance: pending Karl and Side27; no merge authority.

Exact nine paths in the frozen pair. No `src/`, workflow, config, dependency, credential, scheduler, paper or trade
change. Workflow network for Git synchronization, publication and CI, and a read of public documentation. Actual
runtime, venue, provider and account network effects none. The network-capable profile stays dormant until a separate
operation is approved. No order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / controlled evidence |
|---|---|
| R001 | `run --research-v2-pipeline`. A book whose only failure is an age above 30 s gets `STALE_AT_RECEIPT`; its market is refused, an unrequested second position becomes `SKIPPED_AFTER_STALE`, and the next already frozen market follows. No retry or substitute. Every other defect, a future timestamp included, stops the run, also when the same book is old. Six disjoint book counts add up to the plan. `test_v2_pipeline_stale_partition`. |
| R002 | `v2_fee_bounds` returns `EXACT_MODELED`, `BOUNDED_MIDPOINT` (0.29 at 0.05: 0.01029 to 0.01030 USDC per hypothetical share) or `UNKNOWN`. A bound leaves the fee dimension UNKNOWN and is counted apart from fee-complete pairs. `test_v2_pipeline_fee_bounds`. |
| R003 | `v2_pipeline_books` makes the skip and stop decision for both run and verifier, from bytes. Schema `near-term-v2-pipeline-research@1.0.0`, status `V2_PIPELINE_RESEARCH_VERIFIED`, hard limit 26 requests. Resealed forgeries, relabelled profiles and archives from a collector with another stale rule are refused. `test_v2_pipeline_versioned_replay`. |
| R004 | `run_v2_research_pipeline.py prepare`. Archives are cold-verified first and walked in decision-time order; the first usable market of an event is its only sample. Conflicting identities, mixed origins, repeats and tampering stop the cohort; unusable markets are counted by reason. Samples are `DISCOVERY_DECISION_SNAPSHOT` with capture handoff `UNSUPPORTED`. `test_v2_pipeline_cohort_and_capture`. |
| R005 | `settle` reuses the native pure settlement rule and adds V2 position mapping, a winner named by position id and a separately stated final page under unchanged rules. The best possible outcome is `CANDIDATE_UNVERIFIED`. Cost models use observed asks, the fee upper bound and the native adverse slippage; an unknown dimension refuses. `test_v2_pipeline_settlement_and_economics`. |
| R006 | `report` maps evidence to the native prospective thresholds. All nine gates stay MISSING by construction, and the next operation is listed as not started and not authorized. `test_v2_pipeline_qualification_bridge`. |
| R007 | Originals are only read; output goes to a new folder outside the repo, never over or inside an input. Output is deterministic, and existing consumers refuse it. `test_v2_pipeline_boundary_regression`. |

All book, settlement and cost evidence in the tests is controlled fixture evidence.

### V2 settlement source review (public documentation only, 2026-12-19)

The documentation says BinaryModule and NegRiskModule emit `ConditionResolved`, with a result denominator of 1,000,000.
It does not give the event fields, does not say that the result vector is indexed by outcome, and does not define when a
V2 result is final. The market-channel and Gamma resolution fields are not described for V2. V2 finality therefore stays
`V2_FINALITY_SEMANTICS_UNDOCUMENTED`, and an on-chain row stays UNSUPPORTED.

### Origin check (offline only)

The owner-private A2, A3 and A4 archives were replayed in Docker with no network and read-only mounts, on the merged
release and on the candidate, with their original verdicts and digests: A2
a7f09d832b2f793b5565ec43e1d9afb431c83a1034fdc997095670cd120e920a, A3
c7f5279cde250d4c0296418429f97fbc83e1430b0027df0731148163ccbcb3fd, A4
b6eb549b4e2592b60f2d0e9270fdd09ec85f4d6ace01ce9fb393675d8a2b6ce0.

Noncanonical counterfactual from the existing A4 bytes: three books received. The first market is a complete fresh pair;
its fees are one midpoint bound (0.01029 to 0.01030) and one exact 0.01008. The third book is stale only, so its market
would be refused, its second position skipped and the third market requested next. Three books remain UNOBSERVED; nothing
is claimed about them. No archive bytes are in the repo. This is not independent origin acceptance by Side27.

### Known limits and deferred items

- Cold replay proves internal consistency, not source origin. `--recorded` is the caller's statement and is labelled
  `RECORDED_ORIGIN_UNPROVEN`.
- The cohort is rebuilt from archives; nothing proves that it was sealed before the outcome was known.
- The fee bound covers each rounding rule while each match is at least one share. Fill probability and order delay are
  not modelled.
- The native study enrols Yes/No labels only. Sports outcomes with other labels need a separate WP.
- Deferred: native V2 capture with continuity proof; documented V2 finality; a rights basis for automated access and
  private retention; a fee policy after 2026-12-26.
- Open PR #268 edits the same screener and test file from an older base and will need reconciliation if it is revived.

### ADOPT and remaining gates

KEEP provenance, ceilings, the 30 s rule and the hard stops. ADOPT the A4 measured pair as discovery evidence only.
CONNECT verified archives to a cohort, settlement preparation and the native thresholds. ADAPT stale handling and the fee
midpoint. DEFER capture, settlement operation, Hermes and Hunter admission, P2, paper and live. REJECT inferred results,
repeated attempts and bounded fees as exact.

Ponytail LITE first. Spec Kit has no `specify` executable and no TokenEconomizer skill exists on this host; R001-R007
were mapped manually and the repo token-efficiency model was followed. No copied external code or new tooling.
