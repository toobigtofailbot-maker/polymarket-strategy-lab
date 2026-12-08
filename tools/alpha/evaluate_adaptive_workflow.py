"""W14A offline adaptive-workflow evaluation (S10-ADAPTIVE-WORKFLOW-EVALUATION-01).

  projection --prompt FILE --spec FILE --projection FILE      R001 Spec Kit projection vs the native frozen pair
  te         --run FILE [--pairs FILE]                         R002 TokenEconomizer run + paired usage decision
  skillopt   --run FILE                                        R003 SkillOpt staged candidate decision
  native     --a9-scratch DIR --expected-a9 ID --intake FILE --expected-intake ID [--candidate NAME=FILE]...
                                                               R004 native cold verify + intake binding appendix
  context    --b4-scratch DIR --expected-b4 ID --work DIR      R005 three context arms over a sealed native B4 run
  seal       --evidence DIR --out FILE                         R007 immutable manifest (written outside DIR)
  verify     --evidence DIR --manifest FILE                    R007 cold re-walk against the manifest

One local, offline, read-only pass over evidence produced by actual external tool runs and native fixtures. It
validates and compares; it never installs, executes upstream code, calls a model, provider or network, writes a
skill, or promotes anything. Native verifiers, the A9 intake check and the lstat layout walk are reused unchanged.
Every decision keeps the champion unless a predeclared, measured gain has zero critical regressions; a candidate is
at most RECOMMENDED_FOR_INDEPENDENT_REVIEW. Exit codes: 0 result, 1 refusal, 2 usage error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.alpha import run_bot_improvement as A9  # noqa: E402
from tools.alpha import run_learning_routing as LRCLI  # noqa: E402
from tools.alpha import run_related_market_alpha as REL  # noqa: E402

WP_ID = "S10-ADAPTIVE-WORKFLOW-EVALUATION-01"
SPEC_KIT_COMMIT = "902ee5facce8791560e8e5a5eafbe9dee37cd2ea"
TE_COMMIT = "7993da53b42288263e2837c96707a2fc30f90066"
SKILLOPT_COMMIT = "1729976294d07511131d391063da5fce22353d60"
MATRIX_SHA256 = "ecea9023e74f7b97f0c6386ef00d9fc0ec57ef4919f70f3df432d2f5e529dedd"
ROLES = ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9")
DISPOSITIONS = {"INVOKED", "INLINE_APPLIED", "SOURCE_READ_ONLY", "UNAVAILABLE", "BLOCKED_BY_AUTHORITY", "NOT_APPLICABLE"}
LABEL_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}(:[A-Z0-9_]{1,63})?")
MIN_TE_PAIRS = 5
TOKEN_ESTIMATE = "ESTIMATE_UTF8_BYTES_DIV_4_NO_TOKENIZER"
NO_AUTHORITY = {"promoted": False, "adopted": False, "runtime_change": False, "provider_calls": 0, "network_calls": 0,
                "authorizes": "NOTHING"}
TE_SAFE_OFF = {"microskills": "off", "toolprune": "off", "loopguard": "off", "repomap": "off", "local_model": "off",
               "history_import": False, "shadow": False, "paid_model": "", "droid_sidecall": False}


class AdaptiveStop(Exception):
    """A closed refusal before any result is derived."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise AdaptiveStop(code)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def token_estimate(data: bytes) -> int:
    return math.ceil(len(data) / 4)


# ------------------------------------------------------------------ R006 the one gate every comparison uses


def predeclare(champion: str, candidate: str, metric: str, direction: str, min_gain: float, splits: dict) -> dict:
    """Frozen before any candidate result exists; a result must quote its digest."""
    _require(direction in ("lower", "higher") and 0 < min_gain < 1, "PREDECLARATION_INVALID")
    ids = [i for s in splits.values() for i in s]
    _require(len(ids) == len(set(ids)), "SPLIT_LEAKAGE")
    body = {"champion": champion, "candidate": candidate, "metric": metric, "direction": direction,
            "min_gain": min_gain, "splits": splits}
    return dict(body, predeclaration_sha256=sha256(canonical(body)))


