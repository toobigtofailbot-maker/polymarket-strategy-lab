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
| `/var/lib/polymarket/owner_private` | credential slot, selection file, chat grant and the two operator records; nothing else and nowhere else |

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
| 11 Size of the host (PENDING) | Before any research work: at least 6 processors, 15000 MiB of memory, 70 GiB free, slice 400 percent and 8 GB | Read them on the host | One value below | No research work on this host |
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
