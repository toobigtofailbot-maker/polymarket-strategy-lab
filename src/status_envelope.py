"""A small read-only envelope around facts that another system may one day read: a status, a backup report or a review.

It is a form and its check, nothing else: no endpoint, no client, no store and no dependency on any other project. An envelope
carries states and digests only, never a record, an amount, a strategy, a path or a credential. Whoever reads one decides nothing by
it: ``authority_scope`` has the single value READ_ONLY, and what does not fit is refused with its reason or stays UNKNOWN. The digest shows a
changed envelope, it is no signature: the sender is proven by where it was read."""

from __future__ import annotations

from datetime import datetime, timezone
import re

from src.data_layer.analytical_research.research_optimization import canonical, sha

VERSION, PROJECT, READ_ONLY = "1.0", "polymarket-strategy-lab", "READ_ONLY"
KEYS = {"schema_version", "project_id", "kind", "event_id", "observed_at_utc", "release_sha", "evidence_sha256", "source_ref", "classification", "authority_scope", "payload", "status"}
PAYLOADS = {
    "status_snapshot": {"record_state", "collect", "step", "models", "blocks_sealed", "cycles_finished", "last_event_ns", "checked", "source_label", "result_label"},
    "backup_report": {"backup_id", "restore"},
    "review_receipt": {"reviewed_head", "maker", "reviewer", "verdict"},
}
STATUSES = {"status_snapshot": ("TOLD",), "backup_report": ("BACKUP_COMPLETE",), "review_receipt": ("RECORDED",)}
MAX_AGE = {"status_snapshot": 900, "backup_report": 26 * 3600, "review_receipt": 30 * 86_400}  # seconds
CLASSES = ("FIXTURE", "REAL_PUBLIC_DATA", "DEVELOPMENT", "UNKNOWN")
_SHA40, _SHA64, _WORD = (re.compile(p, re.A) for p in (r"[0-9a-f]{40}", r"[0-9a-f]{64}", r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}"))


class EnvelopeRefused(ValueError):
    """A closed reason; no content of the envelope is repeated."""


def _need(ok: object, code: str) -> None:
    if not ok:
        raise EnvelopeRefused(code)


def _is(value: object, form: re.Pattern) -> bool:
    return type(value) is str and form.fullmatch(value) is not None


def _moment(value: object) -> datetime:
    _need(_is(value, re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", re.A)), "TIME_INVALID")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise EnvelopeRefused("TIME_INVALID") from None


def wrap(kind: str, event_id: str, at: str, release: str, source_ref: str, classification: str, payload: dict, status: str) -> dict:
    """The envelope of one fact. ``evidence_sha256`` is the digest of exactly this payload."""
    out = {"schema_version": VERSION, "project_id": PROJECT, "kind": kind, "event_id": event_id, "observed_at_utc": at, "release_sha": release, "evidence_sha256": sha(canonical(payload)),
           "source_ref": source_ref, "classification": classification, "authority_scope": READ_ONLY, "payload": payload, "status": status}
    _form(out)
    return out


def of_status(told: dict, release: str) -> dict:
    """The envelope of one status file of the paper system. Amounts, positions, questions and the record itself stay behind."""
    parts, last = told["parts"], told["feed"]["segments_sealed"]
    payload = {"record_state": told["record"]["allows"] if told["record"] else "NONE", **{k: parts[k]["state"] for k in ("collect", "step", "models")}, "blocks_sealed": last,
               "cycles_finished": told["cycles"]["finished"], "last_event_ns": told["feed"]["last_event_ns"], "checked": told["checked"]["status"] if told["checked"] else "UNKNOWN",
               "source_label": told["source_label"], "result_label": told["result_label"]}
    return wrap("status_snapshot", f"status:{told['at']}", told["at"], release, "autonomous_paper:status", told["source_label"], payload, "TOLD")


def _form(value: object) -> None:
    _need(type(value) is dict and set(value) == KEYS, "FORM_INVALID")
    _need(value["schema_version"] == VERSION, "VERSION_UNKNOWN")
    _need(value["authority_scope"] == READ_ONLY, "AUTHORITY_NOT_READ_ONLY")
    _need(type(value["kind"]) is str and value["kind"] in PAYLOADS, "KIND_UNKNOWN")
    payload = value["payload"]
    _need(type(payload) is dict and set(payload) == PAYLOADS[value["kind"]], "PAYLOAD_INVALID")
    _need(all(v is None or type(v) is int and 0 <= v < 1 << 63 or _is(v, _WORD) for v in payload.values()), "PAYLOAD_INVALID")
    _need(_is(value["event_id"], _WORD) and _is(value["source_ref"], _WORD) and value["classification"] in CLASSES and value["status"] in STATUSES[value["kind"]], "FORM_INVALID")
    _need(_is(value["release_sha"], _SHA40), "RELEASE_MISSING")
    _need(_is(value["evidence_sha256"], _SHA64) and value["evidence_sha256"] == sha(canonical(payload)), "EVIDENCE_CHANGED")
    _moment(value["observed_at_utc"])


def take(value: object, seen: dict[str, str], now: str, release: str, project: str = PROJECT) -> str:
    """NEW or REPEATED, or a refusal. ``seen``: the digests by event that the reader keeps; only a new event is added to it."""
    _form(value)
    _need(value["project_id"] == project, "PROJECT_WRONG")
    _need(value["release_sha"] == release, "RELEASE_STALE")
    age = (_moment(now) - _moment(value["observed_at_utc"])).total_seconds()
    _need(-60 <= age <= MAX_AGE[value["kind"]], "STALE")
    if value["kind"] == "review_receipt":
        p = value["payload"]
        _need(p["reviewed_head"] == release, "REVIEW_OF_ANOTHER_HEAD")
        _need(p["maker"] and p["reviewer"] and p["maker"] != p["reviewer"], "OWN_REVIEW")
    name, digest = f"{value['kind']}:{value['event_id']}", sha(canonical(value))
    if name in seen:
        _need(seen[name] == digest, "EVENT_CHANGED")
        return "REPEATED"
    seen[name] = digest
    return "NEW"


def backup_healthy(value: object, now: str, release: str) -> str:
    """Whether the last backup stands in the way of a new release: HEALTHY, or the reason. Missing is never healthy, and HEALTHY allows nothing by itself."""
    try:
        take(value, {}, now, release)
    except EnvelopeRefused as stop:
        return f"BACKUP_{stop}"
    return "HEALTHY" if value["kind"] == "backup_report" and value["payload"]["restore"] == "RESTORE_VERIFIED" else "BACKUP_NOT_RESTORED"
