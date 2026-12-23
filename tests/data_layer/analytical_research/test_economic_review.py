"""S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01 R001/R002: the independent statement and the owner review.

Every account here is a CONTROLLED_FIXTURE: it proves the arithmetic and the refusals, never a profit.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat

import pytest

from src.data_layer.analytical_research import economic_review as ER
from src.data_layer.analytical_research import research_cycle as RC

NOW = "2026-12-22T00:00:00Z"
REPO = Path(__file__).resolve().parents[3]


def policy(**change) -> dict:
    return {"schema_id": ER.POLICY_SCHEMA, "policy_id": "owner-01", "currency": "USD", "windows": [30, 90, 180],
            "min_independent_events": 2, "min_coverage": "0.9", "net_hurdle": "5", "max_drawdown": "50", "max_monthly_cost": "40",
            "benchmarks": ["NO_TRADE", "INCUMBENT"], **change}


def costs(amount: object = "31", months=("06", "07", "08", "09", "10", "11", "12"), **change) -> dict:
    return {"schema_id": ER.COST_SCHEMA, "periods": [{"month": f"2026-{m}", "category": "SERVER", "currency": "USD", "amount": amount,
                                                      "evidence_sha256": "a" * 64, **change} for m in months]}


def raw(record: dict) -> bytes:
    return RC.canonical(record)


def bound(p: dict | None, c: dict | None) -> dict:
    return {"policy": ER.owner_record(None if p is None else raw(p), ER.validate_policy, "POLICY_RECORD_MISSING"),
            "cost": ER.owner_record(None if c is None else raw(c), ER.validate_cost, "COST_RECORD_MISSING")}


def event(n: int, kind: str, amount: object, at: str = "2026-12-10T00:00:00Z", ref: str | None = None, currency: str = "USD") -> dict:
    return {"event_id": f"e{n}", "kind": kind, "at": at, "currency": currency, "amount": amount, "ref": ref or f"trade-{n}"}


def account(*events, evidence_class: str = "CONTROLLED_FIXTURE") -> dict:
    return {"evidence_class": evidence_class, "events": list(events)}


def traded(result: str, n: int = 1, at: str = "2026-12-10T00:00:00Z", fee: str = "1") -> list[dict]:
    return [event(2 * n, "REALIZED_RESULT", result, at, f"t{n}"), event(2 * n + 1, "FEE", fee, at, f"t{n}")]


def study(trial_id: str, ordinal: int, markout: float = 0.0098, gross: float = -0.0208, upper: float = 0.012, **trial) -> tuple:
    report = {"verdict": "SIGNAL_DEVELOPMENT_ONLY", "study": {"ci_clustered_adjusted": [0.007, upper], "min_signals": 100},
              "test": {"mean_signed_markout": {"mean": markout}, "signals_scored": 150},
              "economics": {"100": {"gross_per_share": {"mean": gross, "n": 150}, "adverse": {"0.01": gross - 0.01}}}}
    body = {"lane": RC.LANE_HF, "family": "f1", "parameters": {}, "mission_sha256": ER.MISSION_SHA256, **trial}
    return ({"trial_id": trial_id, "trial": body},
            {"trial_id": trial_id, "ordinal": ordinal, "outcome": "REJECTED", "reasons": ["EXECUTION_UNECONOMIC", "FEES_UNKNOWN"],
             "at": "2026-12-21T00:00:00Z", "economics": RC.economic_evidence(report)})


def state(*pairs) -> dict:
    folded = RC.fold([])
    folded["trials"] = {t["trial_id"]: t for t, _o in pairs}
    folded["outcomes"] = {o["trial_id"]: o for _t, o in pairs}
    return folded


def refuses(code: str, call, *args) -> None:
    with pytest.raises(RC.CycleStop) as stop:
        call(*args)
    assert str(stop.value) == code


def test_independent_economic_accountability() -> None:
    p, c = ER.validate_policy(raw(policy())), ER.validate_cost(raw(costs()))
    measured = state(study("1" * 64, 0))
    part = ER.statement(measured, p, c, NOW, 30)
    # Four sections. Nothing real can be measured yet, and the figures say so instead of showing zero.
    absent = {"status": "NOT_YET_MEASURABLE", "amount": None, "code": "LIVE_ACCOUNTING_INGRESS_ABSENT"}
    assert part["verified_realized"] == part["marked_open"] == part["gross"] == part["net"] == absent
    assert part["coverage"]["independent_events"] == 0 and part["currency"] == "USD" and part["window_days"] == 30
    # The gap: 3.06 cents measured round trip minus 0.98 cents gross markout, with the interval of the markout.
    gap = part["research_estimates"]["families"][0]
    assert (gap["attempts"], gap["measured"], gap["evidence_label"]) == (1, 1, "DEVELOPMENT_ONLY")
    assert gap["economics"] == {"gross_markout_cents": 0.98, "markout_lower_cents": 0.7, "markout_upper_cents": 1.2, "round_trip_cost_cents": 3.06,
                                "gap_cents": 2.08, "gap_low_cents": 1.86, "gap_high_cents": 2.36, "net_after_adverse_cents": -3.08,
                                "signals": 150, "priced_signals": 150, "fees": "UNKNOWN"}
    # An unmeasured part gives no figure at all.
    good = {"verdict": "NO_SIGNAL", "study": {"ci_clustered_adjusted": [0.0, 0.01], "min_signals": 100}, "test": {
        "mean_signed_markout": {"mean": 0.005}, "signals_scored": 100}, "economics": {"100": {"gross_per_share": {"mean": -0.01, "n": 100}, "adverse": {"0.01": -0.02}}}}
    assert RC.economic_evidence(good)["round_trip_cost_cents"] == 1.5
    for change in ({"verdict": "INADEQUATE_DATA"}, {"economics": {"100": {"gross_per_share": None, "adverse": {}}}}, {"study": {"ci_clustered_adjusted": None}},
                   {"test": dict(good["test"], signals_scored=99)}, {"test": dict(good["test"], signals_scored=True)},
                   {"economics": {"100": {"gross_per_share": {"mean": float("nan"), "n": 100}, "adverse": {"0.01": 0.0}}}},
                   {"economics": {"100": {"gross_per_share": {"mean": -0.01, "n": 99}, "adverse": {"0.01": -0.02}}}},  # too few could be priced
                   {"economics": {"100": {"gross_per_share": {"mean": 0.02, "n": 100}, "adverse": {"0.01": 0.01}}}}):  # a "cost" below zero was not measured
        assert RC.economic_evidence(dict(good, **change)) is None

    # Operating cost: days of each month, 31 USD per month. Window 2026-11-22..2026-12-21 = 9/30 + 21/31 months.
    assert part["operating_expenditure"]["amount"] == part["costs"]["amount"] == "30.300000"
    assert part["operating_expenditure"]["months"] == ["2026-11", "2026-12"]
    unknown = {"COST_MONTH_MISSING": costs(months=("12",)), "COST_AMOUNT_UNKNOWN": costs(None), "CURRENCY_MISMATCH": costs(currency="EUR")}
    for code, record in unknown.items():
        spent = ER.statement(measured, p, ER.validate_cost(raw(record)), NOW, 30)["costs"]
        assert spent == {"status": "UNKNOWN", "amount": None, "code": code}
    assert ER.statement(measured, p, None, NOW, 30)["costs"]["code"] == "COST_RECORD_MISSING"
    assert ER.statement(measured, None, c, NOW, 30)["costs"]["code"] == "OWNER_DECISION_REQUIRED"  # no currency was decided
    zero = ER.statement(measured, p, ER.validate_cost(raw(costs("0"))), NOW, 30)["costs"]
    assert zero == {"status": "KNOWN", "amount": "0.000000", "code": None}  # a stated zero is a fact, not a gap

    def fixture(*events, cost=c, days=30):
        got = ER.statement(measured, p, cost, NOW, days, account(*events))
        assert got["net"] == got["gross"] == got["verified_realized"] == absent  # never a real figure
        return got["research_estimates"]["account"]
    # Gross 100, fee 1, operating cost 30.30.
    won = fixture(*traded("100"))
    assert (won["realized"]["amount"], won["fees"]["amount"], won["costs"]["amount"], won["net"]["amount"]) == ("100.000000", "1.000000", "31.300000", "68.700000")
    assert won["evidence_class"] == "CONTROLLED_FIXTURE" and won["coverage"] == "1.000000"
    # A loss stays a loss and shows as drawdown; a deposit is not a gain; an open mark is not realized.
    lost = fixture(*traded("20"), *traded("-70", 2, "2026-12-11T00:00:00Z"))
    assert (lost["realized"]["amount"], lost["drawdown"], lost["net"]["amount"]) == ("-50.000000", "71.000000", "-82.300000")
    moved = fixture(*traded("100"), event(50, "DEPOSIT", "5000"), event(51, "TRANSFER", "9"), event(52, "OPEN_MARK", "400"))
    assert moved["net"] == won["net"] and moved["not_results"] == 2 and moved["open"]["amount"] == "400.000000"
    # Unknown or mismatched values make the net unknown, never smaller or larger.
    for events, code in (((event(1, "REALIZED_RESULT", None, ref="a"), event(2, "FEE", "1", ref="a")), "AMOUNT_UNKNOWN"),
                         ((event(1, "REALIZED_RESULT", "9", ref="a"), event(2, "FEE", None, ref="a")), "AMOUNT_UNKNOWN"),
                         ((event(1, "REALIZED_RESULT", "9", ref="a"),), "FEE_UNKNOWN"),
                         ((event(1, "REALIZED_RESULT", "9", ref="a", currency="EUR"), event(2, "FEE", "1", ref="a")), "CURRENCY_MISMATCH")):
        assert fixture(*events)["net"] == {"status": "UNKNOWN", "amount": None, "code": code}
    assert fixture(*traded("100"), cost=None)["net"]["code"] == "COST_RECORD_MISSING"
    assert fixture(*traded("100", at="2026-11-01T00:00:00Z"))["independent_events"] == 0  # outside the window
    # Refusals: a real or narrative claim, a repeated fee, a repeated event, a malformed one.
    for code, bad in (("LIVE_ACCOUNTING_INGRESS_ABSENT", account(*traded("100"), evidence_class="VERIFIED_LIVE")),
                      ("EVENT_KIND_INVALID", account(event(1, "MODEL_CLAIMED_PROFIT", "1000"))),
                      ("FEE_DOUBLE_COUNTED", account(*traded("100"), event(9, "FEE", "1", ref="t1"))),
                      ("EVENT_REPEATED", account(event(1, "DEPOSIT", "1"), event(1, "DEPOSIT", "1"))),
                      ("ACCOUNT_INVALID", account(event(1, "REALIZED_RESULT", 100.0))), ("ACCOUNT_INVALID", account(event(1, "FEE", "-1"))),
                      ("ACCOUNT_INVALID", account(dict(event(1, "FEE", "1"), note="x"))), ("ACCOUNT_INVALID", {"events": []}),
                      ("ACCOUNT_INVALID", account(event(1, "FEE", "1", at="soon"))),
                      ("ACCOUNT_INVALID", account(event(1, "FEE", "1", at="2026-12-1T00:00:00Z")))):
        refuses(code, ER.statement, measured, p, c, NOW, 30, bad)


def test_profit_first_review_policy(tmp_path, monkeypatch, capsys) -> None:
    failed = state(study("1" * 64, 0))

    def review(p=policy(), c=costs(), events=None, on=failed, paths=3, **kw):
        return ER.build_review(on, entries=4, as_of=NOW, records=bound(p, c), open_paths=paths,
                               account=None if events is None else account(*events), **kw)
    # Today: no real result. Research continues while a credible path is open and is questioned when none is.
    today = review()
    assert [w["decision"] for w in today["windows"]] == ["NOT_YET_MEASURABLE"] * 3 and today["recommendation"] == "CONTINUE_RESEARCH"
    assert today["owner_records"]["policy"] == {"sha256": hashlib.sha256(raw(policy())).hexdigest(), "code": None}
    assert today["owner_records"]["cost"]["sha256"] == hashlib.sha256(raw(costs())).hexdigest()
    assert (today["incumbent"], today["advice_only"], today["evidence_class"]) == ("NO_TRADE", True, "DEVELOPMENT_STUDY")
    assert today["rejections"] == [{"code": "EXECUTION_UNECONOMIC", "count": 1}] and today["challenger"]["gap_cents"] == 2.08
    assert today["multiple_testing"] == {"deflated_sharpe": "INSUFFICIENT_EVIDENCE", "backtest_overfitting": "INSUFFICIENT_EVIDENCE"}
    assert today["attempts"] == {"trials": 1, "exploratory": 0, "cumulative_nominal": "0.050000", "familywise_control_claimed": False}
    assert (review(paths=0)["recommendation"], review(paths=0)["codes"]) == ("REVIEW", ["NO_CREDIBLE_PATH_LEFT"])
    assert review(on=state(), paths=0)["recommendation"] == "CONTINUE_RESEARCH"  # nothing was tried yet
    # A period with costs only is not underperformance, but it can exceed the owner's limit.
    costly = review(policy(max_monthly_cost="30.99"))
    assert costly["recommendation"] == "REVIEW" and "OPERATING_COST_ABOVE_LIMIT" in costly["codes"]
    assert review(policy(max_monthly_cost="31"))["recommendation"] == "CONTINUE_RESEARCH"
    # Missing record or limit: the owner decides; research is never blocked.
    assert review(None)["owner_decisions_required"] == ["ECONOMIC_POLICY"] and review(None)["recommendation"] == "CONTINUE_RESEARCH"
    assert review(None)["owner_records"]["policy"] == {"sha256": None, "code": "POLICY_RECORD_MISSING"}
    open_limits = policy(**dict.fromkeys(ER.LIMITS))
    assert review(open_limits)["owner_decisions_required"] == [k.upper() for k in ER.LIMITS]
    assert all(w["costs"]["code"] == "COST_RECORD_MISSING" for w in review(c=None)["windows"])

    # A labelled fixture account walks through every decision.
    good, bad = [*traded("200"), *traded("200", 2)], [*traded("2"), *traded("2", 2)]

    def decisions(events, p=policy(), c=costs()):
        got = review(p, c, events)
        assert got["evidence_class"] == "CONTROLLED_FIXTURE" and all(w["net"]["amount"] is None for w in got["windows"])
        return [w["decision"] for w in got["windows"]], got["recommendation"]
    assert decisions(good) == (["REVIEW_CANDIDATE"] * 3, "REVIEW_CANDIDATE")
    assert decisions(bad) == (["CONTINUE_RESEARCH", "REVIEW", "STOP"], "STOP")  # short window no verdict, long one is
    assert decisions(good, policy(net_hurdle="1000"))[0][2] == "STOP"
    assert decisions(good, policy(net_hurdle="-1000"))[0] == ["REVIEW_CANDIDATE"] * 3 and decisions(
        bad, policy(net_hurdle="-1000"))[0][2] == "STOP"  # a negative hurdle never makes a loss a candidate
    assert decisions([*good, *traded("-60", 3, "2026-12-11T00:00:00Z")])[1] == "PAUSE"
    assert decisions(traded("200"))[1] == "INSUFFICIENT_COVERAGE"  # one event of the required two
    partly = [*good, event(90, "REALIZED_RESULT", "1", ref="t9")]
    assert decisions(partly)[1] == "INSUFFICIENT_COVERAGE"  # one fee is unknown, so the net is
    assert decisions(good, policy(max_monthly_cost="30"))[1] == "REVIEW"
    assert decisions(good, policy(min_coverage=None))[1] == "OWNER_DECISION_REQUIRED"
    assert decisions(good, c=None)[1] == "INSUFFICIENT_COVERAGE"

    # Integrity outranks every figure: broken records, an edited mission, a trial bound to another mission.
    assert (review(events=good, integrity="LEDGER_INVALID")["recommendation"], review(integrity="LEDGER_INVALID")["codes"]) == (
        "STOP", ["INTEGRITY_BREACH", "LEDGER_INVALID"])
    assert review(on=state(study("1" * 64, 0, mission_sha256="0" * 64)))["codes"] == ["INTEGRITY_BREACH", "MISSION_MISMATCH"]
    prompt = (REPO / "docs/wp_specs/S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01/wp_prompt.txt").read_text(encoding="utf-8")
    assert f'"{ER.MISSION_TEXT}"' in prompt and hashlib.sha256(ER.MISSION_TEXT.encode()).hexdigest() == ER.MISSION_SHA256
    with monkeypatch.context() as patch:
        patch.setattr(ER, "MISSION_TEXT", ER.MISSION_TEXT.replace("no quota", "a quota"))
        assert review()["codes"] == ["INTEGRITY_BREACH", "MISSION_ALTERED"]
        refuses("MISSION_ALTERED", ER.mission)

    # Closed records.
    for change in (dict(windows=[30, 90]), dict(windows=[True, 90, 180]), dict(benchmarks=["NO_TRADE"]), dict(currency="usd"), dict(net_hurdle=5),
                   dict(net_hurdle="1e3"), dict(min_coverage="1.1"), dict(min_independent_events=0), dict(min_independent_events=True),
                   dict(max_drawdown="-1"), dict(max_monthly_cost="NaN"), dict(policy_id="../x"), dict(extra=1), dict(schema_id="x")):
        refuses("POLICY_RECORD_INVALID", ER.validate_policy, raw(policy(**change)))
    twice = costs(months=("12",))["periods"] * 2
    for record in (costs("-1"), costs(1), costs(category="FUN"), costs(evidence_sha256="x"), costs(note="x"), dict(costs(), periods=twice),
                   dict(costs(), extra=1), dict(costs(), periods=None)):
        refuses("COST_RECORD_INVALID", ER.validate_cost, raw(record))
    for junk in (b"", b"[]", b"\xff", b"[" * 100000, raw(policy())[:-1] + b',"currency":"EUR"}'):
        refuses("POLICY_RECORD_INVALID", ER.validate_policy, junk)

    # The installed records: the same uid-0, terminal and typed-digest path and trust rule as the pilot record.
    if not hasattr(os, "geteuid"):
        return  # POSIX ownership only; the hosted Linux run covers the rest of this node
    from tools.deployment import run_research_cycle as R
    home = tmp_path / "research-pilot"
    monkeypatch.setattr(R, "PILOT_DIR", home)
    monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid())
    typed = {}
    monkeypatch.setattr(R, "_typed_digest", lambda: typed["digest"])

    def authorize(record: dict, digest: str | None = None):
        source = tmp_path / "record.json"
        source.write_bytes(raw(record))
        typed["digest"] = digest or hashlib.sha256(raw(record)).hexdigest()
        code = R.main(["authorize", "--record", str(source)])
        return code, json.loads(capsys.readouterr().out)
    for record, name, prefix, key in ((policy(), "economic-policy.json", "POLICY", "policy"), (costs(), "operating-cost.json", "COST", "cost")):
        digest, path = hashlib.sha256(raw(record)).hexdigest(), home / name
        assert authorize(record, "0" * 64) == (1, {"command": "authorize", "status": "REFUSED", "code": "TYPED_DIGEST_MISMATCH"}) and not path.exists()
        for _again in range(2):  # the second run is the recovery path
            assert authorize(record) == (0, {"command": "authorize", "status": f"{prefix}_RECORD_INSTALLED", "record_sha256": digest})
            assert path.read_bytes() == raw(record) and stat.S_IMODE(path.stat().st_mode) == 0o644
            read = R.read_economic_records()[key]
            assert (read["sha256"], read["code"]) == (digest, None)

            def refused(code):
                got = R.read_economic_records()[key]
                assert got == {"record": None, "sha256": None, "code": code}
            path.chmod(0o666)
            refused(f"{prefix}_RECORD_UNTRUSTED")
            path.chmod(0o644)
            home.chmod(0o777)
            refused(f"{prefix}_RECORD_UNTRUSTED")
            home.chmod(0o755)
            monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid() + 1)
            refused(f"{prefix}_RECORD_UNTRUSTED")
            monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid())
            path.rename(tmp_path / "moved")
            refused(f"{prefix}_RECORD_MISSING")
            path.symlink_to(tmp_path / "moved")
            refused(f"{prefix}_RECORD_UNTRUSTED")
            path.unlink()
            path.write_bytes(raw(record)[:-9])  # corrupt
            path.chmod(0o644)
            refused(f"{prefix}_RECORD_INVALID")
    assert authorize({"schema_id": "s10-other-v1"})[1]["code"] == "PILOT_RECORD_INVALID"
    monkeypatch.setattr(R, "TRUSTED_OWNER_UID", os.geteuid() + 1)
    assert authorize(policy())[1]["code"] == "OWNER_ROOT_REQUIRED"
