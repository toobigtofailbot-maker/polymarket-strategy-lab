# V2 prospective campaign contract (S10-CAP-V2-PROSPECTIVE-CAMPAIGN-01)

One finite research campaign over public Polymarket V2 binary markets: bounded capture, finalized payouts, and a
measurement by the unchanged native prospective study rules. It is default-off and read-only.

- Pure rules: `src/data_layer/analytical_research/v2_prospective_campaign.py`.
- Command: `tools/alpha/run_v2_prospective_campaign.py`.

It does not trade, sign, use an account, start a service, create an owner record, or accept a study. No real request has
been made with it. All evidence in this repository is controlled fixture evidence.

## 1. Source contract

`SOURCE_CONTRACT` in the pure module holds these facts, and every plan and protocol must name its digest
(`source_contract_sha256`). Reviewed on 2026-12-19 from public documentation only.

| Fact | Value |
|---|---|
| Upstream | `Polymarket/polymarket-v2-external` at `741f8bbe88c3f29a1c55d1248a3dd411f622f111`, licence BUSL-1.1. Used for facts; no code copied. |
| Chain | Polygon PoS, chain id 137, `finalized` block tag |
| PositionManager | proxy `0x006f54f7f9a22e0000cc2ab60031000000ae9fef`, implementation `0xcc5de1e9d14a7ab75e872e23fc9d605518bac2d0` |
| BinaryModule (module id 1) | proxy `0x1000008dd9001b968442c1000017eae6e0da00ba`, implementation `0xf6428c0b5fa9361c0708cddb95468cf54c56e9a2` |
| Views | `hasResult(bytes31)`, `getResult(bytes31)`, `moduleById(uint256)`, `moduleId()`, `POSITION_MANAGER()`, `RESOLUTION_CHAIN()` |
| Event | `ConditionResolved(bytes31,uint256[])` |
| Result | two weights, outcome index 0 first, sum 1,000,000 |
| Condition id | `module(8) base hash(128) arity(16) reserved(64) resolution chain(16) condition index(16) outcome index(8)`. Only a plain binary id is accepted: module 1 and zero in every field after the base hash. Position ids are that value with outcome index 0 and 1. |
| Read sources | Gamma `/markets`, CLOB `/book`, the public market channel, one public Polygon RPC host. Exact hosts are in `SOURCES`. |
| Fees | The dated review covers 2026-12-19 to 2026-12-26 UTC. Nothing extends it. A midpoint rounding is a bound, not an exact fee. |

The four states below are separate, and one never implies another:

| State | Value now |
|---|---|
| Software | verified by fixtures only |
| Source contract | verified against the published source. The deployed bytecode is checked again, at the evidence block, in every settlement. |
| Access and retention | unresolved. The owner must record a private determination for each source and the exact purpose. |
| Runtime evidence | absent |

**Rights.** The published terms restrict automated access and redistribution. Public documentation is not permission. A
plan without a current, unambiguous owner determination for a source is refused (`RIGHTS_UNRESOLVED`), and no request is
made. Raw data is never shared. Lawful alternatives are limited:

| Alternative | It covers | It does not cover |
|---|---|---|
| Independently permitted public-chain data providers | trades, positions, results | venue order books, forecasts |
| Separately licensed research datasets | the history and fields that their licence names | prospective V2 order books, forecasts |

## 2. Owner records

There is one plan for the campaign and one approval per scope. Chunks inside a valid grant need no new approval. The
software never writes a plan or an approval.

| Scope | Allows | Per operation (hard ceiling) |
|---|---|---|
| `DISCOVERY` | Gamma pages | 20 requests, 40 MiB, 240 s |
| `CAPTURE` | decision books | 64 requests, 64 MiB, 240 s |
| `CHANNEL` | one market-channel connection | 1 connection, 32 MiB, 900 s, 100,000 frames |
| `SETTLEMENT` | finalized payout reads | 320 requests, 32 MiB, 600 s |
| `STUDY` | freezing one exact protocol and running its journal | no network |

Every request is also limited to 15 s and 2 MiB. Discovery and capture of one chunk share 240 s, and their byte limits add
up to at most 64 MiB. A plan can only be tighter.

**Plan** (`s10-v2-campaign-plan-v1`): `schema_id campaign_id release evidence_origin source_contract_sha256 purpose rights
egress limits budgets starts_at ends_at`.

- `rights`: one row per source, sorted: `source purpose basis_sha256 automated_access private_retention redistribution
  reviewed_at valid_until`. `basis_sha256` is the digest of the private determination. Never put its text in the plan.
- `egress`: `control` (the name of the outer network control) and the exact sorted `hosts`.
- `limits`: `max_pages max_markets min_lead_seconds` (at most 20, at most 32, 300 to 7,000).
- `budgets`: per scope `operations requests bytes seconds per_operation{requests bytes seconds}`.

**Approval** (`s10-v2-campaign-approval-v1`): `schema_id record_id approver scope plan_sha256 subject_sha256 release sources
rights_sha256 budget state_root purpose valid_from valid_until cost_ceiling_usd`. The cost ceiling is 0. `subject_sha256` is
null, except for `STUDY`, where it is the digest of the exact protocol. Records of Stage A2, A3 and A4 have other schemas
and are refused.

