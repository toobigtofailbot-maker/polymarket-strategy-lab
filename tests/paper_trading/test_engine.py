from decimal import Decimal
import json

import pytest

from src.paper_trading import (
    PaperEngine,
    PaperMarketEvent,
    PaperStore,
    PaperTradingError,
    build_paper_intent,
)
from src.paper_trading.engine import state_from_mapping, state_to_mapping
from src.research_runtime.executable_edge.evaluator import _aggressive, _passive

from tests.paper_trading.conftest import edge_stack, generous_limits, make_engine, paper_book
from tests.paper_trading.test_models import _research_binding, _research_intent


def _intent(binding, *, decision=100, quantity="4", side="BUY", reference=None):
    return build_paper_intent(
        binding,
        market_id="market:a",
        asset_id="asset:a",
        side=side,
        quantity=quantity,
        order_style=binding.execution_mode,
        reference_price=reference
        or ("0.49" if binding.execution_mode == "PASSIVE_MAKER" else "0.5"),
        decision_time_ns=decision,
    )


def test_order_lifecycle_idempotency_partial_fill_cancel_and_expiry(tmp_path) -> None:
    store, engine = make_engine(tmp_path / "aggressive.sqlite3")
    engine.process_market_event(paper_book(100, ask_size="2"))
    intent = _intent(engine.state.binding, quantity="4")
    opened = engine.submit(intent)
    assert opened.status == "OPEN"
    assert engine.submit(intent) == opened
    engine.process_market_event(paper_book(110, ask_size="2"))
    final = next(
        order for order in engine.state.orders if order.intent_id == intent.intent_id
    )
    assert final.status == "CANCELLED" and final.filled_quantity == "2"
    types = [event.event_type for event in store.events()]
    assert types.index("RISK_DECIDED") < types.index("ORDER_OPENED")
    assert "PAPER_FILL" in types
    assert types.index("PAPER_FILL") < types.index("ORDER_CANCELLED")
    assert types[-1] == "FILL_MARKOUT"
    store.close()

    store, engine = make_engine(tmp_path / "passive.sqlite3", mode="PASSIVE_MAKER")
    engine.process_market_event(paper_book(100))
    first = engine.submit(_intent(engine.state.binding))
    engine.process_market_event(paper_book(110, bid_size="5"))
    assert (
        next(
            order for order in engine.state.orders if order.order_id == first.order_id
        ).filled_quantity
        == "0"
    )
    engine.advance_time(161)
    assert (
        next(
            order for order in engine.state.orders if order.order_id == first.order_id
        ).status
        == "EXPIRED"
    )
    second = engine.submit(_intent(engine.state.binding, decision=200))
    assert second.status == "OPEN"
    assert engine.cancel(second.order_id, 201).status == "CANCELLED"
    store.close()


def test_clock_advance_executes_due_aggressive_arrival_from_known_book(tmp_path) -> None:
    store, engine = make_engine(tmp_path / "clock-arrival.sqlite3")
    engine.process_market_event(paper_book(100))
    opened = engine.submit(_intent(engine.state.binding, decision=101, quantity="2"))
    assert opened.status == "OPEN" and engine.state.fills == ()

    engine.advance_time(111)

    final = next(order for order in engine.state.orders if order.order_id == opened.order_id)
    assert final.status == "FILLED" and final.filled_quantity == "2"
    assert engine.state.fills[0].market_truth_lineage == "fixture:book:100"
    store.close()


