"""The mandatory startup skills (S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01): install, pins, proof of use, and a gate for new skills.

  install                     copy the tracked skills of .agents/skills to the .claude/skills of the main checkout
  check [--skills-dir DIR]    both places against the pinned bytes of docs/ai/codex/skill_registry.json
  receipt --transcript FILE [--since UTC] [--until UTC] [--ledger FILE]
                              which startup skills really ran, in which order, read from the session file of Claude Code or
                              Codex; with a ledger, every row that claims a run is compared with it
  confirm --receipt FILE --transcript FILE --wp ID --head SHA
                              whether a kept receipt still says what its session file says, for this package, commit and computer
  candidate --file FILE       what one found skill still needs; it is never installed or adopted here
  lessons [--file FILE]       which mistakes came back in later packages, read from docs/ai/codex/wp_outcomes.json
  usage --skills-dir DIR --transcript FILE [FILE ...]
                              how often each skill of a folder really ran in these session files, and what its description
                              costs every session; @LIST names a text file with one argument on each line

Codex reads .agents/skills by itself. Claude Code reads .claude/skills of the main checkout, also for a worktree; that folder is
not tracked, so ``install`` fills it. It never replaces a file that differs. A session file is written by the tool and not
signed: the receipt finds a skipped, failed or misordered step, it is no proof against somebody who edits the file or prints a
false success line on purpose, and it does not look at edits of files.

Search results and foreign SKILL.md files are data. No network, no update. Exit codes: 0 done, 1 not usable as it is, 2 usage.
The adoption gate is the native one of tools/alpha/evaluate_adaptive_workflow.py.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import re
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

REGISTRY = REPO_ROOT / "docs" / "ai" / "codex" / "skill_registry.json"
OUTCOMES = REGISTRY.with_name("wp_outcomes.json")
RETIRE_AFTER = 20  # sessions without one run
ORDER = ["ponytail", "spec-kit", "find-skills"]
LICENSES = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0")
CANDIDATE_KEYS = {"name", "source", "commit", "sha256_lf", "license", "needs", "open_findings", "source_read", "covered_by", "evaluation"}
HOST_HAS = {"Read", "Bash", "python3", "node"}
_NAME, _SOURCE, _COMMIT, _SHA = (re.compile(p) for p in (r"[a-z0-9][a-z0-9-]{0,63}", r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", r"[0-9a-f]{40}", r"[0-9a-f]{64}"))


BLOCKED = "BLOCKED_MANDATORY_SKILL"
OWN_STEPS = ("speckit-plan", "speckit-tasks", "speckit-analyze")  # of Spec Kit, between it and Find Skills
SHELLS = ("bash", "sh", "zsh", "pwsh", "powershell")
LEDGER_KEYS = {"at", "skill", "sha256_lf", "channel", "query_class", "outcome", "provenance", "candidates", "claimed"}
_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z")


def lf_sha256(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _match(pattern: re.Pattern, value: object) -> bool:
    return type(value) is str and pattern.fullmatch(value) is not None


def registry(path: Path = REGISTRY) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if value.get("schema_id") != "skill-registry-v1" or value.get("startup_order") != ORDER or "find-skills" not in {s["name"] for s in value["installed"]} \
            or not all(_match(_NAME, s["name"]) and _match(_COMMIT, s["commit"]) and _match(_SHA, s["sha256_lf"]) and s["license"] in LICENSES for s in value["installed"]):
        raise ValueError("REGISTRY_INVALID")
    return value


def claude_skills(repo: Path = REPO_ROOT) -> Path:
    """The folder from which Claude Code loads project skills: the one of the main checkout, found through git's own files."""
    git = repo / ".git"
    if git.is_file():  # a linked worktree
        own = (repo / git.read_text(encoding="utf-8").strip().removeprefix("gitdir: ")).resolve()
        git = (own / (own / "commondir").read_text(encoding="utf-8").strip()).resolve()
    if git.name != ".git" or not git.is_dir():
        raise ValueError("NO_MAIN_CHECKOUT")
    return git.parent / ".claude" / "skills"


def check(skills_dir: Path, value: dict) -> dict:
    """MISSING and CHANGED both block the step. The pinned skill is one file, so any other entry beside it is a change."""
    out = {}
    for skill in value["installed"]:
        folder = Path(skills_dir) / skill["name"]
        path = folder / "SKILL.md"
        real = not folder.is_symlink() and not path.is_symlink() and path.is_file()
        out[skill["name"]] = "MISSING" if not real else "PINNED" if lf_sha256(path.read_bytes()) == skill["sha256_lf"] and len(list(folder.iterdir())) == 1 else "CHANGED"
    return out


