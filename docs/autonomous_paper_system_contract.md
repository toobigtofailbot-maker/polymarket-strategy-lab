# Autonomous Paper System Contract (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01)

This is the one home of the system that runs paper cycles without a person: its record, its three services, its files and its limits. Rules of parts it uses stay where they are:
[paper forward](research_paper_forward_contract.md) (plan version 3), [conversation](control_center_chat_contract.md), [specialists](hermes_delegated_specialists_contract.md),
[public feed](public_market_truth_realtime_data_plane_contract.md). The steps of the owner on the host are in [the runbook](../tools/deployment/README.md).

## 1. Posture

It reads public pages, asks roles, decides, simulates orders, settles and learns, with virtual money only. `PAPER_ONLY` is the only mode that its record knows. It has no way to a wallet, a key, a venue order, the execution
gateway, Gate C or a live transport, and it never changes a limit, a prompt, code or its own record. LIVE DISABLED, `PRODUCTION_METHODS` empty. Every result is `NON_CONFIRMATORY_RESEARCH_PAPER` with simulated fills.

Three states, never mixed. **Software complete**: the tests of section 10 pass on made data. **Running**: the owner carried out the runbook and the status is fresh. **Enough evidence of performance**: a separate study decides that.
This package reaches the first only.

| Part | Where |
|---|---|
| Rules without file, process or network | `src/research_runtime/autonomous_paper.py` |
| Services and commands | `tools/deployment/run_autonomous_paper.py` |
| Units | `tools/deployment/systemd/polymarket-autonomous-{collect,step,models}.service` |
| Work of a cycle | `tools/alpha/run_paper_forward.py`, plan version 3, on the native paper engine |
| One allowance | `src/research_runtime/hermes_controlled_runtime/reasoning_policy.py` |
| Derived grants | `src/research_runtime/hermes_controlled_runtime/oauth_plan_stage_b.py` |

## 2. The standing record

One file, `/etc/polymarket/autonomous-paper/authorization.json`, schema `s10-paper-standing-authorization-v1`. Without it nothing starts; the default is off. The code holds the closed list of fields and the range of each number.

- **Trust.** Folder and file belong to root, the file is regular, has one link, and group and others cannot write. `authorize` installs it only for root, at a terminal, after the owner typed the SHA-256 of the exact bytes. It names one
  release and one host. `template` prints it with empty owner values and grants nothing. No service writes it.
- **Ends.** `stop` is a mark that only root takes away with `resume`. `revoke` ends this record for ever. After `entries_until` there is no new entry and no model campaign; exits and settlement go on. After `valid_until`, at most 31 days,
  nothing starts. At an end the open segment is sealed at once and its frozen cycle is worked out up to that seal: `step` waits at most five minutes for it, and a start after the end
  does only what a crash left open. Held positions are shown as `HELD_UNMANAGED`.
- **No valid record.** Each service then ends normally with `NOT_ALLOWED` and the reason, so systemd does not start it again. `ENDED` means that a record was there and is over. While stopped, a service waits and looks every ten seconds.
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
- **Ends.** Only raw bytes of a sealed page with closed, resolved and prices of exactly one and zero settle a market. This needs no stream. Two different winners stop as `RESOLUTION_CONFLICT`.
- **Refusals.** HTTP 451, or 403 of the catalogue twice, stop the collector as `SOURCE_REFUSED` until the owner resumes. Other failures wait 1, 2, 4 up to 15 minutes.
- **Totals.** The merged store counts all its rows for each frame. The collector keeps the same totals itself, because it is the only writer; a test compares both.
- **Room.** At the limit only finished cycles without order, fill or settlement lose their market store and leave a seal. Else `STORAGE_LIMIT`.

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
| FORECASTER, FALSIFIER | a waiting market has an admitted source | the signal, or abstention with its reason |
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

`step` writes `status.json`, schema `s10-autonomous-paper-status-v1`, at least every minute. The Control Center reads it with the existing option `--research-status` and route `/api/ops/research-loop`, by its schema; a status of the research tick is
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

Commands: `template`, `authorize`, `resume`, `revoke` (root), `stop`, `status`, `verify`, and the three services. `verify` writes nothing and works out seals, journal, stores, openings, choices and claims again from the first row.

## 10. Tests

| What | Test |
|---|---|
| Record, ends, segments, choice, settlement, candidates, roles, learning, crashes, whole runs | `tests/deployment/test_autonomous_paper.py` |
| Plan version 3, thinned feed, shares over stores | `tests/tools/alpha/test_paper_forward.py` |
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
