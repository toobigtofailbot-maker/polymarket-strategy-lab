"""Operator of the mechanism studies and of the registered prospective comparison (S10-CAP-EDGE-ICM-RUNTIME-COMPLETION-01).

  complement-observations --root ROOT --hours H [H ...] [--fees FILE] --out FILE
                      both tokens of every binary market in used development hours, as one observation document
  mechanism-study     --observations FILE --protocol FILE --protocol-sha256 HEX --out FILE
                      every closed point of one mechanism; the research cycle runs exactly this command
  accrue              --root ROOT --inventory FILE --source-id ID --revision REV
                      adds the complete hours below ROOT/raw/REV to the inventory; repeat it after any interruption
  facts               --inventory FILE [--rights-evidence FILE] [--fees FILE]
                      records resolved rights and verified dated fees by the digest of the evidence
  readiness           --inventory FILE --read-hours FILE
  freeze              --inventory FILE --read-hours FILE --seed N --study DIR
  view                --root ROOT --study DIR --part search|confirmation --out DIR
                      an own data root with only those hours; the confirmation part needs the recorded opening
  nominate            --study DIR --arm BASELINE|ADAPTIVE --state-root DIR --view DIR [--cpu-seconds N]
  open                --study DIR --inventory FILE
  conclude            --study DIR [--view DIR --report OUT.json [--report OUT.json]]

DIR of one study holds write-once records chained by digest: plan, two nominations, opening, result. The tool makes no
network request, starts no cycle, and prints one JSON line of codes, counts and digests without paths or rows.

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
from src.data_layer.analytical_research import research_calibration as CAL  # noqa: E402
from src.data_layer.analytical_research import research_cycle as RC  # noqa: E402
from src.data_layer.analytical_research import research_optimization as RO  # noqa: E402
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha  # noqa: E402
from src.execution_feasibility import evaluator as EF  # noqa: E402

MAX_BYTES = 256 << 20
USED_DATES = ("2026-11-18", "2026-11-19")  # read development days; fixed here so that registering a later source cannot make them fresh
SEALED = (*RC.SEALED_FIXED, "2026-11-16", "2026-11-17")  # the read seed hour of 22 November stays sealed here as well
CODE = tuple(Path(m.__file__) for m in (ME, PP, RO, RC, CAL, EF, H)) + (Path(__file__), REPO / "tools" / "alpha" / "run_hf_l2_research.py")
PLAN_SCHEMA = "s10-cap-hf-l2-research-01-acquisition-plan"
SOURCE_JSON = {"status": "ADMITTED_FOR_RESEARCH", "canonical_pit": False}
_FILE = re.compile(r"(?P<feed>[A-Za-z0-9_./-]+)/(?P<date>\d{4}-\d{2}-\d{2})/(?P<hour>\d{2})\.[a-z]+")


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


def _write_new(path: Path, value: object) -> str:
    data = canonical(value) + b"\n"
    try:
        with open(path, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        raise CycleStop("OUTPUT_EXISTS") from None
    return sha(data)


def _digest_file(path: Path) -> str:
    _require(path.is_file() and not path.is_symlink(), "SOURCE_FILE_INVALID")
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def evaluator_sha256() -> str:
    """The code that searches and confirms; a plan names it, so a changed evaluator cannot finish a frozen study."""
    return sha(canonical([sha(p.read_bytes().replace(b"\r\n", b"\n")) for p in CODE]))


# ------------------------------------------------------------------ mechanism studies

def cmd_study(args) -> dict:
    raw, observations = _read(args.protocol, "PROTOCOL_INVALID"), _read(args.observations, "OBSERVATIONS_UNREADABLE")
    _require(sha(raw) == args.protocol_sha256, "PROTOCOL_DIGEST_MISMATCH")
    try:
        protocol, value = json.loads(raw), json.loads(observations)
    except (ValueError, RecursionError):
        raise CycleStop("OBSERVATIONS_INVALID") from None
    _require(type(protocol) is dict and set(protocol) == {"schema_id", "card_id", "trial_id", "mechanism", "points_sha256", "source_sha256"}
             and protocol["schema_id"] == ME.PROTOCOL_SCHEMA and type(protocol["mechanism"]) is str and protocol["mechanism"] in ME.POINTS
             and protocol["points_sha256"] == ME.points_sha256(protocol["mechanism"]), "PROTOCOL_INVALID")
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
    plan = sha((root / "receipts" / "ACQUISITION_PLAN.json").read_bytes())
    return {"schema_id": ME.OBSERVATIONS_SCHEMA, "mechanism": ME.LINKED, "source_id": ME.SOURCES[ME.LINKED], "rights": {"status": "RESOLVED", "evidence_sha256": plan},
            "capture": "CONTEMPORANEOUS", "period_hours": [first[0], first[-1] + 1], "fees": {token: fees for token in lines}, "books": books,
            "families": [{"family_id": market, "legs": list(pair), "exhaustive_basis": ME.BASES[0], "rule_sha256": sha(canonical([market, *pair]))} for market, pair in dataset.market_tokens]}


def cmd_observations(args) -> dict:
    fees = None if args.fees is None else _json(args.fees, "FEES_INVALID")
    value = complement_observations(args.root, args.hours, fees)
    ME.check_observations(value)
    return {"out_sha256": _write_new(args.out, value), "families": len(value["families"]), "books": len(value["books"]), "fees": "UNKNOWN" if fees is None else "SUPPLIED"}


# ------------------------------------------------------------------ inventory

def _inventory(path: Path) -> dict:
    return PP.check_source(_json(path, "PROSPECTIVE_SOURCE_INVALID"))


def _replace(path: Path, value: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    _write_new(tmp, value)
    os.replace(tmp, path)


def cmd_accrue(args) -> dict:
    """Files not named ``.../<date>/<hour>.<ext>`` are ignored, so an unfinished download never counts. An hour is complete
    when it has ended and every feed that exists has it."""
    base = args.root / "raw" / args.revision
    _require(base.is_dir() and not base.is_symlink(), "SOURCE_ROOT_INVALID")
    inventory = _inventory(args.inventory) if args.inventory.exists() else PP.new_inventory(args.source_id, args.revision)
    _require((inventory["source_id"], inventory["revision"]) == (args.source_id, args.revision), "INVENTORY_OF_ANOTHER_SOURCE")
    hours, feeds = {}, set()
    for path in sorted(base.rglob("*")):
        name = path.relative_to(base).as_posix()
        found = _FILE.fullmatch(name)
        if found is None or path.is_dir():
            continue
        feeds.add(found["feed"])
        hours.setdefault(f"{found['date']}T{found['hour']}", {})[found["feed"]] = name
    held = {row["hour"] for row in inventory["hours"]}
    sealed = [h for h in hours if h not in held and any(token in h for token in SEALED)]
    now = _now()
    open_yet = [h for h in hours if h not in sealed and PP._hour(h) + timedelta(hours=1) > PP._at(now, "CLOCK_INVALID")]
    captured = [{"hour": h, "files": [{"path": name, "sha256": _digest_file(base / name)} for name in rows.values()]}
                for h, rows in sorted(hours.items()) if set(rows) == feeds and h not in sealed and h not in open_yet]
    inventory, counts = PP.add_hours(inventory, captured, now)
    _replace(args.inventory, inventory)
    return {**counts, "incomplete": sum(set(rows) != feeds for rows in hours.values()), "not_ended": len(open_yet), "sealed_not_opened": len(sealed), "hours": len(inventory["hours"]), "feeds": len(feeds)}


def cmd_facts(args) -> dict:
    inventory = _inventory(args.inventory)
    if args.rights_evidence is not None:
        inventory["rights"] = {"status": "RESOLVED", "evidence_sha256": sha(_read(args.rights_evidence, "RIGHTS_EVIDENCE_INVALID"))}
    if args.fees is not None:
        raw = _read(args.fees, "FEES_INVALID")
        value = _json(args.fees, "FEES_INVALID")
        _require(type(value) is dict and set(value) == {"rate", "exponent", "from", "to"}, "FEES_INVALID")
        inventory["fees"] = {"status": "VERIFIED", "evidence_sha256": sha(raw), **value}
    _replace(args.inventory, PP.check_source(inventory))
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


def cmd_freeze(args) -> dict:
    """One plan for one inventory. The marker beside it is written first, so a second plan over the same hours refuses even
    from another folder; keeping copies of the inventory apart is the operator's duty."""
    marker = args.inventory.with_name(args.inventory.name + ".frozen")
    _require(not marker.exists(), "INVENTORY_ALREADY_FROZEN")
    _require(not (args.study / "plan.json").exists(), "OUTPUT_EXISTS")
    plan = PP.freeze(_inventory(args.inventory), _known_hours(args.read_hours), SEALED, _registered(), evaluator_sha256=evaluator_sha256(), release_sha=_release(), seed=args.seed, at=_now())
    args.study.mkdir(parents=True, exist_ok=True)
    _write_new(marker, {"plan_sha256": sha(canonical(plan))})
    return {"plan_sha256": sha(canonical(plan)), "record_sha256": _write_new(args.study / "plan.json", plan), "search_hours": len(plan["search"])}