## 3. Commands

Run on Linux, from a clean checkout of the named release, with an absolute private root (mode 0700) outside the
repository. `ROOT` is that folder.

```text
python -B tools/alpha/run_v2_prospective_campaign.py admit   --root ROOT --plan plan.json --approval approval-DISCOVERY.json
python -B tools/alpha/run_v2_prospective_campaign.py chunk   --root ROOT --allow-network
python -B tools/alpha/run_v2_prospective_campaign.py channel --root ROOT --chunk 1 --allow-network
python -B tools/alpha/run_v2_prospective_campaign.py settle  --root ROOT --development --allow-network
python -B tools/alpha/run_v2_prospective_campaign.py settle  --root ROOT --allow-network
python -B tools/alpha/run_v2_prospective_campaign.py study   --root ROOT --step freeze --input protocol.json
python -B tools/alpha/run_v2_prospective_campaign.py develop --root ROOT --input forecasts.json --out development.json
python -B tools/alpha/run_v2_prospective_campaign.py verify  --root ROOT
python -B tools/alpha/run_v2_prospective_campaign.py plan    --events 223 --usable 1 --attempted 3 --seconds-per-request 1
```

`--plan`, `--approval`, `--input` and `--out` are absolute paths outside the repository. Each command prints one JSON line
without paths, market ids or winners, and exits 0 (done) or 1 (refused). Create `ROOT/KILL` to stop before the next request.

**State root.** `plan.json`, `approvals/SCOPE.json`, `admissions/SCOPE.json`, `markers/NNNNN.json`,
`chunks/NNNN/`, `channels/NNNN/`, `settlements/NNNN/`, `journal/NNNNN.json`, `LOCK`. Every file is created once.

**Order of checks for a network command.** A refusal at any step before the marker consumes nothing.

1. `--allow-network`, a private root, the exclusive lock.
2. The whole retained state is read again and checked.
3. The evidence origin fits the transport, and the checkout is the exact release.
4. Each scope is admitted, and plan, approval, rights and fee dates are open.
5. `KILL`, then the operation's own conditions.
6. The finite budget, reserved at the full per-operation ceiling.
7. The numbered marker is written and made durable. **From here the operation is consumed.**
8. Before every request: `KILL`, expiry, deadline, request budget, byte budget. A request record is durable before the
   request, and a receipt after it.

There is no retry and no reconnect. A lost process leaves an uncertain operation: it stays counted, and `verify` reports
it. In a process with the real transports, an audit hook also refuses any name lookup outside the plan's hosts and any
port other than 443. This hook does not replace the outer network control.

## 4. Capture

One chunk reads at most 20 Gamma pages for the next two hours, freezes the selection, and then reads both books of at most
32 markets.

- **Selection.** Order: cutoff, then numeric market id. One market per event group. An event group that any earlier
  chunk selected, or that the protocol lists as development, is never selected again. The selection is written before the
  first price is requested. No market replaces a refused one.
- **Counts.** Every row has exactly one state: selected, or `INELIGIBLE`, `ID_LAYOUT_UNSUPPORTED`,
  `EVENT_IDENTITY_AMBIGUOUS`, `RULE_TEXT_MISSING`, `LEAD_TOO_SHORT`, `EVENT_GROUP_USED`, `EVENT_GROUP_REPEATED`,
  `NOT_REACHED`. `pagination_complete` is false when the page limit was reached. Completeness of the venue's universe stays
  `UNPROVEN`.
- **Decision instant.** The arrival of the second book of that market. Both books must be at most 30 s old then.
- **Refusals.** A well-formed book that is only too old, empty or one-sided refuses its market only. A transport,
  identity, schema, future-time or crossed-book defect stops the chunk. Earlier valid pairs stay valid; the rest are
  `NOT_OBSERVED`.

**Market channel.** One connection for the positions of one recorded chunk. Per position the result is `NO_SNAPSHOT`,
`SNAPSHOT_ONLY`, `OBSERVED_CONTINUOUS`, `UNNUMBERED` or `GAP`. `OBSERVED_CONTINUOUS` means: a numbered snapshot, then every
change one higher in the same epoch, as received. It does not prove that the source published everything. Therefore
`source_losslessness` is always `UNPROVEN`, and the native continuity gate is always `BLOCKED`.

## 5. Finalized payout

One session handles at most 32 markets after their cutoff. Markets that were asked about least often come first.

1. Chain id is 137. Take one finalized block and use it for every view.
2. The implementation slot of both proxies holds the pinned address. The PositionManager routes module 1 to the pinned
   BinaryModule, and that module names its own id, its manager and resolution chain 0.
3. `hasResult`, then `getResult`: canonical encoding, two weights, sum 1,000,000.
4. The resolution event is searched backwards in windows of 2,000 blocks until the commitment time.
5. Exactly one event with the same weights; a successful receipt with the same log; the block hash is canonical; the block
   time is after the commitment.
6. The finalized block is read again and must be unchanged.

| Verdict | Meaning |
|---|---|
| `FINAL_FULL` | One outcome has the full denominator. This is the only label for scoring. |
| `FINAL_NONBINARY` | A split. It stays in every denominator and is not scored. |
| `UNRESOLVED` | No result at the finalized block |
| `UNSUPPORTED` | Any proof is missing or conflicts. The reason is stated. |

