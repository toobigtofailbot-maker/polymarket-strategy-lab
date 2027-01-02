# Research Platform Runtime Baseline

This directory implements the credential-free, zero-capital S10-DEPLOY-01
research-host baseline for Ubuntu 24.04 x86-64. It does not activate trading,
paper sessions, Hermes, Alpha campaigns, product collectors, DATA-03,
authenticated clients, or live execution.

The operator builds a release from a clean exact commit with
`runtime_baseline.py build-release`, transfers it with human-controlled SSH
tooling, and runs `bootstrap_ubuntu_24_04.sh` as root with explicit
`--release-dir`, `--expected-sha`, and `--ssh-port` arguments. The VPS does not
need Git credentials and does not clone the private repository.

Persistent research state lives under `/var/lib/polymarket`. Releases live at
`/opt/polymarket/releases/<sha>` and become immutable after activation;
`/opt/polymarket/current` changes atomically. The active release's `local_data`
is a symlink to `/var/lib/polymarket/local_data`. The only recurring scheduler
installed by this package is the once-per-minute sanitized host telemetry timer.

Backup and restore verification are explicit operator commands. Restore drills
write only beneath `/var/lib/polymarket/restore_drills` and never overwrite or
promote active state.

The frozen public smoke is a post-merge foreground bounded unauthenticated read
using `tools/polymarket/run_public_market_truth.py`. It must run via finite
`systemd-run --wait --collect --slice=polymarket-research.slice`. Network or
source unavailability produces `BASELINE_INCONCLUSIVE`, never a source or
candidate failure. PASS requires a duration-expired receipt with empty errors and
positive actual raw, normalized, and stored-byte counts; capacity remains
inconclusive unless that smoke passes and required interval telemetry is complete.

Bootstrap creates or reuses the venv, repairs a partial environment when installed
project metadata is missing, requires dependency consistency, and avoids a
redundant install for a complete environment. It installs the base project only
(no cockpit extra), verifies that UFW's effective inbound `ALLOW`/`LIMIT`
permission set is only the supplied SSH TCP port with no routed/FWD permission,
and routes expected operational failures through sanitized closed JSON codes.

## Execution-Host Substrate (S10-DEPLOY-EXEC-01)

S10-DEPLOY-EXEC-01 extends this baseline without replacing it; its contract is
`docs/execution_host_runtime_contract.md`. It adds five closed, credential-free
subcommands to `runtime_baseline.py`:

- `execution-host-bind` verifies the exact active release and atomically writes the
  canonical, timestamp-free `polymarket-execution-host-binding` (pseudonymous
  `pmhost-v1` host id, release SHA, release manifest hash, critical-probe unit hash).
- `execution-host-currentness` re-derives host and boot identity (`pmboot-v1`) and
  fails closed on any host, release, current-symlink, manifest or unit mismatch;
  `--strict --ssh-port` also requires synchronized NTP, exact SSH-only UFW and the
  persistent state layout. It never mutates the host.
- `critical-probe` is the non-economic heartbeat run by
  `polymarket-execution-critical-probe.service` in `polymarket-critical.slice`
  (`Restart=on-failure`, `RestartSec=1s`, no network, no environment, no credentials).
  Its heartbeat and finite 60-second proof samples are ephemeral evidence under
  `/var/lib/polymarket/execution_host`; a second concurrent writer fails closed.
- `execution-host-coexistence-evaluate` returns one closed research-versus-critical
  disposition (`C8G_EXECUTION_HOST_SUFFICIENT`, `UPGRADE_ELIGIBLE:CRITICAL_DEADLINE`,
  `UPGRADE_ELIGIBLE:CRITICAL_DEGRADATION`, `UPGRADE_ELIGIBLE:MEMORY|CPU|DISK|IO` or
  `EXECUTION_HOST_INCONCLUSIVE`); malformed evidence is always inconclusive.
- `execution-host-terminal-evaluate` maps one sanitized real Phase-B evidence document
  to `EXECUTION_HOST_PROVEN_C8G`,
  `EXECUTION_HOST_EVIDENCE_COMPLETE_UPGRADE_ELIGIBLE:<reason>` or
  `EXECUTION_HOST_INCONCLUSIVE`; none of these implies live readiness.

