"""V2 prospective campaign: prospective seal, orientation and costs, native qualification bridge (synthetic values only)."""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import socket

import pytest

from src.data_layer.analytical_research import operational_research_session as ORS
from src.data_layer.analytical_research import prospective_study as PS
from src.data_layer.analytical_research import v2_prospective_campaign as C

RELEASE, METHOD, PIPELINE, RECORD = "a" * 40, "b" * 64, "c" * 64, "d" * 64
START = datetime(2026, 12, 20, tzinfo=timezone.utc)
FROZEN = "2026-12-19T12:00:00Z"
RULE = {"schema_id": PS.RULE_SCHEMA, "rule": PS.DECISION, "min_edge": "0.05", "tick": "0.01"}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))


def at(seconds: float) -> str:
    return C._stamp(START + timedelta(seconds=seconds))


def condition(i: int) -> str:
    """A structured V2 binary condition id: module 1, a 128-bit base, every later field zero."""
    return "0x" + format((1 << 248) | ((0xABC0000 + i) << 120), "064x")


def protocol(**native) -> dict:
    development = [{"event_group": f"event:dev-{i}", "market_id": str(90_000 + i), "decided_at": f"2026-0{1 + 2 * i}-10T00:00:00Z",
                    "known_at": f"2026-0{1 + 2 * i}-20T00:00:00Z", "net_usdc_per_intended_share": "0.1"} for i in range(2)]
    value = {"schema_id": PS.PROTOCOL_SCHEMA, "study_label": "fixture-campaign", "release": RELEASE, "corpus_class": PS.CORPUS_CLASS,
             "evidence_origin": PS.FIXTURE, "method": {"method_id": "fixture-method", "method_sha256": METHOD}, "pipeline_sha256": PIPELINE,
             "decision_rule": RULE, "decision_rule_sha256": PS.digest(RULE), "event_group_key": "event_id", "measure": PS.MEASURE,
             "window": {"starts_at": at(0), "ends_at": at(3 * 86400), "longest_horizon_seconds": 7200, "grace_seconds": 86400},
             "split": {"development_start": "2026-01-01T00:00:00Z", "selection_start": "2026-02-01T00:00:00Z",
                       "development_end": "2026-04-01T00:00:00Z", "embargo_seconds": 30 * 86400},
             "development": development, "size": {"shares": 10, "min_price": "0.05", "max_price": "0.95"}, "target_mean": "0.15",
             "enrolment_target": 223, "expected_events": 300, "cadence_seconds": 300, "max_capture_failures": 5, "fixed_study_cost_usd": "2.23",
             "cost_model_id": "costmodel:sha256:" + "e" * 64, **native}
    return {"schema_id": C.PROTOCOL_SCHEMA, "source_contract_sha256": C.SOURCE_CONTRACT_SHA256, "orientation": C.ORIENTATION,
            "selection": C.SELECTION, "limits": {"max_pages": 20, "max_markets": 32, "min_lead_seconds": 900}, "refusals": C.REFUSALS,
            "native": value}


RATES = {"sports": ["0.05"], "politics": ["0.01", "0.05"], "geopolitics": ["0"], "other/general": ["0.05"]}
WORKFLOW = {"prepare_seconds": 15, "batch_seconds": 180, "review_seconds": 90, "record_seconds": 15}


def fee_policy(**changes) -> dict:
    return {"schema_id": C.FEE_POLICY_SCHEMA, "policy_id": "fixture-fee-review", "documentation": C.FEE_DOCUMENTATION, "formula": C.FEE_FORMULA,
            "unit": C.FEE_UNIT, "quantum": C.FEE_QUANTUM, "midpoint": "BOUNDED_NOT_EXACT", "rates": RATES, "page_sha256": "8" * 64,
            "reviewer": "fixture fee reviewer", "review_record_sha256": "9" * 64, "reviewed_at": "2026-12-19T00:00:00Z",
            "valid_until": "2026-12-26T00:00:00Z", **changes}


def protocol_v2(policy: dict | None = None, **native) -> dict:
    found = protocol(**native)
    return {**found, "schema_id": C.PROTOCOL_SCHEMA_V2, "limits": {**found["limits"], "max_markets": 1},
            "fee_policy_sha256": PS.digest(policy or fee_policy()),
            "producer": {"contract": C.P2_CONTRACT, "labels": ["Yes", "No"], "reviewer": "SIDE27", "workflow": WORKFLOW}}


def level(price: str, size: str = "100", rate: str = "0.05") -> dict:
    """One ask with the dated fee formula; the fee is exact only when one share needs no rounding."""
    fee = Decimal(rate) * Decimal(price) * (1 - Decimal(price))
    upper = fee.quantize(Decimal("0.00001"), rounding="ROUND_CEILING")
    return {"price": price, "size": size, "fee": C.plain(fee) if fee == upper else None, "fee_upper": C.plain(upper)}


def book(bid: str = "0.48", *asks: dict, min_shares: str = "5") -> dict:
    return {"best_bid": bid, "asks": list(asks) or [level("0.5")], "min_shares": min_shares}


def row(i: int, decided: float, **changes) -> dict:
    value = {"event_group": f"event:{i}", "market": {"market_id": str(i), "condition_id": condition(i), "token_ids": C.binary_positions(condition(i))},
             "labels": ["Reds", "Blues"], "cutoff": at(decided + 3600), "decided_at": at(decided), "question_sha256": "1" * 64,
             "rule_sha256": "2" * 64, "rule_text_sha256": "3" * 64, "seconds_delay": 0, "tick": "0.01", "min_notional": "1",
             "books": [book(), book()], **changes}
    return {"reference_p0": C.plain(C.reference(value)), **value}


