# S10-ALPHA-STRAT-01

RUNTIME/Risk3/M, exact7, branch `codex/s10-alpha-strat-01` from main/PR267 merge `a0d54384ad7ef293336a5cf646bc80be0cccf1e1` (PR #267 head `b512604f2a85c6ee3e983ff88355ef0ec7368412` is an ancestor). Karl authorized this bounded RUNTIME WP in the Side24 one-shot package with zero product data acquisition and merge reserved. The external candidate pair received one bounded drafting correction (authority posture, hard merge gate and frozen implementation decisions; spec unchanged). Native readiness then returned exit0/IMPLEMENTATION_READY, RUNTIME, certificate_required=false, scope 7. Frozen prompt SHA256 `625c548d957c2a7695362b49313ce873a6c16893291be5a9c92982a581790bb1`, spec SHA256 `c4c9719bca4b11eae689dff56bf907b03d40df22144cf2f4dfaad622fc4b4ab0`. The branch was created, without commits, just before that gate passed.

`tools/alpha/run_near_term_market_screener.py` gains one opt-in mode, `run --horizon-days N` (N 1..30), over four observed Gamma tag-query lanes (Weather 84, Economy 100328, Science 74, Sports 1). Pages use one exact endDate-ordered query, fair lane rotation within the shared 20-page cap, per-lane stop states and per-page order verification. Cross-lane dedup and conflict records lane membership. All stratified records use `near-term-market-screen@3.0.0`, and cold `verify` replays the rotation from raw bytes. Without `--horizon-days`, legacy v2 and `all_horizons` behavior, records and verifier are unchanged. Selection, books, `economics()` and the fee-policy expiry are unchanged. Output is RESEARCH_ONLY with UNPROVEN completeness. Contract: `docs/near_term_market_screener_contract.md`. `src/`, configs, dependencies and workflows are unchanged; `src/live_pilot/autonomous_cycle.py` never selects the new mode.

## Validation state

IMPLEMENTED_LOCAL / LOCAL_VALIDATION_COMPLETE. Local Windows collection is blocked by Application Control on the inherited Nautilus DLL (D004), so validation uses local image `s10-canary-siwc-validation:20261024` with `--network none --read-only`. Focused screener file: 93 passed, including the eight R001-R008 spec nodes. Adjacent importer modules (autonomous cycle/authority, structural, provenance, calibration, edge capture, signal bridge): 151 passed. Three hand mutants (rotation tie-break, order check, lane membership) were each killed by a strat node. Validated code commit: `62f9113d9e722b04e951eee82d6a168a1681e2b6`; later commits change only this fragment.

Full suite: `python -B -m pytest -q -p no:cacheprovider --basetemp /tmp/full -ra`, run offline on a disposable bundle clone of that commit.
- Attempt 1 ran 0 tests: 6 collection errors, exit 2. The clone was checked out with CRLF line endings, because the host's system gitconfig has autocrlf=true, so the hash-pinned `docs/hermes_runtime_security_profile.json` failed its own pin (PROFILE_INVALID).
- After an LF re-checkout (0 CRLF files, profile hash matched): `10 failed, 14614 passed, 15 skipped, 125 warnings in 1035.22s`, exit 1. All 10 failures were historical changed-path scope guards that run `git diff origin/main`, a ref missing from the bundle clone.
- With `origin/main` set to `a0d54384` in the clone, the same 10 nodes passed (exit 0).

Native readiness `--check-diff --base a0d54384ad7ef293336a5cf646bc80be0cccf1e1 --head HEAD`: exit0, IMPLEMENTATION_READY, scope 7, diff_scope checked. Gitleaks 8.27.2 found no leaks in the WP commit range.

Review: ponytail-review found one dead per-lane truncation branch, removed in `1c1e995`. An independent fresh-context implementation reviewer then returned PASS_WITH_NOTES with LOW notes only: this fragment's results were still pending; lane `new_unique` includes rows without a valid id while coverage `unique_ids` does not (now documented in the contract); FILTER_MISMATCH rows from a tagged page keep the lane PAGE_BOUND_REACHED but the assessment EVIDENCE_INCOMPLETE (documented). Live head, exact-head hosted checks, evidence mode and the Ready decision belong in the PR body.

## Main merge, 2026-12-18

The results above are for the pre-merge head. Merge commit `e1c1f274dcbdbe926f49328b39512da7b97264fa` brings in main `45134865d0dcdc6027e8e82a427c71959efead3a`, without a rebase. The only conflicts were in the screener and its tests, against the Protocol V2 research profile (S10-CAP-V2-RESEARCH-01, commit `50e420f`). Both modes are kept. `mode()` is now the one closed config dispatcher for legacy, all-horizons, V2 research and stratified captures. Combining `--horizon-days` with `--research-v2` is refused before any write, and that refusal is tested. The frozen pair is byte-identical, and the diff against main is still the same seven paths.

Same offline image, on the merged code:
- Screener module: 130 passed, including the eight strat nodes and main's V2 tests.
- The 13 modules that import the screener or its consumers, run from the linked worktree: 465 passed, 18 skipped, 2 failed. Both failures were `git rev-parse HEAD` (exit 128), because a linked worktree's git directory is not reachable inside the container.
- The two affected modules rerun in a real LF clone of the merge commit: 29 passed, 17 skipped; and 19 passed, 2 skipped. Skips are for the absent approved-profile pin, work root and pinned Hermes checkout.
- Readiness `--check-diff` against the new main: exit 0, IMPLEMENTATION_READY, scope 7. Gitleaks over the branch range: no leaks.

The local full suite was not repeated on the merge; exact-head hosted CI is the full-suite gate and is reported in the PR body.

## Second main merge, 2026-12-19

Main `de29d0c3af91c2514f025a10f262aa7884ddad29` (PR #300, the prioritized V2 paired-book profile) was merged without a rebase; only the screener conflicted. All profiles are kept, `mode()` also dispatches the priority config, and `--horizon-days`, `--research-v2` and `--research-v2-priority` are mutually exclusive. Two of main's priority tests were adapted to this branch's interface without weakening them: the `catalog` wrapper carries its fourth return value, and the exact CLI dispatch assertion also pins `horizon_days: None`.

Run offline in a real LF clone:
- The first screener run had 135 passed and 1 failed, on that CLI dispatch assertion. After the update, on `430acc4c287d0083778bd98906ebee14633990da`: 136 passed.
- The 13 importing modules on the merge commit `34c753c717ed360a6791f2c567e530c8bd3a3b34`: 466 passed, 19 skipped. The only later code change is that screener test assertion.
- Readiness `--check-diff` against this main: exit 0, scope 7. Gitleaks: no leaks.

The pre-merge head `d914f2b07cda053a97265a5e6ce7cb4274f1e82b` had 11 of 11 hosted jobs green; the new head needs its own hosted run, reported in the PR body.

## Third main merge, 2026-12-19

Main `6c79195058075352bc9588abf04fafa545bd1ba5` (PR 301, the V2 stale-partition pipeline profile and its offline tool) was merged without a rebase; the screener and one test assertion conflicted. All profiles are kept, `mode()` also dispatches the pipeline config, and `--horizon-days` is mutually exclusive with `--research-v2`, `--research-v2-priority` and `--research-v2-pipeline`.

The new `tools/alpha/run_v2_research_pipeline.py` unpacks three values from `catalog`, so `catalog` returns three again: stratified lane rows travel inside coverage until `analyze` moves them to the manifest `lanes` field. The CLI passes `horizon_days` only when it is given. Both earlier adaptations of main's tests are therefore reverted, and this PR's test diff against main is additions only.

Offline in a real LF clone:
- First screener run, on merge commit `fbb9517932197c5935af42a37ba0cf93e4b2c416`: 138 passed, 1 failed, on an exact CLI dispatch assertion. After the CLI fix, on `168d5d5cce491ff2477467665d853fd9a5fce4d5`: 139 passed.
- The 14 importing modules on `168d5d5cce491ff2477467665d853fd9a5fce4d5`, including the new pipeline module: 470 passed, 19 skipped.
- Readiness `--check-diff` against this main: exit 0, scope 7. Gitleaks: no leaks.

The previous head `67883e1d55f20e332e8237ca76748f0948995822` had 11 of 11 hosted jobs green (run 50525884330); the new head needs its own hosted run, reported in the PR body.

## Negative matrix and deferred issues

Required: YES. Covered: forged or unverified tag ids; wrong host, scheme or path; duplicate, extra, missing or reordered query keys; non-whole-day, over-30-day or shifted time bounds; bad order, ascending, limit or offset values; invalid horizon types and ranges; horizon combined with `all_horizons`; reversed, missing and cross-page decreasing endDate; repeated, empty, short, 4XX, 5XX and invalid pages per lane; cap and monotonic budget truncation; identical versus conflicting cross-lane ids; tampered lane, conflict, membership, dedup counts, schema, horizon, lane order, raw bytes, request lane and offset; v2/v3 mixes; tagged receipts under the legacy verifier; neg-risk, no-ask, stale and post-expiry fee; and dispatch through the real transport. Deferred D001-D004 in `docs/deferred_items_log.md`: unverified lanes, the owner gate for real acquisition, neg-risk/book-age mechanics and the Windows validation host.

PR: see GitHub PR metadata and PR body. This fragment does not claim the result of hosted CI or Ready. No product/provider/model/account/credential operation, scheduler, daemon or live activation took place. Real product GETs: 0. Capital/orders USD0/0; LIVE DISABLED.