A wrong chain, an unknown contract revision, wrong routing, a removed log or a changed finalized block makes the whole
session `UNSUPPORTED`. A venue `market_resolved` message can only contradict: a conflict removes the label. It is never a
label by itself.

## 6. Study

**Protocol** (`s10-v2-campaign-protocol-v1`): `schema_id source_contract_sha256 orientation selection limits refusals native`.
`native` is the native prospective protocol without `discovery_policy`, because the universe is observed and not declared;
the selection rule is frozen instead. The native validator checks everything else: split, embargo, sample power, size,
cadence and stops. The Hunter rule is refused.

**Orientation.** Outcome index 0 is the event. It takes the native `yes` slot. Index 1 is its exact complement in the
result contract. Display labels keep their own text. A swapped order, an ambiguous label or a foreign position stops the
chunk or journal.

| Journal step | Rule |
|---|---|
| `freeze` | Before the window opens, and only the protocol that the STUDY approval names |
| `witness` | An acceptance record from outside: of the freeze before the window opens, or of the closed holdout |
| `enrol` | The next chunk, in order, each once. Within the native cadence (at most 300 s) after each decision instant. A stopped or uncertain chunk is a counted failure; five end the campaign. |
| `forecast` | One per event, within the same 300 s, from the frozen method. It commits the forecast, the market's own index-0 midpoint and the derived decision. |
| `close` | Target reached, failure limit reached or window over |
| `release` | Only at the one evaluation time: window end, plus longest horizon, plus grace |
| `result` | The native evaluation over every enrolled event, once |

For real evidence, a holdout chunk also needs the freeze witness first. Holdout payouts can only be read after `close`.

**Decision and cost.** The native rule decides. The size is hypothetical and is swept through the observed asks up to the
limit. An exact fee needs a per-share fee that is a multiple of 0.00001 and whole shares per level; then every split into
whole shares costs the same. Otherwise the trade is refused as `FEE_NOT_EXACT` before any outcome is known. An order delay
that is unknown or above zero is refused too. Refused, missing, unfilled and unresolved events stay in every denominator.
No number here is an order or a fill.

**Evidence class.**

| Class | When |
|---|---|
| `TECHNICAL_FIXTURE_MEASUREMENT` | Controlled fixtures. They can never be promoted. |
| `RECORDED_ORIGIN_UNPROVEN` | Real capture without all three outside acceptances (freeze, closed holdout, each forecast) |
| `INDEPENDENTLY_ACCEPTED_AS_RECORDED` | All three exist. This is still not an accepted study. |

**Gates.** The native thresholds are unchanged: at least 200 scored independent groups, or the larger power-derived number;
enrolment fixed before the window at 1/0.90 of that; 90 percent scored; Brier no worse than the market on the same events;
90 percent depth; all costs and exact fees known; and a one-sided 95 percent lower bound of at least 0.01 net USDC per
intended share at adverse 0.01 and 0.03. Two gates are never met by this software: `NATIVE_CONTINUITY` and
`CANONICAL_STUDY_ACCEPTANCE`.

`verify` rebuilds every operation and journal step from the original bytes. It proves consistency. It does not prove who
served the bytes or what the time was.

## 7. Operation plan after merge

Nothing here is started or authorized. Each stage is one finite grant with its own private root.

**Before Stage A5:** the owner confirms access and retention for each source and purpose, names the outer egress control,
and names the merged release.

**Stage A5, development only, before 2026-12-26 00:00 UTC.** Four approvals: DISCOVERY, CAPTURE, CHANNEL, SETTLEMENT.

| Scope | Operations | Requests | Bytes | Seconds |
|---|---|---|---|---|
| DISCOVERY | 2 | 40 (20 each) | 48 MiB (24 each) | 480 (240 each) |
| CAPTURE | 2 | 128 (64 each) | 80 MiB (40 each) | 480 (240 each) |
| CHANNEL | 2 | 2 (1 each) | 16 MiB (8 each) | 600 (300 each) |
| SETTLEMENT | 4 | 1,280 (320 each) | 128 MiB (32 each) | 2,400 (600 each) |

Run chunk 1, channel 1, `verify`. Go on to chunk 2 only if the first chunk has no stop reason, at least 8 of 32 markets are
usable and the mean request time is at most 2 s. After the cutoffs run `settle --development`, and use the measured yield
in `plan`. At most 64 events can come from this stage. They are development evidence.

**Stage A6, the holdout.** Five approvals, one each. It cannot start under the present fee review: the native embargo is at
least 7 days, and the fee review lasts 7 days. It needs a new dated fee review in a reviewed change, development and
selection rows separated by the embargo, an accepted forecast method, and the freeze witness. The budget comes from `plan`.
For 223 events at the single A4 yield of 1 in 3 (a guess from three markets, not a measurement):

| Scope | Operations | Requests | Bytes | Seconds |
|---|---|---|---|---|
| DISCOVERY | 23 | 460 | 552 MiB | 5,520 |
| CAPTURE | 23 | 1,472 | 920 MiB | 5,520 |
| CHANNEL | 2 | 2 | 16 MiB | 600 |
| SETTLEMENT | 16 | 5,120 | 512 MiB | 9,600 |
| STUDY | 1 | 0 | 0 | 0 |

