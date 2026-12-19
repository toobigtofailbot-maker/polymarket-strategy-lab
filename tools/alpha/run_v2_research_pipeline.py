"""Offline V2 research pipeline over cold-verified screener archives (S10-CAP-V2-RESEARCH-PIPELINE-01).

  prepare  --recorded DIR [--recorded DIR ...] --out NEWDIR
  settle   --recorded DIR ... --cohort DIR --evidence DIR --out NEWDIR
  report   --recorded DIR ... --cohort DIR [--evidence DIR] --shares N [--operating-cost-usd X] --out NEWDIR
  verify   prepare|settle|report <the same inputs> --out DIR

Use ``--synthetic DIR`` instead of ``--recorded DIR`` for fixtures; the two never mix in one cohort. All paths are absolute
and outside the repository. Example:

  python -B tools/alpha/run_v2_research_pipeline.py prepare --recorded /evidence/discovery --out /scratch/cohort

Every command rebuilds its result from the archive bytes, so ``verify`` is the same derivation compared with the sealed
file. There is no network code here. Output is RESEARCH_ONLY: it is not a capture, a settlement, a fill, a study entry or
an approval, and existing consumers do not read it. Replay proves internal consistency, never source origin.

Exit codes: 0 done, 1 refused.
"""
from __future__ import annotations

from collections import Counter
from decimal import ROUND_CEILING, Decimal, localcontext
from pathlib import Path
import re
import sys

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from src.data_layer.analytical_research import prospective_study as PS  # noqa: E402
from src.execution_feasibility import evaluator as EV  # noqa: E402
from tools.alpha import run_near_term_market_screener as N  # noqa: E402

D = Decimal
SCHEMAS = {"prepare": "v2-research-cohort@1.0.0", "settle": "v2-settlement-preparation@1.0.0",
           "report": "v2-qualification-preparation@1.0.0"}
FILES = {"prepare": "cohort.json", "settle": "settlement.json", "report": "report.json"}
EVIDENCE_SCHEMA = "v2-resolution-evidence@1.0.0"
VERIFIED = (N.V2_VERIFIED, N.V2_PRIORITY_VERIFIED, N.V2_PIPELINE_VERIFIED)
SYNTHETIC, RECORDED = "SYNTHETIC_FIXTURE", "RECORDED_ORIGIN_UNPROVEN"
MAX_ARCHIVES = 512
# The public sources that may name a result. Only the first two have an existing pure reader.
SOURCES = {"GAMMA_MARKET": "GAMMA", "CLOB_MARKET_CHANNEL": "WS", "POLYGON_CONDITION_RESOLVED": None}
CAPTURE_MISSING = ("NATIVE_V2_CAPTURE_CONTRACT", "CONTINUITY_PROOF", "OWNER_CAPTURE_APPROVAL")
SETTLEMENT_MISSING = ("DOCUMENTED_V2_FINALITY_SEMANTICS", "VERIFIABLE_CONDITION_RESOLVED_RECEIPT", "SOURCE_ORIGIN_PROOF")
MARKET_STATES = ("CANDIDATE", "STALE_AT_RECEIPT", "BOOK_UNUSABLE", "STALE_AT_DECISION", "EMPTY_OR_ONE_SIDED", "PAIR_INCOMPLETE",
                 "NOT_REQUESTED", "POST_CUTOFF_DECISION", "EVENT_IDENTITY_AMBIGUOUS", "RULE_TEXT_MISSING", "EVENT_GROUP_REPEATED")
AUTHORITY = {"claim": "RESEARCH_ONLY", "execution_eligible": False, "study_admission": False, "canonical_settlement": False,
             "profitability_claim": False, "network_attempts": 0}


# ------------------------------------------------------------------ archives


