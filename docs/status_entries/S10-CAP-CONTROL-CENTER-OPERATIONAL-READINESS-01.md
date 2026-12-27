# S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01 status entry

## Identity and authority

- WP ID: S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01
- Branch: claude/s10-cap-control-center-operational-readiness-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 4f342d82de0979c47b2d9c0331b22b4692fcaae6 (PR #317 merge, head 8a16f49fe5a464705a3f5e6fbfbea37d19ae2f71).
- Committed prompt SHA-256 27a030aba3c8b3e168317ad6e60caa623d01b674ad3a97198c9bf61008317f44.
- Committed spec SHA-256 596f9a4739a60cad75b3bd90cbecbfa94be2c899c0bf14e5c348ecf047d10d7e.
- Independent certificate SHA-256 e4a86614f417fbdca6fb80111b54eac65d1c3d0c385325e536957144f8d96ec6, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: Karl alone. No self-certification, no deployment, no account or provider contact.

Karl ordered this operational readiness package on 2026-12-26 and authorized it as XL with at most 50 files. Exact 38 paths of the frozen pair, PROTECTED/Risk 4. Pair and certificate are the first commit of the
branch; no product code was written before them. Two earlier pairs were refused by the independent reviewer and are kept in the return ZIP. The second commit is the protection of the hosted checks, before every other
sensitive change. Owner access module, specialist contracts, base unit, paper engine, risk, gateway, recorder, live path, research tick, dependencies and workflow files are unchanged. Workflow network: Git
synchronization, public skill index, public documents of Tailscale, PR publication and CI. Product network: none. No order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Implementation and evidence

Everything here is CONTROLLED_FIXTURE. Nothing is AUTHORIZED_REAL_RUN or ECONOMIC_EVIDENCE. Three names are never mixed: offline test (no provider way), provider test (the whole provider way with a provider in
memory), provider (a real model). The third was not run. R005 to R009 and R011 need Linux with the approved pinned profile; elsewhere they skip with the reason, and a skip is no proof.

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | Hosted checks treat the boundaries as protected. `tests/tools/ci/test_risk_tier.py::test_risk_tier_protected_boundaries_force_tier_three`. |
| R002 | Done | Every page, the stream and the conversation work through a private HTTPS proxy with a session. `tests/test_operator_cockpit_access.py::test_the_whole_dashboard_works_through_a_private_https_proxy`. |
| R003 | Done | Without a session the page takes everything away. `tests/test_operator_cockpit_access.py::test_the_page_takes_everything_away_without_a_session`. |
| R004 | Done | A stream ends with its session and opens again after a sign-in. `tests/test_operator_cockpit_stream.py::test_a_stream_ends_with_its_session_and_opens_again_after_a_sign_in`. |
| R005 | Done | A chat grant is exact. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_a_chat_grant_is_exact_and_fails_closed`. |
| R006 | Done | The chat lane and the specialist lane never open each other. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_the_chat_lane_and_the_specialist_lane_never_open_each_other`. |
| R007 | Done | A window counts every turn and repeats none. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_a_window_counts_every_turn_and_never_repeats_one`. |
| R008 | Done | The pinned Hermes answers through the custody module with a provider in memory. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_the_pinned_parent_answers_through_custody_with_an_in_memory_provider`. |
| R009 | Done | Every provider failure refuses once. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_every_provider_failure_refuses_once`. |
| R010 | Done | A provider is ready only while its window is held. `tests/test_operator_cockpit_chat.py::test_a_provider_is_ready_only_while_its_window_is_held`. |
| R011 | Done | The attended command shows no secret and grants nothing. `tests/research_runtime/hermes_controlled_runtime/test_conversation.py::test_the_attended_command_shows_no_secret_and_grants_nothing`. |
| R012 | Done | Only what one record proves is called proven. `tests/test_operator_cockpit_chat.py::test_only_what_one_record_proves_is_called_proven`. |
| R013 | Done | The page keeps proven and own words apart. `tests/test_operator_cockpit_chat.py::test_the_page_keeps_proven_and_own_words_apart`. |
| R014 | Done | The drop-in adds private access and no authority; the runbook is complete. `tests/deployment/test_runtime_baseline.py::test_the_owner_drop_in_adds_private_access_and_no_authority`. |
| R015 | Done | Exact modules and imports. `tests/test_architecture_boundaries.py::test_control_center_modules_are_exact_and_bounded`. |
| R016 | Done | Repo truth is current. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review`. |

With a private public name the server no longer allows the local development origins. The proxy test showed that they were still allowed there.

The independent review of the first code commit refused it. Its main reason was a runbook step that would have opened every page to the private network before the sign-in was active. Repaired with a test each: the order of
the private name and the drop-in; an unattended page signs out after 30 minutes; the text of a refused reply is removed from the hand-over; a lost terminal or a stop ends a running turn; looks at the window at the same
time; a refused read of the conversation; the list of routes; `no-store` on every answer below `/api`. Mutation tests added a test for the second line of checks inside the child.

The owner then allowed Codex. Its read-only review of commit 9f44024 (model gpt-6.2-sol, no network, clean copy) said FAIL with three points. All are repaired with a test each: step 15 of the runbook took the
word of the terminal alone, although the page can still refuse that answer; and an open page kept offering a model window that had ended, although the server refused the question; and a credential
that the provider sends back could reach Hermes. A real stream repeats the whole text at its end, so a credential cut over its pieces was refused before. Written with escaped characters, or never in one
piece, it reached Hermes; custody now looks at the decoded stream and at the joined answer first. The first form of this repair looked at the answer text only; the native reviewer and a second look by Codex (at aee74c4, again FAIL) found the summary of the
thoughts and the response id open. Both are covered now, and so are the two other points of that second look: the conversation tab did not notice a window that opened later, and `.5` was read as 5, so that a fact of 5 covered it. A third and a fourth look (at ff29418 and 82507c6, both FAIL) and the native reviewers found small errors of these repairs, all repaired: escapes inside escapes, a search
that became slow on many backslashes, an older read that replaced a newer one, a notice that stayed too long, and the name of a fact as the ground for a decimal.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | a protected path alone, a new file in a named directory, a neighbour that is not named | refused, bounded, or shown as unknown |
| R002 | nobody at the page for 30 minutes, list of routes, kept answers, no cookie, two cookies, expired, revoked, foreign and loopback Host with forwarding header, forged identity headers, foreign Origin, missing CSRF, command read and write | refused, bounded, or shown as unknown |
| R003 | first read refused, refused between two reads, unknown code, lost connection, sign-out without an answer | refused, bounded, or shown as unknown |
| R004 | sign-out, expiry, changed and missing owner file, old cookie | refused, bounded, or shown as unknown |
| R005 | each field missing, wrong, extra, of the wrong type; too long, expired, too short; UNKNOWN cost not accepted; other owner, release, worker, selection, model | refused, bounded, or shown as unknown |
| R006 | plan, grant and record of one lane in the other, wrong alias | refused, bounded, or shown as unknown |
| R007 | lost terminal, stop signal, second start of a grant, lost journal, eleventh turn, lost child, old, foreign and changed question | refused, bounded, or shown as unknown |
| R008 | a host that passes on a wrong digest, text, marker or report; real exits denied, one call, exact body, no bearer or private path outside the child | refused, bounded, or shown as unknown |
| R009 | malformed, cut, empty, failed and too large stream, 401, 429, 500, redirect, no connection, timeout, other model, tool call, echoed bearer (whole, in two parts, escaped in the stream, the answer, the thoughts or the response id), cancel, busy and changed slot | refused, bounded, or shown as unknown |
| R010 | no command, each wrong field, damaged file, foreign answer, cancel, time limit, end of command and server, both flags, a window that opens or ends while the page is open | refused, bounded, or shown as unknown |
| R011 | no terminal, other platform, missing file, Ctrl-C | refused, bounded, or shown as unknown |
| R012 | cut or reordered label, negation, other unit, joined statement, other language, amount as a word, nothing proven | refused, bounded, or shown as unknown |
| R013 | unknown fact, answer of an earlier form, unknown profile | refused, bounded, or shown as unknown |
| R014 | a private name before the drop-in, extra directive, missing reset of the start line, public address, unknown flag, a sign-off by the terminal alone | refused, bounded, or shown as unknown |
| R015 | extra import, write call, socket, real transport | refused, bounded, or shown as unknown |
| R016 | outcome without a proof, this package in its own list | refused, bounded, or shown as unknown |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first and in this order; nothing was installed. All others, with what each changed, are in the ledger of the return ZIP and in the PR body.

## Not tested empirically

The bot used no model, account, credential, provider, host or private network; Codex was used in development only. The HTTPS proxy is one of the tests and says nothing about Tailscale Serve. The drop-in was checked as text; `systemd-analyze` was not
available. How well a real model keeps to the form of a proven statement is not known.

## Rollback

Revert the exact certified list, or start the earlier release with its page. No store is changed. Records of the new answer form stay readable for the earlier page, because summary and evidence are kept.

## Deferred

S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01-D001 to D003 in `docs/deferred_items_log.md`. S10-CAP-FINAL-CONTROL-CENTER-01-D003 is closed; D001, D002 and D004 are closed in software and wait for real proof; D005 and D006 stay open.
