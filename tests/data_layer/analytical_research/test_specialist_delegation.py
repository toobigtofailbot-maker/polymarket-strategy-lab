"""Bounded questions between specialists (R003). CONTROLLED_FIXTURE: hand-made exchange rows, no model."""
import copy

import pytest

from src.data_layer.analytical_research import specialist_delegation as SD
from src.data_layer.analytical_research.research_optimization import CycleStop
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS

NS, HOUR = 10 ** 9, 3600 * 10 ** 9
P4 = "role-output-p4-v2"
FACTS = {"t1": "one cent before unknown fees", "t2": "two cents", "depth": "40 shares at 0.60"}
RESTS_ON = {i: SD.sha(t.encode()) for i, t in FACTS.items()}


def ask(question="Is the fill at the ask real?", role="EXECUTION", ids=("t1",), **changes):
    return {"from": "IMPROVEMENT", "role": role, "question": question, "why": "It decides the idea.", "evidence_ids": list(ids),
            "evidence_sha256": {i: RESTS_ON.get(i, "e" * 64) for i in ids}, **changes}


def row(*requests, plan="1" * 64, review="NO_OBJECTION", answers=(), carried=None, subject="a" * 64):
    return {"plan_sha256": plan, "receipt_id": f"receipt-{plan[:4]}", "subject_sha256": subject, "review": review, "requests": list(requests),
            "carried": sorted({a["request_id"] for a in answers}) if carried is None else list(carried), "answers": list(answers)}


def one(*rows, at=0, name="set-a"):
    return {"set_id": name, "at_ns": at, "rows": list(rows)}


def codes(routed):
    return [(r["status"], r["reason"]) for r in routed]


def asked_codes(sets, now):
    return codes(SD.route(sets, now)[0])


def said(own, *cited, role="EXECUTION", facts=None, question=None, text="The size is shown."):
    """The answers the native reader takes from one accepted output that cites ``cited`` beside the question ``own``."""
    rows, key = SD.ANSWERED_IN[role]
    statement = {key: [own, *cited], "text": text}
    output = {**statement, "reading": "COPYABLE_HYPOTHESIS"} if rows is None else {rows: [statement]}
    items = [{"id": own, "text": question or SD.request_text(ask(role=role))}, *({"id": i, "text": t} for i, t in (facts or FACTS).items())]
    return SD.answers(SD.CONTRACT_OF[role], role, output, items)


