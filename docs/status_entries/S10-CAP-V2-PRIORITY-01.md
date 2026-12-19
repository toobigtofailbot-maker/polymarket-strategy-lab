# S10-CAP-V2-PRIORITY-01 status entry

## Identity and authority

- WP ID: S10-CAP-V2-PRIORITY-01
- Branch: codex/s10-cap-v2-priority-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 45134865d0dcdc6027e8e82a427c71959efead3a (PR #299, accepted head 50e420f65a0cea122290413ce1041195818b0074).
- Frozen prompt SHA-256: 3d107a52dc1e70e68e2c01f8572a1c2a07d68af9eb98846a388f50ea3766563d.
- Frozen spec SHA-256: 2ac7f4eef0d319d0ce82f0893448e6154fef168d8fc7917ec8e20b4198bf61e7.
- Native deterministic RUNTIME readiness: IMPLEMENTATION_READY; certificate required false.
- Final suite, security and hosted result: see exact-head PR body.
- Merge and independent acceptance: pending Karl and Side27; no merge authority.

Exact seven paths in the frozen pair. No `src/`, workflow, config, dependency, credential, scheduler, paper or trade
change. Workflow network for Git synchronization, publication and CI only. Actual runtime, venue, provider and account
network effects none. The network-capable profile stays dormant until a separate operation is approved. No order, zero
capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / controlled evidence |
|---|---|
| R001 | `run --research-v2-priority` accepts two distinct, bounded, printable outcome labels and keeps each string at its own index and positionId. Labels equal after NFKC, casefold and space folding are refused, as are duplicates, conflicts, negative risk and unknown protocol. The earlier V2 profile still accepts Yes/No only. `test_v2_priority_binary_outcome_identity`. |
| R002 | One shared function, `v2_priority_step`, decides after every page for both run and verifier. Paging ends at the first prefix with an eligible market; at most 3 markets (earliest cutoff, then numeric market ID) and 6 books. Coverage says `EARLY_ELIGIBLE_PREFIX`, universe UNPROVEN. `test_v2_priority_first_eligible_page_plan`. |
| R003 | `READ_DEADLINE_EXCEEDED` is recorded only when the total deadline is observed to pass; socket `TIMEOUT` and `TRANSPORT_UNAVAILABLE` keep their meaning. A late body is never stored. Any failure stops all later requests. The A3 pattern is covered both ways. `test_v2_priority_deadline_and_stop`. |
| R004 | Existing V2 book and fee validators are reused unchanged. `pair_counts` separates fresh two-sided pairs, fee-complete pairs, one-sided or empty pairs, partial pairs and books not acquired, all at one evaluation instant. `test_v2_priority_paired_book_observations`. |
| R005 | Schema `near-term-v2-priority-research@1.0.0` cold-verifies as `V2_PRIORITY_RESEARCH_VERIFIED`. Resealed forgeries of page plan, order, position, outcome, fee, timing and profile are refused. Manifests of both earlier profiles are byte-identical to the merged release. `test_v2_priority_replay_and_legacy_archives`. |
| R006 | Output stays RESEARCH_ONLY with the capture, settlement and execution gaps. The real structural consumer and cohort freezer (SCREENER and HUNTER_PIT) refuse it. `test_v2_priority_no_consumer_promotion`. |

All priority book evidence is controlled fixture evidence. No real V2 book, fee, edge or economics claim.

### Origin check (offline only)

The owner-private A2 and A3 archives were replayed in Docker with no network and read-only mounts, on the merged release
45134865d0dcdc6027e8e82a427c71959efead3a and on the candidate. Both returned their original verdicts (VERIFIED and
V2_RESEARCH_VERIFIED) with the original digests. A2 manifest
a7f09d832b2f793b5565ec43e1d9afb431c83a1034fdc997095670cd120e920a; A3 manifest
c7f5279cde250d4c0296418429f97fbc83e1430b0027df0731148163ccbcb3fd.

Noncanonical counterfactual from archived successful pages only, with no book invented:

| Archive | Pages used | Offset | Rows | Eligible | Refused | Selected | Planned books |
|---|---|---|---|---|---|---|---|
| A2 | 1 | 0 | 100 | 97 | 3 | 3 | 6 |
| A3 | 1 | 0 | 100 | 51 | 49 | 3 | 6 |

This shows the plan the rule would have frozen. It does not show that the books would have been usable.
No archive bytes are in the repo. This is not independent origin acceptance by Side27.

### Known limits

- The cause of the A3 page-8 failure stays unproven. A repeat caused by a slow body would now be
  recorded as a deadline; connection and resolver errors still share one status.
- Cold replay proves internal consistency, not origin. An archive whose own clock claims the 240 s budget ran out is
  accepted as `ACQUISITION_EXPIRED`.
- A failed request that takes more than 30 s (for example a hanging resolver) still stops the run, but the unchanged
  verifier bound then reports the archive as BLOCKED.
- Earliest-cutoff selection favours markets close to their cutoff, where books may be thin or one-sided.
- Open PR #268 edits the same screener and test file from an older base and will need reconciliation if it is revived.

### ADOPT and remaining gates

KEEP the hard stop, both earlier profiles and the verifier. ADOPT A2 and A3 metadata as recorded. CONNECT the first
eligible prefix to paired books. ADAPT binary labels and the deadline diagnosis. DEFER real books, capture, settlement,
P2, paper and live. REJECT relabelling, retry and completeness claims. Stage A4 needs a merged release and a new bounded
approval; the A3 grant is consumed.

Ponytail LITE first. Spec Kit has no `specify` executable on this host; R001-R006 mapped manually. Native preflight,
canonical evidence, financial invariant, runtime authority and verification skills applied. No copied external code or
new tooling.
