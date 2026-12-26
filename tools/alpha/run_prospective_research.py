"""Operator of the mechanism studies and of the registered prospective comparison (S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01).

  complement-observations --root ROOT --hours H [H ...] [--fees FILE] --out FILE
                      both tokens of every binary market in used development hours, as one observation document
  mechanism-study     --observations FILE --protocol FILE --protocol-sha256 HEX --out FILE
                      every closed point of one mechanism; the research cycle runs exactly this command
  accrue              --root ROOT --inventory FILE --source-id ID --revision REV --feed NAME [--feed NAME ...]
                      adds the complete hours below ROOT/raw/REV to the inventory; repeat it after any interruption. The feeds
                      are declared once, at the first call; an hour without a file of each is incomplete
  facts               --inventory FILE [--rights-record FILE --rights-document FILE] [--fees-record FILE --fees-document FILE]
                      takes rights and dated fees only from an owner record about this source and the bytes of its document
  readiness           --inventory FILE --read-hours FILE
  freeze              --inventory FILE --read-hours FILE --seed N --study DIR
  view                --root ROOT --study DIR --inventory FILE --part search|confirmation --out DIR
                      an own data root with only those hours; the confirmation part also needs the CHOICES
  nominate            --study DIR --inventory FILE --arm BASELINE|ADAPTIVE --state-root DIR --view DIR [--cpu-seconds N]
  open                --study DIR --inventory FILE --read-hours FILE CHOICES
  conclude            --study DIR --inventory FILE CHOICES [--view DIR] [--workers N]
                      runs the native evaluator itself on the opened hours; it takes no report from anyone
  CHOICES are         --search-view DIR --baseline-state ROOT --adaptive-state ROOT
                      both choices are worked out again from them at every step after the search

DIR of one study holds write-once records chained by digest: plan, two nominations, opening, the confirmation receipts, result.
Beside the inventory lie one plan, one opening and one result of it, so a record deleted in DIR does not give a second try.
The tool makes no network request, starts no cycle, and prints one JSON line of codes, counts and digests without paths or rows.

What stays a control of the operator, because one person who can write every file could also rewrite every digest: the clock, the
list of read hours, one single copy of the inventory with the records beside it, the ledgers in the state roots of the arms, and
that nobody opens the raw folder outside a view.

Exit codes: 0 done (also a recorded BLOCKED), 1 refused, 2 usage.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from src.data_layer.analytical_research import hf_l2 as H  # noqa: E402
from src.data_layer.analytical_research import mechanism_evaluators as ME  # noqa: E402
from src.data_layer.analytical_research import prospective_protocol as PP  # noqa: E402
from src.data_layer.analytical_research import research_cycle as RC  # noqa: E402
from src.data_layer.analytical_research import research_optimization as RO  # noqa: E402
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha  # noqa: E402

MAX_BYTES = 256 << 20
USED_DATES = ("2026-11-18", "2026-11-19")  # read development days; fixed here so that registering a later source cannot make them fresh
SEALED = (*RC.SEALED_FIXED, "2026-11-16", "2026-11-17")  # the read seed hour of 22 November stays sealed here as well
PLAN_SCHEMA = "s10-cap-hf-l2-research-01-acquisition-plan"
SOURCE_JSON = {"status": "ADMITTED_FOR_RESEARCH", "canonical_pit": False}


def _now() -> str:
    return datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path, code: str) -> bytes:
    try:
        _require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_BYTES, code)
        return path.read_bytes()
    except OSError:
        raise CycleStop(code) from None


def _json(path: Path, code: str) -> object:
    try:
        return json.loads(_read(path, code))
    except (ValueError, RecursionError):
        raise CycleStop(code) from None


def _place(path: Path, data: bytes) -> bool:
    """Write once and whole: the name appears only after all bytes are on the disk. False if the name is taken."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    with open(tmp, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.link(tmp, path)
        return True
    except FileExistsError:
        return False
    finally:
        tmp.unlink()


