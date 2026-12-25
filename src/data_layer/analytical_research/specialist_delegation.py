"""Bounded questions from one specialist to another, decided by fixed rules (S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01).

A role may name what another role should find out. It is read only from a verified batch receipt, so after both blind answers
of its plan are sealed. Nothing here starts a role, picks a model or spends quota: an admitted question becomes a suggested
case that the owner may put into the next approved set, and the deterministic research goes on either way. Pure.

A question is answered only by a response that names it. Being supplied to an accepted role is not an answer, and a recorded
answer is a response, never a verified fact.
"""
from __future__ import annotations

import re

from src.data_layer.analytical_research.research_optimization import _require, canonical, sha

# A role that proposes or reviews research cannot be asked, so no question loop can pass through it.
CONTRACT_OF = {"SCOUT": "role-output-p1-v2", "RESEARCHER": "role-output-p1-v2", "FORECASTER": "role-output-p2-v2", "FALSIFIER": "role-output-p2-v2",
               "RELATIONS": "role-output-p3-v2", "WALLET": "role-output-p3-v2", "EXECUTION": "role-output-p4-v2", "LEARNING": "role-output-p4-v2"}
# Where an answer of the asked role names ids, one list per statement. The other contracts have no such field (a ranking names
# every id, a claim quotes a source, a relation joins two markets), so a question to them waits instead of looking answered.
ANSWERED_IN = {"WALLET": (None, "fact_ids"), "EXECUTION": ("notes", "fact_ids"), "LEARNING": ("diagnoses", "case_ids")}
# S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01: later output contracts with one field for the supplied questions, so that every role
# that is not itself a proposer or reviewer can answer. Only rule set 4 admits questions to them.
RESPONSE_KEYS = ("request_id", "effect", "fact_ids", "text")
EFFECTS = ("SUPPORTS", "CONTRADICTS", "CANNOT_ANSWER")  # what the response means for the plan that asked
RESPONDS = {"role-output-p1-v3": ("SCOUT", "RESEARCHER"), "role-output-p2-v3": ("FORECASTER", "FALSIFIER"), "role-output-p3-v3": ("RELATIONS",)}
CONTRACT_OF_V4 = {**CONTRACT_OF, **{role: contract for contract, roles in RESPONDS.items() for role in roles}, "WALLET": "role-output-p3-v3"}
REQUEST_KEYS = ("role", "question", "why", "evidence_ids")
MAX_PER_ROLE, MAX_PER_SET, MAX_OPEN = 2, 4, 8
MAX_TEXT = 300  # one supplied fact of a native case
DEADLINE_SECONDS = 72 * 3600  # one pilot authorization; a later response is recorded as LATE and answers nothing
FALLBACK = "DETERMINISTIC_RESEARCH_CONTINUES"
VERDICTS = ("NO_OBJECTION", "NO_CHANGE", "BLOCKER")
ROW_KEYS = {"plan_sha256", "receipt_id", "subject_sha256", "review", "requests", "carried", "answers"}
ANSWER_KEYS = {"request_id", "role", "text_sha256", "facts_sha256", "response_sha256"}
_ID, _HEX = re.compile(r"request-[0-9a-f]{16}"), re.compile(r"[0-9a-f]{64}")


def is_request(value: object) -> bool:
    return type(value) is str and _ID.fullmatch(value) is not None


def same_question(row: dict) -> list:
    """Role and question, however it is spaced or capitalized."""
    return [row["role"], " ".join(row["question"].lower().split())]


def context(row: dict, asked: dict) -> str:
    """What makes two questions the same one: role, question, subject and the exact evidence it rests on."""
    return sha(canonical([same_question(asked), row["subject_sha256"], asked["evidence_sha256"]]))


def request_id(row: dict, asked: dict) -> str:
    """One occurrence of a question: its context, the plan that asked and the role in it. Asked again later, it is another one."""
    return "request-" + sha(canonical([context(row, asked), row["plan_sha256"], asked["from"]]))[:16]


def request_text(asked: dict) -> str:
    """The question as one supplied fact. It names what the answer has to cite; the exact text is part of the binding."""
    about = next(i for i in asked["evidence_ids"] if not is_request(i))
    return f"Question about {about}: {asked['question']} An answer names this id, {about} and the facts that decide it."


def digests(ids: list[str], items: list[dict]) -> dict:
    return {i["id"]: sha(i["text"].encode("utf-8")) for i in items if i["id"] in ids}


