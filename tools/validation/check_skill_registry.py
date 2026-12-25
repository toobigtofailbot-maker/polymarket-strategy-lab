"""The Find Skills step of the startup (S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01): pins of installed skills and a gate for new ones.

  check --skills-dir DIR      every installed skill of docs/ai/codex/skill_registry.json against its pinned bytes
  candidate --file FILE       what one found skill still needs; it is never installed or adopted here

Search results and foreign SKILL.md files are data. The tool reads files only: no network, no install, no update. Exit
codes: 0 done, 1 not usable as it is, 2 usage. The adoption gate is the native one of tools/alpha/evaluate_adaptive_workflow.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

REGISTRY = REPO_ROOT / "docs" / "ai" / "codex" / "skill_registry.json"
ORDER = ["ponytail", "spec-kit", "find-skills"]
LICENSES = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0")
CANDIDATE_KEYS = {"name", "source", "commit", "sha256_lf", "license", "needs", "open_findings", "source_read", "covered_by", "evaluation"}
HOST_HAS = {"Read", "Bash", "python3", "node"}
_NAME, _SOURCE, _COMMIT, _SHA = (re.compile(p) for p in (r"[a-z0-9][a-z0-9-]{0,63}", r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", r"[0-9a-f]{40}", r"[0-9a-f]{64}"))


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


def check(skills_dir: Path, value: dict) -> dict:
    """MISSING and CHANGED both mean: do not claim the step ran; restore the pinned file or record the blocker."""
    out = {}
    for skill in value["installed"]:
        path = Path(skills_dir) / skill["name"] / "SKILL.md"
        out[skill["name"]] = "MISSING" if path.is_symlink() or not path.is_file() else "PINNED" if lf_sha256(path.read_bytes()) == skill["sha256_lf"] else "CHANGED"
    return out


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").add_argument("--skills-dir", type=Path, required=True)
    sub.add_parser("candidate").add_argument("--file", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        value = registry()
        result = {"skills": check(args.skills_dir, value)} if args.command == "check" else disposition(json.loads(args.file.read_text(encoding="utf-8")), value)
    except (OSError, ValueError, KeyError, TypeError):
        result = {"status": "REFUSED", "reason": "INPUT_INVALID"}
    good = set(result["skills"].values()) == {"PINNED"} if "skills" in result else result["status"] == "RECOMMENDED_FOR_INDEPENDENT_REVIEW"
    print(json.dumps(result, sort_keys=True))
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