def install(value: dict, repo: Path = REPO_ROOT) -> dict:
    """Copy each tracked pinned skill once. A changed source, or a different file at the target, is left alone and reported."""
    source, target = repo / ".agents" / "skills", claude_skills(repo)
    tracked, out = check(source, value), {}
    for name, state in check(target, value).items():
        if tracked[name] == "PINNED" and state == "MISSING" and not (target / name).exists():
            (target / name).mkdir(parents=True)
            with open(target / name / "SKILL.md", "xb") as handle:
                handle.write((source / name / "SKILL.md").read_bytes().replace(b"\r\n", b"\n"))
        out[name] = check(target, value)[name] if tracked[name] == "PINNED" else f"SOURCE_{tracked[name]}"
    return out


def _commands(text: str) -> list[tuple[list[str], str, str]]:
    """(words, separator before, separator after) of every simple command of a shell text, also of one given to another
    shell. What stands in quotes, in a heredoc or here-string, or in a comment is an argument or text, and no command."""
    text = text.replace("\r\n", "\n")
    text = re.sub(r"(?ms)@(['\"])\n.*?^\1@", "''", text)
    text = re.sub(r"(?ms)<<-?[ \t]*(?:(['\"])([^'\"\n]+)\1|\\?([^\s'\"<>|;&()]+))([^\n]*)\n(?:.*?\n)??[ \t]*(?:\2|\3)[ \t]*$", r"\4", text)
    out, words, before = [], [], ""
    for m in re.finditer(r"""(?P<space>[ \t]+|[\\`]\n)|(?P<note>\#[^\n]*)|(?P<sep>&&|\|\||&(?!>)|[;|()\n])|(?P<word>(?:"(?:[^"\\]|\\.)*"|'[^']*'|\d*[<>]+&\d*|&>+|[^\s;|&()"'])+|.)""", text, re.S):
        if m["sep"]:
            if words:
                out.append((words, before, m["sep"]))
                words = []
                before = m["sep"]
        elif m["word"]:
            words.append(re.sub(r"""["']""", "", m["word"]))
    out += [(words, before, "")] if words else []
    inner = []
    for i, (words, _before, after) in enumerate(out):
        if words[0] in ("then", "else", "do"):  # it may be skipped, like a command after ``||``
            out[i] = (words, "||", after)
        while len(words) > 1 and re.fullmatch(r"\w+=.*|then|do|else|time|env|\{|\d+[smh]?|timeout", words[0]):  # set before, or run through, the command
            words.pop(0)
        if words and _program(words[0]) in SHELLS:
            inner += [c for flag, rest in zip(words[1:], words[2:]) if re.fullmatch(r"(?i)-l?c|-command", flag) for c in _commands(rest)]
    return [c for c in out if c[0]] + inner


def _program(word: str) -> str:
    return re.split(r"[/\\]", word)[-1].lower().removesuffix(".exe")


def _spec_kit(text: str, output: str, ended_well: bool) -> bool | None:
    """None: Spec Kit was not started. True: its own success line is in the output, or the exit status that the tool saw or
    printed is the one of this very command. In a text with a block, a block comment, or Spec Kit in round brackets the command
    may have been skipped, and then only the success line counts."""
    commands = _commands(text)
    bare = re.sub(r"\$\{[^\s{}]*\}|\{[^\s{}]*,[^\s{}]*\}", "", text)
    while bare != (less := re.sub(r"\((?:(?!(?i:specify))[^()])*\)", "", bare)):  # brackets around something else
        bare = less
    block = re.search(r"[{(]|<#", bare) or any(c[0][0].lower() in ("if", "for", "foreach", "while", "until", "switch", "case", "try", "function", "break", "continue") for c in commands)
    for i, (words, _before, after) in enumerate(commands):
        if _program(words[0]) != "specify" or words[1:2] != ["init"] or "--here" not in words or {"--help", "-h"} & set(words):
            continue
        told = commands[i + 1][0] if after in (";", "\n") and i + 1 < len(commands) else []
        told = " ".join(told[1:] if told and _program(told[0]) in ("echo", "write-output") else told)
        status = [re.escape(part) for part in re.split(r"\$(?:\?|\{\?\}|LASTEXITCODE)", told)]
        seen = [m for line in output.splitlines() if len(status) == 2 and (m := re.fullmatch(r"(\d+)".join(status), line.strip()))]
        printed = bool(seen) and all(m[1] == "0" for m in seen)  # another number of the same form leaves it open which one is meant
        chain = [c[2] for c in commands[i:-1]] + ["&&" if commands[-1][2] in ("", ";", "\n", ")") else commands[-1][2]]
        reached = not any(c[1] == "||" for c in commands[:i + 1]) and not any(_program(c[0][0]) in ("exit", "return", "exec") for c in commands[:i])
        k = i  # the line may go on after a Spec Kit that ``||`` skipped, so its status counts only for a command that had to run
        while k and commands[k][1] == "&&":
            k -= 1
        return "Project ready." in output or not block and (printed and commands[k][1] != "||" or ended_well and reached and set(chain) == {"&&"})
    return None


