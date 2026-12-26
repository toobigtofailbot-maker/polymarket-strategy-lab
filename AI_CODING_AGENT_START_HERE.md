# AI Coding Agent Start Here

The shared start of every AI coding agent (Codex, Claude Code and any later one). It adds the order of work to `AGENTS.md`; it does not repeat its rules.

## Startup Order

1. `AGENTS.md`.
2. This file.
3. Your adapter: `CODEX_START_HERE.md` or `CLAUDE_START_HERE.md`. Another agent follows the shared rules and reports the missing adapter.
4. For a WP or follow-up: Phase 1 of `docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md`. It is the one home of the startup read and limits it.
5. The three startup skills, in order, before any other skill or edit: `docs/ai/codex/README.md`.
6. Task files, found through `docs/context_map.md`.

`docs/project_status.md`, `docs/repo_truth_index.md` and `docs/deferred_items_log.md` are logs of more than 400 KB each. Search them for the active WP, its predecessor and the touched area; never load one whole. The commands are in `docs/context_map.md`.

## Precedence

1. Current merged repo truth.
2. The active work package: scope, forbidden scope, acceptance and failure criteria. It may narrow `AGENTS.md` and never relaxes it.
3. Live GitHub PR state.
4. `AGENTS.md`.
5. `docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md`, then the other workflow docs under `docs/ai/codex/`.
6. This file, then the adapters. They only add what one tool needs.
7. Chat memory and handoffs, as a supplement.

## Evidence Mode

Before `Ready for review: YES`, select exactly one mode and complete its fields; do not infer it:

- `PUBLIC_VERIFIER_PASS`: the public unauthenticated verifier returned exit 0. This is the expected mode, the repository is public.
- `PRIVATE_REPO_MANUAL_VERIFIED`: the verifier was unavailable, and the live GitHub state was checked by hand with every required field.
- `BLOCKED_NOT_READY`: neither holds. The PR is not ready.

## Stop Rules

Stop and report before branch creation or implementation if:

- local `main` is stale, diverged or dirty, or the merge evidence of a required previous WP is missing;
- a generated-artifact violation is present;
- a mandatory startup skill is missing, changed or failed (`BLOCKED_MANDATORY_SKILL`);
- a required validation cannot run, or no evidence mode can be satisfied;
- a safe implementation needs forbidden scope, a protected runtime boundary, or a credential or secret that the WP does not approve;
- the WP would change more than 35 files, or more than 50 as an `XL` package that the owner explicitly authorized, or a workflow-only WP would change anything
  under `src/data_layer/` or a path of `docs/ai/codex/PROTECTED_PATHS.md`;
- the step would violate a governance rule (WP60A or later).
