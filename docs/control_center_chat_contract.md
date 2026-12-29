# Control Center: Page, Owner Access And Conversation (S10-CAP-FINAL-CONTROL-CENTER-01, S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01, S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01)

This is the one home of the page rules, the owner access, the conversation with Hermes, their start and their limits. The backend routes of earlier packages stay in their own contracts.

## 1. Posture

The Control Center reads and shows. Paper results are simulated and recorded. LIVE DISABLED: the live tab shows what the gateway recorded and has no control. The conversation gives text. It has no way to a command, an
order, a risk limit, a paper run or a research tick, and no way to approve or carry out what it proposes. All protected commands keep their own local secret and stay off by default.

## 2. Page

Nine routes in five groups; a tab stands in the address as `?tab=NAME`. An unknown tab shows the first one, an unknown route the overview.

| Group | Route | Tabs |
|---|---|---|
| Overview | `/overview` | none |
| Trading | `/paper` | performance, orders, positions, live |
| Trading | `/strategies` | none |
| Markets | `/markets` | none |
| Intelligence | `/hermes` | conversation, assessments, roles |
| Intelligence | `/alpha` | as before |
| Intelligence | `/experiments` | none |
| Operations | `/ops` | authority, operations, improvement |
| Operations | `/audit` | none |

- A value that the source does not know is a dash with its reason. Zero is shown only when the source gives zero.
- A source that is not configured names the flag that supplies it: the 503 answer then carries the header `X-Control-Center-Needs`, and an optional route without its flag answers 404. A source that fails says so. After a
  failed refresh the last loaded data stays with a notice.
- "Page read" in the bar is the time of the oldest answer that the page shows. The age of market data is counted from the time of the answer of the server, never from the clock of the browser.
- Money keeps its sign and unit; at most four decimals are shown and the full text of the source is the title of the value. Red marks only a result below zero, and the sign stands there too.
- A line of a chart breaks at a point without a value, and that stretch is shaded. Every chart has a unit, a UTC range, a summary in words, reading by keyboard and the same numbers as a table.
- Results of the native account, of the programmes of a paper run and of the research cycle are never added.
- The page keeps nothing in browser storage and nothing but route, tab, view and id in the address.

## 3. Where each key fact comes from

| Key fact | Page | Projection | Field | Unit | When it is not known |
|---|---|---|---|---|---|
| Equity | /overview, /paper | GET /api/paper/summary | `equity` | pUSD | dash: a held position has no price; the last known value stands below with its time |
| Realized result | /overview, /paper | GET /api/paper/summary | `realized_pnl` | pUSD | dash: not recorded |
| Unrealized result | /overview, /paper | GET /api/paper/summary | `unrealized_pnl` | pUSD | dash: a held position has no price |
| Free and reserved cash | /overview, /paper | GET /api/paper/summary | `free_cash`, `reserved_cash` | pUSD | dash: not recorded |
| Largest fall from a high | /overview, /paper | GET /api/paper/performance | `drawdown` | pUSD | dash without one known equity; "at least" while points have no price |
| Equity over time | /overview, /paper | GET /api/paper/performance | `points` | pUSD | the line breaks |
| Gaps and blocked orders | /overview, /paper | GET /api/paper/performance | `gaps` | count | the panel says that the source failed |
| Programmes and exploration share | /paper | GET /api/paper/performance | `run_report` | count, percent of filled entries, pUSD | names `--paper-report`, or that the report belongs to another store |
| Paid for open positions | /overview, /paper | GET /api/paper/positions | `cost_basis` | pUSD | the panel says that the source failed |
| Age of the paper market data | /overview, /paper | GET /api/paper/summary | `last_market_receive_ns`, `read_at_ns` | time | "None recorded" |
| Risk limits and latest decision | /overview, /paper | GET /api/paper/risk | `limits`, `latest_decision`, `deny_count` | count, pUSD | dash: none recorded |
| Orders, fills and their costs | /paper | GET /api/paper/orders and /api/paper/fills | `filled_quantity`, `spread_cost` | shares, pUSD | dash: not recorded |
| Positions | /paper | GET /api/paper/positions | `mark`, `marked_value` | shares, pUSD | dash: no price now |
| Recorded gateway state | /paper, /ops | GET /api/gateway/status | `authority_state` | code | the source says that it is unavailable |
| Research cycle | /overview, /ops | GET /api/ops/research-loop | `condition`, `tick` | code, count | names `--research-status` |
| Autonomous paper system | /ops | GET /api/ops/research-loop, when the file has that schema | `condition`, `parts`, `paper`, `roles` | code, count, pUSD | UNKNOWN with its reason; older than 180 seconds is STALE; made data is FIXTURE |
| Recorded operations | /ops | GET /api/ops/agent-improvement | `operations`, `kill_state` | code, USD | names `--agent-improvement-projection`, or that this file has no such section |
| Specialist roles | /hermes, /ops | GET /api/ops/agent-improvement | `roles` | count | names `--agent-improvement-projection` |
| Market observations | /markets | GET /api/overview | `market_truth` | count | the source says that it is unavailable |