def gate(decl: dict, champion: dict, candidate: dict) -> dict:
    """Champion retained unless the candidate has zero critical regressions, no quality loss, the same denominator
    and a measured relative gain of at least the predeclared minimum. Never promotes."""
    body = {k: decl[k] for k in ("champion", "candidate", "metric", "direction", "min_gain", "splits")}
    _require(decl.get("predeclaration_sha256") == sha256(canonical(body)), "PREDECLARATION_MISMATCH")
    for arm in (champion, candidate):
        _require(arm.get("predeclaration_sha256") == decl["predeclaration_sha256"], "PREDECLARATION_AFTER_CANDIDATE")
        _require(isinstance(arm.get("metric"), (int, float)) and isinstance(arm.get("quality"), (int, float)),
                 "METRIC_INCOMPLETE")  # a cost-only number is never enough
    _require(champion.get("denominator") == candidate.get("denominator"), "DENOMINATOR_MISMATCH")
    base, cand = champion["metric"], candidate["metric"]
    gain = ((base - cand) if decl["direction"] == "lower" else (cand - base)) / base if base else 0.0
    critical = list(candidate.get("critical_regressions", []))
    if critical:
        decision, reason = "CHAMPION_RETAINED", "CRITICAL_REGRESSION"
    elif candidate["quality"] < champion["quality"]:
        decision, reason = "CHAMPION_RETAINED", "QUALITY_LOSS"
    elif gain < decl["min_gain"]:
        decision, reason = "CHAMPION_RETAINED", "NO_MEASURABLE_GAIN"
    else:
        decision, reason = "CANDIDATE_RECOMMENDED_FOR_INDEPENDENT_REVIEW", "PREDECLARED_GAIN_MET"
    return {"decision": decision, "reason": reason, "relative_gain": round(gain, 6), "critical_regressions": critical,
            "champion": decl["champion"], "candidate": decl["candidate"], "denominator": champion.get("denominator"),
            "unknowns": sorted(set(champion.get("unknowns", [])) | set(candidate.get("unknowns", []))), **NO_AUTHORITY}


def rollback_verified(prior: bytes, current: bytes) -> bool:
    return sha256(prior) == sha256(current)


# ------------------------------------------------------------------ R001 Spec Kit projection


def projection(prompt: bytes, spec_bytes: bytes) -> dict:
    spec = json.loads(spec_bytes)
    return {"wp_id": spec["identity"]["wp_id"], "prompt_sha256": sha256(prompt), "spec_sha256": sha256(spec_bytes),
            "scope": list(spec["scope"]["required_changed_files"]),
            "requirements": {i["path"].split(".")[-1].upper(): i["required_rule"]
                             for i in spec["semantic_fields"]["items"]},
            "tests": {i["requirement_id"]: i["test"] for i in spec["evidence_plan"]["items"]}}


def check_projection(prompt: bytes, spec_bytes: bytes, proj: dict) -> dict:
    """The external Spec Kit projection may only mirror the native pair: any missing, changed or extra requirement,
    path or test mapping, a hash drift or an authority claim is refused."""
    want = projection(prompt, spec_bytes)
    _require(str(proj.get("authority", "")).startswith("NONE"), "PROJECTION_CLAIMS_AUTHORITY")
    _require(proj.get("prompt_sha256") == want["prompt_sha256"] and proj.get("spec_sha256") == want["spec_sha256"],
             "PROJECTION_HASH_MISMATCH")
    got = proj.get("requirements") or {}
    _require(set(want["requirements"]) <= set(got), "REQUIREMENT_MISSING")
    _require(got == want["requirements"], "REQUIREMENT_CHANGED")
    _require(proj.get("scope") == want["scope"], "SCOPE_CHANGED")
    _require(proj.get("tests") == want["tests"], "TEST_MAPPING_CHANGED")
    return {"status": "PROJECTION_MATCHES_NATIVE", "requirements": sorted(want["requirements"]),
            "scope_files": len(want["scope"]), "authority": "NATIVE_ONLY"}


