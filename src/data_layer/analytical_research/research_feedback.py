"""From a rejected or accepted research point to its later outcome, and back into the next decision
(S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01).

A mechanism study leaves one decision and one forecast for each closed point. A later study of the same points on hours
that lie wholly after the earlier ones is their outcome. Here those pairs become error counts, forecast scores and the
order of the next studies. All of it is recomputed from the ledger, so nothing can be edited or promoted by hand.

Pure. It ranks research and sizes a simulation. It has no way to a hurdle, a qualification, an order or a live limit.
"""
from __future__ import annotations

from decimal import Decimal
import math

from src.data_layer.analytical_research import forecast_evaluation as FE
from src.data_layer.analytical_research import learning_feedback as LF
from src.data_layer.analytical_research import mechanism_evaluators as ME
from src.data_layer.analytical_research import research_calibration as CAL
from src.data_layer.analytical_research import research_optimization as RO
from src.data_layer.analytical_research.research_optimization import _require

# ------------------------------------------------------------------ rejection waterfall

STAGES = ("TRIED", "PRICED_100", "ABOVE_ZERO", "ABOVE_COST", "ABOVE_COST_AND_ONE_CENT", "LEAD")


def _count(table: dict, group: tuple, passed: int, reason: str | None) -> None:
    row = table.setdefault(group, {"passed": dict.fromkeys(STAGES, 0), "stopped": {}})
    for stage in STAGES[:passed]:
        row["passed"][stage] += 1
    if reason is not None:
        row["stopped"][reason] = row["stopped"].get(reason, 0) + 1


def waterfall(tried: list[dict], mechanisms: list[dict]) -> list[dict]:
    """How many tried points passed each stage, by lane, mechanism, research profile and period, and what stopped the rest.
    ``tried``: one row per point of the displayed imbalance lane, {mechanism, profile, period, facts, lead}. An unknown is a
    reason of its own and never a rejection. Counts are points, not independent tests: points of one study share its hours."""
    table: dict[tuple, dict] = {}
    for t in tried:
        f, group = t["facts"], ("DISPLAYED_IMBALANCE", t["mechanism"], t["profile"], t["period"])
        if f is None or f["priced_signals"] < RO.MIN_PRICED:
            _count(table, group, 1, "UNKNOWN_NO_MATCHED_EVIDENCE" if f is None else "UNKNOWN_PRICED_BELOW_100")
        elif f["gross_markout_cents"] <= 0:
            _count(table, group, 2, "REJECTED_NO_MOVE")
        elif f["gap_cents"] >= 0:
            _count(table, group, 3, "REJECTED_BELOW_DISPLAYED_COST")
        elif f["net_after_adverse_cents"] <= 0:
            _count(table, group, 4, "REJECTED_BELOW_ONE_CENT_HURDLE")
        else:
            _count(table, group, 6 if t["lead"] else 5, None if t["lead"] else "UNKNOWN_NOT_PROVEN_FEES_UNKNOWN")
    for m in mechanisms:
        for p in m["points"]:
            group = ("MECHANISM_STUDY", m["mechanism"], m["profile"], f"{m['period_hours'][0]}-{m['period_hours'][1]}")
            net = p["net_cents"]  # already after displayed cost, verified fees and one cent
            _count(table, group, 1 if net is None else 2 if net <= 0 else 6 if p["decision"] == ME.DECISIONS[0] else 5,
                   None if p["decision"] == ME.DECISIONS[0] else f"{p['decision']}_{p['code']}")
    return [{"lane": k[0], "mechanism": k[1], "profile": k[2], "period": k[3], **v, "stopped": dict(sorted(v["stopped"].items()))} for k, v in sorted(table.items(), key=lambda i: tuple(map(str, i[0])))]


# ------------------------------------------------------------------ matured outcomes

MIN_LABELS, MIN_STUDIES = 20, 3  # labelled forecasts, and later studies they come from, before another mapping may take over
MAPS = ("AS_ESTIMATED", "HALF_WAY_TO_EVEN", "EARLIER_BASE_RATE")
EVEN = 0.5