def cmd_view(args) -> dict:
    """Copies of exactly one part, digests checked first. The search never receives a name, a byte or a count of the other part."""
    plan = _plan(args.study)
    if args.part == "search":
        rows = plan["search"]
    else:
        opening = _record(args.study, "opening.json")
        _require(opening == PP.open_confirmation(plan, _nominations(args.study), _view_source(plan, opening), opening["at"]), "OPENING_INVALID")
        rows = opening["files"]
        _require(bool(rows), "NOTHING_NOMINATED")
    base = args.root / "raw" / plan["revision"]
    _require(not args.out.exists(), "OUTPUT_EXISTS")
    files, target = [], args.out / "raw" / plan["revision"]
    for f in sorted((f for row in rows for f in row["files"]), key=lambda f: f["path"]):
        source, place = base / f["path"], target / f["path"]
        _require(_digest_file(source) == f["sha256"], "SOURCE_ALTERED")
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, place)
        files.append({"path": f["path"], "sha256": f["sha256"], "bytes": place.stat().st_size})
    (args.out / "receipts").mkdir()
    acquired = {"schema_id": PLAN_SCHEMA, "source": {"id": f"{plan['source_id']}@{plan['revision']}"}, "files": files, "part": args.part, "study_plan_sha256": sha(canonical(plan))}
    _write_new(args.out / "receipts" / "ACQUISITION_PLAN.json", acquired)
    _write_new(args.out / "SOURCE.json", {"source_id": plan["source_id"], **SOURCE_JSON})
    (args.out / "MANIFEST.sha256").write_bytes("".join(f"{f['sha256']}  {f['path']}\n" for f in files).encode())
    return {"part": args.part, "files": len(files), "hours": len(rows), **{k: _digest_file(args.out / n) for k, n in (("source_json_sha256", "SOURCE.json"), ("manifest_sha256", "MANIFEST.sha256"))}}


