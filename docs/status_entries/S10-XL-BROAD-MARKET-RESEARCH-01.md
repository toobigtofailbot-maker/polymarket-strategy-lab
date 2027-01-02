# S10-XL-BROAD-MARKET-RESEARCH-01 status entry

## Identity and authority

- WP ID: S10-XL-BROAD-MARKET-RESEARCH-01
- Branch: claude/project-thread-xsss18
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: b7d2661c3c81a3e9047090f2e3c5ec58f4380f77 (PR #328 merge).
- Committed prompt SHA-256 64a064ff0386e03e4a0d9115f4329504b9ffbcaceab6255046bc798014cf2c85.
- Committed spec SHA-256 eb0ccfe1f53783dbad35449ef47a1900ccf74cd68e78d9bc807876cf51bad49f.
- Independent certificate SHA-256 54ffbdfd649a5ab506f852d8552d25e0f4bf7686a4ff21a929a23c7668fcbfe1, written by a separate review context and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: the author never merges; Side27 reviews and merges by the standing delegation of the owner of 2027-01-01. No self-certification.

PROTECTED/Risk 4, XL by order of the owner. Pair and certificate are the first commit of the branch. The code existed before the freeze as a trial in a scratch clone.
Workflow network: Git synchronization, PR publication and CI. Research network before the freeze: public market pages and one reading of each new official source. Product network: the named public source cards, read only under a signed record. No order, no capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## What it changes

No new choice, forecast, score or entry under a record of version 1 or 2; only the aids (place of an error, second attempt of a backup, a freeze that waits until the clock is past the last row, envelope, receipts, runbook) act for every record. Under version 3: up to 16 positions, topics in every category with research first, official sources for statistics, central banks, weather and earthquakes, the least order in shares, rules up to 5,000 bytes, kept places for second looks, and one score per family against the market price of the same moment.

One held market without a price stopped every order of the account. Under version 3 it is counted at its worst against the limits, and others can be sold or bought inside them.

## Implementation and evidence

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | A record of version 3 may name up to 16 open entries and 64 topics, each with a stage PAPER or RESEARCH_FIRST, and a policy of version 1 or 2. Records of version 1 and 2 keep exactly what they allowed. `tests/deployment/test_autonomous_paper.py::test_a_version_3_record_has_more_places_and_a_stage_for_each_topic` |
| R002 | Done | Collector, step service and paper runner carry more than eight positions at once, follow, end and show them, and a research market in the same cycles is judged and never bought. `tests/deployment/test_autonomous_paper.py::test_sixteen_places_and_a_research_market_through_the_whole_chain` |
| R003 | Done | A plan of version 5 reads the least order as shares and keeps one dollar as the smallest amount; earlier plans keep their reading. `tests/tools/alpha/test_paper_forward.py::test_version_5_reads_the_least_order_as_shares_and_keeps_one_dollar` |
| R004 | Done | A market of a research topic is judged like every other one and its order is refused as RESEARCH_ONLY, in the standard way, in the learning share and in the bootstrap. `tests/tools/alpha/test_paper_forward.py::test_a_research_market_is_judged_like_every_other_and_never_sent` |
| R005 | Done | Only a plan of version 5 has the new places and names; each missing, doubled, foreign or older field is refused. `tests/tools/alpha/test_paper_forward.py::test_only_a_version_5_plan_has_the_new_places_and_names` |
| R006 | Done | Under a plan of version 5 a held market without a price counts one unit for each share against every exposure limit and nothing in the equity of the loss limits; it no longer stops an order in another market, whose own fresh book stays required. `tests/tools/alpha/test_paper_forward.py::test_a_held_market_without_a_price_no_longer_stops_the_sale_of_another` |
| R007 | Done | The last daily model places are kept for open second looks and for forecasts that no cycle has judged yet, and for nothing else. `tests/deployment/test_autonomous_paper.py::test_the_last_places_of_a_day_are_kept_for_second_looks_only` |
| R008 | Done | A held market is forecast again only when its source says something else, its rule changed or a role answered a question; the sale at its holding time does not depend on it. `tests/deployment/test_autonomous_paper.py::test_what_is_held_is_forecast_again_only_when_something_is_new` |
| R009 | Done | A market whose known spread is over ten cents is counted as BOOK_EMPTY_OR_WIDE and takes no place; an unknown spread is not guessed. `tests/deployment/test_autonomous_paper.py::test_a_market_without_a_usable_book_takes_no_place` |
| R010 | Done | Places and forecasts go round the families; in a family the better readable market goes first, and every fourth place goes by turn alone. `tests/deployment/test_autonomous_paper.py::test_places_and_forecasts_go_round_the_families` |
| R011 | Done | Each ended forecast is scored against the market price of its own moment, each event once. A family is PROVEN only with 20 events, a smaller error, a positive result and evidence of ten, and falls back by itself. `tests/deployment/test_autonomous_paper.py::test_a_family_gets_entries_only_while_its_forecasts_beat_the_market` |
| R012 | Done | Forecasts that know nothing reach the evidence value in at most one of ten series, however often it is read. `tests/deployment/test_autonomous_paper.py::test_forecasts_without_knowledge_seldom_look_proven_however_often_one_looks` |
| R013 | Done | Each new source card says its number as the market reads it, from one saved real answer; a changed shape or an impossible number or time gives nothing. `tests/tools/alpha/test_source_broker.py::test_each_new_source_says_its_number_as_the_market_reads_it` |
| R014 | Done | A number of another series, place or day is never taken. `tests/tools/alpha/test_source_broker.py::test_a_number_of_another_series_place_or_day_is_never_taken` |
| R015 | Done | A rule of up to 5,000 bytes reaches the forecaster whole in a case of schema version 5, and a case of an earlier schema refuses its longer pieces. `tests/deployment/test_autonomous_paper.py::test_a_long_rule_reaches_the_forecaster_whole_in_a_case_of_its_own` |
| R016 | Done | The custody process takes the standing record in versions 1 to 3 with the same checks and refuses every other version. `tests/deployment/test_autonomous_paper.py::test_the_custody_takes_every_form_of_the_record_that_the_service_takes` |
| R017 | Done | No role task is made while the models service gives no sign of life, and the reason is told. `tests/deployment/test_autonomous_paper.py::test_no_task_is_made_for_a_models_service_that_is_silent` |
| R018 | Done | An unexpected error tells its kind and its last own places and never its text. `tests/deployment/test_autonomous_paper.py::test_an_unexpected_error_tells_its_place_and_nothing_else` |
| R019 | Done | No paper service loads a module of the live path or the gateway, also not late; of Gate C only the data forms are loaded, for one error class. `tests/deployment/test_autonomous_paper.py::test_the_paper_services_load_no_module_of_the_live_path` |
| R020 | Done | The fee and size arithmetic outside the live path gives the same answers and refusals as the pinned one. `tests/deployment/test_autonomous_paper.py::test_the_fee_and_size_without_the_live_path_give_the_same_answers` |
| R021 | Done | The reader of the status envelope takes the same event once and refuses a changed one, another project, a stale or missing release, old facts, an unknown version and every scope but READ_ONLY. `tests/test_status_envelope.py::test_what_does_not_fit_is_refused` |
| R022 | Done | An old, foreign, own or forged review in an envelope is refused. `tests/test_status_envelope.py::test_old_foreign_and_own_reviews_are_refused` |
| R023 | Done | The command envelope prints the last status with states and digests and without amounts, positions or the record. `tests/deployment/test_autonomous_paper.py::test_the_status_goes_into_the_envelope_without_amounts` |
| R024 | Done | A kept skill receipt counts only for its own package, commit and computer and only when the session file still shows the same runs. It also tells which library documents were really read, without the words of a question. `tests/tools/validation/test_check_skill_registry.py::test_a_kept_receipt_counts_only_for_its_own_package_commit_and_computer` |
| R025 | Done | The runbook names the first operational acceptance of 12 hours and F12 of 24 hours apart, with one start, and the length for each kind of change. `tests/deployment/test_runtime_baseline.py::test_the_first_acceptance_is_never_told_as_the_24_hours` |
| R026 | Done | Only a policy of version 2, which only an owner signs under a record of version 3, lets the weight of the market be learned up to 0.80; version 1 ends at 0.50. `tests/research_runtime/test_paper_policy.py::test_only_a_policy_of_version_2_lets_the_market_weigh_more_than_half` |
| R027 | Done | Contracts, status, routing and deferred items say what is true now, and the three routing documents of this scope name the same merge rule; two older copies are named as an open item. The outcome row of the merged predecessor is added; this package writes no row of its own. `tests/tools/validation/test_check_skill_registry.py::test_the_routing_documents_say_who_merges_and_know_the_last_merge` |
| R028 | Done | A database that changes or is healed by its service during its copy costs one more attempt after two seconds; a second failure still ends the backup with its reason, and no half copy is kept. `tests/deployment/test_runtime_baseline.py::test_a_journal_that_a_kill_left_does_not_stop_the_backup` |
| R029 | Done | Under a record of version 3 the task text of every family keeps its room with the longest rule: of a news list only the entry that states the day and its neighbours go in. The size of the whole request is checked before a place of the day is claimed, so a task that is too long costs none. `tests/deployment/test_autonomous_paper.py::test_the_text_of_a_task_keeps_its_room_for_every_family` |
| R030 | Done | The unit of the daily backup can read the folder of the research sources and can neither change, remove nor rename it or its parent. `tests/deployment/test_runtime_baseline.py::test_the_check_and_backup_timers_are_offline_low_and_start_nothing_alone` |

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | 17 entries; a stage that is missing, empty or unknown; 65 topics; fewer markets than entries; nine entries, 33 topics, a stage or policy version 2 under version 2 | refused, unchanged or told as the requirement says |
| R002 | the ninth position; a research market with an edge | refused, unchanged or told as the requirement says |
| R003 | unknown least order; one tenth of a share too few; five shares for 20 cents; the older plan | refused, unchanged or told as the requirement says |
| R004 | the same edge in a paper market; the bootstrap, whose attempt stays unused | refused, unchanged or told as the requirement says |
| R005 | 17 entries; a missing market; zero; a foreign market; names of version 5 in version 4 | refused, unchanged or told as the requirement says |
| R006 | version 4 with the same books still keeps both; a limit that the worst case breaks | refused, unchanged or told as the requirement says |
| R007 | no open look and no fresh forecast: nothing is kept | refused, unchanged or told as the requirement says |
| R008 | the same source read again; a new reading with the same words | refused, unchanged or told as the requirement says |
| R009 | ten cents exactly; no spread given | refused, unchanged or told as the requirement says |
| R010 | one family with many markets | refused, unchanged or told as the requirement says |
| R011 | 19 events; many markets of one event; faint evidence; later losses | refused, unchanged or told as the requirement says |
| R012 | a look after every event | refused, unchanged or told as the requirement says |
| R013 | refused answer, missing month, special weather report, half a degree | refused, unchanged or told as the requirement says |
| R014 | another series, area, unit, station or day | refused, unchanged or told as the requirement says |
| R015 | one piece over the older length in an older case | refused, unchanged or told as the requirement says |
| R016 | version 4, a cut, empty, missing or listed version; live mode, other release, other route | refused, unchanged or told as the requirement says |
| R017 | an old sign; a long running task | refused, unchanged or told as the requirement says |
| R018 | a planted text in the error | refused, unchanged or told as the requirement says |
| R019 | a process that loads every late import | refused, unchanged or told as the requirement says |
| R020 | price 0 and 1; too little depth; delay; least order over the cap | refused, unchanged or told as the requirement says |
| R021 | each field changed alone | refused, unchanged or told as the requirement says |
| R022 | the writer as its own reviewer | refused, unchanged or told as the requirement says |
| R023 | no status yet; a search for cash, equity, positions and the record id | refused, unchanged or told as the requirement says |
| R024 | missing, changed, other package, commit or computer; no end time | refused, unchanged or told as the requirement says |
| R025 | a missing drill; one name for both | refused, unchanged or told as the requirement says |
| R026 | 0.55 under version 1; 0.85 and 0.57 under version 2; another knob past its range | refused, unchanged or told as the requirement says |
| R027 | one document with the old sentence | refused, unchanged or told as the requirement says |
| R028 | a second failure; a half-written copy from the first attempt | refused, unchanged or told as the requirement says |
| R029 | the older record with the whole list; the longest rule in each family; a text that fits by itself but not on the wire | refused, unchanged or told as the requirement says |
| R030 | each line of the unit; the parent without a mount of its own | refused, unchanged or told as the requirement says |

Further tests where the named one covers only a part: R008 the exit at the holding time in `test_candidates_come_from_accepted_signals_and_every_position_has_an_exit_rule`; R021 in `tests/test_status_envelope.py` `test_the_same_event_is_taken_once_and_a_changed_one_is_refused` and its neighbours; R029 the refusal before a claim in `test_a_long_rule_reaches_the_forecaster_whole_in_a_case_of_its_own`, and with the real pinned Hermes, which the hosted runners do not have, in `test_a_long_weather_rule_is_asked_and_answered_inside_the_signed_bounds`. R030 reads the lines of the unit; their effect was seen once with the real systemd 255 in a scratch folder: without them a file could be changed and the folder moved, with both every such try was refused, and the folder beside it stayed writable.

## Notes of the certificate review

Ten notes, none of which blocks. Closed here: the trimmed real answers of the new sources are test cases; the short pause of a source is waited out only under version 3; the contract names the family weights, the topic numbers, the way back that does not exist, what a changed review means, the rule that does not fit a request and the limit of the evidence value; the missing cases of R008 stand. Contracts that name the owner alone for a merge, above all those of live packages, stay as they are.

## Notes of the code review

The first independent review of the code failed it with one blocking fault and three larger ones; all were shown with the real code and are corrected, each with a test that fails without the correction. The evidence of a family could come from questions that Yes ends early, or from more forecasts of losing markets: now each event counts once, from its named end (`test_neither_an_early_yes_nor_more_forecasts_of_a_loser_look_like_knowledge`). Markets that a running cycle may buy could lose their data in the next block when more than 16 were in play (`test_every_market_that_a_running_cycle_may_buy_keeps_its_data`). A forecast that waits was scored at the price of a later moment; the first correction of this reached research markets only, and the second review found the rest (`test_a_waiting_forecast_is_scored_at_the_price_of_its_first_judgement`). The envelope could give an old status the new release. Also: a hostile news list costs little time, a weather report of another station is refused, and no number reads minus zero.

## Findings of the reports

The nine cloud reports, the JARVIS comparison and the open items were put into one register of 24 adopted or tried findings, eleven for later and six refused, each with its reason and its test. It is part of the evidence return. A report was a lead and not proof; what is adopted here was run here.

## Limits

No edge is proven in any category, and nothing is called running, certified or profitable. The evidence value rules simulated entries of research topics only and replaces neither F13 nor F14. Deferred: S10-XL-BROAD-MARKET-RESEARCH-01-D001 to D015 in `docs/deferred_items_log.md`.
