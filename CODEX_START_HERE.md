# Codex Start Here

The Codex adapter. The shared rules are in `AGENTS.md`, the shared start is in `AI_CODING_AGENT_START_HERE.md`; this file adds only what differs for Codex.

## What Codex Loads By Itself

- `AGENTS.md` of each folder from the repository root down to the working folder, up to 32 KiB together. There is one here, at the root. A file named `AGENTS.override.md` would replace it: do not add one.
- Skills from `.agents/skills/` between the working folder and the repository root, and personal skills from the Codex home. Find Skills is tracked there; Codex needs no installation, but `check_skill_registry.py check` is `READY` only after one `install` per main checkout. Ponytail is a personal skill of the user, Spec Kit a program outside the repository; if one is missing, say so and stop. Name a skill with `$name`, or read its `SKILL.md` completely and follow it.
- It does not load this file, the shared start or the state machine. Read them.

## Before A Work Package

1. Follow the startup order of `AI_CODING_AGENT_START_HERE.md` and Phase 1 of `docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md`. `docs/project_status.md`, `docs/repo_truth_index.md` and `docs/deferred_items_log.md` are searched, not loaded whole.
2. Run the three startup skills as `docs/ai/codex/README.md` says. The session file under the Codex home is the proof that `check_skill_registry.py receipt` reads.
3. In this order, one command for each step: sync `main`, Ponytail, Spec Kit `init`, Find Skills, then `check_skill_registry.py receipt`. A Spec Kit plan comes after its spec.
   A stale `main` is synced first or reported; it is no failed startup. If the receipt blocks, `next_step` names the step to run; repair once in the same session, then stop and report.
   With `STARTUP_COMPLETE` the startup is done. A failed read of the skills leaderboard is then optional: name it and go on. It never replaces a step.
4. The sandbox may refuse the network. Then Find Skills, `git fetch` or the posted verifier cannot run: ask for that one approval, and report a refusal as blocked. On Windows the sandbox is another user: git may refuse a folder outside the repository as
   `dubious ownership`, for example the Spec Kit source. That is blocked too; the person allows that one folder, not Codex. PowerShell scripts are refused there: write `npx.cmd`
   instead of `npx`.

Read only files relevant to the active WP; see `docs/ai/codex/TOKEN_EFFICIENCY_OPERATING_MODEL.md`. This never skips a required check.

Repo truth wins over chat memory. Stop and report under the stop rules of the shared start. Select exactly one evidence mode (`PUBLIC_VERIFIER_PASS`, `PRIVATE_REPO_MANUAL_VERIFIED` or `BLOCKED_NOT_READY`).