def answers(contract: str, role: str, output: dict, items: list[dict]) -> list[dict]:
    """The responses of one accepted output: one per statement that names a supplied question together with a supplied fact."""
    if role in RESPONDS.get(contract, ()):
        found = []
        for said in output["responses"]:
            texts = digests([said["request_id"], *said["fact_ids"]], items)
            found.append({"request_id": said["request_id"], "role": role, "text_sha256": texts.pop(said["request_id"]), "facts_sha256": texts,
                          "response_sha256": sha(canonical(said)), "effect": said["effect"]})
        return found
    if role not in ANSWERED_IN or contract not in (CONTRACT_OF[role], CONTRACT_OF_V4[role]) or output.get("reading") == "INSUFFICIENT":
        return []
    rows, key = ANSWERED_IN[role]
    found = []
    for said in [output] if rows is None else output[rows]:
        texts = digests(said[key], items)
        facts = {i: d for i, d in texts.items() if not is_request(i)}
        found += [{"request_id": i, "role": role, "text_sha256": texts[i], "facts_sha256": facts, "response_sha256": sha(canonical(said))}
                  for i in sorted(texts) if is_request(i) and facts]
    return found


def _digest_map(value: object) -> bool:
    return type(value) is dict and len(value) > 0 and all(type(k) is str and type(v) is str and _HEX.fullmatch(v) for k, v in value.items())


def check_exchange(rows: object) -> list[dict]:
    """Closed form of what one set exchanged; the text itself was admitted by the native output check."""
    _require(type(rows) is list, "EXCHANGE_INVALID")
    for row in rows:
        _require(type(row) is dict and set(row) == ROW_KEYS and type(row["plan_sha256"]) is str
                 and (row["review"] is None or type(row["review"]) is str and row["review"] in VERDICTS)
                 and all(type(row[k]) is list for k in ("requests", "carried", "answers")) and len(row["requests"]) <= 2 * MAX_PER_ROLE
                 and all(is_request(i) for i in row["carried"]), "EXCHANGE_INVALID")
        if row["requests"] or row["carried"] or row["answers"]:  # something was said, so a sealed receipt and a subject exist
            _require(type(row["receipt_id"]) is str and row["receipt_id"] and type(row["subject_sha256"]) is str
                     and _HEX.fullmatch(row["subject_sha256"]) is not None, "EXCHANGE_INVALID")
        for r in row["requests"]:
            _require(type(r) is dict and set(r) == {"from", "evidence_sha256", *REQUEST_KEYS} and all(type(r[k]) is str and r[k] for k in ("from", "role", "question", "why"))
                     and r["role"] in CONTRACT_OF and r["from"] != r["role"] and type(r["evidence_ids"]) is list
                     and all(type(i) is str for i in r["evidence_ids"]) and not all(is_request(i) for i in r["evidence_ids"])
                     and _digest_map(r["evidence_sha256"]) and set(r["evidence_sha256"]) == set(r["evidence_ids"]), "EXCHANGE_INVALID")
        for a in row["answers"]:
            _require(type(a) is dict and set(a) - {"effect"} == ANSWER_KEYS and is_request(a["request_id"]) and a["request_id"] in row["carried"]
                     and type(a["role"]) is str and (type(a["effect"]) is str and a["effect"] in EFFECTS and any(a["role"] in roles for roles in RESPONDS.values())
                                                     if "effect" in a else a["role"] in ANSWERED_IN)
                     and all(type(a[k]) is str and _HEX.fullmatch(a[k]) for k in ("text_sha256", "response_sha256"))
                     and (a["facts_sha256"] == {} if a.get("effect") == "CANNOT_ANSWER" and not a["facts_sha256"] else _digest_map(a["facts_sha256"])) and not any(is_request(i) for i in a["facts_sha256"]), "EXCHANGE_INVALID")
    return rows


def _respond(asked: dict | None, given: dict) -> tuple[str, str | None]:
    """What one response does to the one occurrence it names. Only an open question can be answered."""
    if asked is None:
        return "UNBOUND", "UNKNOWN_REQUEST"
    if given["role"] != asked["role"]:
        return "UNBOUND", "WRONG_ROLE"
    if given["text_sha256"] != sha(request_text(asked).encode("utf-8")):
        return "UNBOUND", "QUESTION_CHANGED"
    if given.get("effect") == "CANNOT_ANSWER" and asked["status"] == "ADMITTED":
        return "UNANSWERABLE", "ROLE_LACKS_THE_FACTS"
    if not any(not is_request(i) and given["facts_sha256"].get(i) == d for i, d in asked["evidence_sha256"].items()):
        return "UNBOUND", "EVIDENCE_NOT_CITED"
    return {"ADMITTED": ("ANSWERED", None), "ANSWERED": ("REPEATED", "ALREADY_ANSWERED"), "EXPIRED": ("LATE", "DEADLINE_PASSED")}.get(
        asked["status"], ("UNBOUND", "NOT_ADMITTED"))


def _expire(out: list[dict], at_ns: int) -> None:
    for r in out:
        if r["status"] == "ADMITTED" and at_ns >= r["deadline_ns"]:
            r.update(status="EXPIRED", reason="DEADLINE_PASSED")


