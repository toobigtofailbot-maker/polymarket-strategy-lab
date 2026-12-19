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

## 9. Real lanes of S10-CAP-INTEGRATED-LIVE-OPS-01

Sections 1 to 8 describe the synthetic lanes. They are unchanged, and their receipts stay byte-identical. This section
describes the real lanes next to them. They are software only: no real capture, specialist run, study, paper order or
live order has been made. The order hand-off is in `docs/autonomous_live_pilot_contract.md`.

### 9.1 Evidence origin

Each real receipt has class `LOCAL_REAL_PIT` and one `evidence_origin`.

| Origin | How it is decided | Highest claim |
|---|---|---|
| `CONTROLLED_FIXTURE` | the code path used injected transports | `TECHNICAL_ONLY` |
| `RECORDED_CAPTURE` | a matching receipt of an approved native capture | `CONSISTENT_AS_RECORDED` |

The origin passes to every child receipt. Mixed origins refuse. A digest shows which bytes were used, not who approved
them. Independent acceptance is always an external document.

### 9.2 Commands

All commands are finite and run in the foreground. Each writes to a new folder and is write-once. `verify` commands read
the sealed inputs and compute the receipt again.

| Step | Command | Result |
|---|---|---|
| Capture | `run_operational_completion.py capture --plan --approval --scratch-dir [--allow-network]` | one bounded public capture |
| Economics | `run_execution_economics_spine.py run-real` | native WP172 and WP173 result for one market |
| Study | `run_operational_completion.py study --step STEP --study-dir DIR` | one step in a write-once journal |
| Specialists | `run_hermes_provider_specialists.py plan-real`, `run-real`, `verify-real` | one role pair under one contract |
| Research | `run_integrated_research_campaign.py research` | one accepted probability through scoring and economics |
| Learning | `run_learning_routing.py run-real` | champion against challenger on the same cases |
| Improvement | `run_bot_improvement.py run-real`, then `intake-real` | one pending proposal or a no-change result |
| Paper | `run_operational_completion.py cycle --economics --limits --scratch-dir` | one paper replay, then the native preflight |
| Accounting | `run_integrated_research_campaign.py account` | 36 capabilities and 12 gates with linked receipts |

### 9.3 Capture approval

A capture needs a plan, a separate approval record, the record digest typed at an interactive terminal, and
`--allow-network`. The record lies outside the repository, the plan folder and the scratch folder. The command never
writes a record. Every shared value must match, and the clock, hosts and cumulative budget must pass. Then one durable
marker reserves the full limits. A plan or a record works once, also after a crash.

- The approved state root holds the markers. Moving or deleting it is the operator's act and cannot be detected here.
- One record covers one native run of at most 86,400 seconds. The native limit of 1,000 requests is reached after
  roughly 30 to 45 minutes at the native polling rate, so a long study needs many approved runs.
- One capture run covers one market. A cost limit of 0 means that no paid source may be used.
- A run can end with the native status `FAILED`. The receipt records it. Continuity is proven separately from the data.

### 9.4 Settlement

A winner comes only from archived raw bytes: one `market_resolved` message with one winning asset of this condition, or
a closed, resolved market page with one full payout. The native runtime does not fetch closed markets, so the capture
command requests the page for its own market. A conflict, a missing payout or a time that is not after the forecast
gives `UNRESOLVED` or a refusal.

### 9.5 Specialist contracts

Five closed contracts exist, one per role pair: P1 scout and researcher, P2 forecaster and falsifier, P3 relations and
wallet, P4 execution and learning, P5 improvement and its reviewer. Each batch is two isolated children with one request
each and needs its own grant. Role input has at most 16 items.

Specialist text is joined after the native numbers and never changes them. Only the P2 probability is scored, and only
in the real lane, after acceptance. Under `CONTROLLED_FIXTURE` a marked fixture acceptance exercises the same path. It is
reported as `FIXTURE_ACCEPTANCE_NOT_INDEPENDENT`.

The research step requires the same release, market, rule, cutoff and grounding for the specialist receipt. The
economics receipt must name that specialist receipt, its method digest, its probability and the same cutoff, and be at
most 86,400 seconds younger than the cutoff. That age limit is this package's own stricter choice. A5 keeps its native
abstention `REAL_RULE_CONFIRMATION_ABSENT` for related markets. A6 and A7 continue and record it.

