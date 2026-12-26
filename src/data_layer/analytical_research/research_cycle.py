"""Pure core of the bounded autonomous research cycle (S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01).

No file, clock, process or network access: every function takes bytes, mappings and integers and
returns values or raises :class:`CycleStop` with a stable code that never echoes input. The I/O
surface is ``tools/deployment/run_research_cycle.py``.

What lives here: the owner pilot record schemas (s10-research-pilot-v1 and -v2), the chained ledger and its
fold, source verdicts over a caller-made listing, card derivation from the native Alpha Factory
research memory, deterministic selection, the trial identity, receipt-to-outcome mapping, and the
learning/handoff records. Nothing here can place, approve, qualify or promote anything.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import math
import re

from src.data_layer.analytical_research import research_optimization as RO
from src.data_layer.analytical_research import mechanism_evaluators as ME
from src.data_layer.analytical_research import research_adaptation as RA
from src.data_layer.analytical_research import source_broker as SB
from src.data_layer.analytical_research import research_calibration as CAL
from src.data_layer.analytical_research import research_feedback as FB
from src.data_layer.analytical_research import specialist_delegation as SD
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha

PILOT_SCHEMA = "s10-research-pilot-v1"
PILOT_SCHEMA_V2 = "s10-research-pilot-v2"  # S10-CAP-ADAPTIVE-RESEARCH-AND-REASONING-01: version 1 plus the resource profile
PILOT_SCHEMA_V3 = "s10-research-pilot-v3"  # S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01: version 2 plus the research profile selection
PILOT_SCHEMA_V4 = "s10-research-pilot-v4"  # S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01: the same fields; only it may name the mechanism lane
PILOT_SCHEMA_V5 = "s10-research-pilot-v5"  # S10-CAP-RECURSIVE-SELF-IMPROVEMENT-01: version 4 plus what may adapt, how often and by which policy
PILOT_SCHEMA_V6 = "s10-research-pilot-v6"  # S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01: version 5 plus sealed evidence and the paper programme
TRIAL_SCHEMA = "s10-research-trial-v2"  # v1 records stay as written; v2 adds the mission digest
TRIAL_SCHEMA_V3 = "s10-research-trial-v3"  # S10-CAP-RESEARCH-DISCOVERY-OPTIMIZATION-02: a kind and closed outcome fields
KINDS = ("ORDINARY", "JOINT", "INTAKE", "MECHANISM")
RULES = "s10-optimization-rules-v1"  # named by every START of this rule set; a START without it follows the predecessor's
RULES_V2 = "s10-optimization-rules-v2"  # evidence-directed search; named only by a START of a version 2 pilot
RULES_V3 = "s10-optimization-rules-v3"  # the same evidence rules with a research profile; named only by a START of a version 3 pilot
RULES_V4 = "s10-optimization-rules-v4"  # rule set 3 plus mechanism studies, expected information and answers of every role; only from a version 4 pilot
RULES_V5 = "s10-optimization-rules-v5"  # rule set 4 plus recorded versions of its research choices; only from a version 5 pilot
RULES_V6 = "s10-optimization-rules-v6"  # rule set 5 plus sealed evidence, the second policy and a recorded budget; only from a version 6 pilot
RULE_ORDER = (None, RULES, RULES_V2, RULES_V3, RULES_V4, RULES_V5, RULES_V6)  # a state root only moves forward in this order
ADAPTING_RULES = (RULES_V5, RULES_V6)  # record versions of their research choices
MECHANISM_RULES = (RULES_V4, *ADAPTING_RULES)  # study mechanisms, choose by expected information and let every asked role answer
PROFILED_RULES = (RULES_V3, *MECHANISM_RULES)  # read the owner's research profile
TYPED_RULES = (RULES_V2, *PROFILED_RULES)  # read the typed hypotheses of verified specialist sets
HANDOFF_SCHEMA = "s10-research-handoff-v1"
HANDOFF_SCHEMA_V2 = "s10-research-handoff-v2"
INBOX_SCHEMA = "s10-research-learning-inbox-v1"
LEDGER_SCHEMA = "s10-research-ledger-v1"
IMPROVEMENT_SCHEMA = "s10-research-improvement-v1"
CHOICES_SCHEMA = "s10-research-choices-v1"

PILOT_KEYS = frozenset({"schema_id", "pilot_id", "release_sha", "valid_from", "valid_until", "interval_seconds",
                        "max_starts", "cycle_budget_seconds", "disk_floor_bytes", "memory_floor_bytes",
                        "registry_path", "sources", "sealed_paths", "lanes", "specialist_sets"})
PILOT_PROFILES = {PILOT_SCHEMA: set(), PILOT_SCHEMA_V2: {"resource_profile"}, PILOT_SCHEMA_V3: {"resource_profile", "research_profile"},
                  PILOT_SCHEMA_V4: {"resource_profile", "research_profile"}, PILOT_SCHEMA_V5: {"resource_profile", "research_profile", "adaptation_profile"},
                  PILOT_SCHEMA_V6: {"resource_profile", "research_profile", "adaptation_profile", "evidence_profile"}}
RESOURCE_SCHEMA = "s10-resource-profile-v1"
HOST_FLOORS = {"C16G": (6, 15000 * 1024 * 1024)}  # CPUs, total memory in bytes; a 16 GB host reports a little less than 16384 MiB
STUDY_WORKERS = (3, 4, 5)
SOURCE_KEYS = frozenset({"source_id", "directory", "source_json_sha256", "manifest_sha256"})
SET_KEYS = frozenset({"set_id", "set_sha256", "batch_dir", "registry"})

MAX_VALIDITY_SECONDS = 72 * 3600
INTERVAL_SECONDS = 3 * 3600
MAX_STARTS = 24
MAX_CYCLE_SECONDS = 5400
MIN_CYCLE_SECONDS = 60
MAX_SOURCES = 16
MAX_SETS = 8

# Code-fixed sealed tokens: a pilot record may add tokens, never remove these.
SEALED_FIXED = ("data-03", "data03", "data_03", "evaluation", "challenge", "2026-11-20", "2026-11-21", "2026-11-22")
# Roots the service can never see (unit InaccessiblePaths); a record naming them is refused.
INACCESSIBLE_ROOTS = ("/var/lib/polymarket/controlled_research", "/var/lib/polymarket/backups",
                      "/var/lib/polymarket/restore_drills", "/var/lib/polymarket/execution_host")

LANE_HF = "HF_L2_DEV_STUDY"
LANE_INTAKE = "SPECIALIST_INTAKE"
LANE_MECHANISM = "MECHANISM_STUDY"
LANES = (LANE_HF, LANE_INTAKE)
LANES_V4 = (*LANES, LANE_MECHANISM)
MECHANISM_METRIC = "one_sided_block_bootstrap_lower_bound_of_net_usdc_per_intended_share"

OUTCOMES = ("NOT_TESTABLE", "INCONCLUSIVE", "REJECTED", "PROMISING_RESEARCH_ONLY")

# The HF-L2 family opened by the adopted EXECUTION_UNECONOMIC finding (closed grid, rejected point excluded).
HF_SOURCE_ID = "hf_l2_16f1ba8d"
HF_LANE_KEY = "hf"
HF_THRESHOLDS = ("0.3", "0.5", "0.7", "0.9")
HF_HORIZONS = (10, 30, 60, 120)
HF_REJECTED = ("0.5", 30)
HF_DATES = RO.DATES  # one place names the cohort
HF_METRIC = "bonferroni_clustered_signed_markout_then_gross_100usdc_after_0.01_adverse"
HF_FAMILY_SIZE = len(HF_THRESHOLDS) * len(HF_HORIZONS) - 1

# S10-CAP-PROFIT-ALIGNED-RECURSIVE-RESEARCH-01: the closed successor table (one row) and its exploratory label.
# 2026-11-19 is an internal forward split of already used data, never independent validation.
EXPLORATORY = "EXPLORATORY_DEVELOPMENT_ONLY"
FORWARD_SPLIT = RO.DATES[1]
SUCCESSOR_PREFIX = "successor:"
SUCCESSOR = {"after": "EXECUTION_UNECONOMIC", "max_spread": "0.01",
             "hypothesis": "imbalance pays only when the quoted spread is one tick",
             "mechanism": "the spread is the main measured cost",
             "falsifier": "the net mean after adverse sensitivity is not above zero on the internal forward split"}
STUDY_SECONDS = 1896  # measured once on the frozen 96-file source; a constant, so ranking never depends on host load
REGRESSION_TESTS = ("tests/deployment/test_research_cycle.py::test_recursive_two_cycle_learning",
                    "tests/deployment/test_research_cycle.py::test_bounded_improvement_lineage")

REGRESSION_TESTS_V3 = ("tests/deployment/test_research_cycle.py::test_matched_evidence_qualification",
                       "tests/deployment/test_research_cycle.py::test_closed_learning_loop")
HURDLE = 0.01  # USDC per share: the lower bound of the paired gross must be strictly above it
PERSISTENT_PREFIX = "persistent:"
JOINT_MODE = "joint_arms"
JOINT_METRIC = "aligned_usdc_per_intended_100_usdc_decision_against_parent_and_no_trade"
JOINT_KEYS = frozenset({"mode", "mechanism", "lever", "parent_trial_id", "dates", "arms"})
TRIAL_V3_KEYS = frozenset({"schema_id", "kind", "card_id", "family", "lane", "trial_ordinal", "parameters", "metric", "family_size", "sources",
                           "holdout", "pilot_id", "budget_seconds", "created_at", "mission_sha256"})
EXTRA_TRIAL_KEYS = {"JOINT": {"evidence_label", "falsifier", "allocation"}, "MECHANISM": {"evidence_label", "falsifier", "after_hour", "observations_sha256"}}
OUTCOME_V3_KEYS = frozenset({"kind", "trial_id", "outcome", "reasons", "receipt_sha256", "paired_sha256", "joint_sha256", "cost", "reconciled", "at",
                             "economics", "economics_code", "comparison", "allocation_sha256"})
DIGESTS = ("receipt_sha256", "paired_sha256", "joint_sha256")
UNREPORTED = ("ACQUISITION_PLAN_MISSING", "TIMEOUT", "RESOURCE_EXHAUSTED", "NATIVE_REFUSED", "INTERRUPTED", "REPORT_MISSING")
UNREADABLE = ("RECEIPT_INVALID", "RECEIPT_MISMATCH")

# Adopted DATA_INSUFFICIENT findings: blocked until a native lane and the named input exist.
ADOPTED_PREREQUISITES = {
    "weather": "SEALED_DATA03_NOT_READABLE_AND_DATA02_DEVELOPMENT_ONLY",
    "wallet": "MATCHED_ONCHAIN_SAMPLE_AND_NATIVE_EVALUATOR_REQUIRED",
    "basket": "VERIFIED_FEE_FACTS_AND_NATIVE_EVALUATOR_REQUIRED",
    "football": "JOIN_COVERAGE_AND_NATIVE_EVALUATOR_REQUIRED",
}

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_ABS = re.compile(r"^/[A-Za-z0-9_./-]{1,250}$")


def utc_ns(text: object) -> int:
    _require(isinstance(text, str) and _UTC.fullmatch(text) is not None, "PILOT_RECORD_INVALID")
    try:
        moment = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise CycleStop("PILOT_RECORD_INVALID") from None
    return int(moment.timestamp()) * 1_000_000_000


def ns_utc(ns: int) -> str:
    return datetime.fromtimestamp(ns // 1_000_000_000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _int(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def _clean_path(value: object) -> bool:
    return isinstance(value, str) and _ABS.fullmatch(value) is not None and "/../" not in value + "/" \
        and "/./" not in value + "/" and "//" not in value


def sealed_hit(path_text: str, sealed: tuple[str, ...]) -> bool:
    lowered = [part.lower() for part in path_text.replace("\\", "/").split("/") if part]
    return any(token in part for part in lowered for token in sealed)


def _inaccessible(path_text: str) -> bool:
    return any(path_text == root or path_text.startswith(root + "/") for root in INACCESSIBLE_ROOTS)


# ------------------------------------------------------------------ owner pilot record

def check_resource_profile(value: object) -> dict:
    """Closed. It selects only how many processes one study uses; no result, identity or budget depends on it."""
    _require(type(value) is dict and set(value) == {"schema_id", "host_class", "study_workers"} and value["schema_id"] == RESOURCE_SCHEMA
             and type(value["host_class"]) is str and value["host_class"] in HOST_FLOORS
             and type(value["study_workers"]) is int and value["study_workers"] in STUDY_WORKERS, "PILOT_RECORD_INVALID")
    return value


def study_workers(pilot: dict) -> int:
    return pilot["resource_profile"]["study_workers"] if "resource_profile" in pilot else 3


def check_host(pilot: dict, cpus: object, memory_bytes: object) -> None:
    """A version 2 or 3 pilot runs only on a host that shows the capacity of its class; an unreadable fact refuses."""
    if "resource_profile" in pilot:
        floor = HOST_FLOORS[pilot["resource_profile"]["host_class"]]
        _require(type(cpus) is int and type(memory_bytes) is int and cpus >= floor[0] and memory_bytes >= floor[1], "HOST_PROFILE_NOT_VERIFIED")


def pilot_rules(pilot: dict, older: str | None) -> str | None:
    return {PILOT_SCHEMA_V2: RULES_V2, PILOT_SCHEMA_V3: RULES_V3, PILOT_SCHEMA_V4: RULES_V4, PILOT_SCHEMA_V5: RULES_V5, PILOT_SCHEMA_V6: RULES_V6}.get(pilot["schema_id"], older)


def start_profiles(pilot: dict) -> dict:
    """What a START records beside its rules: the owner's resource, research and adaptation profiles, where the pilot has them."""
    budget = {"budget": {k: pilot[k] for k in BUDGET_KEYS}} if pilot["schema_id"] == PILOT_SCHEMA_V6 else {}
    return {k: pilot[k] for k in ("resource_profile", "research_profile", "adaptation_profile") if k in pilot} | budget


def validate_pilot(raw: bytes) -> dict:
    """Schema only; time, trust, release and budget are checked by the caller with the returned record."""
    try:
        record = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise CycleStop("PILOT_RECORD_INVALID") from None
    schema = record.get("schema_id") if type(record) is dict else None
    _require(type(schema) is str and schema in PILOT_PROFILES and set(record) == PILOT_KEYS | PILOT_PROFILES[schema], "PILOT_RECORD_INVALID")
    if "resource_profile" in record:
        check_resource_profile(record["resource_profile"])
    if "research_profile" in record:
        CAL.check_selection(record["research_profile"])
    if "adaptation_profile" in record:
        RA.check_profile(record["adaptation_profile"])
        _require((record["adaptation_profile"]["schema_id"] == RA.PROFILE_SCHEMA_V2) == (schema == PILOT_SCHEMA_V6), "PILOT_RECORD_INVALID")
    if "evidence_profile" in record:
        check_evidence_profile(record["evidence_profile"], record["sealed_paths"])
    _require(isinstance(record["pilot_id"], str) and _SAFE_ID.fullmatch(record["pilot_id"]) is not None
             and isinstance(record["release_sha"], str) and _HEX40.fullmatch(record["release_sha"]) is not None,
             "PILOT_RECORD_INVALID")
    start, end = utc_ns(record["valid_from"]), utc_ns(record["valid_until"])
    _require(0 < end - start <= MAX_VALIDITY_SECONDS * 1_000_000_000, "PILOT_RECORD_INVALID")
    _require(record["interval_seconds"] == INTERVAL_SECONDS and type(record["interval_seconds"]) is int
             and _int(record["max_starts"], 1, MAX_STARTS)
             and _int(record["cycle_budget_seconds"], MIN_CYCLE_SECONDS, MAX_CYCLE_SECONDS)
             and _int(record["disk_floor_bytes"], 0, 1 << 50) and _int(record["memory_floor_bytes"], 0, 1 << 45),
             "PILOT_RECORD_INVALID")
    sealed = record["sealed_paths"]
    _require(type(sealed) is list and len(sealed) <= 64 and all(
        isinstance(s, str) and 3 <= len(s) <= 64 and s == s.lower() and "/" not in s for s in sealed)
        and set(SEALED_FIXED) <= set(sealed), "PILOT_RECORD_INVALID")
    tokens = tuple(sealed)
    _require(_clean_path(record["registry_path"]) and not sealed_hit(record["registry_path"], tokens)
             and not _inaccessible(record["registry_path"]), "PILOT_RECORD_INVALID")
    lanes = record["lanes"]
    _require(type(lanes) is list and len(set(lanes)) == len(lanes) and set(lanes) <= set(LANES_V4 if schema in (PILOT_SCHEMA_V4, PILOT_SCHEMA_V5, PILOT_SCHEMA_V6) else LANES), "PILOT_RECORD_INVALID")
    sources = record["sources"]
    _require(type(sources) is list and len(sources) <= MAX_SOURCES, "PILOT_RECORD_INVALID")
    for source in sources:
        _require(type(source) is dict and set(source) == SOURCE_KEYS
                 and isinstance(source["source_id"], str) and _SAFE_ID.fullmatch(source["source_id"]) is not None
                 and _clean_path(source["directory"]) and not sealed_hit(source["directory"], tokens)
                 and not _inaccessible(source["directory"])
                 and all(isinstance(source[k], str) and _HEX64.fullmatch(source[k]) is not None
                         for k in ("source_json_sha256", "manifest_sha256")), "PILOT_RECORD_INVALID")
    _require(len({s["source_id"] for s in sources}) == len(sources)
             and len({s["directory"] for s in sources}) == len(sources), "PILOT_RECORD_INVALID")
    sets = record["specialist_sets"]
    _require(type(sets) is list and len(sets) <= MAX_SETS, "PILOT_RECORD_INVALID")
    for entry in sets:
        _require(type(entry) is dict and set(entry) == SET_KEYS
                 and isinstance(entry["set_id"], str) and _SAFE_ID.fullmatch(entry["set_id"]) is not None
                 and isinstance(entry["set_sha256"], str) and _HEX64.fullmatch(entry["set_sha256"]) is not None
                 and all(_clean_path(entry[k]) and not _inaccessible(entry[k]) and not sealed_hit(entry[k], tokens)
                         for k in ("batch_dir", "registry")), "PILOT_RECORD_INVALID")
    _require(len({s["set_id"] for s in sets}) == len(sets), "PILOT_RECORD_INVALID")
    _require(not sets or LANE_INTAKE in lanes, "PILOT_RECORD_INVALID")
    return record


