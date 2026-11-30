# S10-CAP-BOT-IMPROVEMENT-01

B5-B/W10 (A9 governed engineering improvement) plus B6/W11 (operations read-side and recovery), bundled. An
offline zero-authority diagnostic and read-side package of exactly 24 paths (revision 2, Side27 F01 XL amendment;
revision 1 was 18 paths, L). Branch
`claude/s10-cap-bot-improvement-01` was cut from clean synchronized main `6890315` (merge of PR #288, head
`29e3ee8`). PR #268 is open, separately owned and untouched; nothing is stacked on it.

## Identity

- WP ID: S10-CAP-BOT-IMPROVEMENT-01
- Title: B5-B/W10 A9 governed engineering improvement + B6/W11 operations read-side and recovery
- Branch: claude/s10-cap-bot-improvement-01
- PR: see GitHub PR metadata and PR body.
- Base commit: 689031553437337729fcc6ebcc3299a3d3d3e9be
- Validated implementation commit: recorded in the PR body (this fragment is stable and non-self-referential).
- Current live PR head: see GitHub PR metadata and the PR body. This status fragment does not encode dynamic PR metadata or the SHA of the commit that contains it.
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md from the posted-body verifier result)

## Authority Posture

- Package class: RUNTIME, Risk 3, offline diagnostic (`OFFLINE_A9_ENGINEERING_DIAGNOSTIC`).
- Implementation authority: YES, Karl's W10 + W11 implementation authorization for the frozen package.
- Report/export authority: YES (one PR and the report-back only). Merge authority: NO. Karl alone merges after Side27's independent review.
- Hermes, model and provider dispatch authority: NO. A9 starts no Hermes child, model or provider call. The existing approved pinned offline scripted W01 harness runs only during test fixture setup.
- Code, prompt, policy, skill and strategy change authority for A9: NO. A9 proposes; it never edits, applies, approves or releases.
- Scheduler, paper, execution, live, credential and dependency authority: NO.
- Canonical evidence authority: none. Writes go only to caller-named external scratch and output files.
- Network authority: none for runtime, product, source or provider APIs. Workflow network only: git fetch/push, GitHub PR publication and hosted CI, plus the targeted public static exact-pin source reads for R3-21/25/29 (`gh api`, read-only).
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): all untouched. The cockpit change is one opt-in read-only GET route and one `/ops` panel.

## Implementation

Contract: `docs/bot_improvement_operations_contract.md`.

- `bot_improvement.py` (pure): A9 handoff and A8 return binding, closed engineering-fact derivatives, localization,
  six-lane triage with deduplication and preserved contradictions, proposal / non-proposal, intake and fixture
  verdicts, predeclared comparison, recovery inspection and authorization records, 36-row capability
  reconciliation, receipt core and the operations projection.
- `run_bot_improvement.py`: `run`, `resume`, `verify`, `intake`, `inspect`, `recover`, `export`. It reuses the native
  B5-A snapshot/witness discipline, the native B4 writer, journal, guard and verifiers, and the native WP32
  summarizer in-process. WP30/WP34/WP36 output is consumed as captured JSON. Source blobs are parsed with `ast` only.
- `operator_cockpit_agent_ops.py` (stdlib only) and `operator_cockpit.py`: the projection is read per request from
  the operator-configured path, checked against the configured sha256, and validated against the closed schema.
  Nothing else is configurable from the browser. The default route set (31) is unchanged.
- Frontend: typed query, read-only panel in the existing `/ops` view, two Storybook stories (verified, unavailable).
- No native module changed or imports A9. The native code identities equal their merged-base values (R010).

## F01 amendment (revision 2, 24 paths)

Karl explicitly authorized Side27's F01 XL amendment on 2026-11-29 after the full local suite and the
full-history gitleaks scan showed that the original 18 paths could not pass existing historical gates. Six paths
were added; the 14 requirements, evidence nodes, authority flags, W12 and Karl-only merge are unchanged.