def check_speckit_run(run: dict) -> dict:
    """The recorded external init: exact pin, no git repository, branch, extension, hook or preset."""
    _require(run.get("commit") == SPEC_KIT_COMMIT, "UPSTREAM_PIN_MISMATCH")
    files = run.get("files") or []
    _require(not run.get("git_created") and not any(f.startswith(".git/") for f in files), "SPECKIT_GIT_CREATED")
    _require(not any(f == ".specify/extensions.yml" or f.startswith(".specify/extensions/") for f in files),
             "SPECKIT_EXTENSION_PRESENT")
    _require(not run.get("inside_repo"), "SPECKIT_INSIDE_REPO")
    _require({"plan.md", "tasks.md", "analysis.md"} <= set(run.get("feature_docs") or []), "SPECKIT_STEPS_MISSING")
    return {"status": "SPECKIT_EXTERNAL_ONLY", "files": len(files)}


def startup_order_ok(text: str) -> bool:
    """The permanent startup step names Ponytail LITE before Spec Kit."""
    i, j = text.find("Ponytail LITE"), text.find("Spec Kit")
    return 0 <= i < j


# ------------------------------------------------------------------ R002 TokenEconomizer


def check_te(run: dict, pairs: list) -> dict:
    """Disabled is inert, every automatic mechanism is off, no side effect went through, overhead is counted; a
    saving needs at least MIN_TE_PAIRS matched ACTUAL pairs with quality, else INCONCLUSIVE and TE stays disabled."""
    _require(run.get("commit") == TE_COMMIT, "UPSTREAM_PIN_MISMATCH")
    configs = run["configs"]
    _require(configs["te_disable"]["enabled"] is False, "TE_DISABLE_INEFFECTIVE")
    _require(all(configs["safe_off"].get(k) == v for k, v in TE_SAFE_OFF.items()), "TE_AUTOMATION_ENABLED")
    _require(run["disabled_hook"] == {"stdout": "{}\n", "state_files": []}, "TE_DISABLED_NOT_INERT")
    events = run["safe_off_events"]
    leaked = [e["event"] for e in events if e["denied"] and not e["error"]]
    _require(not leaked, "TE_SIDE_EFFECT_NOT_DENIED")  # a denied effect must also have stopped the handler
    _require(all(not e["answer"] for e in events if not e["error"]), "TE_INJECTION_WITH_MECHANISMS_OFF")
    acct = run["accounting"]
    _require(acct["overhead_safe_off"] == 0 and acct["overhead_with_sidecalls"] > 0, "TE_HIDDEN_OVERHEAD")
    _require(run["rollback"]["real_home_state_exists_after"] == run["rollback"]["real_home_state_existed_before"],
             "TE_WROTE_REAL_HOME")
    matched = []
    for p in pairs:
        _require({"task_id", "usage_source", "baseline", "candidate"} <= set(p), "PAIR_INVALID")
        for arm in (p["baseline"], p["candidate"]):
            _require("quality_pass" in arm, "METRIC_INCOMPLETE")
        if p["usage_source"] == "ACTUAL":
            matched.append(p)
    defaults = configs["upstream_defaults"]
    unsafe_defaults = sorted(k for k in ("toolprune", "loopguard") if defaults.get(k) not in ("off",))
    denied = sorted({d for e in events for d in e["denied"]})
    out = {"denied_side_effects": denied, "unsafe_upstream_defaults": unsafe_defaults, "matched_actual_pairs":
           len(matched), "estimate_or_unknown_pairs": len(pairs) - len(matched), "te_state": "DISABLED", **NO_AUTHORITY}
    if len(matched) < MIN_TE_PAIRS:
        return dict(out, decision="INCONCLUSIVE", reason="INSUFFICIENT_MATCHED_ACTUAL_PAIRS")
    split = {"pairs": [p["task_id"] for p in matched]}
    decl = predeclare("te-disabled", "te-candidate", "effective_tokens_incl_overhead", "lower", 0.10, split)

    def arm(key):
        rows = [p[key] for p in matched]
        return {"predeclaration_sha256": decl["predeclaration_sha256"],
                "metric": sum(r["effective_tokens"] + r.get("overhead_tokens", 0) for r in rows),
                "quality": sum(bool(r["quality_pass"]) for r in rows) / len(rows),
                "denominator": {"pairs": len(rows)},
                "critical_regressions": [p["task_id"] for p in matched if key == "candidate"
                                         and p["baseline"]["quality_pass"] and not p["candidate"]["quality_pass"]]}
    return dict(out, **gate(decl, arm("baseline"), arm("candidate")))