def test_one_order_replay_matches_wp172_fill_and_fee_semantics(tmp_path) -> None:
    model, _exp, _ev, trace, window, assessment, binding = edge_stack()
    store, engine = make_engine(tmp_path / "aggressive.sqlite3")
    engine.process_market_event(paper_book(100))
    engine.submit(_intent(binding))
    arrival = PaperMarketEvent(
        "BOOK",
        "market:a",
        "asset:a",
        109,
        110,
        "wp172:arrival",
        (("0.49", "5"),),
        (("0.51", "5"), ("0.55", "5")),
    )
    engine.process_market_event(arrival)
    paper_order = engine.state.orders[0]
    wp172 = _aggressive(trace.events[0], window, model, Decimal("4"))
    assert wp172 is not None
    assert paper_order.filled_quantity == assessment.filled_quantity == str(wp172[0])
    assert (
        Decimal(paper_order.fill_notional) / Decimal(paper_order.filled_quantity)
        == wp172[2]
    )
    assert paper_order.fee_paid == assessment.fee_cost
    paper_fill = engine.state.fills[0]
    assert paper_fill.spread_cost == assessment.spread_cost == str(wp172[3])
    assert Decimal(paper_fill.latency_cost) == Decimal(assessment.latency_cost) == wp172[4]
    assert (
        paper_fill.depth_slippage_cost
        == assessment.depth_slippage_cost
        and Decimal(paper_fill.depth_slippage_cost) == wp172[5]
    )
    assert (
        engine.state.markouts[0].adverse_selection_cost
        == assessment.adverse_selection_cost
    )
    store.close()


def test_passive_without_same_price_arrival_liquidity_never_fills(tmp_path) -> None:
    store, engine = make_engine(tmp_path / "passive-empty.sqlite3", mode="PASSIVE_MAKER")
    engine.process_market_event(paper_book(100, bid="0.48"))
    opened = engine.submit(_intent(engine.state.binding))
    engine.process_market_event(
        PaperMarketEvent(
            "TRADE", "market:a", "asset:a", 114, 115, "trade:eligible",
            side="SELL", price="0.49", size="100",
        )
    )
    current = next(order for order in engine.state.orders if order.order_id == opened.order_id)
    assert current.passive_fill_eligible is False
    assert current.filled_quantity == "0" and engine.state.fills == ()
    engine.advance_time(161)
    assert engine.state.orders[0].status == "EXPIRED"
    store.close()


def test_market_asset_identity_mismatch_never_opens_or_fills(tmp_path) -> None:
    store, engine = make_engine(tmp_path / "market-identity.sqlite3")
    engine.process_market_event(paper_book(100))
    mismatched = build_paper_intent(
        engine.state.binding,
        market_id="market:b", asset_id="asset:a", side="BUY", quantity="1",
        order_style="AGGRESSIVE_TAKER", reference_price="0.5", decision_time_ns=101,
    )
    assert engine.submit(mismatched).status == "REJECTED"
    assert "MARKET_DATA_UNAVAILABLE" in engine.state.risk_decisions[-1].reason_codes
    with pytest.raises(PaperTradingError, match="MARKET_EVENT_INVALID"):
        engine.process_market_event(
            PaperMarketEvent(
                "BOOK", "market:b", "asset:a", 109, 110, "wrong-market",
                (("0.49", "5"),), (("0.51", "5"),),
            )
        )
    assert engine.state.fills == ()
    store.close()

    model, _exp, _ev, trace, window, assessment, binding = edge_stack("PASSIVE_MAKER")
    store, engine = make_engine(tmp_path / "passive.sqlite3", mode="PASSIVE_MAKER")
    engine.process_market_event(paper_book(100))
    engine.submit(_intent(binding))
    engine.process_market_event(paper_book(110, bid_size="5", ask_size="5"))
    assert engine.state.fills == ()
    engine.process_market_event(
        PaperMarketEvent(
            "TRADE",
            "market:a",
            "asset:a",
            114,
            115,
            "wp172:trade:1",
            side="SELL",
            price="0.49",
            size="5",
        )
    )
    assert engine.state.fills == ()
    engine.process_market_event(
        PaperMarketEvent(
            "TRADE",
            "market:a",
            "asset:a",
            119,
            120,
            "wp172:trade:2",
            side="SELL",
            price="0.49",
            size="4",
        )
    )
    paper_order = engine.state.orders[0]
    wp172 = _passive(trace.events[0], window, model, Decimal("4"))
    assert wp172 is not None
    assert paper_order.filled_quantity == assessment.filled_quantity == str(wp172[0])
    assert paper_order.fee_paid == assessment.fee_cost
    assert engine.state.fills[0].spread_cost == assessment.spread_cost == "0"
    assert (
        engine.state.fills[0].depth_slippage_cost
        == assessment.depth_slippage_cost
        == "0"
    )
    assert engine.state.fills[0].latency_cost == assessment.latency_cost == "0"
    store.close()