def matured(mechanisms: list[dict]) -> list[dict]:
    """One row per decided point: its next later study is its outcome. ``label``: True or False from at least 100 priced
    signals after verified fees, "CENSORED" when that study could not price it, None while no later study exists."""
    rows = []
    for i, m in enumerate(mechanisms):
        later = next((n for n in mechanisms[i + 1:] if n["mechanism"] == m["mechanism"] and n["period_hours"][0] >= m["period_hours"][1]), None)
        outcomes = {} if later is None else {p["point_id"]: p for p in later["points"]}
        for p in m["points"]:
            if p["code"] == "PERIOD_ALREADY_STUDIED":
                continue
            seen = outcomes.get(p["point_id"])
            label = None if seen is None else "CENSORED" if seen["net_cents"] is None or seen["code"] == "PRICED_MINORITY" else seen["net_cents"] > 0
            rows.append({"case_id": f"{m['trial_id']}:{p['point_id']}", "mechanism": m["mechanism"], "decision": p["decision"], "code": p["code"],
                         "probability": p["probability"], "matured_by": None if later is None else later["trial_id"], "label": label,
                         "outcome_net_cents": None if type(label) is not bool else seen["net_cents"]})
    return rows


def _score(p: float, y: bool) -> float:
    return (p - y) ** 2


def _mapped(name: str, p: float, earlier: list[bool]) -> float:
    return p if name == "AS_ESTIMATED" else EVEN + (p - EVEN) / 2 if name == "HALF_WAY_TO_EVEN" else (sum(earlier) + 1) / (len(earlier) + 2)