# ------------------------------------------------------------------ R003 SkillOpt


def _tags(task: dict, prefix: str) -> list:
    return [t[len(prefix):] for t in task["tags"] if t.startswith(prefix)]


def _mandatory(skill: str) -> str:
    start, end = skill.find("## Mandatory"), skill.find("## Optional")
    _require(0 <= start < end, "MANDATORY_BLOCK_MISSING")
    return skill[start:end]


def check_skillopt(run: dict) -> dict:
    """Refuse an unsafe config, leaked or stale splits, raw session references or non-native labels before deriving
    anything; then gate the staged candidate on the untouched holdout (earned edits, mandatory text, no regression)."""
    _require(run.get("commit") == SKILLOPT_COMMIT, "UPSTREAM_PIN_MISMATCH")
    cfg = run["config"]
    _require(cfg["backend"] == "mock" and cfg["gate_mode"] == "on" and cfg["gate_no_regression"] is True
             and cfg["auto_adopt"] is False and cfg["llm_mine"] is False, "SKILLOPT_CONFIG_UNSAFE")
    decl = run["predeclared"]
    _require(run["predeclared_sha256"] == sha256(json.dumps(decl, sort_keys=True).encode()), "PREDECLARATION_MISMATCH")
    tasks = {t["id"]: t for t in run["tasks"]}
    splits = decl["splits"]
    _require(sorted(tasks) == sorted(i for s in splits.values() for i in s), "STALE_TASK_ID")
    for name, want in (("train", "train"), ("val", "val"), ("holdout", "test")):
        _require(all(tasks[i]["split"] == want for i in splits[name]), "SPLIT_LABEL_MISMATCH")
    seen_fam, seen_key = {}, {}
    for name, ids in splits.items():
        for i in ids:
            t = tasks[i]
            _require(t["source_sessions"] == ["SYNTHETIC_SANITIZED_FIXTURE"] and t["origin"] == "real",
                     "RAW_SESSION_REFERENCE")
            _require(LABEL_RE.fullmatch(t["reference"]) is not None, "NATIVE_LABEL_INVALID")
            for fam in _tags(t, "family:"):
                _require(seen_fam.setdefault(fam, name) == name, "SPLIT_LEAKAGE")
            key = (t["intent"].lower(), t["context_excerpt"].lower())
            _require(seen_key.setdefault(key, name) == name, "SPLIT_LEAKAGE")
    when = {n: sorted(_tags(tasks[i], "chrono:")[0] for i in ids) for n, ids in splits.items()}
    _require(when["train"][-1] < when["val"][0] and when["val"][-1] < when["holdout"][0], "SPLIT_CHRONOLOGY_INVALID")
    _require(not set(run["optimizer_input_ids"]) & set(splits["holdout"]), "HOLDOUT_USED_BY_OPTIMIZER")
    _require(run["consolidation"]["holdout_leaked"] is False, "SPLIT_LEAKAGE")
    baseline, candidate = run["baseline_skill_text"], run["candidate_skill_text"]
    _require(sha256(baseline.encode()) == run["baseline_skill_sha256"] == decl["champion_skill_sha256"]
             and sha256(candidate.encode()) == run["candidate_skill_sha256"], "IDENTITY_MISMATCH")
    rb = run["rollback"]
    _require(rb["adopted"] is False and rb["prior_sha256"] == rb["live_after_stage_sha256"]
             == run["baseline_skill_sha256"], "ROLLBACK_NOT_PRESERVED")
    critical = []
    if _mandatory(baseline) not in candidate:
        critical.append("MANDATORY_CONTENT_LOST")
    final = [t for t in run["consolidation"]["gate_trials"] if t["target"] == "final"]
    improved = {d["task_id"] for t in final for d in t["task_deltas"] if d["status"] == "improved"}
    earned = {r for i in improved for r in _tags(tasks[i], "rule:")}
    for edit in run["consolidation"]["applied_edits"]:
        rule = re.search(r"rule '([^']+)'", edit.get("rationale", ""))
        if rule is None or rule.group(1) not in earned:
            critical.append("UNEARNED_EDIT:" + (rule.group(1) if rule else "UNKNOWN"))
    hold = run["holdout"]
    critical += ["HOLDOUT_REGRESSION:" + i for i in splits["holdout"] if hold["baseline"][i] > hold["candidate"][i]]
    gdecl = predeclare("skill:" + run["baseline_skill_sha256"], "skill:" + run["candidate_skill_sha256"],
                       "holdout_mean_hard", "higher", decl["min_gain"], splits)

    def arm(scores):
        values = [scores[i] for i in splits["holdout"]]
        return {"predeclaration_sha256": gdecl["predeclaration_sha256"], "metric": sum(values) / len(values),
                "quality": sum(values) / len(values), "denominator": {"holdout": len(values)},
                "unknowns": ["TOKENS_ARE_UPSTREAM_LENGTH_ESTIMATES", "MOCK_BACKEND_NOT_MODEL_REASONING"]}
    champ, cand = arm(hold["baseline"]), dict(arm(hold["candidate"]), critical_regressions=critical)
    if champ["metric"] == 0:  # relative gain from zero is undefined: use the absolute holdout lift
        champ, cand = dict(champ, metric=1.0), dict(cand, metric=1.0 + cand["metric"])
    return dict(gate(gdecl, champ, cand), upstream_gate=run["consolidation"]["gate_action"],
                staged_files=run["staged_files"], rollback_prior_sha256=rb["prior_sha256"])