**Throughput.** 84 requests fit 240 s only below 2.85 s each. Archived mean request times were 1.23 s (A2), 3.29 s (A3) and
0.38 s (A4), so a slow day such as A3 ends a full chunk early. Forecasts for the first market of a chunk are due 300 s after
its own second book, and the chunk itself uses part of that time.

## 8. Known limits

- Every public-chain call, the market channel and the two public HTTP sources are untested against real servers here.
- Exact fees exclude every price whose fee needs rounding. This lowers the number of trades; it is frozen before outcomes.
- A settlement of 32 markets can look back about 90 windows of 2,000 blocks, roughly four days at two seconds per block.
  Older results stay `UNSUPPORTED` with `RESOLUTION_EVENT_SEARCH_BUDGET`.
- No accepted forecast producer, native V2 continuity contract or study acceptance exists. No qualification is possible yet.
- Neg-risk, combinatorial and other modules are not supported.

## 9. Second version: from one decision to one verified forecast (S10-CAP-V2-FORECAST-READINESS-01)

Plan `s10-v2-campaign-plan-v2` and protocol `s10-v2-campaign-protocol-v2`. Sections 1 to 8 still hold where this section does
not differ. Version 1 documents, digests and replays do not change. The two versions never mix in one root.

### 9.1 Source admission

`sources [--input rights.json]` prints one row per source. It makes no request and cannot resolve a right.

| Source | Exact host | Use | State now |
|---|---|---|---|
| `GAMMA_MARKETS` | `gamma-api.polymarket.com` | market, rule and fee-schedule pages that select a market | `BLOCKED_RIGHTS`, no owner determination |
| `CLOB_BOOK` | `clob.polymarket.com` | two order books per market at one decision instant | `BLOCKED_RIGHTS`, no owner determination |
| `MARKET_CHANNEL` | `ws-subscriptions-clob.polymarket.com` | one bounded connection per chunk | `BLOCKED_RIGHTS`, no owner determination |
| `POLYGON_RPC` | `polygon.drpc.org` | finalized payout questions | `BLOCKED_RIGHTS`, no owner determination |

Each rights row of a v2 plan has the version 1 fields and also `host`, `use`, `locality` (`OWNER_PRIVATE_STORAGE_ONLY`),
`terms_sha256` (the exact terms that the owner read) and `retain_until`. The retention must cover the campaign. The software
does not delete data when `retain_until` passes; the owner does that.

**One other licensed route: Dune query results** (public pages read on 2026-12-19, `https://docs.dune.com`). It covers trades,
positions, market metadata, resolution fields and hourly prices. It has no order books, no forecasts and no decision instant,
so it cannot replace a capture. Its terms give a limited, revocable licence through its own interface. Storage period and
sharing are not stated. The API needs a trial or a paid plan; the price was not readable. State: `NOT_ADMITTED`.

### 9.2 Reviewed fee policy

The plan holds one `fee_policy` (`s10-v2-fee-policy-v1`): `policy_id documentation formula unit quantum midpoint rates page_sha256
reviewer review_record_sha256 reviewed_at valid_until`.

- The window is `reviewed_at` (included) to `valid_until` (excluded) and at most seven days. There is no separate start date, so
  a review cannot be dated ahead. Nothing renews it.
- The fee inputs of the screener take the policy as an argument. Both the capture time and the evaluation time must be inside the
  window. Its digest is in the plan, the protocol and every chunk record, and offline replay uses only that policy.
- `EXACT_MODELED`, `BOUNDED_MIDPOINT` and `UNKNOWN` stay apart. A rate or category that the review does not name is `UNKNOWN`.
- The reviewer name is recorded, not authenticated.
- The native embargo of at least seven days is independent. A holdout is a new plan and root with a fresh review at its start;
  development rows go into its protocol through `develop`.

### 9.3 Which events can have a forecast

The native P2 forecaster answers "the market resolves YES". This is outcome index 0 only when the source itself labels index 0
`Yes` and index 1 `No`. Two more states exist before any price is read, and both stay counted:

| State | Meaning |
|---|---|
| `PROPOSITION_NOT_INDEX_0_YES` | other labels, or another order. Labels are never renamed. |
| `RULE_NOT_SUPPLIABLE_TO_P2` | the rule is above 3,000 bytes, has a blank 300-character piece, or has text that the native secret check refuses |

### 9.4 The bridge

`tools/alpha/run_v2_forecast_bridge.py` is offline. It has no transport, grant, credential or acceptance writer.

```text
python -B tools/alpha/run_v2_forecast_bridge.py method  --origin RECORDED_CAPTURE
python -B tools/alpha/run_v2_forecast_bridge.py prepare --root ROOT --event event:ID --sources sources.json --out CASE
python -B tools/alpha/run_v2_forecast_bridge.py subject --root ROOT --event event:ID --batch BATCH --registry REGISTRY --specialist-acceptance accepted.json
python -B tools/alpha/run_v2_prospective_campaign.py study --root ROOT --step forecast --input forecasts.json
python -B tools/alpha/run_v2_prospective_campaign.py next  --root ROOT
```

