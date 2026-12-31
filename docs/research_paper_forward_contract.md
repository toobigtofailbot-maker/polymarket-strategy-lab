# Research-Paper Forward Loop Contract (S10-PAPER-FORWARD-01)

Operator: `tools/alpha/run_paper_forward.py`. Finite, offline, stdlib-only. It turns a frozen research-only plan and an imported, time-ordered candidate file into native WP173 research-paper intents, keeps an append-only hash-chained occurrence ledger, and reconciles the whole funnel with the unchanged native snapshot. It has no execution, live, credential, provider, scheduler or capital authority. Its outputs are simulated research-paper evidence only, never a venue return, edge, qualification or OOS claim.

## Commands

All paths are explicit. The run directory and manager store must be outside the repository (`PATH_INSIDE_REPOSITORY`). A socket guard rejects any network attempt (`NETWORK_ATTEMPTED`).

| Command | Purpose | Writes |
|---|---|---|
| `run --plan P --candidates C --run-dir R --max-decisions N [--choices H] (--replay-events J \| --market-truth-store S.sqlite3) [--max-market-events K] [--finish-time-ns T]` | One finite pass; rerun on the same `R` is the resume path | `R/ledger.jsonl`, `R/paper_store.sqlite3`, `R/report.json` |
| `verify --plan P --run-dir R [--market-truth-store S.sqlite3]` | Cold check of chain, plan hash, gap rule, native snapshot and funnel; with the store also that the journal is the start of its history | nothing |
| `feedback --plan P --run-dir R --feedback-input F --manager-store M [--lifecycle-store L]` | Optional offline PERFORMANCE_UPDATE | only `M` |

Exit codes: 0 means success. 1 is a fail-closed rejection with a stable `reason_code`. 2 is a usage error.

## Input schemas

Prices, sizes, money and fees are decimal strings. JSON floats are rejected, except in the native usage record inside the feedback input.

- **Plan** (`s10-paper-forward-plan-v1`), with keys `frozen_at_ns`, `session_label`, `binding`, `risk_limits`, `rule`, `fee`, `outcome_handling` and `strategy_version_id`:
  - `binding` holds the native `build_research_strategy_binding` arguments. They must use `reserved_evidence_policy` NON_CONFIRMATORY_RESEARCH_PAPER and empty `reserved_evidence_refs`. Cohort = `allowed_market_ids`; the latency, age and fee bps fields are the native binding fields.
  - `risk_limits` holds the native `PaperRiskLimits` fields.
  - `rule` is `{name: FAIR_VALUE_EDGE_V1, min_edge, max_quantity}`.
  - `fee` is either `{basis: CONSERVATIVE_UPPER_BOUND_ESTIMATE, fee_rate, fee_exponent, maker_rebate_bps}` or `{basis: SYNTHETIC_TEST_ONLY}`.
  - `outcome_handling` is `NATIVE_SETTLEMENT_ONLY`.
  - `strategy_version_id` is a string or null.
- **Candidates** (`s10-paper-forward-candidates-v1`) is a list of rows `{occurrence_id, market_id, asset_id, fair_value, source_time_ns, decision_time_ns}`:
  - Rows must be ordered by non-decreasing `decision_time_ns`.
  - `frozen_at_ns` must be earlier than every source time and decision time.
  - Two different occurrences may not share an `(asset_id, decision_time_ns)` pair, because native intent ids are content-derived (`CANDIDATES_OCCURRENCE_COLLISION`).
- **Replay** (`s10-paper-forward-replay-v1`) has `label` set to SYNTHETIC_TEST_ONLY or IMPORTED_UNVERIFIED, and native `PaperMarketEvent` fields with unique lineages and non-decreasing receive time. The alternative source is a WP169 store, read through the native `Wp169ReadOnlyTail` (`mode=ro`) in one bounded read. A read that does not reach the end of the store fails closed with `WP169_READ_INCOMPLETE` before any decision, because otherwise a later decision could use a book that unread earlier events replaced.