def test_nonzero_markout_reporting_matches_wp172(tmp_path) -> None:
    model, _exp, _ev, _trace, _window, assessment, binding = edge_stack(
        markout_horizon_ns=10
    )
    with PaperStore(tmp_path / "markout.sqlite3", create=True) as store:
        engine = PaperEngine.create(
            store,
            binding,
            generous_limits(),
            assessment=assessment,
            cost_model=model,
            session_label="markout",
            created_time_ns=1,
        )
        engine.process_market_event(paper_book(100))
        engine.submit(_intent(binding))
        engine.process_market_event(paper_book(110, ask_size="5"))
        assert engine.state.markouts == ()
        engine.process_market_event(
            paper_book(120, bid="0.44", ask="0.46", ask_size="5")
        )
        assert (
            engine.state.markouts[0].adverse_selection_cost
            == assessment.adverse_selection_cost
            == "0.2"
        )


def test_pause_and_kill_controls_fail_closed_and_kill_is_terminal(tmp_path) -> None:
    store, engine = make_engine(tmp_path / "controls.sqlite3")
    engine.process_market_event(paper_book(100))
    engine.pause(101)
    paused = engine.submit(_intent(engine.state.binding, decision=102, quantity="1"))
    assert paused.status == "REJECTED"
    assert engine.state.risk_decisions[-1].reason_codes == ("CONTROL_NOT_RUNNING",)
    engine.resume(103)
    opened = engine.submit(_intent(engine.state.binding, decision=104, quantity="1"))
    assert opened.status == "OPEN"
    engine.kill(105)
    assert engine.state.control_state == "KILLED"
    assert (
        next(
            item for item in engine.state.orders if item.order_id == opened.order_id
        ).status
        == "CANCELLED"
    )
    with pytest.raises(PaperTradingError, match="CONTROL_TRANSITION_INVALID"):
        engine.resume(106)
    denied = engine.submit(_intent(engine.state.binding, decision=107, quantity="2"))
    assert denied.status == "REJECTED"
    assert "CONTROL_NOT_RUNNING" in engine.state.risk_decisions[-1].reason_codes
    store.close()


def test_resolution_pending_and_deterministic_settlement(tmp_path) -> None:
    store, engine = make_engine(tmp_path / "paper.sqlite3")
    engine.process_market_event(paper_book(100))
    engine.submit(_intent(engine.state.binding, quantity="2"))
    engine.process_market_event(paper_book(110))
    engine.process_market_event(
        PaperMarketEvent(
            "RESOLUTION", "market:a", "asset:a", 119, 120, "resolution:ambiguous"
        )
    )
    assert "market:a" in engine.state.resolution_pending
    denied = engine.submit(_intent(engine.state.binding, decision=121, quantity="1"))
    assert denied.status == "REJECTED"
    engine.process_market_event(
        PaperMarketEvent(
            "RESOLUTION",
            "market:a",
            "asset:a",
            129,
            130,
            "resolution:winner",
            winner_asset_id="asset:a",
        )
    )
    assert engine.state.account.positions == ()
    assert engine.state.account.cash == "100.9698"
    store.close()


def test_create_research_reuses_wp173_machinery(tmp_path) -> None:
    with PaperStore(tmp_path / "research.sqlite3", create=True) as store:
        engine = PaperEngine.create_research(
            store,
            _research_binding(),
            generous_limits(),
            session_label="research-session",
            created_time_ns=100,
        )
        assert engine.summary()["binding_kind"] == "RESEARCH_PAPER"
        assert store.events()[0].data["research_paper_only"] is True
        assert store.events()[0].data["gate_c_eligible"] is False