def _shown(text: str, output: str) -> list[str]:
    """The skills whose whole SKILL.md a plain read command showed: a path in a search, a message or a script is no reading,
    and neither is a part of the file or a read into a filter."""
    found = []
    for words, _before, after in _commands(text):
        whole = _program(words[0]) in ("cat", "gc", "get-content", "type") and not any(re.match(r"(?i)-(first|head|tail|last|total)", w) for w in words)
        long = words[:2] == ["sed", "-n"] and re.fullmatch(r"1,(\$|\d{3,})p", words[2] if len(words) > 2 else "")
        if after != "|" and (whole or long):
            found += [m[1] for w in words[1:] if (m := re.search(r"(?:^|[/\\])([a-z0-9][a-z0-9-]*)[/\\]+SKILL\.md$", w))]
    return [n for n in dict.fromkeys(found) if re.search(rf"(?m)^name: *[\"']?{n}[\"']?\s*$", output)]


def _texts(value: object) -> str:
    if type(value) is list:
        return "\n".join(map(_texts, value))
    if type(value) is dict:
        return _texts(list(value.values()))
    if type(value) is not str:
        return ""
    lines = []
    for line in value.splitlines():  # the app prints the answer of a command as one JSON line
        try:
            lines.append(_texts(json.loads(line)["output"]) if line.startswith("{") else line)
        except (ValueError, KeyError, TypeError):
            lines.append(line)
    return "\n".join(lines)


def _shell_texts(payload: dict) -> list[str]:
    """The command of a Codex call: a field of its JSON arguments, a string after ``cmd:`` in the script it ran, or the input."""
    raw = payload.get("input") or payload.get("arguments") or ""
    if type(raw) is not str:
        return []
    try:
        value = json.loads(raw)
        value = value.get("command") or value.get("cmd") or ""
        if type(value) is list and value:  # one command as its words; only a shell reads the last one as commands
            return [str(value[-1]) if _program(str(value[0])) in SHELLS else " ".join("'" + str(w).replace("'", "") + "'" for w in value)]
        return [value] if type(value) is str else []
    except (ValueError, AttributeError):
        if re.search(r"\b(?:await|tools\.)", raw) is None:
            return [raw]
        found = re.finditer(r"""\b(?:cmd|command)["']?\s*:\s*(?:`((?:[^`\\]|\\.)*)`|"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""", raw, re.S)
        return [re.sub(r"\\(.)", lambda m: "\n" if m[1] == "n" else m[1], m[1] or m[2] or m[3] or "") for m in found]


def _record(payload: object, session: str | None) -> dict | None:
    """The command that Codex itself recorded as finished in this very session: not one of a subagent or of the person, and
    with the times at which it started and ended."""
    item = payload.get("item") if session and type(payload) is dict and payload.get("type") == "item_completed" and payload.get("thread_id") == session else None
    known = type(item) is dict and item.get("type") == "CommandExecution" and item.get("source") == "unified_exec_startup" and type(item.get("command")) is list
    start, end = payload.get("started_at_ms") if known else None, payload.get("completed_at_ms") if known else None
    return payload if type(start) is int and type(end) is int and start <= end else None