1. `method` gives the digest of the native producer (contract, policy, route, worker). The protocol names it before the window.
2. `prepare` rebuilds the market from the original page bytes. It writes a native point-in-time store, a campaign-local Alpha
   registry, native grounding and the exact P2 case. The case holds the question, the whole rule, "outcome index 0, labeled Yes"
   and the decision instant as cutoff. Every source needs a rights basis that allows sending it to the provider. A source that the
   native check leaves out (for example, seen after the decision) refuses the case.
3. The owner runs `run_hermes_provider_specialists.py` with its own native grant. This command is not started here.
4. Side27 writes the native specialist acceptance. `subject` then prints the digest for the forecast acceptance. That second
   acceptance must come from the reviewer whom the protocol names. This reviewer must not have approved any scope.
5. `study --step forecast` takes `{"forecasts": [{"event_group", "batch", "registry", "specialist_acceptance", "acceptance"}]}`.

Step 5 copies the evidence once into `forecasts/NNNN/`, reads it with the native cold verifier, compares every identity with the
captured event, and derives the whole journal entry: `p0`, method, reference midpoint, measure and source digest. Nobody can type
a probability, digest or cost. A refused attempt stays in the root with its reason. `verify` opens the kept evidence again.

- The probability is the forecaster's own. The falsifier's number is not averaged in.
- The native receipt states the provider cost as `UNKNOWN`. The journal keeps it as missing, so the native cost gate fails.
- Controlled fixtures always stay `FIXTURE_ACCEPTANCE_NOT_INDEPENDENT`.
- Version 1 roots with recorded evidence no longer accept a typed forecast. Their existing journals still replay.
- The report names every enrolled event without a forecast by digest (`missing_forecasts`). It stays in each denominator.

### 9.5 Decision evidence and continuity

Each usable v2 market records both books (raw digest, receipt digest, receipt time, venue time, age at the decision), the skew
between them and the page that selected it. `verify` adds what a connection for that chunk showed: `NOT_OBSERVED`, `UNNUMBERED`,
`GAP`, `STARTED_AFTER_DECISION`, `ENDED_BEFORE_DECISION` or `NUMBERED_SPAN_COVERS_DECISION`. The channel starts after its chunk, so
it normally does not cover the decision. Source completeness stays `UNPROVEN` and the native continuity gate stays `BLOCKED`.

`POINT_IN_TIME_PROPOSAL` proposes a smaller research contract: two fresh books at one instant, instead of a continuous stream.
Its state is `PROPOSED_NOT_ACCEPTED`, and no gate reads it. It needs its own independent review.

### 9.6 Throughput

| Part of the 300 s | Worst case |
|---|---|
| prepare case | 15 s (assumption) |
| native batch, two requests | 180 s (native host limit) |
| independent review | 90 s (assumption) |
| journal | 15 s (assumption) |

Native batches run one after another. Therefore one v2 chunk holds **one** market, not 32. `validate_protocol` refuses more
(`CHUNK_ABOVE_FORECAST_CAPACITY`). `next` prints the next step and the seconds that are left.

`plan ... --prepare-seconds 15 --review-seconds 90 --record-seconds 15` reserves capture, native batches, reviews and settlement
apart. For 223 events with every attempt usable and 0.5 s per request, which is a **scenario and not a forecast**: 223 chunks, 223 owner
grants, 446 provider requests, 223 reviews and about 19 attended hours. No yield of Yes/No markets has been measured.

One settlement session of 32 markets looks back about four days (91 windows). Older results stay unscored.

### 9.7 Open blocker for real use

The native grant binds the exact plan of one batch. That plan exists only after the decision. So the owner would have to check and
type each grant, and the reviewer would have to accept each receipt, inside the same five minutes. The software measures this with
fixtures; people have not shown it. A two-stage native grant, or a longer reviewed decision window, would be a separate protected
change. Until then no real holdout should start.

### 9.8 Plan after merge

Nothing here is started or authorized.

1. The owner records a determination per source. Missing: all four.
2. Stage A5, development only: at most 64 events, before its fee review ends. Measure the yield of Yes/No markets.
3. A rehearsal of one real P2 batch on a development event, with its own native grant, to measure the four parts in 9.6.
4. An independent review of the point-in-time proposal and of the grant timing.
5. Only then Stage A6: a fresh fee review, a new root, the frozen method digest and reviewer, five approvals and the freeze witness.

## 10. Third version: forecast first, price second (S10-CAP-V2-PREDECISION-01)

Plan `s10-v2-campaign-plan-v3`, protocol `s10-v2-campaign-protocol-v3`, journal `s10-v2-campaign-journal-v3`. Fee, rights, producer
and native rules of section 9 stay in force. Versions 1 and 2 keep their documents, digests and replays. Versions never mix in one
root or between one plan and one protocol.

The reason is section 9.7: a native grant binds a plan that exists only after the decision, so grant, batch and review would have to
fit in five minutes. Version 3 changes the order. It does not change a native limit.

### 10.1 The order

