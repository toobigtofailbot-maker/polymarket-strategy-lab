"""Docs tests for WP60A multi-agent startup layer — AI_CODING_AGENT_START_HERE.md and adapter alignment."""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]

AI_START = ROOT / "AI_CODING_AGENT_START_HERE.md"
AGENTS = ROOT / "AGENTS.md"
CODEX_START = ROOT / "CODEX_START_HERE.md"
CLAUDE_START = ROOT / "CLAUDE_START_HERE.md"
CODEX_README = ROOT / "docs" / "ai" / "codex" / "README.md"
WORK_PKG_TEMPLATE = ROOT / "docs" / "work_package_template.md"
PR_TEMPLATE = ROOT / ".github" / "pull_request_template.md"
REPO_TRUTH_INDEX = ROOT / "docs" / "repo_truth_index.md"


def _read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


# --- AI_CODING_AGENT_START_HERE.md existence and content ---

def test_ai_coding_agent_start_here_exists():
    assert AI_START.is_file(), f"Missing: {AI_START}"


def test_ai_start_references_agents_md():
    assert "AGENTS.md" in _read(AI_START)


def test_ai_start_references_codex_start_here():
    assert "CODEX_START_HERE.md" in _read(AI_START)


def test_ai_start_references_claude_start_here():
    assert "CLAUDE_START_HERE.md" in _read(AI_START)


def test_ai_start_references_project_status():
    assert "docs/project_status.md" in _read(AI_START)


def test_ai_start_references_repo_truth_index():
    assert "docs/repo_truth_index.md" in _read(AI_START)


def test_ai_start_references_deferred_items_log():
    assert "docs/deferred_items_log.md" in _read(AI_START)


def test_ai_start_references_wp_execution_state_machine():
    assert "docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md" in _read(AI_START)


def test_ai_start_defines_shared_startup_for_all_agents():
    content = _read(AI_START).lower()
    assert "all ai coding agents" in content or "every ai coding agent" in content


def test_ai_start_preserves_tool_specific_adapters():
    content = _read(AI_START)
    assert "CODEX_START_HERE.md" in content
    assert "CLAUDE_START_HERE.md" in content


# --- AGENTS.md title and shared wording ---

def test_agents_md_title_is_not_codex_rulebook():
    text = _read(AGENTS)
    assert "# Codex Rulebook" not in text


def test_agents_md_uses_ai_coding_agent_shared_wording():
    text = _read(AGENTS)
    assert "AI coding agent" in text or "AI Coding Agent" in text


def test_agents_md_external_code_rule_uses_agent_neutral_wording():
    text = _read(AGENTS)
    assert "the AI coding agent must check" in text, (
        "AGENTS.md External Code section must use 'the AI coding agent must check', not 'Codex must check'"
    )


def test_agents_md_no_shared_rule_codex_must_check():
    text = _read(AGENTS)
    assert "Codex must check" not in text, (
        "AGENTS.md must not contain 'Codex must check' — use 'the AI coding agent must check' for shared rules"
    )


# --- CODEX_START_HERE.md is Codex-specific adapter ---

def test_codex_start_identifies_as_codex_specific_adapter():
    content = _read(CODEX_START).lower()
    assert "codex" in content
    assert "adapter" in content or "codex-specific" in content


def test_codex_start_references_ai_coding_agent_start_here():
    assert "AI_CODING_AGENT_START_HERE.md" in _read(CODEX_START)


# --- CLAUDE_START_HERE.md is Claude-specific adapter ---

def test_claude_start_identifies_as_claude_specific_adapter():
    content = _read(CLAUDE_START).lower()
    assert "claude" in content
    assert "adapter" in content or "claude-specific" in content or "claude code" in content


def test_claude_start_references_ai_coding_agent_start_here():
    assert "AI_CODING_AGENT_START_HERE.md" in _read(CLAUDE_START)


# --- docs/ai/codex/README.md historical path clarity ---

def test_codex_readme_explains_historical_shared_path():
    content = _read(CODEX_README).lower()
    assert "historical" in content or "shared" in content
    assert "docs/ai/codex/" in _read(CODEX_README)


# --- .github/pull_request_template.md AI coding agent field ---

def test_pr_template_includes_ai_coding_agent_used():
    assert "AI coding agent used" in _read(PR_TEMPLATE)


# --- docs/work_package_template.md execution agent field ---

def test_work_package_template_includes_execution_agent():
    assert "Execution agent" in _read(WORK_PKG_TEMPLATE)


# --- docs/repo_truth_index.md includes shared startup file ---

def test_repo_truth_index_includes_ai_coding_agent_start_here():
    assert "AI_CODING_AGENT_START_HERE.md" in _read(REPO_TRUTH_INDEX)


# --- S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01: one routing map, one list of startup steps, a bounded startup read ---

