"""S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 R001: Find Skills as the third startup step, its pin and the gate for a found skill."""
from __future__ import annotations

import json
from pathlib import Path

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
    for rule in ("skill_registry.json", "untrusted data", "no global install", "never a bare `skills update`", "independent review", "main checkout", "record the blocker"):
        assert rule in third, rule
    value = SK.registry()
    assert value["startup_order"] == ["ponytail", "spec-kit", "find-skills"] and value["search_cli"]["version"] in value["search_cli"]["run_as"]
    assert all(c["disposition"] in ("COVERED", "REJECTED", "IDEA_ADAPTED") and c["reason"] and len(c["blob"]) == 40 for c in value["reviewed_candidates"])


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
    assert not any(word in source for word in ("import subprocess", "import urllib", "import socket", "import requests", "write_text", "write_bytes"))
    bad = json.loads(before)
    bad["startup_order"].reverse()
    broken = tmp_path / "r.json"
    broken.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="REGISTRY_INVALID"):
        SK.registry(broken)
