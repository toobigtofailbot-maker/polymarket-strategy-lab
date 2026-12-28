# S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01 status entry

## Identity and authority

- WP ID: S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01
- Branch: claude/s10-cap-autonomous-paper-system-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 44128517039db3ae1e9e9fba20161d2db217e9ea (PR #319 merge).
- Committed prompt SHA-256 4ef8f4b74b9873257011533e2c48551d0482cc9fe24b1a3f2d9e33320114f423.
- Committed spec SHA-256 8eb32f895a18d15bb708586db52bea69d64e8d10fc5b4c231c126817291404c2.
- Independent certificate SHA-256 b4082247d2d0ee2eefdc3b5758aaedc9e43c9b086d60d4bc876e45a67ef5f3d4, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: Karl alone. No self-certification, no deployment, no account or provider contact.

Karl ordered the whole system on 2026-12-27 as one XL package with one PR. Exact 47 paths of the frozen pair, PROTECTED/Risk 4. Pair and certificate are the first commit of the branch. Three earlier pairs were refused by the independent reviewer and are
kept in the return ZIP; no product code was written before the certificate. The work went on in a second session after the first one broke off, on the same branch and without a restart. Workflow network: Git synchronization, public skill index,
PR publication and CI. Product network: none. No order, no capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Three states

| State | Now |
|---|---|
| Software complete | Yes on made data, when the exact-head checks in the PR body are green |
| System is running on the host | No. Every runbook step is PENDING |
| Enough evidence of performance | No. Nothing real was measured, and no edge or profit is claimed |

## Implementation and evidence

Everything here is CONTROLLED_FIXTURE. Nothing is AUTHORIZED_REAL_RUN or ECONOMIC_EVIDENCE.

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | One root-owned record; each wrong field, range, owner, link, release, host and statement refuses; template grants nothing. `tests/deployment/test_autonomous_paper.py::test_nothing_runs_without_one_exact_root_owned_paper_record` |
| R002 | Done | Stop, resume, revoke and both ends act on each service; a derived receipt is narrower and used once. `tests/deployment/test_autonomous_paper.py::test_stop_revoke_and_expiry_end_every_part_and_children_stay_inside` |
| R003 | Done | Sealed segments over reconnect, crash, limits, refusals and retention; running totals equal those of the merged store. `tests/deployment/test_autonomous_paper.py::test_the_collector_seals_segments_over_failures_and_restarts` |
| R004 | Done | Fixed choice with a reason for every market read; fee facts under the bound at each price step. `tests/deployment/test_autonomous_paper.py::test_markets_are_chosen_by_rule_with_a_reason_for_each` |
| R005 | Done | Only raw closed, resolved, exact one and zero settles. `tests/deployment/test_autonomous_paper.py::test_only_a_recorded_exact_resolution_settles` |
| R006 | Done | Plan, candidates, choices and opening are bound before the decision; versions 1 and 2 keep their bytes. `tests/tools/alpha/test_paper_forward.py::test_a_third_plan_version_binds_choices_and_opening_before_the_decision` |
| R007 | Done | Thinned feed against every event on random tapes: same orders, fills, fees, cash and settlements. `tests/tools/alpha/test_paper_forward.py::test_the_thinned_feed_decides_and_fills_like_every_event` |
| R008 | Done | Closing state goes on exactly over many stores; the unchanged replay accepts them. `tests/paper_trading/test_engine.py::test_a_continued_session_carries_the_exact_closed_portfolio` |
| R009 | Done | Shares and loss limits hold when one sequence is cut at any place. `tests/tools/alpha/test_paper_forward.py::test_shares_and_loss_limits_hold_over_continued_stores` |
| R010 | Done | Rows only from accepted signals; both sides frozen, the book chooses; every position has an end. `tests/deployment/test_autonomous_paper.py::test_candidates_come_from_accepted_signals_and_every_position_has_an_exit_rule` |
| R011 | Done | Conversation and roles share one rolling allowance, also with two processes at once. `tests/research_runtime/hermes_controlled_runtime/test_reasoning_policy.py::test_chat_and_specialists_never_pass_one_rolling_allowance` |
| R012 | Done | Each refusal of a provider gives its own wait for all lanes; nothing is repeated. `tests/research_runtime/hermes_controlled_runtime/test_reasoning_policy.py::test_a_provider_refusal_pauses_every_lane_without_a_guessed_reset` |
| R013 | Done | A derived grant runs one pair through the real custody path with a provider in memory. Needs the pin. `tests/tools/alpha/test_hermes_provider_specialists.py::test_a_derived_grant_runs_one_pair_inside_the_standing_record` |
| R014 | Done | All five pairs asked, used and skipped with reasons over different cases. Needs the pin. `tests/deployment/test_autonomous_paper.py::test_nine_roles_hand_over_disagree_and_are_skipped_with_reasons` |
| R015 | Done | The owner is answered without a terminal, in one ledger; the attended command refuses beside it. Needs the pin. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_the_owner_is_answered_on_demand_under_the_standing_record` |
| R016 | Done | At most four waiting questions, ordered, cancellable, once for each id. `tests/test_operator_cockpit_chat.py::test_questions_wait_in_a_bounded_queue_while_a_role_works` |
| R017 | Done | A later cycle differs because of a named earlier outcome and equals its shadow elsewhere. `tests/deployment/test_autonomous_paper.py::test_a_later_cycle_uses_exactly_what_earlier_outcomes_taught` |
| R018 | Done | A kill at each write; a second process, a cut file, a full disk, a clock that goes back. The kill during a model call needs the pin. `tests/deployment/test_autonomous_paper.py::test_a_kill_at_every_write_repeats_nothing` |
| R019 | Done | Nine segments without input, six restarts, partial fill, exit, settlement, learned change; every id followed from page to outcome. Needs the pin. `tests/deployment/test_autonomous_paper.py::test_many_cycles_run_unattended_from_public_page_to_learned_outcome` |
| R020 | Done | Each cause alone and two together: no entry, a true reason, the rest goes on. The causes that need a model run with the pin. `tests/deployment/test_autonomous_paper.py::test_without_a_model_or_an_edge_the_rest_goes_on_and_nothing_is_invented` |
| R021 | Done | Exact imports, and a run in which every order, wallet, signing and live function raises. `tests/test_architecture_boundaries.py::test_the_autonomous_paper_system_has_no_live_import_or_write_path` |
| R022 | Done | Page and conversation tell real, simulated, made, old and unknown apart. `tests/test_operator_cockpit_ops.py::test_the_autonomous_paper_view_tells_real_simulated_old_and_unknown_apart` |
| R023 | Done | Three units compared line by line; ten wrong variants refuse; runbook with check, stop and way back. `tests/deployment/test_runtime_baseline.py::test_the_autonomous_units_have_exact_rights_and_start_nothing_alone` |
| R024 | Done | Each path alone forces tier 3. `tests/tools/ci/test_risk_tier.py::test_the_autonomous_paper_files_force_tier_three` |
| R025 | Done | Contracts, routing, status and deferred items; outcome row of the merged predecessor only. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review` |

Tests that changed on purpose: the drop-in of the owner now also names the status file, so its exact lines and its number of options changed in `test_the_owner_drop_in_adds_private_access_and_no_authority`; the outcome list ends with the merged predecessor in
`test_package_lessons_need_two_failures_and_a_review`; the list of approved files and imports has the new module and command, with the same text in the test that compares its history.

## Found and repaired while building

| Found | Repair |
|---|---|
| The merged store counts and sums all its rows for each frame, so 20000 rows took 239 seconds to write; a real segment would have fallen behind its stream | The collector, its only writer, keeps the same totals. 14 seconds, and the same time for each frame at 180000 rows. The merged store is unchanged |
| A service without a record ended with exit code 1, so systemd would have started it again | A normal end with `NOT_ALLOWED` and the reason |
| A stream on which nobody spoke any more was sealed as a full segment | `STREAM_LOST`, a longer wait and `DEGRADED` on the page |
| An ended market settled only with a stream | The page alone is enough |
| A failed watcher left a stream running for ever; an unbegun run and an old report blocked a cycle after a kill | Each has its own case in the tests |
| The first hosted run failed: the pinned fee file of Oracle3 was imported directly, so Python left a bytecode folder beside it; local runs had bytecode switched off | It is loaded through `oracle3_upstream_bridge.py`, which also checks its digest. The complete local suite now runs with bytecode on, as the hosted one does |
| The same run on Windows: the pinned conversation test asked for the Linux layout before it could be skipped | It is skipped there before the layout is made |

The first independent review of the finished code asked for these repairs. Each has a test that fails without it.

| Found by the review | Repair |
|---|---|
| At a revoked or expired record `step` ended before the open segment was sealed, so its frozen cycle stayed unfinished | It waits for the seal, at most five minutes; a start after the end does what a crash left open. `test_the_last_cycle_is_worked_out_whichever_service_ends_first` |
| With a very slow disk a cycle entered the journal after its own decision and traded | It is kept aside and frozen anew; `verify` compares the times. `test_a_cycle_that_is_named_too_late_never_trades` |
| One dead source held up the forecasts of all other markets | No market waits longer than five minutes for the others |
| Questions and seals were worked out again at each use, so a look became slower with every week | Once for a new set, a passed deadline or a changed file. `test_work_for_each_look_stays_small_and_slow_sources_do_not_stop_forecasts` |
| Three steps of the runbook did not fit the program | Corrected: length of a segment, words of a switched-off provider, restart after a new record |
| An unsafe quota folder ended the models service; a record before its time was told as stopped; 1 to 4 GiB of storage could never hold a second segment; a vanished file ended the collector; one removed store excused every end without proof | A closed reason, `NOT_YET_VALID` with the record that waits, at least 4 GiB, no error, and only an end inside the removed store is excused |
| A record that only waits already fixed the virtual cash, so a corrected record was refused before anything had run | The cash is fixed by the first cycle, not by the first record |
| One pinned test still called a service in its old form; only a run with the pinned Hermes shows it | The call is corrected; every pinned test runs again at the final head |

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001, R002 | missing, foreign, linked, writable, doubled key, NaN, LIVE, other release or host, each range one step past, each statement missing; stop, revoke, exchange while a service runs, ordinal twice | refused or bounded |
| R003 to R005 | delta before its book, doubled and late frame, lost line, 429, 403, 451, crash around the seal, no room; labels, fees, two topics, address in a request; half, split and foreign ends, two winners | refused or bounded |
| R006 to R010 | cutoff at the decision, late freeze, foreign opening, open order, cut portfolio, twenty percent over two stores, gapped sides, horizon under each map, sale refused by risk | refused or bounded |
| R011 to R016 | two claims at once, one basis point too much, each window at its edge, 429, 403 and 503 up to three times, wide, old and reused grants, eleventh turn, fifth question | refused or bounded |
| R017, R018 | nineteen and twenty labels, five and six themes, label at the cutoff, retest at zero; kill at each write, second process, cut file, clock back | refused or bounded |
| R019 to R022 | restart in each service, provider off, no rights, no allowance, no market, no edge, lost stream; instructions in texts; old, cut, foreign and future status | refused or bounded |
| R023 to R025 | timer, wider address or folder, no network guard, custody in another unit, root, a key in the unit; each path alone; outcome without a proof | refused or bounded |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first and in this order in the session that finished the package; nothing was installed. All others, with what each changed, are in the ledger of the return ZIP and in the PR body.

## Not tested empirically

No public page, stream, model, account or host was used. The form of the pages and frames is the one of the merged recorder and its tests. systemd itself did not read the units; they are compared as text with the rights of the merged ones. What a provider answers
under load, how good its forecasts are, and what a day of cycles costs are UNKNOWN. Whether a plan may be used without a person is the statement of its owner.

## Rollback

Off without a record. `stop`, then the runbook step "Way back"; or revert the exact certified list. Earlier plans, ledgers and grants keep their bytes; a ledger with claims needs this release or a later one.

## Deferred

S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01-D001 to D005 in `docs/deferred_items_log.md`; S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01-D001 is closed in software and open for real proof.