Units: prices in USDC per share in [0,1]; quantities in shares; time in ns since the Unix epoch, UTC; `fee_rate_bps` in basis points of fill notional.

## Decision semantics

Each candidate is decided in this order:

1. **Process prior market data.** Process only market events with `receive_time_ns < decision_time_ns`. Events at or after the decision time come later.
2. **Classify the candidate.** The first class that applies wins:
   - `COST_UNKNOWN`: the fee is not a proven bound.
   - `WRONG_SCOPE`: the market is outside the cohort or the decision is outside the binding window.
   - `SOURCE_FUTURE`: `source_time_ns >= decision_time_ns`, or the native market state is already at or after the decision.
   - `SOURCE_GAP`: there is no book, or the book is gapped.
   - `WRONG_SCOPE`: the asset's book belongs to another market.
   - `SOURCE_STALE`: `decision_time_ns - book.receive_time_ns > max_data_age_ns`. This is checked per exact asset, not per feed.
3. **Apply `FAIR_VALUE_EDGE_V1`.** With `fee_bound(p) = p * fee_rate_bps / 1e4`:
   - **No position held:** BUY `max_quantity` if `fair - ask - fee_bound(ask) >= min_edge`.
   - **Position held:** SELL the free held quantity if `bid - fee_bound(bid) - fair >= min_edge`.
   - **Otherwise:** `ABSTAINED_NO_TRADE`.

   The reference price is the touched side for AGGRESSIVE_TAKER. For PASSIVE_MAKER it is the joined own side; the edge is still evaluated against the far side.
4. **Submit.** The intent is submitted through native `PaperEngine.submit`, which applies risk, fills, fees, accounting and settlement unchanged.

**Fee bound:** CONSERVATIVE_UPPER_BOUND_ESTIMATE is accepted only when all of these hold:
- `fee_exponent` is an integer of at least 1;
- `fee_rate` is at least 0;
- both rebates are 0;
- the binding's `fee_rate_bps >= fee_rate * 1e4`.

Then `rate*(p(1-p))^e <= rate*p <= p*bps/1e4` for every p in [0,1]. Anything else gives COST_UNKNOWN for every candidate. Fees are always reported as ESTIMATE, never as exact venue fees.

## The programme of uncertain ideas (version 2, S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01)

A plan of schema `s10-paper-forward-plan-v2` adds `exploration`, and its candidates (`s10-paper-forward-candidates-v2`) add `programme`, `menu_id` and `hypothesis`. Version 1 plans run and
verify exactly as before. A row is `STANDARD` or `EXPLORE`. An uncertain row must carry its whole idea: claim, reason, theme, a range that contains `fair_value`, what speaks for it and
against it, sources with the time since when they were known, exit rule, holding time, what roles said, and `alternative: NO_TRADE`. A missing part makes the file invalid.

| Limit in `exploration` | Allowed | Meaning |
|---|---|---|
| `target_percent`, `upper_percent` | 5 to 20, the second not below the first | share of first-filled entries; the start value is 10 and 20 |
| `window` | 20 to 1000 | the share holds for the whole run and for the last entries |
| `standard_first` | 4 to 100 | so many standard entries come first |
| `thesis_percent`, `aggregate_percent`, `daily_loss_percent` | at most 1, 5 and 2 | of the smaller of start cash and book value; the whole price counts as the possible loss |
| `comparator_percent` | 10 to 50 | menus in which the seed and not the widest range chooses |
| `min_edge`, `seed` | not below 0; 8 to 128 characters | the least edge after cost, and the draw |

- **The share is a limit and no duty.** Before each entry every open uncertain order counts as the next fill and no open standard order does. Without a fitting idea there is no trade, and the
  report names the shortfall. Partial fills belong to one entry; an order that never filled is none.
