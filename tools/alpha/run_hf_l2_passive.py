"""Offline HF-L2 passive-quote counterfactual (S10-CAP-HF-L2-VALIDATION-01).

  run   --data-root ROOT --protocol FILE --protocol-sha256 HEX --out FILE --attempts FILE
        [--workers N] [--role development|challenge] [--cleared-result FILE]
  gate  --result FILE        exit 0 only if a development result cleared the frozen screen

ROOT holds ``receipts/ACQUISITION_PLAN.json`` and ``raw/<revision>/<object>`` (the PR306 layout).
The frozen protocol must match ``--protocol-sha256`` and name the plan digest. Books reuse the
PR306 loader, native WP169 reducer and state rules unchanged; trades come from the additive
typed iterator. The same PR306 imbalance signal places ONE hypothetical passive bid; a full
modeled entry needs actual SELL-aggressor prints on the same token strictly below the bid.
This is a counterfactual proxy, not a fill: queue position is unknown, fees are UNKNOWN, no
rebate is assumed. No transport, no orders. ``--out`` is aggregate JSON without paths or
rows; ``--attempts`` is the private per-attempt evidence (owner root, never Git).

Exit codes: 0 done, 1 refused (or gate locked).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from bisect import bisect_left, bisect_right
from decimal import Decimal
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from src.data_layer.analytical_research import hf_l2 as H  # noqa: E402
from tools.alpha import run_hf_l2_research as RR  # noqa: E402

PROTOCOL_SCHEMA = "s10-cap-hf-l2-validation-protocol"
SECOND = 1_000_000_000
HOUR_NS = 3600 * SECOND
DAY_NS = 24 * HOUR_NS
EXPIRY_NS = 10 * SECOND
Q_PRIMARY, Q_STRESS = Decimal(10), Decimal(100)
LAT_PRIMARY, LAT_STRESS = 1 * SECOND, 5 * SECOND
FEES = (Decimal(0), Decimal("0.005"), Decimal("0.01"), Decimal("0.03"))
ADVERSE = (Decimal(0), Decimal("0.01"), Decimal("0.03"))
Z_ONE_SIDED_95 = 1.645
MIN_FILLED, MIN_HOURS = 100, 24
SIDE_MIN_CHECKED, SIDE_MIN_RATIO = 1000, Decimal("0.95")
WINDOWS = {"development": ("2026-11-18", "2026-11-19"), "challenge": ("2026-11-20", "2026-11-21")}
WINDOW_HOURS = 48


Refused = RR.Refused  # one closed refusal type across both HF tools


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ── Book and trade helpers (PR306 state rule) ───────────────────────────────


def clean_interval(timeline, start: int, end: int) -> bool:
    """Chosen token continuously fresh and valid on [start, end] (no gap, no invalid snapshot)."""
    times, events = timeline
    i = bisect_right(times, start)
    if i == 0:
        return False
    e = events[i - 1]
    if not e.valid or start - e.availability_time_ns > RR.FRESH_NS or start - e.event_time_ns > RR.FRESH_NS:
        return False
    coverage = e.event_time_ns + RR.FRESH_NS  # event <= receive, so event time ends freshness first
    while i < len(times) and times[i] <= end:
        e = events[i]
        if not e.valid or times[i] > coverage or times[i] - e.event_time_ns > RR.FRESH_NS:
            return False
        coverage = e.event_time_ns + RR.FRESH_NS
        i += 1
    return coverage >= end


def trade_through(trades, token: str, bid: Decimal, start: int, end: int) -> tuple[Decimal, list[str]]:
    """Unique SELL-aggressor quantity on ``token`` strictly below ``bid``, event AND receive inside (start, end)."""
    times, rows = trades
    qty, digests = Decimal(0), []
    for tr in rows[bisect_right(times, start):bisect_left(times, end)]:
        if tr.asset_id == token and tr.side == "SELL" and tr.price < bid and start < tr.event_time_ns < end:
            qty += tr.size
            digests.append(tr.source_row_digest)
    return qty, digests


def proceeds(levels, shares: Decimal, adverse: Decimal) -> Decimal:
    """Sell ``shares`` into displayed levels; prices lowered by ``adverse`` (floor 0); no depth -> 0."""
    got, left = Decimal(0), shares
    for price, size in levels:
        take = min(size, left)
        got += take * max(Decimal(0), price - adverse)
        left -= take
        if left <= 0:
            break
    return got


def pnl(q: Decimal, bid: Decimal, exit_state, adverse: Decimal, fee: Decimal) -> Decimal:
    if q == 0:
        return Decimal(0)
    sold = proceeds(exit_state.bids, q, adverse) if exit_state is not None else Decimal(0)
    return sold - q * bid - q * fee


def attempt_pnl(outcome: str, qty: Decimal, q: Decimal, bid: Decimal, exit_state, adverse, fee) -> Decimal:
    """Frozen primary rule: unresolved exposure takes the worst of zero and the full-size outcome."""
    if outcome == "FILLED":
        return pnl(q, bid, exit_state, adverse, fee)
    if outcome == "PARTIAL":
        return min(Decimal(0), pnl(qty, bid, exit_state, adverse, fee), pnl(q, bid, exit_state, adverse, fee))
    if outcome == "UNCERTAIN":
        return min(Decimal(0), pnl(q, bid, exit_state, adverse, fee))
    return Decimal(0)


def simulate(timeline, trades, t: int, bid: Decimal, q: Decimal, latency: int) -> dict:
    """One passive attempt on the chosen token (decision state already valid at ``t``)."""
    place = t + latency
    expiry = t + EXPIRY_NS
    placed_state, _reason = RR._state(timeline, place)
    if placed_state is None or not bid < placed_state.best_ask:
        return {"outcome": "NO_PLACEMENT", "qty": Decimal(0), "trades": []}
    qty, digests = trade_through(trades, placed_state.asset_id, bid, place, expiry)
    if not clean_interval(timeline, place, expiry):
        outcome = "UNCERTAIN"
    elif qty >= q:
        outcome = "FILLED"
    elif qty > 0:
        outcome = "PARTIAL"
    else:
        outcome = "NOT_FILLED"
    return {"outcome": outcome, "qty": qty, "trades": digests, "placement_digest": placed_state.source_event_digest}


def taker_comparator(decision_state, exit_state, q: Decimal) -> Decimal | None:
    """Aligned same-signal taker: buy ``q`` walking asks at t, sell walking bids at t+30 s."""
    cost, left = Decimal(0), q
    for price, size in decision_state.asks:
        take = min(size, left)
        cost += take * price
        left -= take
        if left <= 0:
            return proceeds(exit_state.bids, q, Decimal(0)) - cost if exit_state is not None else -cost
    return None


def side_semantics(timelines, trades_by_token) -> dict:
    consistent = inverse = ambiguous = no_state = 0
    for token, (_times, rows) in sorted(trades_by_token.items()):
        timeline = timelines.get(token)
        for tr in rows:
            state = RR._state(timeline, tr.availability_time_ns - 1)[0] if timeline else None
            if state is None:
                no_state += 1
            elif (tr.side == "SELL" and tr.price <= state.best_bid) or (tr.side == "BUY" and tr.price >= state.best_ask):
                consistent += 1
            elif (tr.side == "SELL" and tr.price >= state.best_ask) or (tr.side == "BUY" and tr.price <= state.best_bid):
                inverse += 1
            else:
                ambiguous += 1
    checked = consistent + inverse
    ratio = Decimal(consistent) / checked if checked else Decimal(0)
    verified = checked >= SIDE_MIN_CHECKED and ratio >= SIDE_MIN_RATIO
    return {"consistent": consistent, "inverse": inverse, "inside_spread_ambiguous": ambiguous,
            "no_fresh_state": no_state, "consistent_ratio": str(round(ratio, 6)),
            "status": "VERIFIED" if verified else "FILLS_UNVERIFIABLE"}


# ── Evaluation ───────────────────────────────────────────────────────────────


def _stats(rows) -> dict | None:
    base = RR._mean_se(rows)
    if base is None:
        return None
    se = base["hour_clustered_se"]
    return dict(base, one_sided_lb95=None if se is None else round(base["mean"] - Z_ONE_SIDED_95 * se, 8))


def evaluate(dataset: H.HfL2Dataset, trades: list[H.HfL2TradeEvent]) -> tuple[dict, list[dict]]:
    by_token: dict[str, list] = {}
    for e in dataset.books:
        by_token.setdefault(e.asset_id, []).append(e)
    timelines = {t: ([e.availability_time_ns for e in es], es) for t, es in by_token.items()}
    tokens = {t: m for m, pair in dataset.market_tokens for t in pair}
    unique, trade_counts = H.unique_hf_l2_trades(trades, tokens)
    tr_by: dict[str, list] = {}
    for tr in unique:  # already in (availability, event, digest) order
        tr_by.setdefault(tr.asset_id, []).append(tr)
    trades_by_token = {t: ([r.availability_time_ns for r in rs], rs) for t, rs in tr_by.items()}
    empty = ([], [])

    scenarios = {"primary": (Q_PRIMARY, LAT_PRIMARY), "latency_5s": (Q_PRIMARY, LAT_STRESS),
                 "capacity_100": (Q_STRESS, LAT_PRIMARY)}
    attempts, scheduled = [], 0
    for market, (inst, other) in dataset.market_tokens:
        all_times = timelines[inst][0] + timelines[other][0]
        t = -(-min(all_times) // RR.GRID_NS) * RR.GRID_NS
        last = max(all_times)
        while t <= last:
            scheduled += 1
            a, _ra = RR._state(timelines[inst], t)
            b, _rb = RR._state(timelines[other], t)
            if a is not None and b is not None:
                imbalance = (a.bid_size - a.ask_size) / (a.bid_size + a.ask_size)
                side = 1 if imbalance >= RR.THRESHOLD else -1 if imbalance <= -RR.THRESHOLD else 0
                if side:
                    token, state = (inst, a) if side > 0 else (other, b)
                    bid = state.best_bid
                    exit_state, _r = RR._state(timelines[token], t + RR.HORIZON_NS)
                    row = {"market": market, "token": token, "t": t, "side": side, "bid": bid,
                           "decision_digests": [a.source_event_digest, b.source_event_digest],
                           "exit_digest": None if exit_state is None else exit_state.source_event_digest,
                           "taker_per_share": None}
                    taker = taker_comparator(state, exit_state, Q_PRIMARY)
                    if taker is not None:
                        row["taker_per_share"] = taker / Q_PRIMARY
                    for name, (q, latency) in scenarios.items():
                        sim = simulate(timelines[token], trades_by_token.get(token, empty), t, bid, q, latency)
                        sim["pnl"] = {f"{adv}|{fee}": attempt_pnl(sim["outcome"], sim["qty"], q, bid, exit_state, adv, fee)
                                      for adv in ADVERSE for fee in FEES}
                        sim["adverse_full_exposure"] = (pnl(q, bid, exit_state, Decimal(0), Decimal(0))
                                                        if sim["outcome"] in ("PARTIAL", "UNCERTAIN") else None)
                        row[name] = sim
                    attempts.append(row)
            t += RR.GRID_NS

    report = {"grid_scheduled_points": scheduled, "attempts": len(attempts), "trades": dict(
        trade_counts, unique_mapped=len(unique), raw=len(trades)), "side_semantics": side_semantics(timelines, trades_by_token)}
    for name, (q, _lat) in scenarios.items():
        report[name] = summarize(attempts, name, q)
    aligned = [(r["t"] // HOUR_NS, r["taker_per_share"]) for r in attempts if r["taker_per_share"] is not None]
    report["taker_comparator_aligned"] = {"per_share": _stats(aligned), "entry_depth_short": len(attempts) - len(aligned),
                                          "same_attempts_primary_per_share": _stats(
                                              [(r["t"] // HOUR_NS, r["primary"]["pnl"]["0|0"] / Q_PRIMARY)
                                               for r in attempts if r["taker_per_share"] is not None])}
    return report, attempts


def summarize(attempts: list[dict], name: str, q: Decimal) -> dict:
    outcomes: dict[str, int] = {}
    for r in attempts:
        outcomes[r[name]["outcome"]] = outcomes.get(r[name]["outcome"], 0) + 1
    filled = [r for r in attempts if r[name]["outcome"] == "FILLED"]
    n = len(attempts)
    out = {"quote_shares": str(q), "outcomes": dict(sorted(outcomes.items())), "filled": len(filled),
           "filled_hours": len({r["t"] // HOUR_NS for r in filled}),
           "fill_ratio_all_attempts": None if not n else round(len(filled) / n, 6),
           "placed": n - outcomes.get("NO_PLACEMENT", 0)}
    if not n:
        return out
    grid = {}
    for key in sorted(attempts[0][name]["pnl"]):
        total = sum((r[name]["pnl"][key] for r in attempts), Decimal(0))
        grid[key] = {"all_attempt_per_share": str(round(total / (q * n), 8)), "total_usdc": str(total)}
    gross = sum((r[name]["pnl"]["0|0"] for r in attempts), Decimal(0))
    filled_total = sum((r[name]["pnl"]["0|0"] for r in filled), Decimal(0))
    ordered = sorted(attempts, key=lambda r: (r["t"], r["market"]))
    cum = peak = drawdown = Decimal(0)
    for r in ordered:
        cum += r[name]["pnl"]["0|0"]
        peak = max(peak, cum)
        drawdown = max(drawdown, peak - cum)
    edges = sorted([(r["t"], 1, r["bid"] * q) for r in filled] + [(r["t"] + RR.HORIZON_NS, -1, -r["bid"] * q) for r in filled],
                   key=lambda x: (x[0], x[1]))
    open_n = max_n = 0
    open_usd = max_usd = Decimal(0)
    for _t, dn, du in edges:
        open_n += dn
        open_usd += du
        max_n, max_usd = max(max_n, open_n), max(max_usd, open_usd)
    per_share = [(r["t"] // HOUR_NS, r[name]["pnl"]["0|0"] / q) for r in attempts]
    complete = [(r["t"] // HOUR_NS, r[name]["pnl"]["0|0"] / q) for r in attempts
                if r[name]["outcome"] in ("FILLED", "NOT_FILLED", "NO_PLACEMENT")]
    adverse_rows = [(r["t"] // HOUR_NS, (r[name]["adverse_full_exposure"] if r[name]["adverse_full_exposure"] is not None
                     else r[name]["pnl"]["0|0"]) / q) for r in attempts]
    out.update({
        "gross_total_usdc": str(gross), "all_attempt_gross_per_intended_share": str(round(gross / (q * n), 8)),
        "per_modeled_filled_share": None if not filled else str(round(filled_total / (q * len(filled)), 8)),
        "gross_per_window_hour_usdc": str(round(gross / WINDOW_HOURS, 8)),
        "hour_clustered": _stats(per_share),
        "day_block": _stats([(r["t"] // DAY_NS, r[name]["pnl"]["0|0"] / q) for r in attempts]),
        "market_clustered": _stats([(r["market"], r[name]["pnl"]["0|0"] / q) for r in attempts]),
        "per_day_per_share": {str(d): str(round(sum((r[name]["pnl"]["0|0"] for r in attempts if r["t"] // DAY_NS == d), Decimal(0))
                                               / (q * sum(1 for r in attempts if r["t"] // DAY_NS == d)), 8))
                              for d in sorted({r["t"] // DAY_NS for r in attempts})},
        "complete_case_per_share": _stats(complete),
        "adverse_partial_full_exposure_per_share": _stats(adverse_rows),
        "filled_exit_unavailable": sum(1 for r in filled if r["exit_digest"] is None),
        "max_drawdown_usdc": str(drawdown), "max_concurrent_filled": max_n, "max_concurrent_notional_usdc": str(max_usd),
        "fee_adverse_grid": grid,
        "break_even_fee_per_filled_share": "0" if gross <= 0 or not filled else str(round(gross / (q * len(filled)), 8)),
    })
    return out


def verdict(report: dict, files_verified: bool) -> tuple[str, dict]:
    p = report["primary"]
    gross = Decimal(p.get("gross_total_usdc", "0"))
    lb = (p.get("hour_clustered") or {}).get("one_sided_lb95")
    checks = {
        "side_semantics_verified": report["side_semantics"]["status"] == "VERIFIED",
        "source_complete": files_verified,
        "gross_positive": gross > 0,
        "filled_ge_100": p["filled"] >= MIN_FILLED,
        "filled_hours_ge_24": p["filled_hours"] >= MIN_HOURS,
        "one_sided_lb95_positive": lb is not None and lb > 0,
        "adverse_001_fee_0005_positive": Decimal(p.get("fee_adverse_grid", {}).get("0.01|0.005", {}).get("total_usdc", "0")) > 0,
        "latency_5s_nonnegative": Decimal(report["latency_5s"].get("gross_total_usdc", "-1")) >= 0,
    }
    if all(checks.values()):
        return "DEVELOPMENT_CLEARED", checks
    if not (checks["side_semantics_verified"] and checks["source_complete"]):
        return "INCONCLUSIVE", checks
    if gross > 0 and not (checks["filled_ge_100"] and checks["filled_hours_ge_24"]):
        return "INCONCLUSIVE", checks
    return "NO_ECONOMIC_CLEARANCE", checks


# ── CLI ──────────────────────────────────────────────────────────────────────


def _check_role(sources, role: str, cleared: Path | None) -> None:
    first, last = WINDOWS[role]
    for s in sources:
        day = s.object_name.split("/")[3]
        if not first <= day <= last:
            raise Refused("FILE_OUTSIDE_ROLE_WINDOW")
    if role == "challenge":
        if cleared is None or not cleared.is_file():
            raise Refused("CHALLENGE_LOCKED")
        result = RR._json(cleared)
        if result.get("role") != "development" or result.get("verdict") != "DEVELOPMENT_CLEARED":
            raise Refused("CHALLENGE_LOCKED")


def cmd_run(args) -> dict:
    data_root, protocol_path = Path(args.data_root), Path(args.protocol)
    if not protocol_path.is_file() or _sha(protocol_path) != args.protocol_sha256:
        raise Refused("PROTOCOL_DIGEST_MISMATCH")
    protocol = RR._json(protocol_path)
    if protocol.get("schema_id") != PROTOCOL_SCHEMA or protocol.get("version") != 1:
        raise Refused("PROTOCOL_INVALID")
    plan_path = data_root / "receipts" / "ACQUISITION_PLAN.json"
    if not plan_path.is_file() or _sha(plan_path) != protocol.get("predecessor", {}).get("prior_plan_sha256"):
        raise Refused("PLAN_DIGEST_MISMATCH")
    sources = RR.sources_from_plan(data_root)
    _check_role(sources, args.role, Path(args.cleared_result) if args.cleared_result else None)
    dataset = RR.load_dataset(sources, args.workers)  # verifies every file digest, size and partition
    trades = []
    for s in sorted((s for s in sources if s.object_name.split("/")[2] == "trades"), key=lambda s: s.object_name):
        trades.extend(H.iter_hf_l2_file_trades(s))
    report, attempts = evaluate(dataset, trades)
    name, checks = verdict(report, files_verified=True)
    lines = [json.dumps(r, default=str, sort_keys=True) for r in attempts]
    blob = ("\n".join(lines) + "\n").encode()
    Path(args.attempts).write_bytes(blob)
    report.update({
        "command": "run", "role": args.role, "verdict": name, "clearance_checks": checks,
        "protocol_sha256": args.protocol_sha256, "plan_sha256": _sha(plan_path),
        "tool_sha256": _sha(Path(__file__)), "adapter_sha256": _sha(Path(H.__file__)),
        "research_tool_sha256": _sha(Path(RR.__file__)),
        "external_dataset_id": dataset.external_dataset_id, "revision": dataset.revision,
        "files": len(dataset.source_objects), "markets": len(dataset.market_tokens),
        "book_events": len(dataset.books), "attempts_evidence_sha256": hashlib.sha256(blob).hexdigest(),
        "fees": "UNKNOWN; no fee or rebate assumed; grid is hypothetical sensitivity",
        "nature": "counterfactual proxy on external history; not a fill, not profit, not qualification",
        "advisory_only": True, "no_execution_authority": True,
    })
    return report


def cmd_gate(result_path: Path) -> tuple[int, dict]:
    try:
        result = RR._json(result_path)
    except Refused:
        return 1, {"challenge": "LOCKED", "reason": "RESULT_INVALID"}
    if result.get("role") == "development" and result.get("verdict") == "DEVELOPMENT_CLEARED":
        return 0, {"challenge": "ELIGIBLE_AFTER_FROZEN_PLAN"}
    return 1, {"challenge": "LOCKED", "reason": str(result.get("verdict"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--data-root", required=True)
    r.add_argument("--protocol", required=True)
    r.add_argument("--protocol-sha256", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--attempts", required=True)
    r.add_argument("--workers", type=int, default=1)
    r.add_argument("--role", choices=tuple(WINDOWS), default="development")
    r.add_argument("--cleared-result")
    g = sub.add_parser("gate")
    g.add_argument("--result", required=True)
    args = parser.parse_args(argv)
    if args.command == "gate":
        code, out = cmd_gate(Path(args.result))
        print(json.dumps(out, sort_keys=True))
        return code
    args.workers = max(1, args.workers)
    try:
        result = cmd_run(args)
    except (Refused, H.HfL2Error) as refusal:
        print(json.dumps({"status": "REFUSED", "code": getattr(refusal, "code", str(refusal))}))
        return 1
    Path(args.out).write_text(json.dumps(result, default=str, sort_keys=True, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"command": "run", "verdict": result["verdict"],
                      "out_sha256": _sha(Path(args.out)), "attempts_sha256": result["attempts_evidence_sha256"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
