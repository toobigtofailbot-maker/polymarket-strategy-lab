# Research Platform Runtime Baseline Contract

## Status And Authority

S10-DEPLOY-01 implements a reproducible zero-capital research-host baseline. It
authorizes repository implementation only. Provider purchase, provisioning,
remote login, credentials, post-merge activation, product scheduling, paper
sessions, execution, Gate C, live trading, capital, and orders remain unauthorized.

The baseline targets AlphaVPS C16G in Sofia, Bulgaria: Ubuntu 24.04 LTS x86-64,
at least 6 logical CPUs, at least 15000 MiB visible RAM, and at least 70 GiB
target-filesystem capacity. Bootstrap checks these floors before any change and
refuses a smaller host. Releases up to PR #310 keep their own C8G floors and limits;
the closed capacity result names below stay unchanged. Before activation, the human operator must recheck that this offering
still materially matches the resource floor and that official Polymarket
restriction documentation still does not list Bulgaria as restricted. Drift is
`STOP HOST_DIRECTION_DRIFT`; no alternate provider, region, or tier is implicit.

## Native Host Model

The only deployment mechanism is Ubuntu, systemd, a per-release Python virtual
environment, an exact repository release, and persistent local state. Docker,
Kubernetes, orchestrators, a second VPS, and new repository dependencies are
outside authority.

```text
/opt/polymarket/releases/<repo-head>/
/opt/polymarket/current -> releases/<repo-head>/
/var/lib/polymarket/local_data/
/var/lib/polymarket/telemetry/
/var/lib/polymarket/backups/
/var/lib/polymarket/restore_drills/
/var/log/polymarket/
/etc/polymarket/deployment/
```

The active release's `local_data` is a symlink to persistent state. Releases are
immutable after activation and `current` changes atomically. The non-login
`polymarket` user owns mutable state. This host contains no DATA-03 workspace or
evidence and requires no repository, provider, Polymarket, wallet, or Git secret.

## Release Integrity

`tools/deployment/runtime_baseline.py build-release` requires a clean source tree
and a requested commit equal to `HEAD`. It copies only tracked regular files into
the ignored `local_data/deployment/<repo-head>/` output, rejects secret-like paths,
private-key markers and symlinks, and writes a deterministic canonical file/hash/
size inventory. The identity contains the exact repository SHA and no absolute
operator path.

`verify-release` recomputes the manifest identity and rejects unknown manifest
shape, wrong SHA, added, missing or tampered files, duplicate/unsafe paths, and
all symlinks.

## Host Manifest And Telemetry

The host manifest records only OS, architecture, kernel, CPU count, total memory,
free/total space for `/opt` and `/var/lib`, Python/systemd versions, NTP state,
active release SHA, unit hashes, timer state, and a closed firewall summary. It
never records IP addresses, hostname, operator username, account identifiers,
environment variables, command lines, or credentials.

The only recurring scheduler is `polymarket-host-telemetry.timer`: first run no
later than 60 seconds after activation, exactly 60-second cadence, persistent.
Telemetry is sanitized JSONL containing UTC time, CPU/load, memory, swap, disk,
I/O wait, research target state, and timer state. CPU utilization and I/O wait
are computed from a bounded delta between two `/proc/stat` snapshots, never from
cumulative-since-boot values. Invalid or non-positive deltas are recorded as
unavailable rather than zero. The active file is limited to 10 MiB and exactly
seven rotations are retained.

## Systemd Isolation

`polymarket-research.slice` freezes `CPUWeight=25`, `CPUQuota=400%`,
`MemoryHigh=6G`, `MemoryMax=8G`, and `IOWeight=25`.

`polymarket-critical.slice` reserves `CPUWeight=100`, `MemoryLow=2G`, and
`IOWeight=100`. No execution unit is activated by this package.

`polymarket-research.target` owns only the host telemetry timer. It starts no
market collector, Hermes run, Alpha campaign, paper session, strategy, execution,
or trading service. The telemetry service is oneshot, runs as `polymarket` in the
research slice, uses fixed absolute paths, and enables the frozen systemd
hardening and explicit telemetry write path.

## Bootstrap And Firewall

The strict idempotent bootstrap requires root and explicit `--release-dir`,
`--expected-sha`, and `--ssh-port`. It fails closed on platform/resource/NTP/
release/tooling validation, creates the frozen user and directories, creates or
reuses the per-release venv, and independently verifies installed
`polymarket-strategy-lab` metadata. A partial venv is repaired by retrying the
base-project install without the optional cockpit extra; a complete venv is not
redundantly reinstalled. The bootstrap then requires `pip check`, installs and verifies the exact
units, and activates only the timer and research target.

Expected operational failures are wrapped and emit one sanitized terminal JSON
object with a stable closed error code. Raw Python, pip, UFW, systemd, copy, link,
ownership, or host-manifest diagnostics are not the canonical evidence stream.

UFW operations are dry-run validated before firewall mutation. Configured rules
are checked before activation and conflicting inbound `ALLOW` or `LIMIT`
permissions fail closed without being deleted. Routed/FWD permissions also fail
closed. The explicit operator SSH TCP port is allowed before inbound
deny-by-default is enabled; after enablement the effective inbound permitting set
is verified as only that exact TCP port (equivalent IPv4/IPv6 forms are accepted).
Outbound remains allowed for bootstrap and separately authorized public research.
No public cockpit/API port or sshd configuration change is permitted.

## Backup And Restore

Backup is an explicit operator action over `/var/lib/polymarket` research state.
It excludes backup/restore roots, DATA-03 and secret-like paths; rejects symlinks;
uses the SQLite online backup API for `*.sqlite3`; and hashes every output in a
canonical manifest. Restore verification creates a new directory only beneath
`/var/lib/polymarket/restore_drills`, verifies the complete file set and hashes,
and runs `PRAGMA integrity_check`. It never overwrites or promotes active state.