class Journal:
    """Entries through the product's own writer and checker."""

    def __init__(self, found: dict | None = None):
        self.entries, self.state = [], C.new_state()
        if found is not None:
            self.add("FREEZE", {"protocol": found, "study_record_sha256": RECORD}, FROZEN)

    def add(self, kind: str, body: dict, moment: str) -> "Journal":
        item = C.entry(self.entries, kind, body, moment)
        self.state = C.apply(self.state, item)
        self.entries.append(item)
        return self

    def refuses(self, code: str, kind: str, body: dict, moment: str) -> None:
        with pytest.raises(PS.StudyStop, match=f"^{code}$"):
            C.apply(self.state, C.entry(self.entries, kind, body, moment))

    def forecast(self, group: str, p0: str, cost: str | None = "0.01", acceptance: dict | None = None) -> dict:
        event = self.state["events"][group]
        return {"event_group": group, "p0": p0, "reference_p0": event["reference_p0"], "source_sha256": "4" * 64, "method_sha256": METHOD,
                "cost_usd": cost, "acceptance": acceptance, "measure": C.measure(self.state["protocol"]["native"], event, p0)}


def enrol(number: int, started: float, rows: list, **changes) -> dict:
    return {"chunk": number, "chunk_sha256": format(number, "064x"), "evidence_origin": PS.FIXTURE, "started_at": at(started), "stop_reason": None,
            "events": rows, "refused": [], "unselected": {"INELIGIBLE": 3, "NOT_REACHED": 1}, **changes}


def acceptance(kind: str, subject: str, accepted_at: str, **changes) -> dict:
    return {"schema_id": ORS.ACCEPTANCE_SCHEMA, "acceptance_id": "fixture-acceptance", "accepted_by": "fixture reviewer", "subject_kind": kind,
            "subject_sha256": subject, "release": RELEASE, "evidence_origin": PS.CAPTURED, "accepted_at": accepted_at, **changes}


def verdict(event: dict, winner: int | None, resolved: str, **changes) -> dict:
    """A finalized payout in the shape the settlement session returns, plus the two fields the command adds."""
    payout = [500_000, 500_000] if winner is None else [C.DENOMINATOR * (winner == 0), C.DENOMINATOR * (winner == 1)]
    return {"event_group": event["event_group"], "market_id": event["market"]["market_id"], "condition_id": event["market"]["condition_id"],
            "committed_at": C.committed_at(event), "capture_sha256": event["chunk_sha256"], "rule_sha256": event["rule_sha256"],
            "status": "FINAL_NONBINARY" if winner is None else "FINAL_FULL", "reason": "PAYOUT_NOT_FULL" if winner is None else None,
            "payout": payout, "winning_index": winner, "resolved_at": resolved, "block_number": 7, "block_hash": "0x" + "5" * 64,
            "transaction_hash": "0x" + "6" * 64, "log_index": 1, "received_at": at(4 * 86400), "evidence_sha256": "7" * 64, **changes}