def _opened(path: Path, origin: str) -> dict:
    """One archive: the native verifier first, then only bytes that still match what it verified."""
    root = N.safe(path)
    checked = N.verify(root)
    PS.require(checked["status"] in VERIFIED, "ARCHIVE_UNVERIFIED")
    op = root / "op-000001"
    raw = N.read_bytes(op / "manifest.json")
    PS.require(N.digest(raw) == checked["manifest_sha256"], "ARCHIVE_CHANGED")
    manifest, started = N.read_record(op / "manifest.json"), N.read_record(op / "started.json")
    receipts, sealed = [], {}
    for source in manifest["sources"]:
        name = op / f"receipt-{source['request_index']:02d}.json"
        PS.require(N.digest(N.read_bytes(name)) == source["receipt_sha256"], "ARCHIVE_CHANGED")
        receipts.append(N.read_record(name))
        sealed[receipts[-1]["raw_file"]] = source["raw_sha256"]

    def body(name: str) -> bytes:
        data = N.read_bytes(op / name, N.CONFIG["max_body_bytes"])
        PS.require(N.digest(data) == sealed[name], "ARCHIVE_CHANGED")
        return data
    entries, selected, coverage = N.catalog(receipts, body, started["as_of_ns"], research_v2=True,
                                            priority=checked["schema_version"] != N.V2_SCHEMA)
    return {"origin": origin, "schema": checked["schema_version"], "manifest_sha256": checked["manifest_sha256"],
            "terminal_sha256": N.digest(N.read_bytes(op / "terminal.json")), "started": started, "receipts": receipts, "body": body,
            "entries": entries, "selected": selected, "coverage": coverage, "evaluated": manifest["mechanics_evaluated_ns"],
            "stop": manifest["acquisition_stop_reason"], "sources": manifest["sources"],
            "books": {r["url"].split("token_id=")[1]: r for r in receipts if r["endpoint_kind"] == "BOOK"}}


def _event(market: dict) -> str | None:
    events = market.get("events")
    found = events[0].get("id") if type(events) is list and len(events) == 1 and type(events[0]) is dict else None
    group = f"event:{found}" if type(found) in (str, int) else ""
    return group if PS._NAME_RE.fullmatch(group) and group != "event:" else None


def _identities(archives: list[dict]) -> None:
    """A market, condition or position that means two things in any eligible row of any archive stops the whole cohort."""
    markets, owners = {}, {}
    for archive in archives:
        for market, row, positions, *_ in archive["entries"]:
            if row["reason_codes"]:
                continue
            found = (market["conditionId"], tuple(positions), tuple(N.binary_labels(market["outcomes"])), _event(market))
            PS.require(markets.setdefault(row["market_id"], found) == found, "IDENTITY_CONFLICT")
            for claim in (market["conditionId"], *positions):
                PS.require(owners.setdefault(claim, row["market_id"]) == row["market_id"], "IDENTITY_CONFLICT")


def _legs(archive: dict, item: tuple) -> list[dict]:
    """Both positions in outcome-index order, observed again from bytes by the native V2 rules."""
    gamma = archive["receipts"][item[1]["source_request_index"] - 1]
    return [N.v2_economics(item, position, index, archive["books"].get(position), archive["body"], archive["evaluated"],
                           archive["started"], gamma["received_utc"], pipeline=True) for index, position in enumerate(item[2])]


def _market_state(archive: dict, item: tuple, legs: list[dict], used: set) -> str:
    reasons = [leg["first_reason"] for leg in legs]
    asked = [leg["source_request_index"] is not None for leg in legs]
    if N.STALE in reasons:
        return "STALE_AT_RECEIPT"
    if any(a and leg["state"] != "V2_L2_RESEARCH_ONLY" and r != "BOOK_STALE_AT_EVALUATION" for a, leg, r in zip(asked, legs, reasons)):
        return "BOOK_UNUSABLE"
    if not any(asked):
        return "NOT_REQUESTED"
    if not all(asked):
        return "PAIR_INCOMPLETE"
    if "BOOK_STALE_AT_EVALUATION" in reasons:
        return "STALE_AT_DECISION"
    if any(leg["dimension_codes"]["depth"] != "PASS" for leg in legs):
        return "EMPTY_OR_ONE_SIDED"
    if archive["evaluated"] >= item[3]:
        return "POST_CUTOFF_DECISION"
    if _event(item[0]) is None:
        return "EVENT_IDENTITY_AMBIGUOUS"
    if _terms(item[0]) is None:
        return "RULE_TEXT_MISSING"
    return "EVENT_GROUP_REPEATED" if _event(item[0]) in used else "CANDIDATE"


