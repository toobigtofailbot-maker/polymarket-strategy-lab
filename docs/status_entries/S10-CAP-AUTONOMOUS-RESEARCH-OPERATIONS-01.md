# S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 status entry

## Identity and authority

- WP ID: S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 (revision R3, SIDE27 Amendment 01; the R1 and R2 pairs are retired)
- Branch: claude/s10-cap-autonomous-research-operations-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 1ec6c37e9a0494cc3872e23aaabecdd8c10684ec (PR #307 merge, head 9ba97367eec1a20a736e7920f1c6b8af6d052045).
- Committed prompt SHA-256 b15ca4eb46e792a5673aef95212c119755df5b6d2c4830711d2a8f8908d2b396.
- Committed spec SHA-256 049f24f95ff55137be24d95090cc3618d0f11412d90421774fcf25349413056f.
- Independent certificate (SIDE27): result PASS, twelve lenses, bound to the prompt, spec and base above; installed unchanged at
  `docs/wp_specs/S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01/draftability_certificate.json` before any Amendment 01 product edit.
- XL by Karl's explicit authorization of Amendment 01 as a 21-path package.
- Native readiness with the certificate: IMPLEMENTATION_READY, PROTECTED, no findings; exact spec guard PASS.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: Karl alone. No self-certification, no deployment of this head to the host before merge.

Exact twenty-one paths of the frozen pair. No workflow, dependency, lock, provider, venue, account, order, paper or execution file
changed. Workflow network: Git synchronization, PR publication and CI. Runtime network: none; the cycle service runs with
PrivateNetwork=yes and no lane opens a socket. No order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | Implementation / evidence |
|---|---|
| R001 | Owner pilot record `s10-research-pilot-v1` (`validate_pilot`); trust rule in `read_pilot` (uid 0 regular file in a uid 0 directory, neither group nor world writable, no symlink); `authorize` needs uid 0, a terminal and the typed digest and installs atomically 0644; window, start budget, cycle budget, disk and memory floors, stop file and changed-record pinning each record one closed entry with no research. `test_pilot_authority_and_limits`. |
| R002 | Non-blocking flock; overlap telemetry ≤512 B lines, 1 MiB cap, outside the ledger; chained canonical ledger (`ledger_line`, `replay_ledger`, `fold`); START fsynced before work; dangling start closed INTERRUPTED once; claimed trial reconciled once from its own write-once receipt or as INCONCLUSIVE INTERRUPTED; process-group kill at the deadline. Gap, duplicate, reorder, edit and truncation refuse LEDGER_INVALID. `test_locked_restart_safe_ledger`. |
| R003 | Every cycle rehashes each pinned source in place (`verify_sources`, `finish_source_verdict`): pinned SOURCE.json and MANIFEST digests, descriptor identity and non-PIT status, one payload base, only `receipts/*` beside it; altered, missing, extra, symlink, sealed path and changed descriptor are BLOCKED. SIDE27 F01: names and metadata of the whole source are admitted before any content is opened (`_scan`), no link is followed in any path component (`_open_confined`), and a file swapped after the scan refuses before its first byte (`_read_verified`); the intake batch directory uses the same confinement. `test_admitted_source_verification`, `test_source_admission_precedes_content`. |
| R004 | Cards derive from the natively verified registry (`derive_cards`): adopted DATA_INSUFFICIENT findings are BLOCKED_PREREQUISITE with a named prerequisite, the exact HF-L2 point is REJECTED and its 15-point family is open with family size 15; proposals map into the closed grid or NO_NATIVE_LANE; duplicates refuse; deterministic ranking with family rotation; `queue.jsonl` is a verified projection. `test_research_memory_queue_and_selection`. |
| R005 | Trial record written once before the lane, trial id = its digest; fixed argv for `study` and `verify-real-batch`, minimal environment, no shell; native refusal codes propagate; missing economics stay INCONCLUSIVE; no set left records BLOCKED NO_AUTHORIZED_SET with zero calls. `test_preregistered_trial_and_closed_lanes`. |
| R006 | One outcome per trial; one native ResearchEpisode (`build_research_episode`, `append_alpha_factory_records`, producer DETERMINISTIC_ANALYSIS) per HF outcome, idempotent; inbox and handoff are ledger projections; a promising outcome only appends PENDING_INDEPENDENT_QUALIFICATION with `approved: false`. Two native-derived cards run through the real `study` subprocess on fixture data over two ticks with a module reload in between. `test_outcomes_learning_and_handoff`. |
| R007 | `status`, `stop`, `verify` (ledger, trial files, receipts, projections, queue, sources); unit hardening and allowlists; timer default off and not wanted by the research target; bootstrap installs and verifies both units and never enables them; `_unit_hashes` and strict currentness bind both units (`RESEARCH_CYCLE_UNIT_MISMATCH`); telemetry, probe, slice and target units byte-identical. `test_research_cycle_units_and_operator_surface`. |
| R008 | `runtime_baseline.release_identity`: git result on a checkout, else manifest `repo_sha` only for `RELEASES_ROOT/<sha>` accepted by `verify_release`, else RELEASE_IDENTITY_UNAVAILABLE; used by `_specialist_release`, the Stage B `source_commit` and `_release()`. Typed-digest gate, grants, records and plan bindings unchanged. `test_deployed_release_identity`. |
| R009 | `run_hf_l2_research.py study`: closed protocol, exact rejected point, challenge and seed-hour dates, plan mismatch and existing output refused; Bonferroni level 0.05/m; write-once output; `diagnostic(dataset, params)` defaults keep `run` output byte-identical. `test_hf_l2_development_study`. |
| R010 | The PR #231 claim is checked at its own merge: both files are byte-identical at 10320087b9c16672d42fd0eaa50ded7e349b7a3a and 7d77af8b45e5eafec0855fc30e17b167a5178636; a missing Git object fails; the current-tree control-center and SSH-only firewall checks stay. `test_prod01_base_bootstrap_and_ssh_only_baseline_unchanged`. |
| R011 | `bounded_study` evaluates each book hour in a fresh worker (at most 3), keeps only the scheduled instants and carries the causal state across hours and dates. On fixtures, report and native binding equal the unmodified merged code at 1ec6c37e9a0494cc3872e23aaabecdd8c10684ec for all 15 grid points and the rejected point; native refusals match; a killed worker or memory error is one INCONCLUSIVE RESOURCE_EXHAUSTED outcome without output or retry. `test_hf_l2_bounded_study_equivalence`. |

Fixture receipts in these tests are CONTROLLED_FIXTURE and are never host evidence.

## Deferred

S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01-D001 to D005 in `docs/deferred_items_log.md`: native backup custody relocation (closed
2026-12-21), owner-attended specialist activation, evaluators for the other four lanes, unknown HF-L2 fees, and host cycles after
merge.

## Post-merge activation (same package, no new PR)

The exact merge sha is deployed through
the native release procedure; Karl runs `authorize` with one pilot record (72 h, 3 h ticks, at most 24 starts); the timer is
enabled; a completed cycle, a distinct scheduled cycle with a changed selection and restart recovery are reported separately.
