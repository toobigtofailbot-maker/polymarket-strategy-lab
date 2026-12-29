# S10-HERMES-SIWC-IDENTITY-FORM-01 status entry

## Identity and authority

- WP ID: S10-HERMES-SIWC-IDENTITY-FORM-01
- Branch: claude/s10-hermes-siwc-identity-form-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 2e6d121d9e18482a44104813690f742281a5ecd5 (PR #321 merge).
- Committed prompt SHA-256 a674532e5269b8102697e154785abd7d7a8e03e6cb98f4d38a9e1bf1881a0d5e.
- Committed spec SHA-256 81ff51c6b5159355c16fb3feb0cbbd0b7bfd495f1ec8e90faca3eec489b92ce6.
- Independent certificate SHA-256 9fa40e0f461d5b1869fb1021ee95ebfb3601a1aebe6117a27e0132b85625473f, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: the author never merges; the merge is the owner's, after the review of Side27. No self-certification.

The post-merge activation order of 2026-12-29 allows one repair PR for a real gap in the code. Exact 13 paths, PROTECTED/Risk 4. Pair and certificate are the first commit of the branch.
Workflow network: Git synchronization, reading public documentation of OpenAI, PR publication and CI. Product network: no address, method or request changes. No real credential was opened. No order, no capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## What happened

The first real sign-in with ChatGPT on 2026-12-29 was completed, and the hand-over to the server stopped with TRANSFER_INVALID before a transfer file was written. The login accepts the audience of the ID token as text or as a list; the hand-over and every later use compared it with plain text only. The official example of OpenAI shows a list with one entry. With made-up tokens the plain form passes and the listed form gives the same stop. The real token was not opened, so its form is a conclusion.
While repairing it a second fault was found by reading: a renewal that brings a new ID token would have stopped the bot after the first hour, with the renewal token already spent. OpenAI does not say whether it sends one.

## Implementation and evidence

Tests use made-up tokens only. Hosted runners have no pinned Hermes: there only the check itself and the hand-over of its bytes run. With the pin, the login and the hand-over ran in the native child on Windows, and the import, the use of the stored credential and the renewal on Linux, both with the listed form; the results are in the PR body.

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | `siwc_identity`: text or exactly one entry, with issuer and subject; ten other forms refused. `tests/research_runtime/hermes_controlled_runtime/test_oauth_plan_stage_b.py::test_siwc_selected_registration_handoff` |
| R002 | Done | One check at login, hand-over, import, use and renewal; two audiences end the login without a registration. `tests/research_runtime/hermes_controlled_runtime/test_oauth_plan_stage_b.py::test_siwc_selected_registration_handoff` |
| R003 | Done | No, the same and a new ID token go through and the first is kept; six broken or foreign ones stop, with the old bytes, the open journal entry and no second request; one that cannot be read now has the code TRANSFER_INVALID. Each use refuses a stored token of another identity before any request. `tests/research_runtime/hermes_controlled_runtime/test_oauth_plan_stage_b.py::test_siwc_non_dispatch_preflight_receipt` |
| R004 | Done | The signature check of the login is unchanged. `tests/research_runtime/hermes_controlled_runtime/test_oauth_plan_stage_b.py::test_security_profile_oauth_claims_and_malformed_input` |
| R005 | Done | Contract, records, outcome of the merged predecessor. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review` |

Two rows of the table of models in `docs/hybrid_intelligence_contract.md` were wrong: gemma-4-26b had the memory of its whole unit (13.00 GiB) in place of the program (11.10 GiB), and Ling-3.0-tiny Q5 its first six tasks in place of the whole run (15 of 36, 5.44 GiB). Source: the recomputed results `RECOMPUTED.csv` in the first return ZIP of S10-XL-OPERATIONAL-CLOSURE-02. The choice of the model does not change.

The first independent review refused the pair: its words on the merge did not match the rulebook, and two cases that it named had no test. Both were repaired before the certificate.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | two entries, other entry, empty, nested, object, nothing, other text; other and missing subject; other issuer | refused at the check and at the hand-over |
| R002 | login with a second audience; stored token with another subject, a second audience or another issuer | refused; no registration and no credential, or no request |
| R003 | broken, empty and foreign ID token in a renewal: subject, audience, second audience, issuer | refused; nothing replaced, open journal, no second request |
| R004 | expired, future, other issuer, audience, nonce, algorithm, nested header | refused as before |
| R005 | this package in the outcome list | refused |

Each part of the check and each place that asks it was removed once: the parts, the hand-over and the login on Windows, the stored use and the renewal on Linux. A test found each.

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first in this mission. What else was invoked is in the PR body.

## Not tested empirically

That a real token of OpenAI passes, and whether a real renewal brings an ID token. The next step of the owner and the first hour after it show both.

## Rollback

Revert the pull request. No stored format changes. The earlier release refuses such a session and sends nothing.

## Deferred

S10-HERMES-SIWC-IDENTITY-FORM-01-D001 (unclear text of OpenAI on tokens of a server) and D002 (ID token in a renewal) in `docs/deferred_items_log.md`.
