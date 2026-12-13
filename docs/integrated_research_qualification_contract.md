# Integrated research and qualification contract

Work package: S10-CAP-INTEGRATED-RESEARCH-QUAL-01 (RUNTIME, L, Risk 3). Status of the full system: `INTEGRATION_INCOMPLETE`.

This contract describes one finite, offline, manual research campaign over the existing native operators. It adds no
scorer, registry, scheduler, agent manager, credential path or execution engine. Nothing here authorizes a provider
call, fresh market data, real Alpha research, a paper or live order, or capital.

## 1. Parts

- `src/data_layer/analytical_research/integrated_research_campaign.py`: pure joins, refusals, protocol check, gate ledger.
- `tools/alpha/run_integrated_research_campaign.py`: the closed operator.

| Command | Native work it calls | Result |
|---|---|---|
| `run` | Alpha universe, comparison, triage, queue, discovery registry; B1-A (A1 to A4); B2 (A5, A6); B3 (A7); B4 | one sealed campaign for the market that discovery selected |
| `learn` | B5-A (A8), A9, the A9 proposal intake, the cockpit projection export | a second finite cycle, a routing outcome, a pending proposal and its intake record |
| `qualify` | WP170 membership, WP172 and WP173 facts from B3, optional 03A preview | an economic statement with every blocker |
| `intake` | W14B `verify-real`, then the next native discovery pass | one advisory specialist overlay |
| `readiness` | cold checks of the sealed results, the frozen 36-row matrix | 36 dispositions and 12 gates |
| `verify` | the native verifiers, read-only | `VERIFIED` or `TAMPER_DETECTED` |

Each command takes a new scratch directory. Inputs are copied into it and re-hashed, and the caller's files are never
changed. A refused or interrupted run leaves no receipt. It is uncertain evidence: it is never verified, resumed or
retried in place. `verify` checks the exact file and directory set, then recomputes the whole receipt.

**One source per fact.** For the evidence below, the copy that the native stage froze, verified and consumed is the
source. The second copy must match it, or `verify` refuses. The other package members (`rel/`, `wallet/`, the replay file
and the case templates) are run inputs only: the receipt states nothing from them, and only the witness covers them.

| Evidence | Source | Refusal |
|---|---|---|
| Methods, outcomes, routing | the B5-A inputs; the methods identity comes from the B5-A receipt | `LEARNING_COPY_MISMATCH` |
| Engineering packet | the A9 inputs | `LEARNING_COPY_MISMATCH` |
| Discovery store and Alpha registry | the frozen grounding and registry inputs | `DISCOVERY_COPY_MISMATCH` |
| The B2 run under A7 | the B2 run that A5 and A6 sealed | `B3_NESTED_B2_MISMATCH` |
| Cockpit projection | rebuilt by the native builder from the sealed B4, B5-A, A9 and intake records | `PROJECTION_NOT_FROM_THIS_EVIDENCE` |

`learn` records the A9 proposal once through the native A9 `intake` command, in `stages/a9_intake.json`. The record stays
`PENDING_SIDE27_REVIEW`, names no reviewer and authorizes `NOTHING`. `verify` compares its bytes with the record that the
sealed A9 receipt implies. The readiness receipt repeats its id and status.

## 2. Discovery to research

The input package is closed: `campaign.json`, `grounding/`, `registry.sqlite3`, `spine.json`, `forecast.json`, `rel/`,
`wallet/` and `b2.json`, plus optional `b3.json`, `replay.parquet`, `wp170.sqlite3` and `identity_vectors.json`. The case
files are templates. They must not name a market or an earlier receipt, because the operator fills those from the native
result. A prefilled template refuses with `CASE_TEMPLATE_PREFILLED`.

- Discovery runs on the point-in-time store and policy that source grounding froze, at the same cutoff.
- The target is the first queued market with a native rule, a native candidate and the declared family. Every observed
  market keeps one disposition, and the denominator must be complete.
- The discovered universe identity must equal the identity that A1 recorded. If not, the run stops.
- `rights` must state the corpus class and the basis. Local real data also needs an owner grant reference.
- Every forecast outcome must be null. A later outcome enters only through `learn`.
- R3-27: recorded public market rows can confirm or contradict the target's market, condition and token identity. A
  conflict refuses the target. Outcome orientation stays unproven and no tradable side is assigned from them.

## 3. Nine roles

A1 to A7 reach B4 through their native consumers. A8 and A9 are separate native operators over the sealed campaign.
Skips keep their native reason, for example `B3_NOT_SUPPLIED`.