The gaps in the store equal the native gap report of the paper runner. One field can differ: the store does not carry the name of the gap rule, so `rule` is null until the journal holds an added event. A report file is
tied to the store by its head only. `python -B tools/alpha/run_paper_forward.py verify` checks its contents.

## 4. Requirements of the owner

DONE means software with a test on made data. PENDING needs what the last column names, and nothing here counts it as passed.

| Requirement | Disposition | State | Where, or what is missing |
|---|---|---|---|
| CC-01 baseline and dispositions | ADAPT | DONE | this section and section 5 |
| CC-02 shell, routes, links, phone, accessibility | ADAPT | DONE | `src/operator_cockpit_frontend/src/app.tsx`, `ui.tsx` |
| CC-03 data truth of each figure | ADAPT | DONE | section 3; `src/operator_cockpit_paper.py` |
| CC-04 Hermes events and roles | ADAPT | PENDING | Recorded roles and conversations are shown. Real role runs need the grants of S10-CAP-INTEGRATED-LIVE-OPS-01-D003 |
| CC-05 source and adoption life cycle, exploration | ADAPT | PENDING | Shown from recorded files. Real paper runs and known outcomes do not exist yet |
| CC-06 transport and age of data apart | KEEP | DONE | `stream.tsx`, `docs/control_center_streaming_contract.md` |
| CC-07 no authority, refusals, redaction | ADAPT | DONE | section 6; `src/operator_cockpit_access.py`; every page through a local HTTPS proxy with a session |
| CC-08 build, speed and use of resources | ADAPT | PENDING | Measured on a workstation with made data. The numbers of the target host are missing |
| CC-09 pictures before and after, independent critique | ADOPT | DONE | return ZIP of the package |
| CC-10 full tests, hosted checks, rollback | KEEP | DONE | PR body for the exact head; section 9 |
| CC-11 one return ZIP | ADOPT | DONE | return ZIP of the package |
| CHAT-01 page states, modes, links from pages | ADOPT | DONE | `views/chat.tsx` |
| CHAT-02 native pinned worker, provenance | ADAPT | DONE | `src/research_runtime/hermes_controlled_runtime/conversation.py`; offline test, and the whole provider way with a provider in memory |
| CHAT-03 session, boundary, limits | ADOPT | DONE | sections 6 and 7 |
| CHAT-04 context from the read models | ADAPT | DONE | `src/operator_cockpit_chat.py`, section 7 |
| CHAT-05 proposals without a start | ADOPT | DONE | section 7; no permitted job route exists, so nothing can be started |
| CHAT-06 history, limits, no second run | ADOPT | DONE | section 7 |
| CHAT-07 activation, provenance, rollback | ADOPT | PENDING | Software and runbook are there (sections 7 and 8). Missing: an entitled account, a chat grant of the owner, the host, and one real answer |

## 5. Pages that the owner asked for

