# S10-CAP-LEARNING-ROUTING-01

B5-A (W09): the native A8 learning-return and next-task routing loop over one sealed B4 v1 campaign. An offline
learning-routing diagnostic of exactly 11 paths, decision ADOPT LOOP. Branch `codex/s10-cap-learning-routing-01`
was cut from clean synchronized main `b352df5` (merge of PR #287, head `af0cf92`). PR #268 is open, separately
owned and untouched; nothing is stacked on it.

## Identity

- WP ID: S10-CAP-LEARNING-ROUTING-01
- Title: B5-A — Native A8 learning and next-task routing loop (W09)
- Branch: codex/s10-cap-learning-routing-01
- PR: see GitHub PR metadata and PR body.
- Base commit: b352df50b7c5a1e5dfa8a6c68f011de22963f33d
- Validated implementation commit: recorded in the PR body (this fragment is stable and non-self-referential).
- Current live PR head: see GitHub PR metadata and the PR body. This status fragment does not encode dynamic PR metadata or the SHA of the commit that contains it.
- Merge commit: (fill after merge)
- Evidence mode: recorded in the PR body (selected under docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md from the posted-body verifier result)

## Authority Posture

- Package class: RUNTIME, Risk 3, offline diagnostic (`OFFLINE_A8_LEARNING_ROUTING_DIAGNOSTIC`).
- Implementation authority: YES, Side26's frozen B5-A grant under Karl's standing software-development authorization.
- Report/export authority: YES (one PR and the report-back only). Merge authority: NO. Karl alone merges after Side26 review.
- Hermes runtime / dispatch authority: NO. B5-A never dispatches W01. The existing approved pinned OFFLINE scripted W01 test harness runs only during test fixture setup.
- Scheduler, strategy, paper, execution and live authority: NO. Credential and dependency-change authority: NO.
- Canonical evidence authority: none. Writes go only to a caller-named external scratch.
- Network authority: none for runtime, product, source or provider APIs. Workflow network only: git fetch/push, GitHub PR publication and hosted CI.
- Protected boundary groups (docs/ai/codex/PROTECTED_PATHS.md): all untouched.

## Implementation

Contract: `docs/learning_routing_contract.md`.

- `learning_routing.py` (pure) contains:
  - the closed routing, policy and review envelope;
  - exact A8 `W09_PENDING` handoff selection;
  - forecast re-binding through the native `source_forecast_spine.bind_forecast`;
  - later-learning facts with a clock gate and a native rescore check;
  - `SEPARATE_FIXTURE_NOT_BOUND` methods provenance;
  - native B4 plan simulation (`NR.build_plan` / `NR.decide`), decision ids, accounting and the receipt core.
- `run_learning_routing.py` provides `run` / `resume` / `verify`. In order, it:
  - checks paths, overlaps and strict JSON, then checks the expected review ids;
  - checks the layout with lstat caps under a derived 6 GiB scratch bound, then makes frozen byte-identical copies;
  - runs the unmodified native B4 / FE / FMI verifiers;
  - writes a durable intent, then runs native LEARN-01 once under the strict canonical-byte seam check;
  - runs one native candidate B4 run, with champion and rollback planned only;
  - seals one write-once receipt. Any failure after the intent is one quarantine. Cold verify is read-only.
- No native module changed or imports B5-A. The native code identities equal their merged-base values (R010).

## Side27 follow-up 01 corrections (same PR, same 11 paths)

The independent Side27 source review found three related evidence-integrity gaps. Each was reproduced on the
reviewed head `f85ca23` with real pinned native fixtures before any edit, and is closed with B4 #287's existing
patterns (`_entries` layouts, bounded reads, verified id = consumed receipt id, final witness comparison). These
patterns are adapted inside the B5-A operator only.

| Finding | Old-head reproduction | Correction | Regression node |
|---|---|---|---|
| F1 nested LEARN not joined to the B5-A inputs | Champion-only chain over the missing-record packet, with `learn/` replaced by a second valid native LEARN tree (later label), outer fields rehashed: cold verify `VERIFIED`, case `SCORABLE`, outer outcomes still the missing packet. A substituted post-intent LEARN run sealed `RUN_COMPLETE` | Exact LEARN layout (`learn/inputs/{forecast, outcomes.json}`, no registry). The nested forecast tree and outcomes bytes equal the witnessed outer frozen copy and committed bytes. The native `core.inputs.file_sha256` names exactly those hashes (`LEARNING_INPUT_MISMATCH`). Run id equals verified id | R003 (forged sealed + post-intent substitution), R009 (copied forecast bytes, extra registry) |
| F2 the run could seal a changed frozen scratch | B5's copied B4 top-level receipt reformatted after native verification: `run` sealed `RUN_COMPLETE`, then its own cold verify `TAMPER_DETECTED` | Each receipt read after a native verifier is bound to the snapshot taken before the call and to the returned id (B4, nested lineage, FE, FMI, LEARN, candidate). The frozen inputs are rechecked after verification. Before the seal, the exact layouts are checked again and the whole inventory must equal the consumed witness. Cold verify repeats this against its own witness (`EVIDENCE_CHANGED_AFTER_CAPTURE`, `SCRATCH_CHANGED_BEFORE_SEAL`, `SEALED_INVENTORY_MISMATCH`) | R009 (10 real call-through variants + layout + sealed read boundary) |
| F3 unscored did not imply pre-outcome | The original B1-A builder's matching label, known after the original cutoff: native original selected 1 / scorable 0 / `OUTCOME_AFTER_SCORING_CUTOFF` 1, yet B5-A sealed `ROLLED_BACK_TO_CHAMPION` with the candidate executed | `require_pre_outcome`: frozen target outcome strictly null, exactly one `UNRESOLVED`, decision strictly before the original cutoff (`ORIGINAL_NOT_PRE_OUTCOME`). This refuses before any intent, LEARN or candidate run | R003 (unconditional enumeration + pinned real world) |

No historical FE/LEARN semantics, native producer, fixture helper outside the two B5-A test files, workflow or
dependency changed. The original R001-R012 nodes, the strict `False -> 0` seam test and all legacy byte and
identity comparisons are kept. The exact commands and counts are in the PR body.

## Side27 follow-up 02 correction (same PR, same 11 paths)

Side27 accepted F1, F3 and the file-byte and receipt-identity part of F2. One residual F2 layout-commitment gap
remained. The witness was built from the native B3 walk, which returns regular files only, so an unexpected empty
directory had no representation. Reproduced on the reviewed head `66affb0`, with the real pinned chain and real
call-through:

- An empty directory added at the candidate B4 root right after its native `verify` sealed `RUN_COMPLETE`.
- An empty directory added in the prior B4 `journal/` inside the native LEARN run sealed `RUN_COMPLETE`.
- In both cases the run's own cold verify then refused with `RECOMPUTE_REFUSED:SCRATCH_LAYOUT_INVALID`.
- A champion-only run whose copied `next/evidence/case-01` gained an empty directory sealed and cold-verified
  `VERIFIED`, because native `_cases_layout` was never applied.
- A sealed champion tree with that member, and a directory added at the candidate root while cold verify ran,
  both returned `VERIFIED`.

| Correction | Regression (R009) |
|---|---|
| The in-memory witness also commits the exact directory set of every captured tree (frozen B4 and methods copies, LEARN, copied case, candidate) plus the fixed skeleton. The final seal comparison and cold verify's before/after comparison cover files and directories. The sealed inventory keeps file hashes only, so the receipt schema and serialization are unchanged | Candidate root directory after native verify: `EVIDENCE_CHANGED_AFTER_CAPTURE`, quarantined, 1 B4 run. Prior journal directory during LEARN: `SCRATCH_CHANGED_BEFORE_SEAL`, 1 B4 run. Directory during cold verify: `EVIDENCE_CHANGED_AFTER_CAPTURE` + `SCRATCH_CHANGED_DURING_VERIFY`, nothing written |
| The copied next case passes native `B4._cases_layout` before inventory and planning, for champion-only runs too | Champion after copy: `CASE_LAYOUT_INVALID`, 0 B4 runs. Champion before seal: `SCRATCH_CHANGED_BEFORE_SEAL`. Sealed champion with byte-identical files plus one empty case directory: `RECOMPUTE_REFUSED:CASE_LAYOUT_INVALID` |

The native layout checks, caps and lstat safety are reused unchanged. There is no new receipt schema, store, lock
or replay, and no native run is added.

## Local pinned run (exact pin 345cd2b, Windows host)

A fresh test-only pre-outcome world was used: outcome null and scoring cutoff `2026-07-01T00:00:00Z`. It ran
through the real B1-A spine, then a real B2 case, then a real sealed B4 v1 `FULL_SHARED_CASE` campaign (A1-A6
consumed, A7 `B3_NOT_SUPPLIED`, A8 `W09_PENDING`, A9 `W10_PENDING`). After that seal came the later synthetic
packet: label No, resolved 2026-09-16, known 2026-09-17, learning cutoff 2026-10-01.

| Item | Result |
|---|---|
| Original scoring | scorable 0, `UNRESOLVED` 1 (historically unscored, unchanged) |
| Native LEARN-01 | case `SCORABLE`, y 0, scorable 1, paired 0; one proposal `FORECAST_ABSTENTION` + `INSUFFICIENT_SAMPLE`, alpha `ALPHA_LINK_UNVERIFIED` |
| Methods | B1-B receipt cold-verified, `SEPARATE_FIXTURE_NOT_BOUND`, R3-06/20/22 parity 29/29 MATCH |
| Decisions | CHAMPION `SOURCE_REVIEW` PLANNED_ONLY; CANDIDATE `FORECAST_REVIEW` EXECUTED_NATIVE_B4 (A1-A4 consumed, A5-A7 `NOT_REQUESTED`); ROLLBACK `SOURCE_REVIEW` PLANNED_ONLY |
| Outcome | `ROLLED_BACK_TO_CHAMPION`; 3 distinct decision ids; rollback plan id equals champion plan id (same native input) |
| Native candidate runs | exactly 1 |
| Activity | sockets 0, new dispatches 0, provider/model 0, orders 0, capital 0 |

The receipt ids depend on the B5-A code identity and on the fixture's synthetic native receipts. The exact ids of
the validated run are recorded in the PR body and the report-back.

## Requirement-to-evidence traceability

| Req | Node |
|---|---|
| R001 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_exact_b4_handoff |
| R002 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_frozen_forecast_binding |
| R003 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_native_later_scoring |
| R004 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_native_proposal_denominators |
| R005 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_methods_provenance |
| R006 | tests/data_layer/analytical_research/test_learning_routing.py::test_b5a_reviewed_fixture_policy |
| R007 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_actual_next_consumer |
| R008 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_rollback_and_recovery |
| R009 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_strict_safety_and_canonical |
| R010 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_legacy_compatibility |
| R011 | tests/data_layer/analytical_research/test_learning_routing.py::test_b5a_paired_diagnostic_accounting |
| R012 | tests/tools/alpha/test_run_learning_routing.py::test_b5a_scope_and_evidence |

The pure nodes (R006, R011) never skip. The operator nodes run their unconditional negatives first, then skip only
the pinned part when `POLYMARKET_HERMES_PIN_ROOT` is absent (D001).

## Capability accounting (36 IDs)

All historical statuses are retained; 0 status changes. R3-06, R3-20 and R3-22 carry W09 diagnostic-integration
scope annotations only, with no upstream promotion. R3-21 and R3-29 stay owner-pending concepts. The other 33 are
unchanged.

## Skill ledger (55 + additional)

Discovery: the user-scope skill directory `~/.claude/skills` (53 entries), the plugin catalog (`apple-design:apple-design`,
`frontend-design:frontend-design`) and the Claude Code built-ins (`security-review`). Ponytail LITE was the first
skill actually invoked. The dispositions are INVOKED (the Skill tool), INLINE_APPLIED (the skill's method applied
by hand, with the action named), NOT_APPLICABLE, UNAVAILABLE and BLOCKED_BY_AUTHORITY.

| Skill | Disposition | Phase | Action and result |
|---|---|---|---|
| `ponytail` | INVOKED | first | LITE: reuse native B4/LEARN/FE/FMI/B1-A functions, one pure module plus one CLI, no framework, exact 11 paths |
| `ponytail-review` | INVOKED | final | Reviewed the implementation: verdict Ship; 2 nice-to-have lean items (tree-walk duplication, test chain builders) deliberately left to keep the validated code identity |
| `ponytail-audit` | INLINE_APPLIED | implementation | Read-side seam audit: no copy of the native scorer, planner or identity; native calls only |
| `ponytail-debt` | INLINE_APPLIED | docs | Real limitations recorded as D001-D006; no `shortcut:` comments added |
| `ponytail-gain` | INLINE_APPLIED | predraft | Smallest reuse chosen: native `bind_forecast`, `build_plan`, `decide`, `score_one`, B4 `_guarded`/`_inventory` |
| `ponytail-help` | INLINE_APPLIED | startup | Level rules read; LITE kept for the whole WP |
| `wp-predraft-inspector` | INLINE_APPLIED | predraft | Seam probe on the actual checkout: native positive path feasible without native edits |
| `wp-minimum-test-plan` | INLINE_APPLIED | tests | 12 nodes mapped to R001-R012, plus unconditional negatives before each pin gate |
| `wp-one-shot-review` | INLINE_APPLIED | freeze | Single pass over forecast binding, policy, strict verify and restart seams; no frozen-intent edits |
| `wp-readiness-preflight` | INLINE_APPLIED | freeze/final | Native readiness gate run plain and in diff mode; results in the PR body |
| `prompt-optimizer` | INLINE_APPLIED | startup | Ambiguities resolved in the execution notes only; frozen prompt/spec bytes unchanged |
| `session-handoff-compact` | INLINE_APPLIED | report | Compact handoff with exact ids and open blockers in the report-back |
| `pr-evidence-reconcile` | INLINE_APPLIED | final | Posted body refetched and checked by the evidence guard and the posted-evidence verifier |
| `verification-before-completion` | INLINE_APPLIED | final | Every claim traced to a command receipt (pytest, gates, CI) before Ready |
| `doc-coauthoring` | INLINE_APPLIED | docs | Contract, status, truth-index and deferred entries written consistently with the code |
| `code-simplifier` | INLINE_APPLIED | implementation | Minimal adapter; imports hoisted, no wrappers beyond the native calls |
| `modern-python` | INLINE_APPLIED | implementation | Native conventions, ruff clean, no new dependency or tool |
| `post-patch-validation` | INLINE_APPLIED | after patch | Focused 12 nodes plus adjacent native B4/B1-A/B2/B1-B/FE/LEARN tests and the Linux full suite |
| `systematic-debugging` | INLINE_APPLIED | tests | Each failure root-caused before a change (case-slot precheck order, native binder codes, hardlink nlink side effect, verify id recompute, network wrap point) |
| `property-based-testing` | INLINE_APPLIED | tests | Hypothesis not installed (no dependency added); deterministic enumeration over every binding key, case state and blocking reason |
| `mutation-testing` | INLINE_APPLIED | tests | 4 manual mutants (self-approval, eligibility, repeated next key, sample accounting) all killed; source restored byte-identical |
| `find-bugs` | INLINE_APPLIED | review | Outcome, route, approval, restart, lock and input cases reviewed; covered by negatives |
| `fp-check` | INLINE_APPLIED | review | Review findings checked against code; none was a correctness defect |
| `sharp-edges` | INLINE_APPLIED | review | CLI never echoes input; bool-as-int, case and enum aliases refused; usage error closed |
| `variant-analysis` | INLINE_APPLIED | review | The B4 nested-guard variant was checked at the LEARN run and the candidate B4 run (both quarantine) |
| `differential-review` | INLINE_APPLIED | final | Diff against b352df5: 11 new or edited paths, native files byte-identical (R010) |
| `canonical-evidence-audit` | INLINE_APPLIED | verify | Every id is a canonical digest; verify is a read-only exact-byte recompute |
| `spec-to-code-compliance` | INLINE_APPLIED | final | R001-R012 mapped to nodes and code (table above) |
| `hermes-alpha-reuse-check` | INLINE_APPLIED | predraft | Reused W01/B1-A/B2/B4, FE/LEARN/FMI; no fresh host dispatch |
| `cpw-migration-parity-review` | NOT_APPLICABLE | predraft | Crypto Perp Wedge only; no CPW migration here |
| `financial-invariant-check` | INLINE_APPLIED | review | Zero capital and orders; no new financial calculation; unknown cost stays unknown |
| `dimensional-analysis` | INLINE_APPLIED | review | Only native Brier/log-loss units recomputed with the native scorer; no unit mixing |
| `runtime-authority-boundary-review` | INLINE_APPLIED | review | Zero network/host/scheduler/provider/paper/trade; protected paths untouched |
| `codeql` | UNAVAILABLE | assurance | No local CodeQL engine; manual taint review of the input boundary instead (D006) |
| `gha-security-review` | INLINE_APPLIED | assurance | Existing workflows read only; no workflow edits |
| `insecure-defaults` | INLINE_APPLIED | assurance | Default-closed: no approval means NO_CHANGE, no retry, no lock steal, refuse on unknown fields |
| `sarif-parsing` | NOT_APPLICABLE | assurance | No scanner produced SARIF; none synthesized |
| `second-opinion` | BLOCKED_BY_AUTHORITY | assurance | Cross-provider review not authorized; local self-review only |
| `secret-serialization` | INLINE_APPLIED | assurance | No raw inputs, paths or tracebacks in results; secret scan on inputs; gitleaks on the range |
| `security-review` | INLINE_APPLIED | assurance | Trust boundaries reviewed: caller paths, routing, reviews, scratch, lock and quarantine |
| `semgrep` | UNAVAILABLE | assurance | No local semgrep (`.venv-security/` absent); manual equivalent (D006) |
| `supply-chain-risk-auditor` | INLINE_APPLIED | assurance | No dependency, install or fetch; pin provenance is the existing 345cd2b checkout |
| `trailmark` | UNAVAILABLE | assurance | No local trailmark; call chain traced by hand |
| `apple-design` | NOT_APPLICABLE | n/a | No frontend, layout or UI in this offline Python WP |
| `awesome-design` | NOT_APPLICABLE | n/a | No frontend |
| `design-taste-frontend` | NOT_APPLICABLE | n/a | No frontend |
| `frontend-design` | NOT_APPLICABLE | n/a | No frontend |
| `high-end-visual-design` | NOT_APPLICABLE | n/a | No frontend |
| `image-to-code` | NOT_APPLICABLE | n/a | No frontend |
| `impeccable` | NOT_APPLICABLE | n/a | No frontend |
| `playwright-cli` | NOT_APPLICABLE | n/a | No browser surface |
| `redesign-existing-projects` | NOT_APPLICABLE | n/a | No frontend |
| `ui-data-truth-check` | NOT_APPLICABLE | n/a | No dashboard or cockpit change |
| `vercel-react-best-practices` | NOT_APPLICABLE | n/a | No React |
| `web-design-guidelines` | NOT_APPLICABLE | n/a | No web UI |

Additional accounting:

- `imagegen`, `openai-docs`, `review-agent` and `skill-installer` were not present in this catalog (UNAVAILABLE).
- `skill-creator` is present but NOT_APPLICABLE: no skill was created or installed.
- `sentry-security-review` is present; its method is folded into `security-review` (INLINE_APPLIED).
- The local adapter `insecure-defaults-audit` is the installed form of `insecure-defaults`.

## Limits and deferrals

See `docs/deferred_items_log.md` S10-CAP-LEARNING-ROUTING-01-D001 to D006:

- D001: the hosted pin is absent.
- D002: n=1 synthetic learning quality is unverified.
- D003: W10 (A9) stays pending.
- D004: the methods fixture is not bound to the B4 forecast, and R3-06 upstream is not executed.
- D005: hard-kill recovery is inherited.
- D006: local scanner and tooling absences.

No merge is requested or performed by the agent.