## Public Smoke And Capacity

After this implementation merges and a human separately authorizes activation,
exactly one bounded foreground public smoke may run in the research slice:

```bash
python tools/polymarket/run_public_market_truth.py \
  --allow-network \
  --discover-active \
  --duration-seconds 60 \
  --max-pages 1 \
  --output-db /var/lib/polymarket/local_data/polymarket/deploy_smoke.sqlite3
```

S10-DEPLOY-01R repairs the output path. The release's `local_data` is a symlink to
persistent state, and the WP169 market-truth store rejects a symlink at the database
file or any existing parent, so the historical release-relative invocation
(`--output-db` under the release's `local_data`) fails closed with `STORE_CONFLICT`
before network access on a correctly deployed host. That historical invocation is
superseded for every future host activation; the store security policy is unchanged.
Before the one smoke, the separately authorized operator must create or verify
`/var/lib/polymarket/local_data/polymarket` as a real directory (not a symlink) owned
by and writable by the `polymarket` user with bounded permissions (for example
`install -d -o polymarket -g polymarket -m 0750`), and the smoke database path itself
must not be a symlink. This is the only canonical smoke output path; it grants no
generic output-path authority.

It is unauthenticated, read-only, finite, and not a service. A smoke passes only
when its actual WP169 receipt is `STOPPED` for `DURATION_EXPIRED`, has an empty
`error_codes` list, and reports positive integer raw, normalized, and stored-byte
counts. Every other terminal reason and missing, malformed, or zero actual
evidence maps to `BASELINE_INCONCLUSIVE`, never source/candidate failure. Capacity
is also inconclusive unless the smoke passed and every evaluated sample has
usable numeric CPU, memory, disk, and I/O telemetry. Capacity output is closed to
`C8G_RESEARCH_BASELINE_SUFFICIENT`, `UPGRADE_ELIGIBLE:MEMORY`,
`UPGRADE_ELIGIBLE:CPU`, `UPGRADE_ELIGIBLE:DISK`, `UPGRADE_ELIGIBLE:IO`, or
`BASELINE_INCONCLUSIVE`. It applies only to this research baseline and cannot
prove future execution/live capacity.

## Autonomous Research Cycle

S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 adds one default-off research scheduler. `polymarket-research-cycle.service` is a
hardened oneshot (`User=polymarket`, research slice, `PrivateNetwork=yes`,
`ProtectSystem=strict`, `MemoryMax=6G`, 95 min runtime cap) whose only writable
paths are `/var/lib/polymarket/research_ops` and the native research memory;
sources (admitted by path and metadata, without following links, before any
content is opened) and `/etc/polymarket/research-pilot` are read-only; custody homes,
backups, restore drills and execution host state are inaccessible.
`polymarket-research-cycle.timer` fires at 00/3:00 UTC, is not persistent and is
not wanted by the research target. Bootstrap installs and verifies both units and
never enables, starts or stops the timer; host manifest and strict currentness
bind both units to the verified release (`RESEARCH_CYCLE_UNIT_MISMATCH`).

A tick does research only under a trusted owner pilot record (uid 0, not group or
world writable, installed by `run_research_cycle.py authorize` with uid 0, an
interactive terminal and the typed record digest) for the active release, inside
its window (at most 72 h) and start budget (at most 24). One flock; overlap is
counted outside the chained ledger; START is fsynced before work; a dangling start
or claimed trial is closed exactly once and never re-run. Lanes are fixed argv:
the HF-L2 `study` operator (closed grid, Bonferroni family level, challenge dates
refused; evaluated hour by hour in three fresh worker processes, or the 3 to 5 of a version 2 pilot, exhaustion
closes the trial INCONCLUSIVE without a retry) and the read-only `verify-real-batch` intake of an owner-run specialist
set. Outcomes append native research episodes; a promising outcome is only a
pending independent-qualification handoff. Kill switch: `systemctl disable --now
polymarket-research-cycle.timer` plus `run_research_cycle.py stop`.

Deployed releases have no git: `release_identity` returns the git result on a
checkout, else the manifest `repo_sha` only for a root equal to
`RELEASES_ROOT/<sha>` that `verify_release` accepts, else
`RELEASE_IDENTITY_UNAVAILABLE`.

## Economic Review And Recursive Research

S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01 extends the same cycle; units, paths
and limits are unchanged. `/etc/polymarket/research-pilot` may also hold
`economic-policy.json` (the owner's limits; null means OWNER_DECISION_REQUIRED) and
`operating-cost.json` (monthly costs; a missing month is UNKNOWN, never zero).
`authorize` installs each through the pilot's uid-0, terminal and typed-digest path;
running it again with the kept file restores the same bytes. A missing or refused
record never stops research.

After each cycle the operator writes `economic_review.json` and `improvements.jsonl`
as projections of the verified ledger. Realized results, open marks and the net
always read NOT_YET_MEASURABLE, because no live accounting receipt exists. Paper,
replay and fixture figures stay in the research estimates with their label. Reviews
cover 30, 90 and 180 days and are advice only: no recommendation changes a limit,
grant, unit or incumbent. `report` prints the review from verified records; records
that fail verification recommend STOP.

Cards are ranked by measured evidence: the adjusted upper bound of the gross markout
minus the measured round-trip cost, per study second. Families that can still pay
come first, unmeasured ones next, families that cannot cover their cost last. After
EXECUTION_UNECONOMIC one closed successor (quoted spread of at most 0.01) may run on
2026-11-19 only. It states its cumulative nominal level before it runs, is labelled
EXPLORATORY_DEVELOPMENT_ONLY and never becomes promising. The 0.01 filter is a maximum
quoted spread of one cent, not a statement about the venue's tick size. The incumbent is NO_TRADE;
every improvement record keeps it and names the exact way back. A source file with a
second hard link refuses the whole source. State written before this package keeps
its exact bytes.

Cost evidence is matched. `study` writes `out.paired.json` before its unchanged
`out.json`: markout and displayed-depth gross of the same priced 100 USDC opportunities
as sums per hour, a digest over market, time, side, both book events and fills, the
place of every scheduled point (excluded, abstained, filtered, censored, unpriced entry,
unpriced exit, priced), and the digest of `out.json`. The cycle recomputes means, cost
and intervals from it. A missing, foreign or inconsistent file, fewer than the study's
minimum of priced signals, one hour only, or no majority of priced signals gives no cost
figure but a closed `economics_code`; the outcome stays, the family counts as unmeasured
and no successor opens. Unpriced opportunities are counted, never valued. The gap
interval is that of the paired gross; it is not a net confidence interval, and fees stay
UNKNOWN.

## Mechanism Discovery And Matched Comparison

S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02 adds a second rule set to the same cycle;
units, paths, starts, time, memory and the three study workers are unchanged. Each START
names its rule set, `s10-optimization-rules-v1`; entries without a name keep the earlier
rules and their exact bytes. A state root moves from the old rules to the new ones and
never back: the earlier release refuses a ledger that names them. Going back is an owner
operation: archive the state root, then restore it; claims are not forgotten.

Qualification. An ordinary study is promising only with valid matched evidence whose lower
gross bound is above 0.01 USDC per share. Otherwise it is INCONCLUSIVE and names the reason.
Its handoff is version 2 and waits for independent qualification. Earlier promising records
stay as written and are listed as not eligible.

Hypotheses. A closed table holds four mechanisms. At most three cards become visible per
verified outcome. Three are BLOCKED_PREREQUISITE and name the missing input, the next step
and the trigger; they never take a start. One economic intent is one combination of source,
models, mechanism and parameters. It is claimed once, by START, whether its study finishes,
fails or is interrupted; another name, date, card or pilot gives nothing back.

Planner. It reads recorded evidence only and returns one closed decision per mechanism. It
waits for two verified outcomes, then may change one parameter of a measured parent inside
the closed grid. Three challenger starts per mechanism over all pilots and six joint
starts per pilot are the limits; the first study of a new mechanism is exempt from the three
once. A region is paused only when it is measured well, has no measured headroom and no
cheaper diagnostic. After two studies of one mechanism in a row another eligible one
goes first.

Joint study. Protocol version 3 fixes two to four arms before data is read: challenger,
parent, then neighbors or one control. One pass scores all of them at the same scheduled
points and writes `out.paired.json` and `out.joint.json` before `out.json`. An arm that
abstains or is filtered before entry holds no position and counts as a known zero; a
censored, unpriced or missing point is unknown and never a zero. Scenarios show half of
the displayed depth, a delayed entry, one and three cents per share, and three fee levels.
The two receipts are one evidence set: if either is missing, foreign or inconsistent, the
study is INCONCLUSIVE with the exact code, has no figures or comparison, and is never a parent.

Comparison. The unit is USDC per intended 100 USDC decision on points known for both arms.
Results are INSUFFICIENT_EVIDENCE, NO_IMPROVEMENT, FRAGILE or LEAD_FOR_FRESH_DATA. A lead needs
support, a gain over the parent and over no trade after one cent per share, agreeing
neighbors, and both lower bounds of a seeded block bootstrap above zero with at least twenty
disjoint six-hour blocks. The present source has 48 hours and cannot reach that. Every joint
result is EXPLORATORY_DEVELOPMENT_ONLY and at most INCONCLUSIVE; fees stay UNKNOWN.

`economic_review.json` carries a `discovery` report with hypotheses, decisions, claims, results
and limits. It is outside the operator section, whose schema is unchanged; its trial count
is the number of tested hypotheses. `verify` recomputes every version 3 fact from the stored
receipts, bootstrap included.

## Resource Profile, Directed Search And Typed Hypotheses

S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01 adds a third rule set, `s10-optimization-rules-v2`,
selected only by a version 2 pilot record. Timer, starts, time caps and study budgets are unchanged.

Resource profile. `s10-research-pilot-v2` is version 1 plus `resource_profile` with host class C16G
and 3, 4 or 5 study workers. `authorize` checks 6 CPUs and 15000 MiB before it writes, and every tick
checks them before START; else `HOST_PROFILE_NOT_VERIFIED`. The count changes speed only: it is
recorded in START and never enters a trial, protocol, report or receipt, whose bytes are equal for 3, 4
and 5. A version 1 pilot keeps three workers, its rules and its START bytes. A state root moves forward
only; an older pilot on a newer one is blocked with `PILOT_RULES_OLDER_THAN_LEDGER`.

Search. The earlier gates, budgets and lever order still choose the lever. Parents with at least 100
priced signals come first, then measured headroom, then ledger order. Within the lever, the point
farthest from every measured point of the same mechanism is taken. Each decision records the earlier
choice beside the new one, at most four candidates per parent, and one closed reason per removed option.

Typed hypotheses. Intake reads a batch receipt version 2 only if its digest equals the one the native
verifier returned. The outcome keeps the proposal, its case and receipt digests, and the count of every
planned question: proposed, abstained, refused, not completed, not applicable. A proposal gets one closed
status. It is testable only if its point is legal, unclaimed, not falsified, and rests on studies this
ledger measured on the source admitted now. Its text is stored, never run, and only the planner starts
a study. Receipts of version 1 stay untyped. An unreadable or absent set costs its own cycle only.

`verify` keeps knowing a recorded intake after a later pilot no longer names its set.

## Research Profiles, Measured-Only Points And Simulated Risk

S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01 adds rule set 3, `s10-optimization-rules-v3`, selected only by a version 3 pilot.
Earlier pilots, ledgers, protocols and receipts keep their meaning. Timer, starts and time caps are unchanged.

Owner record. `s10-research-pilot-v3` is version 2 plus `research_profile`: the widest profile allowed (`ceiling`), `FIXED`
or `ADAPTIVE`, and the digest of the exact profile table.

| Profile | Joint studies per pilot | Challengers per mechanism | Measured-only points per study | Also |
|---|---|---|---|---|
| BASELINE | 6 | 3 | 0 | plans exactly like rule set 2 |
| BALANCED | 10 | 5 | 32 | |
| AGGRESSIVE | 16 | 8 | 416 | unmet cost conditions rank last instead of never; fragile results may be parents; the first controlled study may use an uncertain signal |

A profile decides how widely to search. It cannot change the rejected exact point, falsified scopes, one claim per point, 24
starts, the hurdle of cost plus one cent, 100 priced signals, the block bootstrap, 120 consecutive hours for a lead, unknown fees
or the separate qualification.

Level. `ADAPTIVE` starts at BALANCED. Two studies in a row that answered without a candidate raise it. Two that taught nothing
lower it, and it stays there until a study teaches something. An open candidate keeps it. A level with no joint study left gives way to
the next one inside the ceiling. Each trial records level, reason, digest and where all 432 points stand; every reader recomputes them.
Rollback is a new owner pilot with a lower ceiling.

Measured-only points. One study reads the source once, so further points cost little. They follow the compared arms with role `PROBE`
in protocol version 4 and joint receipt version 2. They are claimed and counted as tried, but never compared, never a lead and never a neighbour.
Grounded specialist points go first, then the point farthest from everything measured. A point above cost plus one cent on 100 priced
signals earns one matched comparison. All points of one study share one sample, so they count as one study in every gate
and in the pause of a region. A promoted point was claimed before; its neighbours and further measured-only points may be new claims.

Review. `discovery` shows the exposure, each decision with `independent_label` UNKNOWN, the state of the domain
(`COHORT_EXHAUSTED_NEW_DATA_OR_MECHANISM_NEEDED` when no lawful point is left) and the specialist questions with their responses. Error rates need labels
fixed before the decision; unknown and censored rows stay outside them. The domain summary counts points, not measurements: a point that was
measured again as a promoted comparison stays one point and one candidate, and stands with its most cautious measurement. `measurements` counts
the repeats, and `unequal_measurements` lists every point whose measurements differ.

Simulated risk. `run_hf_l2_research.py simulate-risk` replays the challenger of one frozen joint protocol through the unchanged
paper risk decision and accounting, under `SIM_BASELINE` and `SIM_EXPLORATORY`. Mode `PAPER_SIMULATION_ONLY`, `live_eligible` false, fees
unknown. No cycle, paper session or live path reads these profiles or their result.

### Prospective comparison, registered before any fresh data

- Question: does a wider search find a better candidate that survives, or only a luckier one?
- Data: one separately admitted source with at least 240 consecutive hours that no study has read. Hours 1 to 120 are for search,
  hours 121 to 240 for one confirmation. No hour serves both.
- Arms: rule set 3 with ceiling BASELINE, and `ADAPTIVE` with ceiling AGGRESSIVE. Same source, same 24 starts, separate state roots.
- Nomination: each arm names at most one point, by the best lower bound in the search hours. No qualifying point means no trade, net zero.
- Primary measure: matched net per share after cost, verified fees and one cent, on the confirmation hours, with a one-sided bound at
  0.05 divided by the number of nominated points (block bootstrap, 6-hour blocks).
- Gaps: a missing confirmation hour ends the test as insufficient. Nothing extends the window. An hour
  without a matched opportunity of the point also breaks a block; 120 hours give exactly 20 blocks, so this is strict on purpose.
- Also reported: starts, points, CPU time, tail loss, drawdown, turnover, displayed capacity, and unknown or censored rows.
- Stop: fees not verified, fewer than 100 priced signals or 20 blocks for a point, or a look at the confirmation hours before nomination.
- Result: UNKNOWN. This test comes on top of the lead hurdle above and does not replace it. Neither outcome changes
  live limits; a survivor goes to the separate qualification.

## Mechanism Studies, Outcome Feedback And The Registered Comparison

S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 adds rule set 4, `s10-optimization-rules-v4`, selected only by a pilot of schema
`s10-research-pilot-v4`. The fields are those of version 3. Earlier pilots, ledgers, protocols and receipts keep their meaning, and
profiles, hurdle, starts, timer and time caps are unchanged. A state root that used rule set 4 needs this release or a later one.

### Two further mechanisms

| | Linked complement contracts | Public wallet flow |
|---|---|---|
| Source id in the owner's record | `linked_leg_books` | `wallet_flow_books` |
| Idea | the whole set of legs costs less than it pays | a cohort's public buys still move the price after they are public |
| Allowed basis | complement tokens or official rule text, never a price | cohort formed before the period |
| Closed points | 8: margin 0.01 or 0.03, 20 or 100 shares, 1 or 5 s delay | 6: 5 or 30 s delay, 60, 300 or 3600 s holding, 100 shares |
| Baseline | no trade | no trade, and the same trade on the same outcome one holding time before the event |
| Execution | first books after the delay, worst price of the first displayed fill of each leg as its limit, surplus legs sold into the bids | first book after the delay, sale at the first book after the holding time |

The rows differ from the short idea in the hypothesis table in two places. The control of wallet flow is the same outcome at an earlier time,
not another market. The reference of linked contracts is the margin the prices promised, so the cost of the delay stays visible.

Every figure is net after displayed depth, dated fees and one cent for each share traded. An unknown fee, missing or late book, thin depth,
imported inventory or unreconciled activity is counted under its own name and never priced. One study scores all points of its
mechanism, so the bound of each is 0.05 divided by their number.

| Decision | Meaning |
|---|---|
| `LEAD_FOR_FRESH_DATA` | at least 100 priced signals, a priced majority, mean and bound above zero, for wallet flow also above the control, and no fall larger than the gain. It is no qualification |
| `REJECTED` | mean not above zero, mean not above the control, or a larger fall |
| `UNKNOWN` | everything else, with one reason |

The card of a mechanism is `BLOCKED_PREREQUISITE` until the owner's record admits its source. The cycle runs
`run_prospective_research.py mechanism-study`; `verify` recomputes the result from the stored receipt. One source is studied once.

### From decision to outcome to the next study

`report` and the review show under `feedback`:

- a waterfall of every tried point by lane, mechanism, profile and period, with what stopped it;
- outcomes: a later study of the same points on hours wholly after the earlier ones. It gives wrong rejections, wrong acceptances, missed
  net, Brier score, log loss and ten reliability bins. Unknown and censored outcomes are listed apart, and so are points that were never
  decided: they were not rejected;
- the map of raw forecasts in use. The raw one is the champion. Another needs 20 labels from 3 later studies, a better mean and no worse
  last study. One worse study takes it back;
- the expected information of each mechanism in bits. A measured point above its cost is compared first and an owner-approved set is read next.
  Then the study with the most information runs, and no mechanism gets three studies in a row while another is eligible;
- a proposed size for a simulated account. It has `live_eligible` false and nothing reads it.

### Which limits matter for a live result

| Limit | Kind | Effect on the search |
|---|---|---|
| Live disabled, geoblock, credentials, owner approval, risk engine, gateway | essential for safety | none; never part of a search |
| Costs from displayed depth, dated fees, one cent, fresh books | essential for a true net figure | removes gains that cannot be had |
| 100 priced signals, 20 blocks, bound per tried point, sealed confirmation | essential against chance | a real small edge needs more hours |
| 24 starts, study budgets, profile ceiling, rotation | tuning, by the owner's record | decides how fast the domain is covered |
| Size and threshold proposals | simulation only | none until a separate qualification |

### Running the registered comparison

The rules in "Prospective comparison, registered before any fresh data" are unchanged; the software holds them as records and checks. This
release cannot run the comparison: its evaluator and its cycle accept only the two used days, so readiness always reports
`EVALUATOR_NOT_REGISTERED_FOR_THIS_SOURCE` for a new source. An hour first seen more than 7 days after it ended counts as filled in afterwards. A
qualifying point has at least 100 priced signals and a cautious net above zero after displayed cost and one cent, before fees; the confirmation
subtracts the fees. Simulated with a spread of 3 cents between hours, a point that earns nothing passes in
4.5 of 100 runs when one point is nominated, and a true net of about 0.65 cents is found in four of five runs.

1. Obtain written rights for one accumulating source, and dated fee evidence for its markets. Both are owner steps.
2. After each capture: `accrue --root R --inventory I --source-id ID --revision REV --feed NAME`, then `readiness --inventory I --read-hours H`. Name every
   feed at the first call; an hour is complete only with exactly one file of each declared feed. The inventory keeps an append-only log beside it, and a
   changed, missing or shortened one is refused. Both commands read no price.
3. Record rights and fees with `facts`. It takes an owner record of schema `s10-prospective-owner-record-v1` about this source and revision, and the bytes of the
   document it names. Any decision other than `RESEARCH_USE_GRANTED` or `SCHEDULE_VERIFIED` withdraws the fact and
   blocks the source; it also ends a frozen study at its next step. A record that is not later than the one held is refused.
4. When only the registration is missing, merge a small package that registers revision and dates in the evaluator and the cycle. Nobody reads a price before.
5. Readiness says `READY`. Run `freeze --inventory I --read-hours H --seed N --study D`. One inventory is frozen once; do not keep a second copy of it.
6. `view --inventory I --part search` makes the only data the two arms may read. Run both arms with rule set 3, separate state roots and all 24 starts.
7. `nominate` for each arm. Then `open` with the current list of read hours, `view --part confirmation` and `conclude`. Each of the three compares the plan with the
   frozen one and works out both nominations again from the search view and the two state roots, so a record that differs from them is refused; its time and `cpu_seconds` are statements of the operator; a negative control
   can never be nominated. `open` stops when a sealed hour was read meanwhile. `conclude` runs the native evaluator itself on the opened hours, stores its protocol, its
   output and the paired rows for each point, and accepts no report from anyone. Release and every Python file below `src` and `tools` must stay the same from step 5 on.

Every step may be repeated after an interruption: identical bytes are kept, different bytes are refused; `accrue` or `facts` must be the first step after its own
interruption. The plan, the one opening and the one result also lie
beside the inventory, so deleting a record of the study gives no second try; a result is measured again and must be the same. A result therefore binds source, plan, nomination, protocol,
evaluator output and paired hours. Not provable by software on one machine, and left to the operator: the clock, a true list of read hours, the opening record beside the inventory, one single inventory with the
records beside it, the raw folder staying closed outside a view, the owner's signature on a record, and the ledgers of both arms, which the service account writes. An older
copy of the inventory makes hours later or unusable, and the tool refuses one from before the last change of rights or fees. Older inventory and log together would hide such a change; restoring them is not allowed.

On 2026-12-24 the public source held 152 consecutive hours at most, with used
and sealed days inside. Status: BLOCKED. Result: UNKNOWN.

### Before the larger host is used

1. Karl confirms the upgrade. Until then every figure of that host is UNKNOWN.
2. The unchanged predecessor kit bb02524 and its first two real ticks come first.
3. Back up the state root. Install the exact merged release. `authorize` refuses below 6 CPUs or 15000 MiB.
4. Compare 3, 4 and 5 study workers on one used hour range and record wall time, CPU time and peak memory. The slice allows 400 percent CPU and 8 GB.
5. Keep a mechanism study alone in its start: it runs in one process, and its observation document may be at most 256 MiB. Its protocol
   names the admitted observation bytes since F01; no protocol without that field was ever used on admitted data.
6. Rollback: stop the timer, restore the backup, install the previous release.

Measured on the development PC, in a container without network: building the observations of one used hour with about 40 matches took about 105 s and 2.8 GB
at its peak. Hours are therefore built one after another. The study of such a document takes seconds.

## Recorded Learning Of Research Choices

S10-CAP-RECURSIVE-SELF-IMPROVEMENT-01 adds rule set 5, `s10-optimization-rules-v5`, selected only by a pilot of schema `s10-research-pilot-v5`. That record
has the fields of version 4 and `adaptation_profile`: `{schema_id, targets, max_jobs, policy_sha256}` with 1 to 24 jobs. It is off by default, and no record
of this kind exists. Rule sets 1 to 4 keep their bytes and meaning; a state root that used rule set 5 needs this release or a later one.

The loop: outcome in the ledger, comparison, one recorded decision, use by the next choice, later outcomes, return if they are worse. It is called adaptation,
because the economic `improvement_records` are something else: they judge profit, and nothing here touches them, the hurdle, a verdict, a budget or NO_TRADE.

| Target | First version | Candidates | One group | Least evidence, least gain | What it changes |
|---|---|---|---|---|---|
| `FORECAST_MAP` | `AS_ESTIMATED` | the two other maps of the feedback section | one later study | 6 studies and 20 labels, 0.005 Brier | how a raw forecast counts in the expected information |
| `STUDY_YIELD` | `EVERY_STUDY_COUNTS` | `OBSERVED_YIELD`, (readable + 1) / (finished + 2) for each mechanism | one finished study | 6 studies, 0.02 Brier | the order of eligible mechanisms; never zero, so none is shut out |
| `STUDY_WORKERS` | the owner's number | one worker less after RESOURCE_EXHAUSTED, one more after clean studies | one study of the displayed imbalance | none, it is a safety step | speed and memory; never below 3, never above the owner's number, no result |
| `ROLE_NOTES` | no note | one lesson for one of the eight askable roles | one matched pair of a real set | 8 cases, 0.1 of acceptance, cost at most 1.25 times | the working note in the next suggested case |

- **Doubt keeps the version in use.** A candidate needs the least gain, a mean above the noise floor (which grows with candidates and looks), a better later half and
  no more critical failures. Another look needs 3 more groups. An adopted version goes back when 2 or more later groups are worse on average.
- **One job for each tick**, before the study is chosen, never at the cost of a study start. After the last start the tick still does a due job, behind the
  stop file, the window, the host check and both floors.
- **The ledger is the only store.** One `ADAPTATION` entry holds the job. Folding the ledger works out the due job again, so an entry that was not due or says something
  else is `LEDGER_INVALID`, and a crash adopts nothing twice. A person who rewrites the whole file is not found; the ledger is no signature.
- **The owner approves exact thresholds and lessons** by `policy_sha256`. This release holds one object, ``cf0c325faa1d94f621fd3dd4217785769d3457f36b757fc02de70ec8ee483c04``.
- **Proposals change nothing.** A source blocked twice in a row with the same code becomes a repair proposal; a mechanism without evaluator or source, a refusal without a lesson
  and an unanswerable question become capability gaps with their blocker. Each goes when its cause goes. No code, skill, tool, source or permission is ever installed.
- `status` and `report` show for each subject the version, the groups so far, the last decision and why it waits.

| Evidence class | Meaning | What holds it today |
|---|---|---|
| `DESIGN_ONLY` | written, not run | the value of notes with a real account |
| `CONTROLLED_FIXTURE` | run through the native entry point on made data | every target, return, crash and refusal of this section |
| `AUTHORIZED_REAL_RUN` | run on the host or an account with an owner record | nothing of this section |
| `ECONOMIC_EVIDENCE` | net result on unread hours with dated fees | nothing in this repository |

### See the learning loop work

On Linux with the development requirements, from the root of a checkout. No network, account or private data. It takes one to two minutes.

1. `python -B -m pytest -q --basetemp=/tmp/learning tests/deployment/test_research_cycle.py -k "takes_back or survives_a_crash or workers_step"` prints `3 passed`.
   The tests drive the entry point of the timer, `run_research_cycle.py tick`, on a made state root. The first runs the real evaluator; the other two put a fixed answer in
   place of the study process.
2. The three ledgers stay on the disk. This command prints every recorded decision:

   ```
   python -c "import glob, json; [print(e['target'], e['decision'], e['new_version']) for p in sorted(glob.glob('/tmp/learning/test_*0/var/lib/polymarket/research_ops/ledger.jsonl')) for e in (json.loads(line)['entry'] for line in open(p)) if e['kind'] == 'ADAPTATION']"
   ```

   Expected, in this order:

   ```
   STUDY_YIELD REJECTED EVERY_STUDY_COUNTS
   FORECAST_MAP ADOPTED EARLIER_BASE_RATE
   FORECAST_MAP ROLLED_BACK AS_ESTIMATED
   STUDY_YIELD ADOPTED OBSERVED_YIELD
   STUDY_WORKERS STEPPED_DOWN 4
   STUDY_WORKERS STEPPED_DOWN 3
   STUDY_WORKERS STEPPED_UP 4
   STUDY_YIELD KEPT EVERY_STUDY_COUNTS
   ```

   Lines 1 to 3 are one ledger: a refused candidate, an adoption, and the return after worse results. Line 4 was adopted once although the tick died before and after
   writing it. The rest is the number of study workers, and one candidate that was better but not proven.

Another answer is a defect: do not read past it. On the host the same state is read with `run_research_cycle.py verify`, then `status`; before a version 5 record exists `status` has no `adaptation`.

## Sealed Evidence, Rule Set 6 And The Paper Programme

S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01 adds rule set 6, `s10-optimization-rules-v6`, selected only by a pilot of schema `s10-research-pilot-v6`. It has the fields of version 5, an adaptation profile of
schema `s10-adaptation-profile-v2` with `admitted_lessons`, and `evidence_profile`: `{schema_id, receipt_store, paper}`. It is off by default and no record of this kind exists.
Rule sets 1 to 5 keep their bytes and meaning.

The way of one fact: a typed need, a closed source card, one read, rows by fixed rules, comparison of independent origins, a sealed receipt, one role case or the ledger, a later outcome,
a changed order of sources. It has two halves that never meet in one process.

| Half | Unit | Network | Reads | Writes |
|---|---|---|---|---|
| Source broker | `polymarket-source-broker.service`, timer 02:15 UTC, both off until the owner enables them | public hosts of the cards only | the owner's list, `research_choices.json` | its own store `local_data/source_receipts` |
| Research tick | the existing cycle unit | none | that store and the frozen paper plan | its own state root |

- **The need** names question, role, topic, fields, authority, cutoff, age, least number of origins and requests. A field is `AUTHORITY` when the origin that the rule names said it,
  `CORROBORATED` when enough independent origins said the same, and otherwise `ONE_ORIGIN_ONLY`, `CONFLICT`, `STALE` or `MISSING`. Only the first two reach a role as a fact. A search result
  is `LISTED`: a lead, never a fact. Two cards of one origin are one voice.
- **Times.** The cutoff is compared with the date that a source states; `known_since` is the first time this reader had the bytes. A row without a date, or with only the day of the cutoff, that was read after the
  cutoff settles nothing; a cutoff at 23:59:59 holds its whole day. A release is the highest final version, a policy date comes only from a statement and never from minutes, and a role case refuses a receipt that is older than the need allows.
- **The reader** resolves a name itself, refuses every address that is not public, connects to exactly that address, and limits size and depth. A redirect
  is followed only by GET, at most three times, to an address of the same card. One question to one address ends after 25 seconds as a whole, also when the name lookup or the host hangs.
  That end is final: after it no lookup, connection or request is begun, every open connection is cut, and nothing late is taken as an answer. Only a lookup or a connection that had begun before may still finish, without a
  request; a connection has 10 seconds and its handshake another 10, the lookup has the limit of the system. The abandoned thread may notice the cut only after 10 seconds; it sends nothing. An interrupt in the very moment in which the reader sets this end is not covered.
  It has no cookie, account, proxy or form. A refusal of a host is kept for the whole time that the host asks for, also when that is longer than a day, and is not worked around. An address that holds nothing (404) stops only itself. An answer that ends before its announced length is no answer. A damaged file of the store stops only its own source or host: a waiting mark for an hour, anything else until the next answer. A need that still cannot be read is named with its code in `refused`, and the others go on; when none could be read, the unit fails. The one MCP tool is called only while the digest of its
  input form is the pinned one.
- **The owner's list** `/etc/polymarket/research-pilot/source_needs.json` holds at most 24 standing needs, `DAILY`, `WEEKLY` (Mondays) or `AFTER_FAILURE` with the name of one entry of
  `open_failures`. At most eight run, the rarer first. The daily, weekly and failure rhythm is provisional.
- **A find is quarantined.** A release, server, repository or paper becomes a candidate with one stable id. Nothing is installed, started or trusted; the
  [register](research_technology_register.md) records the decision of a person.
- **The tick** takes in at most 16 new receipts after working each out again from its raw bytes, runs the frozen paper plan offline when the record names one, and writes one `EVIDENCE`
  entry. An entry that the ledger would refuse is not written, and a damaged receipt is counted and left out. A choice that the present record leaves out goes back to its first
  version for the readers. A clock behind the last entry of an unfinished tick refuses with `CLOCK_WENT_BACK`. The paper step applies at most 200000 new market events; a longer backlog
  needs one run of the same plan by hand with a higher `--max-market-events`. Then it may do one adaptation job. The end of an idea never becomes another one.

| Target of the second policy | First version | Candidate | One group | Least evidence, least gain |
|---|---|---|---|---|
| `SOURCE_ORDER` | `CATALOG_ORDER` | `OBSERVED_ORDER`, the share of reads that gave a row | one receipt with two equally fitting sources really asked; an answer from the store is no new evidence | 12 receipts, 0.05 |
| `IDEA_MAP` | `AS_ESTIMATED` | the two other maps of the feedback section | one theme; after a decision only its later ends | 6 themes and 20 known ends, 0.005 Brier |

The four targets of the first policy stay. The second one, ``c7da2191307bb78f33894e956c00181ac5c3b96b72f642ad73e05086003e8536``, also changes when a proposed lesson counts: the reviewer
said `NO_OBJECTION`, the text passes the form checks, and its id stands in `admitted_lessons` because the owner read it. A missing or refused review is no consent. A lesson that leaves the
list expires.

**What the ledger proves.** A start of rule set 6 names the allowed starts and times; learning after the last start must be followed by the entry that says so; every version is worked out
again. `verify --witness=ORDINAL:SHA` compares the ledger with one line that the owner wrote down elsewhere from `status`, and works receipts and paper reports out again from their bytes.
Ended ideas must come out the same. When the paper journal has gone on since the last entry, the answer says so instead of `REPRODUCED`. A later release that changes a source card
refuses older receipts as `CATALOG_CHANGED`; verify them with the release that wrote them. A release that takes a card away cannot read a ledger that holds a receipt of it.
Without such a witness a person who rewrites the whole folder is not found. The ledger is no signature.

**What the recorded public checks showed.** One run on 2026-12-26 from one computer; no test of a market and no statistical proof.

- More than one source against the first card alone: the seven easy tasks came out right both ways, also the five that nobody had seen before (not E5 and E7). Of seven difficult ones the broker handled five and gave
  no wrong value; one card handled two and gave two wrong values: a version of another project, and a temperature 16 minutes old where the task allowed one second. The broker sent 20 requests, one card 11 for the 11
  tasks in which it asked. All three tasks more need a second source or a check that one card alone does not make by design. In three difficult tasks the check itself marked one source as refused; no host refused.
  While one of only two origins is refused, a need for two origins stays a gap. The right values of E6, E7, H4 and H7 came from the hosts of the answers, so these tasks test reading and not truth.
- A second place for papers: `arxiv-search` and `openalex-search` each found six of six, Crossref one. All six are on arXiv, which favours that card.
- Sixteen real receipts, twelve with two origins, went through the native case and one native tick of a made state root. `SOURCE_ORDER` looked at them and kept `CATALOG_ORDER`: both sources always answered, so the
  other order gained nothing. Adoption and the way back are shown on made receipts only.

`research_status.json` is written after each tick, also a blocked or failed one, and by `stop`, for the read-only cockpit. `RESEARCH_CYCLE_UNIT_MISMATCH` also covers the two new units.

**Rollback.** `systemctl disable --now polymarket-source-broker.timer` ends the reads; the tick goes on without new receipts. A state root that used rule set 6 needs this release or a later one,
so restore the backup of the state root before an older release is installed.

### Open activation steps

Merging a package activates nothing. Each step waits for its owner; none is done by this repository, a timer or a role. The order is the order of the table.

| Step | Owner | Command or trigger | State | Evidence class when done |
|---|---|---|---|---|
| Confirm the larger host | Karl | The host upgrade is paid and shows at least 6 CPUs and 15000 MiB | OPEN | `AUTHORIZED_REAL_RUN` |
| First pilot with the unchanged kit bb02524, two real ticks | Karl | The commands of that kit, then `run_research_cycle.py verify` and `report` | OPEN | `AUTHORIZED_REAL_RUN` |
| Install one exact merged release | Karl | After the two ticks; the steps of "Before the larger host is used" | WAITS_FOR_THE_STEP_BEFORE | `AUTHORIZED_REAL_RUN` |
| Owner record of version 4 or 5, or 6 for evidence and the paper programme | Karl | `run_research_cycle.py authorize --record FILE` | WAITS_FOR_THE_STEP_BEFORE | `AUTHORIZED_REAL_RUN` |
| Daily public reads | Karl | Read the terms of each card, write `source_needs.json`, run the service once by hand, then `systemctl enable --now polymarket-source-broker.timer` | WAITS_FOR_THE_STEP_BEFORE | `AUTHORIZED_REAL_RUN` |
| First paper run with uncertain ideas | Karl | A frozen version 2 plan in a new run directory, fresh books of a source that may be used, and dated fee bounds, named in a version 6 record. Books that nobody can trade on are handled since S10-CAP-PAPER-BOOK-GAP-CLOSURE-01 (D009) | WAITS_FOR_THE_STEP_BEFORE | `AUTHORIZED_REAL_RUN` |
| First specialist set with notes | Karl | A pair that `report` suggests; quota admission and a grant for this one set | WAITS_FOR_THE_STEP_BEFORE | `AUTHORIZED_REAL_RUN` |
| Written rights for one accumulating source, dated fees | Karl | `run_prospective_research.py facts` with both owner records | OPEN | `AUTHORIZED_REAL_RUN` |
| Register that source and its dates | a separate package | `run_prospective_research.py readiness` names only the registration | WAITS_FOR_THE_STEP_BEFORE | `CONTROLLED_FIXTURE` |
| Registered comparison over 240 unread hours | Karl | `run_prospective_research.py freeze` after readiness says `READY` | WAITS_FOR_THE_STEP_BEFORE | `ECONOMIC_EVIDENCE` |
| Fresh Codex startup check on the accepted head | Karl | From 2026-12-26, when the account is free; `check_skill_registry.py receipt` says `STARTUP_COMPLETE` | OPEN | `AUTHORIZED_REAL_RUN` |
| Decide on skills that never ran | Karl | `check_skill_registry.py usage`; six of 53 had no run in 182 sessions on 2026-12-25 | OPEN | `AUTHORIZED_REAL_RUN` |
| Recurring maintenance session with a measured goal | Karl | Goal: the slowest hosted test job below 1800 s with the same tests, from 2418 s | OPEN | `AUTHORIZED_REAL_RUN` |

A source is never registered in general or ahead of time: a source chosen after its prices were seen proves nothing.

## Activation And Successor Boundary

Post-merge activation must separately prove exact merged-main deployment,
resource floor, unit validity, telemetry after reboot, slice controls, bounded
public smoke or truthful inconclusive status, backup, isolated restore, release/
state survival, SSH-only inbound firewall, and absence of credentials. Evidence
is sanitized and untracked.

Research hosting may now precede weather DATA-03 completion and candidate-specific
WP172. A real candidate still requires qualification, WP170, WP172, and a later
execution coexistence/hardening proof before production-hosted serious paper
or live consideration. DATA-03 remains unchanged on its current operator system.