def _utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _calls(lines: list[dict]) -> list[dict]:
    """(time, skill, ok) of every skill run in one session file, in order. Subagents, and lines without a time that a
    summarized session repeats, do not count. Codex also records each command that it really started, with its exit status and
    whole output. Where a session has these records, a startup step in the script of a call does not count, because a script can
    hide or cut both; another skill in it still counts against the startup. A skill that the app puts in front always counts."""
    calls, asked, answers, closed = [], [], {}, {}
    session = next((line["payload"].get("id") for line in lines if line.get("type") == "session_meta" and type(line.get("payload")) is dict), None)
    records = [_record(line.get("payload"), session) for line in lines]
    recorded = any(records)
    for line, record in zip(lines, records):
        at, payload = line.get("timestamp"), line.get("payload")
        if type(at) is not str or line.get("isSidechain") is True:
            continue
        add = lambda skill, ok, args=None, typed=False: calls.append({"at": at, "skill": skill, "args": args, "ok": ok, "typed": typed})  # noqa: B023,E731
        if type(payload) is dict:  # Codex: a skill runs by reading its SKILL.md, or the app puts the text of a named skill in front
            if record:
                item, own = record["item"], ("record", _utc(record["completed_at_ms"]), len(asked))
                asked += [(_utc(record["started_at_ms"]), own, "CODEX", text) for text in _shell_texts({"input": json.dumps({"command": item["command"]})})]
                answers[own] = (item.get("status") == "completed" and item.get("exit_code") == 0, _texts(item.get("aggregated_output")))
            elif payload.get("type") in ("function_call", "custom_tool_call"):
                asked += [(at, payload.get("call_id"), "SCRIPT" if recorded else "CODEX", text) for text in _shell_texts(payload)]
            elif payload.get("type") in ("function_call_output", "custom_tool_call_output"):
                closed[payload.get("call_id")], text = at, _texts(payload.get("output"))
                answers[payload.get("call_id")] = (re.match(r"(?ims)(?:(?!^output:).)*?exit(?:ed with)?[ _]code\W{0,4}0\b", text) is not None, text)
            elif payload.get("type") == "message" and payload.get("role") == "user":
                for name in re.findall(r"<skill>\\n<name>([a-z0-9-]+)</name>", json.dumps(payload)):
                    add(name, True)
            continue
        message = line.get("message") or {}
        content = message.get("content")
        if type(content) is str and message.get("role") == "user" and content.lstrip().startswith("<command-"):  # the person typed it
            name, args = (re.search(p, content, re.S) for p in (r"<command-name>/?([a-z0-9:-]+)</command-name>", r"<command-args>(.*?)</command-args>"))
            if name:
                add(name[1], True, args[1] if args else "", True)
        for part in content if type(content) is list else ():
            if part.get("type") == "tool_use":
                own = part.get("input") or {}
                if part.get("name") == "Skill":
                    asked.append((at, part["id"], "SKILL", own))
                elif part.get("name") in ("Bash", "PowerShell"):
                    asked.append((at, part["id"], "BACKGROUND" if own.get("run_in_background") else "SHELL", str(own.get("command"))))
            elif part.get("type") == "tool_result":
                answers[part.get("tool_use_id")] = (part.get("is_error") is not True, _texts(part.get("content")))
    for at, own, kind, what in asked:
        ok, output = answers.get(own, (False, ""))
        if kind == "SKILL":
            calls.append({"at": at, "skill": what.get("skill"), "args": what.get("args") or "", "ok": ok})
            continue
        end = own[1] if type(own) is tuple else at
        script = {"script": closed.get(own, at)} if kind == "SCRIPT" else {}
        calls += [{"at": at, "end": end, "skill": n, "args": None, "ok": True, **script} for n in (_shown(what, output) if kind in ("CODEX", "SCRIPT") else ()) if kind == "CODEX" or n not in ORDER]
        started = None if kind == "SCRIPT" else _spec_kit(what, output, ok and kind != "BACKGROUND")
        calls += [] if started is None else [{"at": at, "end": end, "skill": "spec-kit", "args": None, "ok": started}]
    exact = [c for c in calls if "script" not in c]  # a record within the time of its script tells the time better
    return sorted((c for c in calls if "script" not in c or not any(e["skill"] == c["skill"] and c["at"] <= e["at"] <= c["script"] for e in exact)), key=lambda c: c["at"])


def _moment(at: str) -> tuple[str, float]:
    return at[:19], float("0" + at[19:].rstrip("Z"))


BESIDE = {"main_sync": r"preflight_sync_main\.py", "leaderboard": r"https?://(?:www\.)?skills\.sh(?![\w.-])"}