def test_specialist_questions_are_bounded_and_answered_once() -> None:
    asking = row(ask())
    own = SD.request_id(asking, ask())
    got, responses = SD.route([one(asking)], 0)
    assert codes(got) == [("ADMITTED", None)] and responses == [] and got[0]["contract"] == P4 and got[0]["depth"] == 1 and got[0]["fallback"] == "DETERMINISTIC_RESEARCH_CONTINUES"
    assert got[0]["depends_on"] == {"set_id": "set-a", "plan_sha256": "1" * 64, "receipt_id": "receipt-1111", "subject_sha256": "a" * 64} and got[0]["deadline_ns"] == 72 * HOUR
    text = SD.request_text(ask())
    assert "Is the fill at the ask real?" in text and "t1" in text and SD.suggested_cases(got) == [
        {"contract": P4, "supplied": {"EXECUTION": [{"id": own, "text": text}]}, "copy_facts": [{"request_id": own, "to": "EXECUTION", "from_plan_sha256": "1" * 64, "from": "IMPROVEMENT", "ids": ["t1"]}],
         "authorizes": "NOTHING"}]
    # The same question about the same evidence, in other spacing or from the other role, is one request; to another role it is a second one.
    same = [ask(), ask("is the FILL  at the ask real?", **{"from": "IMPROVEMENT_REVIEWER"}), ask(role="LEARNING")]
    assert asked_codes([one(row(*same))], 0) == [("ADMITTED", None), ("DUPLICATE", "ALREADY_ASKED"), ("ADMITTED", None)]
    both = [r["request_id"] for r in SD.route([one(row(*same))], 0)[0]]
    assert len(set(both)) == 3  # an id names one occurrence, also when both roles of a plan ask the same
    # An answer closes it; a question raised by a plan that was given one is refused, so there is no chain and no loop.
    later = one(row(ask("And why?"), plan="2" * 64, answers=said(own, "t1", "depth")), at=HOUR, name="set-b")
    done, responses = SD.route([one(asking), later], HOUR)
    assert codes(done) == [("ANSWERED", None), ("REFUSED", "DEPTH_LIMIT")] and not SD.suggested_cases(done)
    assert {k: done[0]["answered_by"][k] for k in ("set_id", "plan_sha256", "receipt_id", "quality")} == {"set_id": "set-b", "plan_sha256": "2" * 64, "receipt_id": "receipt-2222", "quality": "UNVERIFIED"}
    assert [(r["result"], r["quality"], r["response_sha256"]) for r in responses] == [("ANSWERED", "UNVERIFIED", done[0]["answered_by"]["response_sha256"])]
    again = lambda name, at, plan: one(row(ask(), plan=plan * 64), at=at, name=name)  # noqa: E731
    assert asked_codes([one(asking), later, again("set-c", 2 * HOUR, "3")], 2 * HOUR)[-1] == ("DUPLICATE", "ALREADY_ASKED")
    # Budgets of one set and of everything open defer, never drop; time ends the waiting and may reopen the question.
    many = [row(*(ask(f"q {i} {k}") for k in range(2)), plan=f"{i:064x}") for i in range(4)]
    assert asked_codes([one(*many)], 0) == [("ADMITTED", None)] * 4 + [("DEFERRED", "SET_BUDGET")] * 4
    three = [one(*[row(ask(f"{n} {i}"), plan=f"{4 * n + i:064x}") for i in range(4)], name=f"set-{n}") for n in range(3)]
    assert asked_codes(three, 0) == [("ADMITTED", None)] * 8 + [("DEFERRED", "OPEN_BUDGET")] * 4
    assert asked_codes([one(asking)], 72 * HOUR) == [("EXPIRED", "DEADLINE_PASSED")] and asked_codes([one(asking)], 72 * HOUR - 1) == [("ADMITTED", None)]
    for at in (72, 73):
        assert asked_codes([one(asking), again("set-b", at * HOUR, "2")], at * HOUR) == [("EXPIRED", "DEADLINE_PASSED"), ("ADMITTED", None)]
    assert SD.route([], 0) == ([], [])
    before = [one(asking), later]
    kept = copy.deepcopy(before)
    SD.route(before, 99 * HOUR)
    assert before == kept


def test_only_a_response_that_names_the_open_question_answers_it() -> None:
    """F01-A: supplied or accepted is not answered; every other response is recorded with its reason and closes nothing."""
    asking = row(ask())
    own = SD.request_id(asking, ask())
    answering = lambda answers, at=HOUR, **k: one(row(plan="2" * 64, answers=answers, **k), at=at, name="set-b")  # noqa: E731
    result = lambda *sets: ([r["status"] for r in SD.route(list(sets), HOUR)[0]], [(r["result"], r["reason"]) for r in SD.route(list(sets), HOUR)[1]])  # noqa: E731
    assert result(one(asking), answering([], carried=[own])) == (["ADMITTED"], [])  # it was only supplied
    assert said("t2", "t1") == [] and said(own) == []  # an accepted note without the question; the question alone
    good = said(own, "t1")
    assert result(one(asking), answering(good)) == (["ANSWERED"], [("ANSWERED", None)])
    for bad, reason in ((said(own, "t2", "depth"), "EVIDENCE_NOT_CITED"), (said(own, "t1", facts={"t1": "another case"}), "EVIDENCE_NOT_CITED"), (said(own, "t1", question="Is it real?"), "QUESTION_CHANGED"),
                        (said(own, "t1", role="LEARNING"), "WRONG_ROLE"), (said("request-" + "0" * 16, "t1"), "UNKNOWN_REQUEST")):
        assert result(one(asking), answering(bad)) == (["ADMITTED"], [("UNBOUND", reason)]), reason
        assert result(one(asking), answering(bad + good))[0] == ["ANSWERED"]
    assert result(one(asking), answering(good + good)) == (["ANSWERED"], [("ANSWERED", None), ("REPEATED", "ALREADY_ANSWERED")])
    assert result(answering(good), one(asking)) == (["ADMITTED"], [("UNBOUND", "UNKNOWN_REQUEST")])  # before it was asked
    # Three roles have a field for it. A ranking, a quoted claim or a relation does not say which question it answers; such a question waits.
    for role, contract in SD.CONTRACT_OF.items():
        key = SD.ANSWERED_IN.get(role)
        assert role in DS.ROLE_CONTRACTS[contract][0]
        asked = row(ask(role=role))
        status = SD.route([one(asked)], 0)[0]
        assert codes(status) == ([("ADMITTED", None)] if key else [("DEFERRED", "ROLE_CANNOT_ANSWER")]) and bool(SD.suggested_cases(status)) == bool(key)
        if key:
            answer = said(SD.request_id(asked, ask(role=role)), "t1", role=role)
            assert result(one(asked), answering(answer)) == (["ANSWERED"], [("ANSWERED", None)])
            assert SD.answers(contract.replace("v2", "v1"), role, {}, []) == []
    items = [{"id": own, "text": "q"}, {"id": "t1", "text": "x"}]
    assert SD.answers("role-output-p3-v2", "WALLET", {"reading": "INSUFFICIENT", "fact_ids": [own, "t1"], "why": "Too few."}, items) == []
    for role, output in (("RELATIONS", {"relations": [{"left": own, "right": "t1", "kind": "IMPLIES", "why": "x"}]}), ("SCOUT", {"ranking": [own, "t1"], "why": "x"}),
                         ("IMPROVEMENT", {"evidence_ids": [own, "t1"]}), ("IMPROVEMENT_REVIEWER", {"evidence_ids": [own, "t1"], "verdict": "BLOCKER"})):
        assert SD.answers(SD.CONTRACT_OF.get(role, "role-output-p5-v3"), role, output, items) == []


