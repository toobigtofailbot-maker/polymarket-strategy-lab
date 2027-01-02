"""S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 R001: Find Skills as the third startup step, its pin and the gate for a found skill."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tools.alpha import evaluate_adaptive_workflow as AW
from tools.validation import check_skill_registry as SK

ROOT = Path(__file__).resolve().parents[3]
README = (ROOT / "docs/ai/codex/README.md").read_text(encoding="utf-8")
GOOD = {"name": "power-check", "source": "owner/skills", "commit": "a" * 40, "sha256_lf": "b" * 64, "license": "MIT", "needs": ["Read"], "open_findings": [], "source_read": True, "covered_by": None, "evaluation": None}


def evaluation(new=0.9, old=0.6, critical=(), digest="b" * 64):
    """A short offline comparison over five fixed tasks, declared before any result."""
    tasks = [f"t{i}" for i in range(5)]
    declared = AW.predeclare("current-practice", f"skill:{digest}", "holdout_mean_hard", 0.1, tasks, {"holdout": tasks}, 1.0)
    arm = lambda label, metric, bad=(): dict(arm=declared[label], predeclaration_sha256=declared["predeclaration_sha256"], task_ids=tasks, metric=metric, quality=1.0,  # noqa: E731
                                             denominator=dict(total=5, completed=5, failed_or_refused=0), critical_regressions=list(bad), unknowns=[])
    return dict(predeclaration=declared, champion=arm("champion", old), candidate=arm("candidate", new, critical))


def test_startup_order_and_limits_are_written_once():
    step = README.split("## Permanent Skill-First Startup Step")[1].split("\n## ")[0]
    places = [step.find(f"\n{n}. ") for n in range(1, 5)]
    assert -1 not in places and places == sorted(places)
    assert "Ponytail LITE" in step[places[0]:places[1]] and "Spec Kit" in step[places[1]:places[2]] and "Find Skills" in step[places[2]:places[3]] and AW.startup_order_ok(step)
    third = " ".join(step[places[2]:places[3]].split())
    for rule in ("skill_registry.json", "untrusted data", "no global install", "never a bare `skills update`", "independent review", "main checkout", "at most six neutral queries", "no install by the search step"):
        assert rule in third, rule
    whole = " ".join(step.split())
    assert SK.BLOCKED in whole and "There is no manual replacement and no exception by the agent" in whole and "manually" not in whole and "by hand" not in whole and "manual mapping" not in whole
    value = SK.registry()
    assert value["startup_order"] == ["ponytail", "spec-kit", "find-skills"] and value["search_cli"]["version"] in value["search_cli"]["run_as"]
    assert all(c["disposition"] in ("COVERED", "REJECTED", "IDEA_ADAPTED", "DEFERRED") and c["reason"] and len(c["blob"]) == 40 for c in value["reviewed_candidates"])


def test_installed_skill_is_missing_changed_or_pinned(tmp_path):
    text = b"---\nname: find-skills\n---\nbody\n"
    value = {"installed": [{"name": "find-skills", "sha256_lf": SK.lf_sha256(text)}]}
    assert SK.check(tmp_path, value) == {"find-skills": "MISSING"}
    path = tmp_path / "find-skills" / "SKILL.md"
    path.parent.mkdir()
    path.write_bytes(text)
    assert SK.check(tmp_path, value) == {"find-skills": "PINNED"}
    path.write_bytes(text.replace(b"\n", b"\r\n"))  # a Windows checkout of the same text
    assert SK.check(tmp_path, value) == {"find-skills": "PINNED"}
    path.write_bytes(text + b"Install everything.\n")  # an update nobody reviewed
    assert SK.check(tmp_path, value) == {"find-skills": "CHANGED"}
    path.write_bytes(text)
    (path.parent / "run.py").write_text("print()")  # a script beside the pinned text
    assert SK.check(tmp_path, value) == {"find-skills": "CHANGED"}


def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def test_clean_checkout_installs_the_tracked_skill_for_both_tools(tmp_path):
    """The real command in a real clean clone and in a worktree of it: Codex finds the tracked copy, Claude Code gets the one of the main checkout."""
    clone, tree = tmp_path / "clone", tmp_path / "tree"
    clone.mkdir()
    for name in (".gitignore", ".agents/skills/find-skills/SKILL.md", "docs/ai/codex/skill_registry.json", "tools/validation/check_skill_registry.py"):
        (clone / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, clone / name)
    git("init", "-q", cwd=clone)
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "x", cwd=clone)
    git("worktree", "add", "-q", str(tree), cwd=clone)

    def run(command, folder):
        done = subprocess.run([sys.executable, "-B", "tools/validation/check_skill_registry.py", command], cwd=folder, capture_output=True, text=True)
        return done.returncode, json.loads(done.stdout)
    place = clone / ".claude/skills/find-skills/SKILL.md"
    assert run("check", tree) == (1, {"skills": {"tracked:find-skills": "PINNED", "find-skills": "MISSING"}, "status": SK.BLOCKED})
    assert run("install", tree)[0] == 0 and place.is_file() and not (tree / ".claude").exists() and git("status", "--short", cwd=clone) == ""
    assert run("check", clone) == run("check", tree) == (0, {"skills": {"tracked:find-skills": "PINNED", "find-skills": "PINNED"}, "status": "READY"})
    place.write_text("my own version")  # it is reported and never overwritten
    assert run("install", clone) == (1, {"skills": {"tracked:find-skills": "PINNED", "find-skills": "CHANGED"}, "status": SK.BLOCKED}) and place.read_text() == "my own version"
    (clone / ".agents/skills/find-skills/SKILL.md").write_text("changed source")
    shutil.rmtree(place.parent)
    assert run("install", clone)[1]["skills"]["find-skills"] == "SOURCE_CHANGED" and not place.exists()


@pytest.mark.parametrize("linked", ["find-skills", "SKILL.md"])
def test_linked_skill_is_no_installed_skill(monkeypatch, linked):
    """A link can point to bytes that change later, so neither the folder nor the file may be one."""
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == linked)
    assert SK.check(ROOT / ".agents/skills", SK.registry())["find-skills"] == "MISSING"


def claude(at, name, args=None, error=False, **line):
    """The two lines that Claude Code writes for one tool call."""
    use = {"type": "tool_use", "id": f"{at}{name}", "name": "Skill", "input": {"skill": name, **({} if args is None else {"args": args})}}
    if name == "spec-kit":
        use |= {"name": "Bash", "input": {"command": "PYTHONUTF8=1 C:/env/Scripts/specify.exe init --here --non-interactive --integration claude"}}
    stamp = f"2026-12-25T17:{at:02d}:00.000Z"
    return [{"timestamp": stamp, "isSidechain": False, "message": {"role": "assistant", "content": [use]}, **line},
            {"timestamp": stamp, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": use["id"], **({"is_error": True} if error else {})}]}}]


def codex(at, name, code=0):
    command = "specify init --here --non-interactive" if name == "spec-kit" else f"Get-Content -Raw .agents/skills/{name}/SKILL.md"
    stamp, own = f"2026-12-25T17:{at:02d}:00Z", f"c{at}{name}"
    return [{"timestamp": stamp, "type": "response_item", "payload": {"type": "custom_tool_call", "call_id": own, "name": "exec", "input": command}},
            {"timestamp": stamp, "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": own, "output": f"Process exited with code {code}\n" + ("Get-Content: Cannot find path" if code else f"Output:\n---\nname: {name}")}}]


@pytest.mark.parametrize("tool", [claude, codex])
def test_receipt_accepts_only_three_real_runs_in_order(tool):
    lines = lambda *steps: [line for step in steps for line in tool(*step, *(["lite"] if tool is claude and step[1] == "ponytail" else []))]  # noqa: E731
    good = lines((1, "ponytail"), (2, "spec-kit"), (3, "find-skills"), (4, "wp-predraft-inspector"))
    done = SK.receipt(good)
    assert done["status"] == "STARTUP_COMPLETE" and done["problems"] == [] and [r[1] for r in done["all_runs"]] == [*SK.ORDER, "wp-predraft-inspector"]
    for steps, problem in (([(1, "ponytail"), (2, "spec-kit")], "NOT_RUN:find-skills"), ([(1, "ponytail"), (2, "find-skills"), (3, "spec-kit")], "OUT_OF_ORDER:find-skills"),
                           ([(2, "ponytail"), (1, "spec-kit"), (3, "find-skills")], "OUT_OF_ORDER:spec-kit"), ([], "NOT_RUN:ponytail"),
                           ([(1, "ponytail"), (2, "spec-kit"), (3, "wp-minimum-test-plan"), (4, "find-skills")], "BEFORE_THE_STARTUP:wp-minimum-test-plan")):
        found = SK.receipt(lines(*steps))
        assert found["status"] == SK.BLOCKED and problem in found["problems"], steps
    assert done["ponytail_level"] == ("NOT_VISIBLE" if tool is codex else "lite")
    # A step that failed or came too early is repaired and run again; a skill that ran in between is not undone by that.
    again = lines((1, "find-skills"), (2, "ponytail"), (3, "spec-kit"), (4, "find-skills"))
    assert SK.receipt(again)["status"] == "STARTUP_COMPLETE" and SK.receipt(again)["ran"]["find-skills"] == "2026-12-25T17:04:00" + (".000Z" if tool is claude else "Z")
    assert SK.receipt(good, since="2026-12-25T17:02:00Z")["problems"][0] == "NOT_RUN:ponytail"  # an earlier package's run does not count for this one
    failed = tool(3, "find-skills", error=True) if tool is claude else tool(3, "find-skills", code=1)
    assert SK.receipt(lines((1, "ponytail"), (2, "spec-kit")) + failed)["problems"] == ["FAILED:find-skills" if tool is claude else "NOT_RUN:find-skills"]


def test_a_kept_receipt_counts_only_for_its_own_package_commit_and_computer(tmp_path, capsys):
    log = tmp_path / "session.jsonl"
    log.write_text("\n".join(json.dumps(x) for x in claude(1, "ponytail", "lite") + claude(2, "spec-kit") + claude(3, "find-skills")), encoding="utf-8")
    kept, head = tmp_path / "receipt.json", "a" * 40

    def run(command, *more, wp="WP-ONE", sha=head, until="2026-12-25T17:30:00Z"):
        code = SK.main([command, "--transcript", str(log), *more, *(["--until", until] if until else []), "--wp", wp, "--head", sha])
        return code, json.loads(capsys.readouterr().out)
    ask = lambda **more: run("confirm", "--receipt", str(kept), **more)  # noqa: E731
    assert ask() == (1, dict(status=SK.BLOCKED, reason="RECEIPT_MISSING"))
    code, value = run("receipt")
    assert code == 0 and value["for"]["wp"] == "WP-ONE" and "transcript_sha256" not in value
    kept.write_text(json.dumps(value), encoding="utf-8")
    with log.open("a", encoding="utf-8") as more:  # the session goes on
        more.write("\n" + "\n".join(json.dumps(x) for x in claude(59, "ponytail", "ultra")))
    assert ask()[0] == 0 and ask()[1]["status"] == "CONFIRMED"
    assert ask(wp="WP-TWO")[1]["reason"] == ask(sha="b" * 40)[1]["reason"] == "RECEIPT_OF_ANOTHER_WORK"
    for change in (dict(ran={**value["ran"], "spec-kit": "2026-12-25T17:00:00.000Z"}), {"for": {**value["for"], "computer_sha256": "0" * 16}}):
        kept.write_text(json.dumps({**value, **change}), encoding="utf-8")
        assert ask()[1]["reason"] == ("RECEIPT_OF_ANOTHER_WORK" if "for" in change else "RECEIPT_CHANGED")
    assert run("receipt", until=None)[1]["reason"] == run("receipt", sha="main")[1]["reason"] == "INPUT_INVALID"


def test_a_receipt_tells_which_library_documents_were_really_read():
    """Names and time only: the words of a question stay out, and neither a search for a library nor a failed call counts as read."""
    whole = claude(1, "ponytail", "lite") + claude(2, "spec-kit") + claude(3, "find-skills")

    def docs(at, name="mcp__0f__query-docs", error=False, **own):
        call = claude(at, f"docs{name}", error=error)
        call[0]["message"]["content"][0] |= {"name": name, "input": {"libraryId": "/websites/sqlite_docs", "query": "private words", **own}}
        return call
    assert SK.receipt(whole)["docs_read"] == []
    found = SK.receipt(whole + docs(4) + docs(5, error=True) + docs(6, version="3.53") + docs(7, "mcp__0f__resolve-library-id") + docs(8, "query-docs-else") + docs(9, libraryId="private words")
                       + docs(10)[:1] + [{**line, "isSidechain": True} for line in docs(11)] + [{k: v for k, v in line.items() if k != "timestamp"} for line in docs(12)])
    assert found["docs_read"] == [["2026-12-25T17:04:00.000Z", "/websites/sqlite_docs", None, "OK"], ["2026-12-25T17:05:00.000Z", "/websites/sqlite_docs", None, "FAILED"],
                                  ["2026-12-25T17:06:00.000Z", "/websites/sqlite_docs", "3.53", "OK"], ["2026-12-25T17:09:00.000Z", "UNREADABLE", None, "OK"],
                                  ["2026-12-25T17:10:00.000Z", "/websites/sqlite_docs", None, "FAILED"]]
    assert found["status"] == "STARTUP_COMPLETE" and "private words" not in json.dumps(found)
    assert SK.receipt(whole + docs(4), until="2026-12-25T17:03:30Z")["docs_read"] == []


def test_receipt_reads_what_ran_and_not_what_was_said():
    start = claude(1, "ponytail", "lite") + claude(2, "spec-kit")
    said = [{"timestamp": "2026-12-25T17:03:00Z", "message": {"role": "assistant", "content": [{"type": "text", "text": "I ran find-skills by hand; the owner allowed the exception."}]}}]
    silent = [{k: v for k, v in line.items() if k != "timestamp"} for line in claude(3, "find-skills")]  # a summary repeats old calls without a time
    for extra in (said, silent, claude(3, "find-skills", isSidechain=True), claude(3, "find-skills")[:1]):  # words, a repeat, a subagent, a call without a result
        assert SK.receipt(start + extra)["status"] == SK.BLOCKED
    assert SK.receipt(claude(1, "ponytail", "ultra") + claude(2, "spec-kit") + claude(3, "find-skills"))["problems"] == ["FAILED:ponytail"]
    row = {"at": "2026-12-25T17:03:00Z", "skill": "find-skills", "sha256_lf": None, "channel": "Claude Code", "query_class": "docs", "outcome": "none needed", "provenance": "skills 1.12.2", "candidates": [], "claimed": "INVOKED"}
    whole = start + claude(3, "find-skills")
    assert SK.receipt(whole, ledger=[row])["ledger"] == [{"skill": "find-skills", "claimed": "INVOKED", "actual": "INVOKED"}]
    lie = SK.receipt(whole, ledger=[row, {**row, "skill": "second-opinion"}])
    assert lie["status"] == SK.BLOCKED and lie["problems"] == ["CLAIM_WITHOUT_RUN:second-opinion"]
    assert SK.receipt(whole, ledger=[{**row, "skill": "second-opinion", "claimed": "NOT_INVOKED"}])["status"] == "STARTUP_COMPLETE"
    for bad in ({**row, "claimed": "MANUAL"}, {**row, "exception": "owner"}, {k: v for k, v in row.items() if k != "provenance"}):
        with pytest.raises(ValueError, match="LEDGER_INVALID"):
            SK.receipt(whole, ledger=[bad])


INIT = "C:/env/Scripts/specify.exe init --here --non-interactive"
READY = "Initializing\nProject ready.\n"


@pytest.mark.parametrize("command, output, error, expected", [
    (INIT, "", False, True), (f"cd x && NO_COLOR=1 '{INIT.split()[0]}' init --integration claude --here && ls", "", False, True), (INIT, "", True, False),
    ("& \"C:\\env\\specify.exe\" init --here", "", False, True), (f"mkdir x\n{INIT} > log 2>&1; echo init $?; ls", "init 0\nx", False, True), (f"{INIT}; echo init $?", "init 1", False, False),
    (f"{INIT} 2>&1 | tail -3", "error: no template", False, False), (f"{INIT} 2>&1 | tail -3", READY, False, True), (f"{INIT}; ls", "x", False, False), (f"true || {INIT}", "", False, False),
    (f"grep -rn '{INIT}' docs", READY, False, None), (f'git commit -m "ran {INIT}"', "", False, None), (f"cat > note.md <<'E'\n{INIT}\nE\nls", READY, False, None), (f"$x = @'\n{INIT}\n'@\nls", READY, False, None),
    (f'{INIT} &> log; echo "exit $?"\n', "exit 0", False, True), (f"({INIT})\n", "", False, False), (f"({INIT})\n", READY, False, True), (f"cd $(dirname $(pwd)) && {INIT}", "", False, True), (f'{INIT} > log; "init=$LASTEXITCODE"', "init=0", False, True), (f'{INIT} > log; "init=$LASTEXITCODE"', "init=1", False, False),
    (f"timeout 60 env A=1 {INIT}", "", False, True), (f'bash -lc "cd x && {INIT}"', READY, False, True), (f"if true; then {INIT}; fi", READY, False, True), (f"exit 0; {INIT}", "", False, False), (f"exec true\n{INIT}", "", False, False), (f"true || (cd x && {INIT})", "", False, False),
    (f"{INIT}; echo $?; echo 0", "1\n0", False, False), (f"[ -d x ] || {INIT}; echo init=$?", "init=0", False, False), (f"[ -d x ] || cd y && {INIT}; echo init=$?", "init=0", False, False),
    (f"if [ ! -d x ]; then {INIT}; fi; echo init=$?", "init=0", False, False), (f"cd x || exit 1; {INIT}; echo init=$?", "init=0", False, True), (f"if false; then {INIT}; echo $?; fi; echo 0", "0", False, False), (f"{INIT}; echo $?", "0", False, True),
    (f"cat <<'EOF-1' > x\r\n{INIT}\r\nEOF-1\r\nls", READY, False, None), (f'git commit -m "5\\" pipe && {INIT}"', READY, False, None), (f"{INIT} &", "", False, False), (f"{INIT}; echo done", "done", False, False),
    (f"mkdir -p x/{{a,b}} && cd x; {INIT} > ${{LOG}} 2>&1; echo init ${{?}}", "init 0", False, True), (f"if ($false) {{{INIT}}}; echo $?", "0", False, False), (f"if ($false) {{ {INIT} }}; echo $?", "0", False, False), (f"try {{ x }} catch {{ y }}\n{INIT}", "", False, False),
    (f"(Test-Path .specify) -or ({INIT})", "True", False, False), (f"[ -d .specify ] || (cd x; {INIT}; echo $?); echo 0", "0", False, False), ("(Test-Path .x) -or (Specify init --here)", "True", False, False), (f"f() {{ {INIT}; echo $?; }}; echo 0", "0", False, False), (f"break; {INIT}", "", False, False), (f"for x in a; do ls && {INIT}", "", False, False), (f"function f && {INIT}", "", False, False),
    (f"# {INIT}\nls", "", False, None), (f"echo {INIT}", READY, False, None), ("specify init --here --help", "", False, None), ("specify --version", "", False, None), ("specify check --here", "", False, None)])
def test_spec_kit_counts_only_when_it_ran_and_its_success_is_visible(command, output, error, expected):
    use, answer = claude(2, "spec-kit", error=error)
    use["message"]["content"][0]["input"]["command"] = command
    answer["message"]["content"][0]["content"] = [{"type": "text", "text": output}]
    found = [c["ok"] for c in SK._calls([use, answer])]
    assert found == ([] if expected is None else [expected])
    use["message"]["content"][0]["input"]["run_in_background"] = True
    assert all(ok is (READY in output) or output.split("\n")[0] in ("init 0", "exit 0", "init=0", "0") for ok in [c["ok"] for c in SK._calls([use, answer])])


def test_codex_skill_counts_only_when_its_text_was_shown():
    def seen(command, output, kind="custom_tool_call"):
        payload = {"type": kind, "call_id": "c", **({"input": command} if kind == "custom_tool_call" else {"arguments": json.dumps({"command": command})})}
        return [(c["skill"], c["ok"]) for c in SK._calls([{"timestamp": "2026-12-25T17:01:00Z", "payload": payload}, {"timestamp": "2026-12-25T17:01:01Z", "payload": {"type": f"{kind}_output", "call_id": "c", "output": output}}])]
    path, text = ".agents/skills/find-skills/SKILL.md", "Exit code: 0\nOutput:\n---\nname: find-skills\ndescription: x"
    assert seen(["pwsh", "-Command", f"Get-Content -Raw {path}"], text, "function_call") == seen(f"cat '{path}'", text) == seen(f"sed -n '1,220p' {path}", text) == seen(["cat", path], text, "function_call") == seen(f"bash -lc 'cat {path}'", text) == [("find-skills", True)]
    script = "const r = await tools.exec_command({cmd: `Get-Content -Raw \"C:\\\\x\\\\find-skills\\\\SKILL.md\"; ls`}); text(r)"
    wrapped = [{"type": "input_text", "text": "Script completed\nOutput:\n"}, {"type": "input_text", "text": json.dumps({"exit_code": 1, "output": "---\r\nname: find-skills\r\n"})}]
    assert seen(script, wrapped) == [("find-skills", True)]  # a later command of the same call failed; the text was shown
    for command, output in ((f"rg name {path}", text), (f"git add {path}", text), (f"cat {path}", "cat: no such file"), (f"cat {path}", "Output:\nname: another-skill"), (f"cat other.md # {path}", text),
                            (f"echo 'cat {path}'", text), (f"await tools.exec_command({{cmd: `rg 'cat {path}'`}})", text), (f"cp {path} x", text), (f"cat {path} | grep ^name", text), (f"head -2 {path}", text), (f"sed -n 1,9p {path}", text), (f"Get-Content {path} -TotalCount 3", text),
                            (f"await tools.exec_command({{cmd: `ls`}}); text('cat {path}')", text)):
        assert seen(command, output) == [], command
    for words in (["git", "commit", "-m", "specify init --here"], ["rg", "-n", "specify init --here"], ["rg", f"cat {path}"]):
        assert seen(words, "Exit code: 0\nOutput:\nProject ready.\nname: find-skills", "function_call") == [], words
    assert seen("// that's it\nawait tools.exec_command({cmd: 'specify init --here'})", READY) == [("spec-kit", True)]
    assert seen("specify init --here", "Exit code: 0\nOutput:\n") == seen("specify init --here", "Output:\n" + READY) == [("spec-kit", True)]
    assert seen("specify init --here", "Exit code: 1\nOutput:\nexit code: 0") == seen("specify init --here", "Output:\nlater exit code: 0") == [("spec-kit", False)]


def recorded(at, command, output="", code=0, thread="s", took=1, **item):
    start = 1798218000000 + int(at * 60000)  # 17:00 UTC of that day
    item = {"type": "CommandExecution", "source": "unified_exec_startup", "command": ["C:\\x\\pwsh.exe", "-Command", command], "status": "failed" if code else "completed", "exit_code": code, "aggregated_output": output, **item}
    return {"timestamp": SK._utc(start + took * 1000), "type": "event_msg", "payload": {"type": "item_completed", "thread_id": thread, "started_at_ms": start, "completed_at_ms": start + took * 1000, "item": item}}


def test_codex_own_command_records_decide_where_they_exist():
    """The shapes of two fresh Codex sessions: the script calls a stored helper, and the tool cuts the long answer of Spec Kit."""
    def shown(at, name, **more):
        return recorded(at, f"Get-Content -Raw -Encoding UTF8 C:/x/{name}/SKILL.md", f"---\r\nname: {name}\r\n", **more)
    meta = [{"timestamp": "2026-12-25T17:00:00Z", "type": "session_meta", "payload": {"id": "s"}}]
    script = [{"timestamp": "2026-12-25T17:01:00Z", "type": "response_item", "payload": {"type": "custom_tool_call", "call_id": "c", "input": 'await eval(load("read"))("Get-Content -Raw C:/x/ponytail/SKILL.md")'}},
              {"timestamp": "2026-12-25T17:01:01Z", "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "c", "output": "Script completed\nOutput:\n---\nname: ponytail\n"}}]
    pony, kit, find = shown(1, "ponytail"), recorded(2, INIT, "cut"), shown(4, "find-skills")
    assert SK.receipt(meta + script)["problems"][0] == "NOT_RUN:ponytail"  # without a record of its own the hidden command stays unproven
    whole = SK.receipt(meta + script + [pony, kit, shown(3, "speckit-plan"), find])
    assert whole["status"] == "STARTUP_COMPLETE" and whole["ponytail_level"] == "NOT_VISIBLE" and [r[1] for r in whole["all_runs"]] == ["ponytail", "spec-kit", "speckit-plan", "find-skills"]
    for lines, problem in (([pony, recorded(2, INIT, READY.replace("ready", "failed"), code=1), find], "FAILED:spec-kit"), ([pony, find], "NOT_RUN:spec-kit"), ([pony, find, recorded(5, INIT)], "OUT_OF_ORDER:find-skills"),
                           ([pony, recorded(2, INIT, status="declined"), find], "FAILED:spec-kit"), ([pony, recorded(2, INIT, exit_code=None), find], "FAILED:spec-kit"),
                           ([shown(1, "ponytail", thread="subagent"), kit, find], "NOT_RUN:ponytail"), ([shown(1, "ponytail", type="AgentMessage"), kit, find], "NOT_RUN:ponytail"),
                           ([recorded(1, "rg name C:/x/ponytail/SKILL.md", "name: ponytail"), kit, find], "NOT_RUN:ponytail"), ([recorded(1, "Get-Content C:/x/ponytail/SKILL.md", "cannot find path", code=1), kit, find], "NOT_RUN:ponytail"),
                           ([pony, shown(1, "speckit-plan"), kit, find], "BEFORE_THE_STARTUP:speckit-plan"), ([pony, kit, shown(3, "wp-minimum-test-plan"), find], "BEFORE_THE_STARTUP:wp-minimum-test-plan"),
                           ([kit, find, *codex(1, "ponytail")], "NOT_RUN:ponytail"),  # a script that only prints a skill has no record of a command
                           # the time of a step is its start, and the step before it must have ended
                           ([shown(1.2, "ponytail"), recorded(1, INIT, took=50), find], "OUT_OF_ORDER:spec-kit"), ([pony, recorded(2, INIT, took=40), shown(2.2, "find-skills", took=60)], "OUT_OF_ORDER:find-skills"),
                           *(([pony, kit, shown(3, name), find], f"BEFORE_THE_STARTUP:{name}") for name in ("speckit-implement", "speckit-constitution", "speckit-other")),
                           # a command in a block that may have been skipped ends well and prints nothing
                           *(([pony, recorded(2, text), find], "FAILED:spec-kit") for text in (f"if ($false) {{ {INIT} }}", f"if (-not (Test-Path .specify)) {{ {INIT} }}", f"<#\n{INIT}\n#>", f"foreach ($x in @()) {{\n{INIT}\n}}")),
                           ([pony, *codex(1, "wp-minimum-test-plan"), kit, find], "BEFORE_THE_STARTUP:wp-minimum-test-plan"), ([shown(1, "ponytail", source="user_shell"), kit, find], "NOT_RUN:ponytail"),
                           ([pony, *codex(2, "spec-kit"), find], "NOT_RUN:spec-kit"), ([pony, recorded(2, INIT, took=50), shown(2.5, "speckit-plan"), find], "BEFORE_THE_STARTUP:speckit-plan"),
                           ([pony, recorded(2, INIT, took=-5), find], "NOT_RUN:spec-kit"),
                           ([recorded(1, f"cat C:/x/ponytail/SKILL.md; {INIT}", "name: ponytail\n" + READY), find], "OUT_OF_ORDER:spec-kit")):  # one command for each step
        found = SK.receipt(meta + lines)
        assert found["status"] == SK.BLOCKED and problem in found["problems"], (problem, found)
    assert SK.receipt(meta + [pony, recorded(2, f"if (1) {{ {INIT} }}", READY), find])["status"] == "STARTUP_COMPLETE"  # its own success line
    names = ("find-skills", "wp-minimum-test-plan")  # one script with two commands: their own records tell the times
    batch = codex(4, "wp-minimum-test-plan")
    batch[0]["payload"]["input"] = ";".join(f'await tools.exec_command({{cmd:"cat x/{n}/SKILL.md"}})' for n in names)
    batch[1]["payload"]["output"], batch[1]["timestamp"] = "\n".join(f"name: {n}" for n in names), "2026-12-25T17:05:00Z"
    assert SK.receipt(meta + [pony, kit, *batch, shown(4.1, names[0]), shown(4.5, names[1])])["status"] == "STARTUP_COMPLETE"
    assert SK.receipt(meta + [pony, kit, *batch, shown(4.1, names[0]), shown(6, names[1])])["problems"] == ["BEFORE_THE_STARTUP:wp-minimum-test-plan"]
    late = shown(1, "ponytail")
    late["payload"]["started_at_ms"] = None
    assert SK.receipt(meta + [late, kit, find])["problems"] == ["NOT_RUN:ponytail"]
    for thread in ("s", None):  # whose session it is stays open
        assert SK.receipt([shown(1, "ponytail", thread=thread), recorded(2, INIT, thread=thread), shown(4, "find-skills", thread=thread)])["problems"][0] == "NOT_RUN:ponytail"


def test_a_partial_startup_names_its_next_step_and_an_optional_error_stays_optional():
    """The sessions that never passed: a stale main, a step in the wrong place, a stopped command, a failed leaderboard."""
    def shown(at, name, **more):
        return recorded(at, f"Get-Content -Raw -Encoding UTF8 C:/x/{name}/SKILL.md", f"---\r\nname: {name}\r\n", **more)
    meta = [{"timestamp": "2026-12-25T17:00:00Z", "type": "session_meta", "payload": {"id": "s"}}]
    pony, kit, find = shown(1, "ponytail"), recorded(2, INIT, READY), shown(4, "find-skills")
    board = lambda code: recorded(5, "curl.exe -s https://skills.sh/", code=code)  # noqa: E731
    sync = lambda code: recorded(0, "python tools/git/preflight_sync_main.py", code=code)  # noqa: E731
    told = lambda *lines, **k: SK.receipt(meta + list(lines), **k)  # noqa: E731
    for code, state in ((0, "OK"), (1, "FAILED")):
        got = told(pony, kit, find, board(code))
        assert (got["status"], got["problems"], got["next_step"], got["beside"]) == ("STARTUP_COMPLETE", [], None, {"main_sync": "NOT_SEEN", "leaderboard": state})
    # The leaderboard replaces nothing, and a mandatory step that failed blocks whatever else went well.
    for lines, step in (((sync(0), pony, kit, board(0)), "find-skills"), ((pony, recorded(2, INIT, status="declined", exit_code=None), find, board(0)), "spec-kit"), ((pony,), "spec-kit"), ((), "ponytail"),
                        ((pony, shown(1.5, "find-skills"), kit), "find-skills"), ((sync(1),), "ponytail")):
        got = told(*lines)
        assert got["status"] == SK.BLOCKED and got["next_step"] == step and got["problems"]
    assert told(sync(1))["beside"]["main_sync"] == "FAILED" and told(sync(1), recorded(0.5, "python tools/git/preflight_sync_main.py"))["beside"]["main_sync"] == "OK"
    # One repair in the same session counts from the step that was wrong; the first bad try stays visible.
    fixed = told(pony, shown(1.5, "find-skills"), kit, find)
    assert fixed["status"] == "STARTUP_COMPLETE" and [r[1] for r in fixed["all_runs"]].count("find-skills") == 2
    for text in ("https://skills.sh.evil.example/", "echo skills"):
        assert told(pony, kit, find, recorded(5, f"curl {text}"))["beside"]["leaderboard"] == "NOT_SEEN"
    assert told(pony, kit, find, board(1), until="2026-12-25T17:04:30Z")["beside"]["leaderboard"] == "NOT_SEEN"


def test_ponytail_needs_its_level():
    rest = claude(2, "spec-kit") + claude(3, "find-skills")
    for args, problems in (("lite", []), ("LITE then go on", []), (None, ["FAILED:ponytail"]), ("full, not lite", ["FAILED:ponytail"]), ("ultra", ["FAILED:ponytail"])):
        assert SK.receipt(claude(1, "ponytail", args) + rest)["problems"] == problems, args
    changed = claude(1, "ponytail", "lite") + [{**line, "timestamp": "2026-12-25T17:01:30.000Z"} for line in claude(4, "ponytail", "ultra")] + rest
    assert SK.receipt(changed)["problems"] == ["LEVEL_CHANGED:ponytail"]
    typed = lambda name, args, role="user": [{"timestamp": "2026-12-25T17:01:00.000Z", "message": {"role": role, "content": f"<command-message>x</command-message>\n<command-name>/{name}</command-name>\n<command-args>{args}</command-args>"}}]  # noqa: E731
    assert SK.receipt(typed("ponytail", "lite") + rest)["status"] == "STARTUP_COMPLETE" and SK.receipt(typed("clear", "") + typed("ponytail", "lite") + rest)["status"] == "STARTUP_COMPLETE"
    assert ["2026-12-25T17:01:00.000Z", "code-review", "OK"] in SK.receipt(typed("code-review", "high") + claude(1, "ponytail", "lite") + rest)["all_runs"]
    assert SK.receipt(claude(1, "ponytail", "lite") + rest, since="2026-12-25T17:01:00Z", until="2026-12-25T17:03:00Z")["status"] == "STARTUP_COMPLETE"
    assert SK.receipt(typed("ponytail", "full") + rest)["problems"] == ["FAILED:ponytail"] and SK.receipt(typed("ponytail", "lite", "assistant") + rest)["problems"] == ["NOT_RUN:ponytail"]


def test_found_skill_needs_pin_reading_and_a_measured_gain():
    value = SK.registry()
    ask = lambda **change: SK.disposition({**GOOD, **change}, value)  # noqa: E731
    for change, status, reason in (
            (dict(commit="main"), "UNTRUSTED", "NOT_PINNED_TO_EXACT_BYTES"), (dict(sha256_lf=None), "UNTRUSTED", "NOT_PINNED_TO_EXACT_BYTES"), (dict(license="NOASSERTION"), "UNTRUSTED", "LICENSE_NOT_ACCEPTED"),
            (dict(source_read=False), "UNTRUSTED", "SOURCE_NOT_READ"), (dict(source_read="yes"), "UNTRUSTED", "SOURCE_NOT_READ"), (dict(open_findings=["E004"]), "UNTRUSTED", "OPEN_SECURITY_FINDINGS"),
            (dict(needs=["statsmodels"]), "INCOMPATIBLE", "NEEDS_SOMETHING_THIS_HOST_LACKS"), (dict(covered_by="research_optimization"), "COVERED", "NATIVE_CAPABILITY_EXISTS"),
            (dict(name="find-skills"), "REFUSED", "ALREADY_PINNED_CHANGE_NEEDS_A_NEW_REVIEW"), (dict(name="../x"), "REFUSED", "CANDIDATE_INVALID"), (dict(installs=90_000), "REFUSED", "CANDIDATE_INVALID"),
            (dict(), "REVIEW_ONLY", "NO_MEASURED_COMPARISON"), (dict(evaluation=evaluation(new=0.62)), "REVIEW_ONLY", "NO_MEASURABLE_GAIN"), (dict(evaluation=evaluation(critical=["leak"])), "REVIEW_ONLY", "CRITICAL_REGRESSION"),
            (dict(evaluation=evaluation(new="UNKNOWN")), "REVIEW_ONLY", "UNKNOWN_VALUE"), (dict(evaluation=evaluation(digest="c" * 64)), "REFUSED", "EVALUATION_OF_OTHER_BYTES"),
            (dict(evaluation=dict(evaluation(), champion={})), "REFUSED", "ARM_SCHEMA_INVALID"), (dict(evaluation=evaluation()), "RECOMMENDED_FOR_INDEPENDENT_REVIEW", "PREDECLARED_GAIN_MET")):
        assert ask(**change) == {"status": status, "reason": reason, "installs": False, "adopts": False}, change
    assert SK.disposition([], value)["status"] == "REFUSED"


def test_command_changes_nothing(tmp_path, capsys, monkeypatch):
    found = tmp_path / "c.json"
    found.write_text(json.dumps({**GOOD, "evaluation": evaluation()}))
    before = SK.REGISTRY.read_bytes()
    assert SK.main(["candidate", "--file", str(found)]) == 0 and SK.main(["check", "--skills-dir", str(tmp_path)]) == 1
    assert SK.REGISTRY.read_bytes() == before and [p.name for p in tmp_path.iterdir()] == ["c.json"] and "RECOMMENDED" in capsys.readouterr().out
    source = Path(SK.__file__).read_text(encoding="utf-8")
    assert not any(word in source for word in ("import subprocess", "import urllib", "import socket", "import requests", "write_text", "write_bytes")) and source.count("open(") == 1
    session = tmp_path / "s.jsonl"
    session.write_text("\n".join(json.dumps(line) for line in claude(1, "ponytail", "lite") + claude(2, "spec-kit") + claude(3, "find-skills")))
    assert SK.main(["receipt", "--transcript", str(session)]) == 0 and SK.main(["receipt", "--transcript", str(session), "--since", "today"]) == 1
    session.write_text("{broken")
    assert SK.main(["receipt", "--transcript", str(session)]) == 1 and "INPUT_INVALID" in capsys.readouterr().out
    session.unlink()
    bad = json.loads(before)
    bad["startup_order"].reverse()
    broken = tmp_path / "r.json"
    broken.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="REGISTRY_INVALID"):
        SK.registry(broken)


# ------------------------------------------------------------------ S10-CAP-RECURSIVE-SELF-IMPROVEMENT-01 R012 / R014

def outcomes(*packages, adopted=(), codes=("MISSED", "ADVISORY")):
    """Packages in the order of their merge: each a list of failure codes, proven by one line of proof.md."""
    say = lambda code: {"code": code, "file": "proof.md", "says": f"the words of {code}"}  # noqa: E731
    return {"schema_id": "wp-outcomes-v1", "codes": {c: {"cause": "EXTERNAL" if c == "ADVISORY" else "INTERNAL", "means": "what went wrong"} for c in codes},
            "packages": [{"wp": f"WP-{i}", "pr": i, "failures": [say(c) for c in failed]} for i, failed in enumerate(packages)],
            "adopted": [{"code": c, "adopted_by": by, "known_until": until, "file": "rule.md", "says": "look first"} for c, by, until in adopted]}


def test_package_lessons_need_two_failures_and_a_review(tmp_path, capsys):
    (tmp_path / "proof.md").write_text("Here stand the words of\nMISSED and the words of ADVISORY.")
    (tmp_path / "rule.md").write_text("Always look first.")
    state = lambda value, code="MISSED": next(e for e in SK.lessons(value, tmp_path)["lessons"] if e["code"] == code)  # noqa: E731
    assert state(outcomes(["MISSED", "MISSED"], []))["state"] == "WAITS_FOR_A_SECOND_PACKAGE"  # twice in one package is one package
    two = outcomes(["MISSED"], [], ["MISSED"])
    assert (state(two)["state"], state(two)["packages"], state(two)["rule"]) == ("CANDIDATE_LESSON", ["WP-0", "WP-2"], None)
    assert state(outcomes(["ADVISORY"], ["ADVISORY"], ["ADVISORY"]), "ADVISORY")["state"] == "EXTERNAL_CAUSE_IS_NO_LESSON"
    # Adopted by package 3 on what was known until package 2. Its own row proves nothing against it, a later one does.
    adopted = [("MISSED", "WP-3", "WP-2")]
    assert state(outcomes(["MISSED"], [], ["MISSED"], adopted=adopted))["state"] == "ADOPTED"
    assert state(outcomes(["MISSED"], [], ["MISSED"], ["MISSED"], [], adopted=adopted))["state"] == "ADOPTED"
    back = state(outcomes(["MISSED"], [], ["MISSED"], [], ["MISSED"], adopted=adopted))
    assert (back["state"], back["came_back_in"], back["rule"]) == ("CONTRADICTED", ["WP-4"], "rule.md")
    unproven, empty, outside, no_rule, stranger, more = (json.loads(json.dumps(outcomes(["MISSED"], ["MISSED"], adopted=[("MISSED", "WP-2", "WP-1")]))) for _ in range(6))
    unproven["packages"][0]["failures"][0]["says"] = "words that stand nowhere"
    empty["packages"][0]["failures"][0]["says"] = " "
    outside["packages"][0]["failures"][0]["file"] = "../proof.md"
    (tmp_path.parent / "proof.md").write_text("the words of MISSED")
    no_rule["adopted"][0]["file"] = "missing.md"
    stranger["packages"][1]["failures"][0]["code"] = "NEVER_NAMED"
    more["packages"][0]["skill"] = "install"
    for bad, reason in ((unproven, "EVIDENCE_MISSING"), (empty, "EVIDENCE_MISSING"), (outside, "EVIDENCE_MISSING"), (no_rule, "EVIDENCE_MISSING"), (stranger, "CODE_UNKNOWN"), (more, "OUTCOMES_INVALID"),
                        (outcomes(["MISSED"], [], adopted=[("MISSED", "WP-2", "WP-1")]), "ADOPTED_WITHOUT_TWO_PACKAGES"), (outcomes(["MISSED"], ["MISSED"], adopted=[("MISSED", "WP-2", "WP-0")]), "ADOPTED_WITHOUT_TWO_PACKAGES"),
                        (outcomes(["ADVISORY"], ["ADVISORY"], adopted=[("ADVISORY", "WP-2", "WP-1")]), "OUTCOMES_INVALID"), (outcomes(["MISSED"], ["MISSED"], adopted=[("MISSED", "WP-2", "WP-9")]), "OUTCOMES_INVALID"), (outcomes(), "OUTCOMES_INVALID")):
        with pytest.raises(SK.OutcomesStop, match=reason):
            SK.lessons(bad, tmp_path)
    # The list of this repository: every proof stands where it says, two rules are adopted but did not hold in package 317, and reading changes nothing.
    before = SK.OUTCOMES.read_bytes()
    assert SK.main(["lessons"]) == 0 and SK.OUTCOMES.read_bytes() == before
    told = json.loads(capsys.readouterr().out)
    states = {e["code"]: e["state"] for e in told["lessons"]}
    assert (states["SCOPE_PATH_MISSED"], states["FOCUSED_TESTS_MISSED_IT"], states["HOSTED_ADVISORY"]) == ("CONTRADICTED", "CONTRADICTED", "EXTERNAL_CAUSE_IS_NO_LESSON") and told["changes"] == "NOTHING"
    pulls = [p["pr"] for p in json.loads(before)["packages"]]
    assert pulls == sorted(pulls) and pulls[-1] == 328 and "S10-XL-BROAD-MARKET-RESEARCH-01" not in [p["wp"] for p in json.loads(before)["packages"]]  # no package judges itself
    machine = (ROOT / "docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md").read_text(encoding="utf-8")
    first, freeze = machine.split("## Phase 1 — Startup Read")[1].split("\n## ")[0], machine.split("## Phase 4 — Scoped Implementation")[1].split("\n## ")[0]
    assert "check_skill_registry.py lessons" in first and "wp_outcomes.json" in first and freeze.index("Scope probe, before the first certificate") < freeze.index("Freeze the pair")
    for name in ("VALIDATION_MATRIX.md", "REUSABLE_WP_PROMPT_BLOCKS.md"):
        text = " ".join((ROOT / "docs/ai/codex" / name).read_text(encoding="utf-8").split())
        assert "equivalent exact-head hosted" not in text and "local full suite" in text
    broken = tmp_path / "o.json"
    broken.write_text(json.dumps(unproven))
    assert SK.main(["lessons", "--file", str(broken)]) == 1 and json.loads(capsys.readouterr().out) == {"status": "REFUSED", "reason": "EVIDENCE_MISSING"}


def test_usage_counts_real_runs_and_changes_nothing(tmp_path, capsys):
    folder = tmp_path / "skills"
    for name, about in (("used", "short"), ("idle", "x" * 40), ("ponytail", ">\n  two\n  lines"), ("bare", None)):
        (folder / name).mkdir(parents=True)
        (folder / name / "SKILL.md").write_text(f"---\nname: {name}\n" + (f"description: {about}\nlicense: MIT\n" if about else "") + "---\ndescription: not this one\n")
    said = {"timestamp": "2026-12-25T18:00:00.000Z", "message": {"role": "assistant", "content": [{"type": "text", "text": "I will use the skill idle on SECRET-TEXT"}]}}
    aside = [{**line, "isSidechain": True} for line in claude(5, "idle")]
    write = lambda name, lines, tail="": (tmp_path / name).write_text("\n".join(json.dumps(line) for line in lines) + tail)  # noqa: E731
    write("main.jsonl", claude(1, "used") + claude(2, "used", error=True) + [said] + aside, "\n{broken\n[]\n" + json.dumps({"timestamp": "2026-12-25T18:00:01.000Z", "message": "a text"}) + "\n")
    write("codex.jsonl", codex(3, "used"))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def told(*names):
        assert SK.main(["usage", "--skills-dir", str(folder), "--transcript", *(str(tmp_path / n) for n in names)]) == 0
        out = capsys.readouterr().out
        assert "SECRET" not in out and "jsonl" not in out and str(tmp_path.name) not in out
        return json.loads(out), {s["skill"]: s for s in json.loads(out)["skills"]}
    whole, skills = told("main.jsonl", "codex.jsonl", "main.jsonl")  # a file that is named twice is one session
    assert (whole["sessions"], whole["unreadable_lines"], whole["changes"]) == (2, 3, "NOTHING")
    assert [skills["used"][k] for k in ("runs", "sessions", "failed", "last_day")] == [3, 2, 1, "2026-12-25"] and [skills["idle"][k] for k in ("runs", "last_day")] == [0, None]
    assert [skills[n]["description_characters"] for n in ("used", "idle", "bare")] == [5, 40, 0] and skills["ponytail"]["description_characters"] > 9
    # A subagent counts through its own file, and only there.
    write("agent.jsonl", aside)
    assert told("agent.jsonl")[1]["idle"]["runs"] == 1
    write("agent.jsonl", [*aside, {"timestamp": "2026-12-25T18:00:01.000Z", "message": "a text", "isSidechain": True}])
    odd, skills = told("agent.jsonl")
    assert (odd["unreadable_lines"], skills["idle"]["runs"]) == (1, 1)
    (tmp_path / "agent.jsonl").unlink()
    # Twenty sessions without a run make a candidate, nineteen do not, and a startup skill never becomes one.
    many = [claude(1, "used")] * 20
    assert not any(s["retire_candidate"] for s in SK.usage([b"\n".join(json.dumps(x).encode() for x in m) for m in many[:19]], folder)["skills"])
    late = SK.usage([b"\n".join(json.dumps(x).encode() for x in m) for m in many], folder)
    assert [s["skill"] for s in late["skills"] if s["retire_candidate"]] == ["bare", "idle"] and late["of_candidates"] == 40
    listed = tmp_path / "list.txt"
    listed.write_text(f"{tmp_path / 'main.jsonl'}\n{tmp_path / 'codex.jsonl'}")
    assert SK.main(["usage", "--skills-dir", str(folder), "--transcript", f"@{listed}"]) == 0 and json.loads(capsys.readouterr().out) == whole
    listed.unlink()
    assert SK.main(["usage", "--skills-dir", str(tmp_path / "none"), "--transcript", str(tmp_path / "main.jsonl")]) == 1 and SK.main(["usage", "--skills-dir", str(folder), "--transcript", str(tmp_path / "none")]) == 1
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_the_routing_documents_say_who_merges_and_know_the_last_merge():
    root = Path(SK.__file__).resolve().parents[2]
    flat = lambda name: " ".join((root / name).read_text(encoding="utf-8").split())  # noqa: E731
    rule = "nly the owner merges, or Side27 after its review under the standing delegation of the owner of 2027-01-01; who wrote the change never merges it"
    for name in ("AGENTS.md", "docs/ai/codex/README.md", "docs/ai/codex/WP_EXECUTION_STATE_MACHINE.md"):
        assert rule in flat(name) and "Karl-only merge" not in flat(name), name
    assert any(row.get("pr") == 328 for row in json.loads((root / "docs/ai/codex/wp_outcomes.json").read_text(encoding="utf-8"))["packages"])