def _view_source(plan: dict, opening: dict) -> dict:
    """The opened hours as an inventory, so that the pure rule checks them against the digest of the frozen plan again."""
    return {"schema_id": PP.SOURCE_SCHEMA, "source_id": plan["source_id"], "revision": plan["revision"], "rights": plan["rights"], "fees": plan["fees"],
            "hours": opening["files"] or []}


def cmd_nominate(args) -> dict:
    """The arm's choice, computed from its verified state root. Its studies must have read this plan's search view only."""
    from tools.deployment import run_research_cycle as RT
    plan, arm = _plan(args.study), args.arm
    before, RT.STATE_ROOT = RT.STATE_ROOT, args.state_root
    try:
        ledger, state = RT._verified_records()
    finally:
        RT.STATE_ROOT = before
    selection, want = state["selection"], PP.RULES["arms"][arm]
    _require(state["rules"] == RC.RULES_V3 and selection is not None and {k: selection[k] for k in want} == want and state["open_start"] is None, "ARM_NOT_AS_REGISTERED")
    path = args.view / "receipts" / "ACQUISITION_PLAN.json"
    view, acquired = sha(_read(path, "SEARCH_VIEW_INVALID")), _json(path, "SEARCH_VIEW_INVALID")
    _require(type(acquired) is dict and acquired.get("study_plan_sha256") == sha(canonical(plan)) and acquired.get("part") == "search"
             and [f["path"] for f in acquired["files"]] == sorted(f["path"] for row in plan["search"] for f in row["files"]), "SEARCH_VIEW_INVALID")
    receipts = {}
    for trial_id in state["trials"]:
        out = args.state_root / "trials" / trial_id / "out.json"
        if out.exists():
            report = _json(out, "RECEIPT_INVALID")
            _require(type(report) is dict and report.get("plan_sha256") == view, "STUDY_READ_ANOTHER_SOURCE")
            receipts[trial_id] = _digest_file(out)
    candidates = PP.imbalance_candidates(RC.studies(state), receipts)
    record = PP.nominate(plan, arm, candidates, starts=state["starts_total"], ledger_sha256=sha(ledger.last or b""), hours_read=[row["hour"] for row in plan["search"]], at=_now(), cpu_seconds=args.cpu_seconds)
    return {"arm": arm, "candidates": len(candidates), "nominated": record["point_id"] is not None, "record_sha256": _write_new(args.study / f"nomination-{arm.lower()}.json", record)}