| Page | Disposition | State | Where, or what is missing |
|---|---|---|---|
| Overview | ADAPT | DONE | `/overview` |
| Paper portfolio | ADAPT | DONE | `/paper?tab=performance`. The store has no deposits or withdrawals, so none are drawn |
| Orders and fills | ADAPT | DONE | `/paper?tab=orders`; estimated costs side by side, never added |
| Positions | ADAPT | DONE | `/paper?tab=positions`. Correlation has no recorded model |
| Live | KEEP | DONE | `/paper?tab=live`, recorded state without any control. Balances need an authorized account |
| Strategies | KEEP | DONE | `/strategies`. No record ties a paper result to one strategy version, so no comparison of results is shown |
| Exploratory paper | ADAPT | DONE | Programmes in `/paper?tab=performance` from the run report |
| Calibration | DEFER | PENDING | Only counts of known outcomes exist (`/ops?tab=operations`). A curve needs resolved forecasts |
| Markets | KEEP | DONE | `/markets`; the page names what has no source: prices over time, depth, volume, names |
| Market relationships | DEFER | PENDING | No recorded relation names two markets in a form that a page may read |
| Wallet intelligence | DEFER | PENDING | Role A6 shows its recorded counts. No cohort results are exported |
| News and data | ADAPT | DONE | Reads and useful rows of each source in `/ops?tab=operations` |
| Hermes | ADAPT | DONE | `/hermes`. Roles stand in a list, because no record names a link between two of them |
| Specialist detail | ADAPT | DONE | `/hermes?tab=roles`, `/ops?tab=improvement` |
| Alpha research | KEEP | DONE | `/alpha` |
| Experiments | KEEP | DONE | `/experiments` |
| Learning and self-improvement | ADAPT | DONE | `/ops?tab=operations` and `/ops?tab=improvement` |
| Memory, skills and discovery | KEEP | DONE | Research memory in `/alpha`. Skill use of a coding session is no runtime record and is not shown |
| Risk and portfolio | KEEP | DONE | `/ops`, `/paper?tab=positions`; reserved budget and paper exposure stay apart |
| Operations and system | DEFER | PENDING | Processor, memory and disk of the host are not recorded over time |
| Integration reliability | ADAPT | DONE | Source reads in `/ops?tab=operations`, readable stores in `/audit` |
| Audit and settings | KEEP | DONE | `/audit`; commands stay local, off and unchanged |

## 6. Owner access

`src/operator_cockpit_access.py`. Off until `--owner-access-file` names an owner file. The file holds the digest of one random secret, an owner id and an end at most 90 days ahead. It must be a plain private file.

- **Session.** One cookie (`HttpOnly`, `SameSite=Strict`, `Path=/api`) and one CSRF value, in memory only. It ends 30 minutes after the last request that carried it, at the latest after 8 hours, at sign-out, at a restart
  and when the owner file is changed, missing or expired. At most four sessions; the oldest ends first.
- **Sign-in.** Five wrong secrets in a row close it for five minutes, for everyone. The digests are compared in constant time.
- **Boundary.** Rules look at Host, forwarding headers, Origin and session, in this order. No header gives an identity. A forwarded request with a loopback Host is refused. Every command route is refused for the public
  host and for every forwarded request, also while owner access is off.

The answers are `HOST_REFUSED` 421, `PROXY_REFUSED` 403, `OWNER_SESSION_REQUIRED` 401, `COMMANDS_LOCAL_ONLY` 403, `ORIGIN_REFUSED` 403 and `CSRF_REFUSED` 403.

**The whole page through a private HTTPS name.** With `--owner-public-origin` every page, the refresh stream and the conversation work after the sign-in. A read of the page sends the cookie to its own origin only; a command sends
none. At the first refusal of a read the page takes everything away, drops what it holds in memory and shows one of three states: "Sign in", "Session ended" or "Address refused". The address stays, so a copied link opens
after the sign-in. The refresh of an open page counts as use for the server, so the page itself signs out after 30 minutes without a click, a key or a scroll in any of its tabs. A typed question stays in the memory of the tab when a session ends,
and is dropped by "Sign out". Every answer below `/api` says `no-store`, and with owner access on the server shows no list of its routes. Owner, latest end of the session and "Sign out" stand on every page. Sign-out ends the session on the server first; without an answer the page says that the session may still be open. A reader over
the loopback address or an SSH tunnel sees no difference. The server allows no foreign origin; with a private name also not the local development page.

**Limits.** The 30 minutes of the page are no protection against somebody who holds the cookie: a program that keeps asking keeps the session until its 8 hours end. A proxy that sends a loopback Host and no forwarding header looks like a local reader; do not use one. Proven with a local HTTPS proxy of the tests, not with Tailscale Serve and not on a host.

## 7. Conversation

`src/operator_cockpit_chat.py` admits, `conversation.py` runs one native turn, the page shows the record.

| Route | Work |
|---|---|
| `GET /api/chat/status` | state, session, and for the owner the list of prerequisites and the open window |
| `POST /api/chat/session` | sign in |
| `POST /api/chat/session/revoke` | sign out |
| `GET /api/chat/requests` | own records |
| `POST /api/chat/requests` | one question |
| `GET /api/chat/requests/{request_id}` | one record |
| `POST /api/chat/requests/{request_id}/cancel` | ask the run to end |

