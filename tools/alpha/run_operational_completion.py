"""Operational completion operator (S10-CAP-INTEGRATED-LIVE-OPS-01).

  capture  --plan FILE --approval FILE --scratch-dir DIR [--allow-network]
  session  run --record FILE --cohort DIR [--study-dir DIR] --allow-network | export --record FILE --state-root DIR --to NEWDIR
           | verify --record FILE --state-root DIR --cohort DIR [--export DIR] [--study-dir DIR]
  cohort   freeze --source SCREENER|HUNTER_PIT --in DIR [--operation op-NNNNNN] [--acceptance FILE] --out NEWDIR
  hunter   produce --hunter-dir DIR --operation op-NNNNNN --policy FILE --lifecycle FILE --hermes-store FILE --session-export DIR
           [--acceptance FILE] --out NEWDIR | verify --receipt-dir DIR
  study    --step STEP --study-dir DIR [--input FILE] [--cohort DIR] [--research DIR] [--economics DIR] [--capture DIR ...]
           | --step advance --study-dir DIR --inputs DIR
  cycle    --economics DIR --limits FILE --scratch-dir DIR
  verify   --scratch-dir DIR | --study-dir DIR

``capture`` is default-off. It needs a plan, a separate approval record and the record digest typed at an interactive
terminal, then one durable attempt marker, and only then makes one native bounded public read-only run.
``study`` appends one step to a write-once journal: freeze, enrol, forecast, execution, capture-failure, close, release,
evaluate. Enrolment, a research forecast, an execution and the settlement read only verified receipts, and the study
keeps a copy of each under ``evidence/`` so that ``verify`` can derive every entry again from those bytes alone. ``cycle`` replays one admitted WP173 binding through the native paper engine on its own new journal, asks the
existing non-executing live preflight, and stops: it has no client and no order call. ``verify`` only reads and recomputes.

Nothing here grants an approval, accepts a study or adds an edge. A digest shows which bytes were approved, not who
approved them; a person with full control of this host can defeat that check.

Exit codes: 0 done, 1 refusal or tamper, 2 usage error.
"""
from __future__ import annotations

import asyncio
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import operational_research_session as ORS  # noqa: E402
from src.data_layer.analytical_research import prospective_study as PS  # noqa: E402
from src.data_layer.analytical_research import source_grounding as SG  # noqa: E402
from src.data_layer.polymarket import market_truth as MT  # noqa: E402
from src.data_layer.polymarket import market_truth_data_api as API  # noqa: E402
from src.data_layer.polymarket import market_truth_runtime as RT  # noqa: E402
from src.data_layer.polymarket.market_truth_store import MarketTruthStore  # noqa: E402
from tools.alpha import run_execution_economics_spine as B3  # noqa: E402
from tools.alpha import run_related_market_alpha as REL  # noqa: E402
from tools.alpha import run_source_grounding as SGCLI  # noqa: E402

CAPTURE_SCHEMA = "s10-real-capture-receipt-v1"
CYCLE_SCHEMA = "s10-paper-cycle-receipt-v1"
STUDY_SCHEMA = "s10-prospective-study-receipt-v1"
MAX_JSON_BYTES = 4 << 20
OK_STATUSES = ("RUN_COMPLETE", "VERIFIED", "STEP_RECORDED", "SESSION_COMPLETE", "SESSION_STOPPED")
STOPS = (PS.StudyStop,) + B3.STOPS
STORE = "market_truth.sqlite3"
REGISTRY = "registry.sqlite3"
BATCH = 8  # native bound of one cold raw lookup at the default retry limit


def code_identity() -> str:
    data = b"".join(Path(p).resolve().read_bytes() for p in (__file__, PS.__file__, ORS.__file__))
    return "code:sha256:" + hashlib.sha256(data).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _release() -> str:
    """The exact checked-out release; a changed tracked file is not that release. A deployed release without .git is
    the natively verified manifest sha (S10-CAP-AUTONOMOUS-RESEARCH-OPERATIONS-01 R008)."""
    from tools.deployment import runtime_baseline as RB

    def checkout() -> str:
        try:
            dirty, head = (subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True, timeout=30).stdout
                           for args in (("status", "--porcelain", "--untracked-files=no"), ("rev-parse", "HEAD")))
        except (OSError, subprocess.SubprocessError):
            raise PS.StudyStop("RELEASE_UNREADABLE") from None
        PS.require(not dirty.strip(), "RELEASE_TREE_CHANGED")
        return head.strip()

    try:
        return RB.release_identity(REPO_ROOT, checkout)
    except RB.BaselineError:
        raise PS.StudyStop("RELEASE_UNREADABLE") from None


def _bytes(path: Path, code: str) -> bytes:
    PS.require(not REL._unsafe_entry(path, directory=False) and 0 < os.lstat(path).st_size <= MAX_JSON_BYTES, code)
    return path.read_bytes()


def _json(path: Path, code: str) -> object:
    return SGCLI._strict_json(_bytes(path, code), code)


def _seal(path: Path, value: object) -> None:
    """Create once and make durable; a second writer fails."""
    from tools.alpha.run_nine_role_coordination import _fsync_dir
    with open(path, "xb") as handle:
        handle.write(SG.canonical_bytes(value))
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_dir(path.parent)


def _tree(root: Path) -> dict:
    return {rel: B3.B2._sha(path) for rel, path in sorted(B3._walk(root).items()) if rel != "receipt.json"}


def _new(directory: object) -> Path:
    root = B3._scratch(directory)
    PS.require(not (root.exists() and any(root.iterdir())), "SCRATCH_NOT_EMPTY")  # write once, no hidden rerun
    return root


def _receipt(schema: str, core: dict, root: Path) -> dict:
    body = {"schema_id": schema, "core": core, "witness": _tree(root)}
    receipt = {**body, "receipt_id": f"{schema}:sha256:{PS.digest(body)}"}
    _seal(root / "receipt.json", receipt)
    return receipt


def _read_receipt(schema: str, root: Path) -> dict:
    raw = _bytes(root / "receipt.json", "RECEIPT_INVALID")
    receipt = SGCLI._strict_json(raw, "RECEIPT_INVALID")
    PS.require(type(receipt) is dict and set(receipt) == {"schema_id", "core", "witness", "receipt_id"}
               and receipt["schema_id"] == schema and type(receipt["core"]) is dict and raw == SG.canonical_bytes(receipt), "RECEIPT_INVALID")
    body = {k: receipt[k] for k in ("schema_id", "core", "witness")}
    PS.require(receipt["receipt_id"] == f"{schema}:sha256:{PS.digest(body)}" and receipt["witness"] == _tree(root), "RECEIPT_INVALID")
    return receipt


# ------------------------------------------------------------------ capture: admission before any store or connection


def _typed_digest() -> str:
    """Only an interactive terminal can supply the digest. There is no flag, variable or file for it."""
    PS.require(sys.stdin is not None and sys.stdin.isatty(), "OPERATOR_TERMINAL_REQUIRED")
    print("Type the SHA-256 of the approval record: ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline(200).strip()


def _state_root(value: str, others: tuple) -> Path:
    root = Path(value)
    PS.require(root.is_absolute() and not REL._unsafe_entry(root, directory=True)
               and os.path.normcase(str(root.resolve())) == os.path.normcase(os.path.abspath(root))
               and not any(REL._inside(root, o) or REL._inside(o, root) for o in others), "CAPTURE_STATE_ROOT_INVALID")
    return root


@contextmanager
def _hold(root: Path, name: str, code: str):
    """One exclusive, non-blocking lock file of the state root; the holder's process ends before another may take it."""
    try:
        import fcntl
    except ImportError:
        raise PS.StudyStop("CAPTURE_PLATFORM_UNSUPPORTED") from None
    with open(root / name, "ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PS.StudyStop(code) from None
        yield


ACQUIRE_OWNER = "ACQUIRE_LOCK"


def _ledger(root: Path) -> list[tuple[str, dict, bool]]:
    """(file name, marker, owner witness present) for every attempt marker of the root, each named by its own identity."""
    out = []
    for path in sorted(root.glob("attempt-*.json")):
        raw = _bytes(path, "CAPTURE_LEDGER_INVALID")
        marker = SGCLI._strict_json(raw, "CAPTURE_LEDGER_INVALID")
        try:  # the shapes are checked below over the whole ledger; a marker must at least name its own file
            name = ORS.marker_name(marker["session_sha256"], marker["ordinal"]) if "kind" in marker \
                else f"attempt-{marker['plan_sha256']}-{marker['record_sha256']}.json"
        except (KeyError, TypeError, ValueError):
            raise PS.StudyStop("CAPTURE_LEDGER_INVALID") from None
        PS.require(path.name == name, "CAPTURE_LEDGER_INVALID")
        witness = root / ("acquire-" + path.name)
        if witness.exists():
            PS.require(_json(witness, "CAPTURE_LEDGER_INVALID") == {"marker_sha256": hashlib.sha256(raw).hexdigest(),
                                                                     "owner": ACQUIRE_OWNER}, "CAPTURE_LEDGER_INVALID")
        out.append((path.name, marker, witness.exists()))
    PS.ledger([m for _, m, _ in out])
    return out


def _windows(root: Path, entries: list, own: dict | None = None) -> list[dict]:
    """The rolling limit of every session that has reserved in this root, and of the reserving session."""
    found = []
    for sha in sorted({m["session_sha256"] for _, m, _ in entries if "kind" in m}):
        raw = _bytes(root / f"session-{sha}" / "record.json", "CAPTURE_LEDGER_INVALID")
        PS.require(hashlib.sha256(raw).hexdigest() == sha, "CAPTURE_LEDGER_INVALID")
        found.append(ORS.validate_session(SGCLI._strict_json(raw, "CAPTURE_LEDGER_INVALID"))["rolling"])
    return found + ([own["rolling"]] if own else [])


def _mark(root: Path, name: str, marker: dict) -> None:
    """The marker and, in the same locked section, its owner witness: taken by a holder of the acquisition lock."""
    _seal(root / name, marker)
    _seal(root / ("acquire-" + name), {"marker_sha256": hashlib.sha256((root / name).read_bytes()).hexdigest(), "owner": ACQUIRE_OWNER})


def _consume(root: Path, record: dict, record_sha256: str) -> dict:
    """Under one exclusive lock: re-read every earlier attempt, reserve the full ceilings and make that durable."""
    with _hold(root, "attempts.lock", "CAPTURE_LEDGER_BUSY"):
        entries = _ledger(root)
        marker = PS.reserve(record, record_sha256, [m for _, m, _ in entries], _now(), _windows(root, entries))
        _mark(root, f"attempt-{record['plan_sha256']}-{record_sha256}.json", marker)
    return marker


def _consume_child(root: Path, session: dict, session_sha256: str, market: dict, plan_sha256: str) -> dict:
    """The next durable ordinal of one session; only a root whose every marker is proven stopped admits one."""
    with _hold(root, "attempts.lock", "CAPTURE_LEDGER_BUSY"):
        entries = _ledger(root)
        mine = [m for _, m, _ in entries if "kind" in m and m["session_sha256"] == session_sha256]
        PS.require(all(owned for _, m, owned in entries if m in mine), "CAPTURE_LEDGER_INVALID")
        PS.require(all(owned for _, _, owned in entries), "CAPTURE_LEGACY_UNPROVEN")
        tries = [m["ordinal"] for m in mine if m["market_id"] == market["market_id"]]
        marker = PS.reserve_child(session, session_sha256, market["market_id"], max(tries) if tries else None, plan_sha256,
                                  [m for _, m, _ in entries], _now(), _windows(root, entries, session))
        _mark(root, ORS.marker_name(session_sha256, marker["ordinal"]), marker)
    return marker


def _limits(plan: dict, used_calls: int = 0) -> MT.AcquisitionLimits:
    values = {native: plan["ceilings"][name] for name, native in PS.CEILINGS.items()}
    values["max_network_calls"] -= used_calls
    try:
        return MT.AcquisitionLimits(**values)
    except (MT.MarketTruthError, ValueError, TypeError):
        raise PS.StudyStop("CAPTURE_CEILING_ABOVE_NATIVE") from None


def admit(plan_path: Path, approval_path: Path, scratch: Path, allow_network: bool, hold: ExitStack | None = None) -> tuple[dict, dict, int]:
    """Every check that must hold before a store or a connection exists. Returns (plan, marker, seconds)."""
    PS.require(all(Path(p).is_absolute() and not REL._unsafe_entry(Path(p), directory=False) for p in (plan_path, approval_path)),
               "CAPTURE_INPUT_INVALID")
    plan_file, record_file = Path(plan_path).resolve(), Path(approval_path).resolve()
    apart = (REPO_ROOT, plan_file.parent, scratch)
    PS.require(not any(REL._inside(record_file, o) for o in apart), "CAPTURE_APPROVAL_NOT_SEPARATE")
    plan_raw, record_raw = _bytes(plan_file, "CAPTURE_PLAN_INVALID"), _bytes(record_file, "CAPTURE_APPROVAL_INVALID")
    plan = PS.validate_plan(SGCLI._strict_json(plan_raw, "CAPTURE_PLAN_INVALID"))
    record = PS.validate_approval(SGCLI._strict_json(record_raw, "CAPTURE_APPROVAL_INVALID"))
    plan_sha256, record_sha256 = (hashlib.sha256(raw).hexdigest() for raw in (plan_raw, record_raw))
    seconds = PS.admit(plan, plan_sha256, record, record_sha256, _typed_digest(), _release(), PS.when(_now()))
    _limits(plan)  # a ceiling above a native limit refuses here
    PS.require(allow_network is True, "NETWORK_NOT_ALLOWED")
    root = _state_root(record["state_root"], (*apart, record_file.parent))
    if hold is not None:  # one acquisition of any plan, budget or session per state root, until the receipt is sealed
        hold.enter_context(_hold(root, "acquire.lock", "CAPTURE_ACQUISITION_BUSY"))
    return plan, _consume(root, record, record_sha256), seconds


def capture(plan_path: Path, approval_path: Path, scratch_dir: Path, allow_network: bool, transports: dict | None = None) -> dict:
    """One admitted native run. Supplying a transport makes a fixture by this code path, whatever the files say."""
    scratch = _new(scratch_dir)
    with ExitStack() as hold:
        plan, marker, seconds = admit(plan_path, approval_path, scratch, allow_network, hold)
        started = datetime.now(timezone.utc)
        core = _acquire(scratch, plan, marker, lambda: seconds - int((datetime.now(timezone.utc) - started).total_seconds()), transports)
        receipt = _receipt(CAPTURE_SCHEMA, core, scratch)
    origin = core["evidence_origin"]
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "evidence_origin": origin, "native": core["native"],
            "counts": core["counts"]}


def _terminal(native) -> dict:
    return {"status": native.status, "error_codes": list(native.error_codes), "stop_reason": native.stop_reason}


HALTED = SimpleNamespace(status="STOPPED", error_codes=(), stop_reason="CALLER_STOP")  # stopped by the session before a request


async def _polled(config, limits, seams: dict, check):
    """The native runtime with the caller's stop event set from a 1-second check inside the same event loop."""
    stop, finished, by = asyncio.Event(), asyncio.Event(), []

    async def poll():
        while not (stop.is_set() or finished.is_set()):
            try:
                await asyncio.wait_for(finished.wait(), 1)
            except asyncio.TimeoutError:
                reason = check()
                if reason:
                    by.append(reason)
                    stop.set()
    task = asyncio.create_task(poll())
    try:
        found = await (RT.run_market_truth_runtime(config, stop, limits=limits) if not seams
                       else RT._run_market_truth_runtime(config, stop, limits=limits, **seams))
    finally:
        finished.set()  # the poller ends within one check of the runtime's own end
        await task
    return found, (by[0] if by else None)


def _acquire(scratch: Path, plan: dict, marker: dict, left, transports: dict | None, check=None) -> dict:
    """The native market page, then the native bounded runtime, into one write-once folder. ``check`` (a session's trusted
    kill/expiry test) runs before each and inside the runtime; without it the single capture is unchanged."""
    clock = time.monotonic()
    scratch.mkdir(parents=True, exist_ok=True)
    _seal(scratch / "plan.json", plan)
    _seal(scratch / "attempt.json", marker)
    origin, seams = (PS.CAPTURED, {}) if transports is None else (PS.FIXTURE, transports)
    market, limits = plan["markets"][0], _limits(plan)
    # First the market page itself: identity, outcome order, fee schedule and, once closed, the payout.
    client = API.PublicMarketDataClient(limits, transport=seams.get("data_transport"), clock=seams.get("clock"))
    client._rate_limiter = RT.RateLimiter(limits)  # the same private seam the native runtime uses: one counted budget
    by, runtime, during = None, None, 0
    with MarketTruthStore(scratch / STORE, limits) as store:
        by = check() if check else None
        native = page = HALTED if by else API.collect_public_page(client, store, "market-by-id", {"id": market["market_id"]})
    calls, remaining = client._rate_limiter.network_calls, left()
    if not by and native.status == "OK" and calls < plan["ceilings"]["requests"] and remaining >= 1:
        by = check() if check else None
        before = time.monotonic()
        if by:
            native = runtime = HALTED
        else:
            config = RT.MarketTruthRuntimeConfig(output_db=scratch / STORE, asset_ids=tuple(market["token_ids"]),
                                                 duration_seconds=remaining, condition_id=market["condition_id"])
            rest = _limits(plan, calls)
            if check is None:
                native = asyncio.run(RT.run_market_truth_runtime(config, asyncio.Event(), limits=rest) if transports is None
                                     else RT._run_market_truth_runtime(config, asyncio.Event(), limits=rest, **seams))
            else:
                native, by = asyncio.run(_polled(config, rest, seams, check))
            runtime = native
        during = int((time.monotonic() - before) * 1000)
    found = _terminal(native)
    if check is not None:  # a session child keeps both native terminals and who stopped it
        total = int((time.monotonic() - clock) * 1000)
        found.update(page=_terminal(page), runtime=None if runtime is None else _terminal(runtime), stopped_by=by or "NONE",
                     wall_ms={"total": total, "runtime": during})
    return _capture_core(scratch, origin, found)


def _query(store: Path, sql: str, args: tuple = ()) -> list:
    connection = sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return connection.execute(sql, args).fetchall()
    except sqlite3.Error:
        raise PS.StudyStop("CAPTURE_STORE_INVALID") from None
    finally:
        connection.close()


def _capture_core(scratch: Path, origin: str, native: dict) -> dict:
    """Recomputed from the sealed plan, marker and store; only the native end state is taken as reported."""
    plan = PS.validate_plan(_json(scratch / "plan.json", "CAPTURE_PLAN_INVALID"))
    marker, store = _json(scratch / "attempt.json", "CAPTURE_LEDGER_INVALID"), scratch / STORE
    counts = {"raw": _query(store, "SELECT COUNT(*) FROM raw_occurrences")[0][0],
              "accepted": _query(store, "SELECT COUNT(*) FROM normalized_occurrences WHERE status='ACCEPTED'")[0][0],
              "quarantined": _query(store, "SELECT COUNT(*) FROM normalized_occurrences WHERE status<>'ACCEPTED'")[0][0],
              "gaps": _query(store, "SELECT COUNT(*) FROM gap_events")[0][0]}
    first, last = _query(store, "SELECT MIN(received_at), MAX(received_at) FROM raw_occurrences")[0]
    return {"wp_id": PS.WP_ID, "code_identity": code_identity(), "corpus_class": PS.CORPUS_CLASS, "evidence_origin": origin,
            "evidence_ceiling": PS.CEILING[origin], "release": plan["release"], "plan_sha256": marker["plan_sha256"],
            "approval_record_sha256": marker["record_sha256"], "market": plan["markets"][0], "rights_sha256": PS.digest(plan["rights"]),
            "hosts": plan["hosts"], "reserved": marker["reserved"], "store_sha256": B3.B2._sha(store), "counts": counts,
            "first_received_at": first, "last_received_at": last, "native": native, "identity_proof": False, "paid_sources": 0}


def open_capture(directory: Path) -> tuple[dict, str]:
    """Cold check of one capture folder; returns (core, receipt id). Every consumer of captured bytes starts here."""
    directory = Path(directory)
    PS.require(set(B3._walk(directory)) == {"plan.json", "attempt.json", STORE, "receipt.json"}, "CAPTURE_LAYOUT_INVALID")
    receipt = _read_receipt(CAPTURE_SCHEMA, directory)
    core = receipt["core"]
    PS.require(core.get("evidence_origin") in PS.CEILING, "RECEIPT_INVALID")
    PS.require(core == _capture_core(directory, core["evidence_origin"], core.get("native")), "RECEIPT_CORE_MISMATCH")
    return core, receipt["receipt_id"]


def raw_rows(directory: Path, kind: str = "GAMMA", containing: str = "", *, gamma_market: str | None = None) -> list[dict]:
    """Archived rows of one source, optionally limited to the native successful Gamma observation for a condition."""
    store = Path(directory) / STORE
    eligible = "" if gamma_market is None else (
        " AND source_id='polymarket:gamma:market-by-id' AND EXISTS "
        "(SELECT 1 FROM normalized_occurrences n WHERE n.occurrence_id=raw_occurrences.occurrence_id "
        "AND n.raw_id=raw_occurrences.raw_id AND n.source_kind='GAMMA' AND n.status='ACCEPTED' "
        "AND n.market_id=?)")
    args = (kind, containing or "{") if gamma_market is None else (kind, containing or "{", gamma_market)
    ids = [row[0] for row in _query(store, "SELECT occurrence_id FROM raw_occurrences WHERE source_kind=? AND instr(raw_bytes, "
                                           "CAST(? AS BLOB)) > 0" + eligible + " ORDER BY received_at, occurrence_id", args)]
    out = []
    for start in range(0, len(ids), BATCH):
        try:
            found = MarketTruthStore._read_raw_occurrences(store, ids[start:start + BATCH])
        except MT.MarketTruthError:
            raise PS.StudyStop("CAPTURE_STORE_INVALID") from None
        out += [{"occurrence_id": r.occurrence_id, "source_kind": r.source_kind, "received_at": r.received_at,
                 "body": bytes(r.raw_bytes)} for r in found]
    return out


def native_window(directory: Path, token_id: str, start: str, end: str):
    """The unmodified native continuity proof, over a private copy so the sealed store is never opened for writing."""
    from src.research_runtime import executable_edge as EE
    start, end = (PS.when(t).strftime("%Y-%m-%dT%H:%M:%S.%fZ") for t in (start, end))  # the native fixed-width spelling
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder).resolve() / STORE
        shutil.copyfile(Path(directory) / STORE, copy)
        try:
            with MarketTruthStore(copy) as store:
                return EE.build_native_market_truth_window(store, asset_id=token_id, start_received_at=start, end_received_at=end,
                                                           context=EE.NativeMarketTruthContext(token_id + ".POLYMARKET"))
        except (EE.ExecutableEdgeError, MT.MarketTruthError):
            raise PS.StudyStop("CAPTURE_WINDOW_INVALID") from None


