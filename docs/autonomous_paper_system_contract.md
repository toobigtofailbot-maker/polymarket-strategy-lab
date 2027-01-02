# Autonomous Paper System Contract (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01)

This is the one home of the system that runs paper cycles without a person: its record, its three services, its files and its limits. Rules of parts it uses stay where they are:
[paper forward](research_paper_forward_contract.md) (plan versions 3 and 4), [conversation](control_center_chat_contract.md), [specialists](hermes_delegated_specialists_contract.md),
[public feed](public_market_truth_realtime_data_plane_contract.md). The steps of the owner on the host are in [the runbook](../tools/deployment/README.md).

## 1. Posture

It reads public pages, asks roles, decides, simulates orders, settles and learns, with virtual money only. `PAPER_ONLY` is the only mode that its record knows. It has no way to a wallet, a key, a venue order, the execution
gateway, Gate C or a live transport, and it never changes a limit, a prompt, code or its own record. LIVE DISABLED, `PRODUCTION_METHODS` empty. Every result is `NON_CONFIRMATORY_RESEARCH_PAPER` with simulated fills.

Three states, never mixed. **Software complete**: the tests of section 10 pass on made data. **Running**: the owner carried out the runbook and the status is fresh. **Enough evidence of performance**: a separate study decides that.
This package reaches the first only.

| Part | Where |
|---|---|
| Rules without file, process or network | `src/research_runtime/autonomous_paper.py`; the paper policy in `src/research_runtime/paper_policy.py` |
| Services and commands | `tools/deployment/run_autonomous_paper.py` |
| Units | `tools/deployment/systemd/polymarket-autonomous-{collect,step,models}.service`; `polymarket-paper-{check,backup}` as service and timer |
| Work of a cycle | `tools/alpha/run_paper_forward.py`, plan version 3 or 4, on the native paper engine |
| One allowance | `src/research_runtime/hermes_controlled_runtime/reasoning_policy.py` |
| Derived grants | `src/research_runtime/hermes_controlled_runtime/oauth_plan_stage_b.py` |

## 2. The standing record

One file, `/etc/polymarket/autonomous-paper/authorization.json`, schema `s10-paper-standing-authorization-v2`; version 1, without a policy, is still read and its cycles stay as they were. Every part that reads the record takes exactly these two versions, also the custody process of the model route (S10-PAPER-RECORD-V2-CUSTODY-01). Without it nothing starts; the default is off. The code holds the closed list of fields and the range of each number.

- **Trust.** Folder and file belong to root, the file is regular, has one link, and group and others cannot write. `authorize` installs it only for root, at a terminal, after the owner typed the SHA-256 of the exact bytes. It names one
  release and one host. `template` prints it with empty owner values and grants nothing. No service writes it.
- **Ends.** `stop` is a mark that only root takes away with `resume`. `revoke` ends this record for ever. After `entries_until` there is no new entry and no model campaign; exits and settlement go on. After `valid_until`, at most 31 days,
  nothing starts. At an end the open segment is sealed at once and its frozen cycle is worked out up to that seal: `step` waits at most five minutes for it, and a start after the end
  does only what a crash left open. Held positions are shown as `HELD_UNMANAGED`.
- **No valid record.** Each service then ends normally with `NOT_ALLOWED` and the reason, so systemd does not start it again. `ENDED` means that a record was there and is over. While stopped, a service waits and looks every ten seconds.
- **Policy.** Version 2 signs the paper policy of section 12. Numbers that stand in two places must be equal (`POLICY_NOT_AS_IN_THE_PAPER_PART`). After it a record without a policy is refused as `POLICY_TAKEN_AWAY`, because what the bootstrap has used would be forgotten.
- **Children.** Work under the record carries a derived receipt: digest of the record, kind, ordinal used once, narrower bounds, `DERIVED_FROM_STANDING_AUTHORIZATION`. It never says that the owner typed or saw it. Who uses it checks it again.

## 3. The three services

| Service | Reads and does | Network | Private folders |
|---|---|---|---|
| `collect` | catalogue pages, one stream for each segment, one answer for each source need | public addresses only | none |
| `step` | freezes, works out and closes cycles, makes tasks, writes journal and status | none | none |
| `models` | one role pair or one question of the owner at a time | the one approved provider host | custody and quota folder |