def route(sets: list[dict], now_ns: int, wide: bool = False) -> tuple[list[dict], list[dict]]:
    """(every question ever asked with one status and its reason, every response with what it did). ``sets``: {set_id, at_ns,
    rows} in ledger order. A question from a plan that was itself given one is refused: one step of delegation, never a chain.
    ``wide``: rule set 4, where every asked role has a contract that can answer."""
    contracts, can = (CONTRACT_OF_V4, set(CONTRACT_OF_V4)) if wide else (CONTRACT_OF, set(ANSWERED_IN))
    out: list[dict] = []
    responses: list[dict] = []
    for one in sets:
        admitted = 0
        _expire(out, one["at_ns"])
        for row in one["rows"]:
            for given in row["answers"]:
                asked = next((r for r in out if r["request_id"] == given["request_id"]), None)
                result, reason = _respond(asked, given)
                response = {**given, "set_id": one["set_id"], "plan_sha256": row["plan_sha256"], "receipt_id": row["receipt_id"], "result": result, "reason": reason, "quality": "UNVERIFIED"}
                responses.append(response)
                if result in ("ANSWERED", "UNANSWERABLE"):
                    asked.update(status=result, reason=reason, answered_by={k: response[k] for k in ("set_id", "plan_sha256", "receipt_id", "response_sha256", "quality", "effect") if k in response})
        for row in one["rows"]:
            for r in row["requests"]:
                own, same = request_id(row, r), context(row, r)
                known = any(o["request_id"] == own or o["context_sha256"] == same and o["status"] in ("ADMITTED", "ANSWERED", "UNANSWERABLE") for o in out)
                status, reason = ("REFUSED", "DEPTH_LIMIT") if row["carried"] else ("DUPLICATE", "ALREADY_ASKED") if known else (
                    "DEFERRED", "ROLE_CANNOT_ANSWER") if r["role"] not in can else ("DEFERRED", "QUESTION_TOO_LONG") if len(request_text(r)) > MAX_TEXT else (
                    ("DEFERRED", "SET_BUDGET") if admitted >= MAX_PER_SET else ("DEFERRED", "OPEN_BUDGET")
                    if sum(o["status"] == "ADMITTED" for o in out) >= MAX_OPEN else ("ADMITTED", None))
                admitted += status == "ADMITTED"
                out.append({"request_id": own, "context_sha256": same, "status": status, "reason": reason, "contract": contracts[r["role"]],
                            **{k: r[k] for k in ("from", "evidence_sha256", *REQUEST_KEYS)},
                            "depends_on": {"set_id": one["set_id"], "plan_sha256": row["plan_sha256"], "receipt_id": row["receipt_id"], "subject_sha256": row["subject_sha256"]}, "depth": 1,
                            "deadline_ns": one["at_ns"] + DEADLINE_SECONDS * 10 ** 9, "fallback": FALLBACK, "answered_by": None})
    _expire(out, now_ns)
    return out, responses


def effects(sets: list[dict]) -> dict[str, str]:
    """Per plan that asked: whether an answer contradicts or supports it. One contradiction outweighs any support. It moves a
    proposal in the queue of the planner and changes no evidence rule."""
    out: dict[str, str] = {}
    for r in route(sets, sets[-1]["at_ns"], True)[0] if sets else ():
        effect = (r["answered_by"] or {}).get("effect")
        if effect in EFFECTS[:2] and out.get(r["depends_on"]["plan_sha256"]) != "CONTRADICTS":
            out[r["depends_on"]["plan_sha256"]] = effect
    return out


def suggested_cases(routed: list[dict]) -> list[dict]:
    """The open questions as facts of next owner-approved cases. ``copy_facts`` names the facts of the asking case that go with
    them unchanged; an answer that cites none of them answers nothing. One case cannot hold one id with two texts, so
    questions of a contract share a case only while their facts agree."""
    cases: list[tuple[dict, dict]] = []
    for r in routed:
        if r["status"] == "ADMITTED":
            facts = {(r["role"], i): d for i, d in r["evidence_sha256"].items()}
            found = next(((c, held) for c, held in cases if c["contract"] == r["contract"] and all(held.get(k, d) == d for k, d in facts.items())), None)
            if found is None:
                found = {"contract": r["contract"], "supplied": {}, "copy_facts": [], "authorizes": "NOTHING"}, {}
                cases.append(found)
            case, held = found
            held.update(facts)
            case["supplied"].setdefault(r["role"], []).append({"id": r["request_id"], "text": request_text(r)})
            case["copy_facts"].append({"request_id": r["request_id"], "to": r["role"], "from_plan_sha256": r["depends_on"]["plan_sha256"], "from": r["from"], "ids": r["evidence_ids"]})
    return [c for c, _held in cases]
