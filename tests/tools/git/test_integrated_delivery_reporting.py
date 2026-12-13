"""S10-CAP-INTEGRATED-RESEARCH-QUAL-01 R001: the permanent delivery policy and truthful evidence reporting.

Runs the real guard and the real posted verifier. GitHub is replaced at its one fetch function; nothing is sent.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tools.git import posted_pr_evidence_verifier as V
from tools.git import pr_evidence_consistency_guard as G

ROOT = Path(__file__).resolve().parents[3]
HEAD, OTHER = "1f" * 20, "2e" * 20
DORMANT = """Workflow network: USED for the Remote Main Sync Gate, git push, PR publication and hosted CI
Actual runtime/product/provider/account network effects: NONE
Network-capable code: DORMANT; the merged provider lane needs a separate one-use owner grant
Network authority: NONE_GRANTED"""
AUTHORIZED = """Workflow network: USED for git push and PR publication
Actual runtime/product/provider/account network effects: OCCURRED; evidence: sealed receipt real:sha256:0a1b
Network-capable code: ACTIVATED once, then consumed
Network authority: OWNER_GRANT grant-2026-12, one use"""
MARKER = V.CURRENT_FINAL_MARKER


def _body(network=DORMANT, head=HEAD, extra=""):
    return f"""## Package
