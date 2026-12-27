# S10-CAP-SOURCE-BROKER-TIMEOUT-CLOSURE-01 status entry

## Identity and authority

- WP ID: S10-CAP-SOURCE-BROKER-TIMEOUT-CLOSURE-01
- Branch: claude/s10-cap-source-broker-timeout-closure-01
- PR and current live head: see GitHub PR metadata and PR body.
- Base commit: 06b2a5e63caabe2a0fda4b2d2583d112f02cdd86 (PR #318 merge, head aacc3db9d510d08a6300b49b8c9e336cfce55967).
- Committed prompt SHA-256 1e06cbc8201d2d12418e29e74f7789e9bc4b0655b6ed02a49b0c4fc381e7a39e.
- Committed spec SHA-256 beef7a0ffe3ebca3faab66e3c7df55754f247f2bdb85f67e472e4d325a6cb13a.
- Independent certificate SHA-256 9f97fddeae60e8d0081684aaedc327ed771483f66ac1b8b1322e4e91111edd6e, written by a separate review session and copied unchanged. It reviews the frozen pair, not the code.
- Final suite, security and hosted result: see exact-head PR body.
- Merge: Karl alone. No self-certification, no deployment, no account or provider contact.

Karl ordered this narrow repair on 2026-12-27 after the merge of PR #318. Exact 12 paths of the frozen pair, class SOURCE_BROKER_RUNTIME, PROTECTED/Risk 4. Pair and certificate are the first commit of the branch. A trial
of the correction in a scratch clone outside the repository came before the freeze, as Phase 4 of the state machine allows; no product code was on the branch before the certificate. Workflow network: Git
synchronization, public skill index, PR publication and CI. Product network: none. No order, zero capital, LIVE DISABLED, `PRODUCTION_METHODS` empty.

## Cause and decision

The caller of a question waits on a queue, the work looks at a clock, and nothing told the work that the caller had gone. When the two did not agree, or when the end fell into the connection or the TLS handshake, the work still
sent its request. The caller never took such an answer. The first hosted attempt of PR #318 showed such a late request; that failure stays on record as D001. Which of the two causes acted on that machine is not established.

The cut had a second gap. When a host announces `Connection: close`, which is the normal answer here, `http.client` forgets the socket before the body is read, so an open body was not cut. The independent review of the first
pair of this package found it. That pair was refused and is kept in the return ZIP; the second pair keeps the socket itself for the cut and is the certified one.

ADAPT: one `threading.Event` as the end, set before anything is closed or reported, and asked before each step. REJECT: retry, sleep, a margin on the clock, a lock, an executor, another HTTP library. The cut no longer uses the
method of the TLS socket, because that method leaves TLS first; this was found by reading, no unencrypted byte was ever seen.

## Implementation and evidence

Everything here is CONTROLLED_FIXTURE. Nothing is AUTHORIZED_REAL_RUN or ECONOMIC_EVIDENCE.

| Requirement | State | Implementation / evidence |
|---|---|---|
| R001 | Done | No new lookup, connection or request after the end, also with a clock that stands still. `tests/tools/alpha/test_source_broker.py::test_nothing_new_is_admitted_after_the_end`. |
| R002 | Done | The deadline itself is too late. `tests/tools/alpha/test_source_broker.py::test_the_deadline_itself_is_too_late`. |
| R003 | Done | Every open connection is cut before the caller goes on, also in a body after an announced close, and stays in TLS; also `test_a_body_that_hangs_is_cut_off_too`. `tests/tools/alpha/test_source_broker.py::test_what_was_admitted_is_cut_off_and_stays_in_tls`. |
| R004 | Done | Two orders made on purpose, and a real race of send and end in 120 rounds that stay where it tips over; both ends occur. `tests/tools/alpha/test_source_broker.py::test_no_request_begins_after_the_caller_has_its_answer`. |
| R005 | Done | A tool session ends with its first time-out. `tests/tools/alpha/test_source_broker.py::test_a_message_session_ends_with_its_first_timeout`. |
| R006 | Done | Earlier refusals and answers are unchanged. `tests/tools/alpha/test_source_broker.py::test_the_wire`. |
| R007 | Done | The caller has its refusal in time wherever the work hangs. `tests/tools/alpha/test_source_broker.py::test_one_question_ends_in_time_wherever_it_hangs`. |
| R008 | Done | Contract, deferred log, status and outcomes corrected. `tests/tools/validation/test_check_skill_registry.py::test_package_lessons_need_two_failures_and_a_review`. |

Three tests changed on purpose. `test_the_wire` and `test_one_question_ends_in_time_wherever_it_hangs` replace the connection, which now has an own connect step; the second uses real socket pairs and no waiting time as proof.
`test_package_lessons_need_two_failures_and_a_review` names this package in place of its merged predecessor.

## Negative test matrix

| Guard | Boundary or negative case | Result |
|---|---|---|
| R001 | end at the first lookup, connection, finished handshake and answer; second lookup, connection and handshake after a redirect; first and last piece of a body; each by time-out and by interrupt; interrupt right after the start of the thread | refused or bounded |
| R002 | clock at the deadline, after it and a millisecond before it in five steps; empty body; unchanged document | refused or bounded |
| R003 | end between admission and first byte, in the moment in which the last admission says yes, after the request; hanging body with a length and in pieces, and the address before a redirect, with and without an announced close; both ways closed | refused or bounded |
| R004 | connection finished directly after the end, and with its request directly before it; 120 rounds of a real race | refused or bounded |
| R005 | time-out in message one, two and three; time over between two messages | refused or bounded |
| R006 | redirect, private address, status, media, size, cut length | refused or bounded |
| R007 | hang in each of six parts | refused or bounded |
| R008 | outcome without a proof, this package in its own list | refused or bounded |

## Skills

ponytail (lite), Spec Kit and find-skills were invoked first and in this order; nothing was installed. All others, with what each changed, are in the ledger of the return ZIP and in the PR body.

## Not tested empirically

No public host was asked. The behaviour of the real lookup of an operating system under load, and of real hosts that answer slowly, is not known. A lookup or connection that had begun before the end may still finish. On Windows the abandoned thread notices the cut
only at the 10 seconds of its socket; the host sees it at once. An interrupt in the very moment in which the end is set is not covered.

## Rollback

Revert the exact certified list. No stored format changes; either release reads what the other wrote.

## Deferred

S10-CAP-SOURCE-BROKER-TIMEOUT-CLOSURE-01-D001 (resolved), D002 and D003 in `docs/deferred_items_log.md`.