def settlement(captures: dict, market: dict, committed_at: str, due=None, terms: str | None = None) -> dict:
    """The outcome of one market from every archived settlement row of these captures ({receipt id: folder}); with
    ``terms`` only under the enrolled resolution terms."""
    rows = [row for path in captures.values() for kind, text in (("WS", "market_resolved"), ("GAMMA", ""))
            for row in raw_rows(path, kind, text)]
    return dict(PS.settle(market, rows, committed_at, due, terms), captures=sorted(captures))


# ------------------------------------------------------------------ study: write-once journal, one registry look

STEPS = {"freeze": "FREEZE", "enrol": "ENROL", "forecast": "FORECAST", "execution": "EXECUTION",
         "capture-failure": "CAPTURE_FAILURE", "close": "CLOSE", "release": "RELEASE", "evaluate": "RESULT"}
FROM_FILE = ("freeze", "forecast", "capture-failure")
EVIDENCE = ("enrolment", "research", "economics", "settlement", "cohort", "hunter")


def _load_study(root: Path) -> tuple[dict, list[dict]]:
    """Re-read the whole chain: any missing, changed, reordered or inserted entry stops the study."""
    state, entries, previous = PS.new_state(), [], None
    for index, path in enumerate(sorted((root / "journal").iterdir())):
        PS.require(path.name == f"{index:05d}.json", "STUDY_JOURNAL_INVALID")
        entry = _json(path, "STUDY_JOURNAL_INVALID")
        PS.require(type(entry) is dict and set(entry) == {"schema_id", "sequence", "previous", "kind", "body", "at"}
                   and entry["schema_id"] == PS.JOURNAL_SCHEMA and entry["sequence"] == index and entry["previous"] == previous,
                   "STUDY_JOURNAL_INVALID")
        state = PS.apply(state, entry["kind"], entry["body"], entry["at"])
        previous = PS.digest(entry)
        entries.append(entry)
    return state, entries


def _append(root: Path, entries: list, kind: str, body: dict, at: str) -> str:
    entry = {"schema_id": PS.JOURNAL_SCHEMA, "sequence": len(entries), "previous": PS.digest(entries[-1]) if entries else None,
             "kind": kind, "body": body, "at": at}
    _seal(root / "journal" / f"{len(entries):05d}.json", entry)  # exclusive create: two writers cannot both take one number
    return PS.digest(entry)


def _valid(result, code: str):
    PS.require(result.is_valid, code)
    return result


def _register(root: Path, state: dict, at: str) -> None:
    """Put the frozen cohort into a new native WP170 registry; no outcome is known here and none is written."""
    from src.data_layer import analytical_research as AR
    from src.data_layer import point_in_time_market_research as PIT
    p, code = state["protocol"], "WP170_REGISTRATION_REFUSED"
    due, version = PS.evaluation_at(p).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "commit:" + p["release"]
    # One native sample per role: WP170 holds at most 256 ids per list, fewer than a powered cohort needs. Each sample names
    # the digest of its complete membership; the protocol already refuses an event group or market in two roles.
    selection, samples = PS.when(p["split"]["selection_start"]), []
    early, late = ([e for e in p["development"] if (PS.when(e["decided_at"]) < selection) is first] for first in (True, False))
    cohort_rows = [{"event_group": g, "market_id": e["market"]["market_id"], "decided_at": e["enrolled_at"],
                    "known_at": e["horizon_ends_at"]} for g, e in sorted(state["events"].items())]
    for role, rows in (("formation", early), ("selection", late), ("holdout", cohort_rows)):
        members = PS.digest([role, rows])
        decided, known = min(r["decided_at"] for r in rows), max(r["known_at"] for r in rows)
        samples.append({"source_record_version_ids": ["record:sha256:" + members], "market_id": "cohort:" + members,
                        "related_group_id": None, "leakage_group_id": "cohort:" + members, "decision_time": decided,
                        "feature_availability_time": decided, "target_time": known,
                        "label_availability_time": due if role == "holdout" else known})
    ids = sorted(s["source_record_version_ids"][0] for s in samples)
    reference = {"schema_id": PIT.DATASET_REFERENCE_SCHEMA_ID, "schema_version": PIT.DATASET_REFERENCE_SCHEMA_VERSION,
                 "derivation_mode": "VALIDATED_RECORD_BATCH", "validated_batch_sha256": PS.digest(ids),
                 "ordinary_record_version_ids": ids, "review_conflict_record_version_ids": [], "query_spec_sha256": None,
                 "query_result_sha256": None, "cutoff_mode": None, "cutoff_time": None, "result_view": None, "query_engine_version": None,
                 "validator_version": PS.WP_ID, "parameter_set_id": PS.PROTOCOL_SCHEMA, "human_review_required": False,
                 "advisory_only": True, "no_execution_authority": True}
    reference["dataset_snapshot_reference_id"] = "datasetref:sha256:" + PS.digest(reference)
    reference["created_from_manifest_entry_id"] = None
    reference = _valid(PIT.build_dataset_snapshot_reference(reference), code).reference
    binding = _valid(AR.build_dataset_binding(reference, None, version), code).record
    features = [_valid(AR.build_feature_definition({
        "feature_name": "committed_probability_and_price", "feature_version": "1.0.0", "description": "Committed before the outcome.",
        "source_dependencies": ["market_observation.best_bid", "market_observation.best_ask"], "parameters": {"method_sha256": p["method"]["method_sha256"]},
        "lookback_rule": "TRAILING_3600_SECONDS", "availability_rule": "SOURCE_AVAILABILITY_TIME", "missing_data_policy": "COUNT_AS_REFUSED",
        "transformation_version": version, "no_future_information_rule": "FEATURE_AVAILABLE_AT_OR_BEFORE_DECISION_TIME"}), code).record]
    label = _valid(AR.build_label_definition({
        "label_name": "resolved_binary_outcome", "label_version": "1.0.0", "prediction_target": "binary resolution",
        "horizon_rule": "MARKET_RESOLUTION_TIME", "target_time_rule": "TARGET_EVENT_TIME", "outcome_source_rule": "ARCHIVED_RAW_SETTLEMENT",
        "availability_time_rule": "FIXED_EVALUATION_TIME", "censoring_rule": "UNRESOLVED_PAYS_ZERO", "parameters": {"positive": "YES"},
        "code_version": version}), code).record
    manifest = _valid(AR.build_research_dataset_manifest(binding, features, label, samples, "EXCLUSIVE"), code).record
    split = _valid(AR.build_temporal_split_manifest(manifest, {
        "split_plan_version": "1.0.0", "formation_start": p["split"]["development_start"], "selection_start": p["split"]["selection_start"],
        "oos_start": p["split"]["development_end"], "end_time": p["window"]["ends_at"],
        "purge_rule": "PURGE_LABEL_AVAILABILITY_AT_OR_AFTER_NEXT_BOUNDARY", "embargo_seconds": p["split"]["embargo_seconds"],
        "group_policy": "EXCLUSIVE", "inclusion_policy": "DECISION_TIME_HALF_OPEN", "min_samples_per_role": 1}), code).record
    PS.require(len(split.oos_sample_ids) == 1 and not split.purged_sample_ids and not split.embargoed_sample_ids, code)
    cohort, target, by = "s10 prospective study", "binary resolution", "study journal " + p["study_label"]
    hypothesis = _valid(AR.build_alpha_hypothesis({
        "hypothesis_name": "positive_net_return_per_intended_share", "hypothesis_version": "1.0.0",
        "predecessor_candidate_ids": ["method:" + p["method"]["method_id"]],
        "falsifiable_claim": "The method earns a positive net return per intended share.", "proposed_mechanism": "Independent forecast.",
        "cohort": cohort, "horizon": "to resolution", "target": target, "falsification_condition": "The lower bound is below the hurdle.",
        "human_review_state": "REVIEWED", "review_assertion": "Reviewed for research only.", "code_version": version,
        "creation_provenance": by}), code).record
    metric = _valid(AR.build_metric_definition({"metric_name": PS.MEASURE, "metric_version": "1.0.0", "direction": "HIGHER_IS_BETTER",
                                                "parameters": {"bound": "one_sided_95_lower"}, "code_version": version}), code).record
    baseline = _valid(AR.build_baseline_definition({
        "baseline_name": "no_trade", "baseline_version": "1.0.0", "method_rule": "Never trade.", "parameters": {"return": "0"},
        "same_partition_required": True, "acceptance_rule": "CANDIDATE_GTE_BASELINE", "code_version": version}), code).record
    family = _valid(AR.build_experiment_family({"research_program": "s10-operational-completion", "cohort": cohort, "target": target,
                                                "metric_family": "net return", "correction_policy": "FAMILY_TRIAL_COUNT",
                                                "predecessor_family_id": None}), code).record
    experiment = _valid(AR.build_preregistered_experiment(hypothesis, binding, features, label, split, metric, [], baseline, family, {
        "trial_number": 1, "inclusion_exclusion_rules": "Every enrolled event group once.",
        "acceptance_thresholds": {"primary_metric_operator": "GTE", "primary_metric_threshold": str(PS.HURDLE)}, "search_space": {},
        "parameters": _parameters(state), "random_seeds": [0], "cost_model_reference": p["cost_model_id"],
        "stop_failure_rules": "One evaluation at the fixed time.", "code_version": version,
        "creation_provenance": by, "preregistered_at": state["frozen_at"]}), code).record
    receipts = []
    for action in AR.LIFECYCLE_ACTIONS[:4]:
        receipts.append(_valid(AR.build_lifecycle_receipt(experiment, receipts, action, at, by, ()), code).record)
    draft = root / ("draft-" + REGISTRY)
    draft.unlink(missing_ok=True)  # an interrupted registration that nothing ever referred to
    _valid(AR.initialize_experiment_registry(draft), code)
    _valid(AR.append_experiment_records(draft, (binding, *features, label, manifest, split, hypothesis, metric, baseline, family,
                                                experiment, *receipts)), code)
    os.replace(draft, root / REGISTRY)


