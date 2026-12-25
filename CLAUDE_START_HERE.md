# Claude Start Here

The Claude Code adapter. The shared rules are in `AGENTS.md`, the shared start is in `AI_CODING_AGENT_START_HERE.md`; this file adds only what differs for Claude Code.

## What Claude Code Loads By Itself

- `AGENTS.md`, because there is no `CLAUDE.md`. This needs Claude Code 2.1.277 or later or the desktop app. With an older command line, read `AGENTS.md` first. Do not add a `CLAUDE.md`: it would replace `AGENTS.md` and become a second home of the rules.
- Project skills from `.claude/skills/` of the **main checkout**, also in a worktree. That folder is not tracked. In a fresh clone run `python -B tools/validation/check_skill_registry.py install` once, then start a new session.
- It does not load this file, the shared start or the state machine. Read them.

## Before A Work Package

1. Follow the startup order of `AI_CODING_AGENT_START_HERE.md` and Phase 1 of `docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md`. `docs/project_status.md`, `docs/repo_truth_index.md` and `docs/deferred_items_log.md` are searched, not loaded whole.
2. Run the three startup skills with the Skill tool as `docs/ai/codex/README.md` says. "Unknown skill" is a failed step, not a reason to do it by hand.
3. A worktree shares the stash with every other session: never use a bare `git stash`.

Repo truth wins over chat memory and summaries. Live GitHub PR state wins over local drafts.

## Posted Evidence

- A PR body or comment on disk is not posted GitHub evidence. After WP91 a final comment is optional; the PR body is the evidence surface.
- Select exactly one evidence mode before `Ready for review: YES`: `PUBLIC_VERIFIER_PASS`, `PRIVATE_REPO_MANUAL_VERIFIED` or `BLOCKED_NOT_READY`.
- The repository is public, so the posted verifier is expected to return exit 0. Claim its PASS only after running it against the live PR. If it returns exit 3 because GitHub is unavailable or rate-limited, that is not itself a process defect: say so and use `PRIVATE_REPO_MANUAL_VERIFIED` with every manual field. Never call that a verifier PASS.
- In a review, inspect the live PR, not a summary.

## Stop Rules

The stop rules of the shared start apply. Also stop and report if posted verification would need write access to GitHub.