| Step | Operation | What it does | What it cannot do |
|---|---|---|---|
| 1 | `reserve` | reads Gamma pages and seals the next markets: identity, rule, terms and cutoff | ask for a book |
| 2 | `study --step reserve` | journals every reserved market; from here each one is in every denominator | leave one out |
| 3 | `prepare-set`, `plans` | native grounding, cases and exact plans at the reservation instant | approve anything |
| 4 | owner and native batch set | one grant and two records per plan, one typed set digest | run here |
| 5 | two independent acceptances | the native receipt acceptance and the forecast acceptance | be written here |
| 6 | `study --step forecast` or `missing` | commits the forecast, or states for good that there is none | be changed afterwards |
| 7 | `decide` | the same market again, then its two books, once | run before every market of step 2 is settled in step 6 |
| 8 | `study --step decide` | the frozen rule on the committed number and the fresh price, within the native 300 s | use a second price |

`next` prints the step that is due and the seconds left. The order of markets is fixed: cutoff, then market id. Forecasts, prices and
results cannot change it.

### 10.2 What the protocol freezes in addition

- `sequencing`: the digest of the order proposal, `forecast_age_seconds` (at most 86,400, the native limit) and `source_age_seconds`.
- The seven workflow times. The worst case of one whole set must fit `forecast_age_seconds` and `limits.min_lead_seconds`
  (`SEQUENCE_DOES_NOT_FIT`), and the reservation must fit one native set (`RESERVATION_ABOVE_SET_CAPACITY`).
- `used_elsewhere`: event groups already used for tuning or in another study. The operator declares them; the software cannot find
  an undeclared one.
- `cost_rule`: `EQUAL_SHARE_PER_STARTED_ATTEMPT`.

Native cadence, cost gate, power, coverage, embargo and study acceptance are unchanged.

### 10.3 Missing, late and changed markets

Every market gets exactly one end state, and all of them stay enrolled. No market is replaced.

| Reason | Meaning |
|---|---|
| `FORECAST_MISSING`, `FORECAST_REFUSED` | stated before the price; the market is still priced once, without a measurement |
| `FORECAST_STALE` | the forecast or its oldest source was too old at the price |
| `TERMS_CHANGED`, `MARKET_NOT_LISTED`, `INELIGIBLE` | the market is not as reserved; no book is asked for |
| `STALE_AT_RECEIPT`, `BOOK_UNUSABLE`, other book states | the one price attempt did not work; it is spent |
| `DECISION_UNCERTAIN`, `DECISION_LATE` | the attempt crashed, or its price was journaled after 300 s |
| `CUTOFF_PASSED`, `WINDOW_CLOSED`, `ADMISSION_EXPIRED`, `STOPPED_CAPTURE_FAILURES` | no attempt can start any more |

A reservation that crashes is a counted failure. The markets it had chosen stay refused.

### 10.4 One native set

```text
python -B tools/alpha/run_v2_prospective_campaign.py reserve --root ROOT --allow-network
python -B tools/alpha/run_v2_prospective_campaign.py study --root ROOT --step reserve
python -B tools/alpha/run_v2_forecast_bridge.py prepare-set --root ROOT --sources sources.json --out SET
python -B tools/alpha/run_v2_forecast_bridge.py plans --root ROOT --prepared SET --pin-root PIN --work-root WORK --selection selection.json --out PLANS
python -B tools/alpha/run_v2_prospective_campaign.py study --root ROOT --step forecast --input forecasts.json
python -B tools/alpha/run_v2_prospective_campaign.py study --root ROOT --step missing
python -B tools/alpha/run_v2_prospective_campaign.py decide --root ROOT --allow-network
python -B tools/alpha/run_v2_prospective_campaign.py study --root ROOT --step decide
```

`sources.json` is `{"events": {"event:ID": {"rights_statement", "sources"}}}`. `plans` writes the native operator plans and one private
`checklist.json`. In that list every field that belongs to the owner is `null`, and the native command refuses a `null`. `status` says
`UNSIGNED_NOTHING_APPROVED`.

How many plans one typed set can hold, worst case: all grants start together (at most 900 s), plans run one after another, and each
admission still needs 300 s. With approval time `a`, batch 180 s and overhead 120 s the number is `1 + (600 - a) // 300`, at most 8.
So it is **2** for `a` up to 300 s, 1 for `a` up to 600 s, and 0 above. The native limit of 8 plans cannot be reached with these limits.

### 10.5 Evidence for an independent review

`review --root ROOT --out FILE` verifies the root and writes a private packet. It keeps three uses apart: development testing,
a prospective point-in-time study, and the canonical native study. It names the subject that a reviewer must accept
(`V2_CAMPAIGN_SEQUENCING_REVIEW`: the proposal text and this exact protocol) and shows, per decision, both book digests, receipt times,
venue times, ages and whatever a connection showed. It states that no lossless stream was shown.

A protocol with recorded evidence refuses its first reservation until both outside records exist: the protocol witness and this review.
Even then native continuity stays `BLOCKED` and the canonical study acceptance stays `MISSING`.

### 10.6 Cost

The native receipt says `UNKNOWN`. The journal takes no figure, not even zero. `cost --input receipt.json` checks one private receipt:
campaign, release, method, provider, period, whole charge, overhead, digests, every user of the same charge, and a reviewer who
approved nothing. It returns two numbers that never mix:

