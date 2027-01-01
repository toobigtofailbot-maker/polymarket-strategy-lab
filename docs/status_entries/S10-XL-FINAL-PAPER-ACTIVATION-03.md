# S10-XL-FINAL-PAPER-ACTIVATION-03 status entry

## Identity and authority

- WP ID: S10-XL-FINAL-PAPER-ACTIVATION-03
- Branch: claude/project-thread-i333tp
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 2a4946ef84d4c369887a9e66bd16cddfb3559eda (PR #324 merge).
- Committed prompt SHA-256 d1d8bb94cc2a94074dbc6bc08a6b8766a4c56b98a1754d9fac0f750554cf7a88.
- Committed spec SHA-256 b7149bfad459b35a2eaaf8e6973d9486eea0a048030afcd1479e73c46f0a2218.
- Independent certificate SHA-256 88b7c2ce431fc26ded530544de77b11f85578c7f8c04e266f7e79a0241500f83, written by a separate review context and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: the author never merges; the merge is the owner's, after the review of Side27. No self-certification.

Exact 46 paths, PROTECTED/Risk 4, XL by the order of the owner. Pair and certificate are the first commit of the branch. On 2027-01-01 the owner allowed one more file, the lock file of the page, only for ws 8.23.4; pair and certificate were renewed for it before that change was committed.
Workflow network: Git synchronization, PR publication and CI. Product network: two more public pages, one of the Fed and one of the ECB, in the closed catalogue. No order, no capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

| Requirement | State | Rule / evidence |
|---|---|---|
| R001 | Done | Section Signed policy, 1 to 3: a version 2 record carries the whole policy, its values are inside the closed ranges and equal the numbers of the paper part, and a record without a policy is refused after one with it. `tests/deployment/test_autonomous_paper.py::test_a_version_2_record_carries_the_signed_policy_and_nothing_wider` |
| R002 | Done | Section Judgement, 1 to 3: the guard fires on each of its three triggers for raw and moved forecast, at the exact bounds and alike for Yes and No; without a tight two-sided book there is no benchmark. `tests/research_runtime/test_paper_policy.py::test_the_guard_names_every_trigger` |
| R003 | Done | Section Judgement, 3 and 4: a forecast far from the market enters nothing without a passed review, whatever other rule would allow it. `tests/tools/alpha/test_paper_forward.py::test_a_forecast_far_from_the_market_needs_its_review` |
| R004 | Done | Section Judgement, 3: one second blind pair is asked at most once, goes first in the queue and never sees the first answer or the market price as an answer. `tests/deployment/test_autonomous_paper.py::test_a_forecast_far_from_the_market_gets_one_blind_second_look` |
| R005 | Done | Section Judgement, 4 and 5: after a passed review the value that favours the chosen side less decides, and shrinkage never passes the market. `tests/deployment/test_autonomous_paper.py::test_a_second_look_lets_the_more_careful_value_trade` |
| R006 | Done | Section Fee, 1 to 3: decision and simulated fill pay the same exact fee of the market of the order. `tests/tools/alpha/test_paper_forward.py::test_the_decision_and_the_fill_pay_the_exact_fee_of_the_market` |
| R007 | Done | Section Fee, 1: the engine charges shares x rate x price x (1 - price) of that market, and a binding without rates keeps its identity and its flat fee. `tests/paper_trading/test_engine.py::test_a_fill_costs_the_exact_fee_of_its_own_market` |
| R008 | Done | Section Bootstrap, 1 to 4: at most the signed fills and attempts, one for each event and day, inside its own amounts and time, and then never again. `tests/tools/alpha/test_paper_forward.py::test_the_bootstrap_buys_once_per_event_and_day_and_then_never_again` |
| R009 | Done | Section Bootstrap, 2 and 3: a place is written down before its order and no crash, restart, new plan or new record gives it back. `tests/tools/alpha/test_paper_forward.py::test_a_crash_never_gives_a_bootstrap_attempt_back` |
| R010 | Done | Section Judgement, 6: all rows are judged before the first is started, and cold verification judges again from the native journal. `tests/tools/alpha/test_paper_forward.py::test_a_changed_judgement_is_found_cold` |
| R011 | Done | Section Signed policy, 4: a portfolio of the earlier version goes on under the policy without a change of its cash, positions or stored results. `tests/deployment/test_autonomous_paper.py::test_a_portfolio_of_the_first_version_goes_on_under_the_policy` |
| R012 | Done | Section Learning, 1 to 5: one challenger moves one value by one step, is judged once on markets forecast after it was named, needs every floor and goes back by itself. `tests/deployment/test_autonomous_paper.py::test_a_value_changes_only_after_untouched_markets_and_goes_back_by_itself` |
| R013 | Done | Section Learning, 3: each floor alone stops a promotion, and whole events are drawn. `tests/research_runtime/test_paper_policy.py::test_a_promotion_meets_every_floor` |
| R014 | Done | Section Sources and roles, 1 and 2: the newest row of two official tables gives the rate and its day, and the piece of the page is an unbroken copy. `tests/tools/alpha/test_source_broker.py::test_the_official_rate_tables_give_the_newest_rate_and_one_exact_piece_of_the_page` |
| R015 | Done | Section Sources and roles, 3 and 4: a role is told the only labels it may cite and a refused claim names its closed reason; the check itself is as strict as before. `tests/deployment/test_autonomous_paper.py::test_a_case_of_the_policy_shows_the_rate_and_how_to_quote_it` |
| R016 | Done | Section Sources and roles, 5: an answer sealed by the last release is worked out again under its own two digests and no other digest is accepted; the same holds for the catalogue digest of a source receipt. `tests/tools/alpha/test_hermes_provider_specialists.py::test_a_result_of_a_named_earlier_release_is_checked_under_its_own_code` |
| R017 | Done | Section Kept data and check, 1 and 2: a finished store is packed only after the packed copy was read back and equals the digest of its seal, otherwise nothing is removed and collection waits. `tests/deployment/test_autonomous_paper.py::test_the_collector_seals_segments_over_failures_and_restarts` |
| R018 | Done | Section Kept data and check, 3: the short check builds only on a passed check of the same release and journal, and everything is read again after seven days, a new release or a refusal. `tests/deployment/test_autonomous_paper.py::test_a_later_cycle_uses_exactly_what_earlier_outcomes_taught` |
| R019 | Done | Section Kept data and check, 4: a daily backup is made once, read again and bounded, and an older one goes only when a kept one proves its files or the rest was moved aside. `tests/deployment/test_runtime_baseline.py::test_a_backup_goes_only_when_every_byte_of_it_stands_in_a_kept_one` |
| R020 | Done | Section Kept data and check, 5: the units of check and backup have no network, low priority and start nothing by themselves. `tests/deployment/test_runtime_baseline.py::test_the_check_and_backup_timers_are_offline_low_and_start_nothing_alone` |
| R021 | Done | Section Kept data and check, 6: a sample shows boot, restarts and the paper system and says null for what it cannot read. `tests/deployment/test_runtime_baseline.py::test_a_sample_shows_a_boot_a_restart_and_the_paper_system_and_invents_nothing` |
| R022 | Done | Section Page, 1 to 3: ended policies, ended reservations and recorded gateway events are named historical, a missing number stays missing and the page changes nothing. `tests/test_operator_cockpit_ops.py::test_the_autonomous_paper_view_tells_real_simulated_old_and_unknown_apart` |
| R023 | Done | The outcome row of the merged predecessor is added and this package does not judge itself. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review` |

What each rule means for the owner is in `docs/autonomous_paper_system_contract.md`, section 12.

## Evidence classes

| Statement | Class |
|---|---|
| Judgement, bootstrap, fee, learning, packing, check, backup | Tests with made-up markets and books |
| Earlier cycles, seals and answers stay valid | Recorded state of the host of 2026-12-31, checked again on another machine; result in the PR body |
| Orders, fills, settlements, learned values from real markets | None exist |
| Observation of 24 hours of release 2a4946e | NOT_MET: ended after 13 h 47 min by an automatic system update |

## Negative test matrix

Each case is refused, left out with a closed code or shown as missing. It stands in the named test, in the tests beside it in the same file, or in the files named after "also".

| Guard | Boundary or negative case | Test |
|---|---|---|
| R001 | missing, foreign or wider value; numbers that differ from the paper part; earlier record after a policy; version 1 record with a policy | `test_a_version_2_record_carries_the_signed_policy_and_nothing_wider` in `tests/deployment/test_autonomous_paper.py` |
| R002 | 0.15 exactly and below; threefold odds with a gap below 0.03; tail with 0.05 exactly; 0 and 1; one side missing; spread over 0.10; two books more than 0.02 apart | `test_the_guard_names_every_trigger` in `tests/research_runtime/test_paper_policy.py`; also `tests/tools/alpha/test_paper_forward.py` (two books apart) |
| R003 | 0.30 against 0.03; missing, contrary, too distant, old or unsupported second forecast; the bootstrap as a way round | `test_a_forecast_far_from_the_market_needs_its_review` in `tests/tools/alpha/test_paper_forward.py` |
| R004 | second request for the same forecast; the first value in the question; an old first source beside a new second one; a source that disagrees | `test_a_forecast_far_from_the_market_gets_one_blind_second_look` in `tests/deployment/test_autonomous_paper.py` |
| R005 | the better of the two values; a value past the market | `test_a_second_look_lets_the_more_careful_value_trade` in `tests/deployment/test_autonomous_paper.py` |
| R006 | unknown rate; rate above the flat bound; other market; price 0 and 1; many levels; smallest step | `test_the_decision_and_the_fill_pay_the_exact_fee_of_the_market` in `tests/tools/alpha/test_paper_forward.py`; also `tests/deployment/test_autonomous_paper.py` and `tests/paper_trading/test_models.py` (unknown rate, rate above the bound) and `tests/research_runtime/test_paper_policy.py` (price 0 and 1) |
| R007 | stored binding from before; missing or doubled market; passive orders | `test_a_fill_costs_the_exact_fee_of_its_own_market` in `tests/paper_trading/test_engine.py`; also `tests/paper_trading/test_models.py` (stored binding, missing or doubled market, passive orders) |
| R008 | same event under another market; second one on a day; attempts used up; time over; day loss of exactly 0.5 percent; fall of exactly 1 percent and just above it; share rule afterwards | `test_the_bootstrap_buys_once_per_event_and_day_and_then_never_again` in `tests/tools/alpha/test_paper_forward.py`; also `tests/research_runtime/test_paper_policy.py` (day loss, fall) |
| R009 | stop between place and order; a plan that says it is open again; an earlier plan version after it | `test_a_crash_never_gives_a_bootstrap_attempt_back` in `tests/tools/alpha/test_paper_forward.py` |
| R010 | changed value, reason, book or order of the rows with recomputed hashes | `test_a_changed_judgement_is_found_cold` in `tests/tools/alpha/test_paper_forward.py` |
| R011 | the reverse order; an open position; an earlier digest | `test_a_portfolio_of_the_first_version_goes_on_under_the_policy` in `tests/deployment/test_autonomous_paper.py` |
| R012 | adaptation off; thin data; tie; a market from before; new record; later loss; broken rule; doubled decision after a restart | `test_a_value_changes_only_after_untouched_markets_and_goes_back_by_itself` in `tests/deployment/test_autonomous_paper.py` |
| R013 | one below each floor; one event with many markets; a topic that gets worse; a second promotion within seven days | `test_a_promotion_meets_every_floor` in `tests/research_runtime/test_paper_policy.py` |
| R014 | new form of the first row; hidden or commented rows; older row; wrong month; cut page | `test_the_official_rate_tables_give_the_newest_rate_and_one_exact_piece_of_the_page` in `tests/tools/alpha/test_source_broker.py` |
| R015 | id in place of a label; joined excerpts; foreign label in the case | `test_a_case_of_the_policy_shows_the_rate_and_how_to_quote_it` in `tests/deployment/test_autonomous_paper.py`; also `tests/tools/alpha/test_hermes_provider_specialists.py` (id in place of a label, joined excerpts) |
| R016 | one of the two digests changed; both of a foreign release | `test_a_result_of_a_named_earlier_release_is_checked_under_its_own_code` in `tests/tools/alpha/test_hermes_provider_specialists.py` |
| R017 | short or changed copy; stop at every step; no room; running or used store; earlier removed store | `test_the_collector_seals_segments_over_failures_and_restarts` in `tests/deployment/test_autonomous_paper.py` |
| R018 | changed remembered answer; shortened journal; new release; changed seal; refused check before | `test_a_later_cycle_uses_exactly_what_earlier_outcomes_taught` in `tests/deployment/test_autonomous_paper.py` |
| R019 | the sign-in folder; unique byte in the older one; backup made by a person; link in place of a file; second start on a day; damaged kept backup with nothing to remove; saved file with other bytes, other size, as a folder, unknown or behind a link; removal cut off at each step; backup begun at each write of a cycle | `test_a_backup_goes_only_when_every_byte_of_it_stands_in_a_kept_one` in `tests/deployment/test_runtime_baseline.py`, with the tests beside it; also `tests/deployment/test_autonomous_paper.py` (restore and continuation) |
| R020 | network; install by bootstrap; start of another unit; write access outside their folder | `test_the_check_and_backup_timers_are_offline_low_and_start_nothing_alone` in `tests/deployment/test_runtime_baseline.py` |
| R021 | no status; broken status; unit that does not answer; new boot; restart | `test_a_sample_shows_a_boot_a_restart_and_the_paper_system_and_invents_nothing` in `tests/deployment/test_runtime_baseline.py` |
| R022 | missing number; ended policy; old event; low disk; paper system without gateway | `test_the_autonomous_paper_view_tells_real_simulated_old_and_unknown_apart` in `tests/test_operator_cockpit_ops.py` |
| R023 | this package in its own list | `test_package_lessons_need_two_failures_and_a_review` in `tests/tools/validation/test_check_skill_registry.py` |

A test that no deployment program names the paper units was narrowed: `runtime_baseline.py` may name them once, to read their state for the samples, and may use no verb that starts or stops anything.

## Correction after the review of Side27 (2027-01-01)

The review of head 697f2a86 found two defects in the daily backup. B01: a damaged kept backup was not told when nothing was old enough to go. B02: a file that already stood below `saved` counted by its name, so the only right copy could be deleted. Both are repaired. The review of the repair found the same kind of gap in three more places: a removal that was cut off on an earlier day, a damaged backup that was no longer told once it was old, and saved files that were not read again after their backup had gone. Now every run reads every backup and every saved file again, and one that is wrong stops everything. A backup from the middle of a cycle now goes on after its restore. The recovery drill with the real state then found one more defect: a backup changed the bytes of every small database, so the receipts of the real model answers no longer matched and `verify` refused the restored copy; a database that nobody writes is now copied byte for byte. The review of that repair found two rare cases: a journal that a kill left would have stopped every later backup, and a half-written database could be kept as a good copy; both are repaired. Tests: `test_a_database_that_nobody_writes_keeps_its_exact_bytes_in_a_backup`, `test_a_half_written_database_is_never_kept_as_a_good_copy`, `test_a_journal_that_a_kill_left_does_not_stop_the_backup`, `test_a_damaged_kept_backup_is_told_when_nothing_is_old_enough_to_go`, `test_the_only_copy_of_a_file_goes_after_its_saved_form_was_read_again`, `test_no_symlink_stands_for_a_kept_or_saved_file`, `test_a_retention_that_is_cut_off_at_any_step_loses_nothing_and_is_ended_by_the_next`, `test_damage_is_told_every_day_until_a_person_has_looked`, `test_a_removal_that_was_cut_off_is_proven_again_before_it_is_ended`, `test_saved_files_are_read_again_on_every_day` in `tests/deployment/test_runtime_baseline.py`; `test_a_backup_from_every_moment_of_a_running_cycle_goes_on_after_its_restore`, `test_a_backup_overtaken_by_its_cycle_at_any_file_goes_on_after_its_restore`, and the end of `test_a_killed_model_call_is_never_asked_again` (with the pinned Hermes) in `tests/deployment/test_autonomous_paper.py`. Scope, pair and certificate are unchanged.

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first in this mission. What else was invoked is in the PR body.

## Not tested empirically

Any judgement under a version 2 record on real markets, a real second look, a real bootstrap entry, a real learned value, and the new timers on the host. The host phase after the merge shows them; the empirical gates of the owner's package decide what may be said.

## Rollback

Revert the pull request. On a host: stop the services, disable the two new timers and start the earlier release with a record of version 1 and a new portfolio folder; the earlier release refuses plans of version 4, packed stores and the added answers, so the folder of this release is kept beside it and never edited.

## Deferred

S10-XL-FINAL-PAPER-ACTIVATION-03-D001 to D014 in `docs/deferred_items_log.md`.