For each consumed role the campaign rebuilds the smallest context that its native consumer needs, calls the consumer
with only that context, and requires the result to equal the sealed projection. A role that silently depended on
another role's evidence would therefore refuse. The receipt lists the receipts withheld from each role. Children A3 and
A4 run in the pinned delegate path with two identities, and neither sees the other's answer before commitment.

## 4. Specialist evidence

`intake` accepts a W14B receipt only if the unmodified `verify-real` reports `CONSISTENT_AS_RECORDED` and the release,
grounding, market, rule, candidate, family and cutoff all match the campaign. The overlay is separate. It does not
rewrite the sealed W01 or B4 history and adds no case.

| State | Meaning |
|---|---|
| `REAL_SPECIALIST_ACCEPTANCE_PENDING` | no real receipt, or no independent Side27 grade |
| `SYNTHETIC_SEAM_ONLY` | synthetic evidence; it can never become accepted |
| `INDEPENDENTLY_ACCEPTED_AS_RECORDED` / `INDEPENDENTLY_REJECTED_AS_RECORDED` | a Side27 record matching the receipt and rubric commitment, with its digest given separately |

A recorded grade is not authenticated here and is never operational acceptance. The command line always reads the real
lane. The synthetic mode exists only as a Python test parameter. The native consumer is the next discovery pass: it
reads the specialist episode from Alpha memory and triages the market again.

An intake or readiness scratch holds a full copy of the specialist evidence, including raw responses. For real evidence
it must stay on the protected host and never enter a pull request or a return archive.

## 5. Economic statement

Net edge per share = selected-side forecast probability minus the native weighted execution price, minus (fee upper
bound + operating cost + provider cost) divided by visible filled shares. Prices are USDC per share; costs are USDC.
The position is held to resolution and one decision pays for one trade. An earlier exit would add its own costs.

- An unknown price, depth, fee or cost gives an `UNKNOWN_*` verdict. It is never replaced by zero.
- Each predeclared adverse slippage is charged separately, and the worst case decides.
- Only a forecast that does not come from the market price can support an edge.
- The decision is always `NOT_QUALIFIED`, because `PROSPECTIVE_PROTOCOL_NOT_EXECUTED` always applies here.

The optional 03A proof is shown as a non-executable preview and is not linked to the campaign's market.

## 6. Prospective protocol for W17 and W18

`qualify` needs a frozen `integrated-prospective-protocol-v1` document. It is a plan, never a grant.

| Part | Rule |
|---|---|
| authorization | exactly `SEPARATE_OWNER_GRANT_REQUIRED` |
| target | the campaign's exact market, candidate, family and rule |
| cohort | a selection rule, groups by `event_id`, at least 30 independent events, stated exclusions |
| split | development end, then the embargo, then a later holdout |
| capture | named sources with a rights basis, a window that opens after the campaign cutoff and covers development and holdout, a request cap |
| thresholds | a positive net edge, a Brier score no worse than the market, confidence of at least 0.9 |
| costs | operating and provider cost, or an explicit null that blocks qualification |
| stress and capacity | positive adverse slippages, minimum shares, a notional cap |
| stop | a capture-failure limit and every no-trade condition |

Real capture, real discovery and the prospective study each need a separate owner grant.

## 7. Capabilities and gates

`readiness` recomputes the 36 rows from what the native receipts recorded. A row can keep its W12 grade or, for R3-27
only, move to a linked read-only consumer. Any other upgrade refuses. Every open row names its missing evidence and the
decision it needs. W07, Lane B and PR #268 stay separate.

All twelve W12 gates must pass before the state can change. Gates owned by Karl or Side27 cannot pass here, and the
operator refuses approvals, so its state is always `INTEGRATION_INCOMPLETE`.

## 8. Profiles and limits

- Discovery needs the native replay libraries. The Windows development host blocks one of them by application control,
  so the full chain runs on the approved Linux profile.
- The A3/A4 path needs the pinned Hermes runtime (`POLYMARKET_HERMES_PIN_ROOT`). The specialist custody path needs the
  approved Linux profile. Without them the affected tests skip with the reason; hosted CI has neither.
- All evidence in this package is synthetic or engineered offline. It proves wiring and refusals. It does not prove
  forecast quality, an edge, fee currentness, capacity or live readiness.
- A receipt proves integrity and recomputation, not who made it. It is unsigned.
- Receipts bind the code identity, so an old receipt verifies only on the release that made it. Stage times are measured
  once and are not recomputed.
- Rollback: revert the pull request. Do not reset any native journal or registry.
