# S10-PLAN-ROUTE-ANSWER-SHAPE-01 status entry

## Identity and authority

- WP ID: S10-PLAN-ROUTE-ANSWER-SHAPE-01
- Branch: claude/s10-plan-route-answer-shape-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 27a1936d225603d5d4db1f970c5b2f8ea079382c (PR #323 merge).
- Committed prompt SHA-256 468241a5367cb9ec6daaf9f593132acbaedfc914aa9551b44165d1c46b538f11.
- Committed spec SHA-256 8dc07412034d93025b989a6b96404b04f172b991ac49174f4e3c77b643f23571.
- Independent certificate SHA-256 4f97f3223d012de5d8338c440ef9d1563f82366fe146452115a695ae35f435a4, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code. The independent review refused the pair once, for three sentences that contradicted each other or the evidence. A still earlier pair, which also changed the parser, had been certified and was withdrawn by the author when the two real answers showed that this was not needed.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: the author never merges; the merge is the owner's, after the review of Side27. No self-certification.

Exact 15 paths, PROTECTED/Risk 4. Pair and certificate are the first commit of the branch.
Workflow network: Git synchronization, PR publication and CI. Product network: no address, method or request changes. No order, no capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## What happened

On 2026-12-29 the release of PR #323 ran on the host under a new record of the owner. Task 32 was the first task whose requests reached the provider: 2 sent, 2 answered, 0 completed. The first code was PROVIDER_CONTENT_TYPE_INVALID, which is set only after status 200 and a complete body. The model service was stopped after this one task.

The header value was not recorded; public reports of other projects say that the plan route leaves it out or says text/plain. The two answers themselves were kept in the private folder of the task. The parser of that same release accepts both: nothing but the header was wrong.

The first live block of the same release had 2 reconnects in 15 minutes instead of 34 to 81 before. Both came from a correct message with three changes of one book: the reader compared the best prices after the first change, but they hold after the third.

## Implementation and evidence

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | The check of the content type is gone from the forwarder of the custody child. `tests/tools/alpha/test_hermes_provider_specialists.py::test_w14bc_real_transport_boundary` |
| R002 | Done | `custody_response` is unchanged; pages, error objects, plain words and an empty body are refused. `tests/tools/alpha/test_hermes_provider_specialists.py::test_w14bc_budget_and_provenance` |
| R003 | Done | `_apply_frame` compares at the last change of a message and puts the levels back after a failure. `tests/data_layer/polymarket/test_market_truth_websocket.py::test_the_best_prices_of_a_message_hold_after_its_last_change` |
| R004 | Done | Contracts, records, outcome of the merged predecessor. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review` |

On the host, under the account of the service and without network, the two stored real bodies went through the whole native path of the frozen case of task 32 with this correction: 2 sent, 2 answered, 2 completed, result ACCEPTED; the outcome of the pair is an abstention. Three frozen real cases with made-up answers end as ACCEPTED too. The hosted runner has no pinned Hermes and leaves the native runs out.

13 recorded real blocks with 58,558 messages were replayed on the host with both rules: 48 breaks on the base, 37 here, in no block more than before. In the live block of the merged release 2 became 0. In 3,805 messages with several changes of one asset the named best prices were always the same. Of the 37 that stay, 13 were looked at one by one; see D001.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | header missing, empty, text/event-stream, text/plain, application/json | the same answer comes through |
| R001 | wrong status, encoding, size, time, number of events | refused with their own codes, as before |
| R002 | a page, an error object, plain words, an empty body | PROVIDER_STREAM_TRUNCATED, PROVIDER_STREAM_MALFORMED or PROVIDER_STREAM_TERMINAL_INVALID |
| R003 | wrong best price after the last change, missing level, unknown level, crossed on the way, the changes in two messages | gap; no level of the message stays |
| R004 | this package in the outcome list | refused |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first in this mission. What else was invoked is in the PR body.

## Not tested empirically

A role pair that is asked and accepted live. The deployment after the merge shows it.

## Rollback

Revert the pull request. No stored format changes. The earlier release refuses the real answers of the plan route for their header.

## Deferred

S10-PLAN-ROUTE-ANSWER-SHAPE-01-D001 (change not younger than the first book) in `docs/deferred_items_log.md`. S10-PAPER-FIRST-RUN-REPAIRS-01-D001 (first real answer to a role pair) stays open until the deployment.