def _terms(market: dict) -> dict | None:
    try:
        return PS.rule_terms(market) if str(market.get("description") or "").strip() else None
    except TypeError:  # a non-text question or source cannot be bound
        return None


LEG = ("outcome_index", "outcome", "position_id", "source_request_index", "best_bid", "bid_depth_shares", "best_ask", "ask_depth_shares",
       "spread", "tick_size", "book_min_shares", "gamma_min_notional_usdc", "book_timestamp_ns", "age_ns_at_evaluation", "fee_state",
       "fee_rate", "fee_lower_usdc_per_share", "fee_upper_usdc_per_share")


def _cohort(archives: list[dict]) -> tuple[dict, dict]:
    """(sealed core, {event group: (archive, item)}). Archives are walked in decision-time order only, so the first
    usable market of an event is its one sample and nothing later can replace it."""
    origins = {a["origin"] for a in archives}
    PS.require(len(origins) == 1, "MIXED_EVIDENCE_ORIGIN")
    PS.require(len({a["manifest_sha256"] for a in archives}) == len(archives), "ARCHIVE_REPEATED")
    _identities(archives)
    samples, states, kept, sealed, events = [], Counter(), {}, [], set()
    totals = Counter()
    for archive in sorted(archives, key=lambda a: (a["evaluated"], a["manifest_sha256"])):
        rows = [entry[1] for entry in archive["entries"]]
        totals.update(raw_rows=archive["coverage"]["raw_rows"], unique_markets=len(rows), selected=len(archive["selected"]),
                      ineligible=sum(bool(r["reason_codes"]) for r in rows), requests=len(archive["receipts"]),
                      book_requests=len(archive["books"]),
                      not_selected=sum(r["selection_state"] == N.V2_UNACQUIRED for r in rows))
        events |= {_event(e[0]) for e in archive["entries"] if not e[1]["reason_codes"]} - {None}
        sealed.append({"manifest_sha256": archive["manifest_sha256"], "terminal_sha256": archive["terminal_sha256"],
                       "schema_version": archive["schema"], "as_of_utc": archive["started"]["as_of_utc"],
                       "decided_at": N.utc(archive["evaluated"]), "stop_reason": archive["stop"], "sources": archive["sources"]})
        for item in archive["selected"]:
            legs = _legs(archive, item)
            state = _market_state(archive, item, legs, set(kept))
            states[state] += 1
            totals["attempted"] += any(leg["source_request_index"] is not None for leg in legs)
            if state != "CANDIDATE":
                continue
            market, group = item[0], _event(item[0])
            kept[group] = archive, item
            samples.append({
                "event_group": group, "snapshot_kind": "DISCOVERY_DECISION_SNAPSHOT", "archive_manifest_sha256": archive["manifest_sha256"],
                "gamma_request_index": item[1]["source_request_index"],
                "market": PS.validate_market({"market_id": item[1]["market_id"], "condition_id": market["conditionId"],
                                              "token_ids": list(item[2])}, "IDENTITY_INVALID"),
                "decided_at": N.utc(archive["evaluated"]), "cutoff": item[1]["end_time_utc"], **_terms(market),
                "seconds_delay": _delay(market), "legs": [{k: leg[k] for k in LEG} for leg in legs],
                "capture_handoff": {"status": "UNSUPPORTED", "missing": list(CAPTURE_MISSING), "not_before": N.utc(archive["evaluated"]),
                                    "not_after": item[1]["end_time_utc"]}})
    return {"origin": origins.pop(), "replay": "VERIFIED_INTERNAL_CONSISTENCY", "source_origin_proven": False,
            "sealed_before_outcome_proven": False, "archives": sealed, "samples": samples,
            "market_states": {s: states[s] for s in MARKET_STATES}, "denominators": dict(
                totals, archives=len(archives), attempted=totals["attempted"], refused=sum(states.values()) - states["CANDIDATE"] - states["NOT_REQUESTED"],
                unobserved=states["NOT_REQUESTED"], eligible_event_groups=len(events)),
            "external_universe_completeness": "UNPROVEN"}, kept


def _delay(market: dict) -> int | None:
    try:
        return N.venue._seconds_delay(market.get("secondsDelay"))
    except N.venue._Invalid:
        return None