They exchange files only. Each has one exclusive lock; a second process ends with `ALREADY_RUNNING`. No text of a model reaches a process, a path or a command.

The work folder of `models` is the private `/tmp` of its unit. A folder whose path contains a private name, such as the home of the account, is refused before a task is begun: the tasks go back unasked. When the runtime refuses with a list of closed codes, the result keeps the class and the journal of the service the codes.
A book with an empty side is accepted when the venue names 0 as best bid or 1 as best ask for it; for the paper engine it stays a gap of that asset.
A message may carry several changes of one book. Each names the best prices after all of them, so they are compared at the last one, and what an earlier change names is not compared; every other rule holds at each change. A message that fails is a gap and leaves no level behind in the book of the collector; the paper reader sees its changes and then the gap, as before.

**State** is `/var/lib/polymarket/autonomous_paper`: `collect/segments/`, `cycles/`, `tasks/`, `results/`, the journal that only `step` writes, `status.json`. Files are written whole, the journal is a chain of digests. After a crash or restart each
service goes on from seals, journal and stores, and nothing is done twice. A cut or changed file, a full disk or a clock that goes back stops the part it concerns, with its code; nothing is repaired by itself.

## 4. Public feed

- **A segment** is one new WP169 store over 300 to 3600 seconds, closed by one seal that names the digest of the store, of its selection and of the seal before. A crash seals it as `INTERRUPTED`. A stream on which nobody spoke at the end is
  sealed as `STREAM_LOST`, never as a full segment, and the next one waits longer.
- **Topics** ask for facts. A record whose topic asks for a lead, such as a headline, is refused (`TOPIC_ASKS_FOR_A_LEAD_ONLY`): a lead is never delivered, so no market of it could ever be forecast.
- **Pages.** The list is read from `/markets/keyset` with the cursor of the source, open markets only, with an end between the two hours of the record. The record may name up to eight tags of the source (`tag_ids`); then only their lists are read, one after the other, and a market must still fit a topic rule. On 2026-12-29 the tags 159 (Fed) and 100448 (ECB) held 61 fitting markets on two pages, while 157 pages of the whole list had not reached its end. One round keeps its two ends and goes on in the next segment. A place that the source refuses is dropped and the list
  starts again. The older address refuses every offset above 2000 since 2026, so a round could not get past it.
- **Single markets.** A held or waiting market is read from the same address by its number, because the page of one market gives no event since 2026, and a market without its event is refused. The page of one market is read for held and ended ones, whose end only it proves.
- **Choice of markets.** Fixed rules: held positions, valid signals, longest waiting, then a turn by digest. Each market that was read is counted with its reason. Read pages are not all pages, and the status never says so.
- **Fees.** Captured fee facts must lie under the owner's bound at every price step. Missing facts give `FEE_UNKNOWN`, never zero.
- **Before the selection.** A new segment has a folder before its markets are chosen. In that time the step service makes no role task (`NEEDS_FACTS_FOR_BOTH_ROLES`) and goes on.
- **Ends.** Only raw bytes of a sealed page with closed, resolved and prices of exactly one and zero settle a market. A market with `version` `v2` says resolved in `resolutionStatus`, every other one in `umaResolutionStatus`; the field of the other version counts for nothing. This needs no stream. Two different winners stop as `RESOLUTION_CONFLICT`.
- **Refusals.** HTTP 451, or 403 of the catalogue twice, stop the collector as `SOURCE_REFUSED` until the owner resumes. Other failures wait 1, 2, 4 up to 15 minutes.
- **Totals.** The merged store counts all its rows for each frame. The collector keeps the same totals itself, because it is the only writer; a test compares both.
- **Room.** Nothing is deleted. At the limit of bytes or days the oldest finished stores are packed with gzip: the packed file is written, read back and compared with the digest of the seal, and only then does the first form go. What fails on the way stays as it was. When packing is not enough, collection waits as `STORAGE_LIMIT` and cycles, exits and ends go on. A store that an earlier release removed stays named as removed.
- **Official rates.** Two more public pages give the target range of the Fed (`fed_target_range`) and the three rates of the ECB (`ecb_key_rates`) with their day. Only the newest row of the table counts; another form of it gives nothing, never an older rate. A role gets the one unbroken piece of the page around the table, byte for byte.