def _parameters(state: dict) -> dict:
    return {"protocol_sha256": PS.digest(state["protocol"]), "membership_sha256": PS.membership_sha256(state)}


def _registered(root: Path, state: dict) -> dict:
    """The one native experiment of this exact protocol and cohort, with its split, lifecycle and evidence."""
    from src.data_layer import analytical_research as AR
    loaded = _valid(AR.load_and_verify_experiment_registry(root / REGISTRY), "WP170_REGISTRY_INVALID")
    records = [e.record for e in loaded.snapshot.entries]
    experiment, split, lifecycle, evidence = ([r for r in records if type(r) is kind] for kind in (
        AR.PreregisteredExperiment, AR.TemporalSplitManifest, AR.LifecycleReceipt, AR.RunEvidenceReceipt))
    PS.require(len(experiment) == len(split) == 1 and json.loads(experiment[0].parameters_json) == _parameters(state), "WP170_REGISTRY_INVALID")
    PS.require(state["closed"] is None or state["closed"]["experiment_id"] == experiment[0].experiment_id, "WP170_REGISTRY_INVALID")
    return {"experiment": experiment[0], "split": split[0], "lifecycle": lifecycle, "evidence": evidence}


def _release_holdout(root: Path, state: dict, at: str) -> None:
    """Open the native holdout once; a crash between this and the journal entry resumes here without a second release."""
    from src.data_layer import analytical_research as AR
    found = _registered(root, state)
    if len(found["lifecycle"]) == 4:
        receipt = _valid(AR.build_lifecycle_receipt(found["experiment"], found["lifecycle"], "RELEASE_OOS", at, "study journal", ()),
                         "WP170_RELEASE_REFUSED").record
        _valid(AR.append_experiment_records(root / REGISTRY, (receipt,)), "WP170_RELEASE_REFUSED")


def _record_evidence(root: Path, state: dict, evaluation: dict) -> str:
    """One native evidence receipt. The same bytes are idempotent; any other second look is refused here."""
    from src.data_layer import analytical_research as AR
    found = _registered(root, state)
    membership = AR.membership_hash(found["split"], "OUT_OF_SAMPLE")
    value = PS.Decimal(evaluation["statistic"] or "0")
    only_hurdle = evaluation["blockers"] in ([], ["STATISTIC_BELOW_HURDLE"])
    result = AR.record_experiment_evidence(root / REGISTRY, found["experiment"].experiment_id, {
        "metric_results": {"primary_metric_value": format(value.normalize(), "f"), "secondary_metric_values": {}},
        "baseline_results": {"baseline_metric_value": "0", "membership_hash": membership}, "baseline_membership_hash": membership,
        "candidate_criterion_met": value >= PS.HURDLE, "baseline_criterion_met": value >= 0,
        # a missed gate that this one metric cannot express (quality, depth, coverage, cost) is never recorded as met
        "uncertainty_state": "NONE" if only_hurdle else "INCONCLUSIVE",
        "created_at": max(r.occurred_at for r in found["lifecycle"]), "creation_provenance": "study journal"})
    _valid(result, "WP170_EVIDENCE_REFUSED")
    receipts = _registered(root, state)["evidence"]
    PS.require(len(receipts) == 1 and receipts[0].oos_exposure_ordinal == 1, "STUDY_HOLDOUT_ALREADY_USED")
    return receipts[0].run_evidence_receipt_id


def _captures(paths: list | None, origin: str) -> dict:
    out = {}
    for value in paths or []:
        path = REL._caller_path(str(value), directory=True, scratch=None)
        PS.require(path is not None, "INPUT_PATH_UNUSABLE")
        core, receipt_id = open_capture(path)
        PS.require(core["evidence_origin"] == origin, "MIXED_EVIDENCE_ORIGIN")
        out[receipt_id] = (path, core)
    return out


# ------------------------------------------------------------------ study evidence: copies, derivations, cold re-derivation


def _held(root: Path, kind: str, receipt_id: str) -> Path:
    """The study's own copy of one receipt folder, named by the digest in its id: a relative, portable locator."""
    name = receipt_id.rsplit(":", 1)[-1]
    PS.require(kind in EVIDENCE and PS._SHA_RE.fullmatch(name) is not None, "STUDY_EVIDENCE_INVALID")
    return root / "evidence" / kind / name


def _full_tree(root: Path) -> dict:
    return {rel: B3.B2._sha(path) for rel, path in sorted(B3._walk(root).items())}


def _keep(root: Path, kind: str, receipt_id: str, source: Path) -> Path:
    """Copy once; the same receipt again must be byte-identical. A torn copy from a crash is replaced, never trusted."""
    target, before = _held(root, kind, receipt_id), _full_tree(source)
    if target.exists():
        PS.require(_full_tree(target) == before, "STUDY_EVIDENCE_CHANGED")
        return target
    draft = target.with_name(target.name + ".part")
    shutil.rmtree(draft, ignore_errors=True)
    shutil.copytree(source, draft)
    PS.require(_full_tree(draft) == before, "STUDY_EVIDENCE_CHANGED")
    os.replace(draft, target)
    return target


def _referenced(entries: list) -> set:
    """Every evidence folder the journal names."""
    out = set()
    for entry in entries:
        body, kind = entry["body"], entry["kind"]
        if kind == "FREEZE" and body["protocol"]["discovery_policy"]["schema_id"] == PS.POLICY_V2:
            out.add(("cohort", body["protocol"]["discovery_policy"]["cohort_id"]))
        elif kind == "ENROL":
            out |= {("enrolment", c) for c in body["captures"]}
        elif kind == "FORECAST" and body["producer"]["kind"] == "RESEARCH":
            out.add(("research", body["producer"]["receipt_id"]))
        elif kind == "FORECAST" and body["producer"]["kind"] == "HUNTER":
            out.add(("hunter", body["producer"]["receipt_id"]))
            if body["producer"]["economics_receipt_id"] is not None:
                out.add(("economics", body["producer"]["economics_receipt_id"]))
        elif kind == "EXECUTION":
            out.add(("economics", body["economics_receipt_id"]))
        elif kind == "RELEASE":
            out |= {("settlement", c) for c in body["captures"]}
    return out


def _prune(root: Path, entries: list) -> None:
    """Before a new step: drop a copy that a crash left without its journal entry."""
    keep = {_held(root, kind, rid) for kind, rid in _referenced(entries)}
    for kind in EVIDENCE:
        for path in sorted((root / "evidence" / kind).glob("*")) if (root / "evidence" / kind).is_dir() else []:
            if path not in keep:
                shutil.rmtree(path)


def _market_document(document: object, market: dict) -> bool:
    return (type(document) is dict and document.get("conditionId") == market["condition_id"]
            and str(document.get("id")) == market["market_id"])


def _session_gamma(path: Path, core: dict) -> list[dict]:
    """A success terminal alone does not identify the raw response. Only that response was normalized."""
    if (core["native"].get("page") or {}).get("status") != "OK":
        return []
    market = core["market"]
    condition = market["condition_id"]
    return [r for r in raw_rows(path, "GAMMA", condition, gamma_market=condition)
            if _market_document(PS._loads(r["body"]), market)]


def _gamma_event(path: Path, market: dict, at: str | int, longest: int, rows: list | None = None) -> tuple:
    """The latest Gamma row of this market as of the supplied legacy or exact Hunter clock."""
    precise = type(at) is int
    clock = PS.exact_utc_ns if precise else PS.when
    moment = at if precise else PS.when(at)
    source = raw_rows(path, "GAMMA", market["condition_id"]) if rows is None else rows
    rows = [r for r in source if clock(r["received_at"]) <= moment]
    try:
        documents = [d for d in (PS._loads(r["body"]) for r in rows) if _market_document(d, market)]
        if not documents:
            return "GAMMA_ROW_MISSING", None
        document = documents[-1]
        tokens, labels = [str(t) for t in PS._listed(document.get("clobTokenIds"))], PS._listed(document.get("outcomes"))
    except PS.StudyStop:
        return "GAMMA_ROW_INVALID", None
    events, question = document.get("events"), document.get("question")
    if sorted(tokens) != sorted(market["token_ids"]):
        return "TOKENS_MISMATCH", None
    if sorted(labels) != ["No", "Yes"]:
        return "NOT_A_YES_NO_MARKET", None
    if document.get("closed") is not False or document.get("active") is not True:
        return "MARKET_NOT_OPEN", None
    event_id = events[0].get("id") if type(events) is list and len(events) == 1 and type(events[0]) is dict else None
    if event_id in (None, "") or PS._NAME_RE.fullmatch("event:" + str(event_id)) is None:
        return "EVENT_ID_MISSING", None
    if type(question) is not str or not question:
        return "QUESTION_MISSING", None
    terms = PS.rule_terms(document)
    if terms is None:
        return "RULE_TEXT_MISSING", None  # a market without stated terms cannot be matched to its research or settlement
    try:
        horizon = PS.when(document.get("endDate"))
    except PS.StudyStop:
        return "HORIZON_UNKNOWN", None
    if precise:
        ends = PS.exact_utc_ns(document["endDate"])
        upper = moment + longest * PS.NS_PER_SECOND
    else:
        ends = horizon
        upper = moment + PS.timedelta(seconds=longest)
    if not moment < ends <= upper:
        return "HORIZON_OUTSIDE_PROTOCOL", None
    return None, {"event_group": "event:" + str(event_id), "market": market, "yes_token_id": tokens[labels.index("Yes")],
                  "horizon_ends_at": document["endDate"], "question_sha256": hashlib.sha256(question.encode("utf-8")).hexdigest(),
                  **terms}


def _enrolment(state: dict, found: dict, at: str) -> dict:
    """The selection from the captured markets alone: event group, orientation, question, rule and horizon come from the
    archived Gamma bytes; a market that cannot be enrolled is refused with its reason and stays in the denominator.
    The journal refuses a capture of a market that the frozen policy does not name."""
    p, events, refused, seen = state["protocol"], [], [], []
    groups = {e["event_group"] for e in p["development"]} | set(state["events"])
    markets = {e["market_id"] for e in p["development"]} | {e["market"]["market_id"] for e in state["events"].values()}
    for receipt_id, (path, core) in sorted(found.items(), key=lambda item: (int(item[1][1]["market"]["market_id"]), item[0])):
        PS.require(core["last_received_at"] is not None and PS.when(core["last_received_at"]) <= PS.when(at),
                   "STUDY_ENROLMENT_CAPTURE_NOT_COMPLETE")  # nothing seen after the enrolment can have chosen it
        seen.append(PS.when(core["last_received_at"]))
        market = core["market"]
        gamma = None
        if p["discovery_policy"]["schema_id"] == PS.POLICY_V2:
            gamma = _session_gamma(path, core)
            PS.require(bool(gamma), "GAMMA_ROW_MISSING")
        reason, event = _gamma_event(path, market, at, p["window"]["longest_horizon_seconds"], gamma)
        if reason is None and market["market_id"] in markets:
            reason = "MARKET_REPEATED"
        if reason is None and event["event_group"] in groups:
            reason = "EVENT_GROUP_REPEATED"  # one market per event group: the first captured market in id order
        if reason is not None:
            refused.append({"capture_receipt_id": receipt_id, "market_id": market["market_id"], "reason": reason})
            continue
        groups.add(event["event_group"])
        markets.add(market["market_id"])
        events.append(dict(event, capture_receipt_id=receipt_id))
    chosen = {"captures": sorted(found), "events": events, "refused": refused}
    return {"as_of": max(seen).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "discovery_policy_sha256": p["discovery_policy_sha256"],
            "selection_sha256": PS.digest(chosen), **chosen}


def _event_of(state: dict, market: dict) -> str:
    groups = [g for g, e in state["events"].items() if e["market"] == market]
    PS.require(len(groups) == 1, "STUDY_EVENT_NOT_ENROLLED")
    return groups[0]