CONTEXT_MAP = ROOT / "docs" / "context_map.md"
STATE_MACHINE = ROOT / "docs" / "ai" / "codex" / "WP_EXECUTION_STATE_MACHINE.md"
LARGE_LOGS = ("docs/project_status.md", "docs/repo_truth_index.md", "docs/deferred_items_log.md")


def test_context_map_is_a_complete_routing_table():
    """Every link opens, every area names code, contract and tests, and the logs that are too large to load are named with their search."""
    import re
    text = _read(CONTEXT_MAP)
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text)
    missing = [link for link in links if not (CONTEXT_MAP.parent / link).resolve().exists()]
    assert len(links) > 40 and not missing, missing
    areas = text.split("## Areas an editor most often needs")[1].split("\n## ")[0]
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in areas.splitlines() if line.startswith("|")][2:]
    assert len(rows) >= 5 and all(len(r) == 4 and all("](" in cell for cell in r[1:]) for r in rows)
    whole = text.split("## Never load whole")[1].split("\n## ")[0]
    for name in LARGE_LOGS:
        assert name.removeprefix("docs/") in whole and (ROOT / name).stat().st_size > 100_000
    assert whole.count("grep -n") >= 3 and "git log --merges" in whole
    assert "holds no rules and no package status" in text and len(text.encode()) < 8_000  # a map, not a second home for facts


def test_startup_context_budget():
    """What a session must load before it opens task files, in bytes (about four per token). It was 1.44 MB with the three logs."""
    for adapter in (CLAUDE_START, CODEX_START):
        orient = (AGENTS, AI_START, adapter, CONTEXT_MAP)
        assert sum(p.stat().st_size for p in orient) < 24_000
        assert sum(p.stat().st_size for p in (*orient, CODEX_README, STATE_MACHINE)) < 68_000
    assert AGENTS.stat().st_size < 8_596 and AI_START.stat().st_size < 3_500 and max(CODEX_START.stat().st_size, CLAUDE_START.stat().st_size) < 3_500  # a router and two notes


def test_startup_steps_have_one_home():
    """Phase 1 of the state machine, which wins over other workflow docs, holds the steps; the shorter read drops no required fact."""
    phase = _read(STATE_MACHINE).split("## Phase 1")[1].split("\n## Phase 2")[0]
    assert "one home of the startup read" in phase and "`docs/context_map.md`" in phase and "Every open item of `docs/deferred_items_log.md`" in phase
    assert "direct predecessor in `docs/project_status.md` and `docs/repo_truth_index.md`" in phase and "check `git log --merges`" in phase
    for name in LARGE_LOGS:
        assert f"\n- `{name}`\n" not in phase, name
    for name in ("AGENTS.md", "AI_CODING_AGENT_START_HERE.md", "CLAUDE_START_HERE.md", "CODEX_START_HERE.md", "docs/ai/codex/README.md"):
        assert f"`{name}`" in phase, name
    assert "the state machine wins" in _read(AGENTS)


# --- S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 F01: one shared policy, adapters for tool differences only ---

ENTRY = (AGENTS, AI_START, CODEX_START, CLAUDE_START)


def _flat(path: pathlib.Path) -> str:
    return " ".join(_read(path).split())


def test_working_policy_is_in_the_file_that_both_tools_load():
    text = _flat(AGENTS)
    loop = text.split("## How We Work: ADOPT LOOP")[1].split(" ## ")[0]
    assert all(f"`{word}`" in loop for word in ("KEEP", "ADOPT", "ADAPT", "DEFER", "REJECT"))
    assert loop.index("Ponytail LITE") < loop.index("Spec Kit") < loop.index("Find Skills") and "`BLOCKED_MANDATORY_SKILL`; no manual replacement counts" in loop
    for rule in ("Jake Van Clief", "each fact has one home", "without asking", "one branch, one PR, one consolidated validation, one independent final review and one return ZIP", "Only the owner merges"):
        assert rule in loop, rule


def test_every_path_in_an_entry_file_exists():
    import re
    for path in (*ENTRY, STATE_MACHINE, CODEX_README):
        named = {n for n in re.findall(r"`((?:docs|tools|tests|src|\.agents)/[A-Za-z0-9_./-]+)`", _read(path))}
        ignored = {n for n in named if n.startswith(("tools/.bin/", "tools/security/.cache/"))}  # local folders that must not exist in git
        assert named - ignored and not [n for n in named - ignored if not (ROOT / n).exists()], path.name


def test_shared_rules_have_one_home():
    """The order of authority is listed once, adapters repeat no shared list, and no entry file asks for a whole log or calls the repository private."""
    assert [p.name for p in (*ENTRY, CODEX_README) if "1. Current merged repo truth" in _read(p)] == [AI_START.name]
    for path in ENTRY:
        lines = [line.strip() for line in _read(path).splitlines()]
        assert not [line for line in lines for log in LARGE_LOGS if line.lstrip("-0123456789. ").startswith(f"Read `{log}`")], path.name
        assert "this private repo" not in _read(path).lower()
    shared = {line for line in _read(AGENTS).splitlines() if len(line) > 80} | {line for line in _read(AI_START).splitlines() if len(line) > 80}
    for path in (CODEX_START, CLAUDE_START):
        assert not shared & set(_read(path).splitlines()), path.name
    assert "never load one whole" in _flat(AI_START) and all("searched, not loaded whole" in _flat(p) for p in (CODEX_START, CLAUDE_START))