def _beside(lines: list[dict], since: str | None, until: str | None) -> dict[str, str]:
    """What the last try of two commands beside the three steps gave: the sync gate, which blocks by itself and not here, and the
    skills leaderboard, which is optional after a completed startup. Neither can complete or break a startup."""
    session = next((line["payload"].get("id") for line in lines if line.get("type") == "session_meta" and type(line.get("payload")) is dict), None)
    asked, answers = [], {}
    for line in lines:
        if line.get("isSidechain") is True:
            continue
        record = _record(line.get("payload"), session)
        if record:
            item = record["item"]
            asked.append((_utc(record["started_at_ms"]), " ".join(map(str, item["command"])), item.get("status") == "completed" and item.get("exit_code") == 0))
        content = (line.get("message") or {}).get("content") if type(line.get("timestamp")) is str else None
        for part in content if type(content) is list else ():
            if part.get("type") == "tool_use" and part.get("name") in ("Bash", "PowerShell", "WebFetch"):
                own = part.get("input") or {}
                asked.append((line["timestamp"], str(own.get("command") or own.get("url") or ""), part["id"]))
            elif part.get("type") == "tool_result":
                answers[part.get("tool_use_id")] = part.get("is_error") is not True
    asked = [a for a in asked if (since is None or _moment(a[0]) >= _moment(since)) and (until is None or _moment(a[0]) <= _moment(until))]
    out = {}
    for name, pattern in BESIDE.items():
        told = [ok if type(ok) is bool else answers.get(ok, False) for _at, text, ok in asked if re.search(pattern, text)]
        out[name] = "NOT_SEEN" if not told else "OK" if told[-1] else "FAILED"
    return out


def _docs_read(lines: list[dict], since: str | None, until: str | None) -> list[list]:
    """Each question to the library documents (Context7) in this period: time, library, version and whether it was answered. The words
    of the question stay out. It shows that documents were read, not that a decision rests on them, and it changes no status."""
    asked, answers = [], {}
    for line in lines:
        at, content = line.get("timestamp"), (line.get("message") or {}).get("content")
        if type(at) is not str or line.get("isSidechain") is True or type(content) is not list:
            continue
        for part in content:
            if part.get("type") == "tool_use" and re.fullmatch(r"mcp__[\w-]+__query-docs", str(part.get("name"))):
                asked.append((at, part["id"], part.get("input") or {}))
            elif part.get("type") == "tool_result":
                answers[part.get("tool_use_id")] = part.get("is_error") is not True
    name = lambda value, form, other: value if type(value) is str and re.fullmatch(form, value, re.A) else other  # noqa: E731
    return [[at, name(own.get("libraryId"), r"(?:/[\w.-]{1,80}){2,3}", "UNREADABLE"), name(own.get("version"), r"[\w.^~-]{1,32}", None), "OK" if answers.get(one) else "FAILED"]
            for at, one, own in asked if (since is None or _moment(at) >= _moment(since)) and (until is None or _moment(at) <= _moment(until))]


def receipt(lines: list[dict], since: str | None = None, until: str | None = None, ledger: list | None = None) -> dict:
    """The three startup steps as they really ran: the first good run of each that began after the one before it (for the records
    of Codex, which alone tell an end: after that one had ended), so a failed step may be
    repaired and run again. After another skill that came too early, the person starts anew and ``since`` names that new start;
    ``all_runs`` still shows what the period holds. A step that is missing, failed or came too early blocks: there is no manual replacement and no
    exception to grant here. Codex gets no level with a skill, so its Ponytail level is NOT_VISIBLE."""
    calls = [c for c in _calls(lines) if (since is None or _moment(c["at"]) >= _moment(since)) and (until is None or _moment(c["at"]) <= _moment(until))]
    ran, problems, last, level, ends = {}, [], "", None, {}
    lite = lambda c: c["args"] is None or str(c["args"]).lower().split()[:1] == ["lite"]  # noqa: E731
    for name in ORDER:
        tries = [c for c in calls if c["skill"] == name]
        good = [c for c in tries if c["ok"] and (name != "ponytail" or lite(c))]
        then = [c for c in good if c["at"] >= last]
        ran[name] = then[0]["at"] if then else None
        if name == "ponytail" and then:
            level = "NOT_VISIBLE" if then[0]["args"] is None else "lite"
        if not then:
            problems.append(f"{'OUT_OF_ORDER' if good else 'FAILED' if tries else 'NOT_RUN'}:{name}")
        last = ends[name] = then[0].get("end", ran[name]) if then else last
    if any(c["skill"] == "ponytail" and c["ok"] and not lite(c) and (ran["ponytail"] or "~") <= c["at"] <= last for c in calls):
        problems.append("LEVEL_CHANGED:ponytail")
    earlier = [c["skill"] for c in calls if c["ok"] and not c.get("typed") and c["skill"] not in ORDER and ran[ORDER[-1]] and c["at"] < ran[ORDER[-1]]
               and not (c["skill"] in OWN_STEPS and ran["spec-kit"] and c["at"] >= ends["spec-kit"])]
    problems += [f"BEFORE_THE_STARTUP:{n}" for n in dict.fromkeys(earlier)]
    claimed = []
    for row in ledger or ():
        if type(row) is not dict or set(row) != LEDGER_KEYS or not _match(_UTC, row["at"]) or row["claimed"] not in ("INVOKED", "NOT_INVOKED"):
            raise ValueError("LEDGER_INVALID")
        actual = any(c["ok"] and c["skill"] == row["skill"] for c in calls)
        claimed.append({"skill": row["skill"], "claimed": row["claimed"], "actual": "INVOKED" if actual else "NOT_INVOKED"})
    problems += [f"CLAIM_WITHOUT_RUN:{r['skill']}" for r in claimed if (r["claimed"], r["actual"]) == ("INVOKED", "NOT_INVOKED")]
    return {"status": BLOCKED if problems else "STARTUP_COMPLETE", "ran": ran, "ponytail_level": level, "problems": problems, "ledger": claimed,
            "next_step": next((n for n in ORDER if ran[n] is None), None), "beside": _beside(lines, since, until), "docs_read": _docs_read(lines, since, until),
            "all_runs": [[c["at"], c["skill"], "OK" if c["ok"] else "FAILED"] for c in calls]}