def test_every_occurrence_of_a_question_stands_alone() -> None:
    """F01-B: the same words about other evidence, another subject or at another time are another request."""
    first = row(ask())
    others = {"evidence": row(ask(ids=("t2",)), plan="3" * 64), "text of the evidence": row(ask(evidence_sha256={"t1": "f" * 64}), plan="3" * 64), "subject": row(ask(), plan="3" * 64, subject="b" * 64)}
    for name, second in others.items():
        for sets in ([one(first), one(second, at=1, name="set-b")], [one(first, second)]):
            assert asked_codes(sets, 1) == [("ADMITTED", None)] * 2, name
        ids = [SD.request_id(r, r["requests"][0]) for r in (first, second)]
        assert len(set(ids)) == 2
        for k in (0, 1):  # answering one never closes the other, and the answer of the other context cannot be borrowed
            asked = (first, second)[k]["requests"][0]
            given = [dict(said(ids[k], "t1")[0], text_sha256=SD.sha(SD.request_text(asked).encode()), facts_sha256=asked["evidence_sha256"])]
            got, _ = SD.route([one(first, second), one(row(plan="4" * 64, answers=given), at=HOUR, name="set-c")], HOUR)
            assert [r["status"] for r in got] == [["ANSWERED", "ADMITTED"], ["ADMITTED", "ANSWERED"]][k], name
    # The same context in another plan is a duplicate, also while the first one is answered; two evidence items in another order too.
    pair = lambda ids, plan: row(ask(ids=ids), plan=plan * 64)  # noqa: E731
    assert asked_codes([one(pair(("t1", "t2"), "1")), one(pair(("t2", "t1"), "2"), name="set-b")], 0) == [("ADMITTED", None), ("DUPLICATE", "ALREADY_ASKED")]
    # Reopened after the deadline: each response belongs to the occurrence it names, a late one answers nothing.
    again = row(ask(), plan="2" * 64)
    old, new = (SD.request_id(r, ask()) for r in (first, again))
    history = [one(first), one(again, at=73 * HOUR, name="set-b")]
    for ids, status, results in (([old], ["EXPIRED", "ADMITTED"], [("LATE", "DEADLINE_PASSED")]), ([new], ["EXPIRED", "ANSWERED"], [("ANSWERED", None)]),
                                 ([old, new], ["EXPIRED", "ANSWERED"], [("LATE", "DEADLINE_PASSED"), ("ANSWERED", None)])):
        got, responses = SD.route([*history, one(row(plan="5" * 64, answers=[a for i in ids for a in said(i, "t1")]), at=74 * HOUR, name="set-c")], 74 * HOUR)
        assert [r["status"] for r in got] == status and [(r["result"], r["reason"]) for r in responses] == results
    for at, status in ((72 * HOUR - 1, "ANSWERED"), (72 * HOUR, "EXPIRED")):
        assert SD.route([one(first), one(row(plan="5" * 64, answers=said(old, "t1")), at=at, name="set-b")], at)[0][0]["status"] == status
    # A replayed plan opens nothing, not even after the deadline; a duplicate or deferred question has no answerable id.
    assert asked_codes([one(first), one(first, at=73 * HOUR, name="set-b")], 73 * HOUR)[1] == ("DUPLICATE", "ALREADY_ASKED")
    copied = SD.route([one(first, again), one(row(plan="5" * 64, answers=said(new, "t1")), at=HOUR, name="set-b")], HOUR)
    assert codes(copied[0]) == [("ADMITTED", None), ("DUPLICATE", "ALREADY_ASKED")] and [(r["result"], r["reason"]) for r in copied[1]] == [("UNBOUND", "NOT_ADMITTED")]


