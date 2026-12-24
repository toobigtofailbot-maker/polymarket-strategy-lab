"""Bounded questions between specialists (R003). CONTROLLED_FIXTURE: hand-made exchange rows, no model."""
import copy

import pytest

from src.data_layer.analytical_research import specialist_delegation as SD
from src.data_layer.analytical_research.research_optimization import CycleStop
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS

NS, HOUR = 10 ** 9, 3600 * 10 ** 9


def ask(question="Is the fill at the ask real?", role="EXECUTION", **changes):
    return {"from": "IMPROVEMENT", "role": role, "question": question, "why": "It decides the idea.", "evidence_ids": ["t1"], **changes}


def row(*requests, plan="1" * 64, review="NO_OBJECTION", answers=()):
    return {"plan_sha256": plan, "review": review, "requests": list(requests), "answers": list(answers)}


def one(*rows, at=0, name="set-a"):
    return {"set_id": name, "at_ns": at, "rows": list(rows)}


def codes(routed):
    return [(r["status"], r["reason"]) for r in routed]


def test_specialist_questions_are_bounded_and_answered_once() -> None:
    got = SD.route([one(row(ask()))], 0)
    assert codes(got) == [("ADMITTED", None)] and got[0]["contract"] == "role-output-p4-v2" and got[0]["depth"] == 1 and got[0]["fallback"] == "DETERMINISTIC_RESEARCH_CONTINUES"
    assert got[0]["depends_on"] == {"set_id": "set-a", "plan_sha256": "1" * 64} and got[0]["deadline_ns"] == 72 * HOUR
    own = got[0]["request_id"]
    assert SD.suggested_cases(got) == [{"contract": "role-output-p4-v2", "supplied": {"EXECUTION": [{"id": own, "text": "Is the fill at the ask real?"}]}, "authorizes": "NOTHING"}]
    # The same question in other spacing or from the other role is one request; to another role it is a second one.
    same = [ask(), ask("is the FILL  at the ask real?", **{"from": "IMPROVEMENT_REVIEWER"}), ask(role="LEARNING")]
    assert codes(SD.route([one(row(*same))], 0)) == [("ADMITTED", None), ("DUPLICATE", "ALREADY_ASKED"), ("ADMITTED", None)]
    # An answer closes it; a question raised by an answering plan is refused, so there is no chain and no loop.
    later = one(row(ask("And why?"), plan="2" * 64, answers=[own]), at=HOUR, name="set-b")
    done = SD.route([one(row(ask())), later], HOUR)
    assert codes(done) == [("ANSWERED", None), ("REFUSED", "DEPTH_LIMIT")] and done[0]["answered_by"] == {"set_id": "set-b", "plan_sha256": "2" * 64} and not SD.suggested_cases(done)
    assert codes(SD.route([one(row(ask())), later, one(row(ask()), at=2 * HOUR, name="set-c")], 2 * HOUR))[-1] == ("DUPLICATE", "ALREADY_ASKED")
    # Budgets of one set and of everything open defer, never drop; time ends the waiting and may reopen the question.
    many = [row(*(ask(f"q {i} {k}") for k in range(2)), plan=f"{i:064x}") for i in range(4)]
    assert codes(SD.route([one(*many)], 0)) == [("ADMITTED", None)] * 4 + [("DEFERRED", "SET_BUDGET")] * 4
    three = [one(*[row(ask(f"{n} {i}"), plan=f"{i:064x}") for i in range(4)], name=f"set-{n}") for n in range(3)]
    assert codes(SD.route(three, 0)) == [("ADMITTED", None)] * 8 + [("DEFERRED", "OPEN_BUDGET")] * 4
    assert codes(SD.route([one(row(ask()))], 72 * HOUR)) == [("EXPIRED", "DEADLINE_PASSED")] and codes(SD.route([one(row(ask()))], 72 * HOUR - 1)) == [("ADMITTED", None)]
    assert codes(SD.route([one(row(ask())), one(row(ask()), at=73 * HOUR, name="set-b")], 73 * HOUR)) == [("EXPIRED", "DEADLINE_PASSED"), ("ADMITTED", None)]
    assert codes(SD.route([one(row(ask())), one(row(ask()), at=72 * HOUR, name="set-b")], 72 * HOUR)) == [("EXPIRED", "DEADLINE_PASSED"), ("ADMITTED", None)]
    late = SD.route([one(row(ask())), one(row(), at=73 * HOUR, name="set-b"), one(row(answers=[own]), at=74 * HOUR, name="set-c")], 74 * HOUR)
    assert codes(late) == [("ANSWERED", None)] and late[0]["answered_by"]["set_id"] == "set-c"  # a late answer is still recorded
    assert codes(SD.route([one(row(answers=["request-" + "0" * 16]))], 0)) == [] and SD.route([], 0) == []  # an answer to nothing changes nothing
    before = [one(row(ask()))]
    kept = copy.deepcopy(before)
    SD.route(before, 99 * HOUR)
    assert before == kept


def test_specialist_exchange_is_closed() -> None:
    assert SD.check_exchange([row(ask()), row(review=None)]) and not {"IMPROVEMENT", "IMPROVEMENT_REVIEWER"} & set(SD.CONTRACT_OF)
    for role, contract in SD.CONTRACT_OF.items():
        assert role in DS.ROLE_CONTRACTS[contract][0]
    good = ask()
    for bad in (None, {}, [None], [dict(row(), extra=1)], [row(review="YES")], [row(answers=["t1"])], [row(answers=[["x"]])], [row(*[good] * 5)], [row(ask(role="IMPROVEMENT"))],
                [row(ask(role="A2_RESEARCH"))], [row(ask(role=["EXECUTION"]))], [row(dict(good, tool="shell"))], [row(ask(evidence_ids=[]))], [row(ask(evidence_ids=[1]))],
                [row(ask(question=""))], [row({k: v for k, v in good.items() if k != "why"})], [row(ask(**{"from": "EXECUTION"}))], [dict(row(), requests=None)]):
        with pytest.raises((CycleStop, TypeError)):
            SD.check_exchange(bad)
