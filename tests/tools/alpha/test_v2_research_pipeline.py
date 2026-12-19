"""Offline V2 research pipeline: cohort, settlement/economics preparation and qualification bridge (synthetic bytes only)."""
from __future__ import annotations

from decimal import Decimal
import hashlib
import json
import socket

import pytest

from tests.tools.alpha import test_near_term_market_screener as S
from tools.alpha import run_v2_research_pipeline as P

N, PS, NOW, SEC = S.N, P.PS, S.V2_NOW, S.N.NS


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))


def row(mid, *, event=None, **changes):
    m = S.v2_market(mid, outcomes='["Reds","Blues"]', question=f"Who wins {mid}?", description=f"Resolves on the official result of {mid}.",
                    resolutionSource="https://example.test/result", events=[{"id": str(event or 9000 + mid)}])
    m["clobTokenIds"] = json.dumps(m["positionIds"])  # live V2 rows list the positions as token ids
    return {**m, **changes}


def archive(tmp_path, rows, *, at=NOW, change=lambda b, n: b, runner=S.pipeline_execute):
    """One verified synthetic archive decided ``at``; its books carry that time."""
    return runner(tmp_path, [rows], clock=at, change_book=lambda b, n=0: change(dict(b, timestamp=str(at // 10**6)), n))[0]


def command(capsys, *argv):
    code = P.main([str(a) for a in argv])
    out = capsys.readouterr()
    assert out.err == "" and out.out.count("\n") == 1
    result = json.loads(out.out)
    assert (code == 0) == (result["status"] in ("WRITTEN", "VERIFIED")) and result["network_attempts"] == 0
    return result


def refused(capsys, reason, *argv):
    assert command(capsys, *argv) == {"status": "REFUSED", "reason": reason, "network_attempts": 0}


def test_v2_pipeline_cohort_and_capture(tmp_path, capsys):
    first = archive(tmp_path, [row(1), row(2), row(3)], change=lambda b, n: dict(b, timestamp=str(NOW // 10**6 - 30001)) if n == 4 else b)
    again = archive(tmp_path, [row(1), row(4, event=9003), row(5)], at=NOW + 20 * SEC)
    out = tmp_path / "cohort"
    result = command(capsys, "prepare", "--synthetic", again, "--synthetic", first, "--out", out)
    assert (result["origin"], result["claim"]) == (P.SYNTHETIC, "RESEARCH_ONLY")
    document = json.loads((out / "cohort.json").read_bytes())
    core, samples = document["core"], document["core"]["samples"]
    # Decision-time order, whatever the argument order; the earliest usable market of an event is its only sample.
    assert [(s["market"]["market_id"], s["event_group"]) for s in samples] == [("1", "event:9001"), ("3", "event:9003"), ("5", "event:9005")]
    assert [a["decided_at"] for a in core["archives"]] == sorted(a["decided_at"] for a in core["archives"])
    states = {k: v for k, v in core["market_states"].items() if v}
    assert states == {"CANDIDATE": 3, "STALE_AT_RECEIPT": 1, "EVENT_GROUP_REPEATED": 2}
    down = core["denominators"]
    assert (down["archives"], down["selected"], down["attempted"], down["refused"], down["unobserved"]) == (2, 6, 6, 3, 0)
    assert (down["raw_rows"], down["requests"], down["book_requests"], down["eligible_event_groups"]) == (6, 13, 11, 4)
    assert core["external_universe_completeness"] == "UNPROVEN" and not core["sealed_before_outcome_proven"] and not core["source_origin_proven"]
    one = samples[0]
    source = row(1)
    assert one["market"] == {"market_id": "1", "condition_id": source["conditionId"], "token_ids": source["positionIds"]}
    assert [(x["outcome_index"], x["outcome"], x["position_id"]) for x in one["legs"]] == [(0, "Reds", source["positionIds"][0]),
                                                                                        (1, "Blues", source["positionIds"][1])]
    assert one["rule_text_sha256"] == hashlib.sha256(source["description"].encode()).hexdigest()
    assert one["cutoff"] == source["endDate"] and one["decided_at"] < one["cutoff"]
    assert one["archive_manifest_sha256"] == N.digest((first / "op-000001/manifest.json").read_bytes())
    assert len(core["archives"][0]["sources"]) == 6 and {"raw_sha256", "receipt_sha256"} <= set(core["archives"][0]["sources"][0])
    # A discovery snapshot is never presented as a capture.
    assert one["snapshot_kind"] == "DISCOVERY_DECISION_SNAPSHOT" and one["capture_handoff"]["status"] == "UNSUPPORTED"
    assert set(one["capture_handoff"]["missing"]) == set(P.CAPTURE_MISSING) and one["capture_handoff"]["not_after"] == one["cutoff"]
    assert document["authority"] == P.AUTHORITY and not any(document["authority"][k] for k in ("execution_eligible", "study_admission"))
    assert command(capsys, "verify", "prepare", "--synthetic", first, "--synthetic", again, "--out", out)["document_id"] == document["document_id"]
    # Position order inside the source row fixes the outcome index, not the numeric order used to request books.
    flipped = archive(tmp_path, [row(7, positionIds=["1015", "1014"], clobTokenIds='["1015","1014"]')])
    legs = P.build("prepare", [], [flipped])["core"]["samples"][0]["legs"]
    assert [(x["outcome"], x["position_id"]) for x in legs] == [("Reds", "1015"), ("Blues", "1014")]

    # Every unusable market is counted under one reason and never becomes a sample.
    for rows, change, state in (
            ([row(1, events=None)], lambda b, n: b, "EVENT_IDENTITY_AMBIGUOUS"),
            ([row(1, events=[{"id": "1"}, {"id": "2"}])], lambda b, n: b, "EVENT_IDENTITY_AMBIGUOUS"),
            ([row(1, events=[{"id": ""}])], lambda b, n: b, "EVENT_IDENTITY_AMBIGUOUS"),
            ([row(1, description="  ")], lambda b, n: b, "RULE_TEXT_MISSING"), ([row(1, description=None)], lambda b, n: b, "RULE_TEXT_MISSING"),
            ([row(1, description=7)], lambda b, n: b, "RULE_TEXT_MISSING"),
            ([row(1)], lambda b, n: dict(b, asks=[]), "EMPTY_OR_ONE_SIDED"), ([row(1)], lambda b, n: dict(b, version="v1"), "BOOK_UNUSABLE")):
        core = P.build("prepare", [], [archive(tmp_path, rows, change=change)])["core"]
        assert core["samples"] == [] and {k for k, v in core["market_states"].items() if v} == {state}
    # A market whose decision is at or after its cutoff is refused even with two good books.
    opened = P._opened(first, P.SYNTHETIC)
    item = opened["selected"][0]
    legs = P._legs(opened, item)
    assert P._market_state(opened, item, legs, set()) == "CANDIDATE"
    assert P._market_state(dict(opened, evaluated=item[3]), item, legs, set()) == "POST_CUTOFF_DECISION"

    # Identity conflicts, repeats, mixed origins, other profiles and tampering stop everything.
    base = row(1)
    for conflict in (row(1, event=77), row(1, outcomes='["Blues","Reds"]'), row(1, conditionId="0x" + format(99, "064x")),
                     row(1, positionIds=["1003", "1002"], clobTokenIds='["1003","1002"]'), row(8, conditionId=base["conditionId"]),
                     row(8, positionIds=base["positionIds"], clobTokenIds=base["clobTokenIds"])):
        refused(capsys, "IDENTITY_CONFLICT", "prepare", "--synthetic", first, "--synthetic", archive(tmp_path, [conflict], at=NOW + SEC),
                "--out", tmp_path / "never")
    refused(capsys, "ARCHIVE_REPEATED", "prepare", "--synthetic", first, "--synthetic", first, "--out", tmp_path / "never")
    refused(capsys, "MIXED_EVIDENCE_ORIGIN", "prepare", "--synthetic", first, "--recorded", again, "--out", tmp_path / "never")
    refused(capsys, "ARCHIVES_MISSING", "prepare", "--out", tmp_path / "never")
    legacy = S.execute(tmp_path, [[S.market(1)]])[0]
    refused(capsys, "ARCHIVE_UNVERIFIED", "prepare", "--synthetic", legacy, "--out", tmp_path / "never")
    S.reseal(again, manifest_change=lambda x: x["tokens"][0].update(best_ask="0.10"))
    refused(capsys, "ARCHIVE_UNVERIFIED", "prepare", "--synthetic", again, "--out", tmp_path / "never")
    raw = first / "op-000001/raw-02.bin"
    raw.write_bytes(raw.read_bytes() + b" ")
    refused(capsys, "ARCHIVE_UNVERIFIED", "verify", "prepare", "--synthetic", first, "--out", out)
    assert not (tmp_path / "never").exists()


def final_page(sample_row, winner=0, **changes):
    return {**sample_row, "closed": True, "umaResolutionStatus": "resolved", "closedTime": "2026-12-19T13:00:00Z",
            "outcomePrices": json.dumps(["1", "0"] if winner == 0 else ["0", "1"]), **changes}


def message(sample_row, winner=0, **changes):
    return {"event_type": "market_resolved", "market": sample_row["conditionId"], "assets_ids": sample_row["positionIds"],
            "winning_asset_id": sample_row["positionIds"][winner], "winning_outcome": ["Reds", "Blues"][winner],
            "timestamp": str(int(NOW // 10**6) + 3600_000), **changes}


def evidence(tmp_path, rows, origin=P.SYNTHETIC):
    """rows: (source, market id, document or bytes, received_at)."""
    root = tmp_path / f"evidence-{len(list(tmp_path.iterdir()))}"
    root.mkdir()
    listed = []
    for i, (source, market_id, document, received) in enumerate(rows, 1):
        raw = document if type(document) is bytes else json.dumps(document).encode()
        (root / f"raw-{i:02d}.bin").write_bytes(raw)
        listed.append({"source": source, "market_id": market_id, "received_at": received, "raw_file": f"raw-{i:02d}.bin",
                       "raw_sha256": hashlib.sha256(raw).hexdigest()})
    (root / "evidence.json").write_bytes(N.canonical({"schema_id": P.EVIDENCE_SCHEMA, "origin": origin, "rows": listed}) + b"\n")
    return root


def test_v2_pipeline_settlement_and_economics(tmp_path, capsys):
    source, after = row(1), "2099-01-01T00:00:00Z"
    root = archive(tmp_path, [source], change=S.asking("0.29"))
    cohort = tmp_path / "cohort"
    command(capsys, "prepare", "--synthetic", root, "--out", cohort)
    sample = json.loads((cohort / "cohort.json").read_bytes())["core"]["samples"][0]
    # Times in the fixtures must follow the decision.
    closed = N.utc(NOW + 3600 * SEC)

    def settled(*documents):
        rows = [(("CLOB_MARKET_CHANNEL" if "event_type" in d else "GAMMA_MARKET") if type(d) is dict else "GAMMA_MARKET", "1", d, after)
                for d in documents]
        found = P._evidence(evidence(tmp_path, rows), P.SYNTHETIC, [sample])
        result = P._resolution(sample, found["1"])
        assert result["canonical_settlement"] is False and result["missing"] == list(P.SETTLEMENT_MISSING)
        assert (result["winning_position_id"] is None) == (result["status"] != "CANDIDATE_UNVERIFIED")
        return result
    for winner in (0, 1):
        result = settled(final_page(source, winner, closedTime=closed), message(source, winner))
        assert (result["status"], result["reason"]) == ("CANDIDATE_UNVERIFIED", "V2_FINALITY_SEMANTICS_UNDOCUMENTED")
        assert (result["winning_outcome_index"], result["winning_position_id"]) == (winner, source["positionIds"][winner])
        assert result["received_at"] == after and len(result["raw_sha256"]) == 2
    page, named = final_page(source, closedTime=closed), message(source)
    refusals = [
        ((page,), "WINNER_NOT_NAMED"),  # prices 1/0 alone are not a named winner
        ((named,), "SETTLEMENT_RULE_UNPROVEN"), ((dict(page, umaResolutionStatus="proposed"), named), "FINALITY_NOT_STATED"),
        ((dict(page, umaResolutionStatus=None), named), "FINALITY_NOT_STATED"), ((dict(page, closed=False), named), "FINALITY_NOT_STATED"),
        ((final_page(source, 1, closedTime=closed), named), "SETTLEMENT_CONFLICT"),
        ((dict(page, outcomePrices='["0.5","0.5"]'), named), "SETTLEMENT_PAYOUT_NOT_FULL"),
        ((dict(page, outcomePrices='["0.99","0.01"]'), named), "SETTLEMENT_PAYOUT_NOT_FULL"),
        ((dict(page, description="Other rules."), named), "SETTLEMENT_RULE_CHANGED"), ((dict(page, question="Other?"), named), "SETTLEMENT_RULE_CHANGED"),
        ((dict(page, conditionId="0x" + "1" * 64), named), "WRONG_MARKET"), ((dict(page, id="2"), named), "WRONG_MARKET"),
        ((dict(page, version="v1"), named), "POSITION_MAPPING_CHANGED"), ((dict(page, outcomes='["Blues","Reds"]'), named), "POSITION_MAPPING_CHANGED"),
        ((dict(page, positionIds=source["positionIds"][::-1]), named), "POSITION_MAPPING_CHANGED"),
        ((page, message(source, winning_outcome="Blues")), "OUTCOME_LABEL_CONFLICT"),
        ((page, message(source, winning_asset_id="424242")), "SETTLEMENT_ASSET_UNKNOWN"),
        ((page, message(source, market="0x" + "1" * 64)), "WINNER_NOT_NAMED"),
        ((dict(page, closedTime=N.utc(NOW - SEC)), named), "SETTLEMENT_NOT_AFTER_COMMITMENT"),
        ((page, message(source, timestamp=str(NOW // 10**6 - 1))), "SETTLEMENT_NOT_AFTER_COMMITMENT"),
        ((b"[]",), "WRONG_MARKET")]
    for documents, reason in refusals:
        result = settled(*documents)
        assert (result["status"], result["reason"]) == ("REFUSED", reason), (reason, result)
    early = P._evidence(evidence(tmp_path, [("GAMMA_MARKET", "1", page, N.utc(NOW + 60 * SEC)), ("CLOB_MARKET_CHANNEL", "1", named, after)]), P.SYNTHETIC, [sample])
    assert P._resolution(sample, early["1"])["reason"] == "SETTLEMENT_CLOCK_INCONSISTENT"
    onchain = P._evidence(evidence(tmp_path, [("POLYGON_CONDITION_RESOLVED", "1", {"payouts": [1, 0]}, after), ("GAMMA_MARKET", "1", page, after),
                                              ("CLOB_MARKET_CHANNEL", "1", named, after)]), P.SYNTHETIC, [sample])
    assert (P._resolution(sample, onchain["1"])["status"], P._resolution(sample, [])["status"]) == ("UNSUPPORTED", "NOT_OBSERVED")

    # The command seals the same conclusion, and admits only evidence of its own origin and cohort.
    inputs = ("--synthetic", root, "--cohort", cohort)
    good = evidence(tmp_path, [("GAMMA_MARKET", "1", page, after), ("CLOB_MARKET_CHANNEL", "1", named, after)])
    result = command(capsys, "settle", *inputs, "--evidence", good, "--out", tmp_path / "settled")
    assert result["counts"] == {"CANDIDATE_UNVERIFIED": 1} and result["settled_for_study"] == 0
    assert command(capsys, "verify", "settle", *inputs, "--evidence", good, "--out", tmp_path / "settled")["status"] == "VERIFIED"
    never = ("--out", tmp_path / "never")
    refused(capsys, "MIXED_EVIDENCE_ORIGIN", "settle", *inputs, "--evidence", evidence(tmp_path, [("GAMMA_MARKET", "1", page, after)], P.RECORDED), *never)
    refused(capsys, "EVIDENCE_OUTSIDE_COHORT", "settle", *inputs, "--evidence", evidence(tmp_path, [("GAMMA_MARKET", "2", page, after)]), *never)
    refused(capsys, "EVIDENCE_INVALID", "settle", *inputs, "--evidence", evidence(tmp_path, [("TOKEN_BALANCE", "1", page, after)]), *never)
    refused(capsys, "USAGE", "settle", *inputs, *never)
    (good / "raw-09.bin").write_bytes(b"{}")
    refused(capsys, "EVIDENCE_INVALID", "settle", *inputs, "--evidence", good, *never)
    (good / "raw-09.bin").unlink()
    (good / "raw-01.bin").write_bytes(b"{}")
    refused(capsys, "EVIDENCE_CHANGED", "settle", *inputs, "--evidence", good, *never)

    # Modelled cost: observed asks, upper fee bound, adverse slippage; every unknown dimension refuses.
    def costs(path, shares="10", operating=Decimal(0)):
        opened = P._opened(path, P.SYNTHETIC)
        return P._costs(opened, opened["selected"][0], Decimal(shares), operating)[0]
    cost = costs(root)
    assert (cost["status"], Decimal(cost["principal_usdc"]), Decimal(cost["fee_upper_usdc"])) == ("MODELED_UPPER_COST", Decimal("2.9"), Decimal("0.103"))
    assert cost["cost_upper_usdc_per_share_by_adverse"] == {"0.01": "0.310300", "0.03": "0.330300"}
    assert "FILL_PROBABILITY" in cost["not_modeled"]
    assert costs(root, operating=Decimal(1))["cost_upper_usdc_per_share_by_adverse"]["0.01"] == "0.410300"
    two = archive(tmp_path, [source], change=lambda b, n: dict(b, asks=[{"price": "0.50", "size": "4"}, {"price": "0.60", "size": "50"}]))
    assert Decimal(costs(two)["principal_usdc"]) == Decimal("5.6") and Decimal(costs(two)["fee_upper_usdc"]) == 4 * Decimal("0.0125") + 6 * Decimal("0.012")
    for path, kwargs, reason in (
            (two, dict(shares="55"), "DEPTH_BELOW_SIZE"), (root, dict(shares="4"), "BELOW_BOOK_MINIMUM_SHARES"),
            (root, dict(operating=None), "OPERATING_COST_UNKNOWN"),
            (archive(tmp_path, [row(1, feeSchedule=None)]), {}, "FEE_UNKNOWN"), (archive(tmp_path, [row(1, secondsDelay=None)]), {}, "DELAY_UNKNOWN"),
            (archive(tmp_path, [row(1, orderMinSize="50")]), {}, "BELOW_GAMMA_MINIMUM_NOTIONAL")):
        cost = costs(path, **kwargs)
        assert (cost["status"], cost["reasons"], cost["cost_upper_usdc_per_share_by_adverse"]) == ("REFUSED", [reason], None)
    assert "ORDER_DELAY" in costs(archive(tmp_path, [row(1, secondsDelay=3)]))["not_modeled"]


def test_v2_pipeline_qualification_bridge(tmp_path, capsys):
    root = archive(tmp_path, [row(1), row(2)], change=S.asking("0.29"))
    cohort = tmp_path / "cohort"
    command(capsys, "prepare", "--synthetic", root, "--out", cohort)
    source, after = row(1), "2099-01-01T00:00:00Z"
    proof = evidence(tmp_path, [("GAMMA_MARKET", "1", final_page(source, closedTime=N.utc(NOW + 3600 * SEC)), after),
                                ("CLOB_MARKET_CHANNEL", "1", message(source), after)])
    before = {p: p.read_bytes() for folder in (root, cohort, proof) for p in folder.rglob("*") if p.is_file()}
    out = tmp_path / "report"
    inputs = ("--synthetic", root, "--cohort", cohort, "--evidence", proof, "--shares", "10", "--operating-cost-usd", "0")
    assert command(capsys, "report", *inputs, "--out", out)["qualification"] == "NOT_QUALIFIED_PREPARATION_ONLY"
    assert command(capsys, "verify", "report", *inputs, "--out", out)["status"] == "VERIFIED"
    assert before == {p: p.read_bytes() for p in before} and [p.name for p in out.iterdir()] == ["report.json"]  # no journal, no other file
    core = json.loads((out / "report.json").read_bytes())["core"]
    found = core["qualification"]
    # Thresholds are the native ones, and even a full set of modelled costs and a named winner satisfy none of them.
    assert (PS.MIN_EVENTS, PS.COVERAGE, PS.HURDLE, PS.MEASURE) == (200, Decimal("0.90"), Decimal("0.01"), "net_usdc_per_intended_share")
    gates = {g["gate"]: g for g in found["gates"]}
    assert len(gates) == 9 and {g["state"] for g in gates.values()} == {"MISSING"}
    assert gates["INDEPENDENT_EVENT_GROUPS_SCORED"]["need"] == ">=200" and gates["SCORED_COVERAGE"]["need"] == ">=0.90"
    assert gates["DEPTH_FOR_SIZE_OF_TRADED"]["need"] == ">=0.90" and gates["FORECAST_AND_MARKET_BRIER_ON_SAME_EVENTS"]["need"] == "model <= market"
    assert gates["ONE_SIDED_95_LOWER_BOUND_NET_USDC_PER_INTENDED_SHARE"]["need"] == ">=0.01 at adverse 0.01 and 0.03"
    assert gates["EXACT_FEES_AND_ALL_COSTS_KNOWN"]["have"] is False and found["bounded_fee_counts_as_exact"] is False
    assert gates["FINAL_SETTLEMENT"]["have"] == 0 and core["settlement_counts"] == {"CANDIDATE_UNVERIFIED": 1, "NOT_OBSERVED": 1}
    assert (found["cohort_groups"], found["modeled_cost_groups"], found["enrolment_floor_at_coverage"]) == (2, 2, 223)
    assert "NATIVE_ENROLMENT_ACCEPTS_YES_NO_LABELS_ONLY" in found["native_refusals"]
    plan = found["next_operation"]
    assert plan["status"] == "NOT_STARTED_NOT_AUTHORIZED" and plan["per_run_ceiling"]["requests"] == 26
    assert plan["measured_basis"] is None and plan["discovery_runs_at_measured_yield"] is None  # fixtures give no yield
    assert [line.split(":")[0] for line in plan["before_any_request"]] == ["RIGHTS", "OWNER", "RELEASE", "CAPTURE", "SETTLEMENT", "QUALIFICATION"]
    measured = P._plan(P.RECORDED, 1, {"archives": 1, "requests": 4}, 223)
    assert (measured["discovery_runs_at_measured_yield"], measured["discovery_request_ceiling"]) == (223, 5798)
    assert P._plan(P.RECORDED, 0, {"archives": 1, "requests": 4}, 223)["discovery_runs_at_measured_yield"] is None
    # Even a very large cohort stays a preparation.
    large = P._qualification({"samples": [0] * 500, "origin": P.SYNTHETIC, "denominators": {"archives": 1, "requests": 1}}, {"settled_for_study": 0}, [])
    assert large["status"] == "NOT_QUALIFIED_PREPARATION_ONLY" and {g["state"] for g in large["gates"]} == {"MISSING"}
    never = ("--out", tmp_path / "never")
    for shares in ("0", "0.5", "-1", "NaN", "ten"):
        refused(capsys, "SHARES_INVALID", "report", "--synthetic", root, "--cohort", cohort, "--shares", shares, *never)
    refused(capsys, "OPERATING_COST_INVALID", "report", "--synthetic", root, "--cohort", cohort, "--shares", "5", "--operating-cost-usd", "free", *never)
    refused(capsys, "USAGE", "report", "--synthetic", root, "--cohort", cohort, *never)
    other = archive(tmp_path, [row(5)])
    refused(capsys, "COHORT_MISMATCH", "report", "--synthetic", other, "--cohort", cohort, "--shares", "5", *never)
    edited = json.loads((out / "report.json").read_bytes())
    edited["core"]["qualification"]["status"] = "QUALIFIED"
    (out / "report.json").write_bytes(N.canonical(edited) + b"\n")
    refused(capsys, "OUTPUT_MISMATCH", "verify", "report", *inputs, "--out", out)


def test_v2_pipeline_boundary_regression(tmp_path, capsys, monkeypatch):
    from src.live_pilot.structural import assess_capture
    from tools.alpha import run_operational_completion as operational
    yes_no = [row(i, outcomes='["Yes","No"]') for i in (1, 2)]  # the first V2 profile admits only these labels
    roots = [archive(tmp_path, yes_no, runner=run) for run in (S.v2_execute, S.priority_execute, S.pipeline_execute)]
    before = {p: p.read_bytes() for root in roots for p in root.rglob("*") if p.is_file()}
    for index, (root, status) in enumerate(zip(roots, (N.V2_VERIFIED, N.V2_PRIORITY_VERIFIED, N.V2_PIPELINE_VERIFIED))):
        assert N.verify(root)["status"] == status
        out = tmp_path / f"out-{index}"
        one = command(capsys, "prepare", "--synthetic", root, "--out", out)
        two = command(capsys, "prepare", "--synthetic", root, "--out", tmp_path / f"twin-{index}")
        assert one == two and (out / "cohort.json").read_bytes() == (tmp_path / f"twin-{index}/cohort.json").read_bytes()
        assert one["market_states"]["CANDIDATE"] == 2
        refused(capsys, "OUTPUT_EXISTS", "prepare", "--synthetic", root, "--out", out)  # never overwritten
        # Existing consumers read neither the archive nor the cohort.
        for path in (root, out):
            assert assess_capture(path)["status"] == "NO_TRADE"
            monkeypatch.setattr(operational, "_release", lambda: "de29d0c3af91c2514f025a10f262aa7884ddad29")
            with pytest.raises(PS.StudyStop, match="COHORT_INVALID"):
                operational.cohort_freeze("SCREENER", path, tmp_path / f"frozen-{index}-{path.name}", None)
    assert before == {p: p.read_bytes() for root in roots for p in root.rglob("*") if p.is_file()}
    root = roots[2]
    for out in (root, root / "op-000001/new", tmp_path):
        refused(capsys, "OUTPUT_OVERLAPS_INPUT", "prepare", "--synthetic", root, "--out", out)
    for out in (P.REPO / "leak", "relative/out"):
        assert command(capsys, "prepare", "--synthetic", root, "--out", out)["status"] == "REFUSED"
    assert not (P.REPO / "leak").exists()
    link = tmp_path / "link"
    try:
        link.symlink_to(tmp_path / "out-0", target_is_directory=True)
    except OSError:
        pass  # Windows without the symlink right
    else:
        assert command(capsys, "prepare", "--synthetic", root, "--out", link / "x")["status"] == "REFUSED"
    (tmp_path / "out-2" / "extra.txt").write_text("x")
    refused(capsys, "OUTPUT_MISMATCH", "verify", "prepare", "--synthetic", root, "--out", tmp_path / "out-2")
    for argv in ((), ("run",), ("prepare",), ("prepare", "--network"), ("verify",)):
        assert command(capsys, *argv)["status"] == "REFUSED"
    assert command(capsys, "prepare", "--synthetic", tmp_path / "secret-name", "--out", tmp_path / "never") == \
        {"status": "REFUSED", "reason": "ARCHIVE_UNVERIFIED", "network_attempts": 0}  # the path is not echoed
    text = (P.REPO / "tools/alpha/run_v2_research_pipeline.py").read_text(encoding="utf-8")
    for word in ("urllib", "http.client", "requests.get", "socket", "subprocess", "eval(", "exec(", "os.environ", "N.run("):
        assert word not in text