def test_a_suggested_question_fits_a_native_case() -> None:
    from tools.alpha import run_hermes_provider_specialists as OP
    assert SD.MAX_TEXT == OP.MAX_ITEM_TEXT
    room = SD.MAX_TEXT - len(SD.request_text(ask("")))
    for size, code in ((room, ("ADMITTED", None)), (room + 1, ("DEFERRED", "QUESTION_TOO_LONG"))):
        got = SD.route([one(row(ask("x" * size)))], 0)[0]
        assert codes(got) == [code]
        for case in SD.suggested_cases(got):
            OP._supplied_ids(case["contract"], {"LEARNING": [], **case["supplied"]})
    assert room >= 160 and len(SD.request_text(ask("x" * 160, ids=("trial-" + "a" * 16,)))) <= SD.MAX_TEXT


def test_questions_share_a_suggested_case_only_with_agreeing_facts() -> None:
    """One native case holds an id once, so two texts under one id need two cases."""
    size = lambda *rows: [len(c["copy_facts"]) for c in SD.suggested_cases(SD.route([one(*rows)], 0)[0])]  # noqa: E731
    other = row(ask(evidence_sha256={"t1": "f" * 64}), plan="2" * 64)
    assert size(row(ask()), row(ask("And why?"), plan="2" * 64)) == [2] and size(row(ask()), row(ask(ids=("t2",)), plan="2" * 64)) == [2]
    assert size(row(ask()), other) == [1, 1] and size(row(ask()), other, row(ask("And why?"), plan="3" * 64)) == [2, 1]
    assert size(row(ask()), row(ask(role="LEARNING", evidence_sha256={"t1": "f" * 64}), plan="2" * 64)) == [2]  # each role has its own facts
    assert size(row(ask()), row(ask(role="WALLET"), plan="2" * 64)) == [1, 1]


def test_specialist_exchange_is_closed() -> None:
    silent = dict(row(review=None), receipt_id=None, subject_sha256=None)
    good, own = ask(), "request-" + "0" * 16
    answer = said(own, "t1")[0]
    assert SD.check_exchange([row(good), silent, row(answers=[answer]), row(carried=[own])]) and not {"IMPROVEMENT", "IMPROVEMENT_REVIEWER"} & set(SD.CONTRACT_OF)
    without = lambda d, k: {i: v for i, v in d.items() if i != k}  # noqa: E731
    for bad in (None, {}, [None], [dict(row(), extra=1)], [row(review="YES")], [row(*[good] * 5)], [row(ask(role="IMPROVEMENT"))],
                [row(ask(role="A2_RESEARCH"))], [row(ask(role=["EXECUTION"]))], [row(dict(good, tool="shell"))], [row(ask(ids=()))], [row(ask(evidence_ids=[1]))],
                [row(ask(question=""))], [row(without(good, "why"))], [row(ask(**{"from": "EXECUTION"}))], [dict(row(), requests=None)],
                [row(without(good, "evidence_sha256"))], [row(ask(evidence_sha256={"t2": "e" * 64}))], [row(ask(evidence_sha256={"t1": "x"}))], [row(ask(ids=(own,)))],
                [dict(row(good), receipt_id=None)], [dict(row(good), subject_sha256=None)], [row(carried=["t1"])], [dict(row(), carried=None)],
                # the unmerged first form of version 3 recorded a bare id: it says nothing about an answer and is refused, never read as one
                [{"plan_sha256": "1" * 64, "review": None, "requests": [], "answers": [own]}], [dict(row(carried=[own]), answers=[own])],
                [row(answers=[answer], carried=[])], [row(answers=[dict(answer, facts_sha256={})])], [row(answers=[dict(answer, facts_sha256={own: "e" * 64})])],
                [row(answers=[dict(answer, role="SCOUT")])], [row(answers=[dict(answer, text_sha256="x")])], [row(answers=[dict(answer, quality="VERIFIED")])], [row(answers=[without(answer, "response_sha256")])]):
        with pytest.raises((CycleStop, TypeError)):
            SD.check_exchange(bad)