- `evidenced_allocation_usd`: the charge shared equally over all started attempts (completed, failed and refused), plus overhead;
- `conservative_bound_usd`: the whole charge plus overhead.

State `ALLOCATION_PROPOSED_NOT_ACCEPTED`. `native_cost_gate` stays `UNKNOWN`. Missing overhead is unknown, not zero.

### 10.7 What a real run still needs

`checklist [--root ROOT]` lists every outside record as found or missing: four source rights, fee review, egress control, five typed
scope approvals, provider transfer rights per research source, per-plan grant, operator records and rubric, the typed set digest, both
acceptances per receipt, two outside witnesses, native continuity and exact cost. It resolves nothing.

### 10.8 Capacity

```text
python -B tools/alpha/run_v2_prospective_campaign.py plan --events 223 --usable 9 --attempted 10 --seconds-per-request 1 --prepare-seconds 60 --approve-seconds 120 --overhead-seconds 120 --review-seconds 90 --capture-seconds 44 --record-seconds 15
```

This is a **scenario, not a forecast**. It gives 112 reservations, 112 typed sets of at most 2 plans, 223 exact grants, 446 operator
records, 446 provider requests, 446 acceptances, 223 price operations and about 35 attended hours. With one plan per set the same
campaign needs 446 discovery operations and the ceiling is 400, so it does not fit in one plan.

Only fixture time was measured. Times for approval, review and preparation are assumptions. Sources, enough short Yes/No markets, and
people who are present for 35 hours inside one seven-day fee review are not shown. `--usable 9 --attempted 10` is the lowest share that
the native coverage rule allows.

### 10.9 Known limits

- A person who runs the command can withhold a verified forecast and state the market missing. That lowers coverage and is counted,
  but the software cannot prove the motive. Several receipts for one market are possible; only the first committed one counts, and
  each attempt given to the journal is kept.
- Gamma pages contain the venue's own indicative prices in their raw bytes. They are kept as evidence. Selection, case and journal do
  not read them, but a person could.
- Times are local clock times. Nothing proves them to an outsider.
- Reviewer and approver names are recorded text.
- The kept copy of a refused attempt is counted but not opened again by `verify`.

### 10.10 Plan after merge

Nothing here is started or authorized.

1. The owner records a determination per source. Missing: all four.
2. Stage A5, development only: measure the share of usable Yes/No markets.
3. One development rehearsal of a real set with one plan, then two, to measure the seven times.
4. An independent review of the order in 10.1 and of the point-in-time proposal, from the `review` packet.
5. A cost receipt from the provider's own record, and a separate decision whether it can be an exact cost.
6. Only then a holdout: fresh fee review, new root, the embargo of at least seven days, and both outside witnesses.

## 11. Development version: rehearse before any study (S10-CAP-V2-DEVELOPMENT-01)

Plan `s10-v2-development-plan-v1`, protocol `s10-v2-development-protocol-v1`, journal `s10-v2-development-journal-v1`, purpose
`DEVELOPMENT_ONLY_READ_ONLY_REHEARSAL`. Versions 1 to 3, the native study validator and every threshold are unchanged.

The reason is a circle in version 3. Its first recorded reservation needs a frozen holdout protocol, the freeze needs settled
development rows, and those rows need the very workflow that was never rehearsed. This version rehearses the order of section 10 from
an empty root. Its result is a measurement of the workflow. It is never a study result.

### 11.1 What it can and cannot do

| Can | Cannot |
|---|---|
| count three fixed cohorts (`census`, `supply`) | use an outcome or price to choose a market |
| reserve one market, then at most two: three events per root | take a fourth event or replace one |
| run the native set, both acceptances, one price per market | accept a typed probability, shorten a check or sign anything |
| end (`finish`) and then read payouts with `settle --development` | freeze, witness, enrol, close, release or give a result |

`freeze`, `witness`, `enrol`, `close`, `release`, `result`, `develop` and a holdout settlement refuse in such a root. `start` and
`finish` refuse in every other root. The holdout validator refuses the document (`DEVELOPMENT_NEVER_QUALIFIES`). A plan, protocol or
journal entry that is renamed or copied between versions is refused when it is read. A scope approval names the purpose of its plan.

### 11.2 Records before a recorded rehearsal

Source rights, fee review, egress control and the typed scope approvals are the same as in sections 2 and 9. In addition one outside
review is needed before `start`: `V2_DEVELOPMENT_REVIEW`. It names one digest of the exact plan, protocol, method and order.
`review --root ROOT --input PROTOCOL --out FILE` writes the packet with that digest. The reviewer must not be an approver. No holdout
protocol is needed for it. A fixture rehearsal refuses such a review, so a fixture can never look accepted.

### 11.3 Market supply

| Cohort | Cutoff from the start | Two-hour filters |
|---|---|---|
| `UP_TO_2H` | above 0, up to 2 h | 1 |
| `OVER_2H_TO_24H` | above 2 h, up to 24 h | 11 |
| `OVER_24H_TO_7D` | above 24 h, up to 7 days | 72 |