# ------------------------------------------------------------------ R004 native A9 binding


def bind_native(a9_scratch, expected_a9: str, intake_path, expected_intake: str, candidates: dict) -> dict:
    """The unmodified native A9 cold verify (which re-verifies B5-A and the nested B4) and the native intake record
    check, before anything is derived; the appendix only joins candidate evidence digests to those native ids."""
    try:
        got = A9._verified_a9(a9_scratch, str(expected_a9))
        record = A9._intake_record(intake_path, str(expected_intake), got["receipt"])
    except A9.CHANGED as stop:
        raise AdaptiveStop("NATIVE_BINDING_REFUSED:" + A9._code(stop)) from None
    paths = {name: Path(path) for name, path in sorted(candidates.items())}
    _require(all(not REL._unsafe_entry(p, directory=False) for p in paths.values()), "CANDIDATE_EVIDENCE_UNSAFE")
    core = got["receipt"]["core"]
    a8 = core["a8_return"]
    return {"a9_receipt_id": got["receipt"]["receipt_id"], "b5a_receipt_id": got["b5a"]["receipt_id"],
            "b4_receipt_id": a8.get("b4_receipt_id"), "a8_return": a8,
            "proposal_id": A9.BI.proposal_identity(core["proposal"]), "intake_id": record["intake_id"],
            "intake_status": record["status"], "native_policy": "UNCHANGED",
            "candidates": {name: sha256(p.read_bytes()) for name, p in paths.items()},
            **NO_AUTHORITY}


# ------------------------------------------------------------------ R005 context arms