### 9.6 Prospective study

The order is fixed: freeze, enrol, forecast, execution, close, release, evaluate. The journal is hash-chained. The WP170
registry gives the first holdout look, and a second look is refused. An interrupted evaluation continues with the same
inputs and never selects again.

The frozen protocol carries two objects as bytes, and their digests are computed from those bytes, never copied:

- **Discovery policy** (`s10-study-discovery-policy-v1`): a finite, sorted list of candidate market ids and the one
  selection the operator implements, one market per event group, lowest market id first. A capture of a market outside
  this list stops the enrolment (`STUDY_CAPTURE_OUTSIDE_POLICY`).
- **Decision rule** (`s10-study-decision-rule-v1`): buy the side the forecast prices at least `min_edge` above the
  decision-time book, at its chance minus `min_edge` rounded down to `tick`, for the protocol's shares. A smaller edge,
  a missing book price or a limit outside the size rule is a refusal with its reason.

Every entry is bound to the receipt that produced it, never to typed values:

- **Enrol** takes completed captures only. The event group, the Yes token, the question, the rule and the horizon come
  from the archived Gamma row at or before the enrolment. A market that cannot join is refused with its reason, and both
  the enrolled and the refused markets stay in the denominator. One market per event group. The enrolment records two
  identities of the resolution terms: `rule_sha256` over question, rule text and resolution source, and
  `rule_text_sha256`, the sha256 of the rule text bytes, which is how the native grounding names a rule
  (`rule_content_sha256`). A page without rule text is refused (`RULE_TEXT_MISSING`). Each policy market ends enrolled,
  refused, or not reached because the target was full; any other market is undisposed and blocks qualification
  (`SELECTION_UNIVERSE_NOT_DISPOSED`). Lowest market id first holds across the whole journal: the disposed markets are
  always a prefix of the ordered universe, and each enrolment disposes of exactly the next markets, each once. A skipped
  lower id, a higher id first, or a second capture of a disposed market stops the step (`STUDY_SELECTION_OUT_OF_ORDER`);
  a capture failure names no market and disposes of none. After a full target only the unvisited suffix is not reached.
- **Forecast** has two producers. `--research DIR` takes one cold-verified research receipt: the accepted P2 hand-off,
  its method and pipeline digests, market, question, cutoff and the native B3 receipt it priced. A typed file is kept as
  `DECLARED` and can never qualify. The Hunter pilot seals no per-decision forecast receipt, so it is not a producer yet.
  For a research forecast the study derives the decision itself from the verified probability and the B3 book price
  under the frozen rule. The B3 receipt must have priced exactly that side, limit and size, or the forecast is refused
  (`STUDY_DECISION_RULE_MISMATCH`); a rule refusal is committed as `REFUSED` with its cost and stays in the denominator.
  The specialist's grounded rule must equal the enrolled rule text, and the Gamma row that B3 read at decision time must
  state the enrolled terms (`STUDY_RULE_MISMATCH`).
- **Execution** must be the native B3 receipt of that same producer and source, with the same token, orientation,
  probability, cutoff, cost and the market baseline that B3 reads from the decision-time book. Equal numbers from
  another receipt are refused.
- **Settlement** counts only rows received at or before the due time. A later row leaves the event unresolved
  (`SETTLEMENT_RECEIVED_AFTER_DUE`); unresolved is never scored as zero for the forecast. Every archived Gamma page of
  the market must still state the enrolled terms: a changed rule gives `SETTLEMENT_RULE_CHANGED`, a page without rule
  text, or no archived page at all, `SETTLEMENT_RULE_UNPROVEN`.

The study keeps a copy of every receipt it used under `evidence/`, named by digest. `verify` needs only that folder: it
derives every entry again from those bytes and refuses a missing, changed, extra or foreign copy. A fixture origin, a
`DECLARED` producer or a forecast without independent acceptance is a qualification blocker: the result is still
reported, but no proposal is written.

The measure is `net_usdc_per_intended_share`:

`R_i = (payout of filled shares - principal - fee - adverse * filled shares - cost_i) / Q`