def cmd_open(args) -> dict:
    opening = PP.open_confirmation(_plan(args.study), _nominations(args.study), _inventory(args.inventory), _now())
    return {"points": len(opening["points"]), "opened_hours": len(opening["files"]), "record_sha256": _write_new(args.study / "opening.json", opening)}


def cmd_conclude(args) -> dict:
    """One matched receipt per nominated point, from studies over the confirmation view only."""
    plan, nominations, opening = _plan(args.study), _nominations(args.study), _record(args.study, "opening.json")
    paths, measured = sorted(f["path"] for row in opening["files"] for f in row["files"]), {}
    for path in args.report or ():
        report, raw = _json(path, "RECEIPT_INVALID"), _read(path, "RECEIPT_INVALID")
        paired = _json(path.with_name(path.stem + ".paired.json"), "PAIRED_EVIDENCE_MISSING")
        _require(args.view is not None, "CONFIRMATION_VIEW_INVALID")
        acquired_raw = _read(args.view / "receipts" / "ACQUISITION_PLAN.json", "CONFIRMATION_VIEW_INVALID")
        acquired = json.loads(acquired_raw)
        _require(type(report) is dict and type(paired) is dict and paired.get("report_sha256") == sha(raw) and report.get("plan_sha256") == paired.get("plan_sha256") == sha(acquired_raw)
                 and acquired.get("part") == "confirmation" and acquired.get("study_plan_sha256") == sha(canonical(plan)) and [f["path"] for f in acquired["files"]] == paths, "STUDY_READ_ANOTHER_SOURCE")
        study = report["study"]
        point = {k: study["arms"][0][k] for k in RO.PARAMETERS} if "arms" in study else RO.recorded_point(study)
        own = PP.imbalance_point_id(point)
        _require(own in opening["points"] and own not in measured, "POINT_NOT_NOMINATED")
        measured[own] = PP.imbalance_confirmation(paired, {k: plan["fees"][k] for k in ("rate", "exponent")}, [row["hour"] for row in opening["files"]], sha(raw))
    result = PP.conclude(plan, nominations, opening, measured, _now())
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
    command("facts", cmd_facts, "--inventory", optional=("--rights-evidence", "--fees"))
    command("readiness", lambda a: PP.readiness(_inventory(a.inventory), _known_hours(a.read_hours), SEALED, _registered()), "--inventory", "--read-hours")
    command("freeze", cmd_freeze, "--inventory", "--read-hours", "--study").add_argument("--seed", type=int, required=True)
    command("view", cmd_view, "--root", "--study", "--out").add_argument("--part", choices=("search", "confirmation"), required=True)
    p = command("nominate", cmd_nominate, "--study", "--state-root", "--view")
    p.add_argument("--arm", choices=PP.ARMS, required=True)
    p.add_argument("--cpu-seconds", type=int)
    command("open", cmd_open, "--study", "--inventory")
    command("conclude", cmd_conclude, "--study", optional=("--view",)).add_argument("--report", type=Path, action="append")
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