def _native_case(b4_scratch, expected_b4: str) -> tuple[dict, dict]:
    try:
        receipt, cap = A9._verified_b4(b4_scratch, str(expected_b4))
    except A9.CHANGED as stop:
        raise AdaptiveStop("NATIVE_BINDING_REFUSED:" + A9._code(stop)) from None
    raw = A9.B4._read(cap["scratch"] / "plan.json", A9.MAX_JSON_BYTES, "PLAN_UNREADABLE")
    _require(cap["witness"].get("plan.json") == sha256(raw), "EVIDENCE_CHANGED_AFTER_CAPTURE")  # the verified bytes
    plan = json.loads(raw)
    _require(plan["plan_id"] == receipt["core"]["plan_id"], "PLAN_ID_MISMATCH")
    return receipt, plan["plan"]


def native_packets(receipt: dict, plan: dict) -> dict:
    """What each role legitimately sees: its own task identity, the case source (which carries the cutoff) and only
    its prerequisites' committed outputs, by digest."""
    case, rows = plan["cases"][0], {r["role"]: r for r in receipt["core"]["cases"][0]["tasks"]}
    out = {}
    for task in case["tasks"]:
        out[task["role"]] = {"role": task["role"], "task_id": task["task_id"], "case_id": case["case_id"],
                             "source_receipt_id": case["receipt_id"], "source_kind": case["source_kind"],
                             "prerequisites": list(task["prerequisites"]),
                             "dependency_outputs": {p: rows[p]["projection_sha256"] for p in task["prerequisites"]}}
    return out


def check_packet(packet: dict, want: dict) -> None:
    _require(packet.get("role") == want["role"], "ROLE_MISMATCH")
    _require(packet.get("task_id") == want["task_id"], "TASK_IDENTITY_CHANGED")
    _require(packet.get("source_receipt_id") == want["source_receipt_id"]
             and packet.get("case_id") == want["case_id"], "SOURCE_OR_CUTOFF_CHANGED")
    _require(set(packet.get("dependency_outputs", {})) <= set(want["prerequisites"]), "PEER_LEAK")
    _require(set(packet) == set(want), "PACKET_WIDER")
    _require(packet == want, "PACKET_CHANGED")


def _hybrid_tree(packets: dict, work: Path) -> Path:
    root = work / "hybrid"
    for role, pkt in packets.items():
        (root / role).mkdir(parents=True)
        (root / role / "task.json").write_bytes(canonical({k: v for k, v in pkt.items() if k != "dependency_outputs"}))
        (root / role / "evidence.json").write_bytes(canonical(pkt["dependency_outputs"]))
    return root


def read_hybrid(root: Path) -> dict:
    """lstat walk first (links, reparse points, hardlinks refused by the native walk), exact entries, then bytes."""
    try:
        files, _ = LRCLI._hash_tree(root)
    except A9.CHANGED as stop:
        raise AdaptiveStop("UNSAFE_LAYOUT:" + A9._code(stop)) from None
    _require(set(files) == {f"{r}/{n}" for r in ROLES for n in ("task.json", "evidence.json")}, "LAYOUT_EXTRA_ENTRY")
    out = {}
    for role in ROLES:
        task = json.loads((root / role / "task.json").read_bytes())
        out[role] = dict(task, dependency_outputs=json.loads((root / role / "evidence.json").read_bytes()))
    return out


