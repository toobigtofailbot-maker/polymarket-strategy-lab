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


def matched(rows: list[tuple], verdict: str = "SIGNAL_DEVELOPMENT_ONLY", exits: int = 0) -> tuple[dict, str, bytes]:
    """(report, its digest, bound second receipt) of scored rows (hour, markout, gross or None when unpriced)."""
    priced = [r for r in rows if r[2] is not None]
    hours = [[h, len(own), str(round(sum(r[1] for r in own), 12)), str(round(sum(r[2] for r in own), 12))]
             for h in sorted({r[0] for r in priced}) for own in [[r for r in priced if r[0] == h]]]
    gross = {"mean": round(sum(r[2] for r in priced) / len(priced), 8), "n": len(priced)} if priced else None
    ids = {"card_id": "c" * 64, "trial_id": "d" * 64, "threshold": "0.3", "horizon_seconds": 10}
    bound = {"protocol_sha256": "1" * 64, "plan_sha256": "2" * 64, "external_dataset_id": "x", "fees": "UNKNOWN (gross)"}
    report = {"verdict": verdict, "study": {**ids, "min_signals": 100, "z": 3 ** 0.5}, **bound,
              "grid": {"scheduled_points": len(rows) + 7, "valid_pairs": len(rows) + 5},
              "test": {"mean_signed_markout": {"mean": round(sum(r[1] for r in rows) / len(rows), 8)}, "signals_scored": len(rows), "signals_censored": 1},
              "economics": {"100": {"gross_per_share": gross, "depth_short_or_censored": len(rows) - len(priced),
                                    "adverse": {"0.01": None if gross is None else round(gross["mean"] - 0.01, 8)}}}}
    digest = RC.sha(RC.canonical(report))
    return report, digest, RC.canonical({
        "schema_id": RC.PAIRED_SCHEMA, "report_sha256": digest, **ids, **bound, "notional_usdc": "100", "fill_rule": "ROUNDED_V1", "spread_rule": "none",
        "opportunities_sha256": "e" * 64, "hours": hours, "population": {
            "scheduled": len(rows) + 7, "excluded": 2, "abstained": 4, "filtered": 0, "censored": 1, "scored": len(rows),
            "unpriced_entry": len(rows) - len(priced) - exits, "unpriced_exit": exits, "priced": len(priced)}})


def level(markout: float, gross: float | None, n: int = 50, swing: float = 0.0022, slip: float = 0.003) -> list[tuple]:
    """n rows in each of three hours; the interval at z = sqrt(3) is exactly the mean plus and minus the swing."""
    return [(h, markout + (h - 1) * swing, None if gross is None else gross + (h - 1) * slip) for h in range(3) for _ in range(n)]


