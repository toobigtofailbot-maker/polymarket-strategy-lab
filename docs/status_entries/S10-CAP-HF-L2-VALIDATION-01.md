# S10-CAP-HF-L2-VALIDATION-01 status entry

## Identity and authority

- WP ID: S10-CAP-HF-L2-VALIDATION-01
- Branch: claude/s10-cap-hf-l2-validation-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: a883ee7d88c833633264f39303a925fb6bed36ae (PR #306 merge, accepted head d026ac99246931a67017a5fdb889642556a6294b; merge tree equals the head tree).
- Committed prompt SHA-256 9b9b8344936edefbbabddd29b51d11305b8c9d94cc4d0f257e62ca3c82e6346d.
- Committed spec SHA-256 f8df61fe750e62c36676ed779bb72bf3dc8b83787702e97ff038761f06508259.
- Native deterministic RUNTIME readiness: IMPLEMENTATION_READY (10 files, 5 evidence items), run before any product code; certificate required false.
- Final suite, security and hosted result: see exact-head PR body.
- Merge and independent acceptance: pending Karl and Side27; no merge authority.

Exact ten paths in the frozen pair. No provider, venue, account, credential, scheduler, paper, execution, workflow, dependency or
lock file changed. Workflow network: Git synchronization, PR publication and CI. Runtime network: none; the committed software never
makes a request, and this package made no data request (the challenge stayed locked). No order, zero capital, LIVE DISABLED,
`PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / evidence |
|---|---|
| R001 | Owner-private validation protocol frozen at 2026-12-21T03:07:02Z (SHA-256 `b43b753e…2d64a1c`) and code frozen at commit `29d5d92` before any byte was read by it. The tool refuses a changed protocol digest, schema or plan digest, refuses challenge-window files in a development run and refuses a challenge run without clearance. Prior report `1a1816ea…df90`, protocol `ad8e946c…6812` and plan `41c482b2…8343` verified. `test_hf_l2_passive_frozen_inputs`. |
| R002 | `iter_hf_l2_file_trades` and `unique_hf_l2_trades` in `hf_l2.py`: typed trades with the `count_trades` checks plus a row digest; row-id conflicts and foreign markets refuse; the same print seen by two captures collapses. Side follows the native WP168 conversion and is checked against causal fresh books. `test_hf_l2_trade_evidence`. |
| R003 | `tools/alpha/run_hf_l2_passive.py`: one frozen passive model (10 shares, 1 s placement, non-marketable, no repricing, 10 s expiry, 30 s exit on fresh bids), strict same-token SELL trade-through, continuous freshness, worst-case treatment of partial or gapped attempts, zero residual on a missing exit, fee/adverse grid, aligned taker comparator, 5 s and 100-share stress. `test_hf_l2_passive_counterfactual`. |
| R004 | Frozen clearance rule and `gate`; a challenge run is refused unless a development result cleared. `test_hf_l2_passive_challenge_gate`. |
| R005 | Negative matrix above, zero-fill denominator, unknown fees, unchanged PR306 diagnostic and cold replay with another worker count (`test_hf_l2_passive_validation_replay`, and the real window below). |

## Real development window (owner-private bytes, development only)

Window 2026-11-18T00:00Z to 2026-11-20T00:00Z, the 96 PR306 files at revision `16f1ba8d8073d4eba275d75d71d81392d3e9e7c7`, dataset
`externaldataset:sha256:b61907ab7939b0bff84bf5221fe0527407295bea25d16541b8c4c5f4b01eda56`.

- Trades: 974,546 read, 974,328 unique after 218 cross-capture duplicates collapsed, 0 unmapped.
- Aggressor-side check (frozen bar 0.95): 688,891 consistent, 42,723 inverse, ratio 0.9416; 113,099 inside the spread and 129,615
  without a fresh prior book. Status FILLS_UNVERIFIABLE.
- Attempts: 9,287 signal points of 42,048 grid points (4,687 buy the lower-id token, 4,600 buy its complement).
- Primary (10 shares, 1 s): 451 FILLED over 48 hours, 337 PARTIAL, 3,824 UNCERTAIN, 3,237 NOT_FILLED, 1,438 NO_PLACEMENT.
  - All-attempt gross −0.1255 per intended share (hour-clustered 95% CI −0.1317 to −0.1193; one-sided lower bound −0.1307).
  - Per modeled filled share −0.1725; with an available exit (354 fills) −0.0638. Complete-case −0.0152 per share (n 5,126).
  - Adverse 0.01 and fee 0.005: −0.1291. Every cell of the fee/adverse grid is negative; break-even fee 0.
  - Day blocks −0.1302 and −0.1210; market-clustered interval also below zero.
- 5 s latency: −0.0474 per intended share (101 FILLED). 100 shares: −0.1269 (81 FILLED).
- Aligned taker on the same attempts (missing exit valued at zero): −0.1981; on the 5,836 exit-available points −0.0049.
- Frozen verdict: INCONCLUSIVE (side semantics unverified). Economic checks: gross, lower bound, adverse/fee and latency all fail.
- Replay: run 1 (3 workers) report `b82d2c9d…660d`, attempts `37bb6a29…11c0`; cold run 2 (2 workers) wrote byte-identical report and attempts at code commit `29d5d92`.
- PR306 baseline: rerunning `tools/alpha/run_hf_l2_research.py run` (3 workers, fresh registry) on this code reproduced the prior
  report byte for byte (`1a1816ea…df90`).

## Disposition

The passive candidate is closed with NO_GO. Fills by trade-through are adversely selected: the price moves through the bid
when it is falling. The challenge dates 2026-11-20 and 2026-11-21 were never requested or read and stay untouched. No other
size, latency, threshold or signal was tried.

## Deferred

S10-CAP-HF-L2-VALIDATION-01-D001 to D003 in `docs/deferred_items_log.md`: side semantics, fill proxy, untouched challenge.
S10-CAP-HF-L2-RESEARCH-01-D001 (fees unknown) stays open.