def scored_groups(rows: list[dict]) -> list[list[dict]]:
    """The labelled forecasts of each later study; one study is one group whatever its number of points."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if type(r["label"]) is bool and r["probability"] is not None:
            groups.setdefault(r["matured_by"], []).append(r)
    return list(groups.values())


def map_losses(groups: list[list[dict]]) -> tuple[dict[str, list[float]], list[bool]]:
    """(mean loss of every map for each group, all labels): a group is scored only with what the groups before it taught."""
    earlier: list[bool] = []
    losses: dict[str, list[float]] = {name: [] for name in MAPS}
    for group in groups:
        for name in MAPS:
            losses[name].append(sum(_score(_mapped(name, r["probability"], earlier), r["label"]) for r in group) / len(group))
        earlier += [r["label"] for r in group]
    return losses, earlier


def choose_map(rows: list[dict]) -> dict:
    """Which mapping of the raw forecasts the next decision uses. Each is scored only on outcomes that came after what it
    learned from, and one study counts once whatever its number of points. The raw forecast is the champion; another one needs
    enough labels, a better mean and no worse last study, so one bad study takes it back again."""
    order = scored_groups(rows)
    losses, earlier = map_losses(order)
    mean = {name: sum(v) / len(v) if v else None for name, v in losses.items()}
    champion, reason, chosen = MAPS[0], "TOO_FEW_MATURED_OUTCOMES", MAPS[0]
    if len(order) >= MIN_STUDIES and len(earlier) >= MIN_LABELS:
        best = min(MAPS[1:], key=lambda name: (mean[name], MAPS.index(name)))
        if mean[best] >= mean[champion]:
            reason = "CHAMPION_KEPT"
        elif losses[best][-1] > losses[champion][-1]:
            reason = "CHALLENGER_ROLLED_BACK"
        else:
            chosen, reason = best, "CHALLENGER_BETTER_ON_LATER_OUTCOMES"
    return {"map": chosen, "reason": reason, "studies": len(order), "labels": len(earlier), "mean_brier": {k: None if v is None else round(v, 6) for k, v in mean.items()},
            "base_rate": round((sum(earlier) + 1) / (len(earlier) + 2), 6)}


def report(rows: list[dict]) -> dict:
    """Error counts of leads and rejections; a decision left UNKNOWN is no rejection and has its own counts. Missed and wrong net, forecast scores and ten reliability bins; unknown and censored rows stay visible."""
    known = [r for r in rows if type(r["label"]) is bool]
    scored = [r for r in known if r["probability"] is not None]
    forecasts = {r["case_id"]: {"methods": {"RAW": {"p_yes": format(r["probability"], ".6f")}}} for r in scored}
    outcomes = {"cases": [{"case_id": r["case_id"], "y": int(r["label"])} for r in scored]}
    lead, rejected, unknown = ([r for r in rows if r["decision"] == d] for d in ME.DECISIONS)
    return {"decisions": CAL.accuracy([(r["decision"] == ME.DECISIONS[0], r["label"]) for r in (*lead, *rejected)]),
            "missed_net_cents": round(sum(r["outcome_net_cents"] for r in rejected if r["label"] is True), 6),
            "accepted_loss_cents": round(-sum(r["outcome_net_cents"] for r in lead if r["label"] is False), 6),
            "undecided": {"decisions": len(unknown), "later_positive": sum(r["label"] is True for r in unknown), "later_not_positive": sum(r["label"] is False for r in unknown),
                          "without_outcome": sum(type(r["label"]) is not bool for r in unknown)},
            "scores": FE._aggregate([FE.score_one(Decimal(format(r["probability"], ".6f")), int(r["label"])) for r in scored]),
            "reliability": LF.calibration(forecasts, outcomes, "RAW", [r["case_id"] for r in scored]), "map": choose_map(rows), "independent_studies": len({r["matured_by"] for r in known})}


# ------------------------------------------------------------------ the next decision

# ------------------------------------------------------------------ was a role right

ROLE_KINDS = {"SCOUT": "RANK", "RESEARCHER": "CLAIM", "FORECASTER": "PROBABILITY", "FALSIFIER": "OBJECTION", "RELATIONS": "RELATION", "WALLET": "READING",
              "EXECUTION": "COST", "LEARNING": "DIAGNOSIS", "IMPROVEMENT": "LESSON", "IMPROVEMENT_REVIEWER": "VERDICT"}
MIN_ROLE_THEMES = 6  # before that many independent themes ended, a figure is told but no quality is claimed


def prediction_ok(role: object, prediction: object) -> bool:
    """The one typed form of what a role said about one idea. Its native acceptance is something else and is not asked here."""
    kind = ROLE_KINDS.get(role) if type(role) is str else None
    if kind == "RANK":
        return type(prediction) is int and 1 <= prediction <= 16
    if kind in ("PROBABILITY", "COST"):
        return type(prediction) is float and math.isfinite(prediction) and 0 <= prediction <= 1
    return kind is not None and type(prediction) is bool


def role_scores(rows: list[dict]) -> dict[str, dict]:
    """Whether what each role said came true, from later outcomes alone. ``rows``: {role, case, theme, prediction, label};
    label: True or False, a cost for EXECUTION, "CENSORED" when the outcome can never be known, None while it is open. The
    first row of a case counts. Every theme weighs the same, so many legs of one event are one test. It ranks nothing by itself."""
    out = {}
    for role, kind in ROLE_KINDS.items():
        first: dict[str, dict] = {}
        for r in rows:
            if r["role"] == role:
                _require(prediction_ok(role, r["prediction"]), "ROLE_OUTCOME_INVALID")
                first.setdefault(r["case"], r)
        known = [r for r in first.values() if (type(r["label"]) is float if kind == "COST" else type(r["label"]) is bool)]
        themes: dict[str, list[dict]] = {}
        for r in known:
            themes.setdefault(r["theme"], []).append(r)
        figures = {}
        if kind == "RANK":  # of two ranked ideas of one theme with different ends the better place should have won
            pairs = {t: [(a["prediction"] < b["prediction"]) + 0.5 * (a["prediction"] == b["prediction"]) for a in g for b in g if a["label"] and not b["label"]] for t, g in themes.items()}
            themes = {t: themes[t] for t, p in pairs.items() if p}
            figures = {"better_place_won": [sum(p) / len(p) for p in pairs.values() if p], "by_chance": 0.5}
        elif kind == "PROBABILITY":
            clip = lambda p: min(max(p, 1e-6), 1 - 1e-6)  # noqa: E731
            figures = {"brier": [sum(_score(r["prediction"], r["label"]) for r in g) / len(g) for g in themes.values()],
                       "log_loss": [sum(-math.log(clip(r["prediction"]) if r["label"] else 1 - clip(r["prediction"])) for r in g) / len(g) for g in themes.values()], "by_chance": 0.25}
        elif kind == "COST":
            figures = {"absolute_error": [sum(abs(r["prediction"] - r["label"]) for r in g) / len(g) for g in themes.values()], "error": [sum(r["prediction"] - r["label"] for r in g) / len(g) for g in themes.values()]}
        else:
            figures = {"came_true": [sum(r["prediction"] == r["label"] for r in g) / len(g) for g in themes.values()]}
        figures = {k: v if type(v) is float else round(sum(v) / len(v), 6) if v else None for k, v in figures.items()}
        count = len(themes)
        out[role] = {"kind": kind, "said": len(first), "known": len(known), "open": sum(r["label"] is None for r in first.values()), "censored": sum(r["label"] == "CENSORED" for r in first.values()),
                     "themes": count, **figures, "state": "NOTHING_SAID" if not first else "TOO_FEW_KNOWN_THEMES" if count < MIN_ROLE_THEMES else "MEASURED"}
    return out


def entropy(p: float) -> float:
    return 0.0 if p <= 0 or p >= 1 else -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def mechanism_information(mechanism: str, mechanisms: list[dict], choice: dict) -> float:
    """Expected information of one more study in bits per point: one for a mechanism nobody has measured, less the surer the
    calibrated forecasts of its points already are."""
    points = next((m["points"] for m in reversed(mechanisms) if m["mechanism"] == mechanism and any(p["probability"] is not None for p in m["points"])), None)
    if points is None:
        return 1.0
    return round(sum(entropy(EVEN if p["probability"] is None else choice["base_rate"] if choice["map"] == "EARLIER_BASE_RATE" else _mapped(choice["map"], p["probability"], [])) for p in points) / len(points), 6)


def imbalance_information(studies: list[dict], mechanism: str) -> float:
    """The same figure for one displayed imbalance mechanism, from its point nearest to paying cost and one cent. The spread
    of that figure is read from its recorded cautious bound, so this only orders studies."""
    seen = [s["facts"] for s in studies if s["facts"] is not None and RO.MECHANISM[s["point"]["persistence"]] == mechanism]
    if not seen:
        return 1.0
    best = max(seen, key=lambda f: f["net_after_adverse_cents"])
    spread = max((best["gap_cents"] - best["gap_low_cents"]) / 2.576, 1e-9)
    return round(entropy(0.5 * (1 + math.erf(best["net_after_adverse_cents"] / spread / math.sqrt(2)))), 6)


# ------------------------------------------------------------------ proposed size, read by nothing

MAX_FRACTION = {"CAUTIOUS": 0.01, "WIDE": 0.05}  # own names: the simulated risk profiles of the paper module are not used here


def simulated_fraction(point: dict, profile: str) -> dict:
    """A proposed share of a simulated account for one point. It rests on the cautious bound, so an unproven, unpriced or
    losing point gets nothing, and it is halved while the worst fall is above half of what the point earned."""
    lower, fraction, reason = point["lower_cents"], 0.0, "NO_LEAD"
    if point["decision"] == ME.DECISIONS[0]:
        fraction, reason = min(lower / 100, MAX_FRACTION[profile]), "CAUTIOUS_BOUND"
        if point["drawdown_cents"] > 0.5 * point["net_cents"] * point["priced"]:
            fraction, reason = fraction / 2, "HALVED_FOR_DRAWDOWN"
    return {"mode": "PROPOSAL_ONLY", "live_eligible": False, "profile": profile, "fraction": round(fraction, 6), "reason": reason}