def study(trial_id: str, ordinal: int, markout: float = 0.0098, gross: float = -0.0208, **trial) -> tuple:
    economics, code = RC.economic_evidence(*matched(level(markout, gross)))
    body = {"lane": RC.LANE_HF, "family": "f1", "parameters": {}, "mission_sha256": ER.MISSION_SHA256, **trial}
    return ({"trial_id": trial_id, "trial": body},
            {"trial_id": trial_id, "ordinal": ordinal, "outcome": "REJECTED", "reasons": ["EXECUTION_UNECONOMIC", "FEES_UNKNOWN"],
             "at": "2026-12-21T00:00:00Z", "economics": economics, "economics_code": code})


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
    # The gap: 3.06 cents measured round trip minus 0.98 cents gross markout, with the interval of the paired gross itself.
    gap = part["research_estimates"]["families"][0]
    assert (gap["attempts"], gap["measured"], gap["evidence_label"]) == (1, 1, "DEVELOPMENT_ONLY")
    assert gap["unmeasured_codes"] == [] and gap["economics"].pop("paired_sha256")
    assert gap["economics"] == {"gross_markout_cents": 0.98, "markout_lower_cents": 0.76, "markout_upper_cents": 1.2, "round_trip_cost_cents": 3.06,
                                "gap_cents": 2.08, "gap_low_cents": 1.78, "gap_high_cents": 2.38, "net_after_adverse_cents": -3.08,
                                "signals": 150, "priced_signals": 150, "unpriced_exits": 0, "fees": "UNKNOWN"}
    # Selection: the fills that could not be priced had the larger (or smaller) moves. Subtracting the priced gross from the mean of
    # every signal would claim 3.5 (or, inverted, a negative) cents of cost; the same opportunities cost 1.5 cents.
    for own, missed in ((0.01, 0.09), (0.06, -0.09)):
        report, digest, twin = matched(level(own, own - 0.015) + level(missed, None, 17))
        everything = report["test"]["mean_signed_markout"]["mean"] - report["economics"]["100"]["gross_per_share"]["mean"]
        fact, code = RC.economic_evidence(report, digest, twin)
        assert code is None and fact["round_trip_cost_cents"] == 1.5 and abs(everything * 100 - 1.5) > 1.9
        assert (fact["signals"], fact["priced_signals"]) == (201, 150) and fact["gross_markout_cents"] == round(own * 100, 4)
    # No matched evidence, no figure: the reason is a closed code and never a zero.
    good, digest, twin = matched(level(0.005, -0.01, 34))
    assert RC.economic_evidence(good, digest, twin)[0]["round_trip_cost_cents"] == 1.5

    def none(code: str, report=good, sha=digest, raw_twin=twin) -> None:
        assert RC.economic_evidence(report, sha, raw_twin) == (None, code)

    def forged(**change) -> bytes:
        return RC.canonical({**json.loads(twin), **change})
    none("PAIRED_EVIDENCE_MISSING", raw_twin=None)
    none("PAIRED_EVIDENCE_INVALID", sha="0" * 64)  # another report's receipt
    for change in ({"schema_id": "x"}, {"trial_id": "0" * 64}, {"card_id": "0" * 64}, {"threshold": "0.5"}, {"horizon_seconds": 30}, {"protocol_sha256": "0" * 64},
                   {"plan_sha256": "0" * 64}, {"external_dataset_id": "y"}, {"fees": "0"}, {"notional_usdc": "500"}, {"fill_rule": "EXACT_V2"},
                   {"opportunities_sha256": None}, {"extra": 1}, {"hours": None}, {"hours": [[0, 1]]}, {"population": None}):
        none("PAIRED_EVIDENCE_INVALID", raw_twin=forged(**change))
    for bad in (b"", b"[]", b"\xff", b"[" * 100000):
        none("PAIRED_EVIDENCE_INVALID", raw_twin=bad)
    hours, population = json.loads(twin)["hours"], json.loads(twin)["population"]
    for change in ({"hours": hours[:2]}, {"hours": hours[::-1]}, {"hours": [hours[0], hours[0], hours[2]]}, {"hours": [[0, 34, "1", "nan"], *hours[1:]]},
                   {"hours": [[0, 34, hours[0][2], "9"], *hours[1:]]}, {"hours": [[0, 34, "9", hours[0][3]], *hours[1:]]}, {"hours": [[0, True, "0", "0"], *hours[1:]]},
                   *({"population": dict(population, **{k: population[k] + 1})} for k in population), {"population": {**population, "priced": -1}},
                   {"population": dict(population, excluded=1, abstained=5)}, {"population": dict(population, abstained=5, censored=0)},
                   {"population": dict(population, abstained=3, filtered=1)}, {"population": dict(population, priced=101, unpriced_entry=1)}):
        none("PAIRED_POPULATION_MISMATCH", raw_twin=forged(**change))
    none("PAIRED_POPULATION_MISMATCH", raw_twin=forged(hours=[[h, 2 * n, str(2 * float(m)), str(2 * float(g))] for h, n, m, g in hours]))  # same means, twice the rows
    more = json.loads(json.dumps(good))
    more["economics"]["100"]["depth_short_or_censored"] = 1
    none("PAIRED_POPULATION_MISMATCH", report=more)
    none("STUDY_NOT_ADEQUATE", *matched(level(0.005, -0.01, 34), "INADEQUATE_DATA"))
    none("PRICED_SAMPLE_TOO_SMALL", *matched(level(0.005, -0.01, 33)))
    none("PRICED_SAMPLE_TOO_SMALL", *matched([(0, 0.005, -0.01)] * 200))  # one hour has no clustered interval
    none("PRICED_SAMPLE_TOO_SMALL", *matched(level(0.005, None, 50)))  # nothing could be filled: unknown, not a zero cost
    none("PRICED_COVERAGE_TOO_LOW", *matched(level(0.005, -0.01, 50) + level(0.005, None, 50)))
    for gross in (0.005, 0.02):  # a "cost" of zero or below is no measurement of a round trip
        none("PAIRED_COST_NOT_POSITIVE", *matched(level(0.005, gross, 50, slip=0.0022)))
    assert RC.economic_evidence(*matched(level(0.005, -0.01, 50) + level(0.005, None, 10), exits=30))[0]["unpriced_exits"] == 30
    missing = study("2" * 64, 1)
    missing[1].update(economics=None, economics_code="PAIRED_EVIDENCE_MISSING")
    assert ER.family_gaps(state(missing))[0] == {"family": "f1", "attempts": 1, "measured": 0, "unmeasured_codes": ["PAIRED_EVIDENCE_MISSING"],
                                                 "evidence_label": "DEVELOPMENT_ONLY", "best_trial_id": None, "economics": None}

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
    # A joint study counts every hypothesis it claims, not one run; its search report changes no figure and stays out of the operator section.
    allocated = {"new_intents": 3, "cumulative_nominal": "0.060000"}
    joint = state(study("1" * 64, 0), study("2" * 64, 1, kind="JOINT", allocation=allocated, evidence_label=RC.EXPLORATORY))
    plain, found = review(on=joint), review(on=joint, discovery={"decisions": []})
    assert plain["attempts"] == {"trials": 4, "exploratory": 3, "cumulative_nominal": "0.060000", "familywise_control_claimed": False}
    assert found == {**plain, "discovery": {"decisions": []}} and "discovery" not in {**plain, **ER.section(found)}
    assert dict(ER.section(found), review_sha256="") == dict(ER.section(plain), review_sha256="")  # only the digest of the whole review differs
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
