"""The read-only envelope: synthetic facts only, every refusal with its reason."""

import copy
from pathlib import Path

import pytest

from src import status_envelope as E

HEAD, OTHER, NOW = "a" * 40, "b" * 40, "2027-01-02T12:00:00Z"
PAYLOAD = {
    "status_snapshot": dict(record_state="ACTIVE", collect="RUNNING", step="RUNNING", models="WAITING", blocks_sealed=3, cycles_finished=2, last_event_ns=None, checked="VERIFIED", source_label="FIXTURE", result_label="SIMULATED_EXECUTION"),
    "backup_report": dict(backup_id="daily-20270102", restore="RESTORE_VERIFIED"),
    "review_receipt": dict(reviewed_head=HEAD, maker="writer", reviewer="side27", verdict="PASS"),
}


def one(kind="status_snapshot", at="2027-01-02T11:55:00Z", **payload) -> dict:
    return E.wrap(kind, "event-1", at, HEAD, "fixture:test", "FIXTURE", {**PAYLOAD[kind], **payload}, E.STATUSES[kind][0])


def refusal(value, seen=None, now=NOW, release=HEAD, **more) -> str:
    with pytest.raises(E.EnvelopeRefused) as stop:
        E.take(value, {} if seen is None else seen, now, release, **more)
    return str(stop.value)


def test_the_same_event_is_taken_once_and_a_changed_one_is_refused():
    seen: dict[str, str] = {}
    assert [E.take(one(kind), seen, NOW, HEAD) for kind in PAYLOAD] == ["NEW"] * 3 and E.take(one(), seen, NOW, HEAD) == "REPEATED"
    before = dict(seen)
    assert refusal(one(blocks_sealed=4), seen) == "EVENT_CHANGED" and seen == before


@pytest.mark.parametrize("field, value, code", [
    ("schema_version", "2.0", "VERSION_UNKNOWN"), ("authority_scope", "WRITE", "AUTHORITY_NOT_READ_ONLY"), ("kind", "order", "KIND_UNKNOWN"), ("kind", [], "KIND_UNKNOWN"),
    ("release_sha", None, "RELEASE_MISSING"), ("release_sha", "main", "RELEASE_MISSING"), ("evidence_sha256", "0" * 64, "EVIDENCE_CHANGED"), ("evidence_sha256", None, "EVIDENCE_CHANGED"),
    ("observed_at_utc", "2027-02-30T00:00:00Z", "TIME_INVALID"), ("observed_at_utc", "yesterday", "TIME_INVALID"), ("status", "DONE", "FORM_INVALID"), ("classification", "LIVE", "FORM_INVALID"),
    ("source_ref", "https://example.org/a b", "FORM_INVALID"), ("project_id", "jarvis", "PROJECT_WRONG"), ("more", 1, "FORM_INVALID"),
])
def test_what_does_not_fit_is_refused(field, value, code):
    assert refusal({**one(), field: value}) == code


def test_old_foreign_and_own_reviews_are_refused():
    assert refusal(one(), release=OTHER) == "RELEASE_STALE" and refusal(one(at="2027-01-02T11:40:00Z")) == "STALE" and refusal(one(at="2027-01-02T12:02:00Z")) == "STALE"
    assert refusal(one("review_receipt", reviewed_head=OTHER)) == "REVIEW_OF_ANOTHER_HEAD" and refusal(one("review_receipt", reviewer="writer")) == "OWN_REVIEW"
    forged = copy.deepcopy(one("review_receipt"))
    forged["payload"]["verdict"] = "FAIL"
    assert refusal(forged) == "EVIDENCE_CHANGED"
    for bad in (None, [], {}, dict(one(), payload=dict(command="merge"))):
        assert refusal(bad) in ("FORM_INVALID", "PAYLOAD_INVALID")
    with pytest.raises(E.EnvelopeRefused, match="PAYLOAD_INVALID"):
        one(step="a text with spaces")


def test_an_old_changed_or_unproven_backup_is_not_healthy():
    ask = lambda value, now=NOW: E.backup_healthy(value, now, HEAD)  # noqa: E731
    good = one("backup_report")
    assert ask(good) == "HEALTHY" and ask(None) == "BACKUP_FORM_INVALID" and ask(good, "2027-01-03T14:00:00Z") == "BACKUP_STALE"
    assert ask({**good, "payload": {**good["payload"], "backup_id": "other"}}) == "BACKUP_EVIDENCE_CHANGED" and ask(one("backup_report", restore="NOT_RUN")) == ask(one()) == "BACKUP_NOT_RESTORED"


def test_the_module_has_no_client_no_store_and_no_command():
    text = Path(E.__file__).read_text(encoding="utf-8")
    assert not any(word in text for word in ("import requests", "urllib", "socket", "subprocess", "open(", "write"))