def test_v2_campaign_prospective_seal():
    found = protocol()
    C.validate_protocol(found)

    # The protocol is frozen before its window and before any decision; the native rules stay in force.
    def bad(code: str, change, moment: str = FROZEN) -> None:
        value = copy.deepcopy(found)
        change(value)
        with pytest.raises(PS.StudyStop, match=f"^{code}$"):
            Journal().add("FREEZE", {"protocol": value, "study_record_sha256": RECORD}, moment)
    bad("NOT_PROSPECTIVE", lambda p: None, at(0))
    bad("NOT_PROSPECTIVE", lambda p: None, at(86400))
    bad("SOURCE_CONTRACT_MISMATCH", lambda p: p.update(source_contract_sha256="0" * 64))
    bad("CAMPAIGN_PROTOCOL_INVALID", lambda p: p.update(orientation="OUTCOME_INDEX_1_IS_THE_EVENT"))
    bad("CAMPAIGN_PROTOCOL_INVALID", lambda p: p.update(selection="BEST_PRICE_FIRST"))
    bad("CAMPAIGN_PROTOCOL_INVALID", lambda p: p.update(refusals=[]))
    bad("CAMPAIGN_PROTOCOL_INVALID", lambda p: p.update(extra=1))
    bad("CAMPAIGN_PROTOCOL_INVALID", lambda p: p["native"].update(discovery_policy={}))  # a universe is observed, never declared
    bad("CAMPAIGN_PROTOCOL_INVALID", lambda p: p["native"]["window"].update(longest_horizon_seconds=7199))
    bad("LIMITS_INVALID", lambda p: p["limits"].update(max_markets=33))
    bad("PROTOCOL_POWER_INVALID", lambda p: p["native"].update(enrolment_target=222))
    bad("PROTOCOL_POWER_INVALID", lambda p: p["native"].update(target_mean="0.08"))  # a larger power need wins over 200
    bad("PROTOCOL_EMBARGO_INVALID", lambda p: p["native"]["split"].update(embargo_seconds=86400))
    bad("PROTOCOL_SPLIT_INVALID", lambda p: p["native"]["split"].update(selection_start="2026-05-01T00:00:00Z"))
    bad("PROTOCOL_DECISION_RULE_DIGEST_MISMATCH", lambda p: p["native"].update(decision_rule_sha256="0" * 64))
    bad("PROTOCOL_STOP_INVALID", lambda p: p["native"].update(max_capture_failures=6))

    journal = Journal(found)
    journal.refuses("JOURNAL_ORDER_INVALID", "FREEZE", {"protocol": found, "study_record_sha256": RECORD}, at(1))
    journal.refuses("CLOCK_REVERSED", "ENROL", enrol(1, 0, []), "2026-12-19T11:59:59Z")

    # A precommit witness is an outside record of this exact entry, made after it and before the window.
    sealed = PS.digest(journal.entries[0])
    good = acceptance(C.PRECOMMIT, sealed, "2026-12-19T13:00:00Z")
    for changed, code, moment in ((dict(good, subject_sha256="0" * 64), "WITNESS_INVALID", "2026-12-19T14:00:00Z"),
                                  (dict(good, subject_kind=C.CLOSED_SUBJECT), "WITNESS_INVALID", "2026-12-19T14:00:00Z"),
                                  (dict(good, release="f" * 40), "WITNESS_INVALID", "2026-12-19T14:00:00Z"),
                                  (dict(good, evidence_origin=PS.FIXTURE), "WITNESS_INVALID", "2026-12-19T14:00:00Z"),
                                  (dict(good, accepted_at="2026-12-19T11:00:00Z"), "WITNESS_TIME_INVALID", "2026-12-19T14:00:00Z"),
                                  (dict(good, accepted_at="2026-12-19T15:00:00Z"), "WITNESS_TIME_INVALID", "2026-12-19T14:00:00Z"),
                                  (good, "NOT_PROSPECTIVE", at(5))):
        journal.refuses(code, "WITNESS", {"acceptance": changed}, moment)
    journal.add("WITNESS", {"acceptance": good}, "2026-12-19T14:00:00Z")

    # Enrolment: inside the window, soon after the decision instant, each event group and chunk once, nothing hidden.
    first = enrol(1, 10, [row(1, 60), row(2, 70)], refused=[{"event_group": "event:3", "market_id": "3", "reason": "STALE_AT_RECEIPT"}])
    for changed, code, moment in (
            (dict(first, evidence_origin=PS.CAPTURED), "MIXED_EVIDENCE_ORIGIN", at(100)), (first, "ENROLMENT_LATE", at(361)),
            (dict(first, started_at="2026-12-19T23:59:59Z"), "WINDOW_CLOSED", at(100)), (dict(first, started_at=at(65)), "ENROLMENT_LATE", at(100)),
            (dict(first, events=[row(1, 60), row(1, 60)]), "EVENT_REPEATED", at(100)),
            (dict(first, events=[row(1, 60, event_group="event:dev-0")]), "EVENT_REPEATED", at(100)),
            (dict(first, events=[row(3, 60)]), "EVENT_REPEATED", at(100)),
            (dict(first, events=[row(1, 60, cutoff=at(60))]), "POST_CUTOFF_DECISION", at(100)),
            (dict(first, events=[row(1, 60, cutoff=at(90))]), "ENROLMENT_LATE", at(100)),
            (dict(first, events=[row(1, 60, cutoff=at(60 + 7300))]), "HORIZON_INVALID", at(100)),
            (dict(first, events=[row(i, 60) for i in range(1, 34)]), "JOURNAL_INVALID", at(100))):
        journal.refuses(code, "ENROL", changed, moment)
    journal.add("ENROL", first, at(100))
    journal.refuses("CHUNK_NOT_DISPOSED", "ENROL", enrol(3, 110, []), at(120))
    journal.refuses("CHUNK_NOT_DISPOSED", "ENROL", enrol(1, 110, []), at(120))
    journal.refuses("EVENT_REPEATED", "ENROL", enrol(2, 110, [row(1, 115)]), at(120))
    journal.refuses("EVENT_REPEATED", "ENROL", enrol(2, 110, [row(3, 115)]), at(120))  # a refused group never comes back

    # Forecast: one per enrolled event, committed within the native cadence, from the frozen method and rule.
    body = journal.forecast("event:1", "0.8")
    for changed, code, moment in (
            (body, "FORECAST_LATE", at(361)), (dict(body, event_group="event:3"), "EVENT_NOT_ENROLLED", at(110)),
            (dict(body, method_sha256="0" * 64), "METHOD_MISMATCH", at(110)), (dict(body, p0="1"), "FORECAST_INVALID", at(110)),
            (dict(body, reference_p0="0.5"), "REFERENCE_PRICE_MISMATCH", at(110)), (dict(body, p0="0.2"), "DECISION_RULE_MISMATCH", at(110)),
            (dict(body, measure=dict(body["measure"], filled="9")), "DECISION_RULE_MISMATCH", at(110)),
            (dict(body, acceptance=acceptance(C.FORECAST_SUBJECT, "0" * 64, at(105))), "FORECAST_ACCEPTANCE_INVALID", at(110)),
            (dict(body, acceptance=acceptance(C.FORECAST_SUBJECT, C.forecast_subject(body), at(111))), "FORECAST_ACCEPTANCE_INVALID", at(110))):
        journal.refuses(code, "FORECAST", changed, moment)
    journal.add("FORECAST", dict(body, acceptance=acceptance(C.FORECAST_SUBJECT, C.forecast_subject(body), at(105))), at(110))
    journal.refuses("FORECAST_REPEATED", "FORECAST", body, at(120))

    # A stopped or lost chunk is a counted failure; five end the campaign. The holdout closes before any result step.
    journal.refuses("JOURNAL_ORDER_INVALID", "RELEASE", {}, at(130))
    journal.refuses("JOURNAL_ORDER_INVALID", "RESULT", {"settlements": {}, "evaluation": {}}, at(130))
    journal.refuses("WINDOW_OPEN", "CLOSE", {"membership_sha256": C.membership(journal.state)}, at(130))
    stopped = copy.deepcopy(journal)
    for n in range(2, 7):
        stopped.add("ENROL", enrol(n, 200 * n, [], stop_reason="CHUNK_UNCERTAIN"), at(200 * n + 1))
    stopped.refuses("STOPPED_CAPTURE_FAILURES", "ENROL", enrol(7, 2000, []), at(2001))
    stopped.add("CLOSE", {"membership_sha256": C.membership(stopped.state)}, at(2002))
    end = 3 * 86400
    journal.refuses("MEMBERSHIP_MISMATCH", "CLOSE", {"membership_sha256": "0" * 64}, at(end))
    journal.add("CLOSE", {"membership_sha256": C.membership(journal.state)}, at(end))
    journal.refuses("JOURNAL_ORDER_INVALID", "ENROL", enrol(2, 110, []), at(end + 1))
    journal.refuses("JOURNAL_ORDER_INVALID", "FORECAST", journal.forecast("event:2", "0.8"), at(end + 1))
    journal.refuses("FIRST_LOOK_NOT_DUE", "RELEASE", {}, at(end + 7200 + 86400 - 1))  # one look, only after window, horizon and grace
    journal.add("WITNESS", {"acceptance": acceptance(C.CLOSED_SUBJECT, PS.digest(journal.entries[-1]), at(end + 10))}, at(end + 20))
    journal.add("RELEASE", {}, at(end + 7200 + 86400))

    # The chain re-reads to the same state; an edit, a gap, a reorder or a foreign link stops it.
    assert C.replay(journal.entries) == journal.state
    for edit in (lambda e: e[3].update(at=at(101)), lambda e: e.pop(2), lambda e: e.insert(2, e.pop(3)), lambda e: e[4].update(previous="0" * 64),
                 lambda e: e[0]["body"]["protocol"]["native"].update(target_mean="0.16")):
        entries = copy.deepcopy(journal.entries)
        edit(entries)
        with pytest.raises(PS.StudyStop):
            C.replay(entries)
    # Self-reported times never raise the class of the evidence: the fixture origin always wins.
    assert C.evidence_class(journal.state) == ("TECHNICAL_FIXTURE_MEASUREMENT", ["CONTROLLED_FIXTURE_ORIGIN"])
    recorded = copy.deepcopy(journal.state)
    recorded["protocol"]["native"]["evidence_origin"] = PS.CAPTURED
    assert C.evidence_class(recorded) == ("RECORDED_ORIGIN_UNPROVEN", ["FORECAST_NOT_INDEPENDENTLY_ACCEPTED"])
    recorded["witnesses"] = set()
    assert C.evidence_class(recorded)[1][:2] == ["PRECOMMIT_NOT_INDEPENDENTLY_HELD", "CLOSED_HOLDOUT_NOT_INDEPENDENTLY_HELD"]