def _write_new(path: Path, value: object) -> str:
    data = canonical(value) + b"\n"
    _require(_place(path, data), "OUTPUT_EXISTS")
    return sha(data)


def _digest_file(path: Path) -> str:
    _require(path.is_file() and not path.is_symlink(), "SOURCE_FILE_INVALID")
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def evaluator_sha256() -> str:
    """All Python code below src and tools: a changed helper of the evaluator cannot finish a frozen study either."""
    files = sorted((p.relative_to(REPO).as_posix(), p) for folder in ("src", "tools") for p in (REPO / folder).rglob("*.py"))
    return sha(canonical([[name, sha(p.read_bytes().replace(b"\r\n", b"\n"))] for name, p in files]))


# ------------------------------------------------------------------ mechanism studies

def cmd_study(args) -> dict:
    raw, observations = _read(args.protocol, "PROTOCOL_INVALID"), _read(args.observations, "OBSERVATIONS_UNREADABLE")
    _require(sha(raw) == args.protocol_sha256, "PROTOCOL_DIGEST_MISMATCH")
    try:
        protocol, value = json.loads(raw), json.loads(observations)
    except (ValueError, RecursionError):
        raise CycleStop("OBSERVATIONS_INVALID") from None
    _require(type(protocol) is dict and set(protocol) == {"schema_id", "card_id", "trial_id", "mechanism", "points_sha256", "source_sha256", "observations_sha256"}
             and protocol["schema_id"] == ME.PROTOCOL_SCHEMA and type(protocol["mechanism"]) is str and protocol["mechanism"] in ME.POINTS
             and protocol["points_sha256"] == ME.points_sha256(protocol["mechanism"]), "PROTOCOL_INVALID")
    _require(sha(observations) == protocol["observations_sha256"], "OBSERVATIONS_NOT_ADMITTED")  # these exact bytes were admitted for this trial
    _require(type(value) is dict and value.get("mechanism") == protocol["mechanism"], "OBSERVATIONS_INVALID")
    period = value.get("period_hours")
    if type(period) is list and len(period) == 2 and all(type(h) is int for h in period):  # any other form refuses in the study
        starts = [int(PP._hour(f"{d}T00").timestamp()) // 3600 for d in SEALED if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)]
        _require(all(period[1] <= s or s + 24 <= period[0] for s in starts), "SEALED_PERIOD")
    report = ME.study(value, trial_id=protocol["trial_id"], protocol_sha256=args.protocol_sha256, observations_sha256=sha(observations))
    return {"out_sha256": _write_new(args.out, report), "priced": max(p["counts"]["priced"] for p in report["points"])}


def complement_observations(root: Path, hours: list[str], fees: dict | None) -> dict:
    """Used development hours only. Books are kept where the closed points can look, so the document stays small."""
    from tools.alpha import run_hf_l2_research as HF
    _require(hours == sorted(set(hours)) and all(h[:10] in USED_DATES for h in hours), "HOURS_NOT_DEVELOPMENT_DATA")
    first = [int(PP._hour(h).timestamp()) // 3600 for h in hours]
    _require(first == list(range(first[0], first[0] + len(first))), "HOURS_NOT_CONSECUTIVE")
    sources = [s for s in HF.sources_from_plan(root) if "T".join(s.object_name.removesuffix(".parquet").split("/")[-2:]) in hours]
    dataset = HF.load_dataset(sources, 1)
    lags = sorted({p["latency_ms"] for p in ME.POINTS[ME.LINKED]})
    lines: dict[str, list] = {token: [] for _m, pair in dataset.market_tokens for token in pair}
    for e in dataset.books:
        if e.valid and e.asset_id in lines:
            lines[e.asset_id].append((-(-e.availability_time_ns // 1_000_000), e))  # rounded up: never known earlier than it was
    books = []
    for token, rows in lines.items():
        rows.sort(key=lambda r: r[0])
        times, keep = [r[0] for r in rows], {}
        for grid in range(first[0] * ME.HOUR_MS, (first[-1] + 1) * ME.HOUR_MS, ME.GRID_MS):
            for at in (bisect_right(times, grid) - 1, *(bisect_left(times, grid + lag) for lag in lags)):
                if 0 <= at < len(rows):
                    keep[times[at]] = rows[bisect_right(times, times[at]) - 1][1]
        for at, e in sorted(keep.items()):
            if at < (first[-1] + 1) * ME.HOUR_MS:
                books.append({"leg": token, "event_ms": min(e.event_time_ns // 1_000_000, at), "received_ms": at,
                              "asks": [[str(p), str(s)] for p, s in e.asks], "bids": [[str(p), str(s)] for p, s in e.bids]})
    admission = _json(root / "SOURCE.json", "SOURCE_DESCRIPTOR_INVALID")  # the owner's admission of this source, not its file list
    _require(type(admission) is dict and admission.get("status") == "ADMITTED_FOR_RESEARCH", "RIGHTS_UNRESOLVED")
    return {"schema_id": ME.OBSERVATIONS_SCHEMA, "mechanism": ME.LINKED, "source_id": ME.SOURCES[ME.LINKED], "rights": {"status": "RESOLVED", "evidence_sha256": sha(canonical(admission))},
            "capture": "CONTEMPORANEOUS", "period_hours": [first[0], first[-1] + 1], "fees": {token: fees for token in lines}, "books": books,
            "families": [{"family_id": market, "legs": list(pair), "exhaustive_basis": ME.BASES[0], "rule_sha256": sha(canonical([market, *pair]))} for market, pair in dataset.market_tokens]}


def cmd_observations(args) -> dict:
    fees = None if args.fees is None else _json(args.fees, "FEES_INVALID")
    value = complement_observations(args.root, args.hours, fees)
    ME.check_observations(value)
    return {"out_sha256": _write_new(args.out, value), "families": len(value["families"]), "books": len(value["books"]), "fees": "UNKNOWN" if fees is None else "SUPPLIED"}


# ------------------------------------------------------------------ inventory

def _log(path: Path) -> list[dict]:
    """The chained digests of every state of one inventory. A state follows the one before it, or, after an interruption
    between the two writes, the one before that."""
    log = _json(path.with_name(path.name + ".log"), "INVENTORY_LOG_MISSING")
    _require(type(log) is list and len(log) > 0 and all(type(e) is dict and set(e) == {"at", "facts", "previous_sha256", "inventory_sha256"} and type(e["facts"]) is bool for e in log)
             and log[0]["previous_sha256"] is None and all(b["previous_sha256"] in (a["inventory_sha256"], a["previous_sha256"]) and b["previous_sha256"] and a["at"] <= b["at"]
                                                           for a, b in zip(log, log[1:])), "INVENTORY_LOG_INVALID")
    return log


def _inventory(path: Path, *, writes: str = "") -> dict:
    """Only bytes that this tool wrote last: a first-seen time or a digest edited in place refuses. The state before that one is
    what an interruption leaves; only the step that was interrupted may go on from it, so a copy cannot bring back withdrawn rights."""
    raw, last = _read(path, "PROSPECTIVE_SOURCE_INVALID"), _log(path)[-1]
    _require(sha(raw) == last["inventory_sha256"] or sha(raw) == last["previous_sha256"] and writes == ("facts" if last["facts"] else "accrue"), "INVENTORY_ALTERED")
    return PP.check_source(_json(path, "PROSPECTIVE_SOURCE_INVALID"))


def _store(path: Path, value: dict, *, facts: bool = False) -> None:
    """First the log, then the inventory, each replaced as a whole. An interrupted change of the owner's facts can only be repeated as it was."""
    place, old = path.with_name(path.name + ".log"), path.exists()
    if not old and place.exists():  # interrupted before the first inventory was there: only the same empty one may follow
        log = _log(path)
        _require(len(log) == 1 and log[0]["inventory_sha256"] == sha(canonical(value) + b"\n"), "INVENTORY_MISSING")
        _write_new(path, value)
        return
    kept = _log(path) if old else []
    if facts and sha(_read(path, "PROSPECTIVE_SOURCE_INVALID")) != kept[-1]["inventory_sha256"]:
        _require(sha(canonical(value) + b"\n") == kept[-1]["inventory_sha256"], "INVENTORY_ALTERED")
    log = [*kept, {"at": _now(), "facts": facts, "previous_sha256": sha(_read(path, "PROSPECTIVE_SOURCE_INVALID")) if old else None, "inventory_sha256": sha(canonical(value) + b"\n")}]
    for target, content in ((place, log), (path, value)):
        tmp = target.with_name(f"{target.name}.new")
        tmp.unlink(missing_ok=True)
        _write_new(tmp, content)
        os.replace(tmp, target)


def cmd_accrue(args) -> dict:
    """Files not named ``<feed>/<date>/<hour>.<ext>`` are ignored, so an unfinished download never counts. An hour is complete
    when it has ended and every declared feed has it; a feed that never arrived is a gap, not a smaller source."""
    base = args.root / "raw" / args.revision
    _require(base.is_dir() and not base.is_symlink(), "SOURCE_ROOT_INVALID")
    if not args.inventory.exists():
        _store(args.inventory, PP.new_inventory(args.source_id, args.revision, args.feed or []))  # the declaration comes before the first hour
    inventory = _inventory(args.inventory, writes="accrue")
    _require((inventory["source_id"], inventory["revision"]) == (args.source_id, args.revision), "INVENTORY_OF_ANOTHER_SOURCE")
    feeds, hours, other = set(inventory["feeds"]), {}, set()
    _require(not args.feed or set(args.feed) == feeds, "FEEDS_CHANGED")
    for path in sorted(base.rglob("*")):
        name = path.relative_to(base).as_posix()
        found = PP.FILE.fullmatch(name)
        if found is None or path.is_dir():
            continue
        if found["feed"] not in feeds:
            other.add(found["feed"])
            continue
        row = hours.setdefault(f"{found['date']}T{found['hour']}", {})
        _require(found["feed"] not in row, "HOUR_HELD_TWICE")
        row[found["feed"]] = name
    held = {row["hour"] for row in inventory["hours"]}
    sealed = [h for h in hours if h not in held and any(token in h for token in SEALED)]
    now = _now()
    open_yet = [h for h in hours if h not in sealed and PP._hour(h) + timedelta(hours=1) > PP._at(now, "CLOCK_INVALID")]
    captured = [{"hour": h, "files": [{"path": name, "sha256": _digest_file(base / name)} for name in rows.values()]}
                for h, rows in sorted(hours.items()) if set(rows) == feeds and h not in sealed and h not in open_yet]
    inventory, counts = PP.add_hours(inventory, captured, now)
    _store(args.inventory, inventory)
    return {**counts, "incomplete": sum(set(rows) != feeds for rows in hours.values()), "not_ended": len(open_yet), "sealed_not_opened": len(sealed), "hours": len(inventory["hours"]), "feeds": len(feeds), "undeclared_feeds": len(other)}


def cmd_facts(args) -> dict:
    inventory = _inventory(args.inventory, writes="facts")
    for name, record, document in (("rights", args.rights_record, args.rights_document), ("fees", args.fees_record, args.fees_document)):
        _require((record is None) == (document is None), "RECORD_AND_DOCUMENT_REQUIRED")
        if record is not None:
            inventory[name] = PP.owner_facts(_json(record, "OWNER_RECORD_INVALID"), name.upper(), inventory, sha(_read(document, "OWNER_DOCUMENT_MISSING")), _now())
    _store(args.inventory, PP.check_source(inventory), facts=True)
    return {"rights": inventory["rights"]["status"], "fees": inventory["fees"]["status"]}


def _known_hours(path: Path) -> set:
    """The owner's list of read hours, always with the used development days."""
    value = _json(path, "READ_HOURS_INVALID")
    _require(type(value) is list, "READ_HOURS_INVALID")
    for hour in value:
        PP._hour(hour)
    return set(value) | {f"{d}T{h:02d}" for d in USED_DATES for h in range(24)}


def _registered() -> dict:
    """The one cohort that the evaluator and the cycle of this release accept. A later source needs its own package first."""
    from tools.alpha import run_hf_l2_research as HF
    same = RO.COHORT["dataset_revision"] == H.HF_L2_PINNED_REVISION
    return {"revision": H.HF_L2_PINNED_REVISION if same else None, "dates": sorted(set(RC.HF_DATES) & set(HF.STUDY_DATES))}


# ------------------------------------------------------------------ one registered study

def _record(study: Path, name: str) -> dict:
    value = _json(study / name, "STUDY_RECORD_MISSING")
    _require(type(value) is dict, "STUDY_RECORD_INVALID")
    return value


def _plan(study: Path) -> dict:
    plan = PP.check_plan(_record(study, "plan.json"))
    _require(plan["evaluator_sha256"] == evaluator_sha256() and plan["release_sha"] == _release(), "EVALUATOR_CHANGED")
    return plan


def _nominations(study: Path) -> list[dict]:
    return [_record(study, f"nomination-{arm.lower()}.json") for arm in PP.ARMS]


def _release() -> str:
    from tools.deployment import run_research_cycle as RT
    return RT.active_release()


def _marker(inventory: Path, kind: str = "frozen") -> Path:
    return inventory.with_name(f"{inventory.name}.{kind}")


def _frozen(args) -> dict:
    """The frozen plan, as long as the owner's facts still hold: a withdrawal ends the study at whatever step it is."""
    plan, inventory = _plan(args.study), _inventory(args.inventory)
    _require(_json(_marker(args.inventory), "PLAN_NOT_FROZEN_HERE")["plan"] == plan, "PLAN_ALTERED")
    _require(all(inventory[name][k] == plan[name][k] for name, keys in (("rights", ("status",)), ("fees", ("status", *PP.FEE_KEYS))) for k in keys), "OWNER_FACTS_CHANGED")
    return plan


def _chosen(args) -> tuple[dict, list[dict]]:
    """The frozen plan and both choices, computed again from the finished ledgers: a record written or edited by hand opens,
    shows and concludes nothing."""
    plan, nominations = _frozen(args), _nominations(args.study)
    for arm, root, record in zip(PP.ARMS, (args.baseline_state, args.adaptive_state), nominations):
        _require(root is not None and args.search_view is not None, "CHOICES_REQUIRED")
        _require(record == _choice(plan, arm, root, args.search_view, record.get("cpu_seconds"), record["at"]), "NOMINATION_ALTERED")
    return plan, nominations


def _opened(args) -> tuple[dict, list[dict], dict]:
    """The one opening of this inventory, as recorded beside it."""
    (plan, nominations), opening = _chosen(args), _record(args.study, "opening.json")
    _require(opening == _json(_marker(args.inventory, "opened"), "OPENING_INVALID") == PP.open_confirmation(plan, nominations, _inventory(args.inventory), opening["at"]), "OPENING_INVALID")
    return plan, nominations, opening


def cmd_freeze(args) -> dict:
    """One plan for one inventory. The marker beside it holds the plan and is written first, so a second plan over the same
    hours refuses even from another folder, and an interrupted freeze ends with the plan it had. Keeping copies of the
    inventory apart is the operator's duty."""
    marker, place = _marker(args.inventory), sha(str(args.study.resolve()).encode())
    if marker.exists():
        kept = _json(marker, "INVENTORY_ALREADY_FROZEN")
        _require(kept["study"] == place and kept["plan"]["seed"] == args.seed and not (args.study / "plan.json").exists(), "INVENTORY_ALREADY_FROZEN")
        return {"plan_sha256": sha(canonical(PP.check_plan(kept["plan"]))), "record_sha256": _write_new(args.study / "plan.json", kept["plan"]), "search_hours": len(kept["plan"]["search"])}
    _require(not (args.study / "plan.json").exists(), "OUTPUT_EXISTS")
    plan = PP.freeze(_inventory(args.inventory), _known_hours(args.read_hours), SEALED, _registered(), evaluator_sha256=evaluator_sha256(), release_sha=_release(), seed=args.seed, at=_now())
    args.study.mkdir(parents=True, exist_ok=True)
    _write_new(marker, {"study": place, "plan": plan})
    return {"plan_sha256": sha(canonical(plan)), "record_sha256": _write_new(args.study / "plan.json", plan), "search_hours": len(plan["search"])}


def cmd_view(args) -> dict:
    """Copies of exactly one part, digests checked first. The search never receives a name, a byte or a count of the other part."""
    if args.part == "search":
        plan = _frozen(args)
        rows = plan["search"]
    else:
        plan, _both, opening = _opened(args)
        rows = opening["files"]
        _require(bool(rows), "NOTHING_NOMINATED")
    base = args.root / "raw" / plan["revision"]
    _require(not args.out.exists(), "OUTPUT_EXISTS")
    out = args.out.with_name(f".{args.out.name}.{os.urandom(4).hex()}")  # the name appears only with the whole content
    files, target = [], out / "raw" / plan["revision"]
    for f in sorted((f for row in rows for f in row["files"]), key=lambda f: f["path"]):
        source, place = base / f["path"], target / f["path"]
        _require(_digest_file(source) == f["sha256"], "SOURCE_ALTERED")
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, place)
        files.append({"path": f["path"], "sha256": f["sha256"], "bytes": place.stat().st_size})
    (out / "receipts").mkdir()
    acquired = {"schema_id": PLAN_SCHEMA, "source": {"id": f"{plan['source_id']}@{plan['revision']}"}, "files": files, "part": args.part, "study_plan_sha256": sha(canonical(plan))}
    _write_new(out / "receipts" / "ACQUISITION_PLAN.json", acquired)
    _write_new(out / "SOURCE.json", {"source_id": plan["source_id"], **SOURCE_JSON})
    (out / "MANIFEST.sha256").write_bytes("".join(f"{f['sha256']}  {f['path']}\n" for f in files).encode())
    os.rename(out, args.out)
    return {"part": args.part, "files": len(files), "hours": len(rows), **{k: _digest_file(args.out / n) for k, n in (("source_json_sha256", "SOURCE.json"), ("manifest_sha256", "MANIFEST.sha256"))}}


def _acquired(view: Path, plan: dict, part: str, rows: list[dict], code: str) -> str:
    """The digest of the acquisition plan of one view, after its files are exactly those of the frozen or opened hours, by name
    and digest. Changed bytes of a file are found by the evaluator, which hashes each one before it reads it."""
    path = view / "receipts" / "ACQUISITION_PLAN.json"
    raw, acquired = _read(path, code), _json(path, code)
    own = sorted(({"path": f["path"], "sha256": f["sha256"]} for row in rows for f in row["files"]), key=lambda f: f["path"])
    _require(type(acquired) is dict and acquired.get("schema_id") == PLAN_SCHEMA and acquired.get("source") == {"id": f"{plan['source_id']}@{plan['revision']}"} and acquired.get("study_plan_sha256") == sha(canonical(plan))
             and acquired.get("part") == part and [{k: f[k] for k in ("path", "sha256")} for f in acquired["files"]] == own, code)
    return sha(raw)


def _choice(plan: dict, arm: str, state_root: Path, search_view: Path, cpu_seconds: int | None, at: str) -> dict:
    """The arm's choice, computed from its verified state root. Its studies must have read this plan's search view only."""
    from tools.deployment import run_research_cycle as RT
    before, RT.STATE_ROOT = RT.STATE_ROOT, state_root
    try:
        ledger, state = RT._verified_records()
    finally:
        RT.STATE_ROOT = before
    selection, want = state["selection"], PP.RULES["arms"][arm]
    _require(state["rules"] == RC.RULES_V3 and selection is not None and {k: selection[k] for k in want} == want and state["open_start"] is None, "ARM_NOT_AS_REGISTERED")
    view = _acquired(search_view, plan, "search", plan["search"], "SEARCH_VIEW_INVALID")
    receipts = {}
    for trial_id in state["trials"]:
        out = state_root / "trials" / trial_id / "out.json"
        if out.exists():
            report = _json(out, "RECEIPT_INVALID")
            _require(type(report) is dict and report.get("plan_sha256") == view, "STUDY_READ_ANOTHER_SOURCE")
            receipts[trial_id] = _digest_file(out)
    candidates = PP.imbalance_candidates(RC.studies(state), receipts)
    done = [e for e in ledger.entries if e["kind"] not in ("PAUSED", "BLOCKED", "STOPPED")]  # a later tick that starts nothing changes no choice
    return PP.nominate(plan, arm, candidates, starts=state["starts_total"], ledger_sha256=sha(canonical(done)), hours_read=[row["hour"] for row in plan["search"]], at=at, cpu_seconds=cpu_seconds)


def cmd_nominate(args) -> dict:
    record = _choice(_frozen(args), args.arm, args.state_root, args.view, args.cpu_seconds, _now())
    return {"arm": args.arm, "candidates": record["candidates"], "nominated": record["point_id"] is not None, "record_sha256": _write_new(args.study / f"nomination-{args.arm.lower()}.json", record)}


def cmd_open(args) -> dict:
    """The one opening, written beside the inventory first. An hour that somebody read since the freeze ends the study here,
    before a sealed hour is shown; once the opening is recorded, those hours are read on purpose."""
    (plan, nominations), inventory, marker = _chosen(args), _inventory(args.inventory), _marker(args.inventory, "opened")
    _require(marker.exists() or not _known_hours(args.read_hours) & set(PP.confirmation_hours(plan)), "CONFIRMATION_HOURS_READ_BEFORE_OPENING")
    kept = _json(marker, "OPENING_INVALID") if marker.exists() else None
    opening = PP.open_confirmation(plan, nominations, inventory, _now() if kept is None else kept["at"])
    _require(kept is None and _place(marker, canonical(opening) + b"\n") or kept == opening, "OPENING_INVALID")
    return {"points": len(opening["points"]), "opened_hours": len(opening["files"]), "record_sha256": _write_new(args.study / "opening.json", opening)}


def _keep(path: Path, data: bytes) -> None:
    """The evaluator gives the same bytes again, so a repeated run finds its own receipt; other bytes are somebody else's."""
    _require(_place(path, data) or _read(path, "RECEIPT_ALTERED") == data, "RECEIPT_ALTERED")


def measure(view: Path, view_sha256: str, point_id: str, dates: list[str], binding: str, study: Path, workers: int) -> tuple[dict, str]:
    """(matched evidence, report digest) of one nominated point, made here by the native evaluator from the files of the view.
    The point is the challenger, whose evidence the matched receipt holds; the fixed plain point beside it changes nothing of it."""
    from tools.alpha import run_hf_l2_research as HF
    point = PP.imbalance_parameters(point_id)
    beside = next(p for p in RO.domain() if RO.legal(p) and p != point)
    arms = [{"role": role, "intent_id": RO.intent_id(p), **p, "claim": claim, "reuse_reason": reuse}
            for role, p, claim, reuse in (("CHALLENGER", point, "NEW", None), ("PARENT", beside, "COMPARATOR", RO.REUSE[1]))]
    protocol = canonical({"schema_id": HF.STUDY_SCHEMA, "version": RO.protocol_version(arms), "card_id": binding, "trial_id": sha(canonical([binding, point_id])), "plan_sha256": view_sha256,
                          "dates": dates, "grid_seconds": 30, "fresh_seconds": 5, "family_size": HF.STUDY_V2_FAMILY, "arms": arms})
    place = study / f"confirmation-{point_id[:16]}"
    _keep(place.with_suffix(".protocol.json"), protocol)
    try:
        report, paired, _joint = HF.cmd_study(view, place.with_suffix(".protocol.json"), sha(protocol), study / f"{place.name}-unwritten.json", workers)
    except (HF.Refused, H.HfL2Error) as stop:
        raise CycleStop(getattr(stop, "code", str(stop))) from None
    raw = canonical(json.loads(json.dumps(report, default=str))) + b"\n"
    paired = dict(paired, report_sha256=sha(raw))
    _keep(place.with_suffix(".json"), raw)
    _keep(place.with_suffix(".paired.json"), canonical(paired) + b"\n")
    return paired, sha(raw)


def cmd_conclude(args) -> dict:
    """The one result. Every economic figure comes from the evaluator run in this process over the opened files, so there is no
    report, sum or population that somebody could hand in. A deleted or recorded result is measured again and must be the same."""
    (plan, nominations, opening), marker = _opened(args), _marker(args.inventory, "result")
    _require(not (args.study / "result.json").exists(), "OUTPUT_EXISTS")
    measured, hours = {}, [row["hour"] for row in opening["files"]]
    if opening["points"]:
        _require(args.view is not None, "CONFIRMATION_VIEW_INVALID")
        view = _acquired(args.view, plan, "confirmation", opening["files"], "CONFIRMATION_VIEW_INVALID")
        for own in opening["points"]:
            paired, digest = measure(args.view, view, own, sorted({h[:10] for h in hours}), sha(canonical(opening)), args.study, args.workers)
            measured[own] = PP.imbalance_confirmation(paired, {k: plan["fees"][k] for k in ("rate", "exponent")}, hours, digest)
    kept = _json(marker, "RESULT_INVALID") if marker.exists() else None
    result = PP.conclude(plan, nominations, opening, measured, _now() if kept is None else kept["at"])
    _require(_place(marker, canonical(result) + b"\n") if kept is None else canonical(kept) == canonical(result), "RESULT_INVALID")
    return {"status": result["status"], "arms": {a: r["result"] for a, r in result["arms"].items()}, "record_sha256": _write_new(args.study / "result.json", result)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, run, *required: str, optional: tuple = ()) -> argparse.ArgumentParser:
        p = sub.add_parser(name)
        for flag in (*required, *optional):
            p.add_argument(flag, required=flag in required, type=Path)
        p.set_defaults(run=run)
        return p
    command("complement-observations", cmd_observations, "--root", "--out", optional=("--fees",)).add_argument("--hours", nargs="+", required=True)
    command("mechanism-study", cmd_study, "--observations", "--protocol", "--out").add_argument("--protocol-sha256", required=True)
    p = command("accrue", cmd_accrue, "--root", "--inventory")
    p.add_argument("--source-id", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--feed", action="append")
    command("facts", cmd_facts, "--inventory", optional=("--rights-record", "--rights-document", "--fees-record", "--fees-document"))
    command("readiness", lambda a: PP.readiness(_inventory(a.inventory), _known_hours(a.read_hours), SEALED, _registered()), "--inventory", "--read-hours")
    command("freeze", cmd_freeze, "--inventory", "--read-hours", "--study").add_argument("--seed", type=int, required=True)
    choices = ("--search-view", "--baseline-state", "--adaptive-state")
    command("view", cmd_view, "--root", "--study", "--inventory", "--out", optional=choices).add_argument("--part", choices=("search", "confirmation"), required=True)
    p = command("nominate", cmd_nominate, "--study", "--inventory", "--state-root", "--view")
    p.add_argument("--arm", choices=PP.ARMS, required=True)
    p.add_argument("--cpu-seconds", type=int)
    command("open", cmd_open, "--study", "--inventory", "--read-hours", *choices)
    command("conclude", cmd_conclude, "--study", "--inventory", *choices, optional=("--view",)).add_argument("--workers", type=int, choices=(3, 4, 5), default=3)
    args = parser.parse_args(argv)
    try:
        result = {"command": args.command, "status": "DONE", **args.run(args)}
    except CycleStop as stop:
        result = {"command": args.command, "status": "REFUSED", "code": str(stop)}
    except (OSError, KeyError, TypeError, ValueError) as error:
        result = {"command": args.command, "status": "REFUSED", "code": getattr(error, "code", None) or "INPUT_INVALID"}
    print(json.dumps(result, sort_keys=True))
    return 1 if result["status"] == "REFUSED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
