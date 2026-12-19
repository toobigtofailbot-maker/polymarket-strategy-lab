# S10-CAP-V2-RESEARCH-01 status entry

## Identity and authority

- WP ID: S10-CAP-V2-RESEARCH-01
- Branch: codex/s10-cap-v2-research-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 7887e4d744345e87ff661567d63f16b2d5f58fac (PR #297, accepted head 038459386b97e5b019c24ceb96a959cb71aafce7).
- Frozen prompt SHA-256: d6bf2195a7146a34e77a62066fb1de1cbacff90f325b4cdaee13571e55c9153c.
- Frozen spec SHA-256: 2f23e23bf1f0a25c1eaccef582461e1fb30c56bc602d29757007fe83066a5395.
- Native deterministic RUNTIME readiness: IMPLEMENTATION_READY; certificate required false.
- Validated implementation commit, final suite, security and hosted result: see exact-head PR body.
- Merge and independent acceptance: pending Karl and Side27; no merge authority.

Exact seven paths in the frozen pair. No `src/`, workflow, config, dependency, runtime, credential, scheduler, paper or trade change. Workflow network for Git synchronization/publication/CI and authoritative public documentation lookup; actual runtime, venue, provider and account network effects none. Network-capable research tool remains dormant pending separate actual operation approval. No new venue or provider call, no order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / controlled evidence |
|---|---|
| R001 | `--research-v2` and separate config/schema. Explicit V2 identity based on two unique positionIds and Yes/No index mapping; duplicate, malformed, conflicting, unsupported or negative-risk rows refused. `test_v2_research_identity_and_selection`. |
| R002 | Public book asset/condition/version matching, timestamp and freshness, uncrossed sorted depth, tick, distinct USDC and share minimums. No CTF SDK grid or sizing. `test_v2_research_books_and_mechanics`. |
| R003 | Exact Gamma market feeSchedule, taker formula C × rate × p × (1-p), five-place USDC rounding for unambiguous one-share values. Unsupported, expired, conflicting or rounding-ambiguous data is UNKNOWN. A seven-day local evidence policy from 2026-12-19 UTC is not a venue guarantee. `test_v2_research_fee_evidence`. |
| R004 | Native bounded transport unchanged; new profile stops before next dispatch after unavailable, malformed, oversize, invalid identity/book or expiry. Untouched books counted. `test_v2_research_stops_after_failed_receipt`. |
| R005 | V2 schema binds records, config, raw bytes, source digests, counts, timing, terminal and index; deterministic cold replay returns V2_RESEARCH_VERIFIED with zero network/provider effects. Legacy default remains VERIFIED. `test_v2_research_cold_verify_and_legacy_replay`. |
| R006 | Research selection states, distinct verifier status and explicit unresolved capture, settlement and execution gaps. Real existing structural consumer and cohort freezer refuse the new profile. `test_v2_research_never_promotes_execution`. |

Test status before commit: `python -B -m pytest -q -p no:cacheprovider tests/tools/alpha/test_near_term_market_screener.py` — 122 passed (85 prior cases and 37 new cases). All V2 book evidence is controlled fixture evidence. No real V2 book or complete economics claim. Source documentation consulted 2026-12-19 UTC: [position identity and public V2 book](https://docs.polymarket.com/trading/place-orders), [public book schema](https://docs.polymarket.com/api-reference/market-data/get-order-book), [Gamma market schema](https://docs.polymarket.com/api-reference/markets/get-market-by-id), [market fee configuration and minimum USDC](https://docs.polymarket.com/market-data/market-details), [fee formula/precision](https://docs.polymarket.com/trading/fees).

### Origin check (offline only)

The owner-private A2 archive was replayed in Docker with no network using the original 7887e4d release; native exit 0, VERIFIED, one operation, zero network attempts and provider dispatches. Manifest a7f09d832b2f793b5565ec43e1d9afb431c83a1034fdc997095670cd120e920a; terminal 537daf279c7244aa039697c3c205db467dca9623b85a7b0d701f7a17f19de861; index c37a02d162e5a6e21c02d55e9a0a8d8f22dd689c94988a5560a960060d657531, all matched Stage A2. No archive bytes copied to repo or public evidence. Not Side27 independent origin acceptance.

### ADOPT and remaining gates

KEEP legacy refusal/replay and strict bounded reads. ADOPT V2 research-only identity and L2 controlled evidence; CONNECT exact Gamma position/outcome to public book. ADAPT fee evidence freshness. DEFER actual V2 capture, settlement, completeness, P2, fee/economics acceptance and any execution/paper/live. REJECT protocol coercion, broad parity claims, repeated real discovery, and assumed costs. Stage A3 requires separate bounded approval, independent review and actual V2 evidence before any later connection.

Ponytail LITE first; Spec Kit audited pin unavailable (no specify executable on host or existing Linux image); manual R001–R006 mapping. Native preflight, predraft, minimum-test, one-shot review, evidence reconciliation, canonical evidence, financial invariants, runtime authority and verification/handoff applied. No copied external code or new tooling.