def test_every_asked_role_can_answer_under_the_later_contracts() -> None:
    """S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01 R005: one field for supplied questions in the contracts of the five roles that had none."""
    wide = lambda sets, now=HOUR: SD.route(sets, now, True)  # noqa: E731

    def said_in(own, effect="SUPPORTS", ids=("t1",), role="FALSIFIER"):
        items = [{"id": own, "text": SD.request_text(ask(role=role))}, *({"id": i, "text": t} for i, t in FACTS.items())]
        return SD.answers(SD.CONTRACT_OF_V4[role], role, {"responses": [dict(request_id=own, effect=effect, fact_ids=list(ids), text="It follows from the size.")]}, items)
    for role, contract in SD.CONTRACT_OF_V4.items():
        assert role in DS.ROLE_CONTRACTS[contract][0]
        asking = row(ask(role=role))
        own = SD.request_id(asking, ask(role=role))
        assert codes(wide([one(asking)])[0]) == [("ADMITTED", None)] and wide([one(asking)])[0][0]["contract"] == contract
        assert codes(SD.route([one(asking)], 0)[0]) == [("ADMITTED", None) if role in SD.ANSWERED_IN else ("DEFERRED", "ROLE_CANNOT_ANSWER")]  # rule set 3 as before
        given = said(own, "t1", role=role) if role in SD.ANSWERED_IN else said_in(own, role=role)
        assert ("effect" in given[0]) == (role not in SD.ANSWERED_IN)
        got, responses = wide([one(asking), one(row(plan="2" * 64, answers=given), at=HOUR, name="set-b")])
        assert codes(got) == [("ANSWERED", None)] and got[0]["answered_by"].get("effect") == (None if role in SD.ANSWERED_IN else "SUPPORTS") and responses[0]["quality"] == "UNVERIFIED"
        assert SD.check_exchange([row(plan="2" * 64, answers=given)])
    # An honest "cannot answer" closes the question without support, and it is not asked again; so does no other unbound response.
    asking = row(ask(role="FALSIFIER"))
    own = SD.request_id(asking, ask(role="FALSIFIER"))
    reply = lambda given, at=HOUR: one(row(plan="2" * 64, answers=given), at=at, name="set-b")  # noqa: E731
    unable = said_in(own, "CANNOT_ANSWER", ())
    got, responses = wide([one(asking), reply(unable), one(row(ask(role="FALSIFIER"), plan="3" * 64), at=HOUR, name="set-c")])
    assert codes(got) == [("UNANSWERABLE", "ROLE_LACKS_THE_FACTS"), ("DUPLICATE", "ALREADY_ASKED")] and SD.suggested_cases(got) == [] and responses[0]["result"] == "UNANSWERABLE"
    for given, code in ((said_in(own, ids=("t2",)), ("UNBOUND", "EVIDENCE_NOT_CITED")), (said_in(own, role="FORECASTER"), ("UNBOUND", "WRONG_ROLE"))):
        got, responses = wide([one(asking), reply(given)])
        assert got[0]["status"] == "ADMITTED" and (responses[0]["result"], responses[0]["reason"]) == code
    late, responses = wide([one(asking), reply(said_in(own), 72 * HOUR)], 72 * HOUR)
    assert late[0]["status"] == "EXPIRED" and responses[0]["result"] == "LATE"
    # What an answer means for the plan that asked: a contradiction outweighs support, silence and "cannot answer" mean nothing.
    two = row(ask(role="FALSIFIER"), ask(role="FORECASTER"))
    first, second = (SD.request_id(two, r) for r in two["requests"])
    for effects, found in ((("SUPPORTS", None), "SUPPORTS"), (("CONTRADICTS", "SUPPORTS"), "CONTRADICTS"), (("SUPPORTS", "CONTRADICTS"), "CONTRADICTS"), ((None, "CANNOT_ANSWER"), None)):
        given = [a for q, role, e in ((first, "FALSIFIER", effects[0]), (second, "FORECASTER", effects[1])) if e for a in said_in(q, e, () if e == "CANNOT_ANSWER" else ("t1",), role)]
        assert SD.effects([one(two), reply(given)]).get("1" * 64) == found
    assert SD.effects([]) == {}
    for bad in (dict(effect="BUY"), dict(effect=None), dict(facts_sha256={}), dict(role="EXECUTION"), dict(extra=1)):
        with pytest.raises(CycleStop, match="EXCHANGE_INVALID"):
            SD.check_exchange([row(plan="2" * 64, answers=[dict(said_in(own)[0], **bad)])])