def disposition(candidate: object, value: dict) -> dict:
    """The first open point of one candidate. The best answer is a recommendation for an independent review, never an adoption."""
    def answer(status: str, reason: str) -> dict:
        return {"status": status, "reason": reason, "installs": False, "adopts": False}
    c = candidate
    if type(c) is not dict or set(c) != CANDIDATE_KEYS or not _match(_NAME, c["name"]) or type(c["needs"]) is not list or type(c["open_findings"]) is not list:
        return answer("REFUSED", "CANDIDATE_INVALID")
    if c["name"] in {s["name"] for s in value["installed"]}:
        return answer("REFUSED", "ALREADY_PINNED_CHANGE_NEEDS_A_NEW_REVIEW")
    if not (_match(_SOURCE, c["source"]) and _match(_COMMIT, c["commit"]) and _match(_SHA, c["sha256_lf"])):
        return answer("UNTRUSTED", "NOT_PINNED_TO_EXACT_BYTES")
    if c["license"] not in LICENSES:
        return answer("UNTRUSTED", "LICENSE_NOT_ACCEPTED")
    if c["source_read"] is not True:
        return answer("UNTRUSTED", "SOURCE_NOT_READ")
    if c["open_findings"]:
        return answer("UNTRUSTED", "OPEN_SECURITY_FINDINGS")
    if any(type(n) is not str or n not in HOST_HAS for n in c["needs"]):
        return answer("INCOMPATIBLE", "NEEDS_SOMETHING_THIS_HOST_LACKS")
    if c["covered_by"] is not None:
        return answer("COVERED", "NATIVE_CAPABILITY_EXISTS")
    if type(c["evaluation"]) is not dict or set(c["evaluation"]) != {"predeclaration", "champion", "candidate"}:
        return answer("REVIEW_ONLY", "NO_MEASURED_COMPARISON")
    from tools.alpha import evaluate_adaptive_workflow as AW
    e = c["evaluation"]
    try:
        if e["predeclaration"].get("candidate") != f"skill:{c['sha256_lf']}":
            return answer("REFUSED", "EVALUATION_OF_OTHER_BYTES")
        found = AW.gate(e["predeclaration"], e["champion"], e["candidate"])
    except (AW.AdaptiveStop, AttributeError) as stop:
        return answer("REFUSED", str(stop)[:64] if isinstance(stop, AW.AdaptiveStop) else "PREDECLARATION_INVALID")
    ok = found["decision"] == "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW"
    return answer("RECOMMENDED_FOR_INDEPENDENT_REVIEW" if ok else "REVIEW_ONLY", found["reason"])


class OutcomesStop(ValueError):
    """A list of outcomes that nobody may learn from; the text is one closed code."""


def bound(found: dict, wp: str, head: str) -> dict:
    """A receipt that names what it is for. Which skills a package needs beyond the startup stands in its ledger."""
    if not _match(re.compile(r"[A-Z0-9][A-Z0-9-]{2,79}"), wp) or not _match(re.compile(r"[0-9a-f]{40}"), head):
        raise ValueError("BINDING_INVALID")
    return {**found, "for": {"wp": wp, "head": head, "system": platform.system(), "computer_sha256": hashlib.sha256(platform.node().encode()).hexdigest()[:16]}}


