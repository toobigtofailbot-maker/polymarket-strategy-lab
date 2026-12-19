# S10-COCKPIT-DEP-REPAIR-01 — D009 cockpit security repair

## Identity and scope

Branch `codex/s10-cockpit-dep-repair-01` from main `bec312789b5a796cba34ee44fa8b1f560629369d`.
Predecessor PR #296 merged at this base. The separate scaling PR #297 encountered D009 at
`1343e2db8ac2d9649714d0b9bcd38186d49cf3a0`. It remains independently gated.

Validated implementation commit: c14eced416db1e688cc05a7d960597f2b422d787

Current live PR head: see GitHub PR metadata and PR body. This status fragment is stable
and non-self-referential. It does not encode the SHA of the commit containing itself.

The owner authorized the dependency repair and one test literal on 2026-12-17. Risk 3,
RUNTIME, deterministic readiness, Tier 3 hosted coverage. The six exact paths are

- `docs/wp_specs/S10-COCKPIT-DEP-REPAIR-01/wp_prompt.txt`
- `docs/wp_specs/S10-COCKPIT-DEP-REPAIR-01/wp_spec.json`
- `docs/status_entries/S10-COCKPIT-DEP-REPAIR-01.md`
- `src/operator_cockpit_frontend/package.json`
- `src/operator_cockpit_frontend/package-lock.json`
- `tests/test_operator_cockpit.py`

## Implementation and validation

[GHSA-p4f5-76q4-ffq7](https://github.com/advisories/GHSA-p4f5-76q4-ffq7) affects Vite 8.3.5.
Pin the first patched 8.3 release, 8.3.7. The test still compares the entire dependency map
and lock root. Rolldown 1.2.19 brings its required platform bindings, OXC types and WASM
dependencies. PostCSS 8.5.32 preserves the earlier source-map-js 1.2.2 pin. Both semver
lines advance by one patch to 6.3.2 and 7.8.6. The 26 changed package entries match registry
tarball URLs, integrity hashes, dependency declarations and license fields. No overrides.

On Node 24.18.0 with npm 11.16.0 in `src/operator_cockpit_frontend`, the original
`npm audit --audit-level=high` exited 1. After the patch, each command below exited 0.

- `npm ci`
- `npm run typecheck`
- `npm run build`
- `npm run build-storybook`
- `npm audit --audit-level=high`
- `npm ls storybook @storybook/react-vite vite`
- `npm ls --all`

The audit found zero high or critical issues. Two moderate findings remain under existing
S10-HERMES-SPECIALIST-PROVIDER-PREP-01-D011. The Storybook docgen plugin requires glob
^13.0.1 and glob requires minimatch ^10.2.2. Patched major versions exceed those ranges.
No force, audit exception or trust change. Keep the development server off.

On the offline Linux validation image at the implementation commit with origin/main present

- `python -m pytest -q -p no:cacheprovider tests/test_operator_cockpit.py` passed 28 tests with one warning.
- `python -m pytest -q -p no:cacheprovider tests/test_codex_workflow_docs.py` passed 242 tests.
- `python -B tools/git/preflight_generated_artifact_guard.py` passed in the host checkout.

Use the posted PR body for stable-head full-suite results, exact scope, scans, hosted jobs,
posted guard and current review disposition. All are mandatory before readiness. No new
validator. Existing guards reject pin drift, invalid peers, source-map-js drift and audit failures.

## Authority and successor

Workflow network covers GitHub synchronization, advisory and registry queries, installation,
audit, publication and CI. No runtime, venue, account or provider traffic. No application,
workflow, Python dependency, configuration, credentials, scheduler, paper, execution, order,
live or capital authority. LIVE DISABLED. USD 0 at risk. No merge authority.
Reverting the unit restores the vulnerable tooling. Only after independent review and Karl's
merge may #297 refresh onto this repair and obtain its own exact-head validation.