## 5. A cycle

One segment is one cycle and one paper store. `step` freezes plan, candidates, choices and opening while the segment is open, before the decision time; a cycle that would be named in the journal later is kept aside and frozen anew. What a decision uses is older than the decision, or the run refuses. The result is worked out
**after** the segment is sealed; so it is known some minutes later, and the page names both times.

- **Candidates** come only from two accepted answers of FORECASTER and FALSIFIER over the current rule text, inside their validity, without an open question. Yes and No are frozen together, and the book at the decision chooses one.
  Without a signal there is no row and a counted reason.
- **One portfolio.** Each store opens from the exact closing state of the one before. Cash, cost, positions, results, shares and loss limits go on. Once a cycle stands, `INITIAL_CASH_CHANGED` refuses another start sum; that needs a new state folder.
- **Every position has an end**: the value of a valid signal, the end of its holding time, `entries_until`, or the end of its market. An exit that native risk refuses is `EXIT_REFUSED_BY_RISK` and is asked again. An exit is an order: a new
  record with a smaller `max_single_order_notional` can refuse the sale of a larger position.
- **Limits** of the engine, the share of uncertain ideas and their loss limits are the native ones, plus the numbers of open entries for each theme, each topic and in all. No rule makes a trade happen.
- **Between marks** (every 60 seconds, and at decision, arrival and markout) equity and drawdown are not known.

## 6. One allowance

Roles and conversation claim from one ledger before anything is sent. A claim counts in full for its five-hour and seven-day window plus 1800 seconds each, whatever came of it. The conversation has its own headroom, and the record names campaigns and turns
for each day. A usage limit stops all lanes for five hours, the second for 24, the third until a new record; 403 until a new record; 503 for 15 minutes, three in a row for six hours. These are waits of this system, no reading of the
provider. There is no repeat, other model, other account or paid API. What the account used elsewhere, its cost and what is left are `UNKNOWN`.

The charge in `policy.json` must be an upper bound for one role plan and for two full turns of the conversation, because a turn counts half a plan while its native limits are larger. The software cannot check that.

Whether a plan may be used without a person is **not** stated by the provider documents that were read. The record needs the owner's own statement that it may; the software does not presume it.

## 7. Roles

Nine roles in the five merged pairs, asked on demand. The step service coordinates, and each answer has a reader or it is not asked:

| Pair | Asked when | What a later step does with it |
|---|---|---|
| SCOUT, RESEARCHER | at least two markets wait | order of the next forecasts; claims and one question for the forecast |
| FORECASTER, FALSIFIER | a waiting market has an admitted source; once more when a forecast stands far from the market | the signal, or abstention with its reason; the second look of section 12 |
| RELATIONS, WALLET | two linked markets | two themes share one limit from then on. No wallet facts are collected here, so WALLET answers INSUFFICIENT |
| EXECUTION, LEARNING | a native paper receipt exists | notes for the last pair |
| IMPROVEMENT, IMPROVEMENT_REVIEWER | something failed | one proposed lesson, shown to the owner. It changes nothing |

ROLES_DISAGREE, an open question, a contradiction that stays, or a missing answer mean that no entry is made. A role that was not asked is never shown as active, and each skip has its reason.

## 8. Learning

- When a market ends, every signal of it gets a label, also without an entry. No clear winner is CENSORED, an open one has none.
- The merged rules `research_adaptation.due` may give another probability map. It counts for **later** cycles only and can be taken back by them. The raw forecast stays.
- A topic with at least five closed entries and a net loss over all and over the later half is QUARANTINED for seven days, then RETEST as an uncertain idea. Entries count for the retest when they **close** after it began.
- Each decision names map, topic state and cutoff, and `verify` works them out again. Learning never changes a limit, share, source, role, prompt, code or the record.

## 9. Status, page and commands

`step` writes `status.json`, schema `s10-autonomous-paper-status-v2`, at least every minute. The Control Center reads it with the existing option `--research-status` and route `/api/ops/research-loop`, by its schema; a status of the research tick is
read as before.

