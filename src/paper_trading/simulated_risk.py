"""Simulated risk profiles for isolated sizing research (S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01).

Replays already priced research opportunities, in time order, through the unchanged native paper risk decision and paper
accounting, once per profile. The question it answers: what would this list of opportunities have done to one simulated
account under these limits. It has no order, no store, no session and no live counterpart; a profile is named only here, and
no live module imports this file. Fees of the source are unknown, so every figure is before fees. Pure.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import ROUND_DOWN, Decimal

from .accounting import PaperAccount, apply_fill, free_cash, mark_account, new_account, reserve
from .models import (
    PaperFill,
    PaperIntent,
    PaperOrder,
    PaperRiskLimits,
    PaperTradingError,
    content_id,
    decimal_text,
    decimal_value,
    limits_mapping,
)
from .risk import evaluate_risk, limits_hash

MODE = "PAPER_SIMULATION_ONLY"
NS = 1_000_000_000
STEP = Decimal("0.01")
# Taker risk is counted as in the native decision: every share could cost one dollar.
PROFILES = {
    "SIM_BASELINE": PaperRiskLimits("1000", "100", "100", "300", 4, "100", "50", "500", 5 * NS),
    "SIM_EXPLORATORY": PaperRiskLimits("1000", "400", "500", "900", 12, "600", "400", "50", 5 * NS),
}
KEYS = {"market_id", "asset_id", "entry_ns", "exit_ns", "entry_price", "exit_price", "quantity"}


def profile_record(name: str) -> dict:
    """The closed identity of one profile: its mode, limits and the native digest of the limits."""
    if name not in PROFILES:
        raise PaperTradingError("SIMULATION_PROFILE_INVALID")
    return {"profile": name, "mode": MODE, "limits": limits_mapping(PROFILES[name]), "limits_hash": limits_hash(PROFILES[name]), "live_eligible": False}


def _checked(rows: list[dict]) -> list[dict]:
    """Closed rows in entry order. ``quantity`` is what the displayed book could fill at these prices on both sides."""
    if type(rows) is not list:
        raise PaperTradingError("OPPORTUNITY_INVALID")
    last = -1
    for row in rows:
        if (type(row) is not dict or set(row) != KEYS or not all(type(row[k]) is str and row[k] for k in KEYS - {"entry_ns", "exit_ns"})
                or not all(type(row[k]) is int and row[k] >= 0 for k in ("entry_ns", "exit_ns")) or row["exit_ns"] <= row["entry_ns"] or row["entry_ns"] < last
                or not all(0 < decimal_value(row[k], nonnegative=True) < 1 for k in ("entry_price", "exit_price"))
                or decimal_value(row["quantity"], nonnegative=True) <= 0):
            raise PaperTradingError("OPPORTUNITY_INVALID")
        last = row["entry_ns"]
    return rows


def _filled(account: PaperAccount, intent: PaperIntent, price: str, at: int) -> PaperAccount:
    """One complete fill through the native reservation and fill accounting."""
    cost = decimal_text(Decimal(intent.quantity) * Decimal(price)) if intent.side == "BUY" else "0"
    order = PaperOrder("sim", intent.intent_id, intent.market_id, intent.asset_id, intent.side, intent.order_style, intent.quantity, price, "0", "0", "0",
                       "OPEN", at, at, None, cost, intent.quantity if intent.side == "SELL" else "0", None, None)
    fill = PaperFill("sim", "sim", 1, intent.market_id, intent.asset_id, intent.side, intent.quantity, price, "0", "0", "0", "0", at, at, MODE)
    done = replace(order, status="FILLED", filled_quantity=intent.quantity, reserved_cash="0", reserved_quantity="0")
    return apply_fill(reserve(account, order), order, done, fill)


def _intent(row: dict, side: str, quantity: str, at: int) -> PaperIntent:
    body = {"market_id": row["market_id"], "asset_id": row["asset_id"], "side": side, "quantity": quantity, "reference_price": row["entry_price"], "at": at}
    return PaperIntent("1", content_id("paperintent:sha256:", body), MODE, row["market_id"], row["asset_id"], side, quantity, "AGGRESSIVE_TAKER",
                       row["entry_price"], at, None, True)


def _room(limits: PaperRiskLimits, account: PaperAccount, row: dict) -> Decimal:
    """The largest quantity worth asking for: the displayed size, the single-order cap and the cash above the reserve."""
    cash = free_cash(account) - Decimal(limits.minimum_free_cash_reserve)
    return min(Decimal(row["quantity"]), Decimal(limits.max_single_order_notional), cash).quantize(STEP, ROUND_DOWN)


def simulate(name: str, opportunities: list[dict], adverse: str = "0") -> dict:
    """One profile over the whole list. ``adverse``: dollars per share taken off every exit, for a cost stress. An asset that
    is still held is not bought again, so overlapping signals never count one move twice."""
    record, limits = profile_record(name), PROFILES[name]
    worse = decimal_value(adverse, nonnegative=True)
    account, held, reasons, trades = new_account(limits.initial_cash), [], {}, []
    marks: dict[str, str] = {}
    peak, low, turnover, exposure = Decimal(limits.initial_cash), Decimal(0), Decimal(0), Decimal(0)

    def settle(until: int | None) -> None:
        nonlocal account, peak, low
        while held and (until is None or min(h[0] for h in held) <= until):
            held.sort(key=lambda h: (h[0], h[1]["asset_id"]))
            at, row, quantity = held.pop(0)
            price = decimal_text(max(Decimal(row["exit_price"]) - worse, Decimal(0)))
            before = Decimal(account.realized_pnl)
            account = _filled(account, _intent(row, "SELL", quantity, at), price, at)
            marks.pop(row["asset_id"], None)
            trades.append((at, row["market_id"], Decimal(account.realized_pnl) - before))
            equity = Decimal(mark_account(account, marks)["equity"])
            peak, low = max(peak, equity), max(low, peak - equity)

    for row in _checked(opportunities):
        settle(row["entry_ns"])
        if any(h[1]["asset_id"] == row["asset_id"] for h in held):
            reasons["ALREADY_HELD"] = reasons.get("ALREADY_HELD", 0) + 1
            continue
        quantity = _room(limits, account, row)
        if quantity <= 0:
            reasons["NO_ROOM"] = reasons.get("NO_ROOM", 0) + 1
            continue
        intent = _intent(row, "BUY", decimal_text(quantity), row["entry_ns"])
        decision = evaluate_risk(intent=intent, limits=limits, account=account, orders=(), marks={**marks, row["asset_id"]: row["entry_price"]},
                                 control_state="RUNNING", reconciliation_blocked=False, resolution_pending=set(), last_market_receive_ns=row["entry_ns"],
                                 decided_time_ns=row["entry_ns"], conservative_buy_reserve=None)
        if decision.result != "ALLOW":
            for code in decision.reason_codes:
                reasons[code] = reasons.get(code, 0) + 1
            continue
        account = _filled(account, intent, row["entry_price"], row["entry_ns"])
        marks[row["asset_id"]] = row["entry_price"]
        held.append((row["exit_ns"], row, intent.quantity))
        notional = quantity * Decimal(row["entry_price"])
        turnover += notional
        exposure = max(exposure, sum(Decimal(p.quantity) * Decimal(marks[p.asset_id]) for p in account.positions))
    settle(None)
    return {**record, "opportunities": len(opportunities), "taken": len(trades), "refused": dict(sorted(reasons.items())), "adverse_per_share": adverse,
            "fees": "UNKNOWN", **_figures(trades, account, turnover), "max_drawdown": decimal_text(low), "max_exposure": decimal_text(exposure)}


def _figures(trades: list[tuple], account: PaperAccount, turnover: Decimal) -> dict:
    """PnL before unknown fees, its worst tail and how much of it rests on one market. Nothing traded gives no ratio."""
    values, by_market = sorted(v for _t, _m, v in trades), {}
    for _t, market, value in trades:
        by_market[market] = by_market.get(market, Decimal(0)) + value
    tail = values[:max(1, len(values) // 20)]
    gains = [v for v in by_market.values() if v > 0]
    return {"pnl": account.realized_pnl, "turnover": decimal_text(turnover), "worst_5_percent_mean": decimal_text((sum(tail) / len(tail)).quantize(Decimal("0.000001"))) if tail else None,
            "markets": len(by_market), "largest_market_share_of_gains": str(round(float(max(gains) / sum(gains)), 4)) if gains else None,
            "pnl_per_dollar_traded": str(round(float(Decimal(account.realized_pnl) / turnover), 6)) if turnover else None}


def compare(opportunities: list[dict], adverse: tuple[str, ...] = ("0", "0.01", "0.02")) -> dict:
    """Every profile on the same opportunities and cost stress; doing nothing is the zero that each must beat."""
    return {"mode": MODE, "live_eligible": False, "no_trade": {"pnl": "0", "max_drawdown": "0"},
            "runs": [simulate(name, opportunities, cost) for name in PROFILES for cost in adverse]}