# ------------------------------------------------------------------ settlement preparation


def _evidence(path: Path, origin: str, samples: list[dict]) -> dict:
    """{market id: rows} of one evidence folder: ``evidence.json`` plus exactly the raw files it names."""
    root = N.safe(path)
    bundle = N.read_record(root / "evidence.json")
    code = "EVIDENCE_INVALID"
    PS.require(set(bundle) == {"schema_id", "origin", "rows"} and bundle["schema_id"] == EVIDENCE_SCHEMA
               and type(bundle["rows"]) is list and 0 < len(bundle["rows"]) <= 4096, code)
    PS.require(bundle["origin"] == origin, "MIXED_EVIDENCE_ORIGIN")
    found, names, known = {}, set(), {s["market"]["market_id"] for s in samples}
    for row in bundle["rows"]:
        PS.require(type(row) is dict and set(row) == {"source", "market_id", "received_at", "raw_file", "raw_sha256"}
                   and row["source"] in SOURCES and type(row["raw_file"]) is str and re.fullmatch(r"raw-[0-9]{2,4}\.bin", row["raw_file"])
                   and row["raw_file"] not in names, code)
        PS.when(row["received_at"], code)
        PS.require(row["market_id"] in known, "EVIDENCE_OUTSIDE_COHORT")
        names.add(row["raw_file"])
        data = N.read_bytes(root / row["raw_file"], N.CONFIG["max_body_bytes"])
        PS.require(N.digest(data) == row["raw_sha256"], "EVIDENCE_CHANGED")
        found.setdefault(row["market_id"], []).append({"source_kind": SOURCES[row["source"]], "received_at": row["received_at"],
                                                       "occurrence_id": row["raw_sha256"], "body": data})
    PS.require({p.name for p in root.iterdir()} == names | {"evidence.json"}, code)
    return found


def _resolution(sample: dict, rows: list[dict]) -> dict:
    """What the existing pure settlement rule can say about one V2 market, and why that is not yet a settlement.

    The winner must be named by its position id in a market-channel message, and the market page must separately state a
    final, full payout for the same position under unchanged rules. A price, an end time or a label is never a result."""
    market, labels = sample["market"], [leg["outcome"] for leg in sample["legs"]]

    def closed(status: str, reason: str, **facts) -> dict:
        return {"event_group": sample["event_group"], "status": status, "reason": reason, "winning_outcome_index": None,
                "winning_position_id": None, "resolved_at": None, "received_at": None, "raw_sha256": [], "missing": list(SETTLEMENT_MISSING),
                "canonical_settlement": False, **facts}
    if not rows:
        return closed("NOT_OBSERVED", "SETTLEMENT_NOT_OBSERVED")
    if any(r["source_kind"] is None for r in rows):
        return closed("UNSUPPORTED", "V2_ONCHAIN_RESULT_FIELDS_UNDOCUMENTED")
    try:
        named, final = set(), set()
        for row in rows:
            document = PS._loads(row["body"])
            if row["source_kind"] == "GAMMA":
                PS.require(type(document) is dict and str(document.get("id")) == market["market_id"]
                           and document.get("conditionId") == market["condition_id"], "WRONG_MARKET")
                PS.require(document.get("version") == "v2" and PS._listed(document.get("positionIds")) == market["token_ids"]
                           and PS._listed(document.get("clobTokenIds")) == market["token_ids"]
                           and PS._listed(document.get("outcomes")) == labels, "POSITION_MAPPING_CHANGED")
            else:
                for message in document if type(document) is list else [document]:
                    if type(message) is dict and message.get("event_type") == "market_resolved" \
                            and message.get("winning_asset_id") in market["token_ids"]:
                        PS.require(message.get("winning_outcome") == labels[market["token_ids"].index(message["winning_asset_id"])],
                                   "OUTCOME_LABEL_CONFLICT")
            (final if row["source_kind"] == "GAMMA" else named).update(w for w, _ in PS._signals(market, row))
        native = PS.settle(market, rows, sample["decided_at"], None, sample["rule_sha256"])
        PS.require(native["status"] == "SETTLED", str(native["reason"]))
        PS.require(bool(named), "WINNER_NOT_NAMED")  # a payout shown as a price is not a named winner
        PS.require(bool(final), "FINALITY_NOT_STATED")
    except PS.StudyStop as stop:
        return closed("REFUSED", str(stop))
    except (TypeError, ValueError, KeyError, AttributeError, ArithmeticError):
        return closed("REFUSED", "SETTLEMENT_BYTES_INVALID")
    return closed("CANDIDATE_UNVERIFIED", "V2_FINALITY_SEMANTICS_UNDOCUMENTED",
                  winning_outcome_index=market["token_ids"].index(native["winning_token_id"]), winning_position_id=native["winning_token_id"],
                  resolved_at=native["resolved_at"], received_at=native["received_at"], raw_sha256=native["raw_occurrence_ids"])