**The account on the page.** Overview and Paper Operations follow the paper system from cycle to cycle. The journal, checked row by row, names the last closed cycle; its report, plan, opening and store must have the digests and the head that
journal and report name. The time of a file decides nothing. If one of them differs, Overview and Paper Operations show no amount, also not that of an earlier cycle; Operations still shows the figures of the status file, named as recorded and not verified. Of earlier cycles the history shows what the chained journal recorded; only the last one is compared with its report and store. A cycle that still runs is named and never read. The fixed store of `--paper-store` is read as before
and wins when both are given. `/api/health` holds the state as `paper_system`: `WAITING_FOR_RECORD`, `CONFIGURED`, `IDLE`, `RUNNING`, `PAUSED`, `REFUSED`, `STOPPED`, `ENDED`, `STALE` or `FAILED`, and for the account `EMPTY`, `CLOSED_CYCLE`,
`HISTORICAL` or `FAILED`. Amounts of a stopped, ended or old system are `HISTORICAL`. Fees and the curve inside a store cover one cycle; the status adds up the fees of all cycles, and the history has one row for each.

| Condition | Meaning |
|---|---|
| `NO_RECORD` | nothing is allowed |
| `ACTIVE`, `EXITS_ONLY` | record valid, step and collector work |
| `DEGRADED` | step or collector is refused, late or unknown, or the last stream was lost |
| `STOPPED`, `ENDED` | the owner stopped, or the record is over |
| `STALE` | the file is older than 180 seconds, whatever it says |

Each part has state, reason, last and next time and one label: `REAL_PUBLIC_DATA`, `SIMULATED_EXECUTION`, `FIXTURE`, `STALE` or `UNKNOWN`. A synthetic source or provider is `FIXTURE` everywhere. A missing number is `UNKNOWN`, never zero.

The status also holds the policy in use, the last check and the store: bytes used, allowed and free, and how many segments are packed. The page shows them, warns below the 70 GiB that a new version needs, and names an ended lifecycle policy, an ended reservation and gateway events `HISTORICAL` with their time. The paper system uses no gateway, so a missing or disabled one is no failure.

Commands: `template`, `authorize`, `resume`, `revoke` (root), `stop`, `status`, `verify`, `check`, and the three services. `verify` writes nothing and works out seals, journal, stores, openings, choices and claims again from the first row; a packed store is unpacked for it.

`check` is the same for the timer. It keeps its answer in `verified.json` and builds on it: the chain of the whole journal and every seal are read each time, rows and stores only when they are new. Everything is worked out again after seven days, for a new release, after a refusal and when the answer does not fit the journal. So a change inside an old store is found by the next full check, not by the next short one. The file is a memory of the check and no authority; `verify` never reads it.

**Samples.** `polymarket-host-telemetry` writes one line each minute to `telemetry/host.jsonl` and goes on after a boot. Under `paper` it holds boot, monotonic time, state, restarts and start of the three services, record, cycles, feed, last check and free bytes. What cannot be read is null. No amount, market or forecast is in it.

**Daily backup.** `runtime_baseline.py backup-daily` makes one backup a day, reads it again and keeps two. No backup of the program holds `owner_private`, so the sign-in of the provider is never copied; after a restore the owner signs in again and puts back the same selection file, or signs a new record. A folder or file that the unit may not read makes it fail and is never left out in silence. A file that did not change is shared with the daily backup before it by a hard link, so two backups are no second copy against a broken disk. No live file is ever linked: the reader of the market store refuses a store with a second name, and a link would stop the cycles and the check. So each store that still stands unpacked is on the disk twice. The services go on during a backup. A database that nobody writes is copied byte for byte, because the receipts of the model answers seal such files by digest; only one that is being written is copied by SQLite itself, and its journal or log is not put beside that copy. When a kill left a half-written change that nobody has taken back yet, it is taken back in the copy and never in the live state. A database that cannot be read stops the backup with `BACKUP_DATABASE_NOT_READABLE` and its name. The journal is copied first and names everything else, and a store that is packed meanwhile is taken in its packed form; a sealed store that is in neither form stops the backup with `BACKUP_STORE_LOST`. A restored state passes `verify` and can go on from there. Only names of `daily-` and a day of eight digits are its own; every other name belongs to a person and is never touched. An older backup of its own goes only when a kept one proves each file: the same bytes, or the start of a file that only grows. Three exceptions: the status files that the services write anew all the time (`REWRITTEN` in code) are dropped; the unfinished store of a segment that was still open goes when a kept backup has the sealed one; any other file without proof is first moved to `backups/saved/<backup>/`, which the program never empties. Each run tells the bytes it moved. Every run reads each of its backups and every file below `saved/` again, also when nothing is old enough to go: size, digest, no symlink, nothing unknown, nothing missing. The saved files of a backup have a manifest of their own beside them, because they are the only copies. When one thing is wrong, the unit fails with `RETENTION_BLOCKED` and the name, and nothing goes; it fails each day until a person has taken the named folder out or repaired it. A backup is built as `.making-<name>` and gets its name when its manifest stands. One that goes is first renamed to `.removing-<name>` and loses its manifest last. When its removal was cut off, the next run proves what is left against the backups of that day before it ends the removal. When the backup of today has lost its manifest, it is set aside as `no-manifest-<name>` and made again; an older one without a manifest counts as damaged. The run of a cycle that the copied journal does not call finished is left out (`open_cycles_without_run`), and the step service works it out again after a restore, also when only the packed store is there. A restore sets the whole history back to the copied journal, so an attempt of the bootstrap that was under way is made again there and is not counted twice.