| State | Meaning |
|---|---|
| `OFF` | no owner file or no `--chat-directory` |
| `DIRECTORY_IN_USE` | another Control Center holds the folder, or it is not private |
| `RUNTIME_MISSING` | the pinned Hermes is missing or not the exact version |
| `PROVIDER_NOT_AUTHORIZED` | everything is there but an open window of the owner; no question is accepted |
| `OFFLINE_TEST` | with `--chat-offline-test`: the pinned Hermes runs, and a fixed test transport answers in place of a model |
| `PROVIDER_TEST` | a window of the tests: the whole provider way with a provider in memory; no model answers. The command line cannot open one |
| `PROVIDER_READY` | the owner holds a window open, or the standing record of the paper system allows it: each question is one call to the named model |

**One question.** At most 2000 characters; text like a key, token or seed phrase is refused and not stored. The same id with the same content gives the stored record and never a second run.
When no answer came, the page keeps the text and the id and offers to send the same question again. One question runs at a time, at
most ten in ten minutes, each at most 120 seconds. In a window that the owner holds open there is no queue. No question is repeated and no timer starts one.

**Facts.** The server collects at most 60 facts from the read projections of the page: always the overview, and first the named context. A fact has an id, value or reason, source and time. Texts of agents, sources and
markets are not passed; only ids, codes, counts, amounts and times are. Up to six earlier answers of the same conversation go along as marked earlier talk.

**Turn.** One native `AIAgent` of the pinned Hermes `345cd2b057a452236de401d3534b8502a7465e8d` without any tool, in a private folder that is removed, with network and subprocesses denied. The host accepts the run only if worker,
pin, files, nonce, question, facts, reply and the count of calls are as expected.

**A real model.** The web server holds no credential, no grant and no way to a network. The owner starts `tools/alpha/run_control_center_chat.py serve` in a terminal. It holds one window of at most 900 seconds:

- One private grant with the schema `s10-hermes-chat-grant-v1` and the purpose `OWNER_CHAT` names owner, release, worker, selection, model and effort, one to ten turns, the owner's word that the account is entitled, and that cost
  is UNKNOWN. A grant or record of the specialists never opens this way, and a chat grant never opens theirs.
- One native preflight of the existing custody module, once for each grant. Then one child process for each question, counted on the disk before it starts. One request leaves: no refresh, second request, other model, fallback
  or repeat. The only host is the one of the approved specialist route.
- Server and command meet in the private folder `--chat-provider-directory`. A question is taken only from the open window and within ten seconds, so nothing that was left behind is ever sent. The server says
  `PROVIDER_READY` only while the command holds the folder and window, owner, worker, time and turns are right. The open conversation tab reads this
  state again about every 15 seconds; in between, the server refuses a late question. While the state cannot be read, the tab says so and takes no question.
- The first turn without an accepted answer ends the window. A question that the owner cancels, or an answer that only the reply check refuses, does not; its count stays spent. Ctrl-C, a lost terminal and a stop of the command end a running turn and its child; whether its request was sent is then unknown, and it is not repeated.
- Limits of one turn: 98304 bytes sent, 1048576 bytes and 8192 events received, 6000 tokens of output, 48000 in all, 75 seconds for the request, 105 for the child, 120 for the question.

**Under the standing record** (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01). The models service of the [paper system](autonomous_paper_system_contract.md) offers the window in place of the terminal, with the note that it stands under that record. At the first question it makes one claim in the shared
ledger, one derived grant and one preflight, and answers up to the turns of the record in 900 seconds; the next question after that begins a new claim. While roles work, questions wait: at most four, in their order, each once for its id, at most 900 seconds,
and each can be taken back. The page shows place, reason and, for a wait of this system, its end. A restart ends waiting questions as not answered. Stop, limit and pause refuse with their reason. With such a record in force the attended command refuses as
`STANDING_SERVICE_ACTIVE` before it reads a grant; without one it works as described above.

Three names, never mixed: offline test, provider test, provider. The page marks each question of the first two as "Test" and says at its end that no model answered; their text is called test text. No real window was opened in this package.