def _researched(state: dict, path: Path) -> dict:
    """A forecast whose producer is one cold-verified integrated research receipt: the accepted P2 hand-off, its method,
    pipeline, market and question, its cutoff, and the native B3 receipt it priced, with the book's own baseline."""
    from tools.alpha import run_integrated_research_campaign as IRC  # lazy: that command imports this one
    try:
        checked = IRC.verify(path, kind="research")
        PS.require(checked["status"] == "VERIFIED", "STUDY_PRODUCER_UNVERIFIED")
        core = IRC._core(path)["core"]
    except IRC.STOPS:
        raise PS.StudyStop("STUDY_PRODUCER_UNVERIFIED") from None
    economics, economics_id, _ = B3.admitted_binding(path / "inputs" / "economics")
    PS.require(economics_id == core["economics"]["receipt_id"], "STUDY_PRODUCER_UNVERIFIED")
    group, target, forecast = _event_of(state, economics["market"]), core["target"], core["forecast"]
    market = state["events"][group]["market"]
    PS.require((target["market_id"].rsplit(":", 1)[-1], target["condition_id"], sorted(t.rsplit(":", 1)[-1] for t in target["token_ids"]))
               == (market["market_id"], market["condition_id"], sorted(market["token_ids"])), "STUDY_PRODUCER_MARKET_MISMATCH")
    decision, event, p = economics["decision"], state["events"][group], state["protocol"]
    # the decision is the frozen rule's over the verified probability and the book; the B3 receipt must have priced exactly it
    rule = PS.decide(p, forecast["p_yes"], economics["market_p_yes_at_decision"])
    token = None if rule["side"] is None else event["yes_token_id"] if rule["side"] == "YES" \
        else next(t for t in market["token_ids"] if t != event["yes_token_id"])
    if rule["decision"] == "TRADE":
        PS.require(economics["token_id"] == token and PS.Decimal(decision["limit_price"]) == PS.Decimal(rule["limit_price"])
                   and PS.Decimal(decision["shares"]) == p["size"]["shares"], "STUDY_DECISION_RULE_MISMATCH")
    return {"event_group": group, "decision": rule["decision"], "reason": rule["reason"], "p_yes": forecast["p_yes"],
            "market_p_yes": economics["market_p_yes_at_decision"], "cutoff": core["as_of"], "decided_at": decision["decided_at"],
            "token_id": token, "limit_price": decision["limit_price"] if token else None, "method_sha256": forecast["method_sha256"],
            "cost_usd": economics["event_cost_usd"],
            "producer": {"kind": "RESEARCH", "receipt_id": checked["receipt_id"], "economics_receipt_id": economics_id,
                         "source_receipt_id": economics["forecast"]["source_receipt_id"],
                         "acceptance": core["specialist"]["forecast_acceptance"], "evidence_origin": core["evidence_origin"],
                         "pipeline_sha256": core["code_identity"].rsplit(":", 1)[-1], "question_sha256": target["question_sha256"],
                         "rule_sha256": target["rule_sha256"], "terms_sha256": _decision_terms(path / "inputs" / "economics", economics),
                         "decision_rule_sha256": PS.digest(p["decision_rule"])}}


def _decision_terms(folder: Path, economics: dict) -> str:
    """The resolution terms of the exact Gamma row the B3 receipt read at decision time."""
    rows = [r for r in raw_rows(folder / "inputs" / "capture", "GAMMA") if r["occurrence_id"] == economics["market_facts"]["raw_occurrence_id"]]
    PS.require(len(rows) == 1, "STUDY_RULE_MISMATCH")
    terms = PS.rule_terms(PS._loads(rows[0]["body"]))
    PS.require(terms is not None, "STUDY_RULE_MISMATCH")
    return terms["rule_sha256"]


def _declared(body: object) -> dict:
    """A typed forecast file: kept as a diagnostic, recorded as DECLARED, and never able to qualify."""
    PS.require(type(body) is dict and "producer" not in body and "source_receipt_id" in body, "STUDY_INPUT_INVALID")
    rest = {k: v for k, v in body.items() if k != "source_receipt_id"}
    return dict(rest, producer={"kind": "DECLARED", "source_receipt_id": body["source_receipt_id"]})


def _executed(state: dict, path: Path) -> dict:
    body = B3.study_execution(path)
    body["event_group"] = _event_of(state, body["market"])
    forecast = state["events"][body["event_group"]]["forecast"]
    return _fok(body, forecast["producer"]) if forecast is not None else body


def _rederive(root: Path, state: dict, entry: dict) -> None:
    """Cold: the entry again from the study's own evidence copies, or a refusal."""
    kind, body, at = entry["kind"], entry["body"], entry["at"]
    if kind == "FREEZE" and body["protocol"]["discovery_policy"]["schema_id"] == PS.POLICY_V2:
        ORS.check_policy(body["protocol"], open_cohort(_held(root, "cohort", body["protocol"]["discovery_policy"]["cohort_id"])))
    elif kind == "FORECAST" and body["producer"]["kind"] == "HUNTER":
        economics = body["producer"]["economics_receipt_id"]
        derived = _hunted(state, _held(root, "hunter", body["producer"]["receipt_id"]),
                          None if economics is None else _held(root, "economics", economics),
                          state["events"][body["event_group"]]["market"])
        PS.require(all(derived[field] == body[field] for field in ("decided_at", "cutoff")), "STUDY_PRODUCER_LINK_INVALID")
        PS.require(derived == body, "STUDY_EVIDENCE_MISMATCH")
    elif kind == "ENROL":
        found = {}
        for receipt_id in body["captures"]:
            core, opened = open_capture(_held(root, "enrolment", receipt_id))
            PS.require(opened == receipt_id and core["evidence_origin"] == state["protocol"]["evidence_origin"], "STUDY_EVIDENCE_MISMATCH")
            found[receipt_id] = (_held(root, "enrolment", receipt_id), core)
        PS.require(_enrolment(state, found, at) == body, "STUDY_EVIDENCE_MISMATCH")
    elif kind == "FORECAST" and body["producer"]["kind"] == "RESEARCH":
        PS.require(_researched(state, _held(root, "research", body["producer"]["receipt_id"])) == body, "STUDY_EVIDENCE_MISMATCH")
    elif kind == "EXECUTION":
        PS.require(_executed(state, _held(root, "economics", body["economics_receipt_id"])) == body, "STUDY_EVIDENCE_MISMATCH")
    elif kind == "RELEASE":
        for receipt_id in body["captures"]:
            core, opened = open_capture(_held(root, "settlement", receipt_id))
            PS.require(opened == receipt_id and core["evidence_origin"] == state["protocol"]["evidence_origin"], "STUDY_EVIDENCE_MISMATCH")
    elif kind == "RESULT":
        held = {c: (_held(root, "settlement", c), open_capture(_held(root, "settlement", c))[0]) for c in state["released"]["captures"]}
        PS.require(_settlements(state, held) == body["settlements"], "STUDY_EVIDENCE_MISMATCH")


def _source(value: object) -> Path:
    path = REL._caller_path(str(value), directory=True, scratch=None)
    PS.require(path is not None, "INPUT_PATH_UNUSABLE")
    return path


def study(step: str, study_dir: Path, input_path: Path | None = None, economics: Path | None = None, captures: list | None = None,
          research: Path | None = None, cohort: Path | None = None) -> dict:
    """Append exactly one step. Time comes from this host's clock, never from an input."""
    PS.require((cohort is None or step == "freeze") and ((input_path is not None) + (research is not None) == 1 if step == "forecast" else
                (input_path is not None) == (step in FROM_FILE) and research is None)
               and (economics is not None) == (step == "execution")
               and (bool(captures) if step == "enrol" else not captures or step in ("release", "evaluate")), "STUDY_INPUT_INVALID")
    if step == "freeze":
        root = _new(study_dir)
        body = {"protocol": PS.validate_protocol(_json(Path(input_path), "STUDY_INPUT_INVALID"))}
        PS.require(body["protocol"]["release"] == _release(), "STUDY_RELEASE_MISMATCH")
        v2 = body["protocol"]["discovery_policy"]["schema_id"] == PS.POLICY_V2
        PS.require(v2 == (cohort is not None), "STUDY_INPUT_INVALID")
        if v2:  # the study's universe is the whole frozen cohort; its copy is study evidence
            frozen = _source(cohort)
            ORS.check_policy(body["protocol"], open_cohort(frozen))
        (root / "journal").mkdir(parents=True)
    root = B3._scratch(study_dir)
    PS.require((root / "journal").is_dir(), "STUDY_NOT_FOUND")
    state, entries = _load_study(root)
    kind, at, protocol = STEPS[step], _now(), state["protocol"]
    if step == "evaluate" and state["phase"] == "COMPLETE" and not (root / "study_receipt.json").exists():
        return _finish(root, state, entries)  # a crash came after the last entry: only its two derived files are missing
    _prune(root, entries)
    if step == "freeze":
        if body["protocol"]["discovery_policy"]["schema_id"] == PS.POLICY_V2:
            _keep(root, "cohort", body["protocol"]["discovery_policy"]["cohort_id"], frozen)
    elif step == "enrol":
        PS.require(state["phase"] == "OPEN", "STUDY_ORDER_INVALID")
        found = _captures(captures, protocol["evidence_origin"])
        body = _enrolment(state, found, at)
        PS.apply(state, kind, body, at)
        for receipt_id, (path, _) in found.items():
            _keep(root, "enrolment", receipt_id, path)
    elif step == "forecast" and research is not None:
        source = _source(research)
        body = _researched(state, source)
        PS.apply(state, kind, body, at)
        _keep(root, "research", body["producer"]["receipt_id"], source)
    elif input_path is not None:
        body = _json(Path(input_path), "STUDY_INPUT_INVALID")
        if step == "forecast":
            body = _declared(body)
    elif step == "execution":
        source = _source(economics)
        body = _executed(state, source)
        PS.apply(state, kind, body, at)
        _keep(root, "economics", body["economics_receipt_id"], source)
    elif step == "close":
        body = {"experiment_id": None, "membership_sha256": PS.membership_sha256(state)}
        PS.apply(state, kind, body, at)  # the journal must allow it before a registry exists
        if not (root / REGISTRY).exists():  # otherwise a crash came after registration: use that same cohort
            _register(root, state, at)
        body["experiment_id"] = _registered(root, state)["experiment"].experiment_id
    elif step == "release":
        PS.require(state["phase"] == "CLOSED", "STUDY_ORDER_INVALID")
        found = _captures(captures, protocol["evidence_origin"])
        body = {"experiment_id": state["closed"]["experiment_id"], "captures": sorted(found)}
        PS.apply(state, kind, body, at)
        for receipt_id, (path, _) in found.items():  # the outcome evidence is fixed here, before the holdout opens
            _keep(root, "settlement", receipt_id, path)
        _release_holdout(root, state, at)
    else:
        PS.require(state["phase"] == "RELEASED", "STUDY_ORDER_INVALID")
        if captures:
            PS.require(sorted(_captures(captures, protocol["evidence_origin"])) == state["released"]["captures"],
                       "STUDY_SETTLEMENT_INPUT_CHANGED")  # fixed at release
        held = {}
        for receipt_id in state["released"]["captures"]:  # only the study's own copies: a recovery reads the same bytes
            core, opened = open_capture(_held(root, "settlement", receipt_id))
            PS.require(opened == receipt_id, "STUDY_EVIDENCE_MISMATCH")
            held[receipt_id] = (_held(root, "settlement", receipt_id), core)
        body = _result(root, state, held)
    state = PS.apply(state, kind, body, at)
    head = _append(root, entries, kind, body, at)
    if kind == "RESULT":
        return _finish(root, *_load_study(root))
    return {"status": "STEP_RECORDED", "step": step, "entries": len(entries) + 1, "phase": state["phase"], "head_sha256": head}


def _finish(root: Path, state: dict, entries: list) -> dict:
    head, found = PS.digest(entries[-1]), state["result"]["evaluation"]
    final, planned = _study_receipt(state, head)
    (root / "proposal.json").unlink(missing_ok=True)  # without a receipt nothing referred to it
    if planned is not None:
        _seal(root / "proposal.json", planned)
    _seal(root / "study_receipt.json", final)
    return {"status": "STEP_RECORDED", "step": "evaluate", "entries": len(entries), "phase": state["phase"], "head_sha256": head,
            "result": found["status"], "blockers": found["blockers"], "proposal": planned is not None,
            "qualification_blockers": final["qualification_blockers"]}


def _settlements(state: dict, captures: dict) -> dict:
    """Every outcome as of the due time from the named captures ({receipt id: (folder, core)})."""
    outcomes, due = {}, PS.evaluation_at(state["protocol"])
    for group, event in state["events"].items():
        committed = event["forecast"]["at"] if event["forecast"] else event["enrolled_at"]
        mine = {rid: path for rid, (path, core) in captures.items() if core["market"] == event["market"]}
        outcomes[group] = settlement(mine, event["market"], committed, due, event["rule_sha256"])
    return outcomes


def _result(root: Path, state: dict, captures: dict) -> dict:
    outcomes = _settlements(state, captures)
    evaluation = PS.evaluate(state["protocol"], PS.study_events(state, outcomes), state["failures"])
    return {"settlements": outcomes, "evaluation": evaluation, "evidence_receipt_id": _record_evidence(root, state, evaluation)}


def _study_receipt(state: dict, head: str) -> tuple[dict, dict | None]:
    p, result = state["protocol"], state["result"]
    final = {"schema_id": STUDY_SCHEMA, "journal_head_sha256": head, "protocol_sha256": PS.digest(p), "evidence_origin": p["evidence_origin"],
             "evidence_ceiling": PS.CEILING[p["evidence_origin"]], "evaluation": result["evaluation"],
             "evidence_receipt_id": result["evidence_receipt_id"], "enrolment": PS.enrolment(state),
             "qualification_blockers": PS.qualification(state), "code_identity": code_identity(), "accepted": False}
    return final, PS.proposal(p, result["evaluation"], PS.digest(final), final["qualification_blockers"])


def verify_study(study_dir: Path) -> dict:
    """Cold and portable: the journal chain, then every entry derived again from the study's own evidence copies, the
    one registry look, and the receipt. A missing, changed, extra or foreign copy refuses."""
    root = B3._scratch(study_dir)
    PS.require((root / "journal").is_dir(), "STUDY_NOT_FOUND")
    state, entries = _load_study(root)
    wanted = {_held(root, kind, rid) for kind, rid in _referenced(entries)}
    present = {path for path in (root / "evidence").glob("*/*")} if (root / "evidence").is_dir() else set()
    PS.require(present == wanted and all(p.is_dir() for p in present)
               and (not (root / "evidence").is_dir() or {p.name for p in (root / "evidence").iterdir()} <= set(EVIDENCE)),
               "STUDY_EVIDENCE_EXTRA_OR_MISSING")
    replay = PS.new_state()
    for entry in entries:
        _rederive(root, replay, entry)
        replay = PS.apply(replay, entry["kind"], entry["body"], entry["at"])
    if state["closed"] is not None:
        found = _registered(root, state)
        PS.require([r.run_evidence_receipt_id for r in found["evidence"]] == ([state["result"]["evidence_receipt_id"]] if state["result"] else [])
                   or state["phase"] == "RELEASED", "STUDY_RECEIPT_INVALID")
    if state["result"] is not None:
        final, planned = _study_receipt(state, PS.digest(entries[-1]))
        PS.require(_json(root / "study_receipt.json", "STUDY_RECEIPT_INVALID") == final
                   and (root / "proposal.json").exists() == (planned is not None)
                   and (planned is None or _json(root / "proposal.json", "STUDY_RECEIPT_INVALID") == planned), "STUDY_RECEIPT_INVALID")
    return {"status": "VERIFIED", "kind": "study", "phase": state["phase"], "entries": len(entries),
            "result": state["result"] and state["result"]["evaluation"]["status"], "network_attempts": 0}


# ------------------------------------------------------------------ S10-CAP-OPERATIONAL-SCALING-01: bounded capture sessions