def test_v2_campaign_orientation_and_cost():
    native = protocol()["native"]
    one = row(1, 60)
    C.validate_row(one)
    assert C.validate_row(dict(one, labels=["Over 2.5", "Under 2.5"]))["labels"] == ["Over 2.5", "Under 2.5"]  # display text stays as it is

    def refuses(code: str, **changes) -> None:
        with pytest.raises(PS.StudyStop, match=f"^{code}$"):
            C.validate_row({**one, **changes})
    swapped = dict(one["market"], token_ids=one["market"]["token_ids"][::-1])
    refuses("POSITION_ORDER_INVALID", market=swapped)
    refuses("POSITION_ORDER_INVALID", market=dict(one["market"], token_ids=C.binary_positions(condition(2))))
    for labels in (["Reds", "reds"], ["Reds", ""], ["Reds"], ["Reds", "Blues", "Draw"], ["Reds", 7]):
        refuses("LABELS_AMBIGUOUS", labels=labels)
    refuses("REFERENCE_PRICE_MISMATCH", reference_p0="0.5")
    refuses("REFERENCE_PRICE_MISMATCH", books=[book("0.40"), book()])
    refuses("CAPTURE_ROW_INVALID", books=[book()])
    refuses("CAPTURE_ROW_INVALID", books=[book("0.50"), book()])  # crossed
    refuses("CAPTURE_ROW_INVALID", books=[book("0.48", level("0.5"), level("0.5")), book()])
    refuses("CAPTURE_ROW_INVALID", books=[book("0.48", dict(level("0.5"), fee="0.0125", fee_upper="0.013")), book()])
    for bad in ("0x" + format((2 << 248) | (5 << 120), "064x"), "0x" + format(5, "064x")):
        with pytest.raises(PS.StudyStop, match="^MODULE_UNSUPPORTED$"):
            C.binary_positions(bad)
    for low_bits in (1, 1 << 8, 1 << 24, 1 << 104):  # outcome index, condition index, resolution chain, arity
        with pytest.raises(PS.StudyStop, match="^CONDITION_LAYOUT_UNSUPPORTED$"):
            C.binary_positions("0x" + format((1 << 248) | (5 << 120) | low_bits, "064x"))

    # Index 0 is the event. A high forecast buys index 0, a low one index 1, at that position's own book.
    books = [book("0.48", level("0.5", "6"), level("0.6", "100")), book("0.38", level("0.4", "4"), level("0.9", "100"))]
    two = row(1, 60, books=books)
    high, low = C.measure(native, two, "0.8"), C.measure(native, two, "0.2")
    assert (high["side_index"], high["position_id"], high["limit_price"]) == (0, one["market"]["token_ids"][0], "0.75")
    assert (low["side_index"], low["position_id"], low["limit_price"]) == (1, one["market"]["token_ids"][1], "0.75")
    # 6 @ 0.5 and 4 @ 0.6; fee 0.05 * p * (1 - p) per share.
    assert (high["filled"], high["principal"], high["fee"], high["depth_for_size"]) == ("10", "5.4", "0.123", True)
    assert (low["filled"], low["principal"], low["fee"], low["depth_for_size"]) == ("4", "1.6", "0.048", False)  # thin, not refused
    assert C.measure(native, two, "0.5") == {**dict.fromkeys(high), "decision": "REFUSED", "reason": "EDGE_BELOW_RULE"}
    nothing = C.measure(native, row(1, 60, books=[book("0.48", level("0.9")), book()]), "0.8")  # reference 0.69, limit 0.75
    assert (nothing["decision"], nothing["filled"], nothing["fee"], nothing["depth_for_size"]) == ("TRADE", "0", "0", False)

    # Unknown stays unknown: a bounded fee, an unmodelled delay or a fractional level is refused before any outcome exists.
    bounded = level("0.501")
    assert bounded["fee"] is None and bounded["fee_upper"] is not None
    for changes, reason in (({"books": [book("0.48", bounded), book()]}, "FEE_NOT_EXACT"),
                            ({"books": [book("0.48", level("0.5", "2.5"), level("0.51")), book()]}, "FEE_NOT_EXACT"),
                            ({"books": [book("0.48", dict(level("0.5"), fee=None, fee_upper=None)), book()]}, "FEE_NOT_EXACT"),
                            ({"seconds_delay": None}, "DELAY_UNKNOWN"), ({"seconds_delay": 3}, "DELAY_NOT_MODELED"),
                            ({"tick": "0.1"}, "TICK_INCOMPATIBLE"), ({"books": [book(min_shares="11"), book()]}, "BELOW_BOOK_MINIMUM"),
                            ({"min_notional": "5.01"}, "BELOW_MINIMUM_NOTIONAL")):
        made = C.measure(native, row(1, 60, **changes), "0.8")
        assert (made["decision"], made["reason"], made["fee"]) == ("REFUSED", reason, None) and reason in C.REFUSALS

    # Only a full, later, correctly bound payout is a label; a split stays unscored.
    event = {**one, "chunk_sha256": "8" * 64, "forecast": None}
    won = C.native_settlement(event, verdict(event, 1, at(5000)))
    assert (won["status"], won["winning_token_id"]) == ("SETTLED", one["market"]["token_ids"][1])
    assert C.native_settlement(event, None)["reason"] == "SETTLEMENT_NOT_OBSERVED"
    assert C.native_settlement(event, verdict(event, None, at(5000)))["reason"] == "PAYOUT_NOT_FULL"
    assert C.native_settlement(event, verdict(event, 0, at(60)))["reason"] == "RESOLVED_BEFORE_COMMITMENT"
    for changes in ({"condition_id": condition(2)}, {"capture_sha256": "9" * 64}, {"rule_sha256": "9" * 64}, {"winning_index": 1}):
        with pytest.raises(PS.StudyStop, match="^SETTLEMENT_BINDING_INVALID$"):
            C.native_settlement(event, {**verdict(event, 0, at(5000)), **changes})
    # Development rows use the same rule and the native return; they are labelled retrospective elsewhere.
    made = C.development_event(native, one, "0.8", verdict(event, 0, at(5000)), "0.1")
    assert made["net_usdc_per_intended_share"] == PS.text(Decimal(10 - 5) / 10 - Decimal("0.0125") - Decimal("0.01") - Decimal("0.01"))
    with pytest.raises(PS.StudyStop, match="^DEVELOPMENT_UNSETTLED$"):
        C.development_event(native, one, "0.8", verdict(event, None, at(5000)), "0.1")