def test_research_engine_uses_risk_fill_accounting(tmp_path) -> None:
    with PaperStore(tmp_path / "research.sqlite3", create=True) as store:
        binding = _research_binding()
        engine = PaperEngine.create_research(
            store, binding, generous_limits(), session_label="research", created_time_ns=100
        )
        engine.process_market_event(paper_book(100))
        order = engine.submit(_research_intent(binding, decision_time_ns=101))
        assert order.status == "OPEN"
        engine.process_market_event(paper_book(111))
        assert engine.state.orders[0].status == "FILLED"
        assert engine.state.fills and engine.state.account.cash != "100"
        assert engine.state.risk_decisions[0].result == "ALLOW"


def test_research_store_restart_replay_equivalent(tmp_path) -> None:
    path = tmp_path / "research.sqlite3"
    store = PaperStore(path, create=True)
    binding = _research_binding()
    engine = PaperEngine.create_research(
        store, binding, generous_limits(), session_label="research", created_time_ns=100
    )
    engine.process_market_event(paper_book(100))
    engine.submit(_research_intent(binding, decision_time_ns=101))
    engine.process_market_event(paper_book(111))
    expected = engine.state
    store.close()
    with PaperStore(path) as reopened_store:
        reopened = PaperEngine.open(reopened_store)
        assert reopened.state == expected
        malformed = state_to_mapping(reopened.state)
        malformed["binding"]["binding_kind"] = "UNKNOWN"
        with pytest.raises(PaperTradingError, match="BINDING_KIND_INVALID"):
            state_from_mapping(malformed)


def test_qualified_store_restart_replay_remains_green(tmp_path) -> None:
    path = tmp_path / "qualified.sqlite3"
    store, engine = make_engine(path)
    expected = engine.state
    store.close()
    with PaperStore(path) as reopened_store:
        assert PaperEngine.open(reopened_store).state == expected