EVIDENCE_SCHEMA, PAPER_KEYS = "s10-evidence-profile-v1", {"plan", "plan_sha256", "candidates", "market_truth_store", "max_decisions"}
BUDGET_KEYS = ("max_starts", "valid_from", "valid_until")
MAX_RECEIPTS, MAX_IDEAS = 16, 400  # of one tick


def check_evidence_profile(value: object, sealed: object) -> dict:
    """Where the tick finds the sealed receipts of the source broker and, or not, the frozen plan of the paper programme. The
    tick reads both without a network; a sealed holdout can stand in neither path."""
    _require(type(value) is dict and set(value) == {"schema_id", "receipt_store", "paper"} and value["schema_id"] == EVIDENCE_SCHEMA and type(sealed) is list
             and all(type(s) is str for s in sealed), "PILOT_RECORD_INVALID")
    paper = value["paper"]
    _require(paper is None or type(paper) is dict and set(paper) == PAPER_KEYS and type(paper["plan_sha256"]) is str and _HEX64.fullmatch(paper["plan_sha256"]) is not None
             and _int(paper["max_decisions"], 1, 200), "PILOT_RECORD_INVALID")
    paths = [value["receipt_store"], *([] if paper is None else [paper[k] for k in ("plan", "candidates", "market_truth_store")])]
    _require(all(p is None or _clean_path(p) and not _inaccessible(p) and not sealed_hit(p, tuple(sealed)) for p in paths[:1])
             and all(_clean_path(p) and not _inaccessible(p) and not sealed_hit(p, tuple(sealed)) for p in paths[1:]), "PILOT_RECORD_INVALID")
    return value


def pilot_window(record: dict, now_ns: int) -> str | None:
    """None inside the window; otherwise the closed blocking code."""
    if now_ns < utc_ns(record["valid_from"]):
        return "PILOT_NOT_YET_VALID"
    if now_ns >= utc_ns(record["valid_until"]):
        return "PILOT_EXPIRED"
    return None


def deadline_ns(record: dict, now_ns: int) -> int:
    return min(now_ns + record["cycle_budget_seconds"] * 1_000_000_000, utc_ns(record["valid_until"]))


# ------------------------------------------------------------------ chained ledger

GENESIS = "0" * 64
ENTRY_KINDS = ("START", "END", "BLOCKED", "STOPPED", "PAUSED", "INTERRUPTED", "TRIAL", "OUTCOME", "ADAPTATION", "EVIDENCE")


def ledger_line(previous_line: bytes | None, ordinal: int, entry: dict) -> bytes:
    _require(type(entry) is dict and entry.get("kind") in ENTRY_KINDS, "LEDGER_ENTRY_INVALID")
    prev = GENESIS if previous_line is None else sha(previous_line)
    return canonical({"schema_id": LEDGER_SCHEMA, "ordinal": ordinal, "prev": prev, "entry": entry})


def replay_ledger(data: bytes) -> tuple[list[dict], bytes | None]:
    """Every line canonical, ordinals 0..n-1, each chained to the previous line's digest. Returns entries and last line."""
    if not data:
        return [], None
    _require(data.endswith(b"\n"), "LEDGER_INVALID")
    entries, previous = [], None
    for ordinal, line in enumerate(data[:-1].split(b"\n")):
        try:
            item = json.loads(line.decode("ascii"))
        except (UnicodeDecodeError, ValueError):
            raise CycleStop("LEDGER_INVALID") from None
        _require(type(item) is dict and set(item) == {"schema_id", "ordinal", "prev", "entry"}
                 and item["schema_id"] == LEDGER_SCHEMA and item["ordinal"] == ordinal
                 and type(item["ordinal"]) is int and canonical(item) == line
                 and item["prev"] == (GENESIS if previous is None else sha(previous))
                 and type(item["entry"]) is dict and item["entry"].get("kind") in ENTRY_KINDS, "LEDGER_INVALID")
        entries.append(dict(item["entry"], ordinal=ordinal))
        previous = line
    return entries, previous


def fold(entries: list[dict]) -> dict:
    """Ledger state; any structural contradiction is LEDGER_INVALID."""
    state = {"pilots": {}, "open_start": None, "trials": {}, "outcomes": {}, "families": {}, "last_attempt": {},
             "last_family": None, "ingested_sets": set(), "proposals": [], "last_outcome": None, "starts_total": 0,
             "trial_of_start": {}, "studies": 0, "exploratory": 0, "rules": None, "pilot_id": None, "admitted": {}, "claims": {},
             "joint": {}, "challengers": {}, "first_studies": set(), "exposures": 0, "selection": None, "verdicts": [], "exchange": [], "mechanisms": [], "as_of": None,
             "adapting": {}, "jobs": [], "learning": [], "ended_starts": [], "budgets": {}, "evidence": [], "ideas": {}, "paper": None, "unpaused": None, "evidence_of_start": None}
    for e in entries:
        kind, before = e["kind"], state["as_of"]
        _paused(state, e)
        state["as_of"] = e.get("at", state["as_of"])
        if kind == "START":
            _require(state["open_start"] is None, "LEDGER_INVALID")
            pilot = state["pilots"].setdefault(e["pilot_id"], {"sha256": e["pilot_sha256"], "starts": 0})
            _require(pilot["sha256"] == e["pilot_sha256"], "LEDGER_INVALID")
            pilot["starts"] += 1
            state["starts_total"] += 1
            state["open_start"] = e["ordinal"]
            _require(e.get("rules") in RULE_ORDER and RULE_ORDER.index(e.get("rules")) >= RULE_ORDER.index(state["rules"])
                     and ("resource_profile" in e) == (e.get("rules") in TYPED_RULES) and ("research_profile" in e) == (e.get("rules") in PROFILED_RULES)
                     and ("adaptation_profile" in e) == (e.get("rules") in ADAPTING_RULES) and ("budget" in e) == (e.get("rules") == RULES_V6), "LEDGER_INVALID")
            try:
                if "resource_profile" in e:
                    check_resource_profile(e["resource_profile"])
                if "research_profile" in e:
                    CAL.check_selection(e["research_profile"])
                if "adaptation_profile" in e:
                    state["adapting"][e["pilot_id"]] = RA.check_profile(e["adaptation_profile"]), e["resource_profile"]["study_workers"]
                    _require((e["adaptation_profile"]["schema_id"] == RA.PROFILE_SCHEMA_V2) == (e["rules"] == RULES_V6), "LEDGER_INVALID")
                if "budget" in e:
                    _budget(state, e)
            except CycleStop:
                raise CycleStop("LEDGER_INVALID") from None
            state["rules"], state["pilot_id"], state["selection"] = e.get("rules"), e["pilot_id"], e.get("research_profile")
        elif kind in ("END", "INTERRUPTED"):
            _require(state["open_start"] == e.get("start_ordinal"), "LEDGER_INVALID")
            state["open_start"] = None
            state["admitted"] = e.get("admitted", state["admitted"])
            if kind == "END":
                state["ended_starts"].append({"ordinal": e["start_ordinal"], "sources": e.get("sources", {})})
        elif kind == "ADAPTATION":
            _adapted(state, e, before)
        elif kind == "EVIDENCE":
            _evidence(state, e, before)
        elif kind == "TRIAL":
            _require(state["open_start"] is not None and e["trial_id"] not in state["trials"]
                     and state["open_start"] not in state["trial_of_start"], "LEDGER_INVALID")
            _require((e["trial"].get("schema_id") == TRIAL_SCHEMA_V3) == (state["rules"] is not None), "LEDGER_INVALID")
            if state["rules"] is not None:
                _claim_v3(state, e)
            elif e["trial"]["lane"] == LANE_HF:
                successor = "max_spread" in e["trial"]["parameters"]
                expected = (EXPLORATORY, allocation(state), [FORWARD_SPLIT]) if successor else (None, None, None)
                _require((e["trial"].get("evidence_label"), e["trial"].get("allocation"),
                          e["trial"]["parameters"]["dates"] if successor else None) == expected, "LEDGER_INVALID")
                state["studies"] += 1
                state["exploratory"] += successor
                state["claims"].setdefault(RO.intent_id(RO.recorded_point(e["trial"]["parameters"])), {"measured": False, "trial_id": e["trial_id"]})
            state["trials"][e["trial_id"]] = e
            state["trial_of_start"][state["open_start"]] = e["trial_id"]
        elif kind == "OUTCOME":
            trial = state["trials"].get(e["trial_id"])
            _require(trial is not None and e["trial_id"] not in state["outcomes"] and e.get("outcome") in OUTCOMES,
                     "LEDGER_INVALID")
            if trial["trial"].get("schema_id") == TRIAL_SCHEMA_V3:
                _check_outcome_v3(trial["trial"], e, state["rules"])
            state["outcomes"][e["trial_id"]] = e
            if "calibration" in trial and trial["trial"]["lane"] == LANE_HF:
                state["verdicts"].append(CAL.verdict(e))
            if e.get("mechanism_result") is not None:
                state["mechanisms"].append({"trial_id": e["trial_id"], "profile": trial["calibration"]["level"], **e["mechanism_result"]})
            _measured(state, trial["trial"], e)
            card = trial["trial"]["card_id"]
            family = trial["trial"]["family"]
            state["families"][family] = state["families"].get(family, 0) + 1
            state["last_attempt"][card] = e["ordinal"]
            state["last_family"] = family
            state["last_outcome"] = {"trial_id": e["trial_id"], "outcome": e["outcome"], "reasons": e["reasons"]}
            if trial["trial"]["lane"] == LANE_INTAKE:
                state["ingested_sets"].add(trial["trial"]["parameters"]["set_id"])
                state["proposals"].extend(e.get("proposals", []))
                if e.get("exchange"):
                    state["exchange"].append({"set_id": trial["trial"]["parameters"]["set_id"], "at_ns": utc_ns(e["at"]), "rows": e["exchange"]})
                if e.get("role_learning"):
                    state["learning"].append({"set_id": trial["trial"]["parameters"]["set_id"], "ordinal": e["ordinal"], "at": e["at"], **e["role_learning"]})
    return state


def _budget(state: dict, e: dict) -> None:
    """A START of rule set 6 names the starts and the time its owner allowed, so the ledger alone shows a start beyond them."""
    b = e["budget"]
    _require(type(b) is dict and set(b) == set(BUDGET_KEYS) and _int(b["max_starts"], 1, MAX_STARTS) and state["budgets"].setdefault(e["pilot_id"], b) == b
             and state["pilots"][e["pilot_id"]]["starts"] <= b["max_starts"] and utc_ns(b["valid_from"]) <= utc_ns(e["at"]) < utc_ns(b["valid_until"]), "LEDGER_INVALID")


def _outside(state: dict, e: dict) -> None:
    """Learning of rule set 6 outside a start: every start of this very pilot is used, its time still runs, and the entry of
    the same moment that says so has to follow."""
    b = state["budgets"].get(e["pilot_id"])
    _require(b is not None and state["pilots"][e["pilot_id"]]["starts"] == b["max_starts"] and utc_ns(b["valid_from"]) <= utc_ns(e["at"]) < utc_ns(b["valid_until"]), "LEDGER_INVALID")
    state["unpaused"] = {"pilot_id": e["pilot_id"], "at": e["at"]}


def _paused(state: dict, e: dict) -> None:
    held = state["unpaused"]
    if held is None or e["kind"] == "ADAPTATION" and {k: e.get(k) for k in held} == held:
        return
    # A crash between the two leaves the second one out; the next entry is then a later one of the same ledger.
    _require(e["kind"] == "PAUSED" and e.get("code") == "STARTS_EXHAUSTED" and {k: e.get(k) for k in held} == held or e.get("at", "") > held["at"], "LEDGER_INVALID")
    state["unpaused"] = None


IDEA_KEYS = {"case", "theme", "programme", "probability", "selected", "label", "net", "cost", "said"}
PAPER_FACTS = {"plan_sha256", "ledger_head", "snapshot_id", "decisions", "entries", "explore_entries", "explore_share", "shortfall", "net", "ideas"}


def check_paper(value: object) -> dict:
    """What one verified report of the paper programme says: its counts, its simulated net and one row for each idea."""
    _require(type(value) is dict and set(value) == PAPER_FACTS and all(type(value[k]) is str and value[k] for k in ("plan_sha256", "ledger_head", "snapshot_id"))
             and all(type(value[k]) is int and value[k] >= 0 for k in ("decisions", "entries", "explore_entries", "shortfall")) and value["explore_entries"] <= value["entries"]
             and type(value["net"]) is dict and set(value["net"]) == {"STANDARD", "EXPLORE"} and type(value["ideas"]) is list and len(value["ideas"]) <= MAX_IDEAS, "PAPER_EVIDENCE_INVALID")
    for i in value["ideas"]:
        _require(type(i) is dict and set(i) == IDEA_KEYS and all(type(i[k]) is str and 0 < len(i[k]) <= 200 for k in ("case", "theme")) and i["programme"] in ("STANDARD", "EXPLORE")
                 and type(i["probability"]) is float and 0 <= i["probability"] <= 1 and type(i["selected"]) is bool and (i["label"] is None or type(i["label"]) is bool or i["label"] == "CENSORED")
                 and (i["net"] is None or type(i["net"]) is str) and (i["cost"] is None or type(i["cost"]) is float) and type(i["said"]) is list and all(type(s) is dict and set(s) == {"role", "prediction"} and FB.prediction_ok(s["role"], s["prediction"]) for s in i["said"]), "PAPER_EVIDENCE_INVALID")
    _require(len({i["case"] for i in value["ideas"]}) == len(value["ideas"]), "PAPER_EVIDENCE_INVALID")
    return value


