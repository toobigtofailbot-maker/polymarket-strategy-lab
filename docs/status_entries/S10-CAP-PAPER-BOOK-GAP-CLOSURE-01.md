# S10-CAP-PAPER-BOOK-GAP-CLOSURE-01 status entry

## Identity and authority

- WP ID: S10-CAP-PAPER-BOOK-GAP-CLOSURE-01
- Branch: claude/s10-cap-paper-book-gap-closure-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 1b649c21da3725061a728925d16150211ea9f4e8 (PR #315 merge, head 270d9f1d96711ef13eddab37a689ad0bc6ce7d4a).
- Committed prompt SHA-256 6c5e09091572bfada9f7870b3539cfc366bee392f994b63e511b96067ef40b5a.
- Committed spec SHA-256 ba4e3247d1f1bef72ccf31d591f77de37a04dd88cd04aa12f4b5cdeebed87891.
- Independent certificate SHA-256 cbc172cc7a65ec850cd355ac38279dd3516223c0091a988697f6303b64ec9950, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: Karl alone. No self-certification, no deployment, no account or provider contact.

Karl ordered this narrow repair on 2026-12-26 after the merge of PR #315. Exact fourteen paths of the frozen pair, class RESEARCH_PAPER_EVIDENCE, PROTECTED/Risk 4. Pair and certificate are the
first commit of the branch; no product code was written before them. One earlier pair was refused by an independent reviewer and is kept in the return ZIP. The paper engine, risk, gateway, recorder,
live path, research tick, dependencies and workflows are unchanged. Workflow network: Git synchronization, public skill index, PR publication and CI. Product network: none. No order, zero capital,
LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

Everything here is CONTROLLED_FIXTURE. Nothing is AUTHORIZED_REAL_RUN or ECONOMIC_EVIDENCE.

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | Reasoned gap with its witness, or a refusal. `tests/tools/alpha/test_paper_forward.py::test_a_book_nobody_can_trade_on_is_a_named_gap_and_corrupt_data_refuses`. |
| R002 | Done | Closed table of states for each asset. `tests/tools/alpha/test_paper_forward.py::test_a_gap_ends_only_with_a_new_trusted_book`. |
| R003 | Done | No mark, fill, intent, arrival reference or markout from before a gap. `tests/tools/alpha/test_paper_forward.py::test_nothing_uses_a_book_from_before_a_gap`. |
| R004 | Done | The same over stores that the native record types write. `tests/tools/alpha/test_paper_forward.py::test_a_recorded_store_with_untradeable_books_runs_to_a_report`. |
| R005 | Done | Parts, growth and a stop at each event give one journal. `tests/tools/alpha/test_paper_forward.py::test_a_run_in_parts_or_after_a_stop_gives_the_same_events`. |
| R006 | Done | The rule is applied again; with the store the history is compared. `tests/tools/alpha/test_paper_forward.py::test_a_changed_gap_is_refused_by_cold_verification`. |
| R007 | Done | Read as before, never continued. `tests/tools/alpha/test_paper_forward.py::test_an_earlier_run_directory_keeps_its_meaning_and_is_not_continued`. |
| R008 | Done | All refusals come before a decision starts. `tests/tools/alpha/test_paper_forward.py::test_a_refused_source_uses_up_no_decision`. |
| R009 | Done | Counts, never a result. `tests/tools/alpha/test_paper_forward.py::test_the_report_names_gaps_and_never_as_a_result`. |
| R010 | Done | The unchanged limit is now pinned at equality. `tests/tools/alpha/test_paper_forward.py::test_the_daily_loss_limit_stops_at_exact_equality`. |
| R011 | Done | The unchanged tick records the report once. `tests/deployment/test_research_cycle.py::test_the_tick_gets_a_verified_report_from_a_store_with_a_gap`. |
| R012 | Done | One pass, at most three events for each row. `tests/tools/alpha/test_paper_forward.py::test_the_mapping_is_one_pass_and_bounded`. |
| R013 | Done | Contract, activation row, D009, status and outcomes corrected. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review`. |

Three existing tests changed on purpose. `test_finite_offline_cli_no_network_no_daemon` follows the new reader signature with the same limits. `test_the_loss_limits_of_the_uncertain_programme` pinned the
defect D009 and now requires a finished run with a named gap. `test_package_lessons_need_two_failures_and_a_review` names this package in place of its merged predecessor.

## Reproduction and decision

On the base commit seven synthetic stores and files with such books ended in `MARKET_EVENT_INVALID` in each of three runs, without a report, and used up two decisions as `INTERRUPTED_OR_UNKNOWN`. With
this change all seven finish and verify. Real run directories of a version 1 and a version 2 plan, written by the base code, verify with byte-identical reports. Decision: ADAPT the native gap events in
front of the engine. REJECT a wider engine rule, because it changes the meaning of every stored journal. REJECT leaving such books out, because a decision could then use an older book.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 untradeable or corrupt | both sides, bid side, ask side empty, crossed, locked, each as whole book and change, crossed middle of a frame, price above 1, negative, not a decimal, NaN, size 0, unsorted side, missing asset, changed market, winner on a book, unknown kind, reserved and repeated lineage, text, time or value that the paper store cannot write | refused, bounded or a named gap |
| R002 gap state | heal without gap or new book, heal at the moment of its book, change after a crossed book, source gap inside a local one and the reverse, two assets of one market, all 7380 sequences up to four rows, with different and with equal times, against a second small model | refused, bounded or a named gap |
| R003 no use of an old book | order before the gap that arrives before, in and after it, partly filled passive order, markout target in and after the gap, expiry and resolution in the gap, held position, passive sale, decision at the exact receive time and one step later | refused, bounded or a named gap |
| R004 recorded store | last level removed and added again by a change, gap alone, gap with heal, overlap, heal later than its book, gap row before an observation of its or an earlier time, whole book that arrives while the store is read, unreadable store, unchanged store bytes | refused, bounded or a named gap |
| R005 resume and replay | stop at every journal event, limit below the backlog, observation sent again, shorter, changed, later and reordered store, foreign and made-up events, replay file with new and with all rows | refused, bounded or a named gap |
| R006 cold verification | sixteen forged journals with right hash chains, other rule id, tradeable book in place of a gap, removed source row, store of another source kind | refused, bounded or a named gap |
| R007 earlier runs | version 1 and 2 directories, added event in an earlier directory, unchanged bytes, stream without gaps | refused, bounded or a named gap |
| R008 no decision used up | corrupt row before, between and after the decisions, three repeats, times that go back in a file, between files and in a store, asset in two markets, crash after STARTED | refused, bounded or a named gap |
| R009 report of gaps | held position without a price, idea in a gap, ended gap | refused, bounded or a named gap |
| R010 daily loss at equality | loss equal to the limit, limit larger and smaller by the least step | refused, bounded or a named gap |
| R011 research tick | first tick, repeated tick, corrupt store twice | refused, bounded or a named gap |
| R012 bounded work | 20000 rows with exact counts, limit reached exactly and exceeded by one (R005) | refused, bounded or a named gap |
| R013 repo truth | outcome without a proof, this package not in its own list | refused, bounded or a named gap |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first and in this order; nothing was installed. wp-predraft-inspector, hermes-alpha-reuse-check, wp-minimum-test-plan, prompt-optimizer,
doc-coauthoring, wp-one-shot-review and wp-readiness-preflight came before the certificate. Skills used after the freeze are listed in the PR body.

## Not tested empirically

No real store, host, account or provider was used. How often real stores hold such books, how much trading time gaps cost and whether any strategy earns money is UNKNOWN. Measured times are synthetic
and from one workstation. No Codex session ran.

## Rollback

Revert the exact certified list. An older release does not know the rule, so do not continue a run directory of this release with it. Earlier run directories are never rewritten.

## Successor steps

They are listed once, with owner and trigger, in "Open activation steps" of `docs/research_platform_runtime_baseline_contract.md`.

## Deferred

S10-CAP-PAPER-BOOK-GAP-CLOSURE-01-D001 to D003 in `docs/deferred_items_log.md`. S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01-D009 is closed in software.