def _settlements(cohort: dict, cohort_id: str, path: Path | None) -> dict:
    found = {} if path is None else _evidence(path, cohort["origin"], cohort["samples"])
    results = [_resolution(s, found.get(s["market"]["market_id"], [])) for s in cohort["samples"]]
    return {"origin": cohort["origin"], "cohort_id": cohort_id, "results": results,
            "counts": dict(sorted(Counter(r["status"] for r in results).items())), "settled_for_study": 0}


# ------------------------------------------------------------------ modelled cost and qualification preparation


def _costs(archive: dict, item: tuple, shares: Decimal, operating: Decimal | None) -> list[dict]:
    """Upper-bound cost of hypothetically buying ``shares`` of each side from the observed asks. Not a fill."""
    market, out = item[0], []
    acquired = N.timestamp(archive["receipts"][item[1]["source_request_index"] - 1]["received_utc"])
    for index, position in enumerate(item[2]):
        facts = N.v2_book_facts(item, position, archive["books"][position], archive["body"])
        fills = EV._sweep(facts["asks"], lambda _price: True, shares)[0]
        filled = sum((q for _, q in fills), D(0))
        principal = sum((p * q for p, q in fills), D(0))
        exact = [N.v2_fee_exact(market, p, acquired, archive["evaluated"]) for p, _ in fills]
        # Rounding the per-share fee up covers every rounding rule while each match is at least one share.
        fee = None if None in exact else sum((q * e[1].quantize(N.FEE_QUANTUM, rounding=ROUND_CEILING) for (_, q), e in zip(fills, exact)), D(0))
        delay = _delay(market)
        reasons = [code for code, bad in (
            ("DEPTH_BELOW_SIZE", filled < shares), ("BELOW_BOOK_MINIMUM_SHARES", shares < D(facts["book_min_order_size_raw"])),
            ("BELOW_GAMMA_MINIMUM_NOTIONAL", principal < N.decimal(market["orderMinSize"])), ("FEE_UNKNOWN", fee is None),
            ("DELAY_UNKNOWN", delay is None), ("OPERATING_COST_UNKNOWN", operating is None)) if bad]
        bounds = None
        if not reasons:
            base = (principal + fee + operating) / shares
            bounds = {str(a): str((base + a).quantize(D("0.000001"), rounding=ROUND_CEILING)) for a in PS.ADVERSE}
        out.append({"outcome_index": index, "status": "REFUSED" if reasons else "MODELED_UPPER_COST", "reasons": reasons,
                    "shares": str(shares), "principal_usdc": str(principal), "fee_upper_usdc": None if fee is None else str(fee),
                    "cost_upper_usdc_per_share_by_adverse": bounds, "seconds_delay": delay,
                    "not_modeled": ["FILL_PROBABILITY", "SDK_ORDER_GRID"] + ["ORDER_DELAY"] * bool(delay)})
    return out