def confirm(kept: object, again: dict) -> dict:
    """``again``: the same receipt worked out now from the session file. A kept one that is missing, of another package, commit or
    computer, or different in any word proves nothing. That a skill ran does not say that it helped."""
    if type(kept) is not dict or "for" not in kept:
        reason = "RECEIPT_MISSING"
    elif kept["for"] != again["for"]:
        reason = "RECEIPT_OF_ANOTHER_WORK"
    else:
        reason = None if kept == again else "RECEIPT_CHANGED"
    return {"status": BLOCKED, "reason": reason} if reason else {"status": "CONFIRMED" if again["status"] == "STARTUP_COMPLETE" else BLOCKED, "reason": None, "for": again["for"]}


def lessons(value: dict, repo: Path = REPO_ROOT) -> dict:
    """What the failures of earlier packages say. A mistake of this repository in two packages is a candidate lesson for a
    review; a cause outside it teaches nothing here. An adopted lesson is contradicted when its mistake comes back in a package
    after the one that adopted it. Every claim names a file of the repository and words that stand in it."""
    def need(ok: object, reason: str) -> None:
        if not ok:
            raise OutcomesStop(reason)
    need(type(value) is dict and set(value) == {"schema_id", "codes", "packages", "adopted"} and value["schema_id"] == "wp-outcomes-v1", "OUTCOMES_INVALID")
    codes, packages = value["codes"], value["packages"]
    need(all(set(c) == {"cause", "means"} and c["cause"] in ("INTERNAL", "EXTERNAL") and c["means"] for c in codes.values()), "OUTCOMES_INVALID")
    order = [p["wp"] for p in packages]
    need(packages and all(set(p) == {"wp", "pr", "failures"} for p in packages) and len(set(order)) == len(order), "OUTCOMES_INVALID")

    def proven(claim: dict) -> None:
        path = (repo / claim["file"]).resolve()
        need(path.is_relative_to(repo.resolve()) and path.is_file() and claim["says"].strip(), "EVIDENCE_MISSING")
        need(" ".join(claim["says"].split()) in " ".join(path.read_text(encoding="utf-8").split()), "EVIDENCE_MISSING")
    seen = {code: [] for code in codes}
    for package in packages:
        for failure in package["failures"]:
            need(set(failure) == {"code", "file", "says"} and failure["code"] in codes, "CODE_UNKNOWN")
            proven(failure)
            if package["wp"] not in seen[failure["code"]]:
                seen[failure["code"]].append(package["wp"])
    adopted = {}
    for lesson in value["adopted"]:
        need(set(lesson) == {"code", "adopted_by", "known_until", "file", "says"} and lesson["code"] in codes and lesson["code"] not in adopted, "OUTCOMES_INVALID")
        need(codes[lesson["code"]]["cause"] == "INTERNAL" and lesson["known_until"] in order, "OUTCOMES_INVALID")
        before = order[:order.index(lesson["known_until"]) + 1]
        need(len([wp for wp in seen[lesson["code"]] if wp in before]) >= 2, "ADOPTED_WITHOUT_TWO_PACKAGES")
        proven(lesson)
        adopted[lesson["code"]] = (lesson, [wp for wp in seen[lesson["code"]] if wp not in before and wp != lesson["adopted_by"]])
    out = []
    for code, entry in codes.items():
        lesson, again = adopted.get(code, (None, []))
        state = "EXTERNAL_CAUSE_IS_NO_LESSON" if entry["cause"] == "EXTERNAL" else "CONTRADICTED" if again else "ADOPTED" if lesson else "CANDIDATE_LESSON" if len(seen[code]) >= 2 else "WAITS_FOR_A_SECOND_PACKAGE"
        out.append({"code": code, "state": state, "means": entry["means"], "packages": seen[code], "came_back_in": again, "rule": lesson and lesson["file"]})
    return {"status": "READ", "last_package": order[-1], "lessons": out, "changes": "NOTHING"}