## 10. Tests

| What | Test |
|---|---|
| Record, ends, segments, choice, settlement, candidates, roles, learning, crashes, whole runs | `tests/deployment/test_autonomous_paper.py` |
| Plan versions 3 and 4, thinned feed, shares over stores | `tests/tools/alpha/test_paper_forward.py` |
| Guard, shrinkage, bootstrap, knobs, promotion and rollback | `tests/research_runtime/test_paper_policy.py` |
| Allowance and pauses | `tests/research_runtime/hermes_controlled_runtime/test_reasoning_policy.py` |
| No live import, order, wallet or signing | `tests/test_architecture_boundaries.py` |
| Units and runbook | `tests/deployment/test_runtime_baseline.py` |

The parts that need the pinned Hermes and those that need Linux file rights skip elsewhere with their reason.

## 11. Limits

- The tests prove it on made pages, streams and answers. On 2026-12-29 a bounded technical trial read real public pages, books and the stream on the host, in a folder of its own and marked FIXTURE: two rounds of 50 pages, segments of 300 seconds, one empty closed cycle, and one cycle with made signals that ended in two simulated fills. It had no record, account or model and is no evidence for a forecast or a result.
- A simulated fill at recorded depth is no proof that an order would have filled. At most five levels of a side are used.
- Terms of the market source, fees, entitlement and the visible model are statements of the owner.
- A new start of the collector after a crash loses the rest of that segment.
- Measured in a container on a workstation, with made rows: the collector writes one frame of two changes in 1.4 ms, at each size of the segment, so about 700 frames a second. A segment of 180000 rows is read and thinned in 55 seconds with 1.5 GB.
  The host is not measured. A stream that is faster for long is read late; its rows then carry the later time of reading, and their age is counted from it. The time of the venue stands beside it in each row.

## 12. The paper policy (S10-XL-FINAL-PAPER-ACTIVATION-03)

It counts only under a record of version 2. All numbers are signed proposals for paper and no measured optimum. The owner may make the bootstrap tighter, never wider, and may sign other first values inside the closed ranges; the risk engine and every limit of the record stay above it.

**Order of a judgement.** At the decision all rows are judged once and written to the ledger as `JUDGED`, before the first of them is started. The cold check judges again from the last book before the decision and refuses another book, order, reason or choice, and an uncertain order beyond the share without its place, with `JUDGEMENT_CHANGED`. A place that a crash left without an order has no trace in the native journal; the hash of the ledger in the journal of the paper system holds that one. For each market: a benchmark, the disagreement guard, the side with the better edge, size and depth, exact fee, least edge. Then places, share or bootstrap, and the native risk check.

