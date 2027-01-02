# S10-PAPER-RECORD-V2-CUSTODY-01 status entry

## Identity and authority

- WP ID: S10-PAPER-RECORD-V2-CUSTODY-01
- Branch: claude/project-thread-3okzsq
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: b6fad798070c6dd8b705fc55ef56b14e510b4abb (PR #325 merge).
- Committed prompt SHA-256 0525080465edd9040e37376232ca0f46acce2665f6134f3ac3105022f1716b3b.
- Committed spec SHA-256 0d66737d4a46272e4502e0e184240c27b8d1cd84ce97738ea4e3f5b9bed5b388.
- Independent certificate SHA-256 8f019e70d70e228b9ddab1608c142fdfc94eb725d54952d0431b18353b6988b0, written by a separate review context and copied unchanged. It reviews the frozen pair, not the code. The independent review refused the pair once, because two lists of crossed boundaries in the spec contradicted each other. A certified pair of 17 paths was then replaced, before anything was pushed, when the host showed the fourth fault.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: the author never merges; Side27 reviews and merges by the standing authorization of the owner of 2027-01-01. No self-certification.

Exact 18 paths, PROTECTED/Risk 4. Pair and certificate are the first commit of the branch. The corrections existed before the freeze as a trial in a scratch clone.
Workflow network: Git synchronization, PR publication and CI. Research network before the freeze: public market pages were read. Product network: no address, method or request changes. No order, no capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## What happened

The release of PR #325 takes a record of version 2 in the paper service. The custody process of the model route took version 1 only, so each model task and each question under the signed record would have ended as `STANDING_INVALID`. A run with the pinned Hermes and a version 2 record showed it before the observation of 24 hours began; every earlier run of that kind had a version 1 record, and the hosted runner has no pinned Hermes.

A search for readers that do not know a version in use found two more in the running paper system. The Control Center called each run report of version 4 unreadable. The end of a market was read only from `umaResolutionStatus`, which a market of protocol V2 does not have: of the 800 public markets that closed last, read on 2027-01-01, 771 were V2. No market that the running system had chosen was one.

The paper service of the same release ended three times on the host with a TypeError and was started again after 30 seconds. The collector makes the folder of a new segment before it reads the market pages and writes the selection after them; a step in between wanted a role pair and read the markets of a selection that was not there.

## Implementation and evidence

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | `siwc_standing` takes exactly versions 1 and 2. `tests/deployment/test_autonomous_paper.py::test_the_custody_takes_every_form_of_the_record_that_the_service_takes`, which runs without the pinned Hermes |
| R002 | Done | One run from the public page to the closed account and the page. `tests/deployment/test_autonomous_paper.py::test_a_record_in_the_signed_form_runs_from_the_page_to_the_closed_account` |
| R003 | Done | `REPORT_SCHEMAS` has version 4. `tests/test_operator_cockpit_ops.py::test_the_page_shows_the_last_closed_cycle_of_a_verified_chain_and_nothing_else` |
| R004 | Done | `over` reads the field of the market's own version. `tests/deployment/test_autonomous_paper.py::test_only_a_recorded_exact_resolution_settles` |
| R005 | Done | `task` makes nothing without a selection and says why. `tests/deployment/test_autonomous_paper.py::test_no_role_is_asked_while_a_new_segment_has_no_selection_yet` |
| R006 | Done | Contracts, records, outcome of the merged predecessor. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review` |

With the exact amounts of the signed record the run of R002 passed too, in a local scratch clone; the file in the repository has made-up amounts. The 771 real V2 rows were read by the corrected function: each gives the winner that its final prices name.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | version 3, a cut, empty, missing, numeric or listed version | STANDING_INVALID |
| R001 | version 2 with a live mode, another release, another route or a false statement | STANDING_INVALID |
| R003 | changed, linked or foreign files | the account stays closed, as before |
| R004 | V2 with status active, inactive, other case, empty, missing, listed or true | the market stays open |
| R004 | V2 with only the older field, V1 with only the newer one, an unknown version name | the market stays open |
| R004 | an end at two equal prices, in both versions | ended without a winner; nothing settles |
| R005 | newest folder without a selection, a wanted pair, a market with a fresh source | no task, the service goes on; asked when the markets are chosen |
| R006 | this package in the outcome list | refused |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first in this mission. What else was invoked is in the PR body. Context7 gave the page of the official documentation on the status field of V2 markets, which decided the form of R004.

## Not tested empirically

A role pair that is accepted live under the new record, and the settlement of a real V2 position. The steps after the merge show the first.

## Rollback

Revert the pull request. No stored format changes. The earlier release refuses every model task under a version 2 record.

## Deferred

S10-PAPER-RECORD-V2-CUSTODY-01-D001 to D003 in `docs/deferred_items_log.md`.
