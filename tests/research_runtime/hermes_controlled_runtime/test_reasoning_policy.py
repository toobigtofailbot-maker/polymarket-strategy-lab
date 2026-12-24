"""S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01 R005: model selection and quota admission, offline.

Synthetic owner records, an injected clock and a temporary private directory only. No account, usage page, credential or
provider is read; every figure is a fixture and says nothing about a real allowance.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import threading

import pytest

from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS
from src.research_runtime.hermes_controlled_runtime import reasoning_policy as RP

NS = RP.NS
NOW = 1_800_000_000 * NS
ACCOUNT, OTHER = "a" * 64, "b" * 64
SOL_LOW, SOL_MEDIUM, SOL_HIGH, ASTRA, ASTRA_LOW, LUNA, OLD_SOL = (DS.reasoning_profile(*p) for p in (
    ("gpt-6.2-sol", "low"), ("gpt-6.2-sol", "medium"), ("gpt-6.2-sol", "high"), ("gpt-6.3-astra", "medium"), ("gpt-6.3-astra", "low"),
    ("gpt-6-luna", "low"), ("gpt-6.1-sol", "medium")))
PID = DS.reasoning_profile_id
TIERS = dict(LOW=dict(model="gpt-6.2-sol", effort="low"), MEDIUM=dict(model="gpt-6.2-sol", effort="medium"), ESCALATION=dict(model="gpt-6.3-astra", effort="medium"))
P1, P4, P5 = ("role-output-p1-v2", "role-output-p4-v2", "role-output-p5-v2")


def eligibility(now, **change):
    return dict(dict(schema_id=RP.ELIGIBILITY_SCHEMA, account_ref=ACCOUNT, approved_by="Fixture Owner", recorded_at_ns=now - 100 * NS,
                     profiles=[dict(profile_id=PID(p), catalog_evidence_sha256="c" * 64) for p in (SOL_LOW, SOL_MEDIUM, SOL_HIGH, ASTRA)],
                     quality=[dict(profile_id=PID(SOL_LOW), contract=P4, evidence_sha256="d" * 64)]), **change)


def policy(**change):
    charges = {PID(SOL_LOW): [100, 20], PID(SOL_MEDIUM): [300, 60], PID(SOL_HIGH): [600, 120], PID(ASTRA): [900, 200]}
    return dict(dict(schema_id=RP.POLICY_SCHEMA, approved_by="Fixture Owner", mode="ROUTINE", budget_bp=8500, core_bp=6500, escalation_bp=2000,
                     max_campaigns_per_day=4, tiers=TIERS, charges=charges, calibration_evidence_sha256="e" * 64), **change)


def snapshot(now, *, five=9000, week=9000, elapsed=(0.9, 0.9), age=60, **change):
    windows = {}
    for (name, seconds), left, part in zip(RP.WINDOWS.items(), (five, week), elapsed):
        start = now - int(seconds * part) * NS
        windows[name] = dict(remaining_bp=left, start_ns=start, reset_ns=start + seconds * NS)
    return dict(dict(schema_id=RP.SNAPSHOT_SCHEMA, account_ref=ACCOUNT, observed_at_ns=now - age * NS, provenance="OWNER_SETTINGS_USAGE", windows=windows,
                     model_limits={}, included=[]), **change)


def owner_directory(root, now, *, tiers=None, records=None, **quota):
    """What the owner prepares once: a private directory with three records and an empty ledger. Returns the root."""
    root = Path(root)
    root.mkdir(mode=0o700)
    found = dict(eligibility=eligibility(now), policy=policy(**({} if tiers is None else {"tiers": tiers})), snapshot=snapshot(now, **quota))
    found.update(records or {})
    for name, value in found.items():
        (root / f"{name}.json").write_bytes(DS._canonical(value))
    (root / "ledger.jsonl").write_bytes(b"")
    return root


def put(root, name, value):
    (Path(root) / f"{name}.json").write_bytes(DS._canonical(value))


def typed(root, contract=P5, escalation=None, now=NOW):
    """The two fields of a version 2 plan that admission reads."""
    reasoning, verdict = RP.plan_reasoning(root, contract, escalation, now)
    return dict(roles=list(DS.ROLE_CONTRACTS[contract][0]), reasoning=reasoning), verdict


def private_home():
    """A real private ancestor: the policy refuses a directory that another user could enter."""
    return tempfile.TemporaryDirectory(prefix="quota-", dir=Path.home())


def rows(root):
    return RP.parse_ledger((Path(root) / "ledger.jsonl").read_bytes())


def reserved(plan, at, charge=(100, 100), **change):
    return dict(dict(kind="RESERVED", plan_sha256=plan, profile_id=PID(SOL_MEDIUM), model="gpt-6.2-sol", work_class="CORE", charge_bp=list(charge), eligibility_sha256="1" * 64,
                     policy_sha256="2" * 64, snapshot_sha256="3" * 64, at_ns=at), **change)


def test_bundled_quota_admission(tmp_path):
    # ---- profiles: one closed table, stable ids, exact derived route and body; version 1 stays byte for byte.
    old = dict(schema_id="s10-reasoning-profile-v1", model="gpt-6.1-sol", effort="medium", instruction_version="legacy-v1")
    assert PID(old) == "323ff2f0cda0b97dd5b7f11c4964243e8604dfc141308375d1d0208c2e42c421"
    assert DS.provider_parts() == (dict(DS.PROVIDER_ROUTE), dict(DS.PROVIDER_BODY), DS.PROVIDER_HOME_CONFIG)
    for bad in (old, dict(SOL_LOW, effort="high "), dict(SOL_LOW, model="gpt-6.2-sol-pro"), dict(LUNA, effort="medium"), dict(OLD_SOL, effort="low"), dict(SOL_LOW, extra=1), {}, "x", dict(SOL_LOW, effort=["low"])):
        with pytest.raises(DS.DelegationRefusal, match="REASONING_PROFILE_INVALID"):
            DS.provider_parts(bad)
    assert len({PID(DS.reasoning_profile(m, e)) for m, efforts in DS.REASONING_EFFORTS.items() for e in efforts}) == 7

    # ---- selection: deterministic, never weaker, high only for one closed condition.
    elig, rules = eligibility(NOW), policy()
    pick = lambda contract, why=None, e=elig, p=rules: RP.select(contract, why, e, p)  # noqa: E731
    assert pick(P4)["profile"] == SOL_LOW and pick(P4)["selection"] == dict(rule="LOW_QUALITY_APPROVED", escalation=None)
    assert [pick(f"role-output-p{i}-v2")["profile"]["effort"] for i in (1, 2, 3, 5)] == ["medium"] * 4  # P1 has no quality approval of its own
    for why in RP.ESCALATIONS:
        got = pick(P5, why)
        assert (got["profile"], got["work_class"], got["charge_bp"]) == (ASTRA, "ESCALATION", [900, 200])
    high = policy(tiers=dict(TIERS, ESCALATION=dict(model="gpt-6.2-sol", effort="high")))
    assert pick(P5, RP.ESCALATIONS[0], p=high)["profile"] == SOL_HIGH
    without = eligibility(NOW, profiles=[dict(profile_id=PID(SOL_LOW), catalog_evidence_sha256="c" * 64)])
    light = policy(tiers=dict(TIERS, ESCALATION=dict(model="gpt-6.3-astra", effort="low")), charges={**rules["charges"], PID(ASTRA_LOW): [500, 90]})
    for contract, why, e, p, code in (
            (P5, None, without, rules, "DEFERRED_PROFILE_NOT_ELIGIBLE"), (P5, RP.ESCALATIONS[0], without, rules, "DEFERRED_PROFILE_NOT_ELIGIBLE"),
            (P5, None, elig, policy(tiers=dict(TIERS, MEDIUM=None)), "DEFERRED_PROFILE_NOT_ELIGIBLE"), (P5, None, elig, policy(charges={}), "DEFERRED_CHARGE_UNKNOWN"),
            (P5, RP.ESCALATIONS[0], elig, light, "DEFERRED_EFFORT_NOT_APPROVED"), (P4, RP.ESCALATIONS[0], elig, light, "DEFERRED_EFFORT_NOT_APPROVED"),
            (P5, "IMPORTANT", elig, rules, "ESCALATION_CONDITION_INVALID"), ("role-output-p5-v1", None, elig, rules, "ROLE_CONTRACT_INVALID"),
            ("role-output-p6-v2", None, elig, rules, "ROLE_CONTRACT_INVALID")):
        with pytest.raises(RP.PolicyStop, match=code):
            RP.select(contract, why, e, p)

    # ---- closed owner records.
    bad_policy = [dict(budget_bp=8501), dict(budget_bp=True), dict(budget_bp=85.0), dict(mode="CALIBRATION"), dict(mode="FAST"), dict(mode=["ROUTINE"]), dict(calibration_evidence_sha256=None),
                  dict(core_bp=6501), dict(escalation_bp=-1), dict(max_campaigns_per_day=5), dict(max_campaigns_per_day=0), dict(tiers=dict(LOW=None)), dict(extra=1),
                  dict(tiers=dict(TIERS, MEDIUM=dict(model="gpt-6.2-sol", effort="high"))), dict(tiers=dict(TIERS, MEDIUM=dict(model="gpt-6.3-astra", effort="medium"))),
                  dict(tiers=dict(TIERS, MEDIUM=dict(model="gpt-6.2-sol", effort="low"))), dict(tiers=dict(TIERS, ESCALATION=dict(model="gpt-6.2-sol", effort="medium"))),
                  dict(tiers=dict(TIERS, LOW=dict(model="gpt-x", effort="low"))), dict(charges={PID(SOL_LOW): [0, 1]}), dict(charges={PID(SOL_LOW): [1]}),
                  dict(charges={PID(SOL_LOW): [1, 10001]}), dict(charges={"x": [1, 1]}), dict(charges={PID(SOL_LOW): [True, 1]})]
    for change in bad_policy:
        with pytest.raises(RP.PolicyStop, match="POLICY_INVALID"):
            RP.check_policy(policy(**change))
    calibration = policy(mode="CALIBRATION", budget_bp=5000, core_bp=3000, calibration_evidence_sha256=None)
    assert RP.check_policy(calibration) and RP.check_policy(policy())
    for change in (dict(account_ref="me@example.com"), dict(recorded_at_ns=0), dict(profiles=[dict(profile_id="x", catalog_evidence_sha256="c" * 64)]), dict(profiles={}),
                   dict(quality=[dict(profile_id=PID(SOL_LOW), contract=P5, evidence_sha256="d" * 64)]), dict(token="x")):
        with pytest.raises(RP.PolicyStop, match="ELIGIBILITY_INVALID"):
            RP.check_eligibility(eligibility(NOW, **change))

    def window(name, **change):
        value = snapshot(NOW)
        value["windows"][name].update(change)
        return value
    for value, code in ((window("weekly", start_ns=None), "QUOTA_WINDOW_UNKNOWN"), (window("five_hour", reset_ns=None), "QUOTA_WINDOW_UNKNOWN"),
                        (window("weekly", remaining_bp=10001), "QUOTA_SNAPSHOT_INVALID"), (window("weekly", remaining_bp="90%"), "QUOTA_SNAPSHOT_INVALID"),
                        (window("weekly", remaining_bp=None), "QUOTA_SNAPSHOT_INVALID"), (window("five_hour", start_ns=1), "QUOTA_SNAPSHOT_INVALID"),
                        (snapshot(NOW, included=["x"]), "QUOTA_SNAPSHOT_INVALID"), (snapshot(NOW, included=["1" * 64] * 2), "QUOTA_SNAPSHOT_INVALID"),
                        (snapshot(NOW, provenance="GUESS"), "QUOTA_SNAPSHOT_INVALID"), (snapshot(NOW, model_limits=dict(gpt=dict(five_hour=1, weekly=1))), "QUOTA_SNAPSHOT_INVALID"),
                        (snapshot(NOW, model_limits={"gpt-6.2-sol": dict(weekly=1)}), "QUOTA_SNAPSHOT_INVALID"), (snapshot(NOW, elapsed=(-0.1, 0.5)), "QUOTA_SNAPSHOT_INVALID")):
        with pytest.raises(RP.PolicyStop, match=code):
            RP.check_snapshot(value)

    # ---- arithmetic: the named examples, both sides of each limit, both windows.
    def ask(snap, history=(), charge=(400, 400), p=None, work="CORE", plan="9" * 64, now=NOW, e=None, model="gpt-6.2-sol"):
        chosen = dict(profile=dict(model=model), work_class=work, charge_bp=list(charge))
        return RP.admission(list(history), snap, "s" * 64, e or eligibility(NOW), "f" * 64, p or policy(), chosen, plan, now)
    late = dict(elapsed=(1 - 1e-3, 1 - 1e-6))
    assert ask(snapshot(NOW, five=1800, **late)) is not None and ask(snapshot(NOW, week=1800, **late)) is not None  # 18% left, 4% asked
    assert ask(snapshot(NOW, five=1900, week=1900, **late)) is None  # exactly 15% stays
    assert ask(snapshot(NOW, five=1899, week=1900, **late)) == ask(snapshot(NOW, five=1900, week=1899, **late)) == "DEFERRED_BUDGET"
    held = [reserved("7" * 64, NOW - 90 * NS, (1, 0))]
    held[0]["charge_bp"] = [1, 1]
    assert ask(snapshot(NOW, five=1900, week=1901, **late), held) == "DEFERRED_BUDGET" and ask(snapshot(NOW, five=1901, week=1901, **late), held) is None
    assert ask(snapshot(NOW, five=1900, week=1900, included=["7" * 64], **late), held) is None  # named by the owner's reading: counted there, not twice
    assert ask(snapshot(NOW, five=5400, week=5400, **late), p=calibration) is None and ask(snapshot(NOW, five=5399, week=5400, **late), p=calibration) == "DEFERRED_BUDGET"
    # Pace: early in a window at most one largest plan above the even rate; a clock before the start gives no more.
    assert ask(snapshot(NOW, five=10000, week=10000, elapsed=(0.0, 0.0), age=0), charge=(900, 200)) is None
    assert ask(snapshot(NOW, five=9999, week=10000, elapsed=(0.0, 0.0), age=0), charge=(900, 200)) == "DEFERRED_PACE"
    assert ask(snapshot(NOW, five=7000, week=9000, elapsed=(0.1, 0.9))) == ask(snapshot(NOW, five=9000, week=7000, elapsed=(0.9, 0.1))) == "DEFERRED_PACE"
    # Class caps count every reservation of the current window, also one that the owner's reading already names.
    core = [reserved(f"{i:064x}", NOW - (100 + i) * NS, (3000, 500), snapshot_sha256="3" * 64) for i in (2, 1)]
    names = [r["plan_sha256"] for r in core]
    assert ask(snapshot(NOW, included=names), core, (501, 1)) == "DEFERRED_CLASS_CAP" and ask(snapshot(NOW, included=names), core, (500, 1)) is None
    assert ask(snapshot(NOW, included=names), core, (900, 1), work="ESCALATION") is None and ask(snapshot(NOW), (), (2001, 1), work="ESCALATION") == "DEFERRED_CLASS_CAP"
    early = [dict(r, at_ns=NOW - 6 * 3600 * NS) for r in core]
    assert ask(snapshot(NOW, included=names), early, (501, 1)) is None  # an older window of five hours
    # A separate model limit, and the daily number of campaigns.
    limit = {"gpt-6.2-sol": dict(five_hour=1900, weekly=10000)}
    assert ask(snapshot(NOW, model_limits=limit)) is None and ask(snapshot(NOW, model_limits=limit), charge=(401, 1)) == "DEFERRED_MODEL_LIMIT"
    assert ask(snapshot(NOW, model_limits=limit), charge=(401, 1), model="gpt-6.1-sol") is None
    day = [reserved(f"{i:064x}", NOW - (86_400 - 10 + i) * NS, (1, 1)) for i in (4, 3, 2, 1)]
    assert ask(snapshot(NOW), day) == "DEFERRED_DAILY_CAP" and ask(snapshot(NOW), [dict(day[0], at_ns=NOW - 86_400 * NS), *day[1:]]) is None
    # Freshness, account and clock.
    assert ask(snapshot(NOW, age=1800)) is None and ask(snapshot(NOW, age=1801)) == ask(snapshot(NOW, age=-1)) == "QUOTA_SNAPSHOT_STALE"
    assert ask(snapshot(NOW, elapsed=(0.999, 0.9), age=60), now=NOW + 20 * NS) == "QUOTA_SNAPSHOT_STALE"  # the five hour window has just reset
    assert ask(snapshot(NOW, account_ref=OTHER)) == "QUOTA_ACCOUNT_MISMATCH" and ask(snapshot(NOW), [reserved("7" * 64, NOW + 1)]) == "QUOTA_CLOCK_REGRESSED"
    assert ask(snapshot(NOW), [reserved("9" * 64, NOW - 90 * NS)]) == "PLAN_ALREADY_RESERVED"
    # Reconciliation: only a known attempt from before the reading can be named, and a named one stays named.
    seen = dict(kind="SNAPSHOT", snapshot_sha256="0" * 64, observed_at_ns=NOW - 80 * NS, included=["7" * 64], at_ns=NOW - 80 * NS)
    past = [reserved("7" * 64, NOW - 90 * NS), seen]
    assert ask(snapshot(NOW, included=["7" * 64]), past) is None and ask(snapshot(NOW), past) == "QUOTA_RECONCILIATION_INVALID"
    assert ask(snapshot(NOW, included=["8" * 64])) == ask(snapshot(NOW, included=["7" * 64]), [reserved("7" * 64, NOW - 60 * NS)]) == "QUOTA_RECONCILIATION_INVALID"
    assert ask(snapshot(NOW, included=["7" * 64], age=80), past) == "QUOTA_RECONCILIATION_INVALID"  # another reading of the same moment
    # Provider answers: no reset time is invented, only a newer owner reading or record reopens work.
    end = lambda outcome, plan, at: dict(kind="TERMINAL", plan_sha256=plan, outcome=outcome, at_ns=at)  # noqa: E731
    lost = lambda outcome, at, plan="7" * 64: [reserved(plan, at - NS), end(outcome, plan, at)]  # noqa: E731
    assert ask(snapshot(NOW), lost("USAGE_LIMIT", NOW - 50 * NS)) == "PAUSED_USAGE_LIMIT" and ask(snapshot(NOW), lost("USAGE_LIMIT", NOW - 70 * NS)) is None
    assert ask(snapshot(NOW), lost("HTTP_403", NOW - 70 * NS)) == "STOPPED_ELIGIBILITY_RESTRICTED"
    assert ask(snapshot(NOW), lost("HTTP_403", NOW - 70 * NS), e=eligibility(NOW, recorded_at_ns=NOW - 60 * NS)) is None
    assert ask(snapshot(NOW), lost("HTTP_503", NOW - 899 * NS)) == "PAUSED_PROVIDER_UNAVAILABLE" and ask(snapshot(NOW), lost("HTTP_503", NOW - 900 * NS)) is None
    three = [r for i, at in enumerate((3000, 2000, 1000)) for r in lost("HTTP_503", NOW - at * NS, f"{i + 1:064x}")]
    assert ask(snapshot(NOW, age=1500), three) == "PAUSED_PROVIDER_UNAVAILABLE" and ask(snapshot(NOW), three) is None
    assert ask(snapshot(NOW, age=1500), [*three[:4], *lost("FAILED", NOW - 1000 * NS, "5" * 64)]) is None
    for answers, done, outcome in (([[429, None]], False, "USAGE_LIMIT"), ([[200, "USAGE_LIMIT_REACHED"]], False, "USAGE_LIMIT"), ([[403, None], [503, None]], False, "HTTP_403"),
                                   ([[None, None], [503, "SERVER_ERROR"]], False, "HTTP_503"), ([[200, None]] * 2, True, "COMPLETED"), ([[500, None]], False, "FAILED"), (None, False, "FAILED")):
        assert RP.outcome_of(answers, done) == outcome

    # Against an independent statement of the rule, over many random states of both windows.
    rng, admitted = random.Random(20261223), 0
    for _ in range(4000):
        left, part = [rng.randint(0, 10000) for _ in "ab"], [rng.random() * 0.999 for _ in "ab"]
        charge = [rng.randint(1, 1500) for _ in "ab"]
        old = [reserved(f"{i:064x}", NOW - (400 - i) * NS, [rng.randint(1, 900) for _ in "ab"]) for i in range(rng.randint(0, 3))]
        snap, p = snapshot(NOW, five=left[0], week=left[1], elapsed=part), rng.choice((policy(), calibration))
        fine = True
        for i, w in enumerate(snap["windows"].values()):
            r, u = sum(x["charge_bp"][i] for x in old), 10000 - left[i]
            e, width = NOW - w["start_ns"], w["reset_ns"] - w["start_ns"]
            fine &= u + r + charge[i] <= p["budget_bp"] and left[i] - r - charge[i] >= 1500
            fine &= u + r + charge[i] <= min(p["budget_bp"], (p["budget_bp"] * e) // width + (900, 200)[i])
            fine &= sum(x["charge_bp"][i] for x in old if x["at_ns"] >= w["start_ns"]) + charge[i] <= p["core_bp"]
        assert (ask(snap, old, charge, p) is None) is fine
        admitted += fine
    assert 100 < admitted < 3900

    if sys.platform != "linux":  # the ledger itself needs an advisory lock and owner modes; no weaker variant exists
        root = owner_directory(tmp_path.resolve() / "quota", NOW)
        with pytest.raises(RP.PolicyStop, match="PLATFORM_UNSUPPORTED"):
            RP.reserve(typed(root)[0], "1" * 64, NOW)
        return
    with private_home() as home:
        _ledger(Path(home))


def _ledger(home):
    root = owner_directory(home / "quota", NOW)
    plan, verdict = typed(root)
    assert verdict == "ADMISSIBLE_NOW" and (root / "ledger.jsonl").read_bytes() == b"" and not (root / "quota.lock").exists()  # planning writes nothing
    # A changed plan field, record or directory refuses with no reservation.
    def refuses(code, change=None, at=NOW, source=plan):
        copy_, before = copy.deepcopy(source), (root / "ledger.jsonl").read_bytes()
        if change:
            change(copy_["reasoning"])
        with pytest.raises(RP.PolicyStop, match=code):
            RP.reserve(copy_, "1" * 64, at)
        assert (root / "ledger.jsonl").read_bytes() == before
    refuses("SELECTION_MISMATCH", lambda r: r.update(charge_bp=[1, 1]))
    refuses("SELECTION_MISMATCH", lambda r: r.update(profile=SOL_LOW, profile_id=PID(SOL_LOW)))
    refuses("SELECTION_MISMATCH", lambda r: r.update(work_class="ESCALATION"))
    refuses("SELECTION_MISMATCH", lambda r: r["selection"].update(escalation=RP.ESCALATIONS[0]))
    refuses("ELIGIBILITY_CHANGED", lambda r: r.update(eligibility_sha256="0" * 64))
    refuses("POLICY_CHANGED", lambda r: r.update(policy_sha256="0" * 64))
    refuses("REASONING_FIELD_INVALID", lambda r: r.update(extra=1))
    for target in ("relative/quota", str(home / "missing"), str(Path(__file__).resolve().parent), str(root) + "/../quota"):
        refuses("QUOTA_ROOT_UNSAFE", lambda r, t=target: r.update(quota_root=t))
    os.chmod(root, 0o750)
    refuses("QUOTA_ROOT_UNSAFE")
    os.chmod(root, 0o700)
    for name, code in (("eligibility.json", "ELIGIBILITY_MISSING"), ("policy.json", "POLICY_MISSING"), ("snapshot.json", "QUOTA_SNAPSHOT_MISSING"), ("ledger.jsonl", "QUOTA_LEDGER_MISSING")):
        (root / name).rename(home / name)
        with pytest.raises(RP.PolicyStop, match=code):
            RP.reserve(plan, "1" * 64, NOW)
        (root / name).symlink_to(home / name)
        with pytest.raises(RP.PolicyStop, match="QUOTA_ROOT_UNSAFE"):
            RP.reserve(plan, "1" * 64, NOW)
        (root / name).unlink()
        (home / name).rename(root / name)

    # One reservation per plan, ever. A crash after it leaves it counted, with an unknown end, and a restart reads the same.
    row = RP.reserve(plan, "1" * 64, NOW)
    assert [r["kind"] for r in rows(root)] == ["SNAPSHOT", "RESERVED"] and row == hashlib.sha256((root / "ledger.jsonl").read_bytes().splitlines()[-1]).hexdigest()
    refuses("PLAN_ALREADY_RESERVED", at=NOW + 1)
    RP.reserve(plan, "2" * 64, NOW + NS)
    assert [r["kind"] for r in rows(root)] == ["SNAPSHOT", "RESERVED", "RESERVED"]  # the same reading is recorded once
    RP.terminal(plan, "2" * 64, "COMPLETED", dict(reserved=2, sent=2, answered=2, completed=2, other=1), dict(input=900, output=700), NOW + 2 * NS)
    last = rows(root)[-1]
    assert last["counts"] == dict(reserved=2, sent=2, answered=2, completed=2) and last["tokens"] == dict(input=900, output=700, cached="UNKNOWN", reasoning="UNKNOWN")
    for digest in ("2" * 64, "3" * 64):  # a second end, and an end without a reservation
        with pytest.raises(RP.PolicyStop, match="QUOTA_LEDGER_INVALID"):
            RP.terminal(plan, digest, "COMPLETED", {}, {}, NOW + 3 * NS)
    # A finished attempt releases nothing: only the owner's newer reading that names it does. The unfinished one still counts.
    put(root, "snapshot", snapshot(NOW + 60 * NS, five=2399, week=9000, age=10, elapsed=(0.99, 0.9)))
    assert typed(root, now=NOW + 60 * NS)[1] == "DEFERRED_BUDGET"  # 23.99% left, 2 x 3% held, 3% asked: one unit short of 15%
    put(root, "snapshot", snapshot(NOW + 60 * NS, five=2399, week=9000, age=10, elapsed=(0.99, 0.9), included=["2" * 64]))
    assert typed(root, now=NOW + 60 * NS)[1] == "ADMISSIBLE_NOW"
    RP.reserve(plan, "4" * 64, NOW + 60 * NS)
    put(root, "snapshot", snapshot(NOW + 90 * NS, age=10))
    assert typed(root, now=NOW + 90 * NS)[1] == "QUOTA_RECONCILIATION_INVALID"  # the reading forgot an attempt that an earlier one had named

    # Damage of any kind admits nothing.
    ledger = root / "ledger.jsonl"
    whole = ledger.read_bytes()
    lines = whole.splitlines(keepends=True)
    put(root, "snapshot", snapshot(NOW + 90 * NS, age=10, included=["2" * 64]))
    for damaged in (whole[:-1], whole + b'{"kind":', b"".join(lines[1:]), b"".join([lines[1], lines[0], *lines[2:]]), whole + lines[-1], whole.replace(b'"charge_bp":[300,60]', b'"charge_bp":[1,1]', 1),
                    whole + b"\n", whole.replace(b'"ordinal":0', b'"ordinal":false', 1), b"[]\n", b"\xff\n"):
        ledger.write_bytes(damaged)
        with pytest.raises(RP.PolicyStop, match="QUOTA_LEDGER_INVALID"):
            RP.reserve(plan, "5" * 64, NOW + 90 * NS)
        assert ledger.read_bytes() == damaged
    ledger.write_bytes(whole)
    chained, previous = b"", "0" * 64
    for i, r in enumerate([json.loads(line) for line in (lines[0], lines[1], lines[1])]):  # a second reservation of one plan, soundly chained
        line = DS._canonical(dict(r, ordinal=i, prev=previous))
        chained, previous = chained + line + b"\n", hashlib.sha256(line).hexdigest()
    with pytest.raises(RP.PolicyStop, match="QUOTA_LEDGER_INVALID"):
        RP.parse_ledger(chained)
    for torn in (whole[:-1], whole + b'{"kind"'):  # an unfinished last row is never dropped silently
        with pytest.raises(RP.PolicyStop, match="QUOTA_LEDGER_INVALID"):
            RP.parse_ledger(torn)
    inside = Path(tempfile.mkdtemp(prefix=".quota-", dir=Path(__file__).resolve().parents[3]))  # private, but in the repository
    try:
        refuses("QUOTA_ROOT_UNSAFE", lambda r: r.update(quota_root=str(inside)))
    finally:
        inside.rmdir()

    # Two operators at once: the lock admits one after the other, so the last free place is given once.
    race = owner_directory(home / "race", NOW, five=1800, week=9000, elapsed=(0.999, 0.9))
    both, answers, start = typed(race)[0], [], threading.Barrier(8)

    def attempt(i):
        start.wait()
        while True:
            try:
                answers.append(RP.reserve(both, f"{i:064x}", NOW) and "RESERVED")
            except RP.PolicyStop as stop:
                if str(stop) == "QUOTA_BUSY":
                    continue
                answers.append(str(stop))
            return
    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(1, 9)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert sorted(answers) == ["DEFERRED_BUDGET"] * 7 + ["RESERVED"] and [r["kind"] for r in rows(race)] == ["SNAPSHOT", "RESERVED"]
    import fcntl
    with open(race / "quota.lock", "ab") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(RP.PolicyStop, match="QUOTA_BUSY"):
            RP.reserve(both, "f" * 64, NOW)
    text = json.dumps([json.loads(line) for line in whole.splitlines()])
    assert "Fixture Owner" not in text and ACCOUNT not in text  # the ledger holds digests, amounts and counts only