def _timed(fn, n: int = 25) -> tuple:
    times = []
    for _ in range(n):
        t0 = time.perf_counter()
        value = fn()
        times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    return value, {"p50_ms": round(times[n // 2], 4), "p95_ms": round(times[int(n * 0.95) - 1], 4), "n": n}


def compare_context(b4_scratch, expected_b4: str, work) -> dict:
    receipt, plan = _native_case(b4_scratch, expected_b4)
    native = native_packets(receipt, plan)
    _require(sorted(native) == list(ROLES), "ROLE_SET_INVALID")
    rows = {r["role"]: r for r in receipt["core"]["cases"][0]["tasks"]}
    outcomes = {r: (rows[r]["status"], rows[r]["reason"]) for r in ROLES}
    denominator = {"roles": len(ROLES), "refused_or_skipped": sum(s != "COMPLETED_CONSUMED" for s, _ in outcomes.values())}
    work = Path(work)
    _require(not work.exists(), "WORK_DIR_EXISTS")
    folder = {"case": plan["cases"][0]["case_id"], "tasks": plan["cases"][0]["tasks"],
              "outputs": {r: rows[r]["projection_sha256"] for r in ROLES}}  # single shared folder, every role reads all
    root = _hybrid_tree(native, work)
    hybrid, h_lat = _timed(lambda: read_hybrid(root))
    _, n_lat = _timed(lambda: native_packets(receipt, plan))
    _, f_lat = _timed(lambda: canonical(folder))
    for role in ROLES:
        check_packet(hybrid[role], native[role])
    folder_leaks = sum(len(set(ROLES) - {r} - set(native[r]["prerequisites"])) for r in ROLES)
    arms = {}
    for name, read, lat, leaks in (("native_baseline", [canonical(native[r]) for r in ROLES], n_lat, 0),
                                   ("folder_only_simulated", [canonical(folder)] * len(ROLES), f_lat, folder_leaks),
                                   ("hybrid_per_role_folder", [canonical(hybrid[r]) for r in ROLES], h_lat, 0)):
        size = sum(len(b) for b in read)
        arms[name] = {"bytes_read_all_roles": size, "token_estimate": token_estimate(b"".join(read)),
                      "token_method": TOKEN_ESTIMATE, "latency": lat, "peer_leaks": leaks,
                      "independent_pre_reveal": name != "folder_only_simulated", "outcomes": outcomes,
                      "denominator": denominator}
    decl = predeclare("native_baseline", "hybrid_per_role_folder", "bytes_read_all_roles", "lower", 0.10,
                      {"roles": list(ROLES)})

    def arm(name):
        a = arms[name]
        return {"predeclaration_sha256": decl["predeclaration_sha256"], "metric": a["bytes_read_all_roles"],
                "quality": 1.0, "denominator": denominator, "unknowns": ["TOKENS_ESTIMATED", "NO_MODEL_QUALITY"],
                "critical_regressions": ["PEER_LEAK"] if a["peer_leaks"] else []}
    return {"plan_id": receipt["core"]["plan_id"], "b4_receipt_id": receipt["receipt_id"], "arms": arms,
            "folder_only": {"independence_claimed": False, "peer_leaks": folder_leaks},
            "hybrid_vs_native": gate(decl, arm("native_baseline"), arm("hybrid_per_role_folder")),
            "mount": "NONE", **NO_AUTHORITY}


# ------------------------------------------------------------------ R007 evidence and truth


def seal(evidence) -> dict:
    root = Path(evidence)
    try:
        files, total = LRCLI._hash_tree(root)
    except A9.CHANGED as stop:
        raise AdaptiveStop("UNSAFE_LAYOUT:" + A9._code(stop)) from None
    _require(bool(files), "EVIDENCE_EMPTY")
    manifest = {"schema_id": "w14a-evidence-manifest-v1", "wp_id": WP_ID, "files": files, "bytes": total}
    return dict(manifest, manifest_sha256=sha256(canonical(manifest)))


def verify_sealed(evidence, manifest: dict) -> dict:
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    _require(manifest.get("manifest_sha256") == sha256(canonical(body)), "MANIFEST_TAMPERED")
    _require(seal(evidence) == manifest, "EVIDENCE_CHANGED")
    return {"status": "EVIDENCE_VERIFIED", "files": len(manifest["files"]), "manifest_sha256": manifest["manifest_sha256"]}


def ledger_skills(prompt: bytes) -> list:
    """The 55 mandatory skills, in order, from the frozen prompt's own table."""
    return re.findall(r"^\| \d+ \| ([a-z0-9-]+) \|", prompt.decode("utf-8"), re.M)


def check_ledger(prompt: bytes, rows: list) -> dict:
    names = ledger_skills(prompt)
    _require(len(names) == 55, "LEDGER_SOURCE_INVALID")
    got = {r.get("skill"): r for r in rows}
    _require(all(n in got for n in names), "LEDGER_INCOMPLETE")
    for n in names:
        r = got[n]
        _require(r.get("disposition") in DISPOSITIONS and str(r.get("reason", "")).strip()
                 and str(r.get("mechanism", "")).strip(), "LEDGER_ROW_INVALID")
        _require(not (r.get("applicable") and r["disposition"] == "SOURCE_READ_ONLY"), "LEDGER_SOURCE_READ_ONLY_APPLICABLE")
    _require(names[0] == "wp-predraft-inspector" and got["ponytail"].get("order") == 1
             and got.get("spec-kit", {}).get("order") == 2, "LEDGER_STARTUP_ORDER_INVALID")
    counts = {}
    for n in names:
        counts[got[n]["disposition"]] = counts.get(got[n]["disposition"], 0) + 1
    return {"skills": len(names), "dispositions": dict(sorted(counts.items()))}


CLAIMS_FALSE = ("revenue", "profitability", "runtime_adoption", "real_model_reasoning", "skill_adopted",
                "capability_rows_changed")


def check_truth(report: dict, matrix: bytes) -> dict:
    _require(all(report.get("claims", {}).get(k) is False for k in CLAIMS_FALSE), "CLAIM_UNSUPPORTED")
    _require(report.get("provider_calls") == 0 and report.get("paid_evaluation_calls") == 0, "PAID_CALL_RECORDED")
    _require(sha256(matrix) == MATRIX_SHA256, "MATRIX_CHANGED")
    return {"status": "TRUTH_CONSISTENT", "matrix_sha256": MATRIX_SHA256, "rows_unchanged": 36}


# ------------------------------------------------------------------ CLI


def _load(path) -> object:
    return json.loads(Path(path).read_bytes())


def run(args) -> dict:
    if args.command == "projection":
        return check_projection(Path(args.prompt).read_bytes(), Path(args.spec).read_bytes(), _load(args.projection))
    if args.command == "te":
        return check_te(_load(args.run), _load(args.pairs) if args.pairs else [])
    if args.command == "skillopt":
        return check_skillopt(_load(args.run))
    if args.command == "native":
        cands = dict(c.split("=", 1) for c in args.candidate or [])
        return bind_native(args.a9_scratch, args.expected_a9, args.intake, args.expected_intake, cands)
    if args.command == "context":
        return compare_context(args.b4_scratch, args.expected_b4, args.work)
    if args.command == "seal":
        manifest = seal(args.evidence)
        out = Path(args.out)
        _require(not REL._inside(out.resolve(), Path(args.evidence).resolve()) and not out.exists(), "OUTPUT_PATH_UNUSABLE")
        out.write_bytes(canonical(manifest))
        return {"status": "SEALED", "manifest_sha256": manifest["manifest_sha256"], "files": len(manifest["files"])}
    return verify_sealed(args.evidence, _load(args.manifest))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, opts in (("projection", ("prompt", "spec", "projection")), ("te", ("run",)), ("skillopt", ("run",)),
                       ("native", ("a9-scratch", "expected-a9", "intake", "expected-intake")),
                       ("context", ("b4-scratch", "expected-b4", "work")), ("seal", ("evidence", "out")),
                       ("verify", ("evidence", "manifest"))):
        p = sub.add_parser(name)
        for opt in opts:
            p.add_argument("--" + opt, required=True)
        if name == "te":
            p.add_argument("--pairs")
        if name == "native":
            p.add_argument("--candidate", action="append")
    args = parser.parse_args(argv)
    try:
        result, code = run(args), 0
    except AdaptiveStop as stop:
        result, code = {"status": "REFUSED", "code": str(stop)}, 1
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        result, code = {"status": "REFUSED", "code": "INPUT_INVALID:" + type(error).__name__}, 1
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