def _raw_seal(path: Path, raw: bytes) -> None:
    from tools.alpha.run_nine_role_coordination import _fsync_dir
    with open(path, "xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_dir(path.parent)


def _session_input(record_path: Path, cohort_dir: Path | None) -> tuple:
    """Paths and their separation, then the record schema: (record file, raw, sha, session, cohort folder or None)."""
    PS.require(Path(record_path).is_absolute() and not REL._unsafe_entry(Path(record_path), directory=False), "SESSION_INPUT_INVALID")
    record_file = Path(record_path).resolve()
    cohort = None if cohort_dir is None else _source(cohort_dir)
    PS.require(not REL._inside(record_file, REPO_ROOT) and (cohort is None or not REL._inside(record_file, cohort)),
               "SESSION_RECORD_NOT_SEPARATE")
    raw = _bytes(record_file, "SESSION_RECORD_INVALID")
    session = ORS.validate_session(SGCLI._strict_json(raw, "SESSION_RECORD_INVALID"))
    return record_file, raw, hashlib.sha256(raw).hexdigest(), session, cohort


def _study_markets(session: dict, study_dir: Path | None) -> list | None:
    """A SETTLEMENT record admits exactly the enrolled markets of the study whose journal head it names."""
    if session["purpose"] == "DECISION":
        PS.require(study_dir is None, "SESSION_INPUT_INVALID")
        return None
    PS.require(study_dir is not None, "SESSION_INPUT_INVALID")
    state, entries = _load_study(B3._scratch(study_dir))
    PS.require(bool(entries) and PS.digest(entries[-1]) == session["chunk"]["study"], "SESSION_COHORT_MISMATCH")
    return [e["market"] for e in state["events"].values()]


def _child_state(folder: Path, marker: dict, session: dict) -> tuple:
    """(outcome, receipt id, core) of one child from its canonical folder, never from a stored label."""
    if not (folder / "receipt.json").exists():
        return ORS.INTERRUPTED, None, None  # its marker and owner witness exist; acquire.lock proves the process ended
    try:
        core, receipt_id = open_capture(folder)
        plan = ORS.child_plan(session, core["market"])
        PS.require((folder / "plan.json").read_bytes() == SG.canonical_bytes(plan)
                   and hashlib.sha256(SG.canonical_bytes(plan)).hexdigest() == marker["plan_sha256"]
                   and _json(folder / "attempt.json", "SESSION_EVIDENCE_INVALID") == marker
                   and core["market"]["market_id"] == marker["market_id"], "SESSION_EVIDENCE_INVALID")
    except STOPS:
        return ORS.UNCERTAIN, None, None
    return ORS.outcome(core["native"], core["counts"]["accepted"]), receipt_id, core


def _history(root: Path, sha: str, session: dict) -> list[dict]:
    """Every child of one session from its canonical home, in ordinal order; any unprovable entry stops."""
    home = root / f"session-{sha}"
    found = [(m, owned) for _, m, owned in _ledger(root) if "kind" in m and m["session_sha256"] == sha]
    PS.require(all(owned for _, owned in found), "SESSION_EVIDENCE_INVALID")  # a child marker without its witness
    children = []
    for marker, _ in sorted(found, key=lambda item: item[0]["ordinal"]):
        PS.require(marker["reserved"] == session["per_attempt"] and marker["budget"] == session["budget"]
                   and marker["until"] == session["valid_until"], "SESSION_EVIDENCE_INVALID")
        state, receipt_id, core = _child_state(home / ORS.child_name(marker["ordinal"]), marker, session)
        children.append({"ordinal": marker["ordinal"], "market_id": marker["market_id"], "retry_of": marker["retry_of"],
                         "state": state, "receipt_id": receipt_id, "core": core})
    names = {p.name for p in home.iterdir()} if home.is_dir() else set()
    PS.require(names <= {"record.json", "typed.json"} | {ORS.child_name(c["ordinal"]) for c in children}, "SESSION_EVIDENCE_INVALID")
    PS.require(all(c["state"] != ORS.UNCERTAIN for c in children), "SESSION_EVIDENCE_INVALID")
    for index, child in enumerate(children):  # each retry names the previous child of its market
        earlier = [c["ordinal"] for c in children[:index] if c["market_id"] == child["market_id"]]
        PS.require(child["retry_of"] == (earlier[-1] if earlier else None), "SESSION_EVIDENCE_INVALID")
    return children


def _states(children: list, markets: list, session: dict) -> dict:
    ids = [m["market_id"] for m in markets]
    PS.require(all(c["market_id"] in ids for c in children) and len(children) <= session["max_attempts"], "SESSION_EVIDENCE_INVALID")
    return {i: ORS.market_state([c["state"] for c in children if c["market_id"] == i], session["max_retries_per_market"]) for i in ids}


def _tally(states: dict) -> dict:
    out: dict = {}
    for value in states.values():
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))


def session_run(record_path: Path, cohort_dir: Path, allow_network: bool, transports: dict | None = None,
                study_dir: Path | None = None) -> dict:
    """One market at a time in chunk order until done, killed, expired or refused; every child is a native v1 capture."""
    record_file, raw, sha, session, cohort_path = _session_input(record_path, cohort_dir)
    PS.require(_typed_digest() == sha, "CAPTURE_DIGEST_MISMATCH")
    PS.require(session["release"] == _release(), "CAPTURE_RELEASE_MISMATCH")
    cohort = open_cohort(cohort_path)
    markets = ORS.admitted(session, cohort, _study_markets(session, study_dir))
    PS.require(PS.when(session["valid_from"]) <= PS.when(_now()), "CAPTURE_WINDOW_NOT_OPEN")
    check = lambda: ORS.stop_reason((Path(session["state_root"]) / "KILL").exists(), _now(), session)  # noqa: E731
    reason = check()
    PS.require(reason != "KILL", "SESSION_KILLED")
    PS.require(reason is None, "CAPTURE_WINDOW_CLOSED")
    PS.require(allow_network is True, "NETWORK_NOT_ALLOWED")
    root = _state_root(session["state_root"], (REPO_ROOT, record_file.parent, cohort_path))
    written = []
    with _hold(root, "acquire.lock", "CAPTURE_ACQUISITION_BUSY"):
        home = root / f"session-{sha}"
        home.mkdir(exist_ok=True)
        if not (home / "record.json").exists():
            _raw_seal(home / "record.json", raw)
        PS.require((home / "record.json").read_bytes() == raw, "SESSION_EVIDENCE_INVALID")
        if not (home / "typed.json").exists():
            _seal(home / "typed.json", {"record_sha256": sha, "typed_at": _now()})
        while True:
            states = _states(_history(root, sha, session), markets, session)
            reason = check()
            if reason:
                return _session_result("SESSION_STOPPED", reason, written, states)
            market = next((m for m in markets if states[m["market_id"]] in ("NOT_REACHED", "RETRYABLE")), None)
            if market is None:
                return _session_result("SESSION_COMPLETE", None, written, states)
            plan = ORS.child_plan(session, market)
            marker = _consume_child(root, session, sha, market, hashlib.sha256(SG.canonical_bytes(plan)).hexdigest())
            child, began = home / ORS.child_name(marker["ordinal"]), time.monotonic()
            PS.require(not child.exists(), "SESSION_EVIDENCE_INVALID")
            left = lambda: min(session["per_attempt"]["runtime_seconds"] - int(time.monotonic() - began),  # noqa: E731
                               int((PS.when(session["valid_until"]) - PS.when(_now())).total_seconds()))
            core = _acquire(child, plan, marker, left, transports, check)
            receipt = _receipt(CAPTURE_SCHEMA, core, child)
            state = ORS.outcome(core["native"], core["counts"]["accepted"])
            written.append({"ordinal": marker["ordinal"], "state": state, "receipt_id": receipt["receipt_id"]})
            if state == ORS.KILLED:  # kill or expiry never authorizes another attempt in this run
                return _session_result("SESSION_STOPPED", core["native"]["stopped_by"], written,
                                       _states(_history(root, sha, session), markets, session))


def _session_result(status: str, stopped_by: str | None, written: list, states: dict) -> dict:
    return {"status": status, "stopped_by": stopped_by or "NONE", "children_written": written, "markets": _tally(states)}


def _view(session: dict, sha: str, children: list) -> dict:
    return {"session_sha256": sha, "cohort_id": session["cohort"], "chunk": session["chunk"], "purpose": session["purpose"],
            "per_attempt": session["per_attempt"], "max_retries_per_market": session["max_retries_per_market"],
            "children": [{k: c[k] for k in ("ordinal", "market_id", "retry_of", "state", "receipt_id")} for c in children]}