- **One idea of a menu.** `WIDEST_RANGE` or `SEEDED_COMPARATOR`, with the propensity of every idea in the ledger. Both stand in the `STARTED` entry, before anything is sent, so a crash
  loses neither. A menu is what stands at one moment and is decided once; an idea that comes later takes nothing from it.
- **One asset, one entry.** While an entry of an asset is open or held, neither programme enters it again (`ENTRY_ALREADY_OPEN`, `ASSET_ALREADY_HELD`). An uncertain row only enters; a standard
  row or the settlement ends a position.
- **The day's loss** counts realized results only. The price of open ideas is already limited as if all of it were lost. The theme limit counts open ideas, so after a loss only the day's limit
  holds back a new idea of the same theme.
- **An end without a winner** is no end: the native engine waits for a winner, and so does the idea.
- **Nothing is bypassed.** After these limits the unchanged decision, native risk, fill, fee and settlement follow. An unknown fee, a stale book or a source that was not known before the
  decision gives no trade.
- **Learning.** `--choices` reads the probability map that the research ledger has in use. It changes the estimate, never a limit. It is the map of today, also for an idea with an earlier decision time, so a late run may use a map that such an idea could not know; the
  ledger names map and probability. The report lists every idea with its later end, also those that
  were not traded, and the simulated net of each programme. Its label is `SIMULATED_NOT_EVIDENCE_OF_PROFIT`; none of it qualifies a strategy.
- `verify` works shares, results and ideas out again from the native journal and refuses `EXPLORATION_SHARE_BROKEN` and `PROGRAMME_RECONCILIATION_BLOCKED`. Both sides round to 28 digits in another
  order, so a difference up to 1e-12 is no break.

## One cycle of one portfolio (version 3, S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01)

A plan of schema `s10-paper-forward-plan-v3` is one cycle of the [autonomous paper system](autonomous_paper_system_contract.md), which writes it. Versions 1 and 2 keep their commands, bytes, digests and results.

- **Bound before the decision.** The plan adds the digests of the opening and of the choices, the segment with its opening time, and the assets in play. Choices are `s10-research-choices-v2` with a cutoff before every decision and the ledger row they come from.
  That closes the use of a map of today for an older decision; a version 2 run stays as described above. Source, freeze and decision follow each other strictly.
- **A portfolio that goes on.** The store opens with `PaperEngine.create_continued` from the closing state of the sealed store before it: cash, positions with cost, realized and daily result, no open order. Marks, books and gaps do not go along, so a held asset
  without a new book has no value. Shares, open ideas and loss limits count over all stores as in one.
- **Fewer events, same result.** After the gap rule only the events that a decision, arrival, markout, settlement or mark can see are given to the engine, with five levels of each side. Orders, risk answers, fills, fees, cash and settlements equal those of the full feed;
  equity between marks is not known.
- **Rows** come in pairs for Yes and No, and the book at the decision chooses one side (`OTHER_SIDE_CHOSEN` for the other). A held asset gets one exit row in each cycle; `HORIZON_REACHED` sells at each bid above the fee, whatever map is in use.

### Version 4: one judgement before anything is sent (S10-XL-FINAL-PAPER-ACTIVATION-03)

A plan of schema `s10-paper-forward-plan-v4` adds `policy` and names the exact fee rate and least order of every market. The rules and their reasons are in section 12 of the [autonomous paper contract](autonomous_paper_system_contract.md). Versions 1 to 3 keep their commands, bytes, digests and results.

- Rows add `width` and `review`. The ledger adds `JUDGED`, one for each run and before the first `STARTED`, and `RESERVED`, one for each place of the bootstrap and before its order.
- The opening is `s10-paper-forward-opening-v2` with the state of the bootstrap. A version 4 run may follow one of version 3; the other way is refused, because the used places would be lost.
- `verify` builds the books of the decision again from the native journal, judges again and refuses a difference with `JUDGEMENT_CHANGED`.
- A binding with exact rates belongs to orders that take from the book, and no rate may lie above the flat bound that the order sets aside.