- Every enrolled event counts. A refusal or no-fill still pays its cost. A filled, unresolved event has payout zero.
- The decision uses the lower of two one-sided 95% bounds, with adverse slippage of 0.01 and 0.03. It must reach 0.01.
- The sample size is fixed before the holdout opens and is at least 200. The worked examples are tests.
- A pass also needs 90% of events scored, a Brier score no worse than the market on the same events, depth for Q in 90%
  of intended trades, and every fee and cost known. Otherwise the result is `NOT_QUALIFIED` or `INCONCLUSIVE`.
- A pass with no qualification blocker writes one proposal with status PENDING. It adds no edge and accepts nothing.

### 9.7 Learning and improvement

Routing needs at least 30 independent event groups scored for both methods, a known cost, and a lower bound above the
frozen margin. If not, the champion stays. The champion is the market price or a second study of the same cases. A
proposal records how to return to the exact previous policy. Repeated events and packets earn no sample credit. If an
operator omits an earlier receipt from `--prior`, the command cannot know that.

Improvement reads a sealed learning receipt and an engineering packet and writes one proposal or one no-change result,
always pending independent review. It never edits code, policy or deployment.

### 9.8 Paper and preflight

`cycle` accepts only an admitted WP173 binding. It uses the native paper engine on its own new journal and stops at the
first failure. The live preflight needs a provider choice that exists only in memory, so on the command line it records
the native `BLOCKED` result. This module has no client and no order call.

### 9.9 Accounting

`account` first runs the native verifier of every supplied receipt. Then it links only kind, id and origin. Each
capability and gate keeps five separate answers: historical grade, offline result, real-evidence grade, Side27
disposition or acceptance, and owner acceptance. Only a recorded capture can fill the real-evidence grade, and only for
the rows that it is linked to. The command accepts nothing and always reports `INTEGRATION_INCOMPLETE`.

The cockpit projection file has an `operations` section: receipt ids and times, mode, cost, blockers and the kill
switch. An unobserved time or switch is shown as unknown. The cockpit loader reads no
clock: it passes on the recorded time and the fixed label that the projection is not a fresh check. The current cockpit
page does not show this section yet.

## 10. Operational scaling of S10-CAP-OPERATIONAL-SCALING-01

This section adds bounded sessions, frozen cohorts, a specialist batch set, a Hunter study producer and one study
driver. Every v1 schema, receipt and command stays as it was.

- **Capture session (`s10-capture-session-v1`).** One owner record covers one ordered slice (at most 500 markets) of one
  frozen cohort: per-attempt ceilings, retries 0 to 2, at most 7 days, a zero cost ceiling and a rolling request window.
  `session run` reads one market at a time, in order, and makes each child a native v1 capture under
  `state_root/session-<sha>/child-<ordinal>/`. A child marker `attempt-session-<sha>-<ordinal>.json` and its owner
  witness are written under the root-wide `acquire.lock`, which is held for the whole acquisition, by v1 captures as
  well. The budget totals and every rolling window count all markers of the root. A marker without a witness cannot be
  proven stopped: `CAPTURE_LEGACY_UNPROVEN`. The kill file `state_root/KILL` is polled every second. The child receipt
  records page and runtime terminals separately, plus `stopped_by` and wall time. Outcomes: `CAPTURED_BOUNDED`,
  `PAGE_ONLY`, `KILLED`, `FAILED`, `INTERRUPTED`, `UNCERTAIN`. Only `FAILED`, `INTERRUPTED` and `KILLED` (in a later
  run) are retried, each with a new ordinal and `retry_of`. `session export` and `session verify [--export]` are
  offline.
- **Frozen cohort (`s10-frozen-cohort-v1`).** `cohort freeze --source SCREENER|HUNTER_PIT` copies one existing native
  discovery folder, reruns its native verifier and derives the eligible markets from the archived bytes alone. The
  external universe stays `UNPROVEN`. A Hunter PIT cohort has unproven pagination. The origin is `RECORDED_CAPTURE`
  only with a matching `s10-native-origin-acceptance-v1`. Discovery policy v2 names the cohort id and both coverage
  flags. A v2 study freeze needs `--cohort` and keeps a copy as study evidence. Policy v1 stays valid.