def campaign(total: int = 223, *, wins=lambda i: i % 10 != 0, p0=lambda i: "0.9", cost="0.01", split=frozenset(), **native) -> tuple[Journal, dict]:
    """A complete fixture campaign: chunks of 32, one forecast per event, closed, matured and released."""
    journal = Journal(protocol(**native))
    for n, begin in enumerate(range(0, total, 32)):
        started, ids = 3600 * n, range(begin + 1, min(total, begin + 32) + 1)
        journal.add("ENROL", enrol(n + 1, started, [row(i, started + 60) for i in ids]), at(started + 100))
        for i in ids:
            if p0(i) is not None:
                journal.add("FORECAST", journal.forecast(f"event:{i}", p0(i), cost), at(started + 110))
    end = 3 * 86400
    journal.add("CLOSE", {"membership_sha256": C.membership(journal.state)}, at(end))
    journal.add("RELEASE", {}, at(end + 7200 + 86400))
    settlements = {}
    for group, event in journal.state["events"].items():
        i = int(event["market"]["market_id"])
        winner = None if i in split else 0 if wins(i) else 1
        settlements[group] = verdict(event, winner, C._stamp(PS.when(event["cutoff"]) + timedelta(seconds=60)), received_at=at(end + 3600))
    return journal, settlements


def finish(journal: Journal, settlements: dict) -> dict:
    journal.add("RESULT", {"settlements": settlements, "evaluation": C.evaluate(journal.state, settlements)}, at(5 * 86400))
    return C.report(journal.state)