def _qualification(cohort: dict, settlement: dict, costs: list) -> dict:
    """Evidence against the unchanged native prospective contract. Nothing here can satisfy a gate."""
    groups, down = len(cohort["samples"]), cohort["denominators"]
    enrolment = int((D(PS.MIN_EVENTS) / PS.COVERAGE).to_integral_value(rounding=ROUND_CEILING))
    usable = sum(all(leg["status"] == "MODELED_UPPER_COST" for leg in c["legs"]) for c in costs)
    gates = [("INDEPENDENT_EVENT_GROUPS_SCORED", 0, f">={PS.MIN_EVENTS}"), ("SCORED_COVERAGE", "0", f">={PS.COVERAGE}"),
             ("FORECAST_AND_MARKET_BRIER_ON_SAME_EVENTS", None, "model <= market"),
             ("DEPTH_FOR_SIZE_OF_TRADED", None, f">={PS.COVERAGE}"), ("EXACT_FEES_AND_ALL_COSTS_KNOWN", False, "every event"),
             ("ONE_SIDED_95_LOWER_BOUND_" + PS.MEASURE.upper(), None, f">={PS.HURDLE} at adverse {PS.ADVERSE[0]} and {PS.ADVERSE[1]}"),
             ("NATIVE_CONTINUOUS_CAPTURE", 0, "every event"), ("FINAL_SETTLEMENT", settlement["settled_for_study"], "every scored event"),
             ("FROZEN_PROTOCOL_BEFORE_WINDOW", False, "native freeze")]
    native = ["NATIVE_ENROLMENT_ACCEPTS_YES_NO_LABELS_ONLY", "NATIVE_COHORT_ACCEPTS_CTF_SCREENER_OR_HUNTER_ONLY",
              "NATIVE_FORECAST_AND_EXECUTION_RECEIPTS_ABSENT"]
    return {"status": "NOT_QUALIFIED_PREPARATION_ONLY", "cohort_groups": groups, "modeled_cost_groups": usable,
            "gates": [{"gate": g, "have": h, "need": n, "state": "MISSING"} for g, h, n in gates], "native_refusals": native,
            "scored_groups_required": PS.MIN_EVENTS, "enrolment_floor_at_coverage": enrolment, "bounded_fee_counts_as_exact": False,
            "next_operation": _plan(cohort["origin"], groups, down, enrolment)}