def _write_view(root: Path, sha: str, session: dict, children: list, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for child in children:
        if child["receipt_id"] is not None:
            shutil.copytree(root / f"session-{sha}" / ORS.child_name(child["ordinal"]), target / ORS.child_name(child["ordinal"]))
    _seal(target / "session.json", _view(session, sha, children))


def _session_root(session: dict, state_root: Path, sha: str, raw: bytes) -> Path:
    root = Path(state_root).resolve()
    home = root / f"session-{sha}"
    PS.require(os.path.normcase(str(root)) == os.path.normcase(os.path.abspath(session["state_root"]))
               and (home / "record.json").is_file() and (home / "record.json").read_bytes() == raw, "SESSION_EVIDENCE_INVALID")
    typed = _json(home / "typed.json", "SESSION_EVIDENCE_INVALID")
    PS.require(type(typed) is dict and set(typed) == {"record_sha256", "typed_at"} and typed["record_sha256"] == sha, "SESSION_EVIDENCE_INVALID")
    return root


def session_export(record_path: Path, state_root: Path, to: Path) -> dict:
    """Offline and read-only on the root: the sealed children byte for byte and their view, for later offline steps."""
    target = _new(to)
    _, raw, sha, session, _ = _session_input(record_path, None)
    root = _session_root(session, state_root, sha, raw)
    PS.require(not REL._inside(target, root), "SESSION_INPUT_INVALID")
    children = _history(root, sha, session)
    _write_view(root, sha, session, children, target)
    return {"status": "RUN_COMPLETE", "kind": "session_export", "children": len(children), "network_attempts": 0}


def session_verify(record_path: Path, state_root: Path, cohort_dir: Path, export: Path | None = None,
                   study_dir: Path | None = None) -> dict:
    """Read-only, no lock, no network: recompute every child of the canonical history from its evidence."""
    _, raw, sha, session, cohort_path = _session_input(record_path, cohort_dir)
    cohort = open_cohort(cohort_path)
    markets = ORS.admitted(session, cohort, _study_markets(session, study_dir))
    root = _session_root(session, state_root, sha, raw)
    children = _history(root, sha, session)
    states = _states(children, markets, session)
    if export is not None:
        with tempfile.TemporaryDirectory() as folder:
            view = Path(folder).resolve() / "view"
            _write_view(root, sha, session, children, view)
            PS.require(_full_tree(_source(export)) == _full_tree(view), "SESSION_EXPORT_MISMATCH")
    return {"status": "VERIFIED", "kind": "session", "children": len(children), "markets": _tally(states),
            "reserved_requests": len(children) * session["per_attempt"]["requests"],
            "used_raw_rows": sum(c["core"]["counts"]["raw"] for c in children if c["core"] is not None),
            "unknown": sum(c["state"] == ORS.INTERRUPTED for c in children), "network_attempts": 0}


def open_export(folder: Path) -> dict:
    """An exported session view: every sealed child cold through native ``open_capture`` and its stated outcome re-derived."""
    path = _source(folder)
    view = _json(path / "session.json", "SESSION_EXPORT_INVALID")
    PS.require(type(view) is dict and set(view) == {"session_sha256", "cohort_id", "chunk", "purpose", "per_attempt",
                                                     "max_retries_per_market", "children"}
               and type(view["children"]) is list and all(type(c) is dict for c in view["children"]), "SESSION_EXPORT_INVALID")
    sealed = [c for c in view["children"] if c.get("receipt_id") is not None]
    PS.require({p.name for p in path.iterdir()} == {"session.json"} | {ORS.child_name(c["ordinal"]) for c in sealed}, "SESSION_EXPORT_INVALID")
    found = []
    for child in view["children"]:
        PS.require(set(child) == {"ordinal", "market_id", "retry_of", "state", "receipt_id"} and type(child["ordinal"]) is int,
                   "SESSION_EXPORT_INVALID")
        if child["receipt_id"] is None:
            PS.require(child["state"] == ORS.INTERRUPTED, "SESSION_EXPORT_INVALID")
            found.append(dict(child, folder=None, core=None))
            continue
        where = path / ORS.child_name(child["ordinal"])
        core, receipt_id = open_capture(where)
        PS.require(receipt_id == child["receipt_id"] and core["market"]["market_id"] == child["market_id"]
                   and ORS.outcome(core["native"], core["counts"]["accepted"]) == child["state"]
                   and core["approval_record_sha256"] == view["session_sha256"], "SESSION_EXPORT_INVALID")
        found.append(dict(child, folder=where, core=core))
    return dict(view, children=found)


# ------------------------------------------------------------------ frozen cohort (3.6 D)


def _screener_rows(op: Path) -> dict:
    """{market id: archived Gamma discovery row} of the first occurrence of each id in the verified pages."""
    from tools.alpha import run_near_term_market_screener as SCR
    out: dict = {}
    for path in sorted(op.glob("receipt-*.json")):
        receipt = SCR.read_record(path)
        if receipt["endpoint_kind"] == "DISCOVERY" and receipt["body_state"] == "AVAILABLE":
            for row in SCR.source_body(receipt, lambda n: SCR.read_bytes(op / n, SCR.CONFIG["max_body_bytes"])):
                key = str(row.get("id")) if type(row.get("id")) in (int, str) else None
                if key is not None and key not in out:
                    out[key] = row
    return out


def _cohort_core(folder: Path, kind: object) -> dict:
    """Re-run the native verifier on the retained discovery copy and derive the cohort from its bytes alone."""
    from tools.alpha import run_alpha_hunter as AH
    from tools.alpha import run_near_term_market_screener as SCR
    names = {p.name for p in folder.iterdir()}
    PS.require(names - {"cohort.json"} <= {"source", "acceptance.json"} and "source" in names, "COHORT_INVALID")
    source, release = folder / "source", _release()
    accepted = _json(folder / "acceptance.json", "COHORT_INVALID") if "acceptance.json" in names else None
    try:
        if kind == "SCREENER":
            checked = SCR.verify(source)
            PS.require(checked["status"] == "VERIFIED", "COHORT_INVALID")
            sha = checked["manifest_sha256"]
            manifest = json.loads(_bytes(source / "op-000001" / "manifest.json", "COHORT_INVALID"))
            return ORS.screener_core(manifest, _screener_rows(source / "op-000001"), sha, release,
                                     ORS.validate_acceptance(accepted, "SCREENER_MANIFEST", sha, release))
        PS.require(kind == "HUNTER_PIT", "COHORT_INVALID")
        checked = AH.verify(source)
        operations = sorted(p for p in source.glob("op-*") if p.is_dir())
        PS.require(checked["status"] == "VERIFIED" and checked["operations"] == 1 and len(operations) == 1, "COHORT_INVALID")
        sha = hashlib.sha256((operations[0] / "terminal.json").read_bytes()).hexdigest()
        manifest = json.loads(_bytes(operations[0] / "manifest.json", "COHORT_INVALID"))
        return ORS.hunter_core(manifest, sha, release, ORS.validate_acceptance(accepted, "HUNTER_TERMINAL", sha, release))
    except PS.StudyStop:
        raise
    except Exception:  # noqa: BLE001 - any native refusal of the copy is one closed code
        raise PS.StudyStop("COHORT_INVALID") from None


def cohort_freeze(kind: str, source_dir: Path, out: Path, operation: str | None = None, acceptance: Path | None = None) -> dict:
    """Seal one frozen cohort from an existing native discovery folder; no discovery request is made here."""
    PS.require(kind in ("SCREENER", "HUNTER_PIT") and (operation is not None) == (kind == "HUNTER_PIT")
               and (operation is None or (PS._NAME_RE.fullmatch(operation) is not None and operation.startswith("op-"))),
               "COHORT_INPUT_INVALID")
    target, source = _new(out), _source(source_dir)
    accepted = None if acceptance is None else REL._caller_path(str(acceptance), directory=False, scratch=None)
    PS.require(acceptance is None or accepted is not None, "INPUT_PATH_UNUSABLE")
    target.mkdir(parents=True, exist_ok=True)
    if kind == "SCREENER":
        shutil.copytree(source, target / "source")
    else:  # only that operation, its index and the root config: a root holding exactly one operation
        (target / "source").mkdir()
        for name in ("config.json", f"index-{operation}.json"):
            shutil.copyfile(source / name, target / "source" / name)
        shutil.copytree(source / operation, target / "source" / operation)
    if accepted is not None:
        shutil.copyfile(accepted, target / "acceptance.json")
    core = _cohort_core(target, kind)
    _seal(target / "cohort.json", {"cohort_id": ORS.cohort_id(core), "core": core})
    return {"status": "RUN_COMPLETE", "kind": "cohort", "cohort_id": ORS.cohort_id(core), "eligible": len(core["eligible"]),
            "evidence_origin": core["evidence_origin"], "pagination_complete": core["pagination_complete"],
            "observed_complete": core["observed_complete"], "network_attempts": 0}


def open_cohort(folder: Path) -> dict:
    """Every consumer of a cohort starts here: the native verifier again, the whole core again, or COHORT_INVALID."""
    sealed = _json(Path(folder) / "cohort.json", "COHORT_INVALID")
    PS.require(type(sealed) is dict and set(sealed) == {"cohort_id", "core"} and type(sealed["core"]) is dict, "COHORT_INVALID")
    core = _cohort_core(Path(folder), sealed["core"].get("source_kind"))
    PS.require(core == sealed["core"] and sealed["cohort_id"] == ORS.cohort_id(core), "COHORT_INVALID")
    return dict(core, cohort_id=sealed["cohort_id"])


# ------------------------------------------------------------------ Hunter study producer (3.6 H)

HUNTER_FILES = ("policy.json", "lifecycle.sqlite3", "hermes.sqlite3")


def _stamp(ns: int) -> str:
    instant = datetime.fromtimestamp(ns // 10**9, timezone.utc).replace(microsecond=(ns // 1000) % 10**6)
    return instant.isoformat().replace("+00:00", "Z")


def _hunter_view(export: dict, candidate: dict, decided_ns: int, mids: dict):
    """(child, venue) at the decision clock from the newest bounded decision child spanning it; (None, None) if there is none.
    The venue records the mid and first book time by token for the selected B3 window."""
    from src.execution_feasibility import public_market as PM
    from src.research_runtime.executable_edge import evaluator as EX
    usable = [c for c in export["children"] if export["purpose"] == "DECISION" and c["state"] == ORS.CAPTURED
              and c["market_id"] == candidate["gamma_market_id"]
              and PS.exact_utc_ns(c["core"]["first_received_at"]) <= decided_ns <= PS.exact_utc_ns(c["core"]["last_received_at"])]
    if not usable:
        return None, None
    child = max(usable, key=lambda c: c["ordinal"])

    def venue(_candidate):
        gamma = [r for r in raw_rows(child["folder"], "GAMMA", candidate["condition_id"]) if PS.exact_utc_ns(r["received_at"]) <= decided_ns]
        books = [PS._loads(r["body"]) for r in raw_rows(child["folder"], "CLOB", candidate["token_id"])
                 if PS.exact_utc_ns(r["received_at"]) <= decided_ns]
        books = [doc for doc in books if type(doc) is dict and doc.get("asset_id") == candidate["token_id"]
                 and doc.get("market") == candidate["condition_id"]]
        window = native_window(child["folder"], candidate["token_id"], child["core"]["first_received_at"], child["core"]["last_received_at"])
        book = EX._book_at(window.events, decided_ns)
        PS.require(bool(gamma) and bool(books) and book is not None, "PILOT_VENUE_INVALID")
        PS.require(EX._mid(book) is not None, "PILOT_VENUE_INVALID")
        document = books[-1]  # venue minimums from the newest native book page, levels from the window
        document.update(timestamp=str(book.receive_time_ns // 10**6), bids=[{"price": str(p), "size": str(q)} for p, q in book.bids],
                        asks=[{"price": str(p), "size": str(q)} for p, q in book.asks])
        snapshot = PM.build_public_venue_snapshot(
            gamma_market_id=candidate["gamma_market_id"], condition_id=candidate["condition_id"], token_id=candidate["token_id"],
            acquisition_started_ns=book.receive_time_ns, acquisition_completed_ns=decided_ns,
            gamma=PM.SourceFetchResult("BODY", gamma[-1]["body"]), clob=PM.SourceFetchResult("BODY", json.dumps(document).encode()))
        start = next(b.receive_time_ns for b in window.events if b.kind == "BOOK")
        mids[candidate["token_id"]] = (EX._mid(book), _stamp(start))
        return snapshot
    return child, venue


def _hunter_core(inputs: Path) -> dict:
    """Everything of H from its retained bytes: the verified operation, the decision clock, the stores and the capture."""
    from src.live_pilot import edge_qualifier as EQ
    from src.live_pilot import hunter_cycle as H
    from src.research_runtime.hermes_controlled_runtime.strategy_manager import load_hermes_strategy_manager_store
    from src.strategy_lifecycle import load_strategy_lifecycle_store
    from tools.alpha import run_alpha_hunter as AH
    hunter = inputs / "hunter"
    try:
        checked = AH.verify(hunter)
    except Exception:  # noqa: BLE001 - the native verifier's refusal is one closed code here
        raise PS.StudyStop("HUNTER_OPERATION_UNVERIFIED") from None
    operations = sorted(p for p in hunter.glob("op-*") if p.is_dir())
    PS.require(checked["status"] == "VERIFIED" and checked["operations"] == 1 and len(operations) == 1, "HUNTER_OPERATION_UNVERIFIED")
    op, terminal_raw = operations[0], (operations[0] / "terminal.json").read_bytes()
    manifest = json.loads((op / "manifest.json").read_bytes())
    stored = json.loads((op / "hermes.json").read_bytes()) if (op / "hermes.json").exists() else None
    ends = sorted(PS.exact_utc_ns(f["end_utc"], "HUNTER_CLOCK_INVALID")
                  for f in manifest["hermes_findings"]
                  if type(f) is dict and f.get("origin") == "REAL_PROVIDER_REPORTED" and type(f.get("end_utc")) is str)
    influence = None if stored is None else stored["influence_evaluated_ns"]
    decided = ORS.decision_clock(manifest["clocks"]["evaluated_ns"], influence, ends)
    PS.exact_utc_stamp(decided)  # refuse a clock outside the representable UTC calendar
    raw = (inputs / "policy.json").read_bytes()
    policy = SGCLI._strict_json(raw, "HUNTER_POLICY_INVALID")
    PS.require(type(policy) is dict and set(policy) in (H.POLICY_KEYS, H.POLICY_KEYS | H.EDGE_FIELDS) and H._canonical(policy) == raw
               and type(policy["strategy_version_ids"]) is dict and type(policy["categories"]) is list
               and set(policy["strategy_version_ids"]) == set(policy["categories"]), "HUNTER_POLICY_INVALID")
    lifecycle = load_strategy_lifecycle_store(inputs / "lifecycle.sqlite3")
    hermes = load_hermes_strategy_manager_store(inputs / "hermes.sqlite3")
    PS.require(lifecycle.is_valid is True and lifecycle.snapshot is not None, "HUNTER_STORE_INVALID")
    versions = {c: lifecycle.snapshot.version_by_id(v) for c, v in policy["strategy_version_ids"].items()}
    PS.require(None not in versions.values(), "HUNTER_RULE_UNPROVEN")
    rules = {EQ.decision_rule_sha256(json.loads(v.strategy_spec_json)["execution_rule"]) for v in versions.values()}
    PS.require(len(rules) == 1, "HUNTER_RULE_UNPROVEN")
    rule_sha, pipeline = rules.pop(), EQ.pipeline_sha256(policy)
    export = open_export(inputs / "session")

    def assessment(version_id):
        latest = hermes.latest_assessment_id(version_id)
        return [a for a in hermes.assessments if a.assessment_id == latest]

    candidates, abstains = H.hunter_candidates(hunter, op.name, policy, decided)
    ready, rows, views, mids = [], {}, {}, {}
    for candidate in candidates:  # causal and capture checks first, each with its own closed code
        found = assessment(policy["strategy_version_ids"][candidate["category"]])
        child, venue = _hunter_view(export, candidate, decided, mids)
        code = ("AS_OF_UNPROVEN" if versions[candidate["category"]].created_time_ns > decided or len(found) != 1
                or found[0].decision_time_ns > decided else "DECISION_CAPTURE_MISSING" if child is None else None)
        rows[candidate["token_id"]] = {"token_id": candidate["token_id"], "market_id": candidate["gamma_market_id"],
                                       "payout_lower": format(candidate["payout_lower"], "f"), "result": code}
        if code is None:
            ready.append(candidate)
            views[candidate["token_id"]] = (child, venue)
        else:
            abstains[code] = abstains.get(code, 0) + 1

    def fresh_assessment(version_id):
        H._require(0 <= decided - assessment(version_id)[0].decision_time_ns <= policy["max_hermes_assessment_age_s"] * H.NS,
                   "PILOT_ASSESSMENT_STALE")
    def rank(items):
        return H.entry_choice(
            items, lambda c: (policy["strategy_version_ids"][c["category"]], versions[c["category"]]), fresh_assessment,
            lambda c: views[c["token_id"]][1](c), policy, lambda: decided)

    chosen, eligible, found = rank(ready)
    for code, number in found.items():
        abstains[code] = abstains.get(code, 0) + number
    for item in eligible:
        rows[item[1]["token_id"]]["result"] = "CHOSEN" if item[1] is chosen[1] else "CAPACITY_NOT_SELECTED"
    # The shared function aggregates refusals. Resolve ambiguous codes with the same pure inputs, never a new clock.
    for candidate in ready:
        row = rows[candidate["token_id"]]
        if row["result"] is None:
            reasons = found if len(found) == 1 else rank([candidate])[2]
            PS.require(len(reasons) == 1, "HUNTER_RULE_UNPROVEN")
            row["result"] = next(iter(reasons))
            if candidate["token_id"] not in mids:
                row["payout_lower"] = None
    # the chosen candidate, else the best ranked, else the lowest token that reached the native economics
    best = chosen[1] if chosen else min(eligible, key=lambda x: (-x[0], x[1]["deadline_ns"], x[1]["token_id"]))[1] if eligible \
        else min(ready, key=lambda c: c["token_id"]) if ready else None
    child = views[best["token_id"]][0] if best is not None else None
    event = None if child is None else _gamma_event(child["folder"], child["core"]["market"], decided, 10**9)[1]
    mid, start = mids.get(best["token_id"], (None, child["core"]["first_received_at"])) if child else (None, None)
    intent = baseline = None
    if chosen is not None:
        stress, candidate, snapshot, economics, _ = chosen
        if mid is not None and event is not None:
            baseline = format((mid if candidate["token_id"] == event["yes_token_id"] else 1 - mid).normalize(), "f")
        intent = {"token_id": candidate["token_id"], "limit_price": format(economics["price"], "f"),
                  "intended_shares": format(economics["shares"], "f"), "order_type": "FOK",
                  "fee_bound": format(economics["hunter_fee"], "f"), "stress_usd": format(stress, "f")}
    return {"schema_id": ORS.HUNTER_SCHEMA, "code_identity": code_identity(), "operation": op.name,
            "terminal_sha256": hashlib.sha256(terminal_raw).hexdigest(),
            "manifest_sha256": hashlib.sha256((op / "manifest.json").read_bytes()).hexdigest(),
            "decision_clock": {"decided_ns": decided, "evaluated_ns": manifest["clocks"]["evaluated_ns"],
                               "influence_evaluated_ns": influence, "finding_end_ns": ends},
            "stores": {name: B3.B2._sha(inputs / name) for name in HUNTER_FILES},
            "pipeline_values": {k: policy[k] for k in EQ.PIPELINE_VALUES}, "execution_pipeline_sha256": pipeline,
            "execution_decision_rule_sha256": rule_sha, "method_sha256": PS.digest({"pipeline": pipeline, "decision_rule": rule_sha}),
            "decision": "TRADE" if chosen is not None else "NO_TRADE",
            "reason": None if chosen is not None else (rows[best["token_id"]]["result"] if best else
                      min(abstains, default="PILOT_NO_ELIGIBLE_PAIR")),
            "abstains": dict(sorted(abstains.items())), "candidates": [rows[k] for k in sorted(rows)], "intent": intent,
            "p_yes": None if mid is None or event is None else ORS.oriented_p_yes(format(best["payout_lower"], "f"), best["token_id"],
                                                                                   event["yes_token_id"]),
            "market_p_yes": baseline, "yes_token_id": event and event["yes_token_id"],
            "terms": event and {k: event[k] for k in ("question_sha256", "rule_sha256", "rule_text_sha256")},
            "capture_receipt_id": child and child["receipt_id"], "market": child and child["core"]["market"],
            "capture_window": child and {"first_received_at": start,
                                         "last_received_at": child["core"]["last_received_at"]},
            "capture_origin": child["core"]["evidence_origin"] if child else None,
            "costs": {"operating_usd": None, "provider_usd": None}}


def _hunter_origin(inputs: Path, core: dict) -> str:
    """RECORDED_CAPTURE only with a matching acceptance of the operation terminal and a recorded decision child."""
    found = inputs / "acceptance.json"
    accepted = found.exists() and ORS.validate_acceptance(_json(found, "ACCEPTANCE_INVALID"), "HUNTER_TERMINAL",
                                                          core["terminal_sha256"], _release())
    return PS.CAPTURED if accepted and core["capture_origin"] == PS.CAPTURED else PS.FIXTURE


def _hunter_receipt(inputs: Path) -> dict:
    core = _hunter_core(inputs)
    core["evidence_origin"] = _hunter_origin(inputs, core)
    return {"schema_id": ORS.HUNTER_SCHEMA, "receipt_id": ORS.hunter_receipt_id(core), "core": core}


def hunter_produce(hunter_dir: Path, operation: str, policy: Path, lifecycle: Path, hermes: Path, session_export: Path,
                   out: Path, acceptance: Path | None = None) -> dict:
    """Seal H from retained copies only: no network, account, signer or gateway. H names nothing derived from it."""
    PS.require(type(operation) is str and PS._NAME_RE.fullmatch(operation) is not None and operation.startswith("op-"),
               "HUNTER_INPUT_INVALID")
    target, source = _new(out), _source(hunter_dir)
    inputs = target / "inputs"
    (inputs / "hunter").mkdir(parents=True)
    for name in ("config.json", f"index-{operation}.json"):
        shutil.copyfile(source / name, inputs / "hunter" / name)
    shutil.copytree(source / operation, inputs / "hunter" / operation)
    for given, name in ((policy, "policy.json"), (lifecycle, "lifecycle.sqlite3"), (hermes, "hermes.sqlite3"), (acceptance, "acceptance.json")):
        if given is not None:
            found = REL._caller_path(str(given), directory=False, scratch=target)
            PS.require(found is not None, "INPUT_PATH_UNUSABLE")
            shutil.copyfile(found, inputs / name)
    shutil.copytree(_source(session_export), inputs / "session")
    receipt = _hunter_receipt(inputs)
    _seal(target / "receipt.json", receipt)
    core = receipt["core"]
    return {"status": "RUN_COMPLETE", "kind": "hunter", "receipt_id": receipt["receipt_id"], "decision": core["decision"],
            "reason": core["reason"], "evidence_origin": core["evidence_origin"], "network_attempts": 0}


def hunter_verify(folder: Path) -> dict:
    """Cold: the whole H again from its retained bytes with the frozen decision clock, never today's clock."""
    path = _source(folder)
    PS.require({p.name for p in path.iterdir()} == {"inputs", "receipt.json"}, "HUNTER_RECEIPT_INVALID")
    PS.require(_json(path / "receipt.json", "HUNTER_RECEIPT_INVALID") == (receipt := _hunter_receipt(path / "inputs")),
               "HUNTER_RECEIPT_INVALID")
    return {"status": "VERIFIED", "kind": "hunter", "receipt_id": receipt["receipt_id"], "core": receipt["core"], "network_attempts": 0}


def hunter_case(receipt: dict, cost_model: dict) -> dict:
    """The B3 real case derived only from H (a TRADE): B then names H as its source and depends on no study entry."""
    core, intent = receipt["core"], receipt["core"]["intent"]
    decided = PS.exact_utc_stamp(core["decision_clock"]["decided_ns"])
    return {"schema_id": "s10-cap-b3-real-economics-case-v1", "capture_receipt_id": core["capture_receipt_id"], "market": core["market"],
            "token_id": intent["token_id"], "outcome_label": "Yes" if intent["token_id"] == core["yes_token_id"] else "No",
            "yes_label": "Yes", "window": {"start": core["capture_window"]["first_received_at"],
                                           "end": core["capture_window"]["last_received_at"]},
            "forecast": {"source_receipt_id": receipt["receipt_id"], "method_sha256": core["method_sha256"], "p_yes": core["p_yes"],
                         "market_p_yes": core["market_p_yes"], "cutoff": decided},
            "decision": {"decided_at": decided, "shares": intent["intended_shares"], "limit_price": intent["limit_price"]},
            "cost_model": cost_model, "costs": core["costs"], "experiment_id": None}


def _other_refusal(core: dict, export: dict, market: dict) -> dict:
    """A second market has its own refusal code, orientation and terms in the retained decision export."""
    rows = [r for r in core["candidates"] if r["market_id"] == market["market_id"] and r["result"] not in ("CHOSEN", "AS_OF_UNPROVEN", "DECISION_CAPTURE_MISSING")]
    PS.require(len(rows) == 1 and rows[0]["token_id"] in market["token_ids"], "STUDY_PRODUCER_LINK_INVALID")
    row = rows[0]
    clock = core["decision_clock"]["decided_ns"]
    child, _ = _hunter_view(export, dict(row, gamma_market_id=market["market_id"]), clock, {})
    PS.require(child is not None and child["core"]["market"] == market and child["core"]["evidence_origin"] == core["capture_origin"],
               "STUDY_PRODUCER_LINK_INVALID")
    _, event = _gamma_event(child["folder"], market, clock, 10**9)
    PS.require(event is not None, "STUDY_PRODUCER_LINK_INVALID")
    return dict(core, decision="NO_TRADE", intent=None, reason=row["result"], market=market, terms=event,
                capture_receipt_id=child["receipt_id"], market_p_yes=None,
                p_yes=None if row["payout_lower"] is None else ORS.oriented_p_yes(row["payout_lower"], row["token_id"], event["yes_token_id"]))


def _hunted(state: dict, h_path: Path, b_path: Path | None, market: dict) -> dict:
    """A FORECAST whose producer is one cold-verified H and, for a TRADE, the B its derived case produced."""
    receipt = hunter_verify(h_path)
    core, p = receipt["core"], state["protocol"]
    PS.require(core["market"] is not None and core["terms"] is not None, "STUDY_PRODUCER_LINK_INVALID")
    export = open_export(h_path / "inputs" / "session")
    PS.require(export["cohort_id"] == p["discovery_policy"]["cohort_id"], "STUDY_PRODUCER_LINK_INVALID")
    if market != core["market"]:
        core = _other_refusal(core, export, market)
    group, trade, intent = _event_of(state, core["market"]), core["decision"] == "TRADE", core["intent"]
    economics_id = None
    decided = PS.exact_utc_stamp(core["decision_clock"]["decided_ns"])
    cost = None if None in core["costs"].values() else format(sum(map(PS.Decimal, core["costs"].values()), PS.Decimal(0)).normalize(), "f")
    if trade:
        PS.require(b_path is not None, "STUDY_PRODUCER_LINK_INVALID")
        economics, economics_id, _ = B3.admitted_binding(b_path)
        PS.require(economics["market"] == market and economics["evidence_origin"] == core["capture_origin"]
                   and economics["cost_model_id"] == p["cost_model_id"] and economics["market_p_yes_at_decision"] == core["market_p_yes"]
                   and economics["forecast"]["method_sha256"] == core["method_sha256"] and economics["forecast"]["p_yes"] == core["p_yes"]
                   and economics["forecast"]["source_receipt_id"] == receipt["receipt_id"]
                   and economics["capture_receipt_id"] == core["capture_receipt_id"] and economics["token_id"] == intent["token_id"]
                   and economics["forecast"]["cutoff"] == decided
                   and economics["decision"] == {"decided_at": decided,
                                                 "shares": intent["intended_shares"], "limit_price": intent["limit_price"]},
                   "STUDY_PRODUCER_LINK_INVALID")
        cost = economics["event_cost_usd"]
    else:
        PS.require(b_path is None, "STUDY_PRODUCER_LINK_INVALID")
    terms = core["terms"]
    return {"event_group": group, "decision": "TRADE" if trade else "REFUSED", "reason": None if trade else core["reason"],
            "p_yes": core["p_yes"], "market_p_yes": core["market_p_yes"], "cutoff": decided, "decided_at": decided,
            "token_id": intent["token_id"] if trade else None, "limit_price": intent["limit_price"] if trade else None,
            "method_sha256": core["method_sha256"], "cost_usd": cost,
            "producer": {"kind": "HUNTER", "receipt_id": receipt["receipt_id"], "source_receipt_id": receipt["receipt_id"],
                         "economics_receipt_id": economics_id, "capture_receipt_id": core["capture_receipt_id"],
                         "evidence_origin": core["evidence_origin"], "pipeline_sha256": core["execution_pipeline_sha256"],
                         "decision_rule_sha256": core["execution_decision_rule_sha256"], "study_rule_sha256": p["decision_rule_sha256"],
                         "question_sha256": terms["question_sha256"], "rule_sha256": terms["rule_text_sha256"],
                         "terms_sha256": terms["rule_sha256"], "intended_shares": intent["intended_shares"] if trade else None,
                         "fee_bound": intent["fee_bound"] if trade else None}}


def _fok(body: dict, producer: dict) -> dict:
    """Rule v2: all or none. A short B3 fill is no fill (no principal, no execution fee); a fill pays the larger fee."""
    if producer["kind"] != "HUNTER":
        return body
    if body["filled"] is None or PS.Decimal(body["filled"]) < PS.Decimal(producer["intended_shares"]):
        return dict(body, filled="0", principal="0", fee="0")
    fee = None if body["fee"] is None else format(max(PS.Decimal(body["fee"]), PS.Decimal(producer["fee_bound"])).normalize(), "f")
    return dict(body, fee=fee)


# ------------------------------------------------------------------ study production driver (3.6 F)

INPUT_LAYOUT = {"sessions", "specialist", "acceptance", "hunter", "campaign", "registry", "cost_model.json"}


def _folders(inputs: Path, name: str) -> list[Path]:
    where = inputs / name
    return sorted(p for p in where.iterdir()) if where.is_dir() else []


def _research_case(protocol: dict, event: dict, child: dict, batch: dict, campaign: dict, model: dict) -> dict:
    """Price the first decision book after enrolment. No subsequent price can select the decision time."""
    from src.research_runtime.executable_edge import evaluator as EX
    from src.data_layer.analytical_research import integrated_research_campaign as IC

    core, market = child["core"], event["market"]
    start, end = core["first_received_at"], core["last_received_at"]
    cutoff = campaign["as_of"]
    yes = event["yes_token_id"]
    window = native_window(child["folder"], yes, start, end)
    book = next((b for b in window.events if b.kind == "BOOK" and
                 PS.when(_stamp(b.receive_time_ns)) >= max(PS.when(event["enrolled_at"]), PS.when(cutoff))), None)
    PS.require(book is not None and EX._mid(book) is not None, "STUDY_DECISION_BOOK_MISSING")
    # The native B3 clock accepts whole seconds only. Never round a book back before it was received.
    start = _stamp(book.receive_time_ns)
    tick = ((book.receive_time_ns + 10**9 - 1) // 10**9) * 10**9
    PS.require(PS.when(_stamp(tick)) < PS.when(end), "STUDY_DECISION_BOOK_MISSING")
    book = EX._book_at(window.events, tick)
    PS.require(book is not None and EX._mid(book) is not None, "STUDY_DECISION_BOOK_MISSING")
    probability = batch["roles"][0]["output"]["p_yes"]
    mid = format(EX._mid(book).normalize(), "f")
    rule = PS.decide(protocol, probability, mid)
    token = yes if rule["side"] != "NO" else next(t for t in market["token_ids"] if t != yes)
    # B3 requires a price even for an abstention. Price only the observed baseline in that case, never an execution.
    return {"schema_id": "s10-cap-b3-real-economics-case-v1", "capture_receipt_id": child["receipt_id"], "market": market,
            "token_id": token, "outcome_label": "Yes" if token == yes else "No", "yes_label": "Yes",
            "window": {"start": start, "end": end},
            "forecast": {"source_receipt_id": batch["receipt_id"], "method_sha256": IC.specialist_method(batch),
                         "p_yes": probability, "market_p_yes": mid, "cutoff": cutoff},
            "decision": {"decided_at": _stamp(tick), "shares": str(protocol["size"]["shares"]),
                         "limit_price": rule["limit_price"] or mid},
            "cost_model": model, "costs": {"operating_usd": None, "provider_usd": None}, "experiment_id": None}


def _research_step(state: dict, inputs: Path, decision: list, step) -> str | None:
    """One native campaign names exactly one target. Repeated steps can supply the other events in any order."""
    from tools.alpha import run_integrated_research_campaign as IRC
    from tools.alpha import run_hermes_provider_specialists as specialists

    p = state["protocol"]
    batches, records = _folders(inputs, "specialist"), _folders(inputs, "acceptance")
    if not batches:
        return "WAITING_FOR_GRANT"
    if not records:
        return "WAITING_FOR_INDEPENDENT_ACCEPTANCE"
    campaign = inputs / "campaign"
    registries = _folders(inputs, "registry")
    if not campaign.is_dir() or not registries or not (inputs / "cost_model.json").is_file():
        return "WAITING_FOR_RESEARCH"
    PS.require(len(registries) == len(records) == len(batches) == 1, "INPUTS_LAYOUT_INVALID")
    batch_path, acceptance, registry = batches[0], records[0], registries[0]
    PS.require(registry.is_file() and not registry.is_symlink() and acceptance.suffix == ".json"
               and not acceptance.is_symlink(), "INPUTS_LAYOUT_INVALID")
    campaign, batch_path = _source(campaign), _source(batch_path)
    try:
        PS.require(IRC.verify(campaign, kind="campaign")["status"] == "VERIFIED", "STUDY_CAMPAIGN_INVALID")
        core = IRC._core(campaign)["core"]
        batch = specialists.read_batch(batch_path, registry, "role-output-p2-v1", p["evidence_origin"])
        record = _json(acceptance, "ACCEPTANCE_INVALID")
        expected = acceptance.stem
        IRC.IC.accept_specialist(batch, core, origin=p["evidence_origin"], release=p["release"],
                                 acceptance=record, acceptance_id=expected)
        target = core["discovery"]["target"]
        groups = [g for g, e in state["events"].items() if e["market"]["market_id"] == target["market_id"].rsplit(":", 1)[-1]]
        PS.require(len(groups) == 1, "STUDY_EVENT_NOT_ENROLLED")
        group = groups[0]
        event = state["events"][group]
        if event["forecast"] is not None:
            PS.require(event["forecast"]["producer"]["source_receipt_id"] == batch["receipt_id"], "STUDY_PRODUCER_LINK_INVALID")
            return None
        PS.require(batch["roles"][0]["status"] == "ACCEPTED" and
                   batch["cooperation"]["outcome"] == "CITATIONS_VERIFIED_REVIEW_REQUIRED", "SPECIALIST_FORECAST_REFUSED")
        children = [c for c in decision if c["state"] == ORS.CAPTURED and c["core"]["market"] == event["market"]
                    and PS.when(c["core"]["last_received_at"]) > PS.when(event["enrolled_at"])]
        if not children:
            return "WAITING_FOR_CAPTURE"
        child = max(children, key=lambda c: (PS.when(c["core"]["last_received_at"]), c["ordinal"]))
        model = _json(inputs / "cost_model.json", "STUDY_INPUT_INVALID")
        case = _research_case(p, event, child, batch, core, model)
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp).resolve()
            (work / "case.json").write_bytes(SG.canonical_bytes(case))
            B3.run_real(child["folder"], work / "case.json", None, work / "b")
            PS.require(B3.admitted_binding(work / "b")[0]["cost_model_id"] == p["cost_model_id"], "STUDY_COST_MODEL_MISMATCH")
            IRC.research(campaign, work / "b", batch_path, registry, p["release"], acceptance, expected, work / "research")
            body = _researched(state, work / "research")
            PS.require(body["event_group"] == group and body["producer"]["source_receipt_id"] == batch["receipt_id"],
                       "STUDY_PRODUCER_LINK_INVALID")
            step("FORECAST", body, (("research", body["producer"]["receipt_id"], work / "research"),))
    except PS.StudyStop:
        raise
    except (KeyError, ValueError, TypeError, OSError, *IRC.STOPS):  # never echo custody input
        raise PS.StudyStop("STUDY_PRODUCER_UNVERIFIED") from None
    return None


def advance(study_dir: Path, inputs_dir: Path) -> dict:
    """One finite offline step over frozen verified inputs: enrol the next prefix, then forecast and execute what exists."""
    root = B3._scratch(study_dir)
    PS.require((root / "journal").is_dir(), "STUDY_NOT_FOUND")
    inputs = _source(inputs_dir)
    PS.require({p.name for p in inputs.iterdir()} <= INPUT_LAYOUT, "INPUTS_LAYOUT_INVALID")
    state, entries = _load_study(root)
    p = state["protocol"]
    PS.require(p["discovery_policy"]["schema_id"] == PS.POLICY_V2, "STUDY_ADVANCE_NEEDS_COHORT")
    exports = [open_export(path) for path in _folders(inputs, "sessions")]
    decision = [c for e in exports if e["purpose"] == "DECISION" and e["cohort_id"] == p["discovery_policy"]["cohort_id"]
                for c in e["children"]]
    wrote, waiting = [], []

    def step(kind: str, body: dict, keep: tuple = ()) -> None:
        nonlocal state, entries
        at = _now()
        PS.apply(state, kind, body, at)
        _prune(root, entries)
        for what, receipt_id, source in keep:
            _keep(root, what, receipt_id, source)
        _append(root, entries, kind, body, at)
        state, entries = _load_study(root)
        wrote.append(kind)

    if state["phase"] == "OPEN":  # (1) the next F03 prefix of the frozen universe
        universe = p["discovery_policy"]["universe"]
        disposed = len(state["events"]) + len(state["refused"])
        found, stop = {}, None
        for market_id in universe[disposed:]:
            mine = sorted((c for c in decision if c["market_id"] == market_id), key=lambda c: c["ordinal"])
            sealed = [c for c in mine if c["core"] is not None]
            eligible = [c for c in sealed if c["state"] in (ORS.CAPTURED, ORS.FAILED, ORS.KILLED, ORS.PAGE_ONLY)
                        and _session_gamma(c["folder"], c["core"])]
            bounded = [c for c in eligible if c["state"] == ORS.CAPTURED]
            rows = [c for c in eligible if c["state"] != ORS.CAPTURED]
            pick = max(bounded or rows, default=None,
                       key=lambda c: (PS.when(c["core"]["last_received_at"]), c["ordinal"], c["receipt_id"]))
            if pick is not None:
                found[pick["receipt_id"]] = (pick["folder"], pick["core"])
                continue
            retries = max((e["max_retries_per_market"] for e in exports), default=0)
            exhausted = bool(mine) and ORS.market_state([c["state"] for c in mine], retries) == "EXHAUSTED"
            stop = "STOPPED_AT_UNDISPOSED_MARKET" if exhausted else "WAITING_FOR_CAPTURE"
            if exhausted and not found:
                reason = f"capture-exhausted:{market_id}"
                if reason not in {e["body"]["reason_code"] for e in entries if e["kind"] == "CAPTURE_FAILURE"}:
                    step("CAPTURE_FAILURE", {"reason_code": reason})
            break
        if found:
            body = _enrolment(state, found, _now())
            step("ENROL", body, tuple(("enrolment", rid, folder) for rid, (folder, _) in found.items()))
        if stop:
            waiting.append(stop)
    research_wait = None
    if state["phase"] == "OPEN" and not PS.hunter_rule(p) and any(e["forecast"] is None for e in state["events"].values()):
        research_wait = _research_step(state, inputs, decision, step)
    hunters = {}
    for path in _folders(inputs, "hunter"):
        checked = hunter_verify(path)
        if checked["core"]["market"] is not None:
            markets = {checked["core"]["market"]["market_id"]}
            markets.update(r["market_id"] for r in checked["core"]["candidates"] if r["result"] not in
                           ("CHOSEN", "AS_OF_UNPROVEN", "DECISION_CAPTURE_MISSING"))
            for market_id in markets:
                PS.require(market_id not in hunters, "STUDY_PRODUCER_LINK_INVALID")
                hunters[market_id] = (path, checked)
    for group, event in sorted(state["events"].items()):  # (2) forecasts, then (3) executions of TRADE forecasts
        if state["phase"] not in ("OPEN", "CLOSED"):
            break
        if event["forecast"] is None and state["phase"] == "OPEN":
            if PS.hunter_rule(p):
                if event["market"]["market_id"] not in hunters:
                    waiting.append("WAITING_FOR_HUNTER")
                    continue
                h_path, checked = hunters[event["market"]["market_id"]]
                core = checked["core"]
                with tempfile.TemporaryDirectory() as temp:
                    work, b_path = Path(temp).resolve(), None
                    if core["decision"] == "TRADE" and event["market"] == core["market"]:
                        case = work / "case.json"
                        case.write_bytes(SG.canonical_bytes(hunter_case(checked, _json(inputs / "cost_model.json", "STUDY_INPUT_INVALID"))))
                        capture = next((c["folder"] for c in decision if c["receipt_id"] == core["capture_receipt_id"]), None)
                        PS.require(capture is not None, "STUDY_PRODUCER_LINK_INVALID")
                        b_path = work / "b"
                        B3.run_real(capture, case, None, b_path)
                    body = _hunted(state, h_path, b_path, event["market"])
                    keep = [("hunter", checked["receipt_id"], h_path)]
                    if b_path is not None:
                        keep.append(("economics", body["producer"]["economics_receipt_id"], b_path))
                    step("FORECAST", body, tuple(keep))
            else:
                waiting.append(research_wait or "WAITING_FOR_GRANT")
                continue
        event = state["events"][group]
        forecast = event["forecast"]
        if forecast is not None and forecast["decision"] == "TRADE" and event["execution"] is None:
            producer = forecast["producer"]
            if producer["kind"] == "RESEARCH":
                held = _held(root, "research", producer["receipt_id"]) / "inputs" / "economics"
                keep = (("economics", producer["economics_receipt_id"], held),)
            elif producer["kind"] == "HUNTER":
                held = _held(root, "economics", producer["economics_receipt_id"])
                keep = ()
            else:
                continue
            step("EXECUTION", _executed(state, held), keep)
    if state["phase"] in ("CLOSED", "RELEASED"):
        waiting.append("WAITING_FOR_SETTLEMENT")
    return {"status": "STEP_RECORDED", "kind": "advance", "wrote": wrote, "waiting": sorted(set(waiting)), "phase": state["phase"],
            "entries": len(entries), "network_attempts": 0}


# ------------------------------------------------------------------ cycle: admitted binding -> native paper -> preflight


def _paper(scratch: Path, work: Path) -> dict:
    """The unmodified native engine on a new journal; risk limits are the operator's file, checked natively."""
    from src.paper_trading.engine import PaperEngine
    from src.paper_trading.models import PaperRiskLimits, PaperTradingError
    from src.paper_trading.runtime import run_wp172_replay
    from src.paper_trading.store import PaperStore
    core, receipt_id, native = B3.admitted_binding(scratch / "inputs" / "economics")
    PS.require(native is not None, "NO_ADMITTED_BINDING")
    try:
        limits = PaperRiskLimits(**_json(scratch / "inputs" / "limits.json", "CYCLE_LIMITS_INVALID"))
        with PaperStore(work / "paper.sqlite3", create=True) as store:
            engine = PaperEngine.create(store, native["binding"], limits, assessment=native["assessment"], cost_model=native["cost_model"],
                                        session_label="S10_OPERATIONAL_CYCLE", created_time_ns=native["binding"].created_time_ns)
            run_wp172_replay(engine, market_truth=native["window"], decision_trace=native["trace"])
            orders = [{"status": o.status, "filled_quantity": o.filled_quantity, "fee_paid": o.fee_paid} for o in engine.state.orders]
    except (PaperTradingError, TypeError, ValueError):
        raise PS.StudyStop("PAPER_ENGINE_REFUSED") from None
    return {"wp_id": PS.WP_ID, "code_identity": code_identity(), "binding_id": native["binding"].binding_id,
            "economics_receipt_id": receipt_id, "evidence_origin": core["evidence_origin"], "evidence_ceiling": core["evidence_ceiling"],
            "paper_orders": orders, "live_orders": 0, "live": False, "capital_usd": 0, "retries": 0}


def cycle(economics: Path, limits_path: Path, scratch_dir: Path, oauth_result: object = None, preflight: dict | None = None) -> dict:
    """One finite pass. Any refusal or failure ends it; nothing is sent and nothing runs again by itself.

    The native preflight needs a witnessed provider choice that exists only in the memory of its own call. The command
    line has none, so there it records the native BLOCKED result and stops."""
    from src.research_runtime.live_preflight_bridge import run_live_preflight_bridge
    scratch = _new(scratch_dir)
    source = REL._caller_path(str(economics), directory=True, scratch=scratch)
    limits = REL._caller_path(str(limits_path), directory=False, scratch=scratch)
    PS.require(source is not None and limits is not None, "INPUT_PATH_UNUSABLE")
    B3._walk(source)
    (scratch / "inputs").mkdir(parents=True)
    shutil.copytree(source, scratch / "inputs" / "economics")
    shutil.copyfile(limits, scratch / "inputs" / "limits.json")
    core = _paper(scratch, scratch)
    absent = dict.fromkeys(("live_config", "alpha_registry_path", "candidate_menu", "menu_venue_snapshots", "evaluated_at_ns",
                            "information_cutoff_ns", "deadline_ns"))
    found = run_live_preflight_bridge(oauth_result, **(preflight or absent))
    core["live_preflight"] = {k: found[k] for k in ("status", "stage", "reason_codes", "evidence_class", "claim", "permit_id",
                                                    "strategy_version_id", "condition_id", "token_id", "calls")}
    receipt = _receipt(CYCLE_SCHEMA, core, scratch)
    return {"status": "RUN_COMPLETE", "receipt_id": receipt["receipt_id"], "evidence_origin": core["evidence_origin"], "live_orders": 0,
            "live_preflight": found["status"]}


def _verify_cycle(scratch: Path) -> dict:
    receipt = _read_receipt(CYCLE_SCHEMA, scratch)
    recorded = dict(receipt["core"])
    preflight = recorded.pop("live_preflight", None)
    PS.require(type(preflight) is dict and preflight["calls"]["order"] == preflight["calls"]["canary"] == 0, "RECEIPT_INVALID")
    with tempfile.TemporaryDirectory() as folder:
        again = _paper(scratch, Path(folder).resolve())
    PS.require(json.loads(SG.canonical_bytes(again)) == recorded, "RECEIPT_CORE_MISMATCH")
    return {"status": "VERIFIED", "kind": "cycle", "receipt_id": receipt["receipt_id"], "network_attempts": 0}


def verify(scratch_dir: Path) -> dict:
    scratch = B3._scratch(scratch_dir)
    PS.require((scratch / "receipt.json").is_file(), "RUN_NOT_SEALED")  # refused or interrupted: uncertain, never resumed
    receipt = _json(scratch / "receipt.json", "RECEIPT_INVALID")
    PS.require(type(receipt) is dict and receipt.get("schema_id") in (CAPTURE_SCHEMA, CYCLE_SCHEMA), "RECEIPT_INVALID")
    if receipt["schema_id"] == CYCLE_SCHEMA:
        return _verify_cycle(scratch)
    core, receipt_id = open_capture(scratch)
    return {"status": "VERIFIED", "kind": "capture", "receipt_id": receipt_id, "evidence_origin": core["evidence_origin"], "network_attempts": 0}


def run_safe(args) -> dict:
    """Closed result for every outcome; never echoes input text, paths, ids or tracebacks."""
    try:
        if args.command == "capture":
            return capture(args.plan, args.approval, args.scratch_dir, args.allow_network)
        if args.command == "session" and args.action == "run":
            return session_run(args.record, args.cohort, args.allow_network, study_dir=args.study_dir)
        with SGCLI.no_network() as attempts:
            if args.command == "session":
                result = (session_export(args.record, args.state_root, args.to) if args.action == "export"
                          else session_verify(args.record, args.state_root, args.cohort, args.export, args.study_dir))
            elif args.command == "cohort":
                result = cohort_freeze(args.source, args.input_dir, args.out, args.operation, args.acceptance)
            elif args.command == "hunter":
                result = (hunter_produce(args.hunter_dir, args.operation, args.policy, args.lifecycle, args.hermes_store,
                                         args.session_export, args.out, args.acceptance) if args.action == "produce"
                          else {k: v for k, v in hunter_verify(args.receipt_dir).items() if k != "core"})
            elif args.command == "study" and args.step == "advance":
                result = advance(args.study_dir, args.inputs)
            elif args.command == "study":
                result = study(args.step, args.study_dir, args.input, args.economics, args.capture, args.research, args.cohort)
            elif args.command == "cycle":
                result = cycle(args.economics, args.limits, args.scratch_dir)
            else:
                result = verify(args.scratch_dir) if args.scratch_dir else verify_study(args.study_dir)
        PS.require(not attempts, "NETWORK_ATTEMPT_BLOCKED")
        return result
    except STOPS as stop:
        return {"status": "STOPPED", "reason_code": str(stop)}
    except FileExistsError:
        return {"status": "STOPPED", "reason_code": "WRITE_ONCE_CONFLICT"}
    except Exception:  # noqa: BLE001 - sanitized
        return {"status": "STOPPED", "reason_code": "INTERNAL_REFUSAL"}


def main(argv: list[str] | None = None) -> int:
    parser = B3._Parser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=B3._Parser)
    one = sub.add_parser("capture")
    for flag in ("--plan", "--approval", "--scratch-dir"):
        one.add_argument(flag, required=True, type=Path)
    one.add_argument("--allow-network", action="store_true")
    one = sub.add_parser("study")
    one.add_argument("--step", required=True, choices=tuple(STEPS) + ("advance",))
    one.add_argument("--study-dir", required=True, type=Path)
    for flag in ("--input", "--economics", "--research", "--cohort", "--inputs"):
        one.add_argument(flag, type=Path)
    one.add_argument("--capture", type=Path, action="append")
    session = sub.add_parser("session").add_subparsers(dest="action", required=True, parser_class=B3._Parser)
    one = session.add_parser("run")
    for flag in ("--record", "--cohort"):
        one.add_argument(flag, required=True, type=Path)
    one.add_argument("--study-dir", type=Path)
    one.add_argument("--allow-network", action="store_true")
    one = session.add_parser("export")
    for flag in ("--record", "--state-root", "--to"):
        one.add_argument(flag, required=True, type=Path)
    one = session.add_parser("verify")
    for flag in ("--record", "--state-root", "--cohort"):
        one.add_argument(flag, required=True, type=Path)
    for flag in ("--export", "--study-dir"):
        one.add_argument(flag, type=Path)
    one = sub.add_parser("cohort").add_subparsers(dest="action", required=True, parser_class=B3._Parser).add_parser("freeze")
    one.add_argument("--source", required=True, choices=("SCREENER", "HUNTER_PIT"))
    one.add_argument("--in", dest="input_dir", required=True, type=Path)
    one.add_argument("--operation")
    one.add_argument("--acceptance", type=Path)
    one.add_argument("--out", required=True, type=Path)
    hunter = sub.add_parser("hunter").add_subparsers(dest="action", required=True, parser_class=B3._Parser)
    one = hunter.add_parser("produce")
    for flag in ("--hunter-dir", "--policy", "--lifecycle", "--hermes-store", "--session-export", "--out"):
        one.add_argument(flag, required=True, type=Path)
    one.add_argument("--operation", required=True)
    one.add_argument("--acceptance", type=Path)
    hunter.add_parser("verify").add_argument("--receipt-dir", required=True, type=Path)
    one = sub.add_parser("cycle")
    for flag in ("--economics", "--limits", "--scratch-dir"):
        one.add_argument(flag, required=True, type=Path)
    which = sub.add_parser("verify").add_mutually_exclusive_group(required=True)
    which.add_argument("--scratch-dir", type=Path)
    which.add_argument("--study-dir", type=Path)
    result = run_safe(parser.parse_args(argv))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
