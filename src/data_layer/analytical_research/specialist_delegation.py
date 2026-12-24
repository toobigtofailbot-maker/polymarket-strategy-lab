"""Bounded questions from one specialist to another, decided by fixed rules (S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01).

A role may name what another role should find out. It is read only from a verified batch receipt, so after both blind answers
of its plan are sealed. Nothing here starts a role, picks a model or spends quota: an admitted question becomes a suggested
case that the owner may put into the next approved set, and the deterministic research goes on either way. Pure.
"""
from __future__ import annotations

import re

from src.data_layer.analytical_research.research_optimization import _require, canonical, sha

# A role that proposes or reviews research cannot be asked, so no question loop can pass through it.
CONTRACT_OF = {"SCOUT": "role-output-p1-v2", "RESEARCHER": "role-output-p1-v2", "FORECASTER": "role-output-p2-v2", "FALSIFIER": "role-output-p2-v2",
               "RELATIONS": "role-output-p3-v2", "WALLET": "role-output-p3-v2", "EXECUTION": "role-output-p4-v2", "LEARNING": "role-output-p4-v2"}
REQUEST_KEYS = ("role", "question", "why", "evidence_ids")
MAX_PER_ROLE, MAX_PER_SET, MAX_OPEN = 2, 4, 8
DEADLINE_SECONDS = 72 * 3600  # one pilot authorization; a later answer is still recorded, it is only no longer waited for
FALLBACK = "DETERMINISTIC_RESEARCH_CONTINUES"
VERDICTS = ("NO_OBJECTION", "NO_CHANGE", "BLOCKER")
ROW_KEYS = {"plan_sha256", "review", "requests", "answers"}
_ID = re.compile(r"request-[0-9a-f]{16}")


def request_id(row: dict) -> str:
    """The same question to the same role is one request, whoever asks it, however it is spaced or capitalized."""
    return "request-" + sha(canonical([row["role"], " ".join(row["question"].lower().split())]))[:16]


def is_request(value: object) -> bool:
    return type(value) is str and _ID.fullmatch(value) is not None


def check_exchange(rows: object) -> list[dict]:
    """Closed form of what one set exchanged; the text itself was admitted by the native output check."""
    _require(type(rows) is list, "EXCHANGE_INVALID")
    for row in rows:
        _require(type(row) is dict and set(row) == ROW_KEYS and type(row["plan_sha256"]) is str
                 and (row["review"] is None or type(row["review"]) is str and row["review"] in VERDICTS)
                 and type(row["answers"]) is list and all(is_request(a) for a in row["answers"])
                 and type(row["requests"]) is list and len(row["requests"]) <= 2 * MAX_PER_ROLE, "EXCHANGE_INVALID")
        for r in row["requests"]:
            _require(type(r) is dict and set(r) == {"from", *REQUEST_KEYS} and all(type(r[k]) is str and r[k] for k in ("from", "role", "question", "why"))
                     and r["role"] in CONTRACT_OF and r["from"] != r["role"] and type(r["evidence_ids"]) is list and r["evidence_ids"]
                     and all(type(i) is str for i in r["evidence_ids"]), "EXCHANGE_INVALID")
    return rows


def route(sets: list[dict], now_ns: int) -> list[dict]:
    """Every question ever asked with one status and its reason. ``sets``: {set_id, at_ns, rows} in ledger order.

    A question from a plan that itself answers one is refused: one step of delegation, never a chain."""
    out: list[dict] = []
    for one in sets:
        admitted = 0
        for row in one["rows"]:
            for asked in (r for r in out if r["request_id"] in row["answers"] and r["status"] in ("ADMITTED", "EXPIRED")):
                asked.update(status="ANSWERED", reason=None, answered_by={"set_id": one["set_id"], "plan_sha256": row["plan_sha256"]})
        for r in out:
            if r["status"] == "ADMITTED" and one["at_ns"] >= r["deadline_ns"]:
                r.update(status="EXPIRED", reason="DEADLINE_PASSED")
        for row in one["rows"]:
            for r in row["requests"]:
                own = request_id(r)
                known = any(o["request_id"] == own and o["status"] in ("ADMITTED", "ANSWERED") for o in out)
                status, reason = ("REFUSED", "DEPTH_LIMIT") if row["answers"] else ("DUPLICATE", "ALREADY_ASKED") if known else (
                    ("DEFERRED", "SET_BUDGET") if admitted >= MAX_PER_SET else ("DEFERRED", "OPEN_BUDGET")
                    if sum(o["status"] == "ADMITTED" for o in out) >= MAX_OPEN else ("ADMITTED", None))
                admitted += status == "ADMITTED"
                out.append({"request_id": own, "status": status, "reason": reason, "contract": CONTRACT_OF[r["role"]], **{k: r[k] for k in ("from", *REQUEST_KEYS)},
                            "depends_on": {"set_id": one["set_id"], "plan_sha256": row["plan_sha256"]}, "depth": 1,
                            "deadline_ns": one["at_ns"] + DEADLINE_SECONDS * 10 ** 9, "fallback": FALLBACK, "answered_by": None})
    for r in out:
        if r["status"] == "ADMITTED" and now_ns >= r["deadline_ns"]:
            r.update(status="EXPIRED", reason="DEADLINE_PASSED")
    return out


def suggested_cases(routed: list[dict]) -> list[dict]:
    """Per contract the facts to add to a next owner-approved case. The answer names the request id, not who asked."""
    cases: dict[str, dict] = {}
    for r in routed:
        if r["status"] == "ADMITTED":
            cases.setdefault(r["contract"], {}).setdefault(r["role"], []).append({"id": r["request_id"], "text": r["question"]})
    return [{"contract": k, "supplied": v, "authorizes": "NOTHING"} for k, v in sorted(cases.items())]