Bootstrap installs, verifies and hashes the probe unit, creates
`/var/lib/polymarket/execution_host` (`polymarket:polymarket`, 0750), and leaves the
probe disabled and inactive. It never writes the execution-host binding; that is an
explicit step of the separately authorized Phase-B host proof. No upgrade, purchase or
extra host is ever automatic, and nothing here grants account, order, capital or live
authority.

## Optional private Control Center (S10-CC-PROD-01)

The production contract is `docs/control_center_production_contract.md`. The only
new substrate is the dormant `systemd/polymarket-control-center.service` template;
the base bootstrap, immutable tracked release verifier, SSH-only firewall, slices,
telemetry, critical probe and backup/recovery are unchanged. Bootstrap neither
installs nor starts this optional service.

Build the locked Node 24.18.0 frontend from the exact verified release source SHA
in a separate build workspace; stage/digest-check assets outside the tracked release
at `/var/lib/polymarket/control_center/assets/<exact-sha>/dist`. Verify the original
release again. Only a separately authorized host operator installs/checks the pinned
cockpit extras in the existing `.venv` and restores root ownership and runtime
non-writability. Supply the three required absolute nonsecret store/dist paths via
root-owned `/etc/polymarket/deployment/control-center.env`; optional stores are not
guessed. Validate systemd and enforce localhost-only network/read-only sandboxing
before any installation or start.

Private Tailscale Serve, narrow grants/ACL, allowed-versus-denied access, GET/API/SSE,
restart/reboot and rollback are Karl-only post-merge operator gates. Never Funnel,
public ingress, command enablement or economic authority. See the production
contract for exact build/config and separately gated activation procedure.

## Owner steps for the private Control Center (S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01)

Every step below is PENDING: this package touched no host, account, provider or private network. A step starts only after
the one before it has passed and the owner has allowed it. A failed check stops the order; use the way back of that step.
Never type a secret into an address, a command line, a log or a chat.

Fixed places, all of the user `polymarket`, folders 0700 and files 0600:

| Place | Holds |
|---|---|
| `/var/lib/polymarket/control_center/owner/access.json` | digest, id and end of the owner sign-in; the server reads it |
| `/var/lib/polymarket/control_center/chat` | records of the conversation |
| `/var/lib/polymarket/control_center/chat_provider` | hand-over between the server and the attended command, and the journal of each window |
| `/var/lib/polymarket/owner_private` | credential slot, selection file, chat grant and the two operator records; the models service of the paper system adds and removes its derived ones. Nothing else and nowhere else: no backup holds this folder; after a restore the owner signs in again and puts back the same selection file, or signs a new record |

The server and the attended command run as the same system user. The drop-in hides `/var/lib/polymarket/owner_private` from
the server. That is an added barrier and no complete separation. The unit does not start while that folder is missing.