def native_journal(journal: Journal, settlements: dict) -> dict:
    """The same data driven through the unchanged native study journal, step by step."""
    frozen, state = C.native_protocol(journal.state["protocol"], C.universe(journal.state)), PS.new_state()
    state = PS.apply(state, "FREEZE", {"protocol": frozen}, FROZEN)
    captures = set()
    for item in journal.entries:
        body, moment = item["body"], item["at"]
        if item["kind"] == "ENROL":
            events = [{"event_group": e["event_group"], "market": e["market"], "yes_token_id": e["market"]["token_ids"][0], "horizon_ends_at": e["cutoff"],
                       "question_sha256": e["question_sha256"], "rule_sha256": e["rule_sha256"], "rule_text_sha256": e["rule_text_sha256"],
                       "capture_receipt_id": f"capture-{e['market']['market_id']}"} for e in body["events"]]
            whole = {"captures": sorted(e["capture_receipt_id"] for e in events), "events": events, "refused": []}
            captures |= set(whole["captures"])
            state = PS.apply(state, "ENROL", {**whole, "as_of": moment, "discovery_policy_sha256": frozen["discovery_policy_sha256"],
                                              "selection_sha256": PS.digest(whole)}, moment)
        elif item["kind"] == "FORECAST":
            made = body["measure"]
            shared = {"event_group": body["event_group"], "p_yes": body["p0"], "market_p_yes": body["reference_p0"], "cutoff": moment, "decided_at": moment,
                      "token_id": made["position_id"], "limit_price": made["limit_price"], "method_sha256": METHOD, "cost_usd": body["cost_usd"]}
            state = PS.apply(state, "FORECAST", {**shared, "decision": made["decision"], "reason": made["reason"],
                                                 "producer": {"kind": "DECLARED", "source_receipt_id": "fixture-source"}}, moment)
            if made["decision"] == "TRADE":
                market = state["events"][body["event_group"]]["market"]
                state = PS.apply(state, "EXECUTION", {
                    **shared, "economics_receipt_id": "fixture-economics", "evidence_origin": PS.FIXTURE, "market": market, "capture_receipt_id": "x",
                    "outcome_label": ["Reds", "Blues"][made["side_index"]], "yes_label": "Reds", "shares": "10", "source_receipt_id": "fixture-source",
                    "cost_model_id": frozen["cost_model_id"], **{k: made[k] for k in ("filled", "principal", "fee", "depth_for_size")}}, moment)
        elif item["kind"] == "CLOSE":
            state = PS.apply(state, "CLOSE", {"experiment_id": "fixture", "membership_sha256": PS.membership_sha256(state)}, moment)
        elif item["kind"] == "RELEASE":
            state = PS.apply(state, "RELEASE", {"experiment_id": "fixture", "captures": sorted({"7" * 64})}, moment)
    found = {g: C.native_settlement(journal.state["events"][g], v) for g, v in settlements.items()}
    evaluation = PS.evaluate(frozen, PS.study_events(state, found), state["failures"])
    return PS.apply(state, "RESULT", {"settlements": found, "evaluation": evaluation, "evidence_receipt_id": "x"}, at(5 * 86400))["result"]["evaluation"]


def test_v2_campaign_qualification_bridge():
    journal, settlements = campaign()
    found = finish(journal, settlements)
    measured = found["measurement"]
    assert measured["status"] == "PASS" and measured["counts"]["required"] == 200 and measured["counts"]["scored"] == 223
    # The very same rows through the native journal give the identical evaluation: one scorer, one set of denominators.
    assert native_journal(journal, settlements) == measured
    # Even a passing fixture is only a technical measurement, and two gates can never be met here.
    assert found["evidence_class"] == "TECHNICAL_FIXTURE_MEASUREMENT"
    assert [g["gate"] for g in found["gates"] if g["state"] == "MISSING"] == ["EVIDENCE_ORIGIN", "NATIVE_CONTINUITY", "CANONICAL_STUDY_ACCEPTANCE"]
    assert (found["study_accepted"], found["hunter_or_p2"], found["paper_or_live"], measured["self_accepted"]) == (False,) * 4
    assert found["counts"]["unselected"] == {"INELIGIBLE": 21, "NOT_REACHED": 7} and found["counts"]["chunks"] == 7

    # Orientation: turning index order, forecast and winner round together changes no number of the trading result.
    other, mirrored = campaign(wins=lambda i: i % 10 == 0, p0=lambda i: "0.1")
    other_measure = finish(other, mirrored)["measurement"]
    assert other_measure["counts"]["traded"] == 223
    assert other_measure["reported_only"] == measured["reported_only"] and native_journal(other, mirrored) == other_measure

    # Every gate closes on its own defect, and nothing leaves a denominator.
    def blockers(**kwargs) -> tuple[set, dict]:
        made, payouts = campaign(**kwargs)
        result = finish(made, payouts)
        assert native_journal(made, payouts) == result["measurement"]
        return set(result["measurement"]["blockers"]), result
    codes, result = blockers(split=frozenset(range(1, 25)))
    assert {"SCORED_EVENTS_BELOW_REQUIRED", "SCORED_COVERAGE_BELOW_90_PERCENT"} <= codes
    assert result["measurement"]["counts"]["unresolved"] == 24 and result["measurement"]["counts"]["enrolled"] == 223
    codes, result = blockers(p0=lambda i: None if i <= 24 else "0.9")
    assert "DECISION_MISSING" in codes and result["counts"]["missing_forecast"] == 24
    codes, result = blockers(p0=lambda i: "0.5")  # no trade is never a pass, and each refusal is counted
    assert "DEPTH_FOR_SIZE_BELOW_90_PERCENT" in codes and result["counts"]["refused_by_rule"] == 223 and result["counts"]["traded"] == 0
    assert "COST_UNKNOWN" in blockers(cost=None)[0] and "COST_UNKNOWN" in blockers(fixed_study_cost_usd=None)[0]
    assert {"STATISTIC_BELOW_HURDLE", "MODEL_BRIER_WORSE_THAN_MARKET"} <= blockers(wins=lambda i: i % 2 == 0)[0]
    codes, result = blockers(total=100)
    assert "SCORED_EVENTS_BELOW_REQUIRED" in codes and result["gates"][0] == {"gate": "ENROLMENT", "need": "223 fixed before the window", "state": "MISSING"}
    # A larger power-derived requirement wins over 200.
    assert PS.required_events(Decimal("0.08"), Decimal("0.5")) > 300
    with pytest.raises(PS.StudyStop, match="^PROTOCOL_POWER_INVALID$"):
        C.validate_protocol(protocol(target_mean="0.08"))

    journal, settlements = campaign(total=40)
    with pytest.raises(PS.StudyStop, match="^SETTLEMENT_INCOMPLETE$"):
        C.evaluate(journal.state, dict(list(settlements.items())[1:]))
    made = C.evaluate(journal.state, settlements)
    journal.refuses("RESULT_MISMATCH", "RESULT", {"settlements": settlements, "evaluation": dict(made, status="PASS")}, at(5 * 86400))
    late = {g: dict(v, received_at=at(4.1 * 86400)) for g, v in settlements.items()}  # evidence after the due time is no label
    assert C.evaluate(journal.state, late)["counts"]["unresolved"] == 40