def test_no_file_silently_replaces_the_rulebook():
    """Codex would take AGENTS.override.md, Claude Code would take CLAUDE.md, instead of AGENTS.md. A nested rule file needs its own review."""
    import subprocess
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split("\n")
    names = {"agents.md", "agents.override.md", "claude.md", "claude.local.md", "gemini.md"}
    assert [n for n in tracked if n.rsplit("/", 1)[-1].lower() in names] == ["AGENTS.md"]
    assert [n for n in tracked if n.startswith((".agents/", ".claude/", ".codex/"))] == [".agents/skills/find-skills/SKILL.md"]


def test_every_phase_of_the_list_has_a_heading():
    """An agent that opens one phase finds it, with the authorization step in its place."""
    import re
    text = _read(STATE_MACHINE)
    listed = re.findall(r"^(\d+A?)\. ", text.split("## Canonical Execution Phases")[1].split("```")[1], re.M)
    headed = re.findall(r"^## Phase (\d+A?) ", text, re.M)
    assert listed == headed and listed.index("2A") < listed.index("3")
    assert "Phase 2A says `AUTHORIZED`" in text and "No WP text waives it" in text and "Never a reported mismatch" in text


def test_role_table_states_the_real_texts():
    """The bytes in the contract are those of the code, and no role is told about repository rules or developer skills."""
    import sys
    sys.path.insert(0, str(ROOT))
    from src.research_runtime.hermes_controlled_runtime.delegated_specialists import ROLE_CONTRACTS
    table = _read(ROOT / "docs" / "hermes_delegated_specialists_contract.md").split("### 12.1")[1].split("### 12.2")[0]
    for name in ("p1-v2", "p1-v3", "p2-v2", "p2-v3", "p3-v2", "p3-v3", "p4-v2", "p5-v4"):
        assert " / ".join(str(len(t.encode())) for t in ROLE_CONTRACTS[f"role-output-{name}"][1]) in table, name
    assert len({role for contract in ROLE_CONTRACTS.values() for role in contract[0]}) == 10
    for texts in (contract[1] for contract in ROLE_CONTRACTS.values()):
        assert not [w for t in texts for w in ("AGENTS.md", "SKILL.md", "ponytail", "find-skills", "ADOPT LOOP") if w.lower() in t.lower()]


def test_freeze_order_is_written_for_protected_work():
    phase = " ".join(_read(STATE_MACHINE).split("## Phase 4")[1].split("\n## Phase 5")[0].split())
    for rule in ("complete suite there on a commit", "fresh reader", "Do not change it while its review runs", "before every product commit", "say in the PR body when the prototype existed", "never authorizes the package that carries it"):
        assert rule in phase, rule


# --- S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01: reported repository defects ---

def test_reported_repository_defects_are_closed():
    """The lock is free of the two reported advisories, and no document repeats a statement that is known to be wrong."""
    import json
    front = ROOT / "src" / "operator_cockpit_frontend"
    packages = json.loads(_read(front / "package-lock.json"))["packages"]
    version = lambda name: [tuple(map(int, v["version"].split("."))) for k, v in packages.items() if k.endswith("node_modules/" + name)]  # noqa: E731
    assert version("glob") and all(v > (14, 0, 5) for v in version("glob"))
    assert version("minimatch") and all(v > (11, 0, 7) for v in version("minimatch"))
    assert json.loads(_read(front / "package.json"))["overrides"] == {"glob": "15.0.10"}
    empty = {p.name for p in (ROOT / "src").iterdir() if p.is_dir() and not p.name.startswith("_") and not any(p.rglob("*.py")) and p.name != "operator_cockpit_frontend"}
    stale = _read(CONTEXT_MAP).split("## Out of date")[1]
    named = stale.split("Under `src/`, only ")[1].split(" hold no code")[0]
    assert {name.strip("`/") for name in named.replace(" and ", ", ").split(", ")} == empty
    lanes = _read(ROOT / "docs" / "hermes_delegated_specialists_contract.md").split("### 12.2")[1]
    assert all(name in lanes for name in ("`POLYMARKET_HERMES_PIN_ROOT`", "`POLYMARKET_HERMES_APPROVED_PIN_ROOT`", "3.11.9", "3.12.3"))
    host = " ".join(_read(ROOT / "docs" / "research_platform_runtime_baseline_contract.md").split("### Before the larger host is used")[1].split("\n## ")[0].split())
    assert "every figure of that host is UNKNOWN" in host and "Rollback" in host and "bb02524" in host