def _plan(origin: str, groups: int, down: dict, enrolment: int) -> dict:
    measured = origin == RECORDED and groups > 0
    runs = -(-enrolment * down["archives"] // groups) if measured else None
    cap = N.V2_PIPELINE_CONFIG
    return {"status": "NOT_STARTED_NOT_AUTHORIZED", "source": ["gamma-api.polymarket.com/markets", "clob.polymarket.com/book"],
            "per_run_ceiling": {"requests": cap["request_cap"], "markets": cap["market_cap"], "seconds": cap["acquisition_budget_s"],
                                "response_bytes": cap["max_body_bytes"]},
            "measured_basis": {"archives": down["archives"], "requests": down["requests"], "groups": groups} if measured else None,
            "discovery_runs_at_measured_yield": runs, "discovery_request_ceiling": None if runs is None else runs * cap["request_cap"],
            "arithmetic_from_observed_sample_not_a_forecast": True, "capture_and_settlement_requests": "UNKNOWN_UNTIL_CONTRACT_EXISTS",
            "fee_policy_valid_until": N.utc(N.V2_FEE_EXPIRY), "before_any_request": [
                "RIGHTS: purpose-specific basis for the owner's jurisdiction status, automated access and private retention",
                "OWNER: new one-run or finite-session approval; A3 and A4 grants are consumed",
                "RELEASE: merged exact head, admitted host, fenced egress, expiry and kill control",
                "CAPTURE: native V2 capture contract with continuity proof",
                "SETTLEMENT: documented V2 finality and a verifiable ConditionResolved receipt, or another lawful source",
                "QUALIFICATION: native protocol frozen before the window; non-Yes/No orientation admitted by a separate WP"]}


# ------------------------------------------------------------------ command


def build(command: str, recorded: list, synthetic: list, cohort_dir=None, evidence=None, shares=None, operating=None) -> dict:
    """The one derivation used to write and to verify."""
    paths = [(p, RECORDED) for p in recorded] + [(p, SYNTHETIC) for p in synthetic]
    PS.require(0 < len(paths) <= MAX_ARCHIVES, "ARCHIVES_MISSING")
    PS.require(not (recorded and synthetic), "MIXED_EVIDENCE_ORIGIN")
    with localcontext() as context:
        context.prec = 80
        core, kept = _cohort([_opened(Path(p), origin) for p, origin in paths])
        document = _document("prepare", core)
        if command == "prepare":
            PS.require((cohort_dir, evidence, shares, operating) == (None,) * 4, "USAGE")
            return document
        PS.require(cohort_dir is not None and (command == "report") == (shares is not None) and (command == "report" or operating is None), "USAGE")
        PS.require(N.read_record(N.safe(Path(cohort_dir)) / FILES["prepare"]) == document, "COHORT_MISMATCH")
        PS.require(command == "report" or evidence is not None, "USAGE")
        settlement = _settlements(core, document["document_id"], None if evidence is None else Path(evidence))
        if command == "settle":
            return _document("settle", settlement)
        size = PS.number(shares, "SHARES_INVALID")
        PS.require(size >= 1, "SHARES_INVALID")
        cost = None if operating is None else PS.number(operating, "OPERATING_COST_INVALID")
        costs = [{"event_group": s["event_group"], "legs": _costs(*kept[s["event_group"]], size, cost)} for s in core["samples"]]
        return _document("report", {"origin": core["origin"], "cohort_id": document["document_id"], "denominators": core["denominators"],
                                    "market_states": core["market_states"], "settlement_counts": settlement["counts"],
                                    "modeled_costs": costs, "qualification": _qualification(core, settlement, costs)})


def _document(command: str, core: dict) -> dict:
    body = {"schema_id": SCHEMAS[command], "authority": AUTHORITY, "core": core}
    return {**body, "document_id": f"{SCHEMAS[command]}:sha256:{N.digest(N.canonical(body))}"}


def _target(out: Path, inputs: list) -> Path:
    root = N.safe(out)
    real = root.resolve()
    for path in inputs:
        other = Path(path).resolve()
        PS.require(not (real.is_relative_to(other) or other.is_relative_to(real)), "OUTPUT_OVERLAPS_INPUT")
    return root


def _summary(command: str, document: dict) -> dict:
    """Counts and digests only; identifiers stay in the private output folder."""
    core = document["core"]
    shown = {"prepare": ("origin", "denominators", "market_states"), "settle": ("origin", "counts", "settled_for_study"),
             "report": ("origin", "denominators", "market_states", "settlement_counts")}[command]
    extra = {"qualification": core["qualification"]["status"]} if command == "report" else {}
    return {"status": "WRITTEN", "command": command, "document_id": document["document_id"], "claim": "RESEARCH_ONLY",
            "network_attempts": 0, **{k: core[k] for k in shown}, **extra}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        checking = argv[:1] == ["verify"]
        parser = N.Parser(description=__doc__, allow_abbrev=False)
        parser.add_argument("command", choices=sorted(SCHEMAS))
        for name in ("--recorded", "--synthetic"):
            parser.add_argument(name, action="append", default=[])
        for name in ("--cohort", "--evidence", "--shares", "--operating-cost-usd"):
            parser.add_argument(name)
        parser.add_argument("--out", required=True)
        args = parser.parse_args(argv[checking:])
        inputs = [p for p in (*args.recorded, *args.synthetic, args.cohort, args.evidence) if p is not None]
        out = _target(Path(args.out), inputs)
        PS.require(checking or not out.exists() or (out.is_dir() and not any(out.iterdir())), "OUTPUT_EXISTS")
        document = build(args.command, args.recorded, args.synthetic, args.cohort, args.evidence, args.shares, args.operating_cost_usd)
        result = _summary(args.command, document)
        if checking:
            PS.require({p.name for p in out.iterdir()} == {FILES[args.command]}
                       and N.read_record(out / FILES[args.command]) == document, "OUTPUT_MISMATCH")
            result["status"] = "VERIFIED"
        else:
            out.mkdir(mode=0o700, exist_ok=True)
            N.write(out / FILES[args.command], document)
    except PS.StudyStop as stop:
        result = {"status": "REFUSED", "reason": str(stop), "network_attempts": 0}
    except Exception:  # noqa: BLE001 - closed refusal; paths and source text are never echoed
        result = {"status": "REFUSED", "reason": "INPUT_REFUSED", "network_attempts": 0}
    print(N.canonical(result).decode("utf-8"))
    return 0 if result["status"] in ("WRITTEN", "VERIFIED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