| Step | Do | Check | Stop | Way back |
|---|---|---|---|---|
| 1 Backup (PENDING) | Make a backup with `runtime_baseline.py` and restore it into a drill folder | The restored files have the same digests | Any difference | None needed; the active state is not touched |
| 2 Exact release (PENDING) | Take the accepted merge commit, tag it, build the release and the page from this one commit | `verify-release` passes, and the page digests equal the inventory | Another commit, an extra file or another digest | Keep `/opt/polymarket/current` on the earlier release |
| 3 Paths and rights (PENDING) | Make the folders of the table above | Owner `polymarket`, 0700; no link in the path | Any other owner, mode or link | Remove only the new empty folders |
| 4 Owner secret (PENDING) | In a real terminal: `python -m src.operator_cockpit_access --new FILE --owner-id ID --days 30` | The file has mode 0600; the secret is in the password manager and in no history, file or log | The command refuses, or the secret was shown elsewhere | Delete the file and make a new one; every session ends |
| 5 Read-only start (PENDING) | Install and start the base unit alone, without the drop-in | Listens only on `127.0.0.1:8000`; pages load; commands disabled; `systemd-analyze verify` is clean | A public listener, a write, or no IP filter in the kernel | `systemctl stop` and `disable` |
| 6 SSH tunnel (PENDING) | `ssh -N -L 8000:127.0.0.1:8000 USER@HOST`, open `http://127.0.0.1:8000` | Every page and the refresh stream work, also on the phone | Any page fails | End the tunnel; this way stays the first choice |
| 7 Private HTTPS (PENDING) | Candidate: Tailscale Serve. Prepare only the name, the access rule of the tailnet and its HTTPS certificates. Do not run `tailscale serve` yet: without the drop-in the server asks nobody for a session. Never Funnel | `tailscale serve status` shows no entry, and the rule allows only the devices of the owner | Any entry, or a wider rule | Take the access rule back |
| 8 Drop-in (PENDING) | Add the three values below to the environment file, install `polymarket-control-center-owner.conf` as a drop-in and restart. Then on the host `curl -s -H "Host: foreign.test" http://127.0.0.1:8000/api/health` must answer 421 `HOST_REFUSED`. Only then `tailscale serve --bg 8000` | `systemctl cat` shows one start line; `systemd-analyze verify` is clean; only a device of the owner reaches the name; the open questions below have their expected answers | One other answer, or any page with data before the sign-in | First `tailscale serve --https=443 127.0.0.1:8000 off`; `tailscale serve status` must show no entry, else `tailscale serve reset`. Remove the drop-in only after that, then `daemon-reload` and restart |
| 9 Health and stop (PENDING) | Restart, stop and start once more; read `systemctl status` and the journal | Sessions are gone after a restart, a stop ends within about five seconds, no secret in the journal | A hanging stop or a secret in a log | Stop the unit |
| 10 Rollback drill (PENDING) | First `tailscale serve --https=443 127.0.0.1:8000 off`, because an earlier release may have no sign-in; `tailscale serve status` must show no entry. Then remove the drop-in, whose flags the earlier release does not know, and `daemon-reload`. Point back to the earlier release and page, then forward again, and repeat step 8 | Both starts are clean, stores are unchanged | A changed store | Restore from step 1 |
| 11 Size of the host (PENDING) | Before any research work: at least 6 processors, 15000 MiB of memory, 40 GiB free, slice 400 percent and 8 GB | Read them on the host | One value below | No research work on this host |
| 12 Pinned pilot (PENDING) | The kit of commit `bb025244573bf73e762fc426d3c697072ea5cfa5` with its two real ticks comes first | Existing valid evidence is checked, not made again or reset | A failed tick or a damaged record | The stop of that kit |
| 13 New release (PENDING) | Switch the research release only after step 12 | `execution-host-currentness` passes | Any mismatch | `current` back to the earlier release |
| 14 Under load (PENDING) | Phone and SSH, restart, stop, disk load, one real store beside the research tick, then 3, 4 and 5 workers | Page reads and the critical probe keep their limits; write down the times | Swap, a missed probe or a late tick | Fewer workers, or stop the Control Center |
| 15 One real answer (PENDING) | Only at the end: the owner shows entitlement, budget and quota, and grants one window with one turn, as below | One `TURN` with state `ANSWERED` and one request in the terminal. Then on the page the same question says "Answered", names the model and has at least one line under Backed by records. The terminal alone proves only that a text came | Any other end, also "Reply refused" or no backed line on the page; nothing is repeated | End the command; the state is again `PROVIDER_NOT_AUTHORIZED` |

Values for step 8 in `/etc/polymarket/deployment/control-center.env`, no secret among them:

```text
PM_CC_OWNER_ACCESS_FILE=/var/lib/polymarket/control_center/owner/access.json
PM_CC_OWNER_PUBLIC_ORIGIN=https://NAME-EXACTLY-AS-THE-BROWSER-SHOWS-IT
PM_CC_CHAT_HERMES_ROOT=/absolute/path/of/the/pinned/hermes
```

The documents of Tailscale Serve do not say how it passes three things on. These questions are open until step 8, and each
other answer stops it:

| Open question | Test | Expected |
|---|---|---|
| Which Host reaches the server | read a page before the sign-in | 401 `OWNER_SESSION_REQUIRED`. 421 `HOST_REFUSED` or 403 `PROXY_REFUSED` means that the proxy changes the Host: do not use it |
| Are forwarding headers added | sign in, then look at the command area | reads work, commands answer 403 `COMMANDS_LOCAL_ONLY` |
| Does the stream pass without a delay | open a page and wait 20 seconds; then sign out | auto-refresh says Connected, and it ends with the session |