**Reply.** One object with 1 to 12 statements, unknowns, assumptions, one challenge and, if asked, one proposal. A statement is proven only by its form: it names one fact and its whole text is label, value and at most the
time and source of this fact. The page shows these under "Backed by records", with fact, source and time from the server. Everything else stands apart under "Hermes' own words, not proven", also what it calls unknown. The whole reply is refused, and
no text of it is kept, when: the form is wrong; a fact was not supplied; a number is in no named fact and not in the question; an amount is written as a word; a letter of another script appears that is in no named fact; it
says that something was carried out; it looks like it holds a secret; the proposal does not fit; or nothing is proven and no unknown is named. With an unknown and nothing proven the page says "No recorded answer".
A proposal is stored as `PENDING_AUTHORIZATION` with the permission and the place that it needs. Nothing starts, and the server, not Hermes, states at each answer that nothing was started, changed or ordered.

**Records.** One file for each question in `--chat-directory`, at most 200 and 30 days, with a digest. A changed file is left out and counted. A question that is open when the server stops, or was open
when it broke off, ends as `INTERRUPTED`. A stop waits at most five seconds for an open page first; after a forced exit the next start sets that state. A new question removes the oldest record above the limit.
Research, learning and roles never read these files.

**Limits.** Both tests prove the way of question, facts and answer. They are no model. How well a real model keeps to the form is not known; it can lead to more refusals, not to a wrong mark. "Proven" means that the
record says so, not that the record is right. A claim of an action in another language than English may not be recognized; it then stands under own words. A size word belongs to its number: "5 k" is not covered by a fact of 5, and neither is ".5". Twelve words of three to eight letters in a row without a common small word are taken for a seed phrase and refused, also with numbers,
commas or line ends between them. So a plain list of twelve such words needs one common word between them. A phrase with such a word between all its words is not found. A general sentence such as "the order was placed"
is refused in a reply even when it only tells what is recorded: the check prefers to lose a good answer. Invisible characters are removed before every such check.

## 8. Runbook

Everything below is for the owner. No package so far started a service or touched a host.

1. **Local reading.** `python -m src.operator_cockpit --market-truth-store FILE --experiment-registry FILE --frontend-dist DIR` and the optional sources: `--paper-store`, `--paper-report`, `--gateway-store`,
   `--strategy-lifecycle-store`, `--hermes-strategy-manager-store`, `--alpha-factory-registry`, `--alpha-discovery-registry`, `--research-status`, `--local-notes`, `--agent-improvement-projection` with its SHA-256, `--enable-streaming`.
2. **Owner file.** In a real terminal: `python -m src.operator_cockpit_access --new FILE --owner-id ID --days 30`. The secret is shown once. Keep it in a password manager.
3. **Conversation, offline test.** Add `--owner-access-file FILE --chat-directory DIR --chat-hermes-root DIR --chat-offline-test`. DIR of the records must be private and used by one process.
4. **From another device.** `ssh -N -L 8000:127.0.0.1:8000 USER@HOST`, then open `http://127.0.0.1:8000`. The host keeps no public port. This way is the first choice and shows every page.
5. **Private HTTPS name.** Tailscale Serve is a candidate, not proven: `--owner-public-origin https://NAME` exactly as the browser shows it.
6. **On the host.** `tools/deployment/README.md`, "Owner steps": the order with check, stop and way back for each step, the drop-in, and the open questions about the proxy. All of it is PENDING.
7. **A real answer.** Start the server with `--chat-provider-directory DIR` in place of `--chat-offline-test`; both together are refused. Then open one window as described there, as the last step.

**Before a real answer.** Open and only for the owner: an account that is entitled to the model, a grant that accepts UNKNOWN cost, the host steps before it, and the Linux host itself. No option of the server turns a model on.

## 9. Measured, and rollback

One Windows workstation, made stores with 653 paper events, production build, before and after:

| Measure | Before | After | Limit |
|---|---|---|---|
| First figures on `/overview`, first read of the store included | 29.0 s | 2.7 s | none set |
| First figures on `/paper` | 16.3 s | 0.3 s | none set |
| Read of the paper summary, 95 of 100 | 3.9 s | 0.02 s | 0.5 s |
| Change of page, slowest of 20 | not measured | 0.04 s | 0.2 s |
| Two readers with the stream: processor | not measured | 0.04 vCPU | 0.5 vCPU |
| Memory of the server | not measured | 286 MB | 512 MiB |
| Script, packed | 114 kB | 131 kB | none set |

A paper store is checked in full once and again after every change, and at the latest after 300 seconds. That one check still takes seconds on a long journal, but it no longer holds up other reads.

**Rollback.** Start the earlier release and its page. No store is changed by this package. The records and the owner file can stay or be deleted by the owner; an earlier release does not read them.