- **Benchmark.** The midpoint of a fresh book with two open sides, at most 10 cents wide. Without one the answer is `MARKET_BENCHMARK_MISSING`; when the books of Yes and No differ by more than 2 cents, `BOOKS_DISAGREE`.
- **Disagreement guard, never learned.** A review is needed when forecast and market differ by 0.15 or more, when their odds differ threefold and the gap is at least 0.03, or when the market is at most 0.05 or at least 0.95 and the gap is at least 0.05. The raw forecast, the value that the learned map makes of it, and the moved forecast are all checked. The review is one second blind pair about the same market. It passes only when both forecasts lie on the same side of the market and within 0.10 of each other, and both rest on the same delivered source, the older reading within a day; from a gap of 0.25 on, on two such sources that say the same. Then the value that favours the chosen side less counts. The learned map may make it more careful, never less; when the map turns it to the other side of the market, the answer is `LEARNED_VALUE_TOO_FAR`. Everything else is `MARKET_DISAGREEMENT_UNRESOLVED` with its detail. A forecast is reviewed once, and not at all once its source is older than a day. Two pairs of the same model are no proof by two models.
- **Shrinkage.** The forecast is moved towards the market by a signed share. Raw, learned and moved value stand beside each other in the ledger.
- **Exact fee.** Shares x rate x price x (1 - price), to five places, with the rate of the market. Decision and simulated fill use the same function, `exact_fee`. A held market that the catalogue does not show pays the whole bound. When a new record lowers the bound below the rate of a held market, that market still pays its real rate, and the bound of the cycle is raised to it for the money set aside; a new entry there is refused with `FEE_ABOVE_BOUND`. An exit without a benchmark uses the forecast without shrinkage. An unknown rate or least order leaves the market out.
- **Bootstrap.** It lets a few uncertain entries through while the share of them cannot be counted yet: at most five fills, one for each event and day, ten attempts and 14 days, 0.25 percent of the first cash for each and 1 percent together, a pause for the rest of the UTC day at a loss of 0.5 percent of the first cash, and the end for good at a fall of more than 1 percent below the first cash. The place is written down before the order, so no crash, restart, new day or new record gives one back. Its end is fixed at its start and it stays closed. No rule forces an entry. The owner may sign three to five fills and three to ten attempts. `min_events` names the events that the fills must cover; one fill for each event already keeps it. Reasons: `COLD_START_WAIT`, `BOOTSTRAP_EXHAUSTED`, `SHARE_CAP_REACHED`, `BOOTSTRAP_SIZE_NOT_POSSIBLE`.
- **Order of ideas.** Standard ideas by their score, then uncertain ones. In the share of cycles that the seed names, any able uncertain idea comes first with equal chance.

**What may be learned** is the closed table `KNOBS` with first value, range and one step for each: least edge of standard and of uncertain entries, share of uncertain entries, shrinkage, holding hours, weight of the ranking, size. Share, holding hours and ranking have no paired comparison, because a judged market shows nothing about them; they stay as signed. Size moves only when the owner signs that knob.

- One challenger at a time, by one step, named from the past. It is judged once, only on markets that were forecast after it was named: 50 ended forecasts, 30 closed positions, 20 events, of these 20 events and 10 closed positions new, seven days, and a one-sided 90 percent lower bound above zero over whole events. A tie keeps the old value.
- A forecast counts once, as it was first judged. One that waited for its review counts as it was judged after it.
- A promoted value goes back by itself on a broken rule, a missing judgement, or when later markets speak against it. A new record begins with the values it signs.
- Each step is a `TUNED` row with its numbers, and `verify` works it out again. A judged result is a simplified comparison and no result of a trade.
- With `adaptation` `OFF`, or without enough ended markets, nothing changes. Guard, fee, bootstrap, limits, sources, prompts, code and record can never be learned.

The allowance stays at 6 campaigns and 8 turns a day, because what the account has left is not known. A higher number needs a new record.

## 13. Record version 3: more places, research in every category (S10-XL-BROAD-MARKET-RESEARCH-01)

Everything of this section asks `is_third(record)`. Under version 1 or 2 every row, plan, limit and choice stays as it was, and the digests of earlier journals stay the same. No category has a proven edge, so a new one starts as research. There is no way back: after a record of version 3 this release refuses one of version 1 or 2 (`RECORD_OLDER_THAN_THE_LAST`), and an earlier release cannot read the new record. Whoever signs it has to know that; a stop or a revocation works as before.