# ------------------------------------------------------------------ second version


def refused(code: str, call, *args) -> None:
    with pytest.raises(PS.StudyStop, match=f"^{code}$"):
        call(*args)


def test_v2_readiness_decision_and_continuity():
    found = row(1, 100, labels=["Yes", "No"])
    positions = found["market"]["token_ids"]
    epoch = int(START.timestamp() * 1000)

    def pair(first=(99, 95), second=(100, 98), order=(0, 1)) -> list:
        return [{"position_id": positions[i], "raw_sha256": "1" * 64, "receipt_sha256": "2" * 64, "received_at": at(r), "venue_time_ms": epoch + int(v * 1000)}
                for i, (r, v) in zip(order, (first, second))]
    page = {"raw_sha256": "3" * 64, "receipt_sha256": "4" * 64, "received_at": at(90)}
    made = C.decision_evidence(found, pair(), page)
    assert [b["age_ms_at_decision"] for b in made["books"]] == [5000, 2000] and made["pair_skew_ms"] == 1000
    assert (made["event_group"], made["condition_id"], made["decided_at"]) == ("event:1", found["market"]["condition_id"], found["decided_at"])
    assert (made["source_completeness"], made["native_continuity_gate"]) == ("UNPROVEN", "BLOCKED")
    # Wrong order, stale, future, not the decision instant, or a pair too far apart is not evidence of this decision.
    for books in (pair(order=(1, 0)), pair()[:1], pair(first=(99, 69.9)), pair(second=(100, 100.5)), pair(second=(99.5, 98)), pair(second=(101, 98)),
                  pair(first=(69, 68))):
        refused("DECISION_EVIDENCE_INVALID", C.decision_evidence, found, books, page)

    assets = {p: found["market"]["condition_id"] for p in positions}

    def frames(*items) -> dict:
        out = []
        for seconds, position, kind, seq in items:
            book = {"event_type": "book", "asset_id": positions[position], "bids": [], "asks": []}
            change = {"event_type": "price_change", "price_changes": [{"asset_id": positions[position], **({} if seq is None else {"epoch": "e", "seq": seq})}]}
            body = {**book, **({} if seq is None else {"epoch": "e", "seq": seq})} if kind == "book" else change
            out.append((at(seconds), json.dumps({**body, "market": found["market"]["condition_id"], "timestamp": str(epoch + int(seconds * 1000))}).encode()))
        return C.channel_view(assets, out)

    def states(view, end="DEADLINE") -> list:
        got = C.decision_continuity(found, view, end)
        assert (got["source_completeness"], got["native_continuity_gate"]) == ("UNPROVEN", "BLOCKED")
        assert got["covers_decision"] == ([x["state"] for x in got["positions"]] == ["NUMBERED_SPAN_COVERS_DECISION"] * 2)
        return [x["state"] for x in got["positions"]]
    both = [(50, 0, "book", 1), (50, 1, "book", 1), (101, 0, "change", 2), (101, 1, "change", 2)]
    assert states(frames(*both)) == ["NUMBERED_SPAN_COVERS_DECISION"] * 2
    assert states(None) == ["NOT_OBSERVED"] * 2 and states(frames((101, 1, "change", 1))) == ["NOT_OBSERVED"] * 2
    assert states(frames((50, 0, "book", None), (101, 0, "change", None))) == ["UNNUMBERED", "NOT_OBSERVED"]
    assert states(frames((50, 0, "book", 1), (60, 0, "change", 3), (50, 1, "book", 1), (60, 1, "book", 2))) == ["GAP", "GAP"]
    assert states(frames((101, 0, "book", 1), (102, 0, "change", 2), (50, 1, "book", 1))) == ["STARTED_AFTER_DECISION", "ENDED_BEFORE_DECISION"]
    assert states(frames((50, 0, "book", 1), (60, 0, "change", 2), *both[1::2])) == ["ENDED_BEFORE_DECISION", "NUMBERED_SPAN_COVERS_DECISION"]
    for end, lost in (("DISCONNECTED", True), ("HEARTBEAT_LOST", True), ("CONNECT_FAILED", True), ("DEADLINE", False), (None, False)):
        assert C.decision_continuity(found, None, end)["connection_lost"] is lost
    # The smaller contract is a proposal that nothing in the code accepts.
    assert C.POINT_IN_TIME_PROPOSAL["status"] == "PROPOSED_NOT_ACCEPTED"

    # The refusals of v1 hold for the second version: no exact fee, unknown delay, minimum size, tick and depth.
    second = protocol_v2()
    C.validate_protocol(second)
    native = second["native"]
    for change, reason in (({"seconds_delay": None}, "DELAY_UNKNOWN"), ({"seconds_delay": 3}, "DELAY_NOT_MODELED"),
                           ({"books": [book(min_shares="11"), book()]}, "BELOW_BOOK_MINIMUM"),
                           ({"books": [book("0.48", dict(level("0.5"), fee=None)), book()]}, "FEE_NOT_EXACT"), ({"min_notional": "6"}, "BELOW_MINIMUM_NOTIONAL")):
        assert C.measure(native, row(1, 100, **change), "0.9")["reason"] == reason
    thin = C.measure(native, row(1, 100, books=[book("0.48", level("0.5", "3")), book()]), "0.9")
    assert thin["depth_for_size"] is False and thin["filled"] == "3"  # what was there, never a full fill
    journal = Journal(second).add("ENROL", enrol(1, 99, [row(1, 100, labels=["Yes", "No"])]), at(101))
    made = C.report(journal.state)
    assert made["missing_forecasts"] == [PS.digest("event:1")] and made["counts"]["missing_forecast"] == 1
    assert {g["gate"]: g["state"] for g in made["gates"]}["NATIVE_CONTINUITY"] == "MISSING"
    journal.refuses("FORECAST_PRODUCER_UNVERIFIED", "FORECAST", journal.forecast("event:1", "0.9"), at(102))  # a typed probability has no way in
    Journal(protocol()).add("ENROL", enrol(1, 99, [row(1, 100)]), at(101)).refuses(
        "FORECAST_PRODUCER_UNVERIFIED", "FORECAST_P2", {**journal.forecast("event:1", "0.9"), "producer": {}}, at(102))

    for code, change in (("CAMPAIGN_PROTOCOL_INVALID", lambda p: p.pop("producer")), ("PRODUCER_INVALID", lambda p: p["producer"].update(labels=["No", "Yes"])),
                         ("PRODUCER_INVALID", lambda p: p["producer"].update(contract="role-output-p1-v1")),
                         ("CHUNK_ABOVE_FORECAST_CAPACITY", lambda p: p["limits"].update(max_markets=2)),
                         ("WORKFLOW_INVALID", lambda p: p["producer"]["workflow"].update(batch_seconds=179)),
                         ("CHUNK_ABOVE_FORECAST_CAPACITY", lambda p: p["producer"]["workflow"].update(review_seconds=91))):
        changed = copy.deepcopy(second)
        change(changed)
        refused(code, C.validate_protocol, changed)

    # A recorded campaign needs both acceptances by the predeclared reviewer, inside the decision's own five minutes.
    recorded = protocol_v2(evidence_origin=PS.CAPTURED)
    live = Journal(recorded).add("ENROL", enrol(1, 99, [row(1, 100, labels=["Yes", "No"])], evidence_origin=PS.CAPTURED), at(101))
    producer = {"evidence": 1, "evidence_sha256": "1" * 64, "receipt_id": "r", "rubric_commitment": "sha256:" + "2" * 64, "specialist_acceptance_sha256": "3" * 64,
                "specialist_state": "INDEPENDENTLY_ACCEPTED_AS_RECORDED", "grounding_receipt_id": "g", "case_sha256": "4" * 64, "registry_head": "5" * 64,
                "plan_sha256": "6" * 64, "as_of": at(100)}

    def body(given=None, reviewer="SIDE27", accepted=150, **changes) -> dict:
        made = {**producer, **changes}
        out = {**live.forecast("event:1", "0.9", None), "producer": made, "source_sha256": C.producer_sha256(made)}
        out["acceptance"] = given or acceptance(C.FORECAST_SUBJECT, C.forecast_subject(out), at(accepted), accepted_by=reviewer)
        return out
    copy.deepcopy(live).add("FORECAST_P2", body(), at(200))
    copy.deepcopy(live).add("FORECAST_P2", body(), at(400))
    for code, value, moment in (("FORECAST_LATE", body(), 401), ("REVIEWER_MISMATCH", body(reviewer="owner"), 200), ("FORECAST_ACCEPTANCE_INVALID", body(accepted=201), 200),
                                ("FORECAST_ACCEPTANCE_INVALID", body(accepted=99), 200), ("FORECAST_NOT_ACCEPTED", {**body(), "acceptance": None}, 200),
                                ("FORECAST_NOT_ACCEPTED", body(specialist_state="FIXTURE_ACCEPTANCE_NOT_INDEPENDENT"), 200),
                                ("FORECAST_PRODUCER_INVALID", {**body(), "source_sha256": "4" * 64}, 200), ("FORECAST_PRODUCER_INVALID", body(as_of=at(99)), 200),
                                ("FORECAST_ACCEPTANCE_INVALID", {**body(), "p0": "0.8", "measure": C.measure(recorded["native"], live.state["events"]["event:1"], "0.8")}, 200),
                                ("METHOD_MISMATCH", {**body(), "method_sha256": "0" * 64}, 200), ("DECISION_RULE_MISMATCH", {**body(), "measure": {}}, 200),
                                ("EVENT_NOT_ENROLLED", {**body(), "event_group": "event:2"}, 200)):
        live.refuses(code, "FORECAST_P2", value, at(moment))
    fixture = Journal(second).add("ENROL", enrol(1, 99, [row(1, 100, labels=["Yes", "No"])]), at(101))
    fixture.refuses("FIXTURE_PROMOTION_REFUSED", "FORECAST_P2", body(), at(200))
    blue = Journal(recorded).add("ENROL", enrol(1, 99, [row(1, 100)], evidence_origin=PS.CAPTURED), at(101))
    blue.refuses(C.P2_INELIGIBLE, "FORECAST_P2", body(), at(200))