def _evidence(state: dict, e: dict, before: str | None) -> None:
    """Sealed evidence that one tick took in. A receipt counts once. The end of an idea, once known, never becomes another one."""
    try:
        utc_ns(e["at"])
        _require(state["rules"] == RULES_V6 and e["pilot_id"] == state["pilot_id"] and set(e) == {"kind", "pilot_id", "at", "receipts", "paper", "ordinal"}, "LEDGER_INVALID")
        if state["open_start"] is None:
            _require(e["at"] >= before, "LEDGER_INVALID")
            _outside(state, e)
        else:
            _require(e["ordinal"] == state["open_start"] + 1 and e["at"] == before, "LEDGER_INVALID")
            state["evidence_of_start"] = state["open_start"]
        known = {r["receipt_id"] for r in state["evidence"]}
        _require(type(e["receipts"]) is list and len(e["receipts"]) <= MAX_RECEIPTS and (e["receipts"] or e["paper"] is not None), "LEDGER_INVALID")
        for r in e["receipts"]:
            _require(set(r) == {"receipt_id", "topic", "role", "known_since", "reads", "rivals", "fields", "candidates"} and r["receipt_id"] not in known and r["known_since"] <= e["at"]
                     and all(set(x) == {"source_id", "ok"} and type(x["ok"]) is bool and SB.card(x["source_id"]) for x in r["reads"]) and type(r["rivals"]) is list and all(map(SB.card, r["rivals"])) and set(r["fields"].values()) <= set(SB.FIELD_STATES), "LEDGER_INVALID")
            known.add(r["receipt_id"])
            state["evidence"].append({**r, "ordinal": e["ordinal"]})
        if e["paper"] is not None:
            for i in check_paper(e["paper"])["ideas"]:
                case = f"{e['paper']['plan_sha256'][:16]}:{i['case']}"
                held = state["ideas"].get(case)
                same = held is None or {k: held[k] for k in ("theme", "programme", "probability", "said")} == {k: i[k] for k in ("theme", "programme", "probability", "said")}
                _require(same and (held is None or held["label"] is None or held["label"] == i["label"]), "LEDGER_INVALID")
                state["ideas"][case] = {**i, "case": case, "ordinal": e["ordinal"] if held is None or held["label"] != i["label"] else held["ordinal"]}
            state["paper"] = {k: v for k, v in e["paper"].items() if k != "ideas"} | {"at": e["at"]}
    except (CycleStop, KeyError, TypeError, ValueError, AttributeError):
        raise CycleStop("LEDGER_INVALID") from None


def _adapted(state: dict, e: dict, before: str | None) -> None:
    """One recorded decision about a research choice. It is worked out again from the entries before it, so an entry that
    names another decision, version, figure, time or pilot is no entry of this ledger."""
    try:
        utc_ns(e["at"])
        inside = state["open_start"] is not None
        place = 2 if inside and state["evidence_of_start"] == state["open_start"] else 1
        _require(state["rules"] in ADAPTING_RULES and e["pilot_id"] in state["adapting"]
                 and (e["pilot_id"] == state["pilot_id"] and e["ordinal"] == state["open_start"] + place and e["at"] == before if inside else e["at"] >= before), "LEDGER_INVALID")
        if state["rules"] == RULES_V6 and not inside:
            _outside(state, e)
        _require(canonical({k: v for k, v in e.items() if k != "ordinal"}) == canonical(RA.due(adaptation_view(state, e["pilot_id"]), e["at"])), "LEDGER_INVALID")  # as bytes, because 4 equals 4.0 in Python
    except (CycleStop, KeyError, TypeError, ValueError):
        raise CycleStop("LEDGER_INVALID") from None
    state["jobs"].append(e)


def adaptation_view(state: dict, pilot_id: str | None = None, pilot: dict | None = None) -> dict:
    """The plain rows that the learning loop reads. ``pilot``: the owner record itself, before its first start is recorded."""
    pilot_id = pilot_id or state["pilot_id"]
    profile, workers = (pilot.get("adaptation_profile"), study_workers(pilot)) if pilot is not None else state["adapting"].get(pilot_id, (None, None))
    finished = []
    for o in sorted(state["outcomes"].values(), key=lambda o: o["ordinal"]):
        trial = state["trials"][o["trial_id"]]["trial"]
        if trial["lane"] != LANE_INTAKE:
            finished.append({"trial_id": o["trial_id"], "ordinal": o["ordinal"], "pilot_id": trial.get("pilot_id"), "imbalance": trial["lane"] == LANE_HF,
                             "mechanism": trial["parameters"].get("mechanism", RO.PLAIN), "reason": o["reasons"][0], "readable": o["reasons"][0] not in (*UNREPORTED, *UNREADABLE)})
    return {"pilot_id": pilot_id, "profile": profile, "workers": workers, "jobs": state["jobs"], "mechanisms": state["mechanisms"], "finished": finished, "sets": state["learning"],
            "evidence": state["evidence"], "ideas": sorted(state["ideas"].values(), key=lambda i: (i["ordinal"], i["case"]))}


def adapts(state: dict, target: str) -> bool:
    """Whether the owner of the present pilot lets this choice adapt; a choice left out behaves as in rule set 4."""
    return state["rules"] in ADAPTING_RULES and target in state["adapting"][state["pilot_id"]][0]["targets"]


def workers_in_use(state: dict, pilot: dict) -> int:
    """How many processes the next study uses: the owner's number, or fewer after a study ran out of resources."""
    return RA.in_use(adaptation_view(state, pilot["pilot_id"], pilot), RA.WORKERS)


def after_hour(state: dict, mechanism: str) -> int:
    """Where the last recorded study of this mechanism ended; hours before it were read already."""
    return max((m["period_hours"][1] for m in state["mechanisms"] if m["mechanism"] == mechanism), default=0)


def mechanism_parameters(mechanism: str, state: dict) -> dict:
    """The identity of one mechanism study: its closed points and the exact source. Only another source is another study."""
    return {"mechanism": mechanism, "points_sha256": ME.points_sha256(mechanism), "source_sha256": state["admitted"].get(ME.SOURCES[mechanism])}


def _claim_v3(state: dict, entry: dict) -> None:
    """A version 3 trial claims all its new intents at once, inside the recorded limits; nothing gives one back."""
    trial, claims = entry["trial"], state["claims"]
    try:
        kind, p = trial["kind"], trial["parameters"]
        _require(kind in KINDS and set(trial) == TRIAL_V3_KEYS | EXTRA_TRIAL_KEYS.get(kind, set())
                 and trial["lane"] == {"INTAKE": LANE_INTAKE, "MECHANISM": LANE_MECHANISM}.get(kind, LANE_HF) and trial["pilot_id"] == state["pilot_id"]
                 and type(entry["admitted"]) is dict, "LEDGER_INVALID")
        state["admitted"] = entry["admitted"]
        _require(entry.get("calibration") == calibration(state), "LEDGER_INVALID")
        limits = CAL.profile(entry["calibration"]["level"]) if state["rules"] in PROFILED_RULES else CAL.PROFILES[0]
        if kind == "INTAKE":
            return
        if kind == "MECHANISM":
            m = p["mechanism"]
            _require(state["rules"] in MECHANISM_RULES and p == mechanism_parameters(m, state) and trial["sources"] == {ME.SOURCES[m]: entry["admitted"][ME.SOURCES[m]]}
                     and (trial["observations_sha256"] is None or type(trial["observations_sha256"]) is str and _HEX64.fullmatch(trial["observations_sha256"]) is not None)
                     and trial["after_hour"] == after_hour(state, m) and trial["evidence_label"] == EXPLORATORY and trial["falsifier"] == RO.BY_MECHANISM[m]["falsifier"], "LEDGER_INVALID")
            state["studies"] += 1
            return
        _require(trial["sources"] == {HF_SOURCE_ID: entry["admitted"][HF_SOURCE_ID]} and p["dates"] == list(HF_DATES), "LEDGER_INVALID")
        new = [RO.intent_id(RO.recorded_point(p))] if kind == "ORDINARY" else []
        if kind == "ORDINARY":
            _require(set(p) == {"threshold", "horizon_seconds", "dates", "mode"} and p["mode"] == "taker_markout"
                     and RO.legal(RO.recorded_point(p)) and new[0] not in claims, "LEDGER_INVALID")
        else:
            arms, mechanism, first = RO.check_claims(p["arms"]), p["mechanism"], p["lever"] == "FIRST_MECHANISM_STUDY"
            new = [a["intent_id"] for a in arms if a["claim"] == "NEW"]
            _require(set(p) == JOINT_KEYS and p["mode"] == JOINT_MODE and mechanism == RO.MECHANISM[arms[0]["persistence"]]
                     and p["parent_trial_id"] in state["outcomes"] and all((a["intent_id"] in claims) == (a["claim"] == "COMPARATOR") for a in arms)
                     and all(claims[a["intent_id"]]["measured"] for a in arms if a["claim"] == "COMPARATOR"), "LEDGER_INVALID")
            _require(state["joint"].get(trial["pilot_id"], 0) < limits["joint_per_pilot"] and RO.probes(arms) <= limits["probes_per_study"] and (
                mechanism == RO.PERSISTENT and mechanism not in state["first_studies"] if first
                else state["challengers"].get(mechanism, 0) < limits["challengers_per_mechanism"]), "LEDGER_INVALID")
            _require(trial["evidence_label"] == EXPLORATORY and trial["falsifier"] == joint_falsifier(mechanism)
                     and trial["allocation"] == joint_allocation(state, arms), "LEDGER_INVALID")
            lifted = arms[0]["claim"] != "NEW"
            _require(lifted == (p["lever"] == RO.PROMOTION) and not (lifted and claims[arms[0]["intent_id"]].get("compared"))
                     and (state["rules"] in PROFILED_RULES or not lifted), "LEDGER_INVALID")
            if lifted:
                claims[arms[0]["intent_id"]]["compared"] = True
            state["joint"][trial["pilot_id"]] = state["joint"].get(trial["pilot_id"], 0) + 1
            if first:
                state["first_studies"].add(mechanism)
            else:
                state["challengers"][mechanism] = state["challengers"].get(mechanism, 0) + 1
            state["exploratory"] += len(new)
            state["exposures"] += len(arms) - len(new)
        for intent in new:
            claims[intent] = {"measured": False, "trial_id": entry["trial_id"]}
        state["studies"] += 1
    except (CycleStop, KeyError, TypeError, AttributeError):
        raise CycleStop("LEDGER_INVALID") from None


HYPOTHESIS_STATUSES = ("PROPOSED", "ABSTAINED", "REFUSED", "NOT_COMPLETED", "NOT_APPLICABLE")  # of one plan in a version 2 batch receipt


INTAKE_KEYS = {RULES: set(), RULES_V2: {"hypotheses"}, RULES_V3: {"hypotheses", "exchange"}, RULES_V4: {"hypotheses", "exchange"},
               RULES_V5: {"hypotheses", "exchange", "role_learning"}, RULES_V6: {"hypotheses", "exchange", "role_learning"}}


def _check_counts(counts: object) -> None:
    """What became of every plan of an owner set, or None when no version 2 batch receipt was read."""
    _require(counts is None or type(counts) is dict and set(counts) == {"plans", *HYPOTHESIS_STATUSES}
             and all(type(v) is int and v >= 0 for v in counts.values()) and counts["plans"] == sum(counts[k] for k in HYPOTHESIS_STATUSES), "LEDGER_INVALID")


def _check_outcome_v3(trial: dict, e: dict, rules: str = RULES) -> None:
    """Closed outcome fields of a version 3 trial: nothing missing, nothing extra, no default is ever filled in."""
    kind = trial["kind"]
    _require(set(e) - {"ordinal"} == OUTCOME_V3_KEYS | ({"proposals"} | INTAKE_KEYS[rules] if kind == "INTAKE" else {"mechanism_result"} if kind == "MECHANISM" else set())
             and type(e["reasons"]) is list and e["reasons"] and all(type(x) is str and x for x in e["reasons"])
             and all(e[k] is None or (type(e[k]) is str and _HEX64.fullmatch(e[k]) is not None) for k in DIGESTS), "LEDGER_INVALID")
    _require(e["allocation_sha256"] == (sha(canonical(trial["allocation"])) if kind == "JOINT" else None), "LEDGER_INVALID")
    facts = e["economics"], e["comparison"]
    if kind == "INTAKE":
        _require(facts == (None, None) and e["economics_code"] is None and e["paired_sha256"] is e["joint_sha256"] is None, "LEDGER_INVALID")
        _check_counts(e.get("hypotheses"))
        try:
            if e.get("exchange") is not None:
                SD.check_exchange(e["exchange"])
            RA.check_learning(e.get("role_learning"))
        except CycleStop:
            raise CycleStop("LEDGER_INVALID") from None
        return
    if kind == "MECHANISM":
        found = e["mechanism_result"]
        _require(facts == (None, None) and e["economics_code"] is None and e["paired_sha256"] is e["joint_sha256"] is None
                 and (e["receipt_sha256"] is None) == (e["reasons"][0] in UNREPORTED), "LEDGER_INVALID")
        try:
            same = e["outcome"] == "INCONCLUSIVE" or e["reasons"][0] in UNREPORTED if found is None else (e["outcome"], e["reasons"]) == ME.outcome(ME.check_result(found, trial["parameters"]["mechanism"]))
        except CycleStop:
            same = False
        _require(same and (found is None or e["receipt_sha256"] is not None), "LEDGER_INVALID")
        return
    if e["receipt_sha256"] is None:
        _require(facts == (None, None) and e["paired_sha256"] is e["joint_sha256"] is None and e["economics_code"] == "STUDY_NOT_REPORTED"
                 and e["reasons"][0] in UNREPORTED and e["outcome"] in ("NOT_TESTABLE", "INCONCLUSIVE"), "LEDGER_INVALID")
        return
    _require((e["economics"] is None) == (type(e["economics_code"]) is str) and e["reasons"][0] not in UNREPORTED
             and (kind == "JOINT" or e["comparison"] is None and e["joint_sha256"] is None)
             and (kind != "JOINT" or (e["economics"] is None and e["outcome"] in ("NOT_TESTABLE", "INCONCLUSIVE") if e["comparison"] is None
                                      else e["economics_code"] in (None, *TOO_THIN)))
             and (e["outcome"] != "PROMISING_RESEARCH_ONLY" or kind == "ORDINARY" and e["economics"] is not None), "LEDGER_INVALID")


def _measured(state: dict, trial: dict, e: dict) -> None:
    """Which claimed intents now have matched evidence, so that they may return as comparators."""
    if trial["lane"] != LANE_HF:
        return
    if trial.get("kind") != "JOINT":
        own = RO.intent_id(RO.recorded_point(trial["parameters"])) if "threshold" in trial["parameters"] else None
        if own in state["claims"] and e.get("economics"):
            state["claims"][own]["measured"] = True
        return
    for arm in (e["comparison"] or {"arms": []})["arms"]:
        if arm["support"] is None and (arm["role"] != "CHALLENGER" or e["economics"]):
            state["claims"][arm["intent_id"]]["measured"] = True


# ------------------------------------------------------------------ sources

def parse_manifest(raw: bytes) -> dict[str, str]:
    files: dict[str, str] = {}
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise CycleStop("SOURCE_MANIFEST_INVALID") from None
    _require(text.endswith("\n"), "SOURCE_MANIFEST_INVALID")
    for line in text[:-1].split("\n"):
        digest, sep, name = line.partition("  ")
        _require(sep == "  " and _HEX64.fullmatch(digest) is not None and name and not name.startswith("/")
                 and ".." not in name.split("/") and name not in files, "SOURCE_MANIFEST_INVALID")
        files[name] = digest
    _require(bool(files), "SOURCE_MANIFEST_INVALID")
    return files


def payload_base(top_dirs: dict[str, list[str]], manifest: dict[str, str], present: set[str]) -> str:
    """The one payload root: the only top directory other than receipts, or its single child, under which the
    manifest names resolve. Everything else is refused."""
    tops = sorted(d for d in top_dirs if d != "receipts")
    _require(len(tops) == 1, "SOURCE_LAYOUT_INVALID")
    candidates = [tops[0]] + [f"{tops[0]}/{c}" for c in top_dirs[tops[0]]] if len(top_dirs[tops[0]]) == 1 else [tops[0]]
    for base in candidates:
        if all(f"{base}/{name}" in present for name in manifest):
            return base
    raise CycleStop("SOURCE_FILE_MISSING")


def source_verdict(entry: dict, listing: list[tuple[str, str, int, str]], sealed: tuple[str, ...]) -> dict:
    """``listing``: (relative path, kind 'file'|'symlink'|'other', size, sha256 or '') for every item under the
    source directory, made by the caller with lstat (never following links). Returns the verdict record."""
    out = {"source_id": entry["source_id"], "status": "BLOCKED"}
    try:
        by_path = {}
        for rel, kind, size, digest in listing:
            _require(kind == "file", "SOURCE_SYMLINK_OR_SPECIAL" if kind != "dir" else "SOURCE_LAYOUT_INVALID")
            _require(not sealed_hit(rel, sealed), "SOURCE_SEALED_PATH")
            by_path[rel] = (size, digest)
        _require("SOURCE.json" in by_path and "MANIFEST.sha256" in by_path, "SOURCE_FILE_MISSING")
        _require(by_path["SOURCE.json"][1] == entry["source_json_sha256"], "SOURCE_ALTERED")
        _require(by_path["MANIFEST.sha256"][1] == entry["manifest_sha256"], "SOURCE_ALTERED")
        return out
    except CycleStop as stop:
        out["code"] = str(stop)
        return out