- **Study driver.** `study advance --study-dir --inputs` is one finite, offline step:
  - It enrols the next ordered prefix from the newest eligible sealed decision child per market. Eligibility needs a
    successful Gamma page terminal and a raw occurrence linked to that page's accepted normalization and exact market.
    Advance and cold enrollment replay use the same check. Archived HTTP errors supply diagnostic evidence only.
  - It records an exhausted market without such a child once as `CAPTURE_FAILURE` and stops there
    (`STOPPED_AT_UNDISPOSED_MARKET`).
  - Under rule v1, supply one campaign folder, one P2 batch in `specialist/`, its registry in `registry/`, and the
    independent acceptance in `acceptance/<canonical-acceptance-sha256>.json`. Use the independent record's digest
    when naming that file. The driver cold-verifies native campaign, custody and acceptance, derives the first
    whole-second decision at or after a captured book, enrolment and cutoff, and calls B3 and native research.
    A subsequent call can supply the next target's campaign. A forecast and its execution bind the same B3 receipt.
  - Under rule v2, it cold-verifies H, prices a TRADE through B3, and records FOK. Another candidate with verified
    market and terms can be refused with its own reason. A receipt without a market still supplies no disposition.
    The exact causal clock is carried through the B3 case, forecast and execution. Whole seconds carry no
    fraction, microsecond-aligned instants carry six digits and finer instants carry nine. Cold replay refuses changed clock bytes.
  - Its waiting states are `WAITING_FOR_CAPTURE`, `WAITING_FOR_GRANT`, `WAITING_FOR_INDEPENDENT_ACCEPTANCE`,
    `WAITING_FOR_RESEARCH`, `WAITING_FOR_HUNTER` and `WAITING_FOR_SETTLEMENT`.
  - Use native learning, A9 and accounting only on finished, verified outputs. Controlled fixtures supply technical
    evidence and leave all acceptance decisions pending. Neither the driver nor those fixtures grant approval.
- **Hunter producer (`s10-hunter-study-forecast-v1`).** `hunter produce` seals H before any B3 call.
  - **Inputs.** H uses retained copies only: the natively verified operation and the policy, lifecycle and Hermes
    stores.
  - **Clock and checks.** The causal clock is the latest of `evaluated_ns`, the influence time and every real
    finding's end. From that point H applies the native `hunter_candidates`, then the shared `hunter_cycle.entry_choice`
    with the live cycle's ranking. The venue view comes from the bounded decision child that spans the clock.
  - **Abstain codes.** A version or assessment after the clock gives `AS_OF_UNPROVEN`. A missing child gives
    `DECISION_CAPTURE_MISSING`. A non-chosen eligible candidate is `CAPACITY_NOT_SELECTED`.
  - **Link to B and the study.** B3 then prices a case derived only from H, so the order is H, then B, then the
    study. Study rule v2 (`HUNTER_ENTRY_ECONOMICS_V1`) accepts producer `HUNTER` only, and rule v1 accepts `RESEARCH`
    only (`STUDY_PRODUCER_RULE_MISMATCH`).
  - **Fill and measure.** The fill is all or none at the producer's own quantity (`FOK_NOT_FILLED`). A fill pays the
    larger of the B3 fee and the fee bound. The measure divides by the fixed reference share count.
- **Specialist batch set.** `run-real-batch` admits one owner set of at most 8 exact plans, once per set id and
  digest, under `sets.lock`. It runs each plan through the unchanged `run-real` and stops for good at the first
  refusal. The log is append-only.
- **What this does not do.** It grants no capture, provider call, credential read, study operation, paper, live or
  capital authority. `PRODUCTION_METHODS` stays empty. Every receipt of the tests is `CONTROLLED_FIXTURE`.

### R6 B3 release identity

B3 verification is bound to the exact producing release. The R5 clock correction changes the B3 composite source
identity. R6 retains fixed identities for current code and both historical releases; the current native verifier
refuses retired B3 receipts. Verify historical bytes under their originating release without rewriting them. Current
B4 gives no role or study credit to a retired B3 receipt. The F01/R5 research and Hunter product code is unchanged.
