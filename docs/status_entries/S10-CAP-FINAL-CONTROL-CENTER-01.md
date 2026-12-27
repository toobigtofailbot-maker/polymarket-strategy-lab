# S10-CAP-FINAL-CONTROL-CENTER-01 status entry

## Identity and authority

- WP ID: S10-CAP-FINAL-CONTROL-CENTER-01
- Branch: claude/s10-cap-final-control-center-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: d5abdbbe279e3769fcdd7737c2aa5654009120ab (PR #316 merge, head 1e69bb8356f1fd08700ebc9e02d3ced0fc15370c).
- Committed prompt SHA-256 a03b3115ce2adb5563974d3ea85b6b6f9b7620a2d40a00c856f1d040fba6492c.
- Committed spec SHA-256 a36c4c350fb7aa6a46e6cb2b2806ed0ece6d568fb2c434df55abeb9d7f4f342f.
- Independent certificate SHA-256 dada07f6784c00eb70af0651abbb00a004551e4993794ae37d27c002e3c41bdc, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: Karl alone. No self-certification, no deployment, no account or provider contact.

Karl ordered the final Control Center with a native Hermes conversation on 2026-12-26 as one XL package. Exact 49 paths of the frozen pair, PROTECTED/Risk 4. Pair and certificate are the first commit
of the branch; no product code was written before them. Three earlier pairs were refused by independent reviewers and are kept in the return ZIP. Paper engine, risk, gateway, recorder, live path, research
tick, deployment unit, dependencies and workflows are unchanged. Workflow network: Git synchronization, public skill index, package registry for a scratch build, PR publication and CI. Product network:
none. No order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

Amendment 01: the first certified pair of 48 paths is the first commit. The complete suite then failed in three tests. Two were repaired inside the scope: an import that the exact module list forbids, and a
made-up key header in a test. The third, an older acceptance test, counted 31 routes, and R018 orders seven more; its file was outside the scope. One path was added, and the pair was certified anew before that
file was changed. The other product code is older than this second certificate.

## Implementation and evidence

Everything here is CONTROLLED_FIXTURE. Nothing is AUTHORIZED_REAL_RUN or ECONOMIC_EVIDENCE. Dispositions, sources of the figures and what is PENDING: `docs/control_center_chat_contract.md`.

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | Dispositions of all requirements and pages, source of each key fact. `tests/test_operator_cockpit.py::test_contract_status_and_repo_truth_are_consistent`. |
| R002 | Done | Nine routes, five groups, tabs in the address, context bar. `tests/test_operator_cockpit.py::test_frontend_modules_routes_groups_and_tabs_are_exact`. |
| R003 | Done | One full check for an unchanged store. `tests/test_operator_cockpit_paper.py::test_an_unchanged_store_is_checked_once_and_every_other_one_again`. |
| R004 | Done | Every point equals an independent replay. `tests/test_operator_cockpit_paper.py::test_performance_equals_an_independent_replay_and_keeps_its_gaps`. |
| R005 | Done | Gaps equal the native report; a foreign report is not shown. `tests/test_operator_cockpit_paper.py::test_gaps_and_report_agree_with_the_native_runner`. |
| R006 | Done | A slow check holds no other read. `tests/test_operator_cockpit_paper.py::test_a_slow_check_does_not_hold_other_reads`. |
| R007 | Done | Unknown never becomes a number. `tests/test_operator_cockpit.py::test_display_functions_never_turn_unknown_into_a_number`. |
| R008 | Done | The recorded operations section is on the page. `tests/test_operator_cockpit_ops.py::test_the_page_shows_the_recorded_operations_section`. |
| R009 | Done | Off by default, fails closed. `tests/test_operator_cockpit_access.py::test_owner_access_is_off_by_default_and_fails_closed`. |
| R010 | Done | Each row of the boundary table and its order. `tests/test_operator_cockpit_access.py::test_hosts_proxies_origins_and_commands_follow_the_table`. |
| R011 | Done | Admitted once, ends once. `tests/test_operator_cockpit_chat.py::test_a_question_is_admitted_once_and_ends_once`. |
| R012 | Done | Facts come from the read projections and stay data. `tests/test_operator_cockpit_chat.py::test_facts_come_from_the_read_projections_and_stay_data`. |
| R013 | Done | Grounded replies; a proposal starts nothing. `tests/test_operator_cockpit_chat.py::test_a_reply_is_grounded_and_a_proposal_starts_nothing`. |
| R014 | Done | Records survive a restart and never run again. `tests/test_operator_cockpit_chat.py::test_history_survives_a_restart_and_never_runs_again`. |
| R015 | Done | The pinned native Hermes answers from its facts. Needs the pin; skipped elsewhere with the reason. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_the_pinned_parent_answers_from_the_facts_it_got`. |
| R016 | Done | Wrong provenance refuses. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_wrong_provenance_refuses`. |
| R017 | Done | No secret in the browser store or address, no second send. `tests/test_operator_cockpit_chat.py::test_the_chat_transport_keeps_no_secret_and_never_sends_twice`. |
| R018 | Done | Exact routes and content policy. `tests/test_operator_cockpit.py::test_exact_routes_limits_errors_and_no_mutation_routes`. |
| R019 | Done | Exact modules and imports. `tests/test_architecture_boundaries.py::test_control_center_modules_are_exact_and_bounded`. |
| R020 | Done | Contracts, runbook, deferred items and outcomes are current. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review`. |

Existing page tests now read all page modules together and keep their bans; the module list, the route list and the closed lists of the scope tests got exact new entries. The guard against a start hook of the
server allows one fixed text: the hook that ends an open question at server stop. It still refuses every other hook.

Two independent reviews of the built package, one of code and security and one of the pages, found no way from the conversation to a command, order, risk limit or gateway. The first
named 21 points in the code, the second 15 on the pages; each is repaired or kept with a reason in the return ZIP. Tests for the repairs: `tests/test_operator_cockpit.py::test_a_source_that_nobody_gave_names_its_start_option`,
`tests/test_operator_cockpit_chat.py::test_every_view_gives_its_facts_from_real_rows` and new cases in the tests of R003, R004, R007, R011, R013, R014 and R017.

The final review of the code at 5106f62 gave PASS_WITH_NOTES. Its one real defect is repaired: with an open refresh stream a stop of the server hung and an open question was not ended. The server now waits at most five seconds;
`tests/test_operator_cockpit_chat.py::test_a_stop_of_the_server_ends_the_running_question` shows it with a real server and fails without the limit. More wordings and number forms are refused in a reply, a recorded reason
code after the word token is allowed, and the due time of the research tick no longer uses the clock of the browser.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | requirement without disposition, key fact without projection, PENDING called PASS | refused, bounded, or shown as unknown |
| R002 | unknown tab, unknown route, copied link, back and forward, missing group, tenth route | refused, bounded, or shown as unknown |
| R003 | changed byte, appended event, exchanged file of the same size, old snapshot, failed check after a good one, link, missing file, two threads | refused, bounded, or shown as unknown |
| R004 | held position without price at start, middle and end, no fill at all, one event, 2000 and 2001 points, equity that never rises, loss below zero | refused, bounded, or shown as unknown |
| R005 | report of another store, older report, broken JSON, wrong schema, wrong type, duplicate key, link, missing file, store without the gap rule | refused, bounded, or shown as unknown |
| R006 | held check, two reads, write attempt | refused, bounded, or shown as unknown |
| R007 | null, UNKNOWN, empty text, NaN text, zero, negative zero, small and large amounts, only gaps, one point | refused, bounded, or shown as unknown |
| R008 | missing section, null section, wrong type, not configured, failed source | refused, bounded, or shown as unknown |
| R009 | missing, linked, readable by others, extra key, wrong type, past and too late not_after, short secret, wrong secret five and six times, expired by use and by age, fifth session, revoked twice, file changed in a session | refused, bounded, or shown as unknown |
| R010 | each row alone and two together, Host with other port, upper case, trailing dot, userinfo, IPv6, two Host or Origin values, Origin null, forged identity headers, command read and write | refused, bounded, or shown as unknown |
| R011 | missing, null, wrong type, empty, unknown and duplicate key, too long, control and direction characters, key-like text, same id twice, other content, busy, eleventh request, cancel at each state, sleep past the limit | refused, bounded, or shown as unknown |
| R012 | instruction in an id and in earlier talk, unavailable source, more than 60 facts, unknown context id, sealed or path-like value | refused, bounded, or shown as unknown |
| R013 | wrong form, unknown id, number from nowhere, claim of an own action in several spellings, secret, proposal in ASK, missing proposal in RESEARCH, foreign kind; allowed text stays allowed | refused, bounded, or shown as unknown |
| R014 | truncated, changed, foreign and extra file, 201 records, 31 days, second process, record of a running request | refused, bounded, or shown as unknown |
| R015 | two questions, changed facts, no matching fact, null fact, raise, sleep, broken reply, cancel | refused, bounded, or shown as unknown |
| R016 | each named difference alone | refused, bounded, or shown as unknown |
| R017 | each state, answer that comes after leaving, lost connection, repeat | refused, bounded, or shown as unknown |
| R018 | each extra method, unknown query, unknown id, unknown path | refused, bounded, or shown as unknown |
| R019 | pattern instead of a name, extra import, write call, socket, subprocess | refused, bounded, or shown as unknown |
| R020 | outcome without a proof, this package in its own list | refused, bounded, or shown as unknown |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first and in this order; nothing was installed. All others, with what each changed, are in the ledger of the return ZIP and in the PR body.

## Not tested empirically

No model, account, provider, host or real record was used. The offline transport proves the way of a question, not the quality of an answer. Measured times are from one workstation with made stores. The
deferred items name what is open.

## Rollback

Revert the exact certified list, or start the earlier release with its page. No store is changed, so no data has to be moved.

## Deferred

S10-CAP-FINAL-CONTROL-CENTER-01-D001 to D006 in `docs/deferred_items_log.md`. S10-CAP-INTEGRATED-LIVE-OPS-01-D010 is closed.