## Books that nobody can trade on (S10-CAP-PAPER-BOOK-GAP-CLOSURE-01)

A recorded book may have an empty side or be crossed or locked, also for a moment inside one frame. The paper engine takes no such book. The rule `s10-paper-book-gap-v1` stands between the source and
the unchanged engine and gives the engine a native gap of that asset instead. The full table of states is in the frozen prompt of the package; this section says what an operator must know.

| Book row | Effect |
|---|---|
| Usable: exactly what native validation takes, without a winner | passes unchanged |
| `EMPTY_BOOK`, `EMPTY_BID`, `EMPTY_ASK`, `CROSSED`, `LOCKED` | `GAP_OPEN` of the asset with that reason, the times of the row and its levels as witness |
| Corrupt: a price outside 0 to 1, a size of 0 or less, a side out of order, no asset, another market than before, a winner, the same lineage at the same time | the run refuses with `MARKET_EVENT_INVALID` before any decision starts |

- **A gap ends only with a new trusted book.** After an empty side the next usable book is enough, also one after a price change. After a crossed or locked book, or a gap of the source, only a whole
  book is trusted (`AWAITING_SNAPSHOT`). A gap of the source ends only with its own heal and a trusted book received at that same moment. A heal without such a book is held (`HEAL_HELD`) until the next
  trusted book: a whole one, or a price change if a whole book already came during the gap. A good-looking book alone never ends a gap of the source.
- **In a gap** the asset has no mark, no intent, no fill and no markout. The decision is `SOURCE_GAP` with reason `GAPPED_BOOK`, also when no usable book ever came. An order that waited or arrives in
  the gap ends as `MARKET_STATE_UNAVAILABLE`, or by its own expiry or the resolution of the market if that comes first. An order that was sent before the gap and arrives at or after its end may fill from the new book, never from the old one.
- **A held position** stays held without a price: unrealized is `UNKNOWN`, and native risk denies every new order, also in other assets, until each held position has a price again. A resolution settles it.
- **Added events** have the lineage `book-gap-v1:<NAME>:<SNAPSHOT or CHANGE>:<lineage of the source row>`. They can be turned back into the source rows. No source row is dropped, and none is changed in its store.
- **A new run directory is needed.** `PLAN_FROZEN` names the rule in `gap_rule`. An earlier directory verifies with the same report as before, and `run` refuses it with `NEW_RUN_DIRECTORY_REQUIRED`.
- **Refusals use up no decision.** The whole new source is checked before `RUN_INVOKED`. A changed or shorter history (`WP169_HISTORY_CHANGED`) is reported before corrupt
  new rows; a corrupt row inside the part that the journal already holds gives `MARKET_EVENT_INVALID`. A gap row read before an observation of its time gives `WP169_READ_INCOMPLETE`, before one of an
  earlier time `MARKET_EVENT_ORDER_INVALID`; the recorder was in the middle of a write and the next run reads it again. A corrupt row or a true repeat refuses each time; the way out is a new plan over a new store.
- **What `verify` can show.** It applies the rule again to the source rows inside the journal and refuses a difference with `GAP_RULE_INVALID`. Without the source it cannot see that a whole source row was
  exchanged or removed by someone who also computed every hash again. For a WP169 run, `verify --market-truth-store S.sqlite3` compares with the store too. Someone who removes the `gap_rule` key and computes
  every hash again makes a directory without added events look like an earlier one; its report then only lacks `market_gaps`.
- **`market_gaps` in the report** holds the rule, the added `GAP_OPEN` events by reason, the number of source gaps, the assets that are gapped now and the held positions without a price. They are counts and
  never a result.

## Ledger, funnel and restart

`ledger.jsonl` is append-only. Each line is canonical JSON `{seq, prev, kind, body, hash}`, with `hash = sha256(canonical(seq, prev, kind, body))`, and each line is flushed with fsync. The entry kinds are:

| Kind | Content |
|---|---|
| `PLAN_FROZEN` | Always first. Holds the plan byte SHA-256, session id, `gap_rule` and `plan_evidence_class` LOCAL_RUN_ORDER. This proves local run order only, not preregistration or prospective/OOS status. |
| `RUN_INVOKED` | Candidate byte SHA-256, labelled IMPORTED_UNVERIFIED_SIGNAL; market source |
| `STARTED` | Written before any engine call for one unique occurrence |
| `TERMINAL` | One immutable terminal per started occurrence |
| `DUPLICATE_SUPPRESSED` | A repeated row of a claimed occurrence. It has no STARTED and no submit, and records whether the content matches. |
| `JUDGED`, `RESERVED` | Version 4 only: the judgement of all rows, and a used place of the bootstrap |
| `RUN_FINISHED` | Snapshot id and paper head |

The terminal classes are:
- **No-trade classes:** `ABSTAINED_NO_TRADE`, `SOURCE_FUTURE`, `SOURCE_STALE`, `SOURCE_GAP`, `WRONG_SCOPE`, `COST_UNKNOWN`.
- **`ATTEMPTED_INTENT`:** the submission outcome only. It records the native `intent_id` and `order_id`, `risk_permitted`, and `initial_status`. `initial_status` is OPEN or REJECTED, taken from the native risk decision, so it is identical on the fresh and recovery paths. It deliberately does not capture a fill that native `submit` might apply immediately; later fills appear only in the as-of order state.
- **`RECOVERED`:** a committed native intent found after a crash. It is bound once and never resubmitted.
- **`INTERRUPTED_OR_UNKNOWN`:** STARTED with no committed native intent. It is never retried under a new identity.

**Order state as of the snapshot cutoff** is derived at report and verify time from the verified native PaperStore:
- `OPEN` and `PARTIALLY_FILLED` are nonterminal.
- `REJECTED`, `FILLED`, `CANCELLED` and `EXPIRED` are closed.
- `not_filled_count` and `not_filled_quantity` are observations, never terminals.

Past terminals are never rewritten.

**Reconciliation:** every report requires all of the following, otherwise `FUNNEL_RECONCILIATION_BLOCKED`:
- `raw_candidate_rows = unique_occurrences + suppressed_duplicate_rows`;
- `unique_occurrences = count(STARTED) = count(terminals)`;
- ATTEMPTED_INTENT + RECOVERED = native `intent_count`, with the intents equal to the native orders;
- the number of `risk_permitted=false` terminals = native `risk_deny_count`;
- the per-status counts sum to `order_count`, and the closed counts equal native `closed_order_state_counts`.

A row is identified by `(candidates_sha256, row_index)`. Re-reading the same file adds nothing. `RUN_FINISHED` records `input_file_rows` and `input_rows_not_reached`, the rows a `--max-decisions` bound left for a later run. Rows not yet reached are outside the funnel denominator. Market events already applied are skipped: for a WP169 store the journal must be the exact start of the mapped store, for a replay file they are known by their lineage.

**Resume checks:**
- On resume, the chain and plan hash must match, and the paper session must be the ledger's own.
- After a clean `RUN_FINISHED`, the store head must equal the recorded head (`PAPER_STORE_FOREIGN`).
- After a crash, every native journal event past the last head recorded in the ledger must come from this run: a market event whose lineage, or for an added event the lineage of its source row, is in the current source, or the pending order of an open occurrence. Control changes and manual or kill cancellations count as foreign (`PAPER_STORE_FOREIGN`). Over a WP169 store a market event that the store never held is a changed history (`WP169_HISTORY_CHANGED`).
- A writer changing the store during a run trips the native stale-writer guard (`STALE_PAPER_STATE`).
- Known residuals of the post-crash check: a deliberate writer that reproduces an open occurrence's market, asset and decision time, or that only advances time, is not distinguished; neither is an operator-edited replay file that adds a foreign writer's lineage. Both need control of the operator's own directory or inputs.
- A torn last ledger line, or a crash between creating the paper store and writing `PLAN_FROZEN`, fails closed (`LEDGER_TAMPERED` or `PAPER_STORE_FOREIGN`). Such a run directory is abandoned, and a new run directory is required.