def usage(sessions: list[bytes], skills_dir: Path) -> dict:
    """How often each skill of one folder ran. Only these session files count, and nothing of their text is given back. A file
    that a subagent wrote counts as a session of its own; its runs inside the file of the main session do not."""
    runs, unreadable = [], 0
    for number, raw in enumerate(sessions):
        lines = []
        for text in raw.splitlines():
            try:
                line = json.loads(text) if text.strip() else {}
                _calls([{**line, "isSidechain": False}])  # one odd line never hides the rest of a session
                lines.append(line)
            except (ValueError, KeyError, TypeError, AttributeError):
                unreadable += 1
        own = all(line.get("isSidechain") is True for line in lines if "isSidechain" in line)
        runs += [(str(c["skill"]), number, c["ok"], c["at"][:10]) for c in _calls([{**line, "isSidechain": False} for line in lines] if own else lines)]
    skills = []
    for path in sorted(Path(skills_dir).glob("*/SKILL.md")):
        name, text = path.parent.name, path.read_text(encoding="utf-8", errors="replace")
        about = re.search(r"(?ms)\A---\s*$.*?^description:[ \t]*(.*?)(?=^[\w-]+:|^---)", text)
        mine = [r for r in runs if r[0] == name]
        skills.append({"skill": name, "runs": len(mine), "sessions": len({r[1] for r in mine}), "failed": sum(not r[2] for r in mine), "last_day": max((r[3] for r in mine), default=None),
                       "description_characters": len(about[1].strip()) if about else 0, "retire_candidate": not mine and len(sessions) >= RETIRE_AFTER and name not in ORDER})
    return {"status": "READ", "sessions": len(sessions), "unreadable_lines": unreadable, "skills": skills, "changes": "NOTHING",
            "description_characters": sum(s["description_characters"] for s in skills), "of_candidates": sum(s["description_characters"] for s in skills if s["retire_candidate"])}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], fromfile_prefix_chars="@")  # a command line of Windows is short
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("install")
    sub.add_parser("check").add_argument("--skills-dir", type=Path)
    p = sub.add_parser("receipt")
    p.add_argument("--transcript", type=Path, required=True)
    q = sub.add_parser("confirm")
    q.add_argument("--receipt", type=Path, required=True)
    q.add_argument("--transcript", type=Path, required=True)
    for one in (p, q):
        one.add_argument("--ledger", type=Path)
        for name in ("--since", "--until"):
            one.add_argument(name)
        for name in ("--wp", "--head"):
            one.add_argument(name, required=one is q)
    sub.add_parser("candidate").add_argument("--file", type=Path, required=True)
    sub.add_parser("lessons").add_argument("--file", type=Path, default=OUTCOMES)
    p = sub.add_parser("usage")
    p.add_argument("--skills-dir", type=Path, required=True)
    p.add_argument("--transcript", type=Path, nargs="+", required=True)
    args = parser.parse_args(argv)
    try:
        value = registry()
        if args.command in ("install", "check"):
            tracked = {} if args.command == "check" and args.skills_dir else {f"tracked:{k}": v for k, v in check(REPO_ROOT / ".agents" / "skills", value).items()}
            result = {"skills": {**tracked, **(install(value) if args.command == "install" else check(args.skills_dir or claude_skills(), value))}}
            result["status"] = "READY" if set(result["skills"].values()) == {"PINNED"} else BLOCKED
        elif args.command in ("receipt", "confirm"):
            if any(t is not None and not _match(_UTC, t) for t in (args.since, args.until)):
                raise ValueError("TIME_INVALID")
            raw = args.transcript.read_bytes()
            result = receipt([json.loads(line) for line in raw.splitlines() if line.strip()], args.since, args.until, None if args.ledger is None else json.loads(args.ledger.read_text(encoding="utf-8")))
            if args.wp is None and args.head is None:
                result["transcript_sha256"] = hashlib.sha256(raw).hexdigest()
            else:  # the session file goes on growing, so what is kept is bound to an end of the period and not to the digest of the file
                if args.until is None:
                    raise ValueError("TIME_INVALID")
                result = bound(result, args.wp or "", args.head or "")
            if args.command == "confirm":
                result = confirm(json.loads(args.receipt.read_text(encoding="utf-8")) if args.receipt.is_file() else None, result)
        elif args.command == "lessons":
            result = lessons(json.loads(args.file.read_text(encoding="utf-8")))
        elif args.command == "usage":
            if not args.skills_dir.is_dir():
                raise ValueError("SKILLS_DIR_MISSING")
            result = usage([path.read_bytes() for path in dict.fromkeys(p.resolve() for p in args.transcript)], args.skills_dir)
        else:
            result = disposition(json.loads(args.file.read_text(encoding="utf-8")), value)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as stop:
        result = {"status": "REFUSED", "reason": str(stop) if isinstance(stop, OutcomesStop) else "INPUT_INVALID"}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in ("READY", "STARTUP_COMPLETE", "CONFIRMED", "RECOMMENDED_FOR_INDEPENDENT_REVIEW", "READ") else 1


if __name__ == "__main__":
    raise SystemExit(main())