def finish_source_verdict(entry: dict, listing: list[tuple[str, str, int, str]], manifest_raw: bytes,
                          source_json_raw: bytes, sealed: tuple[str, ...]) -> dict:
    """Full verdict: pinned digests, the SOURCE.json identity, the manifest against the payload, nothing extra."""
    first = source_verdict(entry, [item for item in listing if item[1] != "dir"], sealed)
    if "code" in first:
        return first
    out = {"source_id": entry["source_id"], "status": "BLOCKED"}
    try:
        _require(sha(manifest_raw) == entry["manifest_sha256"] and sha(source_json_raw) == entry["source_json_sha256"],
                 "SOURCE_ALTERED")
        try:
            descriptor = json.loads(source_json_raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise CycleStop("SOURCE_DESCRIPTOR_INVALID") from None
        _require(type(descriptor) is dict and descriptor.get("source_id") == entry["source_id"]
                 and descriptor.get("status") == "ADMITTED_FOR_RESEARCH" and descriptor.get("canonical_pit") is False,
                 "SOURCE_DESCRIPTOR_INVALID")
        manifest = parse_manifest(manifest_raw)
        _require(entry["source_id"] not in ME.SOURCES.values() or "observations.json" in manifest, "OBSERVATIONS_MISSING")  # before a start is used
        files = {rel: (size, digest) for rel, kind, size, digest in listing if kind == "file"}
        top_dirs: dict[str, list[str]] = {}
        for rel, kind, _size, _digest in listing:
            parts = rel.split("/")
            if kind == "dir" and len(parts) == 1:
                top_dirs.setdefault(parts[0], [])
            elif kind == "dir" and len(parts) == 2:
                top_dirs.setdefault(parts[0], []).append(parts[1])
        base = payload_base(top_dirs, manifest, set(files))
        for name, digest in manifest.items():
            _require(files[f"{base}/{name}"][1] == digest, "SOURCE_ALTERED")
        allowed = {"SOURCE.json", "MANIFEST.sha256"} | {f"{base}/{n}" for n in manifest}
        for rel in files:
            _require(rel in allowed or (rel.startswith("receipts/") and rel.count("/") == 1), "SOURCE_EXTRA_FILE")
        receipts = sorted((rel, files[rel][1]) for rel in files if rel.startswith("receipts/"))
        return {"source_id": entry["source_id"], "status": "ADMITTED_FOR_RESEARCH", "payload_base": base,
                "files": len(manifest), "bytes": sum(files[f"{base}/{n}"][0] for n in manifest),
                "receipts": [{"path": rel, "sha256": d} for rel, d in receipts], "observations_sha256": manifest.get("observations.json"),
                "verdict_sha256": sha(canonical([entry, base, sorted(manifest.items()), receipts]))}
    except CycleStop as stop:
        out["code"] = str(stop)
        return out


# ------------------------------------------------------------------ cards

def card_id(body: dict) -> str:
    return sha(canonical(body))


def _card(origin: str, family: str, lane: str | None, hypothesis: str, mechanism: str, sources: list[str],
          parameters: dict, metric: str, status: str, origin_ref: str, prerequisite: str | None, order: int) -> dict:
    body = {"hypothesis": hypothesis, "mechanism": mechanism, "family": family, "required_sources": sorted(sources),
            "lane": lane, "parameters": parameters, "metric": metric, "holdout": "NONE_DEVELOPMENT_ONLY"}
    return {"card_id": card_id(body), **body, "origin": origin, "origin_ref": origin_ref, "status": status,
            "prerequisite": prerequisite, "order": order}


def set_card(entry: dict, ingested: bool) -> dict:
    """The intake card of one owner set; a recorded intake keeps it when a later pilot no longer names the set."""
    return _card("OWNER_SET", "specialist_intake", LANE_INTAKE, "verify one owner-run specialist set", "native_verify_real_batch", [],
                 {"set_id": entry["set_id"], "set_sha256": entry["set_sha256"]}, "native_verify_status", "INGESTED" if ingested else "OPEN",
                 entry["set_id"], None, 0)


def derive_cards(episodes: list[dict], families: dict[str, dict], pilot: dict, ingested_sets: set,
                 proposals: list[dict]) -> list[dict]:
    """Cards from the natively verified registry (episodes as record mappings), owner-named specialist sets and
    verified proposals. Deterministic; never an operator ranking. Duplicate hypotheses refuse."""
    cards: list[dict] = []
    for ep in sorted(episodes, key=lambda e: e["research_episode_id"]):
        scope = ep.get("exact_scope") or {}
        lane_key = scope.get("lane")
        if ep.get("producer_type") != "HUMAN_RESEARCH" or lane_key not in (*ADOPTED_PREREQUISITES, HF_LANE_KEY):
            continue
        family = ep["hypothesis_family_id"]
        mechanism = (families.get(family) or {}).get("mechanism_key", "")
        if lane_key in ADOPTED_PREREQUISITES:
            cards.append(_card("ADOPTED_FINDING", family, None, scope.get("exact_hypothesis", ""), mechanism, [],
                               {}, "UNSPECIFIED", "BLOCKED_PREREQUISITE", ep["research_episode_id"],
                               ADOPTED_PREREQUISITES[lane_key], 0))
            continue
        _require(ep.get("result_state") == "EXECUTION_UNECONOMIC", "ADOPTED_FINDING_UNEXPECTED")
        rejected = _card("ADOPTED_FINDING", family, LANE_HF, "top-of-book imbalance predicts midpoint markout",
                         mechanism, [HF_SOURCE_ID], {"threshold": HF_REJECTED[0], "horizon_seconds": HF_REJECTED[1],
                                                     "dates": list(HF_DATES), "mode": "taker_markout"},
                         HF_METRIC, "REJECTED", ep["research_episode_id"], None, 0)
        cards.append(rejected)
        order = 0
        for threshold in HF_THRESHOLDS:
            for horizon in HF_HORIZONS:
                if (threshold, horizon) == HF_REJECTED:
                    continue
                order += 1
                cards.append(_card("NATIVE_DISCOVERY", family, LANE_HF, "top-of-book imbalance predicts midpoint markout",
                                   mechanism, [HF_SOURCE_ID], {"threshold": threshold, "horizon_seconds": horizon,
                                                               "dates": list(HF_DATES), "mode": "taker_markout"},
                                   HF_METRIC, "OPEN", ep["research_episode_id"], None, order))
    for entry in sorted(pilot["specialist_sets"], key=lambda s: s["set_id"]):
        cards.append(set_card(entry, entry["set_id"] in ingested_sets))
    for proposal in proposals:
        cards.append(proposal_card(proposal))
    seen: dict[str, str] = {}
    for card in cards:
        key = sha(canonical([card["hypothesis"], card["mechanism"], card["lane"], card["parameters"]]))
        _require(seen.setdefault(key, card["card_id"]) == card["card_id"], "DUPLICATE_HYPOTHESIS")
    _require(len({c["card_id"] for c in cards}) == len(cards), "DUPLICATE_HYPOTHESIS")
    return cards


def proposal_card(proposal: dict) -> dict:
    """A verified specialist receipt becomes a card only inside the closed grid; otherwise NO_NATIVE_LANE."""
    structured = proposal.get("structured")
    ref = proposal["receipt_id"]
    if type(structured) is dict and structured.get("lane") == LANE_HF and structured.get("threshold") in HF_THRESHOLDS \
            and structured.get("horizon_seconds") in HF_HORIZONS and type(structured.get("horizon_seconds")) is int \
            and (structured["threshold"], structured["horizon_seconds"]) != HF_REJECTED:
        return _card("AGENT_PROPOSAL", "agent:" + ref, LANE_HF, "top-of-book imbalance predicts midpoint markout",
                     "top-of-book-imbalance-markout", [HF_SOURCE_ID],
                     {"threshold": structured["threshold"], "horizon_seconds": structured["horizon_seconds"],
                      "dates": list(HF_DATES), "mode": "taker_markout", "proposal": ref}, HF_METRIC, "OPEN", ref, None, 0)
    return _card("AGENT_PROPOSAL", "agent:" + ref, None, "specialist proposal", "unmapped", [], {"proposal": ref},
                 "UNSPECIFIED", "BLOCKED_PREREQUISITE", ref, "NO_NATIVE_LANE", 0)


def successor_cards(state: dict) -> list[dict]:
    """The one listed successor of each verified taker study that failed on cost: a narrower hypothesis with its own
    mechanism, family and falsifier, on the internal forward split only. A successor opens no further successor."""
    cards, seen = [], set()
    for o in sorted(state["outcomes"].values(), key=lambda o: o["ordinal"]):
        trial = state["trials"][o["trial_id"]]["trial"]
        p = trial["parameters"]
        if trial["lane"] != LANE_HF or not o.get("economics") or SUCCESSOR["after"] not in o["reasons"] \
                or p.get("mode") != "taker_markout" or "max_spread" in p:
            continue
        point = (p["threshold"], p["horizon_seconds"])
        if point in seen:
            continue
        seen.add(point)
        cards.append(_card("SUCCESSOR", SUCCESSOR_PREFIX + trial["family"], LANE_HF, SUCCESSOR["hypothesis"], SUCCESSOR["mechanism"],
                           [HF_SOURCE_ID], {"threshold": point[0], "horizon_seconds": point[1], "dates": [FORWARD_SPLIT],
                                            "mode": "taker_markout", "max_spread": SUCCESSOR["max_spread"],
                                            "successor_of": o["trial_id"]}, HF_METRIC, "OPEN", o["trial_id"], None, len(cards) + 1))
    return cards


# ------------------------------------------------------------------ optimization rules (RULES)

def studies(state: dict) -> list[dict]:
    """Verified study outcomes in ledger order: a readable, adequate report on the source that is admitted now, and for
    a joint study a sound set of both receipts."""
    out, now = [], state["admitted"].get(HF_SOURCE_ID)
    for o in sorted(state["outcomes"].values(), key=lambda o: o["ordinal"]):
        trial = state["trials"][o["trial_id"]]["trial"]
        if trial["lane"] != LANE_HF or o["receipt_sha256"] is None or o["reasons"][0] in ("INADEQUATE_DATA", *UNREADABLE) \
                or trial.get("kind") == "JOINT" and o["comparison"] is None or now is None or trial["sources"].get(HF_SOURCE_ID) != now:
            continue
        p, comparison = trial["parameters"], o.get("comparison") or {}
        plain = trial.get("kind") != "JOINT"
        where = RO.recorded_point(p) if plain else {k: p["arms"][0][k] for k in RO.PARAMETERS}
        out.append({"trial_id": o["trial_id"], "kind": "ORDINARY" if plain and where["max_spread"] is None else "CHALLENGER", "point": where,
                    "facts": o.get("economics"), "result": comparison.get("result"),
                    "falsified": (comparison.get("persistence") or {}).get("status") == "POINT_FALSIFIED"})
        arms = {a["intent_id"]: a for a in p.get("arms", ())}
        out += [{"trial_id": o["trial_id"], "kind": RO.PROBE, "point": {k: arms[m["intent_id"]][k] for k in RO.PARAMETERS}, "facts": m["facts"],
                 "result": None, "falsified": False} for m in comparison.get("probes", ())]
    return out


def _grounded_points(state: dict, seen: list[dict]) -> list[dict]:
    """The untested points of typed specialist proposals that pass the same critique and evidence rules as their cards. The
    blind reviewer's dissent decides who goes last, not who is heard: measuring a doubted idea costs no extra start."""
    claimed, falsified = set(state["claims"]), {RO.intent_id(s["point"]) for s in seen if s["falsified"]}
    measured, out = {s["trial_id"] for s in seen if s["facts"] is not None}, []
    dissent = {r["plan_sha256"]: r["review"] for s in state["exchange"] for r in s["rows"]}
    said = SD.effects(state["exchange"]) if state["rules"] in MECHANISM_RULES else {}  # an answer that contradicts or supports the plan that asked

    def turn(p: dict) -> tuple:
        effect = said.get(p["plan_sha256"])
        return effect == "CONTRADICTS", (None, *SD.VERDICTS).index(dissent.get(p["plan_sha256"])), effect != "SUPPORTS"
    for proposal in sorted(state["proposals"], key=turn):
        if proposal.get("structured") is None or "hypothesis" not in proposal:
            continue
        try:
            verdict, _ = _grounded(proposal, RO.critique(proposal["structured"], claimed, set(), falsified), measured)
        except CycleStop:
            continue
        point = proposal["structured"]["parameters"]
        if verdict["status"] == "TESTABLE" and point not in out:
            out.append(point)
    return out


def _planned(state: dict) -> tuple[dict, dict | None]:
    """(plan, calibration record or None): under rule set 3 the plan of the level the ledger has earned, or of the next
    wider one inside the owner's ceiling when that level has no joint study left and no revert holds it."""
    seen = studies(state)
    budgets = {"joint": state["joint"].get(state["pilot_id"], 0), "challengers": state["challengers"], "first": state["first_studies"]}
    if state["rules"] not in PROFILED_RULES:
        return RO.plan(seen, state["claims"], budgets, state["rules"] == RULES_V2), None
    level, reason, held = CAL.level(state["selection"], state["verdicts"])
    wanted, choice = _grounded_points(state, seen), None
    for name in (level, *([] if held else CAL.wider(level, state["selection"]["ceiling"]))):
        plan = RO.plan(seen, state["claims"], budgets, True, CAL.profile(name), wanted)
        if choice is None or plan["joint"]:
            choice = plan, name, reason if name == level else "WIDER_NO_CANDIDATE_AT_LEVEL"
        if plan["joint"]:
            break
    plan, name, reason = choice
    return plan, {"level": name, "reason": reason, "profile_sha256": sha(canonical(CAL.profile(name)))}


def optimization_plan(state: dict) -> dict:
    """The planner's closed decisions; a pure function of the ledger."""
    return _planned(state)[0]


def calibration(state: dict) -> dict | None:
    """The research profile in force for the next study and why, recomputed whenever the ledger is read; else None."""
    return _planned(state)[1]


def joint_falsifier(mechanism: str) -> str:
    return RO.HYPOTHESES[0]["falsifier"] if mechanism == RO.PERSISTENT else RO.LEVER_FALSIFIER


def _joint_card(parameters: dict, family: str, order: int) -> dict:
    mechanism = parameters["mechanism"]
    text = "a persistent displayed imbalance pays more per intended decision than the plain signal" if mechanism == RO.PERSISTENT else (
        "one changed parameter pays more per intended decision than its measured parent")
    return _card("PLANNED_STUDY", family, LANE_HF, text, mechanism, [HF_SOURCE_ID], parameters, JOINT_METRIC, "OPEN", parameters["parent_trial_id"], None, order)


def hypothesis_cards(episodes: list[dict], state: dict, plan: dict) -> list[dict]:
    """The closed table's cards that the verified outcomes and adopted findings have opened so far, three per outcome."""
    lanes = {(ep.get("exact_scope") or {}).get("lane") for ep in episodes if ep.get("producer_type") == "HUMAN_RESEARCH"}
    adopted = {h["mechanism"] for h in RO.HYPOTHESES if h["lane"] in lanes and h["lane"] is not None}
    seen, qualified, history = studies(state), False, []
    for s in seen:
        qualified = qualified or s["kind"] == "ORDINARY" and s["facts"] is not None and s["facts"]["markout_lower_cents"] > 0
        history.append(adopted | ({RO.PERSISTENT} if qualified else set()))
    visible, cards = RO.emitted(history), []
    for order, h in enumerate(RO.HYPOTHESES, 1):
        if state["rules"] in MECHANISM_RULES and h["mechanism"] in ME.POINTS:  # always shown: it has an evaluator and may only miss a source
            cards.append(_mechanism_table_card(h, state, order))
            continue
        if h["mechanism"] not in visible:
            continue
        own = h["mechanism"] == RO.PERSISTENT
        planned = next((j for j in plan["joint"] if j["mechanism"] == h["mechanism"]), None)
        mine = [s for s in seen if RO.MECHANISM[s["point"]["persistence"]] == h["mechanism"]]
        waiting = own and RO.PERSISTENT not in state["first_studies"]
        status = "BLOCKED_PREREQUISITE" if not own else "TESTABLE" if waiting or planned else "WATCH_FOR_MATERIAL_CHANGE"
        contract = {"mechanism": h["mechanism"], "parameters": {k: planned["arms"][0][k] for k in RO.PARAMETERS} if planned else None,
                    "source_cohort": RO.COHORT["dataset_revision"], "parent_evidence": [planned["parent_trial_id"]] if planned else [],
                    "counter_evidence": [{"trial_id": s["trial_id"], "result": s["result"], "point_falsified": s["falsified"]} for s in mine],
                    **{k: h[k] for k in ("rationale", "observable_features", "expected_direction", "assumptions", "falsifier", "control", "capacity_limits", "reopen_trigger")}}
        cards.append(dict(_card("HYPOTHESIS_TABLE", "mechanism:" + h["mechanism"].lower(), None, h["rationale"], h["mechanism"], [], {}, "UNSPECIFIED", status,
                                "closed-table", None if own else h["missing"], order), contract=contract, next_step=None if own else h["next_step"]))
    return cards


def _mechanism_table_card(h: dict, state: dict, order: int) -> dict:
    """One table row with a native evaluator of its own: what its studies found so far, and which source it waits for."""
    m = h["mechanism"]
    done = [r for r in state["mechanisms"] if r["mechanism"] == m]
    ready = ME.SOURCES[m] in state["admitted"]
    contract = {"mechanism": m, "parameters": None, "source_cohort": state["admitted"].get(ME.SOURCES[m]), "parent_evidence": [],
                "counter_evidence": [{"trial_id": r["trial_id"], "result": ME.outcome(r)[0], "point_falsified": False} for r in done],
                **{k: h[k] for k in ("rationale", "observable_features", "expected_direction", "assumptions", "falsifier", "control", "capacity_limits", "reopen_trigger")}}
    return dict(_card("HYPOTHESIS_TABLE", "mechanism:" + m.lower(), None, h["rationale"], m, [ME.SOURCES[m]], {}, "UNSPECIFIED", "TESTABLE" if ready else "BLOCKED_PREREQUISITE",
                      "closed-table", None if ready else "ADMITTED_SOURCE_REQUIRED:" + ME.SOURCES[m], order), contract=contract, next_step=None if ready else h["next_step"])


def mechanism_cards(state: dict) -> list[dict]:
    """One study per mechanism and admitted source. The same source is never studied twice; a new one opens the next study."""
    out = []
    for order, m in enumerate(ME.POINTS, 1):
        used = [t["trial"]["parameters"] for t in state["trials"].values() if t["trial"].get("kind") == "MECHANISM" and t["trial"]["parameters"]["mechanism"] == m]
        now = mechanism_parameters(m, state)
        for parameters in used + ([now] if now not in used else []):
            ready = parameters["source_sha256"] is not None
            out.append(_card("MECHANISM_STUDY", "mechanism:" + m.lower(), LANE_MECHANISM, RO.BY_MECHANISM[m]["rationale"], m, [ME.SOURCES[m]], parameters, MECHANISM_METRIC,
                             "OPEN" if ready else "BLOCKED_PREREQUISITE", "closed-table", None if ready else "ADMITTED_SOURCE_REQUIRED:" + ME.SOURCES[m], order))
    return out


def _grounded(proposal: dict, verdict: dict, measured: set, own: dict | None = None) -> tuple[dict, dict]:
    """(verdict, extra card fields) of one plan from a version 2 batch receipt. A typed hypothesis must rest on studies that
    this ledger measured on the source admitted now; its text stays data and only the planner can start a study."""
    structured, status = proposal["structured"], proposal["hypothesis"]
    if structured is None:
        return {"status": "BLOCKED_PREREQUISITE", "detail": ["NO_HYPOTHESIS_" + status], "intent_id": None}, {}
    if verdict["status"] != "BLOCKED_PREREQUISITE":
        code = "SOURCE_COHORT_MISMATCH" if structured["source_cohort"] != RO.COHORT["dataset_revision"] else (
            "PARENT_EVIDENCE_NOT_MEASURED" if not structured["parent_evidence"] or not set(structured["parent_evidence"]) <= measured else None)
        if code is not None:
            verdict = {"status": "BLOCKED_PREREQUISITE", "detail": [code], "intent_id": None}
    if own is not None and structured.get("mechanism") in ME.POINTS and verdict["detail"] == ["NO_NATIVE_EVALUATOR"]:
        source = ME.SOURCES[structured["mechanism"]]
        return dict(verdict, detail=["STUDIED_BY_ITS_OWN_EVALUATOR"] if source in own else ["ADMITTED_SOURCE_REQUIRED", source]), {
            "contract": structured, "next_step": RO.BY_MECHANISM[structured["mechanism"]]["next_step"]}
    known = next((h for h in RO.HYPOTHESES if h["mechanism"] == structured.get("mechanism")), None)
    missing = verdict["detail"] == ["NO_NATIVE_EVALUATOR"]
    if missing and known is not None:
        verdict = dict(verdict, detail=["NO_NATIVE_EVALUATOR", known["missing"]])
    step = (known["next_step"] if known else "specify a native evaluator, an admitted source and its control for this mechanism") if missing else {
        "TESTABLE": "the planner may choose this point in a later cycle", "BLOCKED_PREREQUISITE": "repair the named input in a new owner-approved plan"}.get(
            verdict["status"])
    return verdict, {"contract": structured, "next_step": step}


def optimized_cards(episodes: list[dict], families: dict[str, dict], pilot: dict, state: dict, plan: dict) -> list[dict]:
    """All cards under RULES: the unchanged base cards with their present status, then proposals, superseded successors,
    hypotheses, claimed joint studies and the planned ones."""
    base = derive_cards(episodes, families, pilot, state["ingested_sets"], [])
    tried = {t["trial"]["card_id"] for t in state["trials"].values()}
    paused = {RO.intent_id(p) for p in plan["paused"]}
    cards, home = [], None
    for c in base:
        if c["origin"] == "NATIVE_DISCOVERY":
            home, own = c["family"], RO.intent_id(RO.recorded_point(c["parameters"]))
            if c["card_id"] not in tried and (own in state["claims"] or own in paused):
                c = dict(c, status="SUPERSEDED_BY_JOINT_CLAIM" if own in state["claims"] else "SCOPE_PAUSED")
        cards.append(c)
    claimed, falsified = set(state["claims"]), {RO.intent_id(s["point"]) for s in studies(state) if s["falsified"]}
    opened = {RO.intent_id(p) for p in plan["ordinary"] + plan["paused"]} | {j["arms"][0]["intent_id"] for j in plan["joint"]}
    measured = {s["trial_id"] for s in studies(state) if s["facts"] is not None}
    for proposal in state["proposals"]:
        structured, extra = proposal.get("structured"), {}
        try:
            verdict = RO.critique(structured, claimed, opened, falsified)
            if state["rules"] in TYPED_RULES and "hypothesis" in proposal:
                verdict, extra = _grounded(proposal, verdict, measured, state["admitted"] if state["rules"] in MECHANISM_RULES else None)
        except CycleStop as stop:
            verdict = {"status": "BLOCKED_PREREQUISITE", "detail": [str(stop)], "intent_id": None}
        if verdict["status"] == "TESTABLE":
            opened.add(verdict["intent_id"])
        cards.append(dict(proposal_card(dict(proposal, structured=None)), status=verdict["status"], prerequisite=",".join(verdict["detail"]), **extra))
    cards += [c if c["card_id"] in tried else dict(c, status="SUPERSEDED_BY_OPTIMIZATION_RULES") for c in successor_cards(state)]
    cards += hypothesis_cards(episodes, state, plan)
    if state["rules"] in MECHANISM_RULES:
        cards += mechanism_cards(state)
    if home is not None:
        done = [(t["trial"]["parameters"], t["trial"]["family"]) for t in state["trials"].values() if t["trial"].get("kind") == "JOINT"]
        todo = [({"mode": JOINT_MODE, **{k: j[k] for k in ("mechanism", "lever", "parent_trial_id", "arms")}, "dates": list(HF_DATES)},
                 (PERSISTENT_PREFIX if j["mechanism"] == RO.PERSISTENT else "") + home) for j in plan["joint"]]
        cards += [_joint_card(parameters, family, order) for order, (parameters, family) in enumerate(done + todo, 1)]
    _require(len({c["card_id"] for c in cards}) == len(cards), "DUPLICATE_HYPOTHESIS")
    return cards


def card_mechanism(card: dict) -> str | None:
    return card["mechanism"] if card["origin"] in ("PLANNED_STUDY", "MECHANISM_STUDY") else RO.PLAIN if card["origin"] == "NATIVE_DISCOVERY" else None


def route_optimized(cards: list[dict], state: dict, plan: dict, admitted: set[str], lanes: list[str]) -> tuple[dict | None, dict | None]:
    """(card, routing record): challenger, untested mechanism, owner set, then the open ordinary points in space-filling
    order; after two consecutive studies of one mechanism another eligible one goes first. Names the baseline choice."""
    eligible = _eligible(cards, state, admitted, lanes)
    place = {RO.intent_id(p): i for i, p in enumerate(plan["ordinary"])}

    def rank(c: dict) -> tuple:
        if c["origin"] == "PLANNED_STUDY":
            return (1 if c["parameters"]["lever"] == "FIRST_MECHANISM_STUDY" else 0), c["order"]
        return (2, c["order"]) if c["lane"] == LANE_INTAKE else (3, place[RO.intent_id(RO.recorded_point(c["parameters"]))])
    if state["rules"] in MECHANISM_RULES:
        return _route_by_information(eligible, cards, state, plan, admitted, lanes, rank)
    eligible.sort(key=lambda c: (*rank(c), c["card_id"]))
    if not eligible:
        return None, None
    card, reason = eligible[0], None
    recent = [RO.PLAIN if t["trial"].get("kind") != "JOINT" else t["trial"]["parameters"]["mechanism"]
              for t in state["trials"].values() if t["trial"]["lane"] == LANE_HF][-2:]
    if len(recent) == 2 and recent[0] == recent[1] == card_mechanism(card):
        other = next((c for c in eligible if card_mechanism(c) not in (None, recent[0])), None)
        card, reason = (card, None) if other is None else (other, "MECHANISM_ROTATION")
    reason = reason or (("CHALLENGER", "UNTESTED_MECHANISM", "OWNER_SET", "SPACE_FILLING_ORDER")[rank(card)[0]])
    baseline = select_card([dict(c, status="OPEN") for c in cards if c["origin"] in ("NATIVE_DISCOVERY", "OWNER_SET") and c["status"] != "INGESTED"],
                           state, admitted, lanes)
    third = {} if state["rules"] not in PROFILED_RULES else {"population": CAL.population(state["claims"], plan["paused"], RO.PERSISTENT in state["first_studies"], _new_arms(card))}
    return card, {"rule": state["rules"], "reason": reason, "baseline_card_id": None if baseline is None else baseline["card_id"], "decisions": plan["decisions"], **third}


def forecast_choice(state: dict) -> dict:
    """The map of the forecasts in use. Under rule set 5 it is the recorded version and changes only through a recorded job."""
    choice = FB.choose_map(FB.matured(state["mechanisms"]))
    return dict(choice, map=RA.in_use(adaptation_view(state), RA.MAP), reason="RECORDED_VERSION") if adapts(state, RA.MAP) else choice


def information(state: dict) -> dict[str, float]:
    """Expected information of the next study of each mechanism, in bits per point; it orders studies and proves nothing. Where
    the observed yield is in use, a mechanism whose studies could not be read counts for less, never for nothing."""
    seen, choice = studies(state), forecast_choice(state)
    bits = {**{m: FB.imbalance_information(seen, m) for m in RO.MECHANISMS}, **{m: FB.mechanism_information(m, state["mechanisms"], choice) for m in ME.POINTS}}
    if adapts(state, RA.YIELD) and RA.in_use(adaptation_view(state), RA.YIELD) == RA.OBSERVED:
        share = RA.yields(adaptation_view(state)["finished"])
        return {m: round(b * share.get(m, 0.5), 6) for m, b in bits.items()}
    return bits


def _route_by_information(eligible: list[dict], cards: list[dict], state: dict, plan: dict, admitted: set[str], lanes: list[str], older) -> tuple[dict | None, dict | None]:
    """Rule set 4: a measured point above its cost is compared first and an owner set is read next, because both are answers
    already paid for. Then the study with the most expected information, and between equal ones the order of rule set 3."""
    if not eligible:
        return None, None
    bits = information(state)

    def rank(c: dict) -> tuple:
        if c["lane"] == LANE_INTAKE:
            return 1, 0.0, 0, c["order"], c["card_id"]
        if c["origin"] == "PLANNED_STUDY" and c["parameters"]["lever"] == RO.PROMOTION:
            return 0, 0.0, 0, c["order"], c["card_id"]
        return 2, -bits[card_mechanism(c)], *((4, c["order"]) if c["lane"] == LANE_MECHANISM else older(c)), c["card_id"]
    card = min(eligible, key=rank)
    reason = ("CHALLENGER", "OWNER_SET", "EXPECTED_INFORMATION")[rank(card)[0]]
    recent = [t["trial"]["parameters"].get("mechanism", RO.PLAIN) for t in state["trials"].values() if t["trial"]["lane"] != LANE_INTAKE][-2:]
    if len(recent) == 2 and recent[0] == recent[1] == card_mechanism(card):
        other = min((c for c in eligible if card_mechanism(c) not in (None, recent[0])), key=rank, default=None)
        card, reason = (card, reason) if other is None else (other, "MECHANISM_ROTATION")
    baseline = min((c for c in eligible if c["lane"] != LANE_MECHANISM), key=lambda c: (*older(c), c["card_id"]), default=None)
    return card, {"rule": state["rules"], "reason": reason, "baseline_card_id": None if baseline is None else baseline["card_id"], "decisions": plan["decisions"],
                  "population": CAL.population(state["claims"], plan["paused"], RO.PERSISTENT in state["first_studies"], _new_arms(card)), "information": bits}


def feedback(state: dict) -> dict:
    """What every tried point came to, how good the forecasts of the mechanism studies were, and what that changes next."""
    seen, tried = {}, []
    for s in studies(state):
        seen.setdefault(s["trial_id"], []).append(s)
    for t in state["trials"].values():
        if t["trial"]["lane"] == LANE_HF and "calibration" in t and t["trial_id"] in state["outcomes"]:
            where = {"profile": t["calibration"]["level"], "period": "/".join(t["trial"]["parameters"]["dates"])}
            tried += [{**where, "mechanism": RO.MECHANISM[s["point"]["persistence"]], "facts": s["facts"], "lead": s["result"] == "LEAD_FOR_FRESH_DATA"} for s in seen.get(t["trial_id"], ())] or [
                {**where, "mechanism": t["trial"]["parameters"].get("mechanism", RO.PLAIN), "facts": None, "lead": False}]
    last = {m["mechanism"]: m for m in state["mechanisms"]}
    return {"waterfall": FB.waterfall(tried, state["mechanisms"]), "matured": dict(FB.report(FB.matured(state["mechanisms"])), map=forecast_choice(state)), "information": information(state),
            "simulated_sizes": [{"mechanism": k, "point_id": p["point_id"], **FB.simulated_fraction(p, profile)} for k, m in sorted(last.items())
                                for p in m["points"] if p["decision"] == ME.DECISIONS[0] for profile in FB.MAX_FRACTION],
            "mechanism_points_tried": sum(len(m["points"]) for m in state["mechanisms"]), "changes_live_limits": False}


def _new_arms(card: dict) -> list[dict]:
    """The points a chosen card would claim, as arms."""
    if card["origin"] == "PLANNED_STUDY":
        return card["parameters"]["arms"]
    return [] if card["lane"] != LANE_HF else [{"intent_id": RO.intent_id(RO.recorded_point(card["parameters"])), "claim": "NEW"}]


def _sum_counts(state: dict) -> dict:
    """Every plan of every ingested version 2 set, so that no abstention or refusal is lost."""
    rows = [o["hypotheses"] for o in state["outcomes"].values() if o.get("hypotheses")]
    return {k: sum(r[k] for r in rows) for k in ("plans", *HYPOTHESIS_STATUSES)}


def decision_ledger(state: dict) -> list[dict]:
    """One row per study chosen under rule set 3: the population it was chosen from, the profile, and what it returned. No
    label of a later independent test exists here, so whether a choice was right stays UNKNOWN."""
    rows = []
    for t in state["trials"].values():
        if "calibration" in t:
            o = state["outcomes"].get(t["trial_id"])
            rows.append({"trial_id": t["trial_id"], "kind": t["trial"]["kind"], **t["calibration"], "population": t["routing"]["population"],
                         "verdict": None if o is None or t["trial"]["lane"] != LANE_HF else CAL.verdict(o), "outcome": None if o is None else o["outcome"],
                         "measured_points": 0 if o is None or not o["comparison"] else sum(m["facts"] is not None for m in o["comparison"].get("probes", ())),
                         "independent_label": "UNKNOWN"})
    return rows


def closure(state: dict, plan: dict) -> dict:
    """How much of the closed domain is measured and the point nearest to paying its cost. Every point was read on the same
    used days, so the nearest one is the luckiest one too; it is a pointer for new data, never a result.

    A promoted point is measured twice on the same source, so points are counted, not measurements: each stands with its most
    cautious one, and where its measurements differ they are listed."""
    points: dict[str, list[dict]] = {}
    for s in studies(state):
        if s["facts"] is not None:
            points.setdefault(RO.intent_id(s["point"]), []).append(s)
    seen = [min(same, key=lambda s: (s["facts"]["net_after_adverse_cents"], s["facts"]["gap_low_cents"] - 2 * s["facts"]["gap_cents"], s["trial_id"])) for same in points.values()]
    unequal = {i: same for i, same in points.items() if any(s["facts"]["net_after_adverse_cents"] != same[0]["facts"]["net_after_adverse_cents"] for s in same)}
    best = min(seen, key=lambda s: (s["facts"]["gap_cents"], RO.intent_id(s["point"])), default=None)
    counts = CAL.population(state["claims"], plan["paused"], RO.PERSISTENT in state["first_studies"], [])
    left = sum(counts[k] for k in ("OPEN_ORDINARY", "DEFERRED_TO_LATER_STUDY", "WAITS_FOR_FIRST_CONTROLLED_STUDY"))
    return {"points": counts, "with_matched_evidence": len(seen), "measurements": sum(map(len, points.values())),
            "above_cost_and_one_cent": sum(s["facts"]["net_after_adverse_cents"] > 0 for s in seen),
            "unequal_measurements": [{"intent_id": i, "both_sides_of_the_hurdle": len({s["facts"]["net_after_adverse_cents"] > 0 for s in same}) == 2,
                                      "measured": [{"trial_id": s["trial_id"], "kind": s["kind"], "net_after_adverse_cents": s["facts"]["net_after_adverse_cents"]} for s in same]}
                                     for i, same in sorted(unequal.items())],
            "nearest": None if best is None else {"point": best["point"], "trial_id": best["trial_id"], **{
                k: best["facts"][k] for k in ("gap_cents", "gap_low_cents", "net_after_adverse_cents", "priced_signals")}},
            "status": "OPEN" if left or plan["joint"] else "COHORT_EXHAUSTED_NEW_DATA_OR_MECHANISM_NEEDED", "evidence_label": EXPLORATORY}


def discovery(state: dict, cards: list[dict], plan: dict) -> dict:
    """What the owner sees of the search: hypotheses, decisions with reasons, claims, results and what stays blocked."""
    results = []
    for o in sorted(state["outcomes"].values(), key=lambda o: o["ordinal"]):
        if state["trials"][o["trial_id"]]["trial"].get("kind") == "JOINT":
            c = o["comparison"]
            results.append({"trial_id": o["trial_id"], "outcome": o["outcome"], "reasons": o["reasons"], **{
                k: None if c is None else c[k] for k in ("result", "code", "base", "persistence", "missing_data")}})
    second = {} if state["rules"] not in TYPED_RULES else {"specialist_hypotheses": {
        "plans": _sum_counts(state), "cards": [{k: c[k] for k in ("origin_ref", "status", "prerequisite", "next_step")} | {"mechanism": c["contract"]["mechanism"]}
                                               for c in cards if c["origin"] == "AGENT_PROPOSAL" and "contract" in c]}}
    limits = CAL.PROFILES[0]
    if state["rules"] in PROFILED_RULES:
        record = calibration(state)
        limits = CAL.profile(record["level"])
        routed, responses = SD.route(state["exchange"], utc_ns(state["as_of"]), state["rules"] in MECHANISM_RULES)
        second["delegation"] = {"requests": routed, "responses": responses, "suggested_cases": SD.suggested_cases(routed),
                                "dissent": [{"plan_sha256": r["plan_sha256"], "review": r["review"]} for s in state["exchange"] for r in s["rows"] if r["review"] not in (None, "NO_OBJECTION")]}
        second["calibration"] = {"selection": state["selection"], "next": record, "decisions": decision_ledger(state), "domain": closure(state, plan)}
    if state["rules"] in MECHANISM_RULES:
        second["feedback"] = feedback(state)
    if state["rules"] in ADAPTING_RULES:
        second["adaptation"] = adaptation_report(state, adaptation_view(state), state["as_of"])
    if state["rules"] == RULES_V6:
        second["evidence"] = evidence_report(state)
    return {"rules": state["rules"], **second, "source_verdict_sha256": state["admitted"].get(HF_SOURCE_ID), "decisions": plan["decisions"],
            "paused_points": [{k: p[k] for k in ("threshold", "horizon_seconds")} for p in plan["paused"]],
            "hypotheses": [{"status": c["status"], "missing": c["prerequisite"], "next_step": c["next_step"], **c["contract"]}
                           for c in cards if c["origin"] == "HYPOTHESIS_TABLE"],
            "claims": {"intents": len(state["claims"]), "exploratory_intents": state["exploratory"], "repeated_exposures": state["exposures"],
                       "studies": state["studies"], "joint_studies_this_pilot": state["joint"].get(state["pilot_id"], 0),
                       "challenger_starts": dict(sorted(state["challengers"].items())), "limits": {k: limits[k] for k in ("challengers_per_mechanism", "joint_per_pilot")}},
            "joint_results": results, "old_handoffs_not_eligible": [
                {"trial_id": i, "code": "MATCHED_EVIDENCE_REQUIRED"} for i, o in state["outcomes"].items()
                if o["outcome"] == "PROMISING_RESEARCH_ONLY" and state["trials"][i]["trial"].get("schema_id") != TRIAL_SCHEMA_V3],
            "evidence_label": EXPLORATORY, "rollback": "OWNER_OPERATION_ARCHIVE_THEN_RESTORE_CLAIMS_ARE_NOT_FORGOTTEN"}


def research_choices(state: dict, ledger_head: str) -> dict:
    """What the source broker and the paper programme read before their next run. It names versions of closed choices only, and
    the first version of a choice that the owner of the present pilot leaves out."""
    view = adaptation_view(state)
    labels = RA.idea_labels(view)
    return {"schema_id": CHOICES_SCHEMA, "ledger_head": ledger_head, "source_order": RA.in_use(view, RA.SOURCES) if adapts(state, RA.SOURCES) else RA.FIRST[RA.SOURCES], "source_shares": SB.reliability([r for e in state["evidence"] for r in e["reads"]]),
            "idea_map": RA.in_use(view, RA.IDEAS) if adapts(state, RA.IDEAS) else RA.FIRST[RA.IDEAS], "idea_labels": [sum(labels), len(labels)],
            "open_failures": sorted({p["about"] for p in RA.proposals(view, state["ended_starts"], _waiting(state), [])}), "changes": "RESEARCH_CHOICES_ONLY"}


STATUS_SCHEMA = "s10-research-status-v1"


def loop_status(state: dict, pilot: dict, said: dict, ledger_head: dict, now: int) -> dict:
    """The few recorded facts that the read-only cockpit shows after each tick. An empty state is named, never left out."""
    learned, seen = RA.overview(adaptation_view(state, pilot["pilot_id"], pilot), ns_utc(now)), evidence_report(state)
    ideas = seen["ideas"]
    gates = [code for code, open_ in (("NO_SOURCE_RECEIPTS", not seen["receipts"]), ("NO_PAPER_PROGRAMME", state["paper"] is None), ("NO_IDEA_HAS_ENDED", not ideas["ended"]),
                                      ("NO_ROLE_MEASURED", all(r["state"] != "MEASURED" for r in seen["roles"].values())), ("NO_LESSON_READ_BY_THE_OWNER", not pilot["adaptation_profile"]["admitted_lessons"])) if open_]
    return {"schema_id": STATUS_SCHEMA, "as_of": ns_utc(now), "pilot_id": pilot["pilot_id"], "rules": state["rules"], "tick": {"status": said["status"], "code": said.get("code")}, "ledger_head": ledger_head,
            "starts_used": state["pilots"].get(pilot["pilot_id"], {"starts": 0})["starts"], "max_starts": pilot["max_starts"], "valid_until": pilot["valid_until"], "next_tick_utc": next_tick_utc(now),
            "versions": [{"target": s["target"], "role": s["role"], "version": None if s["version_in_use"] is None else str(s["version_in_use"]), "last_decision": s["last_decision"] and s["last_decision"]["decision"],
                          "waits_because": s["waits_because"]} for s in learned["subjects"]],
            "sources": [{"source_id": k, **v} for k, v in seen["sources"].items()], "gaps": len(seen["gaps"]), "tool_candidates": len(seen["tool_candidates"]),
            "paper": state["paper"] and {**{k: state["paper"][k] for k in ("at", "entries", "explore_entries", "shortfall")}, "net": {k: f"{Decimal(v):.6f}" for k, v in state["paper"]["net"].items()}}, "ideas": ideas,
            "roles": [{"role": k, "known": r["known"], "themes": r["themes"], "state": r["state"]} for k, r in seen["roles"].items()], "open_gates": gates, "authorizes": "NOTHING"}


def role_outcomes(state: dict) -> list[dict]:
    """What a role said about an idea beside the later end of that idea, and what a lesson and its review were worth later."""
    rows = [{"role": s["role"], "case": i["case"], "theme": i["theme"], "prediction": s["prediction"], "label": _role_label(s, i)} for i in state["ideas"].values() for s in i["said"]]
    decided = {j["former_version"] if j["decision"] == "ROLLED_BACK" else j["figures"]["candidate"]: j["decision"] == "ADOPTED" for j in state["jobs"] if j["target"] == RA.NOTES and j["decision"] in ("ADOPTED", "REJECTED", "ROLLED_BACK")}
    for s in state["learning"]:
        for row in s["rows"] if s["real"] else ():
            if row["lesson"] is not None:
                name = RA.lesson(*(row["lesson"][k] for k in ("role", "trigger", "text")))["lesson_id"]
                good = decided.get(name)
                rows.append({"role": "IMPROVEMENT", "case": name, "theme": name, "prediction": True, "label": good})
                if row["review"] in ("BLOCKER", "NO_OBJECTION"):
                    rows.append({"role": "IMPROVEMENT_REVIEWER", "case": name, "theme": name, "prediction": row["review"] == "NO_OBJECTION", "label": good})
    return rows


def _role_label(said: dict, idea: dict) -> object:
    """The outcome in the terms of the role: a falsifier is right when the idea failed; the cost of a fill is the label of a cost."""
    label = idea["label"]
    if said["role"] == "EXECUTION":
        return idea["cost"]
    if said["role"] == "LEARNING":
        return None  # no later record names the true cause of a failure
    return not label if said["role"] == "FALSIFIER" and type(label) is bool else label


def evidence_report(state: dict) -> dict:
    """The sources, finds, paper programme and role outcomes that the ledger holds, with every empty state named."""
    reads = [r for e in state["evidence"] for r in e["reads"]]
    found = {c["candidate_id"]: c for e in state["evidence"] for c in e["candidates"]}
    gaps = [{"receipt_id": e["receipt_id"], "role": e["role"], "field": f, "state": s} for e in state["evidence"][-MAX_RECEIPTS:] for f, s in e["fields"].items() if s not in (*SB.DELIVERED, "LISTED")]
    return {"receipts": len(state["evidence"]), "sources": {s: {"reads": sum(r["source_id"] == s for r in reads), "gave_a_row": sum(r["source_id"] == s and r["ok"] for r in reads)} for s in sorted({r["source_id"] for r in reads})},
            "gaps": gaps, "tool_candidates": list(found.values())[-20:], "paper": state["paper"] or "NO_PAPER_PROGRAMME", "ideas": {"seen": len(state["ideas"]), "ended": sum(type(i["label"]) is bool for i in state["ideas"].values())},
            "roles": FB.role_scores(role_outcomes(state)), "authorizes": "NOTHING"}


def _waiting(state: dict) -> dict[str, str]:
    """Mechanism -> its exact blocker."""
    return {**{h["mechanism"]: h["missing"] for h in RO.HYPOTHESES if h["missing"] and h["mechanism"] not in (*RO.MECHANISMS, *ME.POINTS)},
            **{m: "ADMITTED_SOURCE_REQUIRED:" + ME.SOURCES[m] for m in ME.POINTS if ME.SOURCES[m] not in state["admitted"]}}


def adaptation_report(state: dict, view: dict, as_of: str) -> dict:
    """Which version of each research choice is in use and why it waits, what a person could repair, and the cases that would
    test a lesson. Suggestions authorize nothing; the owner approves a set as before."""
    routed, _ = SD.route(state["exchange"], utc_ns(as_of), True)
    unanswered = [r for r in routed if r["status"] == "UNANSWERABLE" and utc_ns(as_of) < r["deadline_ns"]]
    held = RA.lessons_in_use(view)
    questions = [dict(c, notes={role: held[role] for role in RA.ROLES if role in held and SD.CONTRACT_OF_V4[role] == c["contract"]}) for c in SD.suggested_cases(routed)]
    return {**RA.overview(view, as_of), "proposals": RA.proposals(view, state["ended_starts"], _waiting(state), unanswered),
            "suggested": {"case_schema": CASE_SCHEMA_V3, "questions": questions, "pairs": RA.suggested_pairs(view), "failures_for_a_lesson": RA.failure_facts(view), "authorizes": "NOTHING"}}


def _eligible(cards: list[dict], state: dict, admitted: set[str], lanes: list[str]) -> list[dict]:
    tried = {t["trial"]["card_id"] for t in state["trials"].values()}
    return [c for c in cards if c["status"] == "OPEN" and c["card_id"] not in tried and c["lane"] in lanes
            and set(c["required_sources"]) <= admitted]


def decision_values(state: dict) -> dict[str, dict]:
    """Per family with a measured study: max(0, adjusted upper bound of the gross markout - measured round-trip cost)
    per estimated study second, both over the same priced opportunities, taken from its best study. A study without
    matched evidence gives no value, so its family stays unmeasured. It ranks work; it never forecasts a profit."""
    out: dict[str, dict] = {}
    for o in state["outcomes"].values():
        e = o.get("economics")
        if e:
            family = state["trials"][o["trial_id"]]["trial"]["family"]
            value = round(max(0.0, e["markout_upper_cents"] - e["round_trip_cost_cents"]) / STUDY_SECONDS, 12)
            best = out.get(family)
            if best is None or (value, -e["gap_cents"]) > (best["value"], -best["gap_cents"]):
                out[family] = {"value": value, "gap_cents": e["gap_cents"]}
    return out


def route_card(cards: list[dict], state: dict, admitted: set[str], lanes: list[str]) -> tuple[dict | None, dict | None]:
    """(card, routing record). Measured families that can still pay come first, unmeasured ones next, and a family
    whose upper bound cannot cover its measured cost last; then family attempts and the preregistered order. The
    record names the card the unchanged baseline order would have taken."""
    eligible, values = _eligible(cards, state, admitted, lanes), decision_values(state)
    if not eligible:
        return None, None

    def rank(c: dict) -> tuple:
        value = (values.get(c["family"]) or {"value": None})["value"]
        tier = 1 if value is None else 0 if value > 0 else 2
        return tier, -(value or 0.0), state["families"].get(c["family"], 0), c["order"], c["card_id"]
    card = min(eligible, key=rank)
    baseline = select_card([c for c in cards if c["origin"] != "SUCCESSOR"], state, admitted, lanes)
    return card, {"rule": "s10-decision-value-v1", "value": (values.get(card["family"]) or {"value": None})["value"],
                  "baseline_card_id": None if baseline is None else baseline["card_id"],
                  "deprioritized": [{"family": f, "reason": "UPPER_BOUND_BELOW_ROUND_TRIP_COST", "gap_cents": v["gap_cents"]}
                                    for f, v in sorted(values.items()) if v["value"] == 0]}


def open_paths(cards: list[dict], state: dict) -> int:
    """Open, untried study cards whose family is not already known to be unable to cover its cost."""
    if state["rules"] is not None:
        return len(_eligible(cards, state, {HF_SOURCE_ID, *state["admitted"]}, [LANE_HF, LANE_MECHANISM]))
    values = decision_values(state)
    return sum((values.get(c["family"]) or {"value": None})["value"] != 0
               for c in _eligible(cards, state, {HF_SOURCE_ID}, [LANE_HF]))


def select_card(cards: list[dict], state: dict, admitted: set[str], lanes: list[str]) -> dict | None:
    """The preregistered baseline order without outcome evidence (see ``route_card``)."""
    eligible = _eligible(cards, state, admitted, lanes)
    if not eligible:
        return None
    families = {c["family"] for c in eligible}
    if len(families) > 1 and state["last_family"] in families:
        eligible = [c for c in eligible if c["family"] != state["last_family"]]
    return min(eligible, key=lambda c: (state["families"].get(c["family"], 0),
                                        state["last_attempt"].get(c["card_id"], -1), c["order"], c["card_id"]))


# ------------------------------------------------------------------ trials and outcomes

def cumulative_nominal(exploratory: int) -> str:
    """The predecessor family's 0.05 plus 0.05/15 for each further exploratory trial; a disclosure, not a control."""
    return format(0.05 * (1 + exploratory / HF_FAMILY_SIZE), ".6f")


def allocation(state: dict) -> dict:
    """What the next exploratory trial must state before it runs: all prior studies and the cumulative nominal sum."""
    return {"nominal_alpha": f"0.05/{HF_FAMILY_SIZE}", "prior_studies": state["studies"],
            "cumulative_nominal": cumulative_nominal(state["exploratory"] + 1), "familywise_control_claimed": False}


def joint_allocation(state: dict, arms: list[dict]) -> dict:
    """Stated before a joint study runs: every new intent adds 0.05/15 at its claim, a comparator is only an exposure."""
    new = sum(a["claim"] == "NEW" for a in arms)
    return {"nominal_alpha": f"0.05/{HF_FAMILY_SIZE}", "prior_studies": state["studies"], "new_intents": new, "repeated_exposures": len(arms) - new,
            "cumulative_nominal": cumulative_nominal(state["exploratory"] + new), "familywise_control_claimed": False}


def trial_record(card: dict, state: dict, source_verdicts: dict, pilot: dict, created_at: str, mission_sha256: str) -> dict:
    trial = {"schema_id": TRIAL_SCHEMA, "card_id": card["card_id"], "family": card["family"], "lane": card["lane"],
             "trial_ordinal": len(state["trials"]), "parameters": card["parameters"], "metric": card["metric"],
             "family_size": HF_FAMILY_SIZE if card["lane"] == LANE_HF else len(ME.POINTS[card["mechanism"]]) if card["lane"] == LANE_MECHANISM else 1,
             "sources": {sid: source_verdicts[sid]["verdict_sha256"] for sid in card["required_sources"]},
             "holdout": card["holdout"], "pilot_id": pilot["pilot_id"], "budget_seconds": pilot["cycle_budget_seconds"],
             "created_at": created_at, "mission_sha256": mission_sha256}
    if state["rules"] is not None:
        kind = "INTAKE" if card["lane"] == LANE_INTAKE else "MECHANISM" if card["lane"] == LANE_MECHANISM else "JOINT" if card["origin"] == "PLANNED_STUDY" else "ORDINARY"
        trial.update(schema_id=TRIAL_SCHEMA_V3, kind=kind)
        if kind == "JOINT":
            trial.update(evidence_label=EXPLORATORY, falsifier=joint_falsifier(card["mechanism"]), allocation=joint_allocation(state, card["parameters"]["arms"]))
        if kind == "MECHANISM":
            trial.update(evidence_label=EXPLORATORY, falsifier=RO.BY_MECHANISM[card["mechanism"]]["falsifier"], after_hour=after_hour(state, card["mechanism"]),
                         observations_sha256=source_verdicts[ME.SOURCES[card["mechanism"]]]["observations_sha256"])  # the admitted bytes themselves
    elif "max_spread" in card["parameters"]:
        trial.update(evidence_label=EXPLORATORY, falsifier=SUCCESSOR["falsifier"], allocation=allocation(state))
    return {"trial_id": sha(canonical(trial)), "trial": trial}


def mechanism_protocol(trial_id: str, trial: dict) -> bytes:
    return canonical({"schema_id": ME.PROTOCOL_SCHEMA, "card_id": trial["card_id"], "trial_id": trial_id, "observations_sha256": trial["observations_sha256"], **trial["parameters"]})


def mechanism_result(trial_id: str, trial: dict, data: bytes) -> dict:
    """Everything a mechanism outcome keeps, computed from its one stored receipt."""
    out = {"receipt_sha256": sha(data), "mechanism_result": None}
    try:
        report = json.loads(data)
        _require(type(report) is dict and report.get("protocol_sha256") == sha(mechanism_protocol(trial_id, trial))
                 and report.get("observations_sha256") == trial["observations_sha256"], "RECEIPT_INVALID")
        found = ME.result(report, trial_id, trial["parameters"]["mechanism"], trial["after_hour"], out["receipt_sha256"])
    except (CycleStop, ValueError, RecursionError):
        return {**out, "outcome": "INCONCLUSIVE", "reasons": ["RECEIPT_INVALID"]}
    outcome, reasons = ME.outcome(found)
    return {**out, "mechanism_result": found, "outcome": outcome, "reasons": reasons}


def study_protocol(trial_id: str, trial: dict, plan_sha256: str) -> bytes:
    p = trial["parameters"]
    if trial.get("kind") == "JOINT":
        return canonical({"schema_id": "s10-cap-hf-l2-study-protocol", "version": RO.protocol_version(p["arms"]), "card_id": trial["card_id"], "trial_id": trial_id,
                          "plan_sha256": plan_sha256, "dates": list(p["dates"]), "grid_seconds": 30, "fresh_seconds": 5,
                          "family_size": trial["family_size"], "arms": p["arms"]})
    extra = {"max_spread": p["max_spread"]} if "max_spread" in p else {}
    return canonical({"schema_id": "s10-cap-hf-l2-study-protocol", "version": 2 if extra else 1, **extra, "card_id": trial["card_id"],
                      "trial_id": trial_id, "plan_sha256": plan_sha256, "dates": list(p["dates"]),
                      "threshold": p["threshold"], "horizon_seconds": p["horizon_seconds"], "grid_seconds": 30,
                      "fresh_seconds": 5, "family_size": trial["family_size"]})


def study_outcome(report: object, trial_id: str, exploratory: bool = False) -> tuple[str, list[str]]:
    """Map one write-once study report to exactly one outcome. Fees stay UNKNOWN; nothing is filled in. A successor
    report must carry the exploratory label and can never become a promising result."""
    _require(type(report) is dict and report.get("command") == "study" and type(report.get("study")) is dict
             and report["study"].get("trial_id") == trial_id
             and report["study"].get("evidence_label") == (EXPLORATORY if exploratory else None), "RECEIPT_INVALID")
    verdict = report.get("verdict")
    if verdict == "INADEQUATE_DATA":
        return "NOT_TESTABLE", ["INADEQUATE_DATA"]
    test = report.get("test") or {}
    if verdict == "NO_SIGNAL":
        scored = test.get("signals_scored")
        if type(scored) is not int or scored < report["study"].get("min_signals", 100):
            return "INCONCLUSIVE", ["TOO_FEW_SIGNALS"]
        return "REJECTED", ["NO_SIGNAL_AT_FAMILY_LEVEL"]
    _require(verdict == "SIGNAL_DEVELOPMENT_ONLY", "RECEIPT_INVALID")
    try:
        net = report["economics"]["100"]["adverse"]["0.01"]
    except (KeyError, TypeError):
        net = None
    if net is None:
        return "INCONCLUSIVE", ["ECONOMICS_UNAVAILABLE", "FEES_UNKNOWN"]
    if isinstance(net, (int, float)) and not isinstance(net, bool) and net > 0:
        if exploratory:  # used data: a positive figure is a lead for fresh data, not a promotion
            return "INCONCLUSIVE", [EXPLORATORY, "GROSS_POSITIVE_AFTER_ADVERSE", "FEES_UNKNOWN"]
        return "PROMISING_RESEARCH_ONLY", ["SIGNAL_AT_FAMILY_LEVEL", "GROSS_POSITIVE_AFTER_ADVERSE", "FEES_UNKNOWN"]
    return "REJECTED", ["EXECUTION_UNECONOMIC", "FEES_UNKNOWN"]


PAIRED_SCHEMA = "s10-cap-hf-l2-paired-economics-v1"
PAIRED_SCHEMA_V2 = "s10-cap-hf-l2-paired-economics-v2"
PAIRED_BOUND = ("protocol_sha256", "plan_sha256", "external_dataset_id", "fees")  # equal to the report itself
PAIRED_STUDY = ("card_id", "trial_id", "threshold", "horizon_seconds")  # equal to the report's study
POPULATION = ("scheduled", "excluded", "abstained", "filtered", "censored", "scored", "unpriced_entry", "unpriced_exit", "priced")
PAIRED_KEYS = frozenset({"schema_id", "report_sha256", "notional_usdc", "fill_rule", "spread_rule", "opportunities_sha256",
                         "population", "hours", *PAIRED_BOUND, *PAIRED_STUDY})


TOO_THIN = ("STUDY_NOT_ADEQUATE", "PRICED_SAMPLE_TOO_SMALL", "PRICED_COVERAGE_TOO_LOW")  # a sound receipt with little support


_clustered = RO.clustered


def _paired_facts(report: dict, receipt_sha256: str, paired: bytes | None, kind: str | None = None) -> dict:
    _require(paired is not None, "PAIRED_EVIDENCE_MISSING")
    try:
        p = json.loads(paired)
        study, test, taker = report["study"], report["test"], report["economics"]["100"]
        joint = kind == "JOINT"
        second = kind is None and "max_spread" in study  # a version 3 trial is told apart by its kind only
        _require(set(p) == PAIRED_KEYS | ({"intent_id"} if joint else set()) and p["schema_id"] == (PAIRED_SCHEMA_V2 if joint else PAIRED_SCHEMA)
                 and (not joint or p["intent_id"] == study["arms"][0]["intent_id"]) and p["report_sha256"] == receipt_sha256
                 and all(p[k] == report[k] for k in PAIRED_BOUND) and all(p[k] == study[k] for k in PAIRED_STUDY)
                 and (p["notional_usdc"], p["fill_rule"]) == ("100", RO.FILL_RULE if joint else "EXACT_V2" if second else "ROUNDED_V1")
                 and re.fullmatch(r"[0-9a-f]{64}", p["opportunities_sha256"])
                 and (not joint or p["spread_rule"] == f"maximum quoted spread {study['arms'][0]['max_spread'] or 'none'}"), "PAIRED_EVIDENCE_INVALID")
        # Every scheduled point is in exactly one place, and the report counted the same ones.
        q, gross = p["population"], taker["gross_per_share"]
        fates = ("excluded", "abstained", "filtered", "censored", "scored", *(("feature_missing",) if joint else ()))
        _require(set(q) == {*POPULATION, *fates} and all(type(v) is int and v >= 0 for v in q.values())
                 and q["scheduled"] == sum(q[k] for k in fates)
                 and q["scored"] == q["unpriced_entry"] + q["unpriced_exit"] + q["priced"]
                 and q["scheduled"] == report["grid"]["scheduled_points"] and q["excluded"] == q["scheduled"] - report["grid"]["valid_pairs"]
                 and (q["censored"], q["scored"]) == (test["signals_censored"], test["signals_scored"])
                 and q["filtered"] == (report["spread_filter"]["signals_skipped"] if second else report["arm_filter"]["filtered"] if joint else 0)
                 and (not joint or q["feature_missing"] == report["arm_filter"]["feature_missing"])
                 and q["scored"] - q["priced"] == taker["depth_short_or_censored"], "PAIRED_POPULATION_MISMATCH")
        hours = [(h, n, float(m), float(g)) for h, n, m, g in p["hours"]]
        _require(all(type(h) is int and type(n) is int and n > 0 and math.isfinite(m) and math.isfinite(g) for h, n, m, g in hours)
                 and [h[0] for h in hours] == sorted({h[0] for h in hours}) and sum(h[1] for h in hours) == q["priced"], "PAIRED_POPULATION_MISMATCH")
        z = study["z"]

        def reconciled() -> None:
            """The sums belong to this report. It rounds its means to 8 places."""
            _require(type(z) is float and math.isfinite(z) and z > 0, "PAIRED_EVIDENCE_INVALID")
            if not q["priced"]:
                _require(gross is None, "PAIRED_POPULATION_MISMATCH")
                return
            means = [sum(h[i] for h in hours) / q["priced"] for i in (2, 3)]
            _require(abs(means[1] - gross["mean"]) < 2e-8 and (q["priced"] != q["scored"] or abs(
                means[0] - test["mean_signed_markout"]["mean"]) < 2e-8), "PAIRED_POPULATION_MISMATCH")
            _require(all(m - g > 0 for _h, _n, m, g in hours), "PAIRED_COST_NOT_POSITIVE")
        if joint:
            reconciled()  # before the support limits, so that a thin receipt never hides a foreign one
        _require(report["verdict"] != "INADEQUATE_DATA", "STUDY_NOT_ADEQUATE")
        _require(q["priced"] >= study["min_signals"] and len(hours) > 1, "PRICED_SAMPLE_TOO_SMALL")
        _require(2 * q["priced"] > q["scored"], "PRICED_COVERAGE_TOO_LOW")
        markout, gain = _clustered([(n, m) for _h, n, m, _g in hours], z), _clustered([(n, g) for _h, n, _m, g in hours], z)
        if not joint:
            reconciled()  # after the figures: recorded versions keep their exact codes
        net = taker["adverse"]["0.01"]
        _require(type(net) is float and math.isfinite(net), "PAIRED_EVIDENCE_INVALID")
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        raise CycleStop("PAIRED_EVIDENCE_INVALID") from None

    def cents(value: float) -> float:
        return round(value * 100, 4)
    return {"paired_sha256": sha(paired), "gross_markout_cents": cents(markout[0]), "markout_lower_cents": cents(markout[1]),
            "markout_upper_cents": cents(markout[2]), "round_trip_cost_cents": cents(markout[0] - gain[0]), "gap_cents": cents(-gain[0]),
            "gap_low_cents": cents(-gain[2]), "gap_high_cents": cents(-gain[1]), "net_after_adverse_cents": cents(net),
            "signals": q["scored"], "priced_signals": q["priced"], "unpriced_exits": q["unpriced_exit"], "fees": "UNKNOWN",
            # Version 3 keeps the unrounded bounds, because the hurdle is strict.
            **({} if kind is None else {"gross_lower_usdc_per_share": repr(gain[1]), "gross_upper_usdc_per_share": repr(gain[2])})}


def economic_evidence(report: dict, receipt_sha256: str, paired: bytes | None, kind: str | None = None) -> tuple[dict | None, str | None]:
    """(figures in cents per share, None), or (None, code) when the matched evidence is missing, not proven or too thin.

    Markout, cost and gross are all taken over the same priced opportunities of the bound second receipt of the same
    study. The cost is what a 100 USDC taker entry and exit gave up against the midpoint; the gap interval is that of
    the paired gross itself. Opportunities without a displayed fill are counted, never valued; fees are not included."""
    try:
        return _paired_facts(report, receipt_sha256, paired, kind), None
    except CycleStop as stop:
        return None, str(stop)


def qualified_outcome(outcome: str, reasons: list[str], economics: dict | None, code: str | None) -> tuple[str, list[str]]:
    """The version 3 rule: an otherwise promising study needs valid matched evidence whose lower gross bound is above the hurdle."""
    if outcome != "PROMISING_RESEARCH_ONLY":
        return outcome, reasons
    if economics is None:
        return "INCONCLUSIVE", ["MATCHED_EVIDENCE_REQUIRED", str(code), "FEES_UNKNOWN"]
    if not float(economics["gross_lower_usdc_per_share"]) > HURDLE:
        return "INCONCLUSIVE", ["GROSS_LOWER_BOUND_NOT_ABOVE_HURDLE", "FEES_UNKNOWN"]
    return outcome, [*reasons, "PAIRED_LOWER_BOUND_ABOVE_HURDLE"]


def joint_outcome(comparison: dict | None, code: str | None) -> tuple[str, list[str]]:
    """Never promising: a rejection of the exact challenger on this cohort, or an exploratory diagnostic."""
    if comparison is None:
        return "INCONCLUSIVE", [str(code), EXPLORATORY]
    extra = ["POINT_FALSIFIED"] if (comparison["persistence"] or {}).get("status") == "POINT_FALSIFIED" else []
    named = [comparison["result"], *([comparison["code"]] if comparison["code"] else []), *extra, EXPLORATORY, "FEES_UNKNOWN"]
    return "REJECTED" if comparison["result"] == "NO_IMPROVEMENT" else "INCONCLUSIVE", named


def study_result(trial_id: str, trial: dict, data: bytes, paired: bytes | None, joint: bytes | None) -> dict:
    """Everything a version 3 study outcome keeps, computed from the stored receipts only. The two receipts of a joint
    study are one evidence set: one that is missing, foreign or inconsistent leaves no figure and no comparison, only
    INCONCLUSIVE with its code. A sound but thin set is still compared."""
    kind, digest = trial["kind"], sha(data)
    out = {"receipt_sha256": digest, "paired_sha256": None if paired is None else sha(paired), "joint_sha256": None if joint is None else sha(joint),
           "economics": None, "economics_code": "RECEIPT_INVALID", "comparison": None}
    try:
        report = json.loads(data)
        _require(type(report) is dict and type(report.get("study")) is dict and (kind == "JOINT" or joint is None)
                 and report.get("protocol_sha256") == sha(study_protocol(trial_id, trial, report.get("plan_sha256")))
                 and report["study"].get("arms") == (trial["parameters"]["arms"] if kind == "JOINT" else None)
                 and (kind == "JOINT" or "max_spread" not in report["study"]), "RECEIPT_INVALID")
        outcome, reasons = study_outcome(report, trial_id, kind == "JOINT")
    except (CycleStop, ValueError, RecursionError):
        return {**out, "outcome": "INCONCLUSIVE", "reasons": ["RECEIPT_INVALID"]}
    out["economics"], out["economics_code"] = economic_evidence(report, digest, paired, kind)
    if kind == "ORDINARY":
        outcome, reasons = qualified_outcome(outcome, reasons, out["economics"], out["economics_code"])
    else:
        try:
            _require(out["economics_code"] in (None, *TOO_THIN), str(out["economics_code"]))
            receipt = RO.check_joint(joint, report=report, report_sha256=digest, trial_id=trial_id, arms=trial["parameters"]["arms"])
            _same_challenger(receipt["arms"][0], paired)
            if reasons != ["INADEQUATE_DATA"]:
                out["comparison"] = RO.compare(receipt, out["joint_sha256"], report["study"]["z"])
                outcome, reasons = joint_outcome(out["comparison"], None)
        except CycleStop as stop:
            out.update(economics=None, economics_code=str(stop), comparison=None)
            outcome, reasons = joint_outcome(None, str(stop))
    return {**out, "outcome": outcome, "reasons": reasons}


def _same_challenger(arm: dict, paired: bytes) -> None:
    """Both receipts describe the same challenger: the same count in every state and the same hourly sums."""
    try:
        p = json.loads(paired)
        same = p["hours"] == arm["hours"] and all(p["population"][k] == arm["states"][k] for k in RO.STATES)
    except (KeyError, TypeError, ValueError):
        same = False
    _require(same, "JOINT_CHALLENGER_MISMATCH")


BATCH_SCHEMA_V2, BATCH_SCHEMA_V3 = "s10-hermes-specialist-batch-receipt-v2", "s10-hermes-specialist-batch-receipt-v3"
BATCH_SCHEMA_V4 = "s10-hermes-specialist-batch-receipt-v4"  # version 3 plus the notes, codes and tokens of each role
REAL_MODE = "PROTECTED_CUSTODY_REAL"  # the mode of a set that used the real custody route
CASE_SCHEMA_V3 = "s10-hermes-role-batch-case-v3"  # the case that may carry one working note for each role


def intake_outcome(verified: object, batch: object, set_entry: dict, batch_sha256: str | None = None, second: bool = False) -> tuple[str, list[str], list[dict], dict | None]:
    """A verified owner-run set adds its completed plans as proposals; the intake itself is never a backtest. ``second``:
    the rules of a version 2 pilot, the only ones under which a typed hypothesis of a version 2 receipt is read."""
    _require(type(verified) is dict and verified.get("status") == "VERIFIED" and verified.get("set_id") == set_entry["set_id"]
             and type(batch) is dict and batch.get("set_sha256") == set_entry["set_sha256"]
             and type(batch.get("results")) is list, "RECEIPT_INVALID")
    typed = batch.get("schema_id") in (BATCH_SCHEMA_V2, BATCH_SCHEMA_V3, BATCH_SCHEMA_V4)
    _require(not typed or batch_sha256 is not None and verified.get("batch_sha256") == batch_sha256, "RECEIPT_INVALID")
    proposals = [{"receipt_id": r["receipt_id"], "plan_sha256": r["plan_sha256"], "mode": batch.get("mode"),
                  "structured": None, **({k: r[k] for k in ("case_sha256", "proposal_sha256", "hypothesis")} | {"structured": r["proposal"]} if typed and second else {})}
                 for r in batch["results"] if type(r) is dict and r.get("status") == "RUN_COMPLETE"
                 and isinstance(r.get("receipt_id"), str) and isinstance(r.get("plan_sha256"), str)]
    counts = None
    if typed and second:
        kinds = [r["hypothesis"] for r in batch["results"]]
        counts = {"plans": len(kinds), **{k: kinds.count(k) for k in HYPOTHESIS_STATUSES}}
        _check_counts(counts)
    return "NOT_TESTABLE", ["ADVISORY_RECEIPTS_ARE_NOT_BACKTESTS"], proposals, counts


RESULT_STATE = {"NOT_TESTABLE": "DATA_INSUFFICIENT", "INCONCLUSIVE": "DATA_INSUFFICIENT",
                "PROMISING_RESEARCH_ONLY": "RESEARCH_SUPPORTIVE"}


def intake_exchange(batch: dict) -> list[dict] | None:
    """What the plans of one verified version 3 or 4 set said to each other; None for an older receipt."""
    if batch.get("schema_id") not in (BATCH_SCHEMA_V3, BATCH_SCHEMA_V4):
        return None
    return SD.check_exchange([{k: r[k] for k in SD.ROW_KEYS} for r in batch["results"]])


def intake_learning(batch: dict) -> dict | None:
    """Which note each role had and how the native checks took its answer, for every plan of a version 4 set that ran. A set
    that did not use the real custody route is marked so and never counts as evidence for a lesson."""
    if batch.get("schema_id") != BATCH_SCHEMA_V4:
        return None
    return RA.check_learning({"real": batch.get("mode") == REAL_MODE, "rows": [{"plan_sha256": r["plan_sha256"], **r["role_learning"]} for r in batch["results"] if r["role_learning"] is not None]})


def episode_input(trial_id: str, trial: dict, outcome: str, reasons: list[str], receipt_sha256: str | None,
                  candidate_id: str, predecessor_episode_id: str | None, as_of: str) -> dict:
    """Mapping for the native ``build_research_episode`` (learning record of one trial outcome)."""
    state = RESULT_STATE.get(outcome) or ("EXECUTION_UNECONOMIC" if "EXECUTION_UNECONOMIC" in reasons
                                          else "HYPOTHESIS_FALSIFIED")
    p = trial["parameters"]
    joint = trial.get("kind") == "JOINT"
    finding = [f"Preregistered study outcome {outcome}: " + ", ".join(reasons)]
    successor = "max_spread" in p or joint
    question = (f"Does the {p['mechanism']} challenger ({p['lever']}) pay more per intended 100 USDC decision than its measured parent and no trade "
                f"on the common known points of both development dates?") if joint else (f"Does top-of-book imbalance at threshold {p['threshold']} pay after costs over {p['horizon_seconds']} s when "
                f"the quoted spread is at most {p['max_spread']}, on the internal forward split?") if successor else (
                f"Does top-of-book imbalance at threshold {p['threshold']} predict the {p['horizon_seconds']} s "
                f"midpoint markout on HF-L2 development dates at the family level?")
    return {"episode_version": "1", "candidate_id": candidate_id, "hypothesis_family_id": trial["family"],
            "predecessor_episode_id": predecessor_episode_id, "reopened_episode_id": None, "result_state": state,
            "confidence_label": "low", "evidence_lanes": ["MICROSTRUCTURE"],
            "exact_scope": {"lane": "research_cycle", "card_id": trial["card_id"], "trial_id": trial_id,
                            **({"mission_sha256": trial["mission_sha256"]} if "mission_sha256" in trial else {})},
            "evidence_regime": {"kind": "retrospective", "evidence_level": "deterministic_development_study",
                                "decision": outcome},
            "research_question": question, "thesis": "Autonomous cycle trial over admitted development data.",
            "tested_assumptions": [question],
            "evidence_for": finding if outcome == "PROMISING_RESEARCH_ONLY" else [],
            "evidence_against": finding if outcome == "REJECTED" else [],
            "uncertainties": ["Development data only; challenge window sealed", "Fees unknown"],
            "known_missing_data": ["Historical fee facts"], "falsification_checks_performed":
                [f"Nominal level 0.05/{trial['family_size']}, cumulative {trial['allocation']['cumulative_nominal']}, no familywise claim"
                 if successor else f"Bonferroni level 0.05/{trial['family_size']}", "Preregistered closed parameter point"],
            "limitations": ["Not a qualification, fill or profit claim"] + ([EXPLORATORY] if successor and EXPLORATORY not in reasons
                                                                           else []) + list(reasons),
            "what_would_change_the_conclusion": ["Independent validation on unseen data"],
            "suggested_next_research_steps": ["Independent qualification only for PROMISING_RESEARCH_ONLY"],
            "source_reference_ids": [], "deterministic_evidence_refs": [f"research-cycle-trial:sha256:{t}" for t in (trial_id, *([p["parent_trial_id"] if joint else p["successor_of"]] if successor else []))],
            "material_change_basis": [], "producer_type": "DETERMINISTIC_ANALYSIS",
            "producer_version": "s10-research-cycle-1",
            "producer_receipt_ref": None if receipt_sha256 is None else f"hf-l2-study:sha256:{receipt_sha256}",
            "research_as_of": as_of, "creation_provenance": "S10 autonomous research cycle",
            "human_review_required": True}


def inbox_record(trial_id: str, trial: dict, outcome: str, reasons: list[str], receipt_sha256: str | None) -> dict:
    return {"schema_id": INBOX_SCHEMA, "trial_id": trial_id, "card_id": trial["card_id"], "family": trial["family"],
            "outcome": outcome, "reasons": list(reasons), "receipt_sha256": receipt_sha256, "status": "PENDING_REVIEW"}


def handoff_record(trial_id: str, trial: dict, receipt_sha256: str, reasons: list[str]) -> dict:
    return {"schema_id": HANDOFF_SCHEMA, "status": "PENDING_INDEPENDENT_QUALIFICATION", "trial_id": trial_id,
            "card_id": trial["card_id"], "family": trial["family"], "family_size": trial["family_size"],
            "receipt_sha256": receipt_sha256, "limitations": ["development data only", "fees unknown",
                                                              "not a qualification candidate"] + list(reasons),
            "approved": False}


def handoff_record_v2(trial_id: str, trial: dict, o: dict) -> dict:
    """A pending request for independent review with its matched evidence; the cycle can never approve it."""
    e = o["economics"]
    return {"schema_id": HANDOFF_SCHEMA_V2, "status": "PENDING_INDEPENDENT_QUALIFICATION", "trial_id": trial_id, "card_id": trial["card_id"],
            "family": trial["family"], "family_size": trial["family_size"], "receipt_sha256": o["receipt_sha256"], "paired_sha256": o["paired_sha256"],
            "scored_signals": e["signals"], "priced_signals": e["priced_signals"], "unpriced_exits": e["unpriced_exits"],
            "unpriced_entries": e["signals"] - e["priced_signals"] - e["unpriced_exits"],
            "paired_gross_interval_usdc_per_share": [e["gross_lower_usdc_per_share"], e["gross_upper_usdc_per_share"]],
            "hurdle_usdc_per_share": str(HURDLE), "fees": "UNKNOWN", "approved": False,
            "limitations": ["development data only", "fees unknown", "not a qualification candidate", *o["reasons"]]}


# ------------------------------------------------------------------ improvement lineage

INCUMBENT = {"schema_id": "s10-research-incumbent-v1", "kind": "NO_TRADE"}


def incumbent_reasons(evidence_class: str, delta: float | None, sample_ok: bool, cost_known: bool) -> list[str]:
    """Why the incumbent stays. Used development data alone is always a reason, whatever the figure."""
    return [code for code, applies in (("USED_DEVELOPMENT_DATA", evidence_class != "INDEPENDENT_PROSPECTIVE"),
                                       ("NOT_MEASURED", delta is None), ("LOSS", delta is not None and delta < 0),
                                       ("TIE", delta == 0), ("SMALL_SAMPLE", not sample_ok), ("COST_UNKNOWN", not cost_known))
            if applies]


def improvement_records(state: dict) -> list[dict]:
    """One record per finished cycle, chained: a measured gain waiting for independent review, or a reasoned
    NO_CHANGE. A pure projection of the ledger, so no cycle can write, approve or reorder one."""
    out: list[dict] = []
    for o in sorted(state["outcomes"].values(), key=lambda o: o["ordinal"]):
        if "economics" not in o:
            continue  # recorded before this package: its bytes and files stay as they were
        trial, e = state["trials"][o["trial_id"]]["trial"], o["economics"]
        delta = None if e is None else e["net_after_adverse_cents"]
        kind = trial.get("kind")
        if o.get("mechanism_result") is not None:  # the best point, already after displayed cost, verified fees and one cent
            leads = [p["net_cents"] for p in o["mechanism_result"]["points"] if p["net_cents"] is not None]
            delta = max(leads, default=None)
        gain = delta is not None and delta > 0 and (kind is None or o["outcome"] == "PROMISING_RESEARCH_ONLY"
                                                    or (o["comparison"] or {}).get("result") == "LEAD_FOR_FRESH_DATA" or o["reasons"] == ["LEAD_FOR_FRESH_DATA"])
        baseline = sha(canonical(INCUMBENT))
        out.append({"schema_id": IMPROVEMENT_SCHEMA, "version": len(out) + 1, "trial_id": o["trial_id"],
                    "previous_sha256": sha(canonical(out[-1])) if out else GENESIS, "baseline_sha256": baseline,
                    "candidate_sha256": sha(canonical({k: trial[k] for k in ("card_id", "lane", "parameters")})),
                    "evidence_class": "USED_DEVELOPMENT_DATA", "measured_delta_cents": delta,
                    "paired_rule": "JOINT_COMMON_KNOWN_POINTS" if kind == "JOINT" else "NOT_APPLICABLE_MARKOUT_STUDY",
                    "regression_tests": list(REGRESSION_TESTS if kind is None else REGRESSION_TESTS_V3),
                    "decision": "IMPROVEMENT_PROPOSED" if gain else "NO_CHANGE",
                    "status": "PENDING_INDEPENDENT_REVIEW" if gain else "NO_CHANGE",
                    "incumbent_stays_because": incumbent_reasons(
                        "USED_DEVELOPMENT_DATA", delta, not {"TOO_FEW_SIGNALS", "INADEQUATE_DATA", "INSUFFICIENT_EVIDENCE"} & set(o["reasons"]), False),
                    "incumbent_after_sha256": baseline, "rollback_sha256": baseline, "approved": False, "authorizes": "NOTHING"})
    return out


def check_improvements(data: bytes, state: dict) -> None:
    """The stored lineage must be exactly the ledger's own projection; a shorter one is stale, anything else forged."""
    expected = b"".join(canonical(r) + b"\n" for r in improvement_records(state))
    if data != expected:
        raise CycleStop("IMPROVEMENT_STALE" if expected.startswith(data) else "IMPROVEMENT_FORGED")


def restore_incumbent(record: dict, previous: dict) -> dict:
    """The exact previous identity, or a refusal when it is not the one the record was built on."""
    _require(sha(canonical(previous)) == record["rollback_sha256"] == record["baseline_sha256"], "ROLLBACK_NOT_RESTORED")
    return previous


def next_tick_utc(now_ns: int) -> str:
    seconds = now_ns // 1_000_000_000
    return ns_utc((seconds // INTERVAL_SECONDS + 1) * INTERVAL_SECONDS * 1_000_000_000)