Head commit: {head}
Changed files: 18
{network}
Guard input source: copied from posted GitHub PR body
PR evidence consistency guard: PASS
Checked categories: A, B
exit 0
Posted GitHub evidence verifier: PASS; exit 0
Follow-up correction required: NO
Ready for review: YES
{extra}"""


def _verify(monkeypatch, body, comments=(), live_head=HEAD, fetch=None, **flags):
    def answer(url, timeout):
        if fetch is not None and "/comments" in url:
            raise fetch
        return list(comments) if "/comments" in url else {"html_url": "u", "head": {"sha": live_head}, "body": body}
    monkeypatch.setattr(V, "_fetch_json", answer)
    strict = dict(require_guard_result=True, require_ready_yes=True, require_standard_network_wording=True,
                  forbid_placeholder_evidence=True, forbid_inline_test_counts=True, require_guard_input_source=True,
                  require_file_count=True, expected_file_count=18, require_posted_verifier_pass=True,
                  require_follow_up_classification=True)
    return V.verify(V.VerifierArgs(repo="o/r", pr=1, expected_head=HEAD, **{**strict, **flags}))


def _comment(body):
    return {"html_url": "c", "body": body, "created_at": "2026-12-12T00:00:00Z", "updated_at": "2026-12-12T00:00:00Z"}


def _guard(tmp_path, body, comment=None):
    path = tmp_path / "body.md"
    path.write_text(body, encoding="utf-8")
    argv = ["--pr-body", str(path), "--expected-head", HEAD, "--require-standard-network-wording", "--require-ready-yes"]
    if comment is not None:
        final = tmp_path / "comment.md"
        final.write_text(comment, encoding="utf-8")
        argv += ["--final-comment", str(final)]
    return G.main(argv)


def test_integrated_delivery_governance(monkeypatch, tmp_path, capsys):
    # A valid live head and body with zero comments passes, with every body check still on.
    good = _verify(monkeypatch, _body())
    assert (good.status, good.exit_code, good.errors) == ("PASS", 0, [])
    assert {"F:guard_result", "G:ready_status", "H:network_wording", "J:guard_input_source", "M:posted_verifier_pass",
            "N:follow_up_classification", "O:file_count"} <= set(good.checked_categories)
    # The same evidence stays valid beside an unrelated comment or an agreeing final comment.
    assert _verify(monkeypatch, _body(), [_comment("thanks")]).exit_code == 0
    assert _verify(monkeypatch, _body(), [_comment(MARKER + "\n" + _body())]).exit_code == 0
    # Both honest network forms and the historical sentence pass; the truth of an effect needs evidence and a grant.
    for network in (DORMANT, AUTHORIZED, G.STANDARD_NETWORK_WORDING):
        assert _verify(monkeypatch, _body(network)).exit_code == 0, network
        assert _guard(tmp_path, _body(network)) == 0, network

    # Live state: each single defect fails, and a fetch failure is not an empty comment list.
    for label, result, code in (
            ("live head moved", _verify(monkeypatch, _body(), live_head=OTHER), "[B] Live PR head"),
            ("live head missing", _verify(monkeypatch, _body(), live_head=""), "[B] Live PR head"),
            ("body names another head", _verify(monkeypatch, _body(head=OTHER)), "[B] PR body does not contain expected"),
            ("empty body", _verify(monkeypatch, ""), "[B] PR body is empty"),
            ("no ready line", _verify(monkeypatch, _body().replace("review: YES", "review: NO")), "[B]"),
            ("no guard result", _verify(monkeypatch, _body().replace("Checked categories", "Seen")), "[B]"),
            ("wrong file count", _verify(monkeypatch, _body().replace("files: 18", "files: 17")), "[O]"),
            ("no file count", _verify(monkeypatch, _body().replace("Changed files", "Files")), "[O]"),
            ("no verifier result", _verify(monkeypatch, _body().replace("verifier: PASS", "verifier: RAN")), "[M]"),
            ("no follow-up line", _verify(monkeypatch, _body().replace("Follow-up", "Next")), "[N]"),
            ("placeholder", _verify(monkeypatch, _body(extra="TBD")), "[B]"),
            ("explicit legacy marker mode", _verify(monkeypatch, _body(), require_current_final_marker=True), "[D]"),
            ("stale final comment", _verify(monkeypatch, _body(), [_comment(MARKER + _body(head=OTHER))]), "[E]"),
            ("final comment says NO", _verify(monkeypatch, _body(), [
                _comment(MARKER + _body().replace("review: YES", "review: NO"))]), "[G]")):
        assert result.exit_code == 1 and any(e.startswith(code) for e in result.errors), (label, result.errors)
    failed = _verify(monkeypatch, _body(), fetch=RuntimeError("GitHub API network error: reset"))
    assert failed.exit_code == 3 and "C:comments_fetch" not in failed.checked_categories

    # Network and authority: every false or incomplete declaration is refused by both tools.
    def change(text, old, new):
        assert text.count(old) == 1, old
        return text.replace(old, new)
    matrix = {
        "missing field": change(DORMANT, "Network authority: NONE_GRANTED", ""),
        "repeated field": DORMANT + "\nNetwork authority: NONE_GRANTED",
        "unknown state": change(DORMANT, "DORMANT;", "HARMLESS;"),
        "empty state": change(DORMANT, "effects: NONE", "effects:"),
        "blanket claim": DORMANT + "\nNo network was used.",
        "hidden workflow traffic": change(DORMANT, "USED for", "NONE, except"),
        "effect without evidence": change(AUTHORIZED, "; evidence: sealed receipt real:sha256:0a1b", ""),
        "effect without grant": change(AUTHORIZED, "OWNER_GRANT grant-2026-12, one use", "NONE_GRANTED"),
        "grant without reference": change(AUTHORIZED, "OWNER_GRANT grant-2026-12, one use", "OWNER_GRANT"),
        "effect from dormant code": change(AUTHORIZED, "ACTIVATED once, then consumed", "DORMANT"),
        "activated without effect": change(DORMANT, "DORMANT;", "ACTIVATED;"),
        "legacy sentence beside capable code": DORMANT + "\n" + G.STANDARD_NETWORK_WORDING,
        "legacy blanket claim": "No network was used.",
        "nothing": "",
    }
    for label, network in matrix.items():
        assert _guard(tmp_path, _body(network)) == 1, label
        result = _verify(monkeypatch, _body(network))
        assert result.exit_code == 1 and any("network wording" in e for e in result.errors), label
    assert _guard(tmp_path, _body(), _body()) == 0
    assert _guard(tmp_path, _body(), _body(AUTHORIZED)) == 1  # the two surfaces disagree about what happened
    capsys.readouterr()

    # Mandatory startup guidance carries the policy; the tools above are what enforce it.
    startup = (ROOT / "docs/ai/codex/README.md").read_text(encoding="utf-8")
    assert startup.index("First actual skill: **Ponytail LITE**") < startup.index("Permanent Delivery Policy")
    for rule in ("SIDE27_[WP_ID]_CC_RETURN.zip", "DIRECTORIES.txt", "one branch, one PR, one combined final",
                 "only the owner merges", "Final comments are optional"):
        assert rule in startup, rule
    assert "post the required final report comment" not in startup
    discipline = (ROOT / "docs/ai/codex/PR_EVIDENCE_REPORTING_DISCIPLINE.md").read_text(encoding="utf-8")
    example = discipline.split("Example of a dormant path:")[1].split("```")[1]
    assert G.network_declaration(example)[1] == [] and all(f"`{name}:`" in discipline for name in G.NETWORK_FIELDS)
    with pytest.raises(SystemExit):
        V.main(["--repo", "o/r", "--pr", "1", "--allow-anything"])