Only the Gamma end-date filter of the older versions is used, one two-hour slice after another. All cohorts of a root count from its
first census, and a census may take at most one hour. `census` reads the next slices, up to the page limit of one operation. A slice
that the page limit cut off is read again from its start by the next operation, unless it fills a whole operation. Such a slice, and one
that failed, is marked incomplete and not read again. `supply` reads the kept pages and counts every row once per cohort:

- rows that are no exact Yes then No market, with an unusable rule, identity or status, or with too little lead, by first reason;
- usable markets and independent event groups, rows and groups that appear in several cohorts;
- delay: none, positive or unknown; fee: exact at every cent, at some cents, only bounded, or unknown;
- complete and incomplete slices. `external_universe_completeness` stays `UNPROVEN`, and the counts are not representative.

A protocol names one cohort before any page is read. Its order is cutoff, then market id, one market per event group. A published delay
is no reason to take another market. A payout that lies outside the one bounded chain search of section 5 (about 6.9 days for three
markets) stays unscored.

### 11.4 Diagnostics of one price

The report shows, for both sides of a priced market at the frozen hypothetical size: best bid and ask, spread, visible depth, whether
it covers the size, the fee span, and the modelled margin per share after 0, 0.01, 0.03 and 0.05 of adverse price. The fee is `EXACT`,
`BOUNDED` by rounding or `UNKNOWN`. Nothing is an order or a fill. The native refusal for a bounded fee or a positive `secondsDelay` is
unchanged, and the cost of a delay is `UNKNOWN`. Evidence for it would have to be numbered changes of both positions, without a gap,
from before the decision to the end of the published delay. A second book read later is not enough. Provider cost stays `UNKNOWN`.

### 11.5 Continuity proposal

The packet holds `s10-v2-decision-continuity-proposal-v1`, a proposed contract for a separate review: a numbered snapshot per position
before the decision, every next number in the same epoch until after it, equality with both REST books, one clock with a stated error.
Any gap, change without a number, epoch change, missed heartbeat or disconnect ends the span, and spans are never joined. The present
tool opens its connection after the decision and cannot show this. Native continuity stays `BLOCKED`.

### 11.6 What a study would need

`power --input FILE` takes `{"workflow", "seconds_per_request", "groups"}` and applies the unchanged native formula (deviation 0.50):

| Target per share | Scored | Enrolled | Sets of two | Operations | Fits 400 operations |
|---|---:|---:|---:|---:|---|
| 0.10 USDC | 200 | 223 | 112 | 335 | yes |
| 0.05 USDC | 967 | 1,075 | 538 | 1,613 | no |
| 0.03 USDC | 3,865 | 4,295 | 2,148 | 6,443 | no; also above the native event maximum |

`groups` is what one look at a cohort showed. With 3 usable groups per two hours, 223 events need 75 looks and 150 hours, which is just
inside one seven-day fee review before any pause. A cohort nobody has measured is `SUPPLY_UNKNOWN`. Two calendar spans come first:
at least seven days between the two development parts and at least seven days of embargo.

Several rehearsals need several roots, each with its own approvals, valid dates and outside review, and with the event groups of all
earlier roots in `used_elsewhere` (the packet lists them). Their rows are not added up here and are not holdout evidence.

### 11.7 Commands of one rehearsal

Nothing here is started or authorized. `R` is `python -B tools/alpha/run_v2_prospective_campaign.py`, `B` is
`python -B tools/alpha/run_v2_forecast_bridge.py`.

```text
R admit --root ROOT --plan plan.json --approval SCOPE.json          five scopes, each digest typed by the owner
R census --root ROOT --cohort COHORT --allow-network                until CENSUS_COMPLETE, per cohort
R supply --root ROOT
R review --root ROOT --input protocol.json --out packet.json        to the independent reviewer
R study --root ROOT --step start --input start.json                 {"protocol", "review"}

R reserve --root ROOT --allow-network                               first one market, in the second round two
R study --root ROOT --step reserve
B prepare-set --root ROOT --sources sources.json --out SET
B plans --root ROOT --prepared SET --pin-root PIN --work-root WORK --selection selection.json --out PLANS
   owner: one grant and two operator records per plan, one typed set digest; then the native batch command
   reviewer: native receipt acceptance, then the forecast acceptance (digest from B subject)
R study --root ROOT --step forecast --input forecasts.json
R study --root ROOT --step missing
R decide --root ROOT --allow-network                                once per market
R study --root ROOT --step decide                                   within 300 seconds

R study --root ROOT --step finish
R settle --root ROOT --development --allow-network                  after the cutoffs
R verify --root ROOT
R review --root ROOT --out final-packet.json
```

`verify` opens every kept refused forecast attempt again. Its counts say which were refused for the same reason, which could be read but
were never journaled (for example late ones), and which cannot be checked because the copy is incomplete.

### 11.8 Known limits

- Every number in the tests is controlled fixture evidence. No venue, chain or provider was asked in this work package.
- All four source determinations, the fee review after 2026-12-26, the outside review and the provider cost are missing.
- One census is one look. It says nothing about other hours or days.
- A long cohort is read slice by slice over several minutes, so rows can change between slices. Changes are counted.
- Reviewer and approver names, and all times, are recorded text without proof.