## Closure, feedback and report

**Closure:** P&L is realized natively by SELL fills and winner-bearing resolutions.
- Winners are labelled WP169_ACCEPTED_OBSERVATION only when they come from the WP169 hash-bound path. Replay winners are IMPORTED_UNVERIFIED_RESOLUTION.
- A null winner stays pending.
- Held positions are listed as UNSETTLED_RESOLUTION_PENDING or UNSETTLED_OPEN.
- Missing marks report unrealized P&L as `UNKNOWN`, never 0.
- `all_positions_closed` is derived from positions, never from `resolution_pending_count`.

**Feedback:** native `run_paper_performance_update` is called only when all of these hold:
- the plan names a `strategy_version_id`;
- a lifecycle store is given;
- that version exists and lists the binding `candidate_id` in `evidence_refs`.

Otherwise the result is `FEEDBACK_PENDING_NO_MATCHING_LIFECYCLE` with zero backend calls. The backend is the existing `_EchoDraftBackend` (a FakeHermesBackend) answering with the operator's fixed offline draft. Any native rejection, such as `BACKEND_NOT_OFFLINE`, `CUTOFF_NOT_ADVANCED` or `BINDING_STRATEGY_MISMATCH`, is returned unchanged. The paper store and lifecycle bytes are not written. Hermes output cannot change the plan, the binding or any privilege.

**Report labels:**
- `signal`: IMPORTED_UNVERIFIED_SIGNAL.
- `market_source`: SYNTHETIC_TEST_ONLY, IMPORTED_UNVERIFIED_MARKET_EVENTS or WP169_ACCEPTED_OBSERVATION.
- `fills`: SIMULATED_PAPER_FILL.
- `fee`: ESTIMATE, SYNTHETIC_TEST_ONLY or COST_UNKNOWN.
- `plan_evidence_class`: LOCAL_RUN_ORDER.
- `resolution`: WP169_ACCEPTED_OBSERVATION or IMPORTED_UNVERIFIED_RESOLUTION.

The report also carries the funnel counts and as-of order counts; the realized, unrealized and pending outcomes; authority flags (research-paper only, zero capital, no live, execution or Hermes authority); and claims flags that are all false.

## Limits

- No real source capture.
- No venue fee-config acquisition. The fee scenario is operator-supplied.
- No authentic settlement witness beyond the WP169 path.
- No recurring operation of its own. Repeated cycles belong to the autonomous paper system.
- Market source kind is fixed per run directory.
- The WP169 store is read whole, in passes of at most 10000 rows. `--max-market-events` (1000, at most 5000000) limits the events that this run did not apply before; more than that refuses with `WP169_READ_INCOMPLETE`
  before any decision. A store whose receive times go back refuses with `WP169_TIMES_GO_BACK`; the way out is a new plan over a new store.
- The gap rule is proven on fixtures only. How often real stores hold such books, and how much trading time gaps cost, is UNKNOWN.
- A gap of the source that is never healed, such as after a restart of the recorder, keeps its asset without trades until a later gap of that asset
  heals together with its book, else for the life of that store. The way out is a new plan over a new store.
- `LiveStoreRuntime` does not use the rule.
- One run at a time writes a run directory. A second one ends at once with `RUN_DIRECTORY_BUSY` and changes nothing, also a tick beside a long run by hand; the next tick goes on.
- The cost of a run grows with its whole journal. Measure it on the host; when a tick no longer ends in its 900 seconds, freeze a new plan over a new store.

See `docs/deferred_items_log.md`, section S10-PAPER-FORWARD-01. The successor S10-PAPER-FORWARD-RUN-01 needs separate owner authority.