**One window for real answers (step 15).** `python -B tools/alpha/run_control_center_chat.py describe --pin-root DIR --selection FILE`
prints the values that the grant must name; with `--grant FILE` it also prints the two aliases for the operator records. It
grants nothing. The owner writes grant and records. `serve` runs in a terminal of the owner, as the user `polymarket`, for at
most 900 seconds, and ends with it, with Ctrl-C and with a lost terminal; `--directory` is the folder `chat_provider`, `--work-root` a private folder outside the release and outside
the hidden one. Know before you start it:

- Cost per answer is UNKNOWN on this route. A grant that does not accept that is refused.
- The turns of a chat window are not in the quota ledger of the specialists, but the account has one quota for both. Do not grant
  both at the same time.
- One grant opens one window. `CHAT_WINDOW_CONSUMED` says that it is used. `PUBLICATION_AMBIGUOUS` can mean the same, or a failed write:
  use a new grant.
- A crash in the middle of a credential refresh leaves the slot pending for every lane, the pilot too. Repair the slot first.
- The first failed turn ends the window. Nothing is sent again.

## Owner steps for the autonomous paper system (S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01)

Contract: `docs/autonomous_paper_system_contract.md`. Three services run paper cycles without a person: `collect` (public pages and one
stream), `step` (cycles, simulated orders, status; no network) and `models` (role pairs and the owner's questions). Every step is
PENDING: the package touched no host, account or provider. Finished software is not a running system, and a running system is no
evidence of performance. A failed check stops the order.

`P` below is `/opt/polymarket/current/.venv/bin/python -B /opt/polymarket/current/tools/deployment/run_autonomous_paper.py`. The
services and `status`, `stop`, `verify` run as the user `polymarket`; `authorize`, `resume` and `revoke` as root.

| Place | Holds |
|---|---|
| `/etc/polymarket/autonomous-paper` | the one standing record and the list of revoked ones, written only by root through `P authorize` and `P revoke` |
| `/var/lib/polymarket/autonomous_paper` | sealed segments, journal, cycles, tasks, results, status; user `polymarket`, 0700 |
| `/var/lib/polymarket/model_quota` | `eligibility.json`, `policy.json`, `snapshot.json` and an empty `ledger.jsonl`; `polymarket`, 0700 |

The model calls work in the private `/tmp` of their unit. The path reaches the model, so a folder that names the home of the account, such as one below
`/var/lib/polymarket`, is refused with `PROVIDER_WORK_ROOT_NOT_NEUTRAL` and no task is begun.

| Step | Do | Check | Stop | Way back |
|---|---|---|---|---|
| A1 Pilot (PENDING) | Let the offline pilot of commit `bb025244573bf73e762fc426d3c697072ea5cfa5` finish its two ticks and keep its files | Both reports exist and are unchanged; nothing is made again | A failed tick or a damaged record | The stop of that kit |
| A2 Backup and release (PENDING) | Steps 1, 2 and 13 of the section above with the accepted merge commit; then `daemon-reload` | `execution-host-currentness` passes and names this commit | Any mismatch | `current` back to the earlier release |
| A3 Folders (PENDING) | Make the two folders below `/var/lib/polymarket` of the table above, and those of the Control Center | Owner `polymarket`, 0700, no link | Any other owner, mode or link | Remove only the new empty folders |
| A4 Record without a provider (PENDING) | `P template > draft.json`; fill in every owner value, provider route `OFF`; `P authorize --record draft.json` in a real terminal and type the digest of the file | `RECORD_INSTALLED` with the same digest | A refusal: its code names the field | `P revoke`; it ends this record for good |
| A5 Collector (PENDING) | Install the three unit files, `systemd-analyze verify` them, start only `polymarket-autonomous-collect` | After one segment (15 minutes in the template) one sealed segment with reason `SEGMENT_TIME` and rows above zero; the critical probe keeps its limit | `SOURCE_REFUSED`: the source said no. Never try again before the rights are clear | `systemctl stop`; sealed segments stay |
| A6 Step (PENDING) | Start `polymarket-autonomous-step` | `P status` younger than one minute; a finished cycle that says `NO_SIGNAL`; `P verify` says `VERIFIED` | `step` is `REFUSED` with a code. It repairs nothing by itself | `systemctl stop`; keep all files for the question why |
| A7 View (PENDING) | Install the owner drop-in of step 8 above; it reads the status file | Operations shows the condition, `REAL_PUBLIC_DATA`, `SIMULATED_EXECUTION`, for the models `OFF`, and for each role `PROVIDER_OFF`, also on the phone. After `P stop` it says stopped | A healthy word for a stopped or old state | Remove the drop-in |
| A8 Sign-in, pinned Hermes and quota (PENDING) | A slot with its own sign-in, `selection.json`, the pinned checkout and the three quota files; `PM_AP_PIN_ROOT=/absolute/path/of/the/pinned/hermes` in `/etc/polymarket/deployment/autonomous-models.env` | Purchased credits are off in the account; the model is visible; modes 0700 and 0600 | One of the four statements of the record is not true | Delete the slot and sign the session out |
| A9 Record with a provider (PENDING) | Fill in `provider`, `P stop`, `P authorize` the new record, `P resume`, `systemctl restart` all three units: a unit that still runs under the old record would only end | `P status` names the new record; the first claim is in the ledger and has its end | `DEFERRED_*`, a second claim for one task, or usage that the account shows and the ledger does not | `P revoke`, then step A4 |
| A10 One question (PENDING) | Ask one question on the page | `Answered`, with at least one line under Backed by records; the turn is in the same ledger | Any other end; nothing is repeated by itself | Stop the models unit; pages and paper cycles go on |
| A11 Watching for 24 hours (PENDING) | Restart each unit once and the host once; look at the page four times | No doubled cycle, order, fill or claim; `P verify` says `VERIFIED`; no swap; free space as planned | One doubled effect or `VERIFIED` missing | `P stop`, keep the files |
| A12 Start with the host (PENDING) | `systemctl enable` the three units | They come back after a restart of the host | One stays away | `systemctl disable` |
| A13 Way back (PENDING) | `P stop`, stop and disable the three units and `polymarket-local-notes.timer`, take `--research-status` and `--local-notes` out of the drop-in, because an earlier release may not know them, then `current` to the earlier release, `daemon-reload` and `systemctl restart polymarket-control-center`. If its collector is to run again, move `collect/state.json` away first | The earlier pages work; all files of the paper system are unchanged | A changed file | Restore from step A2 |

A unit that ends with `NOT_ALLOWED` or `ENDED` says why in its journal and is not started again by systemd: after a new record start it by
hand. A new release needs a new record, because a record names its release. A full disk or another file error ends a unit with code 1;
after five such ends in 30 minutes systemd leaves it down and the page shows it as `STALE`: remove the cause, then start it by hand.

What only the owner decides, each value written into the record: unattended use of the account, purchased credits off, the visible model
and the unknown cost per answer; the right to use the market source; the bound of the fee; virtual money, sizes and limits; which
topics, sources and markets; shares of the allowance; the last day for entries and the end. Know before:

- A topic asks for a fact and never for a headline, because a headline is only a lead: `monetary_statement_date` for the Fed, `ecb_decision_date` with
  `params: {"year": "…"}` for the ECB. The year is that of the last decision, and a new record follows the year. The record is refused otherwise.
- `tag_ids` keeps the reading of markets to the lists of these tags: `["159", "100448"]` for Fed and ECB. An empty list reads all markets, and one round through
  them takes hours.
- A `collect/state.json` of an earlier release is refused as `COLLECT_STATE_INVALID`. It only holds the place in the list: stop the collector and move this one file away.
- The charge per plan in `policy.json` must be an upper bound for one role plan **and** for two full turns of the conversation. A turn is
  counted as half a plan, but its native limits are larger (48000 tokens against 8000). A charge that is too low makes the sum too low.
- The allowance counts only what this system asked. Codex and other sessions on the same account are not seen: leave room for them. The
  page always says `UNKNOWN` for what the account has left.
- An exit is an order as well. A new record with a smaller `max_single_order_notional` can refuse the sale of a larger position; it then
  stays until its market ends. Lower the limits only when no position is larger.
- A new record may not select fewer markets than there are open entries; held markets are always read again.
- Version 2 of the record signs the paper policy: the bootstrap, first values of what may be learned, `adaptation` and `size_multiplier_signed`. Its meaning is in section 12 of the contract. Read these numbers before signing; `adaptation` `OFF` keeps every value fixed.
- Version 3 adds more places and a stage for each topic; its meaning is in section 13 of the contract. There is no way back: after it, a record of version 1 or 2 is refused (`RECORD_OLDER_THAN_THE_LAST`), and an earlier release cannot read it. Know this before signing.
- Topics on the central banks should ask for the rate as well as the day: `fed_target_range` beside `monetary_statement_date`, `ecb_key_rates` beside `ecb_decision_date`. Then `cards` needs `fed-target-range-page` and `ecb-key-rates-page` as well, and three requests for one question keep the second page for the day as a reserve.
- Nothing recorded is deleted any more. When packing is not enough the collector waits as `STORAGE_LIMIT`: give it room or a higher `storage.max_bytes` in a new record.
- `P stop` begins nothing new, sales neither. For sales only, let `entries_until` pass.
- The offline tick and this system share the one slot and its lock. Do not run both with a provider.

### Check, backup and long observation (S10-XL-FINAL-PAPER-ACTIVATION-03)

| Step | Do | Check | Stop | Way back |
|---|---|---|---|---|
| B1 Room (PENDING) | `df -B1 /var/lib/polymarket` before the new release and again after its backup and restore test | At least 70 GiB free both times | Less | No deployment |
| B2 Check (PENDING) | Install `polymarket-paper-check.service` and `.timer`, `daemon-reload`, start the service once, then `systemctl enable --now polymarket-paper-check.timer` | `P status` shows `checked` with `VERIFIED` and `EVERYTHING`; the next one says `SINCE_THE_LAST` | `REFUSED` on the page | `systemctl disable --now polymarket-paper-check.timer`; `P verify` by hand |
| B3 Backup (PENDING) | First, as root, `runuser -u polymarket -- find /var/lib/polymarket ! -readable` outside `backups`, `restore_drills` and `owner_private` must list nothing: on 2026-12-31 it listed `raw_archive`, which moves out of the folder, and three `terminal_input.json` below `execution_host`, which get the group `polymarket`. Then the same with `polymarket-paper-backup.service` and `.timer`, never by hand as root; then, as user `polymarket`, `restore-verify` of the new backup into a drill folder `D`, and as root `verify` over the restored copy: `systemd-run --pipe --wait -p User=polymarket -p PrivateNetwork=true -p BindPaths=D/autonomous_paper:/var/lib/polymarket/autonomous_paper -p BindPaths=D/model_quota:/var/lib/polymarket/model_quota /opt/polymarket/current/.venv/bin/python -B /opt/polymarket/current/tools/deployment/run_autonomous_paper.py verify` | One backup `daily-` of the day in less than 60 minutes, its restore equals its manifest, `verify` over the restored copy says `VERIFIED`, the next check of the live state says `VERIFIED` too, `saved_bytes` is 0 or explained | Another result, a longer time or less than 70 GiB free | Disable the timer; the backups stay |
| B4 Samples (PENDING) | Nothing to install: the timer of the host telemetry of this release writes them | The last line of `telemetry/host.jsonl` has `paper` with the boot of now and three units | `null` for a unit or the status | None needed |
| B5 Updates of the system (PENDING, the owner decides) | On 2026-12-31 at 06:29:52 UTC an automatic update of a system library restarted all four services and ended an observation of 24 hours. Choose: keep it and accept such restarts, or name the `polymarket-` units in a file below `/etc/needrestart/conf.d` so that only their restart waits for a planned moment | `needrestart -r l`, which only lists, names the units and restarts none | Security updates themselves must stay on | Remove the file |
| B6 Acceptance and observation (PENDING) | After B1 to B5 and every drill that disturbs the bot on purpose (stop and resume, a restart and a hard kill of each unit, the provider and the feed taken away and given back, a backup beside the running bot and its restore, one reboot), name one start time T0 | OA-12, the first operational acceptance: 12 hours from T0 with samples, one boot, one start of each unit, one release and one record, at least 44 finished cycles, no claim left open beyond its time, `VERIFIED` by the timer and at both ends. F12: the same run over 24 hours from the same T0. OA-12 is not F12 and is never told as it; neither says anything about F13 or F14, whose sample and time stay | Any restart ends both for the hours not yet reached; a failed drill is repaired and repeated before T0 | A new start time |
| B7 Length of a later acceptance | The kind of the change decides: a document or page text, targeted tests only; a small repair in one path, its drill, a kill, a restore and 2 hours; a new feature in research, forecast or paper orders, all drills and 6 hours; storage, journal, backup, start order or risk limits, all drills and 12 hours, then on to 24 | The length stands in the report with the kind | No change may name a kind below the strictest path that it touches. Where F12 is required, no length of this row stands in its place | None needed |

Backups and restore drills made before S10-XL-FINAL-PAPER-ACTIVATION-03 may hold a copy of `owner_private`; they belong to root with mode 0700, must stay so and must not leave the server. Daily backups share unchanged files with each other by hard links and never with the live state. The services go on while a backup is made. A backup that was made in the middle of a cycle names that cycle in `open_cycles_without_run`; after its restore the step service works the cycle out again. `RETENTION_BLOCKED` names a backup, or a folder below `backups/saved`, that is not what its manifest says; the unit fails each day until a person has moved that folder to another place. Find the cause first, delete nothing and change no file by hand. Copy one to another disk with its whole content before that disk is given away. A real restore, one that the services go on from, is made as user `polymarket` with `umask 077`: the models service refuses a `model_quota` that others can open (`QUOTA_ROOT_UNSAFE`), and `verify` does not look at that.

## Owner steps for the local model (S10-XL-OPERATIONAL-CLOSURE-02)

Contract: `docs/hybrid_intelligence_contract.md`. The local model only words counted figures. Paper cycles, roles and pages do not need it: leave these steps out and nothing else changes. All as root, every step PENDING.

| Step | Do | Check | Stop | Way back |
|---|---|---|---|---|
| L1 Files (PENDING) | `install -d -m 0755 /opt/polymarket/local_model`; put `llama-server` and `model.gguf` of the pins below there, owner root, modes 0755 and 0644; write their digests with absolute paths into `SHA256SUMS` | `sha256sum --check /opt/polymarket/local_model/SHA256SUMS`, and both digests equal the pins below | Another digest | Remove the folder |
| L2 State (PENDING) | `install -d -m 0700 -o polymarket -g polymarket /var/lib/polymarket/local_notes` | Owner and mode | A link in the path | Remove the new empty folder |
| L3 Units (PENDING) | Install `polymarket-local.slice`, `polymarket-local-model.service`, `polymarket-local-notes.service` and `polymarket-local-notes.timer`, `daemon-reload` | `systemd-analyze verify` is clean | A warning about one of the four | Remove the four files |
| L4 One note (PENDING) | `systemctl start polymarket-local-notes` | Operations shows a note with its figures, or the reason why there is none; afterwards `systemctl is-active polymarket-local-model` says `inactive` | The model stays active, swap grows, or the page gets slow | `systemctl stop polymarket-local-notes polymarket-local-model` |
| L5 Timer (PENDING) | `systemctl enable --now polymarket-local-notes.timer` | `systemctl list-timers` names the next time | A note beside the research cycle | `systemctl disable --now polymarket-local-notes.timer` |

| File | Source | SHA-256 |
|---|---|---|
| `model.gguf` | `K2-Horizon-7B-Q5_K_M.gguf`, repository `IFM/K2-Horizon-7B-GGUF` at `e8af51bf1a8cd34d52cd3c824301cfcb8565324b`, Apache 2.0, 6.02 GiB | `92a43adc88319346721e15bd8381ff7b6d31c4570a1c090ab8f75f665d92caee` |
| `llama-server` | llama.cpp v1.2.0, commit `7b923e60af99239b876f33c192b736623ab573cf`, built as below; needs a processor with AVX-512 | `9b9db678a269e31f578e9b87a204ebbd57a3df6036712f0ffb1b8966d062e55e` |

Build of `llama-server` in a clean `ubuntu:24.04` with g++, cmake and ninja, then `strip`. It leaves out TLS, the web page, started programs and remote work:

```text
cmake -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DGGML_RPC=OFF -DGGML_OPENMP=OFF
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF
  -DLLAMA_OPENSSL=OFF -DLLAMA_SUBPROCESS=OFF -DLLAMA_BUILD_IS_DEV=OFF
  -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON -DGGML_AVX512=ON
```

Another compiler gives other bytes: then check the new file with the tests of the contract before its digest goes into `SHA256SUMS`.
