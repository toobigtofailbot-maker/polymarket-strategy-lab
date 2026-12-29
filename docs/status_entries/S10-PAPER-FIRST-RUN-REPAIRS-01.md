# S10-PAPER-FIRST-RUN-REPAIRS-01 status entry

## Identity and authority

- WP ID: S10-PAPER-FIRST-RUN-REPAIRS-01
- Branch: claude/s10-paper-first-run-repairs-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 398f65c962c8d42f43b4e69954efbda6dda3cbef (PR #322 merge).
- Committed prompt SHA-256 730fa83c06b825b7eaf2223a2d3a079626df041588f8fd2d3be7eb1ba0ac88cc.
- Committed spec SHA-256 ed24ef7cdd7e9bb74f9b6bddc8b8d1ee7374e91fc41078639144fbec5f76f259.
- Independent certificate SHA-256 c64fa7abc659689b0ce6a32586eb59869c0d9199a5c950223c5f6f0544f1983a, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: the author never merges; the merge is the owner's, after the review of Side27. No self-certification.

The first independent review refused the pair: it said that the unit may write no folder below the home of the account, while the unit needs four of them. The words were corrected before the certificate.

Exact 20 paths, PROTECTED/Risk 4. Pair and certificate are the first commit of the branch.
Workflow network: Git synchronization, PR publication and CI. Product network: no address, method or request changes. No order, no capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## What happened

On 2026-12-29 the owner installed the standing record and the paper services ran on the host for the first time under it.

1. The stream reconnected 11 times in about two minutes. Each time a price change had named best_ask 1 for a book without asks or best_bid 0 for one without bids, and the reader took this for a gap.
2. 19 tasks failed with PROVIDER_WORK_ROOT_NOT_NEUTRAL before any claim, because the unit named a work folder below the home of the account.
3. With a neutral folder one task made its claim and was refused with DELEGATION_REFUSED and 0 requests sent. The account is named like the venue, and each question names the venue. The model service was then stopped.

## Implementation and evidence

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | `_apply_delta`: 0 and 1 stand for an empty side, nothing else. 765 recorded real frames in order: 11 gaps before, none after. `tests/data_layer/polymarket/test_market_truth_websocket.py::test_an_empty_side_is_named_by_the_bound_of_the_price_range` |
| R002 | Done | `private_canaries` leaves out exactly `polymarket`. `tests/tools/alpha/test_hermes_provider_specialists.py::test_w14b_blind_specialist_commitments` |
| R003 | Done | `--work-root /tmp` with PrivateTmp. `tests/deployment/test_runtime_baseline.py::test_the_autonomous_units_have_exact_rights_and_start_nothing_alone` |
| R004 | Done | `Models.refusal` asks the folder check of the runtime. `tests/deployment/test_autonomous_paper.py::test_a_work_folder_that_names_the_account_begins_no_task` |
| R005 | Done | One JSON line with task number and codes. `tests/deployment/test_autonomous_paper.py::test_the_closed_codes_of_a_refusal_are_in_the_journal_only` |
| R006 | Done | Contracts, runbook, records, outcome of the merged predecessor. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review` |

On the host, under the real account name, without network and with made-up answers: the case of the refused task gives the same class on the base code, with PROVIDER_PRIVATE_CONTEXT_VISIBLE among its codes; on this code three real frozen cases end as ACCEPTED with two answers each.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | wrong value for an empty side, the opposite bound, the bound for a side that has levels | gap, as before |
| R002 | another account name; the home folder of the service account | stays private |
| R003 | a further or missing line of the unit | test fails |
| R004 | unfit folder with an open task; fit folder beside it | no task begun; task begun |
| R005 | a reason without codes | no line |
| R006 | this package in the outcome list | refused |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first in this mission. What else was invoked is in the PR body.

## Not tested empirically

A real answer of the provider to a role pair. The deployment after the merge shows it.

## Rollback

Revert the pull request. No stored format changes. The earlier release reconnects at thin books and asks no role on the server.

## Deferred

S10-PAPER-FIRST-RUN-REPAIRS-01-D001 (first real answer) and D002 (markets that wait their day) in `docs/deferred_items_log.md`.