| Part | Rule |
|---|---|
| Places | Up to 16 open entries and 24 markets in play (`paper_policy.MAX_ENTRIES`, `MAX_IN_PLAY`; the plan, the record, the request and the page read the same constants). Plan version 5 |
| Topics | Up to 64, each with a stage. `PAPER`: entries as before. `RESEARCH_FIRST`: forecast, judged and scored, and no entry (`RESEARCH_ONLY`) until its family of sources is `PROVEN` |
| Sources | Cards for BLS, Eurostat, ONS, Bank of Canada, USGS, NWS and aviation weather beside the two central banks. A card whose page changes its form is refused |
| Topic numbers | Up to 32 numbers under which the source files its markets; 8 under an older record |
| Choice | Families take turns by weight: 4 for one that may trade, 2 while it learns, 1 while it is worse than the market; in a family the market with the better `quality` goes first; every fourth place goes by turn alone. A named spread over ten cents is `BOOK_EMPTY_OR_WIDE` and takes no place; an unknown spread is not guessed |
| Least order | `least_shares`: the venue counts its smallest order in shares. Plans up to version 4 keep the older reading |
| Rules | Up to 5,000 bytes, in longer pieces, in a case of schema version 5. A fact that both roles have stands once, of a news list only the entry of the day and its neighbours go in, and a source text gets shorter when the rule is long. The size of the whole request is checked while it is planned, so a task that is too long claims no place of the day. That includes a rule of less than 5,000 bytes with very many signs that a request writes longer. The older bound of 9,000 bytes for the text alone holds for the earlier schemas only; the custody bound of a request stays and holds for all |
| Second looks | The last daily places are kept for forecasts that no cycle has judged yet and for reviews that wait (`KEPT_FOR_A_SECOND_LOOK`). Nothing is kept when no such forecast exists |
| Repeats | A held market is forecast again only when its source says something else than before its last forecast, its rule changed, or a role answered a question. A second look that is open for it still comes. Its exit at the holding time does not depend on this |
| Weight of the market | A policy of schema `s10-paper-policy-v2` lets `shrinkage` be signed and learned up to 0.80 and changes nothing else. The template offers version 1, which ends at 0.50; only the owner can choose version 2 |
| Other pairs | At most one of four batches, unless a role asked |

**Score against the market.** For each family: squared error of the forecasts and of the market price at the same moment, the simulated result for one share, and `evidence`. Each event counts once, with the forecast and the price of its first judgement, also when a second look follows, and only from the end that its market had named then: a question that Yes can end early would else bring its Yes first, and a No that goes on its later price. An event whose end has passed without a result counts in `evidence` as the worse of both results until it has one; an end without a winner says nothing. `evidence` multiplies, event by event, how much likelier the result was under the price moved a quarter of the way to the forecast. If the price is right, it reaches ten in at most one of ten such series, however often it is read; this holds for each family alone and supposes that events end independently and that early results do not decide which events are judged next. With several families the chance that one of them looks proven by luck is higher. `PROVEN` needs 20 events, a smaller error than the market, a positive result and evidence of ten, and falls back by itself. The same number is shown for the falsifier and for the mean of both, for reading only. It is a rule for simulated entries. It is no proof of profit and replaces neither F13 nor F14.

**A holding without a price.** Before, one held market with a one-sided book stopped every order of the account, sales too. Under plan version 5 the limits name `unpriced_holdings: WORST_CASE`: such a holding counts one unit for each share against the exposure limits and nothing in the equity of the loss limit. No price is invented, no limit changes, and the traded market still needs its own fresh book.

**Borders.** The services load no module of the live path or the gateway; a test reads the loaded modules. Of Gate C only the data forms are loaded, for one error class, never what judges or permits. An unexpected error tells its kind and the last own places (file, line, function), never its text.

**Envelope.** `run_autonomous_paper.py envelope` prints the last status in the read-only form of `src/status_envelope.py`: states and digests without amounts, positions or the record. After a deployment it is refused until the new release has written its own status (`STATUS_OF_ANOTHER_RELEASE`). The reader refuses another project, a stale or missing release, old facts, a changed event, an unknown version, an own review or one that was changed after it was made, and every scope but `READ_ONLY`. An envelope has no signature: who sent it is shown only by where it was read, and it authorizes nothing. There is no endpoint and no dependency on another project.
