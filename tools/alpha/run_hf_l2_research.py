"""Offline HF-L2 research consumer (S10-CAP-HF-L2-RESEARCH-01).

  verify   --root ROOT                     cold check of every pinned file in receipts/ACQUISITION_PLAN.json
  run      --root ROOT --out FILE [--workers N] [--registry FILE]
                                           native load + the frozen development diagnostic of
                                           receipts/DEVELOPMENT_PROTOCOL.json + one native binding
  study    --root ROOT --protocol FILE --protocol-sha256 HEX --out FILE [--workers 3|4|5]
                                           S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01: the same diagnostic
                                           under one closed, preregistered parameter point over
                                           development dates only, Bonferroni-adjusted; out is write-once.
                                           Evaluated hour by hour in at most 3 fresh worker processes.
                                           Next to FILE it writes FILE's ``.paired.json``: markout and gross
                                           of the same priced opportunities, bound to FILE's sha256.
                                           Protocol version 3 scores two to four fixed arms at the same
                                           points and also writes ``.joint.json``: aligned hourly sums

ROOT is an owner-private data root: ``receipts/ACQUISITION_PLAN.json``,
``receipts/DEVELOPMENT_PROTOCOL.json`` and ``raw/<revision>/<object name>``. The tool never
makes a request; it reads only the pinned local bytes. Output is aggregate JSON without paths
or rows. It is development evidence only: gross of unknown fees, snapshot books with
continuity unproven, markouts are not fills or settlement, nothing qualifies.

Exit codes: 0 done, 1 refused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import os
from array import array
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import statistics
import sys

import pyarrow as pa
import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from src.data_layer import analytical_research as ar  # noqa: E402
from src.data_layer.analytical_research import experiment_os as EOS  # noqa: E402
from src.data_layer.analytical_research import hf_l2 as H  # noqa: E402
from src.data_layer.analytical_research import research_optimization as RO  # noqa: E402
from src.data_layer.point_in_time_market_research import canonical_json_bytes  # noqa: E402
from src.data_layer.polymarket.market_truth_websocket import MarketBookState  # noqa: E402
from src.research_runtime.nautilus_offline import experiment_bridge as EB  # noqa: E402

PROTOCOL_SCHEMA = "s10-cap-hf-l2-development-protocol"
PLAN_SCHEMA = "s10-cap-hf-l2-research-01-acquisition-plan"
GRID_NS = 30_000_000_000
HORIZON_NS = 30_000_000_000
FRESH_NS = 5_000_000_000
THRESHOLD = Decimal("0.5")
NOTIONALS = (Decimal(100), Decimal(500))
KEEP_NOTIONAL = Decimal(1000)
PAIRED_SCHEMA = "s10-cap-hf-l2-paired-economics-v1"
PAIRED_SCHEMA_V2 = "s10-cap-hf-l2-paired-economics-v2"
PAIRED_NOTIONAL = NOTIONALS[0]  # the size whose cost evidence is used downstream
ADVERSE = (Decimal("0.01"), Decimal("0.03"))
MIN_SIGNALS = 100
MIN_DECISIONS = 1000
DEFAULT_PARAMS = {"threshold": THRESHOLD, "horizon_ns": HORIZON_NS, "grid_ns": GRID_NS, "fresh_ns": FRESH_NS}


# S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 study protocol: a closed grid over development dates only.
STUDY_SCHEMA = "s10-cap-hf-l2-study-protocol"
STUDY_KEYS = {"schema_id", "version", "card_id", "trial_id", "plan_sha256", "dates", "threshold", "horizon_seconds",
              "grid_seconds", "fresh_seconds", "family_size"}
STUDY_DATES = ("2026-11-18", "2026-11-19")
STUDY_THRESHOLDS = ("0.3", "0.5", "0.7", "0.9")
STUDY_HORIZONS = (10, 30, 60, 120)
# Version 2 (S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01): one closed spread filter on the internal forward split only.
STUDY_FORWARD_DATES = ("2026-11-19",)
STUDY_MAX_SPREADS = ("0.01",)
STUDY_V2_FAMILY = 15
EXPLORATORY = "EXPLORATORY_DEVELOPMENT_ONLY"
# Version 3 (S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02): fixed arms over one universe, both development dates.
STUDY_V3_KEYS = {"schema_id", "version", "card_id", "trial_id", "plan_sha256", "dates", "grid_seconds", "fresh_seconds", "family_size", "arms"}
REJECTED_POINT = ("0.5", 30)  # S10-CAP-HF-L2-RESEARCH-01, closed EXECUTION_UNECONOMIC
FAMILY_ALPHA = 0.05
# Bounded study evaluation (Amendment 01).
STUDY_WORKERS = {"3": 3, "4": 4, "5": 5}  # parallelism only: the report and receipts are the same for each
STUDY_BATCH_ROWS = 2048
STUDY_SCAN_ROWS = 8192
STUDY_REORDER_ROWS = 20_000
HOUR_NS = 3_600_000_000_000


class Refused(Exception):
    pass


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("RECEIPT_INVALID") from None


def sources_from_plan(root: Path) -> list[H.HfL2SourceFile]:
    plan = _json(root / "receipts" / "ACQUISITION_PLAN.json")
    if plan.get("schema_id") != PLAN_SCHEMA or not plan["source"]["id"].endswith("@" + H.HF_L2_PINNED_REVISION):
        raise Refused("PLAN_INVALID")
    raw = root / "raw" / H.HF_L2_PINNED_REVISION
    return [H.HfL2SourceFile(raw.joinpath(*f["path"].split("/")), f["path"], f["sha256"], f["bytes"])
            for f in plan["files"]]


def cmd_verify(root: Path) -> dict:
    sources = sources_from_plan(root)
    dataset_id, objects = H.describe_files(sources)
    return {"command": "verify", "files": len(objects), "bytes": sum(o.byte_length for o in objects),
            "external_dataset_id": dataset_id, "revision": H.HF_L2_PINNED_REVISION, "status": "VERIFIED"}


def _truncate(levels: tuple) -> tuple:
    kept, notional = [], Decimal(0)
    for price, size in levels:
        kept.append((price, size))
        notional += price * size
        if notional >= KEEP_NOTIONAL:
            break
    return tuple(kept)


def _load_one(source: H.HfL2SourceFile) -> tuple[list, list]:
    """Worker: one book file -> canonical numbered rows reduced natively (levels truncated)."""
    rows, _counts = H.load_hf_l2_file_books(source)
    numbered, _dups = H.order_and_number(rows)
    del rows
    events = H.reduce_book_rows(numbered)
    slim = [replace(e, bids=_truncate(e.bids), asks=_truncate(e.asks)) for e in events]
    return slim, [((r[1]["capture"], r[1]["source_rowid"]), r[0]) for r in numbered]


def load_dataset(sources: list[H.HfL2SourceFile], workers: int) -> H.HfL2Dataset:
    dataset_id, objects = H.describe_files(sources)
    books = sorted((s for s in sources if s.object_name.split("/")[2] == "books"), key=lambda s: s.object_name)
    trades = [s for s in sources if s.object_name.split("/")[2] == "trades"]
    if workers > 1:
        # One file per worker process: a decoded hour peaks near 4 GB and a long-lived worker keeps its heap.
        with ProcessPoolExecutor(max_workers=workers, max_tasks_per_child=1) as pool:
            parts = list(pool.map(_load_one, books))
    else:
        parts = [_load_one(s) for s in books]
    events, rowids, duplicates = [], {}, 0
    for slim, ids in parts:  # receive-hour partitions never overlap: file order == canonical order
        for rowid, digest in ids:
            if rowids.setdefault(rowid, digest.rsplit(":", 1)[0]) != digest.rsplit(":", 1)[0]:
                raise H.HfL2Error("HF_L2_DUPLICATE_CONFLICT")
            duplicates += not digest.endswith(":0")
        events.extend(slim)
    pairs, excluded = H.market_token_map(events)
    total, per_market, unmapped = H.count_trades(trades, {t: m for m, pair in pairs for t in pair})
    refusals: dict[str, int] = {"MARKET_NOT_BINARY_PAIR": excluded, "TRADE_TOKEN_UNMAPPED": unmapped}
    for e in events:
        if e.refusal:
            refusals[e.refusal] = refusals.get(e.refusal, 0) + 1
    return H.HfL2Dataset(dataset_id, H.HF_L2_PINNED_REVISION, objects, tuple(events), pairs, total,
                         tuple(sorted(per_market.items())), tuple(sorted(refusals.items())), duplicates)


# ── Frozen development diagnostic ───────────────────────────────────────────


def _state(timeline, t, fresh_ns=FRESH_NS):
    times, events = timeline
    i = bisect_right(times, t)
    if i == 0:
        return None, "MISSING"
    e = events[i - 1]
    if not e.valid:
        return None, "INVALID"
    if t - e.availability_time_ns > fresh_ns or t - e.event_time_ns > fresh_ns:
        return None, "STALE"
    return e, None


def _walk(levels, notional=None, shares=None, exact=False):
    """Average price to fill ``notional`` USDC (or ``shares``) against displayed levels; None if short.

    Version 1 compares rounded sums, so at some prices (0.43 for example) a level that covers the order is still
    reported short. Its recorded results keep that rule; ``exact`` (version 2) ends on the level that covers the rest."""
    got_n, got_q = Decimal(0), Decimal(0)
    for price, size in levels:
        if notional is not None:
            rest = (notional - got_n) / price
        else:
            rest = shares - got_q
        take_q = min(size, rest)
        got_q += take_q
        got_n += take_q * price
        if (exact and size >= rest) or (notional is not None and got_n >= notional) or (shares is not None and got_q >= shares):
            return got_n / got_q, got_q
    return None, None


def _mid(e):
    return (e.best_bid + e.best_ask) / 2


def _summary(values):
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    q = lambda p: str(ordered[int(p * (len(ordered) - 1))])  # noqa: E731
    return {"n": len(values), "p10": q(.1), "p50": q(.5), "p90": q(.9)}


def _mean_se(rows):
    """rows: (hour, value). Mean, naive SE and hour-clustered SE (CR1)."""
    n = len(rows)
    if n < 2:
        return None
    values = [float(v) for _h, v in rows]
    mean = sum(values) / n
    naive = statistics.stdev(values) / n ** 0.5
    clusters: dict[int, float] = {}
    for (hour, _v), value in zip(rows, values):
        clusters[hour] = clusters.get(hour, 0.0) + (value - mean)
    g = len(clusters)
    clustered = ((g / (g - 1)) * sum(c * c for c in clusters.values())) ** 0.5 / n if g > 1 else None
    return {"n": n, "mean": round(mean, 8), "naive_se": round(naive, 8),
            "hour_clustered_se": None if clustered is None else round(clustered, 8), "clusters": g,
            "ci95_clustered": None if clustered is None else [round(mean - 1.96 * clustered, 8),
                                                              round(mean + 1.96 * clustered, 8)]}


def _side(e: H.HfL2BookEvent, threshold: Decimal) -> int:
    imbalance = (e.bid_size - e.ask_size) / (e.bid_size + e.ask_size)
    return 1 if imbalance >= threshold else -1 if imbalance <= -threshold else 0


class _Tally:
    """Scores scheduled points and assembles the diagnostic report; points may arrive in any market order."""

    def __init__(self, threshold: Decimal, light: bool = False, max_spread: Decimal | None = None, exact: bool = False) -> None:
        self.threshold, self.light, self.max_spread, self.wide = threshold, light, max_spread, 0
        self.exact, self.feature_missing = exact or max_spread is not None, 0
        self.scheduled = self.mirror = self.censored = 0
        self.reasons: dict[str, int] = {}
        self.pairs, self.signals = [], []  # (market index, t, ...)
        self.costs = {str(n): {"pnl": [], "short": 0} for n in NOTIONALS}
        self.per_instrument: dict[str, list] = {}
        self.opportunities: list[tuple] = []  # every scored opportunity at PAIRED_NOTIONAL, priced or not

    def point(self, index: int, t: int, inst: str, first: tuple, second: tuple, later, gate: str | None = None) -> None:
        """``gate``: the state an arm of a joint study was given before entry; a plain study passes none."""
        self.scheduled += 1
        (a, ra), (b, rb) = first, second
        if a is None or b is None:
            key = "PAIR_" + (ra or rb)
            self.reasons[key] = self.reasons.get(key, 0) + 1
            return
        self.mirror += a.best_ask == 1 - b.best_bid and a.best_bid == 1 - b.best_ask
        d_mid = None if later is None else _mid(later) - _mid(a)
        self.pairs.append((index, t, a.best_ask - a.best_bid, a.ask_size * a.best_ask, a.best_ask + b.best_ask - 1, d_mid))
        side = _side(a, self.threshold)
        if not side:
            return
        if gate == "feature_missing":
            self.feature_missing += 1
            return
        if gate == "filtered" or self.max_spread is not None and a.best_ask - a.best_bid > self.max_spread:
            self.wide += 1  # the quoted spread at the decision instant; nothing later is consulted
            return
        if d_mid is None:
            self.censored += 1
            return
        self.signals.append((index, t, side * d_mid))
        row = (t, replace(a, bids=(), asks=()), None, side) if self.light else (t, a, later, side)
        self.per_instrument.setdefault(inst, []).append(row)
        for n in NOTIONALS:
            entry_levels, exit_levels = (a.asks, later.bids) if side > 0 else (a.bids, later.asks)
            entry, q = _walk(entry_levels, notional=n, exact=self.exact)
            exit_px = _walk(exit_levels, shares=q, exact=self.exact)[0] if entry is not None else None
            if n == PAIRED_NOTIONAL:
                self.opportunities.append((index, t, side, a.source_event_digest, later.source_event_digest, side * d_mid,
                                           entry, q, exit_px))
            if exit_px is None:
                self.costs[str(n)]["short"] += 1
            else:
                self.costs[str(n)]["pnl"].append((index, t, side * (exit_px - entry)))

    def paired(self, dataset: H.HfL2Dataset) -> dict:
        """Markout and displayed-depth gross of the same priced opportunities, as sums per hour, and where every other
        scheduled point went. The digest covers each scored opportunity: market, time, side, both events, fills."""
        digest, hours, no_entry, no_exit = hashlib.sha256(), {}, 0, 0
        for index, t, side, first, later, markout, entry, shares, exit_px in sorted(self.opportunities, key=lambda r: r[:2]):
            digest.update(canonical_json_bytes([dataset.market_tokens[index][0], t, side, first, later,
                                                *(None if v is None else str(v) for v in (markout, entry, shares, exit_px))]))
            if exit_px is None:
                no_entry += entry is None
                no_exit += entry is not None
                continue
            row = hours.setdefault(t // HOUR_NS, [0, Decimal(0), Decimal(0)])
            row[0] += 1
            row[1] += markout
            row[2] += side * (exit_px - entry)
        scored, valid = len(self.signals), len(self.pairs)
        return {"opportunities_sha256": digest.hexdigest(),
                "population": {"scheduled": self.scheduled, "excluded": self.scheduled - valid,
                               "abstained": valid - self.wide - self.feature_missing - self.censored - scored, "filtered": self.wide,
                               "censored": self.censored, "scored": scored, "unpriced_entry": no_entry,
                               "unpriced_exit": no_exit, "priced": scored - no_entry - no_exit},
                "hours": [[h, n, str(round(m, 12)), str(round(g, 12))] for h, (n, m, g) in sorted(hours.items())]}

    def report(self, dataset: H.HfL2Dataset, book_events: int, lags) -> dict:
        def hourly(rows):  # (market, time) order fixes the order of every float sum
            return [(r[1] // HOUR_NS, r[-1]) for r in sorted(rows, key=lambda r: r[:2]) if r[-1] is not None]
        signal = _mean_se(hourly(self.signals))
        nonzero = sum(1 for r in self.signals if r[2] != 0)
        hits = sum(1 for r in self.signals if r[2] > 0)
        economics = {}
        for n, c in self.costs.items():
            base = _mean_se(hourly(c["pnl"]))
            economics[n] = {"gross_per_share": base, "depth_short_or_censored": c["short"],
                            "adverse": {str(a): None if base is None else round(base["mean"] - float(a), 8)
                                        for a in ADVERSE},
                            "break_even_fee_per_share": None if base is None else max(round(base["mean"], 8), 0.0)}
        valid_pairs, scored = len(self.pairs), len(self.signals)
        verdict = "INADEQUATE_DATA" if valid_pairs < MIN_DECISIONS else (
            "NO_SIGNAL" if signal is None or scored < MIN_SIGNALS or signal["ci95_clustered"] is None
            or signal["ci95_clustered"][0] <= 0 <= signal["ci95_clustered"][1] else "SIGNAL_DEVELOPMENT_ONLY")
        lag = {k: v if k == "n" else str(Decimal(v) / 1_000_000) for k, v in _summary(lags).items()}
        return {
            "coverage": {"markets": len(dataset.market_tokens), "tokens": 2 * len(dataset.market_tokens),
                         "book_events": book_events, "book_refusals": dict(dataset.refusals),
                         "duplicate_rows": dataset.duplicate_rows, "trade_rows": dataset.trade_rows,
                         "markets_with_trades": len(dataset.trade_rows_by_market),
                         "receive_minus_event_ms": lag,
                         "negative_receive_lag": 0, "continuity": dataset.continuity},
            "grid": {"scheduled_points": self.scheduled, "valid_pairs": valid_pairs, "excluded_by_reason": self.reasons,
                     "spread": _summary([r[2] for r in self.pairs]),
                     "top_ask_notional_usdc": _summary([r[3] for r in self.pairs]),
                     "best_ask_sum_minus_1": _summary([r[4] for r in self.pairs]), "exact_mirror_pairs": self.mirror,
                     "gross_complement_arbitrage_points": sum(1 for r in self.pairs if r[4] < 0)},
            "baselines": {"market_drift_mean_dmid": _mean_se(hourly(self.pairs)),
                          "neutral_no_change": "predicts dmid=0; signal must beat 0 on signed markout"},
            "test": {"signals_scored": scored, "signals_censored": self.censored,
                     "mean_signed_markout": signal,
                     "hit_rate_nonzero": None if not nonzero else round(hits / nonzero, 6), "nonzero_moves": nonzero},
            **({} if self.max_spread is None else {"spread_filter": {"max_spread": str(self.max_spread), "signals_skipped": self.wide}}),
            "economics": economics, "fees": "UNKNOWN (no verified historical fee facts); figures are gross",
            "verdict": verdict,
        }


def study_arm(arm: dict) -> dict:
    """The numeric form of one checked protocol arm."""
    def number(key: str) -> Decimal | None:
        return None if arm[key] is None else Decimal(arm[key])
    return {"role": arm["role"], "threshold": Decimal(arm["threshold"]), "horizon_ns": arm["horizon_seconds"] * 1_000_000_000,
            "max_spread": number("max_spread"), "min_entry_notional": number("min_entry_notional"), "persistence": arm["persistence"]}


def _gate(arm: dict, now: H.HfL2BookEvent, prior: H.HfL2BookEvent | None) -> tuple[int, str | None]:
    """(side, state decided before entry or None) from the book at the decision and the one 30 s earlier only."""
    side = _side(now, arm["threshold"])
    if not side:
        return 0, "abstained"
    if arm["persistence"] is not None:
        if prior is None:
            return side, "feature_missing"
        if (_side(prior, arm["threshold"]) == side) != (arm["persistence"] == RO.SAME):
            return side, "filtered"
    if arm["max_spread"] is not None and now.best_ask - now.best_bid > arm["max_spread"]:
        return side, "filtered"
    shown = now.best_ask * now.ask_size if side > 0 else now.best_bid * now.bid_size
    return side, "filtered" if arm["min_entry_notional"] is not None and shown < arm["min_entry_notional"] else None


def _fill(entry_book: H.HfL2BookEvent, exit_book: H.HfL2BookEvent, side: int, share: Decimal = Decimal(1)) -> tuple:
    """(entry price, shares, exit price) of 100 USDC against ``share`` of the displayed depth; None where it is short."""
    opening, closing = (entry_book.asks, exit_book.bids) if side > 0 else (entry_book.bids, exit_book.asks)
    entry, q = _walk(((p, s * share) for p, s in opening), notional=PAIRED_NOTIONAL, exact=True)
    return entry, q, None if entry is None else _walk(((p, s * share) for p, s in closing), shares=q, exact=True)[0]


def _opportunity(market: tuple, t: int, horizon_ns: int, side: int, fill: tuple) -> dict:
    """One priced point as a purchase. Selling the token at its bid is buying the other one of the pair at one minus it."""
    entry, shares, leave = fill
    if side < 0:
        entry, leave = 1 - entry, 1 - leave
    return {"market_id": market[0], "asset_id": market[1][side < 0], "entry_ns": t, "exit_ns": t + horizon_ns,
            "entry_price": str(entry), "exit_price": str(leave), "quantity": str(shares)}


def _following(timeline: tuple, t: int, fresh_ns: int = FRESH_NS) -> H.HfL2BookEvent | None:
    """The first valid book event strictly after ``t`` and at most the freshness limit later."""
    times, events = timeline
    for i in range(bisect_right(times, t), len(times)):
        if times[i] > t + fresh_ns:
            return None
        if events[i].valid:
            return events[i]
    return None


class _Joint:
    """All arms of one joint study at the same scheduled points. Keeps running digests and hourly sums, no rows."""

    def __init__(self, arms: list[dict], markets: tuple, collect: list | None = None) -> None:
        self.arms, self.markets, self.scheduled, self.excluded = arms, markets, 0, 0
        self.collect = collect  # the first arm's priced points, only for the simulated risk comparison
        self.universe: dict = {}
        self.points: list[dict] = [{} for _ in arms]
        self.states = [dict.fromkeys(RO.STATES, 0) for _ in arms]
        self.hours: list[dict] = [{} for _ in arms]
        zero = Decimal(0)
        self.pairs = {i: {"hours": {}, "half_depth": [0, 0, zero, zero, zero, zero], "delayed_entry": [0, 0, zero, zero, zero, zero]}
                      for i, a in enumerate(arms) if a["role"] in ("CHALLENGER", "NEIGHBOR")}

    def _note(self, store: dict, index: int, row: list) -> None:
        """Points of one market arrive in time order, so one running digest per market does not depend on the hours read."""
        digest = store.get(index)
        if digest is None:
            digest = store[index] = hashlib.sha256(self.markets[index][0].encode())
        digest.update(canonical_json_bytes(row))

    def point(self, index: int, t: int, first: tuple, second: tuple, prior, laters: dict, following) -> str | None:
        """Scores every arm; returns the challenger's state before entry (the gate of its own report)."""
        (a, ra), (b, rb) = first, second
        self.scheduled += 1
        if a is None or b is None:
            self.excluded += 1
            self._note(self.universe, index, [t, "PAIR_" + (ra or rb)])
            for states in self.states:
                states["excluded"] += 1
            return None
        self._note(self.universe, index, [t, a.source_event_digest, b.source_event_digest])
        fills: dict = {}
        values, gates = [], []
        for arm, states, points, hours in zip(self.arms, self.states, self.points, self.hours):
            side, state = _gate(arm, a, prior)
            gates.append(state)
            later = laters[arm["horizon_ns"]]
            fill = (None, None, None)
            if state is None and later is None:
                state = "censored"
            if state is None:
                key = side, arm["horizon_ns"]
                if key not in fills:
                    late = following is not None and following.availability_time_ns < t + arm["horizon_ns"]
                    fills[key] = (_fill(a, later, side), _fill(a, later, side, Decimal("0.5")),
                                  _fill(following, later, side) if late else (None, None, None))
                fill = fills[key][0]
                state = "unpriced_entry" if fill[0] is None else "unpriced_exit" if fill[2] is None else "priced"
            states[state] += 1
            self._note(points, index, [t, state, side, None if arm["persistence"] is None or prior is None else prior.source_event_digest,
                                       a.source_event_digest, None if later is None else later.source_event_digest,
                                       *(None if v is None else str(v) for v in fill)])
            if state == "priced" and self.collect is not None and arm is self.arms[0]:
                self.collect.append(_opportunity(self.markets[index], t, arm["horizon_ns"], side, fill))
            if state == "priced":
                row = hours.setdefault(t // HOUR_NS, [0, Decimal(0), Decimal(0)])
                row[0] += 1
                row[1] += side * (_mid(later) - _mid(a))
                row[2] += side * (fill[2] - fill[0])
            if state in ("abstained", "filtered"):
                values.append(((False, Decimal(0), Decimal(0)),) * 3)  # decided before entry: no position, a confirmed zero
            elif state in ("censored", "feature_missing"):
                values.append((None, None, None))
            else:
                values.append(tuple(None if x is None else (True, q * side * (x - e), q) for e, q, x in fills[side, arm["horizon_ns"]]))
        for i, pair in self.pairs.items():
            rows = pair["hours"].setdefault(t // HOUR_NS, [0, 0, *[Decimal(0)] * 4]), pair["half_depth"], pair["delayed_entry"]
            for row, mine, base in zip(rows, values[i], values[1]):
                if mine is None or base is None:
                    continue  # unknown for one of the two: never a zero
                row[0] += 1
                row[1] += mine[0] or base[0]
                for k, value in ((2, mine[1]), (3, base[1]), (4, mine[2]), (5, base[2])):
                    row[k] += value
        return gates[0]

    def receipt(self) -> dict:
        def text(row) -> list:
            return [str(round(v, 12)) if isinstance(v, Decimal) else v for v in row]

        def digest(store: dict) -> str:
            return hashlib.sha256(b"".join(store[i].digest() for i in sorted(store))).hexdigest()
        return {"scheduled": self.scheduled, "excluded": self.excluded, "universe_sha256": digest(self.universe),
                "arms": [{"states": states, "points_sha256": digest(points), "hours": [[h, *text(row)] for h, row in sorted(hours.items())]}
                         for states, points, hours in zip(self.states, self.points, self.hours)],
                "pairs": [{"arm": i, "hours": [[h, *text(row)] for h, row in sorted(pair["hours"].items()) if row[0]],
                           "half_depth": text(pair["half_depth"]), "delayed_entry": text(pair["delayed_entry"])}
                          for i, pair in self.pairs.items()]}


def diagnostic(dataset: H.HfL2Dataset, params: dict | None = None, paired: dict | None = None) -> tuple[dict, dict]:
    """The frozen development diagnostic. ``params`` (S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 study) replaces the
    threshold, horizon, grid and freshness; the default is exactly the frozen constants."""
    p = DEFAULT_PARAMS if params is None else params
    threshold, horizon_ns, grid_ns, fresh_ns = p["threshold"], p["horizon_ns"], p["grid_ns"], p["fresh_ns"]
    by_token: dict[str, list] = {}
    for e in dataset.books:
        by_token.setdefault(e.asset_id, []).append(e)
    timelines = {t: ([e.availability_time_ns for e in es], es) for t, es in by_token.items()}
    tally = _Tally(threshold, max_spread=p.get("max_spread"))
    for index, (_market, (inst, other)) in enumerate(dataset.market_tokens):
        all_times = timelines[inst][0] + timelines[other][0]
        first, last = min(all_times), max(all_times)
        for t in range(-(-first // grid_ns) * grid_ns, last + 1, grid_ns):
            tally.point(index, t, inst, _state(timelines[inst], t, fresh_ns), _state(timelines[other], t, fresh_ns),
                        _state(timelines[inst], t + horizon_ns, fresh_ns)[0])
    if paired is not None:
        paired.update(tally.paired(dataset))
    lags = [e.availability_time_ns - e.event_time_ns for e in dataset.books]
    return tally.report(dataset, len(dataset.books), lags), tally.per_instrument


# ── Bounded study evaluation: the same facts as load_dataset + diagnostic, hour by hour ──


def _stream_rows(source: H.HfL2SourceFile):
    try:
        reader = pq.ParquetFile(Path(source.path))
        if not reader.schema_arrow.remove_metadata().equals(H.HF_L2_BOOK_SCHEMA):
            raise H.HfL2Error("HF_L2_SCHEMA_INVALID")
        with reader:
            for batch in reader.iter_batches(batch_size=STUDY_BATCH_ROWS):
                yield from batch.to_pylist()
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 - closed refusal, never echoed
        raise H.HfL2Error("HF_L2_SCHEMA_INVALID") from None


def _load_hour(source: H.HfL2SourceFile, grid_ns: int, horizons: tuple, follow_ns: int = 0) -> tuple:
    """Worker: one book hour. Every row is checked, reduced and counted natively; only the last event at or before
    each scheduled instant and the last event of the hour are returned, per token. ``follow_ns`` also keeps the first
    valid event after each decision instant, at most that much later."""
    pa.set_memory_pool(pa.system_memory_pool())  # returns freed batches to the system
    _table, _partition, start_ms = H._check_file(source)
    keys, identities = [], []
    for position, row in enumerate(_stream_rows(source)):
        H._row_identity(row, "books")
        ev_ns, recv_ns = H._row_times(row, start_ms)
        digest = hashlib.sha256(canonical_json_bytes(H._canonical_row(row, ev_ns, recv_ns))).digest()
        keys.append((recv_ns, ev_ns, digest, row["source_rowid"], position))
        identities.append(hashlib.sha256(f"{row['capture']}|{row['source_rowid']}".encode()).digest() + digest)
    keys.sort()  # the canonical order of H.order_and_number; equal rows keep file order
    lags = array("q", (k[0] - k[1] for k in keys))
    offsets = {0, *(h % grid_ns for h in horizons)}

    def scheduled(start: int, end: int) -> bool:
        return any(-(-(start - o) // grid_ns) * grid_ns + o < end for o in offsets)
    seen: dict[bytes, int] = {}
    states: dict[str, MarketBookState] = {}
    latest: dict[str, H.HfL2BookEvent] = {}
    kept: dict[str, list] = {}
    refusals: dict[str, int] = {}
    waiting: dict[int, dict] = {}
    followed: dict[str, int] = {}
    chosen: set[str] = set()  # tokens whose latest event is the first valid one after an instant
    seq = duplicates = 0
    for position, row in enumerate(_stream_rows(source)):
        waiting[position] = row
        while seq < len(keys) and keys[seq][4] in waiting:
            recv_ns, ev_ns, digest, _rowid, at = keys[seq]
            current = waiting.pop(at)
            token, ordinal = current["asset_id"], seen.get(digest, 0)
            seen[digest] = ordinal + 1
            duplicates += ordinal > 0
            state = states.setdefault(token, MarketBookState([token]))
            valid, refusal, bids, asks = H._reduce_book(state, current, seq, recv_ns)
            if refusal:
                refusals[refusal] = refusals.get(refusal, 0) + 1
            previous = latest.get(token)
            if previous is not None and (token in chosen or scheduled(previous.availability_time_ns, recv_ns)):
                kept.setdefault(token, []).append(previous)
            latest[token] = H.HfL2BookEvent(
                f"{digest.hex()}:{ordinal}", current["market"], token, ev_ns, recv_ns, valid, refusal,
                bids[0][0] if valid else None, asks[0][0] if valid else None,
                bids[0][1] if valid else None, asks[0][1] if valid else None,
                _truncate(bids) if valid else (), _truncate(asks) if valid else ())
            chosen.discard(token)
            instant = (recv_ns - 1) // grid_ns * grid_ns
            if valid and recv_ns - instant <= follow_ns and followed.get(token) != instant:
                followed[token] = instant
                chosen.add(token)
            seq += 1
        if len(waiting) > STUDY_REORDER_ROWS:
            raise H.HfL2Error("STUDY_REORDER_BOUND")
    for token, event in latest.items():
        kept.setdefault(token, []).append(event)
    return kept, lags, b"".join(identities), duplicates, refusals


def _token_spans(books: list[H.HfL2SourceFile]) -> tuple[tuple, int, dict, dict]:
    """The native binary token map plus each token's first and last receive time, from three columns."""
    market_of, first, last = {}, {}, {}
    for source in books:
        with pq.ParquetFile(Path(source.path)) as reader:
            for batch in reader.iter_batches(batch_size=STUDY_SCAN_ROWS, columns=["market", "asset_id", "recv_ts"]):
                for market, token, recv in zip(*(column.to_pylist() for column in batch.columns)):
                    if market_of.setdefault(token, market) != market:
                        raise H.HfL2Error("HF_L2_MAPPING_INVALID")
                    recv_ns = H.recv_seconds_to_ns(recv)
                    first[token] = min(first.get(token, recv_ns), recv_ns)
                    last[token] = max(last.get(token, recv_ns), recv_ns)
    tokens: dict[str, list] = {}
    for token, market in market_of.items():
        tokens.setdefault(market, []).append(token)
    pairs = tuple((m, tuple(sorted(tokens[m], key=int))) for m in sorted(tokens) if len(tokens[m]) == 2)
    return pairs, len(tokens) - len(pairs), first, last


def _hour_results(books: list[H.HfL2SourceFile], workers: int, grid_ns: int, horizons: tuple, follow_ns: int):
    """(end of the consumed hour, its worker result) in file order, at most ``workers`` hours in flight."""
    todo, running = iter(books), []
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"),
                             max_tasks_per_child=1) as pool:
        def submit() -> None:
            source = next(todo, None)
            if source is not None:
                running.append((source, pool.submit(_load_hour, source, grid_ns, horizons, follow_ns)))
        for _ in range(workers):
            submit()
        while running:
            source, future = running.pop(0)
            result = future.result()
            submit()
            day, hour = source.object_name.split("/")[3], source.object_name.split("/")[4][:2]
            start_ms = H._mt.rfc3339_to_epoch_ms(f"{day}T{hour}:00:00.000000Z")
            del future
            yield start_ms * 1_000_000 + HOUR_NS, result


def bounded_study(sources: list[H.HfL2SourceFile], params: dict, workers: int,
                  paired: dict | None = None, joint: dict | None = None) -> tuple[dict, dict, H.HfL2Dataset]:
    """(report, scored rows per instrument, dataset header) equal to the native load and diagnostic. The header's
    ``books`` hold only the scored decision events that the native binding looks up. ``paired`` receives the
    matched evidence of the same traversal. With ``params["arms"]`` every arm is scored at the same points in this
    one pass, ``joint`` receives their aligned evidence, and the report is the challenger's."""
    threshold, horizon_ns, grid_ns, fresh_ns = (params[k] for k in ("threshold", "horizon_ns", "grid_ns", "fresh_ns"))
    dataset_id, objects = H.describe_files(sources)
    books = sorted((s for s in sources if s.object_name.split("/")[2] == "books"), key=lambda s: s.object_name)
    trades = [s for s in sources if s.object_name.split("/")[2] == "trades"]
    pairs, excluded, first, last = _token_spans(books)
    total, per_market, unmapped = H.count_trades(trades, {t: m for m, pair in pairs for t in pair})
    open_points = {i: -(-min(first[x], first[y]) // grid_ns) * grid_ns for i, (_m, (x, y)) in enumerate(pairs)}
    timelines: dict[str, tuple[list, list]] = {t: ([], []) for _m, pair in pairs for t in pair}
    tally = _Tally(threshold, light=True, max_spread=params.get("max_spread"), exact="arms" in params)  # the binding needs no depth levels
    arms = params.get("arms", ())
    scorer = _Joint(arms, pairs, params.get("collect")) if arms else None
    horizons = tuple(sorted({horizon_ns, *(a["horizon_ns"] for a in arms)}))
    back_ns = grid_ns if arms else 0  # the persistence feature looks one instant back

    def score(i: int, t: int, inst: str, other: str) -> None:
        line, gate = timelines[inst], None
        first, second = _state(line, t, fresh_ns), _state(timelines[other], t, fresh_ns)
        laters = {h: _state(line, t + h, fresh_ns)[0] for h in horizons}
        if scorer is not None:
            gate = scorer.point(i, t, first, second, _state(line, t - grid_ns, fresh_ns)[0], laters, _following(line, t, fresh_ns))
        tally.point(i, t, inst, first, second, laters[horizon_ns], gate)

    def advance(known_until: int | None) -> None:
        """Score every open instant whose lookahead lies inside the consumed hours; keep the causal state."""
        for i in list(open_points):
            (inst, other), t = pairs[i][1], open_points[i]
            end = max(last[inst], last[other])
            while t <= end and (known_until is None or t + horizons[-1] < known_until):
                score(i, t, inst, other)
                t += grid_ns
            if t > end:
                del open_points[i], timelines[inst], timelines[other]
                continue
            open_points[i] = t
            for token in (inst, other):
                times, events = timelines[token]
                carry = bisect_right(times, t - back_ns) - 1  # the last event at or before the next instant looked at stays
                if carry > 0:
                    del times[:carry], events[:carry]
    lags, identities, duplicates, refusals = array("q"), [], 0, {}
    for hour_end, (kept, hour_lags, hour_ids, hour_duplicates, hour_refusals) in _hour_results(books, workers, grid_ns, horizons, fresh_ns if arms else 0):
        lags.extend(hour_lags)
        identities.append(hour_ids)
        duplicates += hour_duplicates
        for code, count in hour_refusals.items():
            refusals[code] = refusals.get(code, 0) + count
        for token, events in kept.items():
            if token in timelines:
                timelines[token][0].extend(e.availability_time_ns for e in events)
                timelines[token][1].extend(events)
        del kept
        advance(hour_end)
    advance(None)
    records = sorted(block[o:o + 64] for block in identities for o in range(0, len(block), 64))
    if any(x[:32] == y[:32] and x[32:] != y[32:] for x, y in zip(records, records[1:])):
        raise H.HfL2Error("HF_L2_DUPLICATE_CONFLICT")
    del records
    refusals = {"MARKET_NOT_BINARY_PAIR": excluded, "TRADE_TOKEN_UNMAPPED": unmapped, **refusals}
    scored = {a.source_event_digest: a for rows in tally.per_instrument.values() for _t, a, _later, _side in rows}

    def canonical(e: H.HfL2BookEvent) -> tuple:
        digest, ordinal = e.source_event_digest.split(":")
        return e.availability_time_ns, e.event_time_ns, digest, int(ordinal)
    header = H.HfL2Dataset(dataset_id, H.HF_L2_PINNED_REVISION, objects, tuple(sorted(scored.values(), key=canonical)),
                           pairs, total, tuple(sorted(per_market.items())), tuple(sorted(refusals.items())), duplicates)
    if paired is not None:
        paired.update(tally.paired(header))
        if scorer is not None:
            paired["population"]["feature_missing"] = tally.feature_missing
            joint.update(scorer.receipt())
    return tally.report(header, len(lags), lags), tally.per_instrument, header


def native_binding(dataset: H.HfL2Dataset, per_instrument: dict, registry: Path | None,
                   params: dict | None = None) -> dict:
    p = DEFAULT_PARAMS if params is None else params
    horizon_s, fresh_s = p["horizon_ns"] // 1_000_000_000, p["fresh_ns"] // 1_000_000_000
    if not per_instrument:
        return {"status": "NOT_BOUND", "reason": "NO_SCORED_SIGNAL"}
    instrument = sorted(per_instrument, key=lambda k: (-len(per_instrument[k]), int(k)))[0]
    rows = per_instrument[instrument]
    digests, seen = [], set()
    for _t, a, _later, _side in rows:
        if a.source_event_digest not in seen:
            seen.add(a.source_event_digest)
            digests.append(a.source_event_digest)
    truncated = max(0, len(digests) - H.HF_L2_MAX_LINEAGE_MEMBERS)
    digests = digests[:H.HF_L2_MAX_LINEAGE_MEMBERS]
    lineage = H.build_hf_l2_research_lineage(dataset, instrument, digests)
    if not lineage.is_valid:
        return {"status": "REFUSED", "stage": "lineage", "codes": list(lineage.error_codes)}
    binding = EB.build_hf_l2_dataset_binding(lineage, "s10-cap-hf-l2-research-01")
    if not binding.is_valid:
        return {"status": "REFUSED", "stage": "binding", "codes": list(binding.error_codes)}
    member_of = {m.source_event_digest: m for m in lineage.members}
    market = next(m for m, pair in dataset.market_tokens if instrument in pair)
    samples = []
    for t, a, _later, _side in rows:
        member = member_of.get(a.source_event_digest)
        if member is None or len(samples) >= EOS.MAX_SAMPLES:
            continue
        decision = H.ns_to_utc_micros_ceiling(t)
        samples.append({"source_record_version_ids": [member.member_id], "market_id": market,
                        "related_group_id": None, "leakage_group_id": f"hour:{t // 3_600_000_000_000}",
                        "decision_time": decision,
                        "feature_availability_time": H.ns_to_utc_micros_ceiling(member.availability_time_ns),
                        "target_time": H.ns_to_utc_micros_ceiling(t + p["horizon_ns"]),
                        "label_availability_time": H.ns_to_utc_micros_ceiling(t + p["horizon_ns"])})
    arm = p["arms"][0] if "arms" in p else None
    persistent = arm is not None and arm["persistence"] is not None
    limits = {} if arm is None else {k: None if arm[k] is None else str(arm[k]) for k in ("max_spread", "min_entry_notional", "persistence")}
    feature = ar.build_feature_definition({
        "feature_name": "top_of_book_imbalance", "feature_version": "1.0.0",
        "description": "(bid1 size - ask1 size)/(bid1 size + ask1 size) of one fresh snapshot." + (
            " The side is also compared with the snapshot 30 s earlier, which only the arm digest covers, not this lineage." if persistent else ""),
        "source_dependencies": ["market_observation.best_ask", "market_observation.best_bid",
                                "market_observation.liquidity"],
        "parameters": {"threshold": str(p["threshold"]), "fresh_seconds": fresh_s,
                       **({"max_spread": str(p["max_spread"])} if "max_spread" in p else {}), **limits},
        "lookback_rule": "TRAILING_30_SECONDS" if persistent else "POINT_IN_TIME",
        "availability_rule": "SOURCE_AVAILABILITY_TIME", "missing_data_policy": "REJECT_SAMPLE",
        "transformation_version": "s10-cap-hf-l2:1",
        "no_future_information_rule": "FEATURE_AVAILABLE_AT_OR_BEFORE_DECISION_TIME"})
    label = ar.build_label_definition({
        "label_name": f"midpoint_markout_{horizon_s}s", "label_version": "1.0.0",
        "prediction_target": f"signed midpoint change {horizon_s} s after decision (not settlement, not a fill)",
        "horizon_rule": f"FIXED_{horizon_s}_SECONDS", "target_time_rule": f"DECISION_TIME_PLUS_{horizon_s}_SECONDS",
        "outcome_source_rule": f"HF_L2_SNAPSHOT_MIDPOINT_FRESH_{fresh_s}_SECONDS",
        "availability_time_rule": "TARGET_TIME", "censoring_rule": "MISSING_OR_STALE_IS_CENSORED",
        "parameters": {"horizon_seconds": horizon_s}, "code_version": "s10-cap-hf-l2:1"})
    if not feature.is_valid or not label.is_valid:
        return {"status": "REFUSED", "stage": "definitions"}
    manifest = EB.build_hf_l2_research_dataset_manifest(
        lineage, binding.record, [feature.record], label.record, samples, "EXCLUSIVE")
    if not manifest.is_valid:
        return {"status": "REFUSED", "stage": "manifest", "codes": list(manifest.error_codes)}
    out = {"status": "BOUND", "instrument_rule": "most scored signals, ties by lower token id",
           "lineage_id": lineage.lineage_id, "members": lineage.member_count, "members_truncated": truncated,
           "dataset_binding_id": binding.record.dataset_binding_id, "source_kind": binding.record.source_kind,
           "research_dataset_manifest_id": manifest.record.research_dataset_manifest_id,
           "samples": len(samples), "canonical_pit": False}
    if registry is not None:
        if not ar.initialize_experiment_registry(registry).is_valid:
            return dict(out, registry="REFUSED")
        appended = ar.append_experiment_records(registry, (binding.record, feature.record, label.record,
                                                           manifest.record))
        loaded = ar.load_and_verify_experiment_registry(registry)
        out["registry"] = "ROUNDTRIP_VERIFIED" if appended.is_valid and loaded.is_valid and any(
            e.record_id == binding.record.dataset_binding_id for e in loaded.snapshot.entries) else "REFUSED"
    return out


def cmd_run(root: Path, workers: int, registry: Path | None) -> dict:
    protocol = _json(root / "receipts" / "DEVELOPMENT_PROTOCOL.json")
    if protocol.get("schema_id") != PROTOCOL_SCHEMA or protocol.get("version") != 1:
        raise Refused("PROTOCOL_INVALID")
    protocol_sha = hashlib.sha256((root / "receipts" / "DEVELOPMENT_PROTOCOL.json").read_bytes()).hexdigest()
    dataset = load_dataset(sources_from_plan(root), workers)
    report, per_instrument = diagnostic(dataset)
    report["native_binding"] = native_binding(dataset, per_instrument, registry)
    report.update({"command": "run", "protocol_sha256": protocol_sha, "external_dataset_id": dataset.external_dataset_id,
                   "revision": dataset.revision, "files": len(dataset.source_objects),
                   "role": "DEVELOPMENT_ONLY", "advisory_only": True, "no_execution_authority": True})
    return report


def _hex64(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _joint_protocol(protocol: dict) -> dict:
    """Version 3: every arm, role, identity and reuse reason is fixed and checked before any data is read."""
    if set(protocol) != STUDY_V3_KEYS or protocol["schema_id"] != STUDY_SCHEMA \
            or not all(_hex64(protocol[k]) for k in ("card_id", "trial_id", "plan_sha256")):
        raise Refused("PROTOCOL_INVALID")
    if protocol["dates"] != list(STUDY_DATES):
        raise Refused("CHALLENGE_LOCKED")
    if [type(protocol[k]) for k in ("grid_seconds", "fresh_seconds", "family_size")] != [int] * 3 \
            or [protocol[k] for k in ("grid_seconds", "fresh_seconds", "family_size")] != [30, 5, STUDY_V2_FAMILY]:
        raise Refused("PARAMETER_OUTSIDE_GRID")
    try:
        RO.check_claims(protocol["arms"])
    except RO.CycleStop as stop:
        raise Refused(str(stop)) from None
    if protocol["version"] != RO.protocol_version(protocol["arms"]):
        raise Refused("PROTOCOL_INVALID")
    return protocol


def study_protocol(raw: bytes, expected_sha256: str) -> dict:
    """The closed study protocol; every refusal is a stable code without input values."""
    if not _hex64(expected_sha256) or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise Refused("PROTOCOL_DIGEST_MISMATCH")
    try:
        protocol = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise Refused("PROTOCOL_INVALID") from None
    if type(protocol) is dict and type(protocol.get("version")) is int and protocol["version"] in (RO.PROTOCOL_VERSION, RO.PROTOCOL_VERSION_PROBES):
        return _joint_protocol(protocol)
    second = type(protocol) is dict and "max_spread" in protocol
    if type(protocol) is not dict or set(protocol) != STUDY_KEYS | ({"max_spread"} if second else set()) \
            or protocol["schema_id"] != STUDY_SCHEMA or type(protocol["version"]) is not int \
            or protocol["version"] != (2 if second else 1):
        raise Refused("PROTOCOL_INVALID")
    if not all(_hex64(protocol[k]) for k in ("card_id", "trial_id", "plan_sha256")):
        raise Refused("PROTOCOL_INVALID")
    dates = protocol["dates"]
    if type(dates) is not list or not dates or len(set(dates)) != len(dates) \
            or not all(isinstance(d, str) for d in dates):
        raise Refused("PROTOCOL_INVALID")
    if not set(dates) <= set(STUDY_DATES):
        raise Refused("CHALLENGE_LOCKED")  # any other date is challenge, seed hour or unseen: never read here
    if second and (protocol["max_spread"] not in STUDY_MAX_SPREADS or tuple(dates) != STUDY_FORWARD_DATES
                   or protocol["family_size"] != STUDY_V2_FAMILY):
        raise Refused("PARAMETER_OUTSIDE_GRID")
    if protocol["threshold"] not in STUDY_THRESHOLDS or type(protocol["horizon_seconds"]) is not int \
            or protocol["horizon_seconds"] not in STUDY_HORIZONS or type(protocol["grid_seconds"]) is not int \
            or protocol["grid_seconds"] != 30 or type(protocol["fresh_seconds"]) is not int \
            or protocol["fresh_seconds"] != 5 or type(protocol["family_size"]) is not int \
            or not 1 <= protocol["family_size"] <= 16:
        raise Refused("PARAMETER_OUTSIDE_GRID")
    if (protocol["threshold"], protocol["horizon_seconds"]) == REJECTED_POINT:
        raise Refused("EXACT_REJECTED_HYPOTHESIS")
    return protocol


def paired_path(out: Path) -> Path:
    return out.with_name(out.stem + ".paired.json")


def joint_path(out: Path) -> Path:
    return out.with_name(out.stem + ".joint.json")


def cmd_study(root: Path, protocol_path: Path, protocol_sha256: str, out: Path, workers: int, collect: list | None = None) -> tuple[dict, dict, dict | None]:
    """(report, matched evidence, joint receipt or None), all of the same traversal; the receipts never change the report."""
    protocol = study_protocol(protocol_path.read_bytes(), protocol_sha256)
    try:
        plan_bytes = (root / "receipts" / "ACQUISITION_PLAN.json").read_bytes()
    except OSError:
        raise Refused("RECEIPT_INVALID") from None
    if hashlib.sha256(plan_bytes).hexdigest() != protocol["plan_sha256"]:
        raise Refused("PLAN_DIGEST_MISMATCH")
    if any(path.exists() for path in (out, paired_path(out), joint_path(out))):
        raise Refused("OUTPUT_EXISTS")
    sources = [s for s in sources_from_plan(root) if s.object_name.split("/")[3] in protocol["dates"]]
    if {s.object_name.split("/")[3] for s in sources if s.object_name.split("/")[2] == "books"} != set(protocol["dates"]):
        raise Refused("DATES_UNAVAILABLE")
    arms = protocol.get("arms")
    lead = protocol if arms is None else arms[0]  # the report describes the challenger
    params = {"threshold": Decimal(lead["threshold"]), "horizon_ns": lead["horizon_seconds"] * 1_000_000_000,
              "grid_ns": protocol["grid_seconds"] * 1_000_000_000, "fresh_ns": protocol["fresh_seconds"] * 1_000_000_000}
    second = {}
    if "max_spread" in protocol:
        params["max_spread"] = Decimal(protocol["max_spread"])
        second = {"max_spread": protocol["max_spread"], "evidence_label": EXPLORATORY}
    if arms is not None:
        params.update(arms=[study_arm(a) for a in arms], collect=collect)
        second = {"protocol_version": protocol["version"], "arms": arms, "fill_rule": RO.FILL_RULE, "evidence_label": EXPLORATORY}
    paired: dict = {}
    joint: dict = {}
    try:
        report, per_instrument, dataset = bounded_study(sources, params, workers, paired, *([joint] if arms is not None else []))
    except (BrokenProcessPool, MemoryError):  # a killed worker: no output, no retry
        raise Refused("STUDY_RESOURCE_EXHAUSTED") from None
    alpha = FAMILY_ALPHA / protocol["family_size"]
    z = statistics.NormalDist().inv_cdf(1 - alpha / 2)
    signal = report["test"]["mean_signed_markout"]
    adjusted = None
    if signal is not None and signal["hour_clustered_se"] is not None:
        adjusted = [round(signal["mean"] - z * signal["hour_clustered_se"], 8),
                    round(signal["mean"] + z * signal["hour_clustered_se"], 8)]
    valid_pairs = report["grid"]["valid_pairs"]
    if valid_pairs < MIN_DECISIONS:
        verdict = "INADEQUATE_DATA"
    elif adjusted is None or report["test"]["signals_scored"] < MIN_SIGNALS or adjusted[0] <= 0 <= adjusted[1]:
        verdict = "NO_SIGNAL"
    else:
        verdict = "SIGNAL_DEVELOPMENT_ONLY"
    report.update({"verdict": verdict, "frozen_verdict_at_95": report["verdict"],
                   "native_binding": native_binding(dataset, per_instrument, None, params),
                   "study": {"card_id": protocol["card_id"], "trial_id": protocol["trial_id"],
                             "threshold": lead["threshold"], "horizon_seconds": lead["horizon_seconds"],
                             "grid_seconds": protocol["grid_seconds"], "fresh_seconds": protocol["fresh_seconds"],
                             "dates": sorted(protocol["dates"]), "family_size": protocol["family_size"],
                             "bonferroni_alpha": round(alpha, 10), "z": round(z, 8),
                             "ci_clustered_adjusted": adjusted, "min_signals": MIN_SIGNALS,
                             "min_decisions": MIN_DECISIONS, **second},
                   "command": "study", "protocol_sha256": protocol_sha256, "plan_sha256": protocol["plan_sha256"],
                   "external_dataset_id": dataset.external_dataset_id, "revision": dataset.revision,
                   "files": len(dataset.source_objects), "role": "DEVELOPMENT_ONLY", "advisory_only": True,
                   "no_execution_authority": True})
    exact = "max_spread" in params
    bound = {**{k: report["study"][k] for k in ("card_id", "trial_id")}, **{k: report[k] for k in ("protocol_sha256", "plan_sha256", "external_dataset_id", "fees")},
             "notional_usdc": str(PAIRED_NOTIONAL)}
    matched = {**bound, **{k: report["study"][k] for k in ("threshold", "horizon_seconds")}, **paired}
    if arms is None:
        return report, {"schema_id": PAIRED_SCHEMA, "fill_rule": "EXACT_V2" if exact else "ROUNDED_V1",
                        "spread_rule": f"maximum quoted spread {params['max_spread']}, not the venue tick size" if exact else "none", **matched}, None
    report["arm_filter"] = {k: paired["population"][k] for k in ("filtered", "feature_missing")}
    report["universe_sha256"] = joint["universe_sha256"]
    dates = sorted(protocol["dates"])
    for arm, evidence in zip(arms, joint["arms"]):
        evidence.update({k: arm[k] for k in RO.ARM_KEYS}, evaluation_id=RO.evaluation_id(
            trial_id=protocol["trial_id"], role=arm["role"], intent_id=arm["intent_id"], protocol_version=protocol["version"],
            protocol_sha256=protocol_sha256, plan_sha256=protocol["plan_sha256"], dates=dates, fill_rule=RO.FILL_RULE))
    return report, {"schema_id": PAIRED_SCHEMA_V2, "fill_rule": RO.FILL_RULE, "spread_rule": f"maximum quoted spread {lead['max_spread'] or 'none'}",
                    "intent_id": lead["intent_id"], **matched}, {"schema_id": RO.joint_schema(arms), "fill_rule": RO.FILL_RULE, "dates": dates, **bound, **joint}


def cmd_simulate_risk(root: Path, protocol_path: Path, protocol_sha256: str, out: Path, workers: int) -> dict:
    """What the challenger's priced points of one frozen joint protocol would have done to a simulated account under every
    simulated risk profile. Used development data, before unknown fees; it feeds nothing and authorizes nothing."""
    from src.paper_trading import simulated_risk as SIM  # only here: a research study never loads the paper engine
    if "arms" not in study_protocol(protocol_path.read_bytes(), protocol_sha256):
        raise Refused("JOINT_PROTOCOL_REQUIRED")
    rows: list[dict] = []
    report = cmd_study(root, protocol_path, protocol_sha256, out, workers, rows)[0]
    rows.sort(key=lambda r: (r["entry_ns"], r["asset_id"]))
    return {"command": "simulate-risk", "protocol_sha256": protocol_sha256, **{k: report[k] for k in ("plan_sha256", "external_dataset_id", "fees")},
            "intent_id": report["study"]["arms"][0]["intent_id"], "opportunities_sha256": hashlib.sha256(RO.canonical(rows)).hexdigest(),
            "evidence_label": EXPLORATORY, "advisory_only": True, "no_execution_authority": True, "simulation": SIM.compare(rows)}


def _write_new(path: Path, data: bytes) -> None:
    try:
        with open(path, "xb") as handle:  # write-once: a second writer fails
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        raise Refused("OUTPUT_EXISTS") from None
    except OSError:
        raise Refused("OUTPUT_UNWRITABLE") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--root", required=True)
    r = sub.add_parser("run")
    r.add_argument("--root", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--workers", type=int, default=1)
    r.add_argument("--registry")
    for name in ("study", "simulate-risk"):
        st = sub.add_parser(name)
        st.add_argument("--root", required=True)
        st.add_argument("--protocol", required=True)
        st.add_argument("--protocol-sha256", required=True)
        st.add_argument("--out", required=True)
        st.add_argument("--workers", default="3")
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            result = cmd_verify(Path(args.root))
        elif args.command == "simulate-risk":
            if args.workers not in STUDY_WORKERS:
                raise Refused("STUDY_WORKERS_INVALID")
            try:
                result = cmd_simulate_risk(Path(args.root), Path(args.protocol), args.protocol_sha256, Path(args.out), STUDY_WORKERS[args.workers])
            except OSError:
                raise Refused("PROTOCOL_INVALID") from None
            data = RO.canonical(result) + b"\n"
            _write_new(Path(args.out), data)
            result = {"command": "simulate-risk", "opportunities": result["simulation"]["runs"][0]["opportunities"], "out_sha256": hashlib.sha256(data).hexdigest()}
        elif args.command == "study":
            out = Path(args.out)
            if args.workers not in STUDY_WORKERS:
                raise Refused("STUDY_WORKERS_INVALID")
            try:
                report, paired, joint = cmd_study(Path(args.root), Path(args.protocol), args.protocol_sha256, out,
                                                  STUDY_WORKERS[args.workers])
            except OSError:
                raise Refused("PROTOCOL_INVALID") from None
            data = (json.dumps(report, default=str, sort_keys=True, indent=1) + "\n").encode("utf-8")
            # The report is the completion marker, so it is written last. The receipts grow with hours and points, so they use
            # the unbounded encoder: the bounded one of the event records stops at 1024 nodes, less than one 48-hour joint study.
            for path, receipt in ((paired_path(out), paired), (joint_path(out), joint)):
                if receipt is not None:
                    _write_new(path, RO.canonical(dict(receipt, report_sha256=hashlib.sha256(data).hexdigest())) + b"\n")
            _write_new(out, data)
            result = {"command": "study", "verdict": report["verdict"], "out_sha256": hashlib.sha256(data).hexdigest()}
        else:
            result = cmd_run(Path(args.root), max(1, args.workers), Path(args.registry) if args.registry else None)
            Path(args.out).write_text(json.dumps(result, default=str, sort_keys=True, indent=1) + "\n", encoding="utf-8", newline="\n")
            result = {"command": "run", "verdict": result["verdict"], "out_sha256": hashlib.sha256(
                Path(args.out).read_bytes()).hexdigest()}
    except (Refused, H.HfL2Error) as refusal:
        print(json.dumps({"status": "REFUSED", "code": getattr(refusal, "code", str(refusal))}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