- **F01-A:** `.gitleaksignore` gains exactly the four scanner-provided fingerprints of frozen revision-1 prose
  (commit `c42728c`, prompt line 106, spec lines 377/381/615, rule `generic-api-key`). Each was manually
  classified as a refusal-category word list, not a credential. Entries go from 21 to 25, and
  `EXPECTED_FINGERPRINT_COUNT` changes only from 21 to 25. Config, rules and existing entries are unchanged.
- **F01-B:** the two historical architecture byte comparisons (AUTO-01, AUTO-02) require each of the three
  reviewed literal additive blocks of `tests/test_architecture_boundaries.py` exactly once, remove only those
  literals, and keep their exact old-base equality. Duplicate, altered and extra bytes still fail.
- **F01-C:** the cockpit command and stream tests append exactly the two trailing config fields and change the
  story count from 36 to 38. Old field order, defaults and stream/mock constraints are retained.
- **F01-D:** the prompt and spec are re-frozen as revision 2 (XL, 24 required == allowed == actual).
- **Classification:** D (scope compatibility: underestimated historical test pins), H (scanner prose
  classification), C (evidence on old heads no longer applies), F (the loader regex used a word that the
  official-client boundary bans in `src/`; fixed in `55e55df`). Dedicated guard simplification is DEFERRED until
  after W12 (D009).

## F02 correction (same 24 paths, frozen bytes unchanged)

Side27's follow-up 02 reproduced four defects on `b67e5d3`. All evidence on earlier heads is historical.

- **F1:** intake and export consumed a receipt whose self-declared id was trusted after the native verify. Now the
  bytes captured before the verify are consumed and their id is recomputed, with a file, directory, root receipt and
  lock witness before, after and directly before the write.
- **F2:** one next-cycle authorization could run repeatedly, at any destination, with substituted evidence. Now it
  binds the exact inputs, layout, prior state, prospective plan and paths, and one durable exclusive claim precedes
  the single native run on a private copy.
- **F3:** malformed JSON shapes escaped the loader as a 500, and a fabricated inspection was exported. Now types come
  first, every failure is the closed 503, and an inspection must equal a fresh native inspection of its target.
- **F4:** resolution and coverage were inferred from weak signals, and a legitimately different WP was a defect. Now
  resolution needs the exact diff, blobs and comparable pass; every other unpinned outcome is a request; WP36 is
  orientation only, so the former second finding is withdrawn.

The pure core's inspection and authorization records are the only changed record schemas
(`side27-a9-next-cycle-authorization-v2`). Native B4, B5-A, LEARN and WP30/32/34/36 bytes are unchanged.

## F03 correction (same 24 paths, frozen bytes unchanged)

Side27's follow-up 03 accepted F1, F3 and F4 and left one F2 residual on `4b952df`: the prior state was inspected before
the claim, but not again before the native call. Evidence on earlier heads is historical.

- `_next_cycle` now inspects the target again and checks the destination again after the claim and the last input
  comparison, directly before the native B4 `run`. A late lock, journal or layout change, or an occupied destination,
  refuses with zero native calls. The claim stays consumed.
- R009 covers it on fresh real torn scratches, at two injection points: after the claim and after the last handoff.
- The gap between this check and the call stays inside the trusted local storage boundary; it is not a lock.

## Actual engineering evidence (R002)

The packet is captured from actual native output, at exact heads, by the R002 helper:

| Item | Source | Fact |
|---|---|---|
| `log-hist-probe` | Fixed probe test over the exact `src` tree at f858e54 | FAILED: `CoordinationStop: JOURNAL_PAYLOAD_INVALID` from `NR._check_terminal` (via `_require`) for `ROLE_QUARANTINED` + network quarantine reason |
| `log-release-probe` | Same probe over the exact release tree | PASSED |
| `log-release-unpinned` | Native `test_b4_resume_quarantine_and_progress` at the release, no pin | SKIPPED (the fix's regression node needs the pin) |
| `diff-fix` | WP30 `diff_scope_summary` f858e54..release | Exactly the failing head to the passing release; lists `nine_role_coordination.py` and its tests |
| `blast-native` | WP34 `code_blast_radius` | Consumers and tests of the native module |
| `status-release` | WP36 `status_snapshot` | Reports latest merged `WP170` with its stale warning set, not a verified native WP id |
| `source-hist`, `source-release` | `git show` of the native file at both heads | Function spans and closed codes (parsed, never executed); different raw sha256 |
| `source-test-hist`, `source-test-release` | `git show` of the B4 operator test file at both heads | The regression function newly spells `ROLE_QUARANTINED`, a closed code of the localized function |

The packet names no function, consumer or change. A9 localizes `_check_terminal` itself: the deepest non-test frame
whose exact-blob span spells the observed stop code, not the `_require` helper below it. It classifies the defect
`RESOLVED_AT_RELEASE`. The top candidate is `UNPINNED_REGRESSION_GUARD`, with smallest change "add an unpinned
deterministic regression test" in the native B4 pure test file, PENDING_SIDE27_REVIEW; nothing was changed for it.
WP36 names `WP170` and always sets its stale warning. That is orientation, so the integration lane requests comparable
repo truth instead of claiming a defect. The finding count is whatever the triage yields, never predetermined.

## Recovery (R009)

Real child processes are hard-terminated (`os._exit`) at the native persistence seam. While the lock is present,
inspect gives `WRITER_MAY_BE_ACTIVE`, and both recover and native resume refuse. After the operator removes the
lock:

- **B4, killed after the first durable event:** `UNLOCKED_INCOMPLETE`, then native resume. The case is honestly
  `QUARANTINED`, never retried, and the journal bytes are preserved.
- **B4, killed mid-write:** `TORN_UNCERTAIN`. Native resume refuses. Without authority the result is
  `NEXT_PLAN_AUTHORITY_MISSING`. Every missing, foreign, substituted or rehashed binding refuses with zero native
  calls and no new record. With the exact fixture authorization, one distinct native B4 campaign runs once, behind a
  durable claim, and cold-verifies with 0 shared ids. Replay, another destination, a concurrent call and a call after
  a real hard kill at the native seam all meet the claim. The torn bytes are unchanged.
- **A9, killed after its durable intent:** `UNLOCKED_INTERRUPTED`, then native resume, then `QUARANTINED`. The
  intent bytes are preserved and no receipt is written.
- **B5-A sealed:** read-only `SEALED_VERIFIED`. **B5-A tampered:** `SEALED_TAMPERED`, distinct next cycle B4-only.

## Requirement-to-evidence traceability

| Req | Node |
|---|---|
| R001 | tests/tools/alpha/test_run_bot_improvement.py::test_exact_a9_handoff_and_a8_return |
| R002 | tests/tools/alpha/test_run_bot_improvement.py::test_actual_engineering_evidence_localization |
| R003 | tests/data_layer/analytical_research/test_bot_improvement.py::test_proactive_triage_and_deduplication |
| R004 | tests/tools/alpha/test_run_bot_improvement.py::test_native_proposal_intake_and_pending_review |
| R005 | tests/data_layer/analytical_research/test_bot_improvement.py::test_bounded_comparison_and_accounting |
| R006 | tests/tools/alpha/test_run_bot_improvement.py::test_seal_security_and_exact_byte_consumption |
| R007 | tests/test_operator_cockpit_ops.py::test_verified_operations_projection_and_readonly_route |
| R008 | tests/test_operator_cockpit_ops.py::test_nine_role_denominators_and_readside_truth |
| R009 | tests/tools/alpha/test_run_bot_improvement.py::test_native_interruption_recovery_and_distinct_continuation |
| R010 | tests/tools/alpha/test_run_bot_improvement.py::test_native_replay_and_compatibility |
| R011 | tests/test_operator_cockpit_ops.py::test_ops_ui_evidence_contract |
| R012 | tests/test_operator_cockpit_ops.py::test_projection_tamper_and_authority_refusal |
| R013 | tests/data_layer/analytical_research/test_bot_improvement.py::test_original_capability_and_continuity_labels |
| R014 | tests/data_layer/analytical_research/test_bot_improvement.py::test_no_authority_or_completion_promotion |

Skip behaviour:

- The four pure nodes (R003, R005, R013, R014) never skip. R007, R011 and R012 never skip.
- The operator nodes run their unconditional parts first: real engineering capture and localization, packet, path,
  link, secret and injection negatives, the caught nested socket, and real B4 hard-kill, torn and distinct-cycle
  recovery. They skip only the pinned part when `POLYMARKET_HERMES_PIN_ROOT` is absent (D001).
- R008 skips only its pinned B3 part.

## Capability accounting (36 IDs)

All historical statuses are retained, with 0 status changes:

- R3-21 (pmxt-mcp `b4723089`, `src/server.ts`) and R3-29 (valory trader `b5b0281a`, `request_types.py`) are KEEP as
  concept-only taxonomy, with exact inspected digests; owner disposition PENDING.
- R3-25 (real-time-data-client `418cce9a`, `src/client.ts`) is ADAPT, status vocabulary only. No stream client;
  cockpit SSE is not provider currentness.
- The other 33 are DEFER, unchanged by W10/W11.

W07 source rights and Lane B stay separately owned.

## Skill ledger (55 + additional)

Discovery: user-scope `~/.claude/skills` (53 entries), plugin skills (`apple-design:apple-design`,
`frontend-design:frontend-design`) and the built-in `security-review`, `insecure-defaults-audit`, `skill-creator`,
`code-review` and `simplify`. The full per-skill ledger with phase, action and evidence is in the report-back.
Summary of the F01 dispositions (historical; the F02 ledger
is in the F02 report-back and replaces none of these rows):

- **INVOKED:**
  - `ponytail` (LITE, first);
  - `doc-coauthoring`, `wp-readiness-preflight` (native gate IMPLEMENTATION_READY 18/14/14 at revision 1,
    24/14/14 at revision 2);
  - `wp-minimum-test-plan` (added the missing-field, null, empty, case-variant and future-value negatives);
  - `runtime-authority-boundary-review` (BOUNDARY_INTACT);
  - `ui-data-truth-check` (PASS);
  - `prompt-optimizer` (review-only; five recorded interpretations, frozen bytes unchanged);
  - `ponytail-review` (one finding, fixed: export with a foreign intake id);
  - `wp-one-shot-review` (no blockers);
  - `wp-predraft-inspector` (late confirmation: no native file changed).
- **Report phase, recorded in the report-back:** `verification-before-completion`, `pr-evidence-reconcile` and
  `session-handoff-compact`.
- **INLINE_APPLIED:** the remaining applicable engineering, assurance and design disciplines. Each is named
  individually in the report-back.
- **UNAVAILABLE / BLOCKED:** `codeql`, `semgrep`, `trailmark` (no local engine, D007), `sarif-parsing` (no SARIF),
  `second-opinion` (no cross-provider authority), `property-based-testing` / `mutation-testing` (no installed
  engine; deterministic enumeration instead).
- **NOT_APPLICABLE:** `cpw-migration-parity-review`, `image-to-code`, `redesign-existing-projects`, `skill-creator`.

## Limits and deferrals

See `docs/deferred_items_log.md` S10-CAP-BOT-IMPROVEMENT-01-D001 to D008:

- the pin is absent in hosted CI;
- the Side27 intake decision is pending;
- no improvement is demonstrated, and usage is unknown;
- no death witness or lock-break procedure exists;
- owner dispositions are pending;
- the projection is recorded-not-live;
- local scanners are absent;
- the PR #268 collision.

W12 independent full-system acceptance stays separately gated after Karl's merge.