def test_a_continued_session_carries_the_exact_closed_portfolio(tmp_path) -> None:
    binding = _research_binding(allowed_market_ids=("market:a", "market:b"), subject_refs=("market:a", "market:b"), decision_time_end_ns=10_000)

    def start(name, **limits):
        return PaperEngine.create_research(
            PaperStore(tmp_path / name, create=True), binding, generous_limits(**limits), session_label=name, created_time_ns=50
        )

    def go_on(name, previous, *, label="next", at=1_000, bound=binding, **limits):
        return PaperEngine.create_continued(
            PaperStore(tmp_path / name, create=True), previous, bound, generous_limits(**limits), session_label=label, created_time_ns=at
        )

    def trade(engine, at, side, quantity, bid="0.49", ask="0.51"):
        engine.process_market_event(paper_book(at, bid=bid, ask=ask))
        order = engine.submit(_research_intent(engine.state.binding, decision_time_ns=at + 1, side=side, quantity=quantity))
        engine.process_market_event(paper_book(at + 11, bid=bid, ask=ask))
        return order

    # ---- the same trades in one store and cut into three give the same money, cost and results.
    whole = start("whole.sqlite3")
    first = start("first.sqlite3")
    for engine in (whole, first):
        assert trade(engine, 100, "BUY", "10").status == "OPEN"
    before = first.store.current_head()
    second = go_on("second.sqlite3", first.store, at=200)
    assert first.store.current_head() == before  # the finished store is only read
    assert second.state.account == first.state.account and second.state.account.positions
    assert not (second.state.orders or second.state.fills or second.state.marks or second.state.books or second.state.risk_decisions)
    assert second.store.events()[0].data["continued_from"] == {
        "session_id": first.state.session_id, "last_sequence": before.last_sequence, "last_event_hash": before.last_event_hash, "state_hash": before.state_hash}

    # ---- without a fresh book the held asset has no value, and the unchanged risk check refuses even the sale.
    refused = second.submit(_research_intent(binding, decision_time_ns=210, side="SELL", quantity="4"))
    assert refused.status == "REJECTED"
    assert "MARKET_DATA_UNAVAILABLE" in second.state.risk_decisions[-1].reason_codes
    for engine in (whole, second):
        trade(engine, 300, "SELL", "4", bid="0.60", ask="0.62")
    third = go_on("third.sqlite3", second.store, at=400, max_single_order_notional="50")  # a later record may bring other limits
    for engine in (whole, third):
        trade(engine, 500, "SELL", "6", bid="0.30", ask="0.32")
    assert third.state.account == whole.state.account and not third.state.account.positions
    assert third.state.account.realized_pnl != "0" and third.state.account.daily_realized_pnl

    # ---- the native replay accepts the continued store after a restart.
    expected = third.state
    third.store.close()
    with PaperStore(tmp_path / "third.sqlite3") as again:
        reopened = PaperEngine.open(again)
        assert reopened.state == expected and reopened.state.control_state == "RUNNING"

    # ---- an end without a winner stays pending over the cut, and a later winner settles there.
    held = start("held.sqlite3")
    trade(held, 100, "BUY", "10")
    held.process_market_event(PaperMarketEvent("RESOLUTION", "market:a", None, 149, 150, "fixture:end"))
    assert held.state.resolution_pending == ("market:a",)
    later = go_on("later.sqlite3", held.store, at=200)
    assert later.state.resolution_pending == ("market:a",)
    later.process_market_event(PaperMarketEvent("RESOLUTION", "market:a", None, 249, 250, "fixture:winner", winner_asset_id="asset:a"))
    assert not later.state.account.positions and later.state.resolution_pending == ()

    # ---- refusals, each without a trace in the new store.
    def refuses(code, previous, **change):
        name = f"refused-{code}.sqlite3"
        with pytest.raises(PaperTradingError, match=code):
            go_on(name, previous, **change)
        with PaperStore(tmp_path / name) as left:
            assert left.load_state() is None and left.events() == ()

    refuses("INITIAL_CASH_CHANGED", second.store, initial_cash="101")
    refuses("PREVIOUS_SESSION_IS_LATER", second.store, at=310)
    refuses("FIELD_VALUE_INVALID", second.store, label="")
    refuses("SESSION_NOT_INITIALIZED", PaperStore(tmp_path / "empty.sqlite3", create=True))
    waiting = start("waiting.sqlite3")
    waiting.process_market_event(paper_book(100))
    waiting.submit(_research_intent(binding, decision_time_ns=101))
    refuses("PREVIOUS_SESSION_HAS_OPEN_ORDER", waiting.store)
    paused = start("paused.sqlite3")
    paused.pause(60)
    refuses("PREVIOUS_SESSION_NOT_RUNNING", paused.store)
    _, qualified = make_engine(tmp_path / "qualified-before.sqlite3")
    refuses("BINDING_KIND_INVALID", qualified.store)
    with pytest.raises(PaperTradingError, match="SESSION_ALREADY_EXISTS"):
        PaperEngine.create_continued(second.store, first.store, binding, generous_limits(), session_label="x", created_time_ns=1_000)

    # ---- an edited store never becomes an opening.
    connection = first.store.connection
    state = json.loads(connection.execute("SELECT state_json FROM paper_checkpoint").fetchone()[0])
    state["account"]["cash"] = "99"
    connection.execute("UPDATE paper_checkpoint SET state_json=?", (json.dumps(state, sort_keys=True, separators=(",", ":")),))
    connection.commit()
    refuses("PREVIOUS_SESSION_NOT_RUNNING", first.store, at=2_000)


@pytest.mark.parametrize("rate, fee", [("0.04", "0.03998"), ("0.000001", "0.00001"), ("0", "0")])
def test_a_fill_costs_the_exact_fee_of_its_own_market(tmp_path, rate, fee) -> None:
    path, binding = tmp_path / "fees.sqlite3", _research_binding(fee_rate_bps="700", market_fee_rates=(("market:a", rate),))
    with PaperStore(path, create=True) as store:
        engine = PaperEngine.create_research(store, binding, generous_limits(), session_label="fees", created_time_ns=100)
        engine.process_market_event(paper_book(100))
        assert engine.submit(_research_intent(binding, decision_time_ns=101)).reserved_cash == "4.28"  # what is set aside stays the upper bound
        engine.process_market_event(paper_book(111))
        assert engine.state.fills[0].fee == engine.state.orders[0].fee_paid == fee  # 4 x 0.04 x 0.51 x 0.49
        expected = engine.state
    with PaperStore(path) as store:
        assert PaperEngine.open(store).state == expected and PaperEngine.open(store).state.control_state == "RUNNING"
