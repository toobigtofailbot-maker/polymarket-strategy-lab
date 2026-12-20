"""One finite, default-off V2 prospective research campaign in one private state root (S10-CAP-V2-PROSPECTIVE-CAMPAIGN-01).

  admit    --root ROOT --plan FILE --approval FILE       once per scope; the operator types the approval digest
  chunk    --root ROOT --allow-network                   one discovery and decision-capture chunk
  channel  --root ROOT --chunk N --allow-network         one bounded market-channel connection for that chunk
  settle   --root ROOT [--development] --allow-network   one finalized-payout session, at most 32 markets
  study    --root ROOT --step freeze|witness|enrol|forecast|close|release|result [--input FILE]
  develop  --root ROOT --input FILE --out FILE           retrospective development rows for a later protocol
  verify   --root ROOT                                   rebuild everything from the original bytes; no network
  next     --root ROOT                                   the one next step of a second-version campaign and its deadline; read-only
  sources  [--input FILE]                                per-source admission state of given owner rights rows; no network
  plan     --events N --usable U --attempted A --seconds-per-request S [--prepare-seconds P --review-seconds R --record-seconds C]
                                                         with --approve-seconds, --overhead-seconds and --capture-seconds: forecast first

Third-version plans (``s10-v2-campaign-plan-v3``) commit every forecast before its price is read. They have no ``chunk``:
  reserve  --root ROOT --allow-network                   seal the next markets; no book is read
  decide   --root ROOT --allow-network                   the one fresh price of the next committed or missing market
  study    --root ROOT --step reserve|forecast|missing|decide [--input FILE]
  review   --root ROOT --out FILE                        private packet for an independent reviewer; it accepts nothing
  checklist [--root ROOT]                                every outside record a real run still needs
  cost     --root ROOT [--input FILE]                    one private cost receipt, kept apart from the native cost gate

Development plans (``s10-v2-development-plan-v1``) rehearse that order on at most three events and never become a holdout:
  census   --root ROOT --cohort UP_TO_2H|OVER_2H_TO_24H|OVER_24H_TO_7D --allow-network
                                                         the next pages of one fixed cohort; nothing is selected
  supply   --root ROOT                                   what all census pages show, by reason; no network
  study    --root ROOT --step start|reserve|forecast|missing|decide|finish [--input FILE]
  review   --root ROOT --input PROTOCOL --out FILE       before ``start``: what an independent reviewer must name
  power    --input FILE                                  native event counts against a stated supply; no network

A second-version plan (``s10-v2-campaign-plan-v2``) carries one reviewed fee policy, and its forecast step takes only native P2
batch folders, which ``run_v2_forecast_bridge.py`` verifies and this command keeps under ``forecasts/``.

Example: python -B tools/alpha/run_v2_prospective_campaign.py plan --events 223 --usable 1 --attempted 3 --seconds-per-request 1

One plan and one approval per scope cover every chunk of the campaign. Each network command consumes one numbered marker
before its first request, never retries, and stops before any ceiling. Create ``ROOT/KILL`` to stop it. Nothing here signs,
orders, creates an owner record, shares raw data, or accepts a study. ``verify`` proves consistency, not source origin.

Output is one JSON line without paths or market ids. Exit codes: 0 done, 1 refused.
"""
from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_CEILING, Decimal, localcontext
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from src.data_layer.analytical_research import prospective_study as PS  # noqa: E402
from src.data_layer.analytical_research import v2_prospective_campaign as C  # noqa: E402
from src.data_layer.polymarket import market_truth_onchain as ONCHAIN  # noqa: E402
from src.data_layer.polymarket import market_truth_websocket as WS  # noqa: E402
from tools.alpha import run_near_term_market_screener as N  # noqa: E402
from tools.alpha import run_v2_research_pipeline as P  # noqa: E402

D, NS = Decimal, N.NS
SCHEMA = "s10-v2-campaign-evidence-v1"
RPC_URL = ONCHAIN.validate_public_rpc_url("drpc")
KIND_SCOPE = {"DISCOVERY": "DISCOVERY", "BOOK": "CAPTURE", "RPC": "SETTLEMENT"}
FOLDERS = {"CHUNK": "chunks", "CHANNEL": "channels", "SETTLEMENT": "settlements", "RESERVATION": "reservations", "DECISION": "decisions",
           "CENSUS": "census"}
SELECTS, PRICES = ("CHUNK", "RESERVATION"), ("CHUNK", "DECISION")  # one operation of the older versions is both
P2_KINDS = ("FORECAST_P2", "FORECAST_COMMIT")
STATUS_CLASSES = ("HTTP_2XX", "HTTP_4XX", "HTTP_5XX", "REDIRECT_REFUSED", "TRANSPORT_UNAVAILABLE", "TIMEOUT", "OVERSIZE", N.READ_DEADLINE)
PING_SECONDS, HEARTBEAT_LOST_SECONDS, FRAME_BYTES = 10, 30, 1 << 20


# ------------------------------------------------------------------ private files, lock, release


def _release() -> str:
    from tools.alpha import run_operational_completion as OC  # the native exact-release check; heavy import, so only when needed
    return OC._release()


def _typed_digest() -> str:
    from tools.alpha import run_operational_completion as OC
    return OC._typed_digest()


def _hold(root: Path):
    from tools.alpha import run_operational_completion as OC  # native exclusive flock; it refuses where flock does not exist
    return OC._hold(root, "LOCK", "CAMPAIGN_BUSY")


def _root(path: object, *, create: bool = False) -> Path:
    root = N.safe(path)
    if create and not root.exists():
        root.mkdir(mode=0o700)
    PS.require(root.is_dir() and (os.name == "nt" or root.stat().st_mode & 0o077 == 0), "ROOT_NOT_PRIVATE")
    PS.require(os.path.normcase(str(root.resolve())) == os.path.normcase(str(root)), "ROOT_NOT_PRIVATE")
    return root


def _durable(folder: Path) -> None:
    from tools.alpha.run_nine_role_coordination import _fsync_dir
    _fsync_dir(folder)


def _seal(path: Path, value: object) -> None:
    """Create once and make durable; a second writer fails."""
    path.parent.mkdir(mode=0o700, exist_ok=True)
    N.write(path, value)
    _durable(path.parent)


def _seal_raw(path: Path, raw: bytes) -> None:
    path.parent.mkdir(mode=0o700, exist_ok=True)
    with N.safe(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    _durable(path.parent)


def _input(path: object) -> tuple[dict, bytes]:
    raw = N.read_bytes(path, 4 * C.MIB)
    value = PS._loads(raw)
    PS.require(type(value) is dict, "INPUT_INVALID")
    return value, raw


def _numbered(folder: Path, pattern: str) -> list[Path]:
    """Files 1..n of one kind; a gap or a stranger stops everything, and every later read refuses a link."""
    if not folder.exists():
        return []
    paths = sorted(N.safe(folder).iterdir())
    PS.require([p.name for p in paths] == [pattern.format(i) for i in range(1, len(paths) + 1)], "STATE_LAYOUT_INVALID")
    return paths


# ------------------------------------------------------------------ the state root


def admit(root_path: object, plan_path: object, approval_path: object, ports: "Ports") -> dict:
    """Seal one owner approval for the whole campaign. The software never writes an approval; it only copies the given bytes."""
    root = _root(root_path, create=True)
    with _hold(root):
        plan, plan_raw = _input(plan_path)
        record, record_raw = _input(approval_path)
        C.validate_plan(plan)
        C.validate_approval(record)
        ports.require_origin(plan)
        scope, plan_file = record["scope"], root / "plan.json"
        PS.require(not plan_file.exists() or N.read_bytes(plan_file) == plan_raw, "PLAN_CHANGED")
        PS.require(not (root / "admissions" / f"{scope}.json").exists(), "SCOPE_ALREADY_ADMITTED")
        found = C.admit(plan, N.digest(plan_raw), record, N.digest(record_raw), _typed_digest(), _release(), str(root), ports.stamp())
        PS.require(record["record_id"] not in {r["record_id"] for s, (r, _) in _records(root).items() if s != scope}, "APPROVAL_REUSED")
        if plan_file.exists() and (begun := load(root)["entries"]):  # before any write, so a later approval cannot close the root
            _reviewer_apart({scope: (record, "")}, begun[0]["body"]["protocol"], begun[0]["body"].get("review"))
        for path, raw in ((plan_file, plan_raw), (root / "approvals" / f"{scope}.json", record_raw)):
            if path.exists():  # left by an admission that stopped halfway
                PS.require(N.read_bytes(path) == raw, "APPROVAL_CHANGED")
            else:
                _seal_raw(path, raw)
        _seal(root / "admissions" / f"{scope}.json", found)
    return {"status": "ADMITTED", "scope": scope, "evidence_origin": plan["evidence_origin"]}


def _records(root: Path) -> dict:
    out = {}
    folder = root / "approvals"
    for path in sorted(folder.iterdir()) if folder.exists() else []:
        record, raw = _input(path)
        C.validate_approval(record)
        PS.require(path.name == record["scope"] + ".json", "STATE_LAYOUT_INVALID")
        out[record["scope"]] = (record, N.digest(raw))
    return out


def load(root: Path) -> dict:
    """The whole admission chain from its original bytes."""
    plan, plan_raw = _input(root / "plan.json")
    C.validate_plan(plan)
    sha, records, admissions = N.digest(plan_raw), _records(root), {}
    for scope, (record, record_sha) in records.items():
        C.check_approval(plan, sha, record, str(root))
        path = root / "admissions" / f"{scope}.json"
        if path.exists():  # an approval without its admission was never typed and admits nothing
            C.validate_admission(N.read_record(path), plan, sha, record, record_sha)
            admissions[scope] = N.digest(N.read_bytes(path))
    PS.require(set(p.stem for p in (root / "admissions").iterdir()) == set(admissions) if (root / "admissions").exists() else True,
               "STATE_LAYOUT_INVALID")
    markers = [N.read_record(p) for p in _numbered(root / "markers", "{:05d}.json")]
    C.check_markers(plan, sha, admissions, markers)
    entries = [N.read_record(p) for p in _numbered(root / "journal", "{:05d}.json")]
    state = C.replay(entries)
    if entries:
        freeze, study = entries[0]["body"], records.get("STUDY")
        PS.require(study is not None and "STUDY" in admissions and freeze["study_record_sha256"] == study[1]
                   and study[0]["subject_sha256"] == PS.digest(freeze["protocol"]), "PROTOCOL_NOT_APPROVED")
        _plan_matches(plan, freeze["protocol"])
        PS.require(freeze.get("plan_sha256", sha) == sha, "PROTOCOL_NOT_OF_THIS_PLAN")
        _reviewer_apart(records, freeze["protocol"], freeze.get("review"))
    c = {"root": root, "plan": plan, "plan_sha256": sha, "records": records, "admissions": admissions, "markers": markers, "entries": entries,
         "state": state, "frozen_at": entries[0]["at"] if entries else None}
    for operation, folder in FOLDERS.items():
        names = {p.name for p in (root / folder).iterdir()} if (root / folder).exists() else set()
        PS.require(names <= {f"{m['ordinal']:04d}" for m in markers if m["operation"] == operation}, "STATE_LAYOUT_INVALID")
    kept, used = _evidence(root), [e["body"]["producer"]["evidence"] for e in entries if e["kind"] in P2_KINDS]
    PS.require((C.is_v2(plan) or not kept) and len(set(used)) == len(used) and set(used) <= set(range(1, len(kept) + 1)), "STATE_LAYOUT_INVALID")
    return c


def _evidence(root: Path) -> list[Path]:
    """Every forecast attempt ever kept, admitted or not."""
    return _numbered(root / "forecasts", "{:04d}")


def _reviewer_apart(records: dict, protocol: dict, review: dict | None = None) -> None:
    """The predeclared forecast reviewer, and who reviewed a development protocol, did not approve any scope. Names are as
    recorded, not authenticated."""
    names = [protocol["producer"]["reviewer"]] if C.is_v2(protocol) else []
    names += [str(review.get("accepted_by"))] if type(review) is dict else []
    PS.require(not {n.strip().casefold() for n in names} & {r["approver"].strip().casefold() for r, _ in records.values()}, "REVIEWER_NOT_INDEPENDENT")


def _folder(c: dict, operation: str, ordinal: int) -> Path:
    return c["root"] / FOLDERS[operation] / f"{ordinal:04d}"


def _pricing(c: dict) -> str:
    """The operation of this campaign's version that reads decision books."""
    return "DECISION" if C.is_v3(c["plan"]) else "CHUNK"


def _marked(c: dict, operation: str) -> list[dict]:
    return [m for m in c["markers"] if m["operation"] == operation]


def _counted(c: dict, marker: dict) -> bool:
    """Every operation after the journal began belongs to it."""
    return c["frozen_at"] is not None and PS.when(marker["at"]) >= PS.when(c["frozen_at"])


def _role(c: dict, marker: dict) -> str:
    """Every chunk after the freeze belongs to the holdout; there is no other way to label one. A development plan has no holdout."""
    return "HOLDOUT" if _counted(c, marker) and not C.is_development(c["plan"]) else "DEVELOPMENT"


def _manifest(c: dict, operation: str, ordinal: int) -> dict | None:
    path = _folder(c, operation, ordinal) / "manifest.json"
    return N.read_record(path) if path.exists() else None


# ------------------------------------------------------------------ ports: the only real transports


@dataclass(frozen=True)
class Ports:
    """Real transports by default. Any injected part makes the whole operation a controlled fixture."""
    read: object = None
    post: object = None
    connect: object = None
    clock_ns: object = time.time_ns
    monotonic: object = time.monotonic

    def require_origin(self, plan: dict) -> None:
        origin = PS.CAPTURED if self == Ports() else PS.FIXTURE
        PS.require(plan["evidence_origin"] == origin, "MIXED_EVIDENCE_ORIGIN")

    def now(self) -> int:
        return self.clock_ns() // 1000 * 1000

    def stamp(self) -> str:
        return N.utc(self.now())


def egress_rule(hosts: list[str]):
    """Process-wide audit hook: no name lookup outside the plan's hosts and no connection to another port."""
    def rule(event: str, args: tuple) -> None:
        if event == "socket.getaddrinfo" and args[0] not in hosts:
            raise PermissionError("EGRESS_REFUSED")
        if event == "socket.connect" and type(args[1]) is tuple and args[1][1] != 443:
            raise PermissionError("EGRESS_REFUSED")
    return rule


def _post(url: str, data: bytes, timeout: float, maximum: int) -> tuple[str, bytes | None]:
    """One bounded JSON-RPC POST: no proxy, no redirect, one total deadline."""
    PS.require(url == RPC_URL, "HOST_REFUSED")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), N.NoRedirect())
    request = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json", "User-Agent": "strategy-lab-research"})
    deadline = time.monotonic() + timeout
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = bytearray()
            while chunk := response.read1(min(65536, maximum + 1 - len(raw))):
                raw.extend(chunk)
                if len(raw) > maximum:
                    return "OVERSIZE", None
                if time.monotonic() >= deadline:
                    return N.READ_DEADLINE, None
            return "HTTP_2XX", bytes(raw)
    except urllib.error.HTTPError as error:
        error.close()
        return "HTTP_4XX" if error.code < 500 else "HTTP_5XX", None
    except (N.RedirectRefused, OSError, ValueError):
        return "TRANSPORT_UNAVAILABLE", None


def _connect(url: str, max_size: int):  # pragma: no cover - network
    import websockets
    return websockets.connect(url, max_size=max_size, proxy=None, open_timeout=C.REQUEST_SECONDS, close_timeout=5)


# ------------------------------------------------------------------ one numbered operation


@contextmanager
def operation(root_path: object, kind: str, ports: Ports, allow_network: bool, check):
    """Admission, then the consumed marker, then the body. ``check(c, now)`` may refuse before anything is consumed and
    returns the operation's own sealed facts."""
    PS.require(allow_network is True, "NETWORK_NOT_ENABLED")
    root = _root(root_path)
    with _hold(root):
        c = load(root)
        ports.require_origin(c["plan"])
        PS.require(_release() == c["plan"]["release"], "RELEASE_MISMATCH")
        now = ports.now()
        for scope in C.OPERATIONS[kind]:
            PS.require(scope in c["admissions"], "SCOPE_NOT_ADMITTED")
            C.require_open(c["plan"], c["records"][scope][0], PS.when(N.utc(now)))
        PS.require(not (root / "KILL").exists(), "KILL")
        facts = check(c, now)
        marker = C.reserve(c["plan"], c["plan_sha256"], c["admissions"], kind, c["markers"], N.utc(now))
        if ports == Ports():
            sys.addaudithook(egress_rule(c["plan"]["egress"]["hosts"]))
        _seal(root / "markers" / f"{marker['sequence']:05d}.json", marker)  # consumed before any effect, whatever happens next
        c["markers"].append(marker)
        folder = _folder(c, kind, marker["ordinal"])
        folder.parent.mkdir(mode=0o700, exist_ok=True)
        folder.mkdir(mode=0o700)
        started = {"schema_version": SCHEMA, "operation": kind, "ordinal": marker["ordinal"], "marker_sha256": PS.digest(marker),
                   "as_of_ns": now, "as_of_utc": N.utc(now), "started_monotonic_ns": int(ports.monotonic() * NS), "facts": facts}
        _seal(folder / "started.json", started)
        yield c, marker, folder, started


class Stopped(Exception):
    """A planned stop before a request; the reason is a stable code."""


class Limits:
    """The stop rule shared by a live tape and its replay."""

    def __init__(self, c: dict, marker: dict, started: dict):
        self.reserved, self.started = marker["reserved"], started
        self.used = {scope: Counter() for scope in marker["reserved"]}
        self.ends_at = min(_end(c, scope) for scope in marker["reserved"])
        self.seconds = min(each["seconds"] for each in marker["reserved"].values())

    def reason(self, scope: str, now: int, mono: int) -> str | None:
        each, used = self.reserved[scope], self.used[scope]
        return ("EXPIRY" if now >= self.ends_at else "DEADLINE" if mono - self.started["started_monotonic_ns"] >= self.seconds * NS else
                "REQUEST_BUDGET" if used["requests"] >= each["requests"] else
                "BYTE_BUDGET" if used["bytes"] + C.RESPONSE_BYTES > each["bytes"] else None)

    def account(self, scope: str, size: int) -> None:
        self.used[scope].update(requests=1, bytes=size)


def _end(c: dict, scope: str) -> int:
    record = c["records"][scope][0]
    return N.timestamp(C._stamp(C.require_open(c["plan"], record, PS.when(c["markers"][-1]["at"]))))


def _body_state(kind: str, raw: bytes) -> str:
    try:
        if kind == "RPC":
            PS.require(type(PS._loads(raw)) is dict, "RPC_RESPONSE_INVALID")
        else:
            value = N.venue.decode_public_json(raw)
            N.canonical(value)
            N.require(type(value) is dict if kind == "BOOK" else type(value) is list and len(value) <= 100 and all(type(x) is dict for x in value))
        return "AVAILABLE"
    except Exception:  # noqa: BLE001 - any unreadable body is one closed state
        return "INVALID"


REQUEST = ("schema_version", "request_index", "endpoint_kind", "url", "rpc", "started_utc", "started_monotonic_ns")


class Tape:
    """The live side: one durable request record before, one receipt after each request."""

    def __init__(self, c: dict, marker: dict, folder: Path, started: dict, ports: Ports):
        self.limits, self.folder, self.ports, self.kill = Limits(c, marker, started), folder, ports, c["root"] / "KILL"
        self.receipts, self.bodies, self.stop = [], {}, None
        self.pinned = None if "cohort" in started["facts"] else started["as_of_ns"]  # a cohort is read in slices that start later

    def body(self, name: str) -> bytes:
        return self.bodies[name]

    def ask(self, kind: str, url: str, rpc: dict | None = None) -> dict:
        scope, now, mono = KIND_SCOPE[kind], self.ports.now(), int(self.ports.monotonic() * NS)
        reason = "KILL" if self.kill.exists() else self.limits.reason(scope, now, mono)
        if reason is not None:
            self.stop = {"reason": reason, "scope": scope, "at_ns": now, "monotonic_ns": mono}
            raise Stopped(reason)
        index = len(self.receipts) + 1
        request = {"schema_version": SCHEMA, "request_index": index, "endpoint_kind": kind, "url": url, "rpc": rpc, "started_utc": N.utc(now),
                   "started_monotonic_ns": mono}
        _seal(self.folder / f"request-{index:03d}.json", request)
        left = min(self.limits.seconds * NS - (mono - self.limits.started["started_monotonic_ns"]), self.limits.ends_at - now) / NS
        status, raw = "TRANSPORT_UNAVAILABLE", None
        try:
            if kind == "RPC":
                status, raw = (self.ports.post or _post)(url, rpc_bytes(rpc, index), min(C.REQUEST_SECONDS, left), C.RESPONSE_BYTES)
            else:
                N.checked_url(url, self.pinned)
                status, raw = (self.ports.read or N.priority_read)(url, min(C.REQUEST_SECONDS, left), C.RESPONSE_BYTES)
            PS.require(status in STATUS_CLASSES, "TRANSPORT_INVALID")
        except Exception:  # noqa: BLE001 - an uncertain request is recorded as unavailable and never repeated
            status, raw = "TRANSPORT_UNAVAILABLE", None
        arrived, arrived_mono = self.ports.now(), int(self.ports.monotonic() * NS)
        if status == "HTTP_2XX" and _late(mono, arrived_mono, self.limits):
            status, raw = N.READ_DEADLINE, None  # frozen before parsing: a late body is never stored or used
        if status == "OVERSIZE" or type(raw) is bytes and len(raw) > C.RESPONSE_BYTES:
            status, state, raw = "OVERSIZE", "OVERSIZE", None
        elif status == "HTTP_2XX" and type(raw) is bytes:
            state = _body_state(kind, raw)
        else:
            status, state, raw = status if status != "HTTP_2XX" else "TRANSPORT_UNAVAILABLE", "UNAVAILABLE", None
        name = None if raw is None else f"raw-{index:03d}.bin"
        if raw is not None:
            _seal_raw(self.folder / name, raw)
            self.bodies[name] = raw
        receipt = {**request, "received_utc": N.utc(arrived), "received_monotonic_ns": arrived_mono, "status_class": status, "body_state": state,
                   "raw_file": name, "raw_sha256": None if raw is None else N.digest(raw), "byte_count": len(raw or b"")}
        _seal(self.folder / f"receipt-{index:03d}.json", receipt)
        self.receipts.append(receipt)
        self.limits.account(scope, receipt["byte_count"])
        return receipt

    def seal(self, name: str, value: dict) -> None:
        _seal(self.folder / name, value)


def _late(begun: int, received: int, limits: Limits) -> bool:
    return received - begun >= C.REQUEST_SECONDS * NS or received - limits.started["started_monotonic_ns"] >= limits.seconds * NS


def rpc_bytes(rpc: dict, index: int) -> bytes:
    PS.require(rpc["method"] in C.RPC_METHODS, "RPC_METHOD_REFUSED")
    return json.dumps({"jsonrpc": "2.0", "id": index, "method": rpc["method"], "params": rpc["params"]}, separators=(",", ":")).encode()


class Replay:
    """The offline side: the same questions must receive the archived answers, in order, inside the same limits."""

    def __init__(self, c: dict, marker: dict, folder: Path, started: dict, stop: dict | None):
        self.limits, self.folder, self.recorded, self.stop = Limits(c, marker, started), folder, stop, None
        self.receipts, self.bodies, self.names = [], {}, {"started.json", "manifest.json"}
        self.last = (started["as_of_ns"], started["started_monotonic_ns"])

    def body(self, name: str) -> bytes:
        return self.bodies[name]

    def ask(self, kind: str, url: str, rpc: dict | None = None) -> dict:
        code, index, scope = "EVIDENCE_INVALID", len(self.receipts) + 1, KIND_SCOPE[kind]
        path = self.folder / f"receipt-{index:03d}.json"
        if not path.exists():
            stop = self.recorded
            PS.require(type(stop) is dict and set(stop) == {"reason", "scope", "at_ns", "monotonic_ns"} and stop["scope"] == scope
                       and self.last <= (stop["at_ns"], stop["monotonic_ns"]), code)
            PS.require(stop["reason"] in ("KILL", self.limits.reason(scope, stop["at_ns"], stop["monotonic_ns"])), code)
            self.stop = stop
            raise Stopped(stop["reason"])
        receipt = N.read_record(path)
        request = {"schema_version": SCHEMA, "request_index": index, "endpoint_kind": kind, "url": url, "rpc": rpc}
        PS.require(set(receipt) == {*REQUEST, "received_utc", "received_monotonic_ns", "status_class", "body_state", "raw_file", "raw_sha256", "byte_count"}
                   and all(receipt[k] == v for k, v in request.items())
                   and N.read_record(self.folder / f"request-{index:03d}.json") == {k: receipt[k] for k in REQUEST}, code)
        begun, mono, done, done_mono = (N.timestamp(receipt["started_utc"]), receipt["started_monotonic_ns"], N.timestamp(receipt["received_utc"]),
                                        receipt["received_monotonic_ns"])
        PS.require(type(mono) is int and type(done_mono) is int and self.last[0] <= begun <= done and self.last[1] <= mono <= done_mono, code)
        PS.require(self.limits.reason(scope, begun, mono) is None and receipt["status_class"] in STATUS_CLASSES, code)
        self.names |= {path.name, f"request-{index:03d}.json"}
        if receipt["raw_file"] is None:
            PS.require((receipt["body_state"], receipt["raw_sha256"], receipt["byte_count"]) == (
                "OVERSIZE" if receipt["status_class"] == "OVERSIZE" else "UNAVAILABLE", None, 0) and receipt["status_class"] != "HTTP_2XX", code)
        else:
            PS.require(receipt["raw_file"] == f"raw-{index:03d}.bin" and receipt["status_class"] == "HTTP_2XX" and not _late(mono, done_mono, self.limits), code)
            raw = N.read_bytes(self.folder / receipt["raw_file"], C.RESPONSE_BYTES)
            PS.require((receipt["raw_sha256"], receipt["byte_count"], receipt["body_state"]) == (N.digest(raw), len(raw), _body_state(kind, raw)), code)
            self.bodies[receipt["raw_file"]] = raw
            self.names.add(receipt["raw_file"])
        self.last = (done, done_mono)
        self.receipts.append(receipt)
        self.limits.account(scope, receipt["byte_count"])
        return receipt

    def seal(self, name: str, value: dict) -> None:
        PS.require(N.read_record(self.folder / name) == value, "EVIDENCE_INVALID")
        self.names.add(name)

    def close(self) -> None:
        PS.require(self.stop == self.recorded and {p.name for p in self.folder.iterdir()} == self.names, "EVIDENCE_INVALID")


def _common(marker: dict, started: dict, tape, finished_ns: int) -> dict:
    """The manifest fields every request-based operation shares."""
    used = {s: dict(requests=u["requests"], bytes=u["bytes"]) for s, u in tape.limits.used.items()}
    return {"schema_version": SCHEMA, "operation": marker["operation"], "ordinal": marker["ordinal"], "marker_sha256": PS.digest(marker),
            "evidence_origin": marker["evidence_origin"], "started_sha256": PS.digest(started), "finished_ns": finished_ns,
            "sources": [[r["request_index"], r["raw_sha256"], PS.digest(r)] for r in tape.receipts], "used": used, "external_stop": tape.stop}


# ------------------------------------------------------------------ chunk: discovery, then paired decision books

UNSELECTED = ("INELIGIBLE", "ID_LAYOUT_UNSUPPORTED", "EVENT_IDENTITY_AMBIGUOUS", "RULE_TEXT_MISSING", "LEAD_TOO_SHORT", "EVENT_GROUP_USED",
              "EVENT_GROUP_REPEATED", "NOT_REACHED")


def _span(cohort: str, begin: int) -> tuple[int, int]:
    """(after, up to) in nanoseconds for one fixed cohort counted from ``begin``."""
    return tuple(begin + seconds * NS for seconds in C.COHORTS[cohort])


def _screen(item: tuple, as_of: int, lead: int, second: bool = False, span: tuple | None = None) -> str | None:
    market, row, positions, end, *_ = item
    if row["reason_codes"]:
        return "INELIGIBLE"
    if span is not None and (end is None or not span[0] < end <= span[1]):
        return "TIME_UNKNOWN" if end is None else "OUTSIDE_COHORT"
    try:
        if C.binary_positions(market["conditionId"]) != list(positions):
            return "ID_LAYOUT_UNSUPPORTED"
    except PS.StudyStop:
        return "ID_LAYOUT_UNSUPPORTED"
    if P._event(market) is None:
        return "EVENT_IDENTITY_AMBIGUOUS"
    if P._terms(market) is None or type(market.get("question")) is not str:
        return "RULE_TEXT_MISSING"
    if second and (reason := C.p2_ineligible(N.binary_labels(market["outcomes"]), market["question"], market["description"])):
        return reason
    return "LEAD_TOO_SHORT" if end - as_of < lead * NS else None


def _entries(pages: list[dict], body, started: dict) -> tuple[list[tuple], int]:
    """Native catalog rows of one operation, and how many raw rows they came from. The native catalog ends at the first short page, which
    is the end of one filter but not of a cohort, so the rows of all slices are paged again before it checks them together."""
    facts, as_of = started["facts"], started["as_of_ns"]
    if "cohort" not in facts:
        entries, _, coverage = N.catalog(pages, body, as_of, priority=True)
        return entries, coverage["raw_rows"]
    rows = [(page["request_index"], n, m) for page in pages for n, m in enumerate(N.source_body(page, body) or [])]
    parts = {str(k): N.canonical([m for _, _, m in rows[k:k + 100]]) for k in range(0, len(rows), 100)}
    joined = [{"endpoint_kind": "DISCOVERY", "body_state": "AVAILABLE", "raw_file": k, "request_index": int(k)} for k in parts]
    entries, _, coverage = N.catalog(joined, parts.__getitem__, as_of, priority=True, all_horizons=True)
    PS.require(coverage["raw_rows"] == len(rows), "CATALOG_INCOMPLETE")
    found = []
    for _, row, *rest in entries:  # repaging writes decimals as text, so each row goes on with the market exactly as it was received
        row["source_request_index"], row["source_row_index"], market = rows[row["source_request_index"] + row["source_row_index"]]
        found.append((market, row, *rest))
    return found, len(rows)


def select(pages: list[dict], body, started: dict) -> tuple[list[tuple], dict]:
    """The frozen order: cutoff, then market id; the first market of an unused event group; no price is read here."""
    facts, limits = started["facts"], started["facts"]["limits"]
    cohort = facts.get("cohort")
    entries, raw_rows = _entries(pages, body, started)
    counts, ready, second, span = Counter(), [], "fee_policy_sha256" in facts, cohort and _span(cohort, started["as_of_ns"])
    for item in entries:
        state = _screen(item, started["as_of_ns"], limits["min_lead_seconds"], second, span)
        if state is None:
            ready.append(item)
        else:
            counts[state] += 1
    chosen, waiting, seen = [], [], set()
    for item in sorted(ready, key=lambda x: (x[3], int(x[1]["market_id"]))):
        group = P._event(item[0])
        if group in facts["excluded_groups"] or item[1]["market_id"] in facts["excluded_markets"]:
            counts["EVENT_GROUP_USED"] += 1
        elif group in seen:
            counts["EVENT_GROUP_REPEATED"] += 1
        elif len(chosen) < limits["max_markets"]:
            chosen.append(item)
        else:
            waiting.append(item)
            counts["NOT_REACHED"] += 1
        seen.add(group)

    def listed(items: list) -> list:
        return [{"market_id": i[1]["market_id"], "event_group": P._event(i[0]), "cutoff": i[1]["end_time_utc"]} for i in items]
    states = UNSELECTED + (C.P2_INELIGIBLE, C.P2_RULE_REASON) * second + ("TIME_UNKNOWN", "OUTSIDE_COHORT") * (cohort is not None)
    slices = _coverage(started, pages, body)
    return chosen, {"selected": listed(chosen), "not_reached": listed(waiting), "unselected": {s: counts[s] for s in states},
                    "pages": len(pages), "raw_rows": raw_rows,
                    "pagination_complete": len(slices) == len(_begins(started)) and all(s["complete"] for s in slices),
                    "external_universe_completeness": "UNPROVEN", **({"cohort": cohort, "slices": slices} if cohort else {})}


def _row(archive: dict, item: tuple) -> dict:
    """The decision snapshot as the campaign row: source labels, source order, every ask level with its fee state."""
    market, acquired = item[0], N.timestamp(archive["receipts"][item[1]["source_request_index"] - 1]["received_utc"])
    books, tick = [], None
    for position in item[2]:
        facts = N.v2_book_facts(item, position, archive["books"][position], archive["body"])
        tick, asks = facts["book_tick_size"], []
        for price, size in facts["asks"]:
            found = N.v2_fee_exact(market, D(price), acquired, archive["evaluated"], archive["policy"])
            upper = None if found is None else C.plain(found[1].quantize(N.FEE_QUANTUM, rounding=ROUND_CEILING))
            asks.append({"price": C.plain(D(price)), "size": C.plain(D(size)), "fee_upper": upper,
                         "fee": upper if found is not None and found[1] % N.FEE_QUANTUM == 0 else None})
        books.append({"best_bid": C.plain(D(facts["bids"][0][0])), "asks": asks, "min_shares": C.plain(D(facts["book_min_order_size_raw"]))})
    row = {"event_group": P._event(market), "market": {"market_id": item[1]["market_id"], "condition_id": market["conditionId"], "token_ids": list(item[2])},
           "labels": list(N.binary_labels(market["outcomes"])), "cutoff": item[1]["end_time_utc"], "decided_at": N.utc(archive["evaluated"]),
           "question_sha256": N.digest(market["question"].encode("utf-8")), **P._terms(market), "seconds_delay": P._delay(market),
           "tick": C.plain(D(tick)), "min_notional": C.plain(N.decimal(market["orderMinSize"])), "books": books}
    return C.validate_row({**row, "reference_p0": C.plain(C.reference(row))})


def _begins(started: dict) -> list[int]:
    """The start of every two-hour end-date filter of one operation, in time order. Older versions have exactly one."""
    facts, as_of = started["facts"], started["as_of_ns"]
    if "cohort" not in facts:
        return [as_of]
    if "event" in facts:  # one reserved market: the filter around its own cutoff
        return [N.timestamp(facts["event"]["cutoff"]) - C.SLICE_SECONDS // 2 * NS]
    first = [facts.get("anchor_ns", as_of) + seconds * NS for seconds in range(*C.COHORTS[facts["cohort"]], C.SLICE_SECONDS)]
    return first[facts.get("first_slice", 0):]


def _coverage(started: dict, pages: list, body) -> list[dict]:
    """Per filter that was asked: its number, pages, rows, and whether its last page was short."""
    out, first = [], started["facts"].get("first_slice", 0)
    for number, begin in enumerate(_begins(started), first):
        mine = [p for p in pages if p["url"].rsplit("offset=", 1)[0] == N.discovery_url(0, begin).rsplit("offset=", 1)[0]]
        rows = [N.source_body(p, body) for p in mine]
        if mine:
            out.append({"slice": number, "pages": len(mine), "rows": sum(len(r or []) for r in rows), "complete": rows[-1] is not None and len(rows[-1]) < 100})
    return out


def _discover(started: dict, tape, pages: list) -> str | None:
    """The whole bounded discovery prefix into ``pages``, or the reason it cannot be used."""
    fingerprints: set = set()
    for begin in _begins(started):
        for offset in range(0, C.MAX_PAGES * 100, 100):
            if len(pages) == started["facts"]["limits"]["max_pages"]:
                return None
            pages.append(tape.ask("DISCOVERY", N.discovery_url(offset, begin)))
            stop = N.v2_receipt_stop(pages[-1], tape.body, started)
            if stop is not None:
                return stop
            rows = N.source_body(pages[-1], tape.body)
            mark = N.digest(N.canonical(rows))
            if len(rows) == 100 and mark in fingerprints:
                return "SORT_OR_PAGINATION_UNVERIFIED"
            fingerprints.add(mark)
            if len(rows) < 100:
                break
    return None


def _priced(started: dict, tape, pages: list, item: tuple, plan: dict) -> tuple[dict, str | None]:
    """Both books of one market and what they show. Nothing is asked twice."""
    policy = N.v2_fee_policy(plan["fee_policy"]) if C.is_v2(plan) else N.V2_BUILT_IN
    mine: list = []
    while True:
        upcoming, stop, bound, _ = N.v2_pipeline_books([item], mine, tape.body, started)
        if upcoming is None or stop is not None:
            return _market(started, tape, pages, item, bound, stop, policy), stop
        mine.append(tape.ask("BOOK", N.venue.clob_book_url(upcoming[1])))


def chunk_session(started: dict, tape, plan: dict) -> dict:
    """The whole chunk as one function of the answers. Live run and replay execute exactly this."""
    pages, stop, chosen, selection, results = [], None, [], None, []
    try:
        stop = _discover(started, tape, pages)
        if stop is None:
            chosen, selection = select(pages, tape.body, started)
            tape.seal("selection.json", selection)  # frozen before the first price is requested
            for item in chosen:
                found, stop = _priced(started, tape, pages, item, plan)
                results.append(found)
                if stop is not None:
                    break
    except Stopped as stopped:
        stop = str(stopped)
    for item in chosen[len(results):]:
        results.append({"event_group": P._event(item[0]), "market_id": item[1]["market_id"], "state": "NOT_OBSERVED", "row": None})
    return {"stop_reason": stop, "selection": selection, "markets": results,
            "counts": dict(sorted(Counter(r["state"] for r in results).items())), "usable": sum(r["row"] is not None for r in results)}


def _market(started: dict, tape, pages: list, item: tuple, bound: dict, stop: str | None, policy) -> dict:
    out = {"event_group": P._event(item[0]), "market_id": item[1]["market_id"], "state": "BOOK_UNUSABLE", "row": None}
    if stop is not None:
        return out
    # One decision instant per market: the moment its second book arrived.
    archive = {"receipts": pages, "books": bound, "body": tape.body, "started": started, "policy": policy,
               "evaluated": max(N.timestamp(r["received_utc"]) for r in bound.values())}
    with localcontext() as context:
        context.prec = 80
        state = P._market_state(archive, item, P._legs(archive, item), set())
        if state != "CANDIDATE":
            return dict(out, state=state)
        try:
            row = _row(archive, item)
            if "fee_policy_sha256" not in started["facts"]:
                return dict(out, state="USABLE", row=row)
            return dict(out, state="USABLE", row=row, decision=_pair(archive, item, row))
        except PS.StudyStop as refusal:
            return dict(out, state=str(refusal))


def _pair(archive: dict, item: tuple, row: dict) -> dict:
    """Both book receipts and the market page behind one decision."""
    page, books = archive["receipts"][item[1]["source_request_index"] - 1], []
    for position in item[2]:
        receipt = archive["books"][position]
        stamp = N.v2_book_facts(item, position, receipt, archive["body"])["book_timestamp_ns"] // 10**6
        books.append({"position_id": position, "raw_sha256": receipt["raw_sha256"], "receipt_sha256": PS.digest(receipt),
                      "received_at": receipt["received_utc"], "venue_time_ms": stamp})
    return C.decision_evidence(row, books, {"raw_sha256": page["raw_sha256"], "receipt_sha256": PS.digest(page), "received_at": page["received_utc"]})


def _chunk_facts(c: dict, role: str, groups: list, markets: list) -> dict:
    facts = {"role": role, "limits": c["plan"]["limits"], "excluded_groups": groups, "excluded_markets": markets}
    return {**facts, "fee_policy_sha256": C.fee_policy_sha256(c["plan"])} if C.is_v2(c["plan"]) else facts


def _chunk_check(c: dict, now: int) -> dict:
    """What a chunk must not select again, and whether the campaign may still take one."""
    state, role = c["state"], "DEVELOPMENT"
    groups, markets = _claimed(c, c["markers"], c["frozen_at"] is not None)
    if c["frozen_at"] is not None:
        role, native = "HOLDOUT", state["protocol"]["native"]
        PS.require(state["phase"] == "OPEN", "HOLDOUT_CLOSED")
        PS.require(PS.when(native["window"]["starts_at"]) <= PS.when(N.utc(now)) < PS.when(native["window"]["ends_at"]), "WINDOW_CLOSED")
        PS.require(state["failures"] < native["max_capture_failures"], "STOPPED_CAPTURE_FAILURES")
        PS.require(len(state["events"]) < native["enrolment_target"], "TARGET_REACHED")
        PS.require(_holdout(c) == state["chunks"], "CHUNK_NOT_DISPOSED")
        PS.require(c["plan"]["evidence_origin"] == PS.FIXTURE or C.PRECOMMIT in state["witnesses"], "PRECOMMIT_EVIDENCE_MISSING")
    return _chunk_facts(c, role, groups, markets)


def _claimed(c: dict, before: list[dict], holdout: bool) -> tuple[list, list]:
    """Event groups and markets selected by any earlier chunk, finished or not; for the holdout also every declared
    development event."""
    groups, markets = set(), set()
    for marker in before:
        path = _folder(c, marker["operation"], marker["ordinal"]) / "selection.json"
        if marker["operation"] in SELECTS and path.exists():
            for item in N.read_record(path)["selected"]:
                groups.add(item["event_group"])
                markets.add(item["market_id"])
    if holdout:
        for event in c["state"]["protocol"]["native"]["development"]:
            groups.add(event["event_group"])
            markets.add(event["market_id"])
    return sorted(groups), sorted(markets)


def _holdout(c: dict, kind: str = "CHUNK") -> list[int]:
    """The operations the journal must account for. In a development root these are its own, and none of them is a holdout."""
    return [m["ordinal"] for m in _marked(c, kind) if _counted(c, m)]


def chunk(root_path: object, ports: Ports, allow_network: bool) -> dict:
    with operation(root_path, "CHUNK", ports, allow_network, _chunk_check) as (c, marker, folder, started):
        tape = Tape(c, marker, folder, started, ports)
        core = chunk_session(started, tape, c["plan"])
        manifest = {**_common(marker, started, tape, ports.now()), "role": started["facts"]["role"], "core": core}
        _seal(folder / "manifest.json", manifest)
    return {"status": "CHUNK_RECORDED", "ordinal": marker["ordinal"], "role": manifest["role"], "stop_reason": core["stop_reason"],
            "counts": core["counts"], "unselected": None if core["selection"] is None else core["selection"]["unselected"],
            "pagination_complete": core["selection"] is not None and core["selection"]["pagination_complete"], "used": manifest["used"]}


# ------------------------------------------------------------------ third version: a reservation without prices, then one price per market

TERMS = ("conditionId", "positionIds", "clobTokenIds", "outcomes", "question", "description", "resolutionSource", "endDate", "orderMinSize",
         "orderPriceMinTickSize", "feeSchedule", "feesEnabled", "category", "negRisk", "secondsDelay")


def _reserved(pages: list, item: tuple) -> dict:
    """The sealed identity of one market. ``terms_sha256`` covers every published field the later price depends on."""
    market, page = item[0], pages[item[1]["source_request_index"] - 1]
    return C.validate_reserved({
        "event_group": P._event(market), "market": {"market_id": item[1]["market_id"], "condition_id": market["conditionId"], "token_ids": list(item[2])},
        "labels": list(N.binary_labels(market["outcomes"])), "cutoff": item[1]["end_time_utc"],
        "question_sha256": N.digest(market["question"].encode("utf-8")), **P._terms(market),
        "terms_sha256": N.digest(N.canonical({k: market.get(k) for k in TERMS})),
        "page": {"raw_sha256": page["raw_sha256"], "receipt_sha256": PS.digest(page), "received_at": page["received_utc"]}})


def reservation_session(started: dict, tape, _plan: dict) -> dict:
    """Discovery and the frozen selection only: this session cannot ask for a book."""
    pages, rows, selection, stop = [], [], None, None
    try:
        stop = _discover(started, tape, pages)
        if stop is None:
            chosen, selection = select(pages, tape.body, started)
            tape.seal("selection.json", selection)
            rows = [_reserved(pages, item) for item in chosen]
    except Stopped as stopped:
        stop = str(stopped)
    return {"stop_reason": stop, "selection": selection, "reserved_at": pages[-1]["received_utc"] if selection else None, "events": rows,
            "counts": {"RESERVED": len(rows)}}


def decision_session(started: dict, tape, plan: dict) -> dict:
    """The one attempt: the reserved market must still be published with the same terms, and only then are its two books read."""
    event, pages, stop, complete = started["facts"]["event"], [], None, None
    result = {"event_group": event["event_group"], "market_id": event["market"]["market_id"], "state": "NOT_OBSERVED", "row": None}
    try:
        stop = _discover(started, tape, pages)
        if stop is None:
            complete = len(N.source_body(pages[-1], tape.body)) < 100
            found = [i for i in _entries(pages, tape.body, started)[0] if i[1]["market_id"] == result["market_id"]]
            state = _unchanged(pages, found, event, started["as_of_ns"])
            if state is not None:
                result["state"] = state
            else:
                result, stop = _priced(started, tape, pages, found[0], plan)
    except Stopped as stopped:
        stop = str(stopped)
    return {"stop_reason": stop, "pagination_complete": complete, "markets": [result], "counts": {result["state"]: 1}, "usable": int(result["row"] is not None)}


def _unchanged(pages: list, found: list, event: dict, as_of: int) -> str | None:
    """Why the reserved market may no longer be priced. A change is never adopted: the reserved terms are the only ones."""
    if len(found) != 1:
        return "MARKET_NOT_LISTED"
    reason = _screen(found[0], as_of, 0, True)
    if reason is not None:
        return reason
    now = _reserved(pages, found[0])
    return None if all(now[k] == event[k] for k in event if k != "page") else "TERMS_CHANGED"


def _open_study(c: dict, moment) -> None:
    state, native, rehearsal = c["state"], c["state"]["protocol"]["native"], C.is_development(c["plan"])
    PS.require(state["phase"] == ("REHEARSAL" if rehearsal else "OPEN"), "REHEARSAL_FINISHED" if rehearsal else "HOLDOUT_CLOSED")
    PS.require(PS.when(native["window"]["starts_at"]) <= moment < PS.when(native["window"]["ends_at"]), "WINDOW_CLOSED")
    PS.require(state["failures"] < native["max_capture_failures"], "STOPPED_CAPTURE_FAILURES")
    if rehearsal:
        PS.require(native["evidence_origin"] != PS.CAPTURED or C.DEVELOPMENT_REVIEW in state["witnesses"], "DEVELOPMENT_REVIEW_MISSING")
    elif native["evidence_origin"] == PS.CAPTURED:  # nothing prospective is real before both outside records exist
        PS.require(C.PRECOMMIT in state["witnesses"], "PRECOMMIT_EVIDENCE_MISSING")
        PS.require(C.SEQUENCING_REVIEW in state["witnesses"], "SEQUENCING_NOT_ACCEPTED")


def _reservation_check(c: dict, now: int) -> dict:
    """What a reservation may take. Live run and replay both ask exactly this, at the same journal length."""
    state, plan, moment, frozen = c["state"], c["plan"], PS.when(N.utc(now)), c["frozen_at"] is not None
    rehearsal = C.is_development(plan)
    PS.require(frozen or not rehearsal, "REHEARSAL_NOT_STARTED")
    PS.require({"DISCOVERY", "CAPTURE"} <= set(c["admissions"]), "SCOPE_NOT_ADMITTED")  # no market is taken that could never be priced
    expires = min(C.require_open(plan, c["records"][s][0], moment) for s in ("DISCOVERY", "CAPTURE"))
    (groups, markets), limits = _claimed(c, c["markers"], frozen), plan["limits"]
    if frozen:
        _open_study(c, moment)
        PS.require(_holdout(c, "RESERVATION") == state["chunks"] and C.open_market(state) is None, "RESERVATION_NOT_DISPOSED")
        room = C.next_set(state) if rehearsal else state["protocol"]["native"]["enrolment_target"] - len(state["events"])
        PS.require(room > 0, "REHEARSAL_SETS_USED" if rehearsal else "TARGET_REACHED")
        limits = {**limits, "max_markets": min(room, limits["max_markets"])}
        groups = sorted({*groups, *state["protocol"]["used_elsewhere"]})
    return {"role": "HOLDOUT" if frozen and not rehearsal else "DEVELOPMENT", "limits": limits, "excluded_groups": groups, "excluded_markets": markets,
            "fee_policy_sha256": C.fee_policy_sha256(plan), "journal": len(c["entries"]), "expires_at": C._stamp(expires), **_cohort(c)}


def _cohort(c: dict) -> dict:
    return {"cohort": c["state"]["protocol"]["cohort"]} if C.is_development(c["plan"]) else {}


def _decision_check(c: dict, now: int) -> dict:
    """The one market whose price may be read now: the next in the frozen order, and only after every forecast is settled."""
    state, plan, moment, commitment = c["state"], c["plan"], PS.when(N.utc(now)), None
    PS.require(c["frozen_at"] is not None or not C.is_development(plan), "REHEARSAL_NOT_STARTED")
    if c["frozen_at"] is not None:
        _open_study(c, moment)
        PS.require(_holdout(c, "RESERVATION") == state["chunks"], "RESERVATION_NOT_DISPOSED")
        PS.require(_holdout(c, "DECISION") == state["decisions"], "DECISION_NOT_DISPOSED")
        event = C.ready_to_price(state)
        gone = C.unreachable(state, event, moment)
        PS.require(gone is None, str(gone))
        PS.require(PS.when(state["last_at"]) <= moment, "CLOCK_REVERSED")
        commitment, source = event["disposed_sha256"], event["chunk_sha256"]
    else:  # development: the same two steps, without a forecast and never holdout evidence
        tried = {N.read_record(path)["facts"]["event"]["market"]["market_id"] for m in _marked(c, "DECISION")
                 if (path := _folder(c, "DECISION", m["ordinal"]) / "started.json").exists()}
        waiting = [(e, PS.digest(found)) for m in _marked(c, "RESERVATION") if (found := _manifest(c, "RESERVATION", m["ordinal"])) is not None
                   for e in found["core"]["events"] if e["market"]["market_id"] not in tried and PS.when(e["cutoff"]) > moment]
        PS.require(bool(waiting), "NOTHING_TO_DECIDE")
        event, source = waiting[0]
    holdout = c["frozen_at"] is not None and not C.is_development(plan)
    return {"role": "HOLDOUT" if holdout else "DEVELOPMENT", "limits": plan["limits"], "fee_policy_sha256": C.fee_policy_sha256(plan), **_cohort(c),
            "journal": len(c["entries"]), "event": {k: event[k] for k in C.RESERVED.split()}, "reservation_sha256": source,
            "commitment_sha256": commitment}


SESSIONS = {"RESERVATION": (_reservation_check, reservation_session), "DECISION": (_decision_check, decision_session)}


def _session(kind: str, cohort: object) -> tuple:
    return (_census_check(cohort), census_session) if kind == "CENSUS" else SESSIONS[kind]


def _attempt(root_path: object, kind: str, ports: Ports, allow_network: bool, cohort: object = None) -> dict:
    check, session = _session(kind, cohort)
    with operation(root_path, kind, ports, allow_network, check) as (c, marker, folder, started):
        tape = Tape(c, marker, folder, started, ports)
        core = session(started, tape, c["plan"])
        manifest = {**_common(marker, started, tape, ports.now()), "role": started["facts"]["role"], "core": core}
        _seal(folder / "manifest.json", manifest)
    return {"status": f"{kind}_RECORDED", "ordinal": marker["ordinal"], "role": manifest["role"], "stop_reason": core["stop_reason"],
            "counts": core["counts"], "used": manifest["used"]}


def reserve(root_path: object, ports: Ports, allow_network: bool) -> dict:
    return _attempt(root_path, "RESERVATION", ports, allow_network)


def decide(root_path: object, ports: Ports, allow_network: bool) -> dict:
    return _attempt(root_path, "DECISION", ports, allow_network)


# ------------------------------------------------------------------ development census: what three fixed cohorts contain


def _census_check(cohort: object):
    """The next unread part of one cohort. All cohorts count from the first census of this root, so none can be moved later."""
    def check(c: dict, now: int) -> dict:
        PS.require(C.is_development(c["plan"]), "DEVELOPMENT_PLAN_ONLY")
        PS.require(type(cohort) is str and cohort in c["plan"]["cohorts"], "COHORT_INVALID")
        earlier = [(N.read_record(path)["facts"], _manifest(c, "CENSUS", m["ordinal"])) for m in _marked(c, "CENSUS")
                   if (path := _folder(c, "CENSUS", m["ordinal"]) / "started.json").exists()]
        anchor, first = earlier[0][0]["anchor_ns"] if earlier else now, 0
        PS.require(0 <= now - anchor <= C.CENSUS_SECONDS * NS, "CENSUS_OVER")
        for facts, manifest in earlier:
            if facts["cohort"] == cohort:  # an attempt that never finished is not repeated; its first slice stays unread
                first = facts["first_slice"] + 1 if manifest is None else manifest["core"]["next_slice"]
        total = len(range(*C.COHORTS[cohort], C.SLICE_SECONDS))
        PS.require(first is not None and first < total, "CENSUS_COMPLETE")
        return {"role": "DEVELOPMENT", "limits": c["plan"]["limits"], "cohort": cohort, "anchor_ns": anchor, "first_slice": first,
                "fee_policy_sha256": C.fee_policy_sha256(c["plan"]), "journal": len(c["entries"])}
    return check


def census_session(started: dict, tape, _plan: dict) -> dict:
    """Pages only, slice after slice. It selects nothing and asks for no book."""
    pages, stop, hard = [], None, False
    try:
        stop = _discover(started, tape, pages)
        hard = stop is not None
    except Stopped as stopped:
        stop = str(stopped)
    slices, upcoming = _coverage(started, pages, tape.body), started["facts"]["first_slice"]
    if slices:
        last = slices[-1]
        # A slice cut off by this operation's own limit is read again from its start. One that failed, or that fills a whole operation, is not.
        upcoming = last["slice"] + (last["complete"] or hard or len(slices) == 1)
    total = started["facts"]["first_slice"] + len(_begins(started))
    return {"stop_reason": stop, "slices": slices, "next_slice": upcoming if upcoming < total else None,
            "counts": {"PAGES": len(pages), "ROWS": sum(s["rows"] for s in slices), "SLICES_COMPLETE": sum(s["complete"] for s in slices)}}


def _fee_reach(market: dict, at: int, policy) -> str:
    """Whether the reviewed policy gives an exact fee for one share at whole-cent prices. No book is needed and no price is guessed."""
    found = [N.v2_fee_exact(market, D(cent) / 100, at, at, policy) for cent in range(1, 100)]
    exact = sum(f is not None and f[1] % N.FEE_QUANTUM == 0 for f in found)
    return "EXACT_AT_EVERY_CENT" if exact == 99 else "EXACT_AT_SOME_CENTS" if exact else "UNKNOWN" if all(f is None for f in found) else "BOUNDED_ONLY"


def _supply(c: dict) -> dict | None:
    """Every row of every census page, counted once per cohort under its first reason. Counts only: no id, title or price."""
    policy, cohorts, first_seen, groups_in = N.v2_fee_policy(c["plan"]["fee_policy"]), {}, {}, {}
    for index, marker in enumerate(c["markers"]):
        if marker["operation"] != "CENSUS" or (found := _recheck(c, index)) is None:
            continue
        started = N.read_record(_folder(c, "CENSUS", marker["ordinal"]) / "started.json")
        facts, tape = started["facts"], found["tape"]
        one = cohorts.setdefault(facts["cohort"], {"slices": {}, "raw": 0, "seen": set(), "excluded": Counter(), "eligible": 0, "groups": set(), "clean": set(),
                                                   "delay": Counter(), "fee": Counter(), "changed": 0})
        for part in found["manifest"]["core"]["slices"]:
            one["slices"][part["slice"]] = one["slices"].get(part["slice"], False) or part["complete"]
        pages = [r for r in tape.receipts if r["body_state"] == "AVAILABLE"]
        entries, raw_rows = _entries(pages, tape.body, started)
        one["raw"] += raw_rows
        for item in entries:
            market, row = item[0], item[1]
            key, mark = row["market_id"] or (index, row["source_request_index"], row["source_row_index"]), N.digest(N.canonical(market))
            where = first_seen.setdefault(key, {"mark": mark, "cohorts": set()})
            where["cohorts"].add(facts["cohort"])
            if key in one["seen"]:
                one["changed"] += where["mark"] != mark
                continue
            one["seen"].add(key)
            reason = _screen(item, started["as_of_ns"], facts["limits"]["min_lead_seconds"], True, _span(facts["cohort"], facts["anchor_ns"]))
            if reason is not None:
                one["excluded"][row["reason_codes"][0] if reason == "INELIGIBLE" else reason] += 1
                continue
            group, delay = P._event(market), P._delay(market)
            delay = "UNKNOWN" if delay is None else "POSITIVE" if delay else "NONE"
            received = next(N.timestamp(r["received_utc"]) for r in pages if r["request_index"] == row["source_request_index"])
            fee = _fee_reach(market, received, policy)
            one["eligible"] += 1
            one["groups"].add(group)
            one["delay"][delay] += 1
            one["fee"][fee] += 1
            groups_in.setdefault(group, set()).add(facts["cohort"])
            if delay == "NONE" and fee.startswith("EXACT"):
                one["clean"].add(group)
    if not cohorts:
        return None
    out = {}
    for name in (n for n in C.COHORTS if n in cohorts):
        one, total = cohorts[name], len(range(*C.COHORTS[name], C.SLICE_SECONDS))
        out[name] = {"slices": {"total": total, "read": len(one["slices"]), "complete": sum(one["slices"].values())},
                     "pagination_complete": sum(one["slices"].values()) == total, "raw_rows": one["raw"], "unique_rows": len(one["seen"]),
                     "repeated_rows": one["raw"] - len(one["seen"]), "changed_between_reads": one["changed"], "excluded": dict(sorted(one["excluded"].items())),
                     "eligible_markets": one["eligible"], "eligible_groups": len(one["groups"]), "delay": dict(sorted(one["delay"].items())),
                     "fee": dict(sorted(one["fee"].items())), "groups_without_delay_and_with_an_exact_cent": len(one["clean"])}
    return {"claim": "DEVELOPMENT_COUNTS_NOT_REPRESENTATIVE", "cohorts": out, "not_read": [n for n in c["plan"]["cohorts"] if n not in cohorts],
            "rows_in_several_cohorts": sum(len(v["cohorts"]) > 1 for v in first_seen.values()),
            "groups_in_several_cohorts": sum(len(v) > 1 for v in groups_in.values()),
            "distinct_eligible_groups": len(groups_in), "external_universe_completeness": "UNPROVEN"}


def supply(root_path: object) -> dict:
    c = load(_root(root_path))
    PS.require(C.is_development(c["plan"]), "DEVELOPMENT_PLAN_ONLY")
    return {"status": "SUPPLY", "evidence_origin": c["plan"]["evidence_origin"], "supply": _supply(c)}


def _as_then(c: dict, before: list[dict], marker: dict, count: object) -> dict:
    """The campaign exactly as it stood when ``marker`` was consumed, with the first ``count`` journal entries."""
    entries, at = c["entries"], PS.when(marker["at"])
    PS.require(type(count) is int and 0 <= count <= len(entries) and (count == 0 or PS.when(entries[count - 1]["at"]) <= at)
               and (count == len(entries) or at <= PS.when(entries[count]["at"])), "EVIDENCE_INVALID")
    if "states" not in c:
        c["states"] = [C.new_state()]
        for item in entries:
            c["states"].append(C.apply(c["states"][-1], item))
    return dict(c, markers=before, entries=entries[:count], state=c["states"][count], frozen_at=entries[0]["at"] if count else None)


# ------------------------------------------------------------------ market channel: one connection, no reconnect


def _channel_check(number: int):
    def check(c: dict, _now: int) -> dict:
        kind = _pricing(c)
        found = _manifest(c, kind, number) if any(m["ordinal"] == number for m in _marked(c, kind)) else None
        PS.require(found is not None, "CHUNK_NOT_RECORDED")
        for marker in _marked(c, "CHANNEL"):
            path = _folder(c, "CHANNEL", marker["ordinal"]) / "started.json"
            PS.require(not path.exists() or N.read_record(path)["facts"]["chunk"] != number, "RECONNECT_REFUSED")
        return {"chunk": number, "assets": _assets(found)}
    return check


def _assets(manifest: dict) -> dict:
    rows = [m["row"] for m in manifest["core"]["markets"] if m["row"] is not None]
    PS.require(bool(rows), "CHUNK_HAS_NO_USABLE_MARKET")
    return {token: row["market"]["condition_id"] for row in rows for token in row["market"]["token_ids"]}


async def _listen(connect, assets: dict, frames: list, store, check, monotonic) -> dict:
    """Frames in arrival order until a ceiling, a lost heartbeat or the end of this one connection."""
    beat = {"pings": 0, "pongs": 0}
    try:
        async with connect(WS.MARKET_WS_URL, FRAME_BYTES) as socket:
            await socket.send(WS._initial_payload(sorted(assets, key=int)))
            pinged = answered = monotonic()
            while (reason := check()) is None:
                if monotonic() - pinged >= PING_SECONDS:
                    if monotonic() - answered >= HEARTBEAT_LOST_SECONDS:
                        return {**beat, "end_reason": "HEARTBEAT_LOST"}
                    await socket.send("PING")
                    pinged, beat["pings"] = monotonic(), beat["pings"] + 1
                try:
                    message = await asyncio.wait_for(socket.recv(), 1)
                except asyncio.TimeoutError:
                    continue
                if message in ("PONG", b"PONG"):
                    answered, beat["pongs"] = monotonic(), beat["pongs"] + 1
                    continue
                raw = message.encode("utf-8") if type(message) is str else bytes(message)
                if len(raw) > FRAME_BYTES:
                    return {**beat, "end_reason": "FRAME_TOO_LARGE"}
                store(raw)
            return {**beat, "end_reason": reason}
    except Exception:  # noqa: BLE001 - every transport failure ends the one connection; there is no reconnect
        return {**beat, "end_reason": "DISCONNECTED" if frames else "CONNECT_FAILED"}


def channel(root_path: object, number: int, ports: Ports, allow_network: bool) -> dict:
    with operation(root_path, "CHANNEL", ports, allow_network, _channel_check(number)) as (c, marker, folder, started):
        limits, each = Limits(c, marker, started), marker["reserved"]["CHANNEL"]
        limits.account("CHANNEL", 0)
        index, total = [], 0
        with N.safe(folder / "frames.bin").open("xb") as stream:
            def store(raw: bytes) -> None:
                nonlocal total
                stream.write(raw)
                index.append({"received_utc": ports.stamp(), "offset": total, "length": len(raw)})
                total += len(raw)

            def check() -> str | None:
                now, mono = ports.now(), int(ports.monotonic() * NS)
                return ("KILL" if (c["root"] / "KILL").exists() else "EXPIRY" if now >= limits.ends_at else
                        "DEADLINE" if mono - started["started_monotonic_ns"] >= limits.seconds * NS else
                        "BYTE_BUDGET" if total + FRAME_BYTES > each["bytes"] else "FRAME_BUDGET" if len(index) >= C.MAX_FRAMES else None)
            session = asyncio.run(_listen(ports.connect or _connect, started["facts"]["assets"], index, store, check, ports.monotonic))
            stream.flush()
            os.fsync(stream.fileno())
        _seal(folder / "frames.json", {"frames": index})
        manifest = {"schema_version": SCHEMA, "operation": "CHANNEL", "ordinal": marker["ordinal"], "marker_sha256": PS.digest(marker),
                    "evidence_origin": marker["evidence_origin"], "started_sha256": PS.digest(started), "finished_ns": ports.now(),
                    "session": session, "core": _channel_core(folder, started, each)}
        _seal(folder / "manifest.json", manifest)
    view = manifest["core"]["view"]
    return {"status": "CHANNEL_RECORDED", "ordinal": marker["ordinal"], "end_reason": session["end_reason"], "frames": len(index),
            "refusal": manifest["core"]["refusal"], "states": view and view["states"], "native_continuity_gate": "BLOCKED"}


def _channel_core(folder: Path, started: dict, each: dict) -> dict:
    raw, listed = N.read_bytes(folder / "frames.bin", each["bytes"]), N.read_record(folder / "frames.json")["frames"]
    frames, offset, last = [], 0, started["as_of_utc"]
    for item in listed:
        PS.require(set(item) == {"received_utc", "offset", "length"} and type(item["length"]) is int and item["length"] >= 0
                   and item["offset"] == offset and PS.when(last) <= PS.when(item["received_utc"]), "EVIDENCE_INVALID")
        frames.append((item["received_utc"], raw[offset:offset + item["length"]]))
        offset, last = offset + item["length"], item["received_utc"]
    PS.require(offset == len(raw), "EVIDENCE_INVALID")
    out = {"frames": len(frames), "bytes": offset, "frames_sha256": N.digest(raw), "view": None, "refusal": None}
    try:
        return dict(out, view=C.channel_view(started["facts"]["assets"], frames))
    except PS.StudyStop as stop:
        return dict(out, refusal=str(stop))


# ------------------------------------------------------------------ settlement: one finalized-payout session


def _final(c: dict, before: list[dict]) -> dict:
    """Finalized verdicts by condition from the recorded sessions. Two that disagree, or a contradicting venue message, leave
    the market unresolved; the venue message alone is never a result."""
    found: dict = {}
    for marker in before:
        manifest = _manifest(c, marker["operation"], marker["ordinal"])
        if marker["operation"] != "SETTLEMENT" or manifest is None:
            continue
        for verdict in manifest["core"]["verdicts"]:
            if verdict["status"].startswith("FINAL_"):
                whole = {**verdict, "received_at": N.utc(manifest["finished_ns"]), "evidence_sha256": PS.digest(manifest)}
                first = found.setdefault(verdict["condition_id"], whole)
                if any(first[k] != whole[k] for k in ("payout", "resolved_at", "transaction_hash")):
                    found[verdict["condition_id"]] = dict(first, status="UNSUPPORTED", reason="CONFLICTING_SETTLEMENTS")
    for marker in before:
        manifest = _manifest(c, marker["operation"], marker["ordinal"])
        if marker["operation"] != "CHANNEL" or manifest is None or manifest["core"]["view"] is None:
            continue
        for message in manifest["core"]["view"]["resolved"]:
            verdict = found.get(message["condition_id"])
            if verdict and verdict["status"] == "FINAL_FULL" and \
                    C.binary_positions(verdict["condition_id"])[verdict["winning_index"]] != message["winning_position_id"]:
                found[message["condition_id"]] = dict(verdict, status="UNSUPPORTED", reason="CONFLICTING_EVIDENCE")
    return found


def _open_markets(c: dict, before: list[dict], now: int, development: bool) -> list[dict]:
    """The next at most 32 markets past their cutoff and without a finalized payout: least asked first, then cutoff order, so a
    market that never resolves cannot take the place of one nobody has asked about."""
    done, rows, asked = _final(c, before), [], Counter()
    for marker in before:
        path = _folder(c, marker["operation"], marker["ordinal"]) / "started.json"
        if marker["operation"] == "SETTLEMENT" and path.exists():
            asked.update(m["condition_id"] for m in N.read_record(path)["facts"]["markets"])
    if development and not C.is_development(c["plan"]):  # a rehearsal asks about every reserved event, priced or not, like a holdout
        for marker in before:
            manifest = _manifest(c, marker["operation"], marker["ordinal"]) if marker["operation"] in PRICES and _role(c, marker) == "DEVELOPMENT" else None
            for item in manifest["core"]["markets"] if manifest else []:
                if item["row"] is not None:
                    rows.append((item["row"], item["row"]["decided_at"], PS.digest(manifest)))
    else:
        PS.require(c["state"]["phase"] != "NEW", "CAMPAIGN_NOT_FROZEN")
        rows = [(e, C.committed_at(e), e["chunk_sha256"]) for e in c["state"]["events"].values()]
    waiting = [r for r in rows if r[0]["market"]["condition_id"] not in done and N.timestamp(r[0]["cutoff"]) < now]
    waiting.sort(key=lambda r: (asked[r[0]["market"]["condition_id"]], N.timestamp(r[0]["cutoff"]), int(r[0]["market"]["market_id"])))
    return [{"event_group": row["event_group"], "market_id": row["market"]["market_id"], "condition_id": row["market"]["condition_id"],
             "committed_at": committed, "capture_sha256": sha, "rule_sha256": row["rule_sha256"]} for row, committed, sha in waiting[:C.MAX_MARKETS]]


def _settle_check(development: bool):
    def check(c: dict, now: int) -> dict:
        if C.is_development(c["plan"]):  # no outcome of a rehearsal is read while one of its decisions is still possible
            PS.require(development, "DEVELOPMENT_NEVER_QUALIFIES")
            PS.require(c["state"]["phase"] == "REHEARSED", "REHEARSAL_NOT_FINISHED")
        elif not development:  # no outcome may be read while a decision or an enrolment is still possible, or after the due time
            PS.require(c["state"]["phase"] == "CLOSED", "HOLDOUT_NOT_CLOSED")
            PS.require(PS.when(N.utc(now)) <= PS.evaluation_at(c["state"]["protocol"]["native"]), "SETTLEMENT_AFTER_DUE")
        markets = _open_markets(c, c["markers"], now, development)
        PS.require(bool(markets), "NOTHING_TO_SETTLE")
        return {"role": "DEVELOPMENT" if development else "HOLDOUT", "markets": markets}
    return check


def settlement_run(marker: dict, started: dict, tape) -> dict:
    """Drive the pure session with the tape. Any source-wide defect leaves every market of this operation unsupported."""
    session, value, reason = C.settlement_session(started["facts"]["markets"], marker["reserved"]["SETTLEMENT"]["requests"]), None, None
    try:
        while True:
            method, params = session.send(value)
            receipt = tape.ask("RPC", RPC_URL, {"method": method, "params": params})
            PS.require(receipt["body_state"] == "AVAILABLE", "RPC_UNAVAILABLE")
            value = C.rpc_result(tape.body(receipt["raw_file"]), receipt["request_index"])
    except StopIteration as done:
        return {"status": "SESSION_COMPLETE", "reason": None, **done.value}
    except Stopped as stop:
        reason = str(stop)
    except PS.StudyStop as stop:
        reason = str(stop)
    session.close()
    return {"status": "UNSUPPORTED", "reason": reason, "chain_id": None, "finalized": None, "requests": len(tape.receipts), "verdicts": []}


def settle(root_path: object, development: bool, ports: Ports, allow_network: bool) -> dict:
    with operation(root_path, "SETTLEMENT", ports, allow_network, _settle_check(development)) as (c, marker, folder, started):
        tape = Tape(c, marker, folder, started, ports)
        core = settlement_run(marker, started, tape)
        _seal(folder / "manifest.json", {**_common(marker, started, tape, ports.now()), "role": started["facts"]["role"], "core": core})
    # Counts by final state only; which side won is never printed.
    return {"status": "SETTLEMENT_RECORDED", "ordinal": marker["ordinal"], "session": core["status"], "reason": core["reason"],
            "markets": len(started["facts"]["markets"]), "requests": len(tape.receipts),
            "counts": dict(sorted(Counter(v["status"] for v in core["verdicts"]).items()))}


# ------------------------------------------------------------------ study journal steps


def study(root_path: object, step: str, input_path: object, ports: Ports) -> dict:
    root = _root(root_path)
    with _hold(root):
        c = load(root)
        rehearsal = C.is_development(c["plan"])
        PS.require(rehearsal or step not in ("start", "finish"), "DEVELOPMENT_PLAN_ONLY")
        PS.require(not rehearsal or step in ("start", "finish", "forecast", *SEQUENCE), "DEVELOPMENT_NEVER_QUALIFIES")
        ports.require_origin(c["plan"])
        PS.require(_release() == c["plan"]["release"], "RELEASE_MISMATCH")  # one campaign, one decision rule
        PS.require("STUDY" in c["admissions"], "SCOPE_NOT_ADMITTED")
        record, record_sha = c["records"]["STUDY"]
        at = ports.stamp()
        if step in ("freeze", "start", "enrol", "forecast", "close", "finish", *SEQUENCE):
            C.require_open(c["plan"], record, PS.when(at))
        PS.require((input_path is not None) == (step in ("freeze", "start", "witness", "forecast")), "USAGE")
        given = _input(input_path)[0] if input_path is not None else None
        if step == "freeze":
            _reviewer_apart(c["records"], given)
        if step == "start":
            PS._fields(given, "protocol review", "INPUT_INVALID")
            C.validate_development(given["protocol"])
            _reviewer_apart(c["records"], given["protocol"], given["review"])
        if step == "forecast" and C.is_v2(c["state"]["protocol"]):
            bodies, at = _verified_forecasts(c, given), ports.stamp()  # verification takes time, and the deadline counts it
            C.require_open(c["plan"], record, PS.when(at))
        else:
            # A recorded campaign never takes a typed probability; only the second version has a verified producer.
            PS.require(step != "forecast" or c["plan"]["evidence_origin"] != PS.CAPTURED, "FORECAST_PRODUCER_UNVERIFIED")
            bodies = _bodies(c, step, given, record_sha, at)
        for kind, body in bodies:
            item = C.entry(c["entries"], kind, body, at)
            c["state"] = C.apply(c["state"], item)  # refused before anything is written
            if kind in ("FREEZE", "START"):
                PS.require(record["subject_sha256"] == PS.digest(body["protocol"]), "PROTOCOL_NOT_APPROVED")
                _plan_matches(c["plan"], body["protocol"])
            c["entries"].append(item)
        for item in c["entries"][len(c["entries"]) - len(bodies):]:
            _seal(root / "journal" / f"{item['sequence'] + 1:05d}.json", item)
    found = C.report(c["state"])
    return {"status": "STEP_RECORDED", "step": step, "entries": len(bodies), "head_sha256": PS.digest(c["entries"][-1]), "phase": found["phase"],
            "evidence_class": found["evidence_class"], "counts": found["counts"]}


def _plan_matches(plan: dict, protocol: dict) -> None:
    native = protocol["native"]
    PS.require(C.is_development(plan) == C.is_development(protocol) and (not C.is_development(plan) or protocol["cohort"] in plan["cohorts"]),
               "PROTOCOL_NOT_OF_THIS_PLAN")
    PS.require(C.is_v2(plan) == C.is_v2(protocol) and C.is_v3(plan) == C.is_v3(protocol) and (not C.is_v2(plan) or protocol["fee_policy_sha256"] == C.fee_policy_sha256(plan)),
               "PROTOCOL_NOT_OF_THIS_PLAN")
    PS.require(native["evidence_origin"] == plan["evidence_origin"] and native["release"] == plan["release"]
               and protocol["limits"] == plan["limits"], "PROTOCOL_NOT_OF_THIS_PLAN")


def _bodies(c: dict, step: str, given: dict | None, record_sha: str, at: str) -> list[tuple[str, dict]]:
    if step == "freeze":
        return [("FREEZE", {"protocol": given, "study_record_sha256": record_sha})]
    if step == "start":
        return [("START", {**given, "plan_sha256": c["plan_sha256"], "study_record_sha256": record_sha})]
    PS.require(c["state"]["protocol"] is not None, "CAMPAIGN_NOT_FROZEN")
    native = c["state"]["protocol"]["native"]
    if step == "witness":
        return [("WITNESS", {"acceptance": given})]
    if step in SEQUENCE:
        PS.require(C.is_v3(c["plan"]), "USAGE")
        return SEQUENCE[step](c, at)
    if step == "enrol":
        PS.require(not C.is_v3(c["plan"]), "USAGE")
        waiting = _holdout(c)[len(c["state"]["chunks"]):]
        PS.require(bool(waiting), "NOTHING_TO_ENROL")
        return [("ENROL", _enrolment(c, waiting[0], at))]
    if step == "forecast":
        PS.require(set(given) == {"forecasts"} and type(given["forecasts"]) is list and 0 < len(given["forecasts"]) <= C.MAX_MARKETS, "INPUT_INVALID")
        out = []
        for item in given["forecasts"]:
            PS._fields(item, "event_group p0 source_sha256 cost_usd acceptance", "INPUT_INVALID")
            event = c["state"]["events"].get(item["event_group"]) if type(item["event_group"]) is str else None
            PS.require(event is not None, "EVENT_NOT_ENROLLED")
            PS._probability(item["p0"], "FORECAST_INVALID")
            out.append(("FORECAST", {**item, "reference_p0": event["reference_p0"], "method_sha256": native["method"]["method_sha256"],
                                     "measure": C.measure(native, event, item["p0"])}))
        return out
    if step in ("close", "finish"):
        _all_journaled(c, c["state"])
        return [("CLOSE" if step == "close" else "FINISH", {"membership_sha256": C.membership(c["state"])})]
    if step == "release":
        return [("RELEASE", {})]
    PS.require(step == "result", "USAGE")
    settlements = _settlements(c)
    return [("RESULT", {"settlements": settlements, "evaluation": C.evaluate(c["state"], settlements)})]


def _all_journaled(c: dict, state: dict) -> None:
    """Every holdout operation that reads a source has its journal entry, so none can be left out silently."""
    if C.is_v3(c["plan"]):
        PS.require(_holdout(c, "RESERVATION") == state["chunks"], "RESERVATION_NOT_DISPOSED")
        PS.require(_holdout(c, "DECISION") == state["decisions"], "DECISION_NOT_DISPOSED")
    else:
        PS.require(_holdout(c) == state["chunks"], "CHUNK_NOT_DISPOSED")


def _reservation_body(c: dict, _at: str) -> list[tuple[str, dict]]:
    """The next reservation with every market it took. One that never finished is a counted failure, and its markets stay refused."""
    waiting = _holdout(c, "RESERVATION")[len(c["state"]["chunks"]):]
    PS.require(bool(waiting), "NOTHING_TO_RESERVE")
    number, folder, manifest = waiting[0], _folder(c, "RESERVATION", waiting[0]), _manifest(c, "RESERVATION", waiting[0])
    marker = next(m for m in _marked(c, "RESERVATION") if m["ordinal"] == number)
    body = {"operation": number, "evidence_origin": marker["evidence_origin"], "started_at": marker["at"], "events": [], "refused": [],
            "reserved_at": None, "expires_at": None}
    if manifest is None:
        chosen = N.read_record(folder / "selection.json") if (folder / "selection.json").exists() else {"selected": [], "unselected": {}}
        refused = [{"event_group": s["event_group"], "market_id": s["market_id"], "reason": "RESERVATION_UNCERTAIN"} for s in chosen["selected"]]
        return [("RESERVE", {**body, "operation_sha256": PS.digest(marker), "stop_reason": "RESERVATION_UNCERTAIN", "refused": refused,
                             "unselected": chosen["unselected"]})]
    core = manifest["core"]
    return [("RESERVE", {**body, "operation_sha256": PS.digest(manifest), "stop_reason": core["stop_reason"], "events": core["events"],
                         "unselected": core["selection"]["unselected"] if core["selection"] else {}, "reserved_at": core["reserved_at"],
                         "expires_at": N.read_record(folder / "started.json")["facts"]["expires_at"]})]


def _missing_bodies(c: dict, _at: str) -> list[tuple[str, dict]]:
    """Every reserved market still without a forecast, stated missing for good. The reason is read from the kept attempts."""
    tried = {N.read_record(p / name)["event_group"] for p in _evidence(c["root"]) for name in ("record.json", "refused.json") if (p / name).exists()}
    found = [("MISSING", {"event_group": g, "reason": "FORECAST_REFUSED" if g in tried else "FORECAST_MISSING"})
             for g, e in c["state"]["events"].items() if e["disposed_at"] is None]
    PS.require(bool(found), "NOTHING_MISSING")
    return found


def _decision_body(c: dict, at: str) -> list[tuple[str, dict]]:
    """The one attempt of the next market, or, when none can start any more, the reason why."""
    state, moment = c["state"], PS.when(at)
    event, waiting = C.open_market(state), _holdout(c, "DECISION")[len(state["decisions"]):]
    PS.require(event is not None, "NOTHING_TO_DECIDE")
    body = {"event_group": event["event_group"], "operation": None, "operation_sha256": None, "started_at": None, "stop_reason": None, "row": None,
            "measure": None}
    if not waiting:
        reason = C.unreachable(state, event, moment)
        PS.require(reason is not None, "DECISION_STILL_POSSIBLE")
        return [("DECIDE", {**body, "reason": reason})]
    marker, manifest = next(m for m in _marked(c, "DECISION") if m["ordinal"] == waiting[0]), _manifest(c, "DECISION", waiting[0])
    body.update(operation=waiting[0], started_at=marker["at"], operation_sha256=PS.digest(marker if manifest is None else manifest))
    if manifest is None:
        return [("DECIDE", {**body, "stop_reason": "DECISION_UNCERTAIN", "reason": "DECISION_UNCERTAIN"})]
    item = manifest["core"]["markets"][0]
    body["stop_reason"], row = manifest["core"]["stop_reason"], item["row"]
    if row is None:
        return [("DECIDE", {**body, "reason": item["state"]})]
    if (moment - PS.when(row["decided_at"])).total_seconds() > state["protocol"]["native"]["cadence_seconds"] or moment >= PS.when(row["cutoff"]):
        return [("DECIDE", {**body, "reason": "DECISION_LATE"})]  # the fresh price is too old to journal; the one attempt is spent
    reason, measure = C.decision_result(state, event, row)
    return [("DECIDE", {**body, "row": row, "reason": reason, "measure": measure})]


SEQUENCE = {"reserve": _reservation_body, "missing": _missing_bodies, "decide": _decision_body}


def _verified_forecasts(c: dict, given: dict) -> list[tuple[str, dict]]:
    """Keep the given native evidence write-once, then read the forecast from the kept copy. A refused attempt stays in the
    root with its reason and leaves the event without a forecast."""
    from tools.alpha import run_v2_forecast_bridge as B
    PS.require(set(given) == {"forecasts"} and type(given["forecasts"]) is list and 0 < len(given["forecasts"]) <= C.MAX_MARKETS, "INPUT_INVALID")
    out = []
    for item in given["forecasts"]:
        PS._fields(item, "event_group batch registry specialist_acceptance acceptance", "INPUT_INVALID")
        event = c["state"]["events"].get(item["event_group"]) if type(item["event_group"]) is str else None
        PS.require(event is not None, "EVENT_NOT_ENROLLED")
        PS.require(event["forecast"] is None and event.get("disposed_at") is None, "FORECAST_REPEATED")
        number = len(_evidence(c["root"])) + 1
        PS.require(number <= C.MAX_OPERATIONS, "FORECAST_ATTEMPTS_EXHAUSTED")
        folder = c["root"] / "forecasts" / f"{number:04d}"
        folder.parent.mkdir(mode=0o700, exist_ok=True)
        folder.mkdir(mode=0o700)
        try:
            B.keep(item, folder)
            body = B.forecast_body(c, item["event_group"], number)
        except PS.StudyStop as stop:
            _seal(folder / "refused.json", {"event_group": item["event_group"], "reason": str(stop)})
            raise
        out.append(("FORECAST_COMMIT" if C.is_v3(c["plan"]) else "FORECAST_P2", body))
    return out


def _settlements(c: dict) -> dict:
    final = _final(c, c["markers"])
    return {g: final.get(e["market"]["condition_id"]) for g, e in c["state"]["events"].items()}


def _enrolment(c: dict, number: int, at: str) -> dict:
    """Every market the chunk selected, enrolled or refused with its reason. An unfinished chunk is a counted failure."""
    native, moment, manifest = c["state"]["protocol"]["native"], PS.when(at), _manifest(c, "CHUNK", number)
    marker = next(m for m in _marked(c, "CHUNK") if m["ordinal"] == number)
    body = {"chunk": number, "evidence_origin": marker["evidence_origin"], "started_at": marker["at"], "events": [], "refused": [], "unselected": {}}
    if manifest is None:
        path = _folder(c, "CHUNK", number) / "selection.json"
        chosen = N.read_record(path) if path.exists() else {"selected": [], "unselected": {}}
        refused = [{"event_group": s["event_group"], "market_id": s["market_id"], "reason": "CHUNK_UNCERTAIN"} for s in chosen["selected"]]
        return {**body, "chunk_sha256": PS.digest(marker), "stop_reason": "CHUNK_UNCERTAIN", "refused": refused, "unselected": chosen["unselected"]}
    core, room = manifest["core"], native["enrolment_target"] - len(c["state"]["events"])
    for item in core["markets"]:
        row, reason = item["row"], item["state"]
        if row is not None:
            late = (moment - PS.when(row["decided_at"])).total_seconds() > native["cadence_seconds"] or moment >= PS.when(row["cutoff"])
            reason = "ENROLMENT_LATE" if late else "TARGET_REACHED" if len(body["events"]) >= room else None
        if reason is None:
            body["events"].append(row)
        else:
            body["refused"].append({"event_group": item["event_group"], "market_id": item["market_id"], "reason": reason})
    return {**body, "chunk_sha256": PS.digest(manifest), "stop_reason": core["stop_reason"],
            "unselected": core["selection"]["unselected"] if core["selection"] else {}}


def develop(root_path: object, input_path: object, out_path: object) -> dict:
    """Turn settled development chunks into the development rows a later protocol must declare."""
    c, (given, _) = load(_root(root_path)), _input(input_path)
    PS.require(not C.is_development(c["plan"]), "DEVELOPMENT_NEVER_QUALIFIES")  # a rehearsal takes no typed forecast or cost, and feeds no protocol
    PS._fields(given, "decision_rule size cost_usd forecasts", "INPUT_INVALID")
    PS.require(type(given["forecasts"]) is dict and bool(given["forecasts"]), "INPUT_INVALID")
    final, rows, out = _final(c, c["markers"]), {}, N.safe(out_path)
    PS.require(not out.is_relative_to(c["root"]), "OUTPUT_OVERLAPS_INPUT")
    for marker in _marked(c, _pricing(c)):
        manifest = _manifest(c, _pricing(c), marker["ordinal"])
        if _role(c, marker) == "DEVELOPMENT" and manifest is not None:
            rows.update({m["event_group"]: m["row"] for m in manifest["core"]["markets"] if m["row"] is not None})
    events = []
    for group, p0 in sorted(given["forecasts"].items()):
        PS.require(group in rows and rows[group]["market"]["condition_id"] in final, "DEVELOPMENT_UNSETTLED")
        PS._probability(p0, "FORECAST_INVALID")
        events.append(C.development_event(given, rows[group], p0, final[rows[group]["market"]["condition_id"]], given["cost_usd"]))
    N.write(out, {"claim": "RETROSPECTIVE_DEVELOPMENT_ONLY", "evidence_origin": c["plan"]["evidence_origin"], "development": events})
    return {"status": "WRITTEN", "events": len(events), "claim": "RETROSPECTIVE_DEVELOPMENT_ONLY"}


# ------------------------------------------------------------------ offline verification


def _recheck(c: dict, index: int) -> dict | None:
    """Rebuild one numbered operation from its original bytes, or None when it never finished."""
    marker, before, kind = c["markers"][index], c["markers"][:index], c["markers"][index]["operation"]
    folder = _folder(c, kind, marker["ordinal"])
    if not (folder / "manifest.json").exists():
        return None
    started, manifest = N.read_record(folder / "started.json"), N.read_record(folder / "manifest.json")
    past = dict(c, markers=[*before, marker])
    PS.require(set(started) == {"schema_version", "operation", "ordinal", "marker_sha256", "as_of_ns", "as_of_utc", "started_monotonic_ns", "facts"}
               and started["schema_version"] == SCHEMA and started["operation"] == kind and started["ordinal"] == marker["ordinal"]
               and started["marker_sha256"] == PS.digest(marker) and type(started["as_of_ns"]) is int
               and N.utc(started["as_of_ns"]) == started["as_of_utc"] == marker["at"] and type(started["started_monotonic_ns"]) is int, "EVIDENCE_INVALID")
    facts, finished = started["facts"], manifest.get("finished_ns")
    PS.require(type(finished) is int and finished >= started["as_of_ns"], "EVIDENCE_INVALID")
    tape = None
    if kind == "CHANNEL":
        PS.require(set(facts) == {"chunk", "assets"} and facts["assets"] == _assets(_manifest(c, _pricing(c), facts["chunk"]))
                   and any(m["operation"] == _pricing(c) and m["ordinal"] == facts["chunk"] for m in before)
                   and {p.name for p in folder.iterdir()} == {"started.json", "frames.bin", "frames.json", "manifest.json"}, "EVIDENCE_INVALID")
        session = manifest.get("session")
        PS.require(type(session) is dict and set(session) == {"pings", "pongs", "end_reason"}, "EVIDENCE_INVALID")
        expected = {"schema_version": SCHEMA, "operation": kind, "ordinal": marker["ordinal"], "marker_sha256": PS.digest(marker),
                    "evidence_origin": marker["evidence_origin"], "started_sha256": PS.digest(started), "finished_ns": finished, "session": session,
                    "core": _channel_core(folder, started, marker["reserved"]["CHANNEL"])}
    else:
        tape = Replay(past, marker, folder, started, manifest.get("external_stop"))
        if kind == "CHUNK":
            role = _role(c, marker)
            PS.require(facts == _chunk_facts(c, role, *_claimed(c, before, role == "HOLDOUT")), "EVIDENCE_INVALID")
            core = chunk_session(started, tape, c["plan"])
        elif kind in (*SESSIONS, "CENSUS"):
            check, session = _session(kind, facts.get("cohort") if type(facts) is dict else None)
            PS.require(type(facts) is dict and facts == check(_as_then(c, before, marker, facts.get("journal")), started["as_of_ns"]), "EVIDENCE_INVALID")
            core = session(started, tape, c["plan"])
        else:
            development = facts.get("role") == "DEVELOPMENT"
            PS.require(facts == {"role": "DEVELOPMENT" if development else "HOLDOUT",
                                 "markets": _open_markets(c, before, started["as_of_ns"], development)}, "EVIDENCE_INVALID")
            PS.require(development and not C.is_development(c["plan"]) or PS.when(marker["at"]) >= _closed_at(c), "HOLDOUT_NOT_CLOSED")
            core = settlement_run(marker, started, tape)
        tape.close()
        PS.require(finished >= tape.last[0], "EVIDENCE_INVALID")
        expected = {**_common(marker, started, tape, finished), "role": facts["role"], "core": core}
    PS.require(N.canonical(expected) == N.canonical(manifest), "EVIDENCE_MISMATCH")
    return {"tape": tape, "manifest": manifest}


def verify(root_path: object) -> dict:
    """Rebuild every operation and journal step from the original bytes. No clock, no network, no write."""
    c = load(_root(root_path))
    uncertain, counts = [], Counter()
    for index, marker in enumerate(c["markers"]):
        counts[marker["operation"]] += 1
        if _recheck(c, index) is None:
            uncertain.append(marker["operation"])
    _verify_journal(c)
    captured = c["plan"]["evidence_origin"] == PS.CAPTURED
    result = {"status": "VERIFIED", "evidence_origin": c["plan"]["evidence_origin"], "operations": dict(sorted(counts.items())), "uncertain": len(uncertain),
              "contract_states": C.contract_states(captured and bool(c["admissions"]), captured and any(counts[k] for k in (*SELECTS, "DECISION", "SETTLEMENT", "CENSUS"))),
              "source_origin_proven": False, "trusted_time_proven": False, "network_attempts": 0}
    if C.is_v2(c["plan"]):
        result.update(fee_policy={"policy_id": c["plan"]["fee_policy"]["policy_id"], "valid_until": c["plan"]["fee_policy"]["valid_until"]},
                      decision_evidence=_decisions(c), forecast_attempts=_attempts(c))
    if C.is_development(c["plan"]):
        settled = Counter("NOT_OBSERVED" if v is None else v["status"] for v in _settlements(c).values()) if c["entries"] else {}
        result.update(supply=_supply(c), refused_attempts=_refusals(c), settlements=dict(sorted(settled.items())), qualifies_for_holdout=False)
    return {**result, "report": C.report(c["state"]) if c["entries"] else None}


def _decision_rows(c: dict):
    """(decision record, what a connection for its operation added) for every usable decision."""
    connections = [m for m in (_manifest(c, "CHANNEL", x["ordinal"]) for x in _marked(c, "CHANNEL")) if m is not None]
    by_chunk = {N.read_record(_folder(c, "CHANNEL", m["ordinal"]) / "started.json")["facts"]["chunk"]: m for m in connections}
    for marker in _marked(c, _pricing(c)):
        manifest, one = _manifest(c, _pricing(c), marker["ordinal"]), by_chunk.get(marker["ordinal"])
        for item in manifest["core"]["markets"] if manifest else []:
            if item["row"] is not None:
                yield item["decision"], C.decision_continuity(item["row"], one and one["core"]["view"], one and one["session"]["end_reason"])


def _decisions(c: dict) -> dict:
    """How each usable decision is supported: the pair itself, and whatever a connection for its chunk added."""
    grades: Counter = Counter()
    for decision, found in _decision_rows(c):
        grades.update([decision["grade"], *(p["state"] for p in found["positions"])])
    return {"counts": dict(sorted(grades.items())), "source_completeness": "UNPROVEN", "native_continuity_gate": "BLOCKED",
            "proposal": C.POINT_IN_TIME_PROPOSAL["status"]}


def _attempts(c: dict) -> dict:
    used = {e["body"]["producer"]["evidence"] for e in c["entries"] if e["kind"] in P2_KINDS}
    unused = [p for i, p in enumerate(_evidence(c["root"]), 1) if i not in used]
    reasons = Counter(N.read_record(p / "refused.json")["reason"] if (p / "refused.json").exists() else "NOT_JOURNALED" for p in unused)
    return {"admitted": len(used), "not_admitted": dict(sorted(reasons.items()))}


def _refusals(c: dict) -> dict:
    """Open every kept attempt that gave no forecast once more. One whose copy is incomplete cannot be checked and is counted as that."""
    from tools.alpha import run_v2_forecast_bridge as B
    used, out = {e["body"]["producer"]["evidence"] for e in c["entries"] if e["kind"] in P2_KINDS}, Counter()
    for number, folder in enumerate(_evidence(c["root"]), 1):
        if number in used:
            continue
        reason = N.read_record(folder / "refused.json")["reason"] if (folder / "refused.json").exists() else None
        if not (folder / "record.json").exists():  # written last, so everything before it is there when it is
            out["UNVERIFIABLE_INCOMPLETE_COPY"] += 1
            continue
        record = N.read_record(folder / "record.json")
        try:
            B._body(c, record["event_group"], folder / "batch", folder / "registry.sqlite3", record["specialist_acceptance"], record["acceptance"], number)
            again = None
        except PS.StudyStop as stop:
            again = str(stop)
        PS.require(again == reason or reason is None, "REFUSAL_MISMATCH")
        out["REFUSED_AGAIN_FOR_THE_SAME_REASON" if reason else "READABLE_NOT_JOURNALED" if again is None else "UNVERIFIABLE_NO_REASON_KEPT"] += 1
    return dict(sorted(out.items()))


def next_step(root_path: object, ports: Ports) -> dict:
    """What the attended workflow does next. It reads the root and decides nothing."""
    c, now = load(_root(root_path)), PS.when(ports.stamp())
    PS.require(C.is_v2(c["plan"]), "SECOND_VERSION_ONLY")
    state, out = c["state"], {"status": "NEXT_STEP", "seconds_left": None, "waiting": 0}
    rehearsal = C.is_development(c["plan"])
    if state["phase"] == "NEW":
        return {**out, "step": "REVIEW_AND_START" if rehearsal else "FREEZE"}
    native = state["protocol"]["native"]
    window = native["window"]
    if state["phase"] in ("OPEN", "REHEARSAL") and C.is_v3(c["plan"]):
        return {**out, **_next_open(c, now)}
    if rehearsal:
        waiting = len(_open_markets(c, c["markers"], N.timestamp(ports.stamp()), True))
        return {**out, "step": "SETTLE" if waiting else "VERIFY", "waiting": waiting}
    if state["phase"] == "OPEN":
        open_events = [left for e in state["events"].values() if e["forecast"] is None and (left := min(
            PS.when(e["decided_at"]).timestamp() + native["cadence_seconds"], PS.when(e["cutoff"]).timestamp()) - now.timestamp()) > 0]
        if _holdout(c) != state["chunks"]:
            return {**out, "step": "ENROL"}
        if open_events:
            return {**out, "step": "PREPARE_BATCH_REVIEW_FORECAST", "seconds_left": int(min(open_events)), "waiting": len(open_events)}
        if len(state["events"]) >= native["enrolment_target"] or state["failures"] >= native["max_capture_failures"] or now >= PS.when(window["ends_at"]):
            return {**out, "step": "CLOSE"}
        if c["plan"]["evidence_origin"] == PS.CAPTURED and C.PRECOMMIT not in state["witnesses"]:
            return {**out, "step": "WITNESS"}
        if now >= PS.when(c["plan"]["fee_policy"]["valid_until"]):
            return {**out, "step": "WAIT_FOR_WINDOW_END", "seconds_left": int((PS.when(window["ends_at"]) - now).total_seconds())}
        return {**out, "step": "CHUNK" if now >= PS.when(window["starts_at"]) else "WAIT_FOR_WINDOW_START",
                "seconds_left": int((PS.when(window["ends_at" if now >= PS.when(window["starts_at"]) else "starts_at"]) - now).total_seconds())}
    if state["phase"] == "CLOSED":
        due, left = PS.evaluation_at(native), int((PS.evaluation_at(native) - now).total_seconds())
        waiting = len(_open_markets(c, c["markers"], N.timestamp(ports.stamp()), False))
        return {**out, "step": "RELEASE" if now >= due else "SETTLE" if waiting else "WAIT_FOR_RELEASE", "seconds_left": max(left, 0), "waiting": waiting}
    return {**out, "step": "RESULT" if state["phase"] == "RELEASED" else "VERIFY"}


def _next_open(c: dict, now) -> dict:
    """The open part of the forecast-first sequence. ``seconds_left`` is the time until this step can no longer be done."""
    state, native = c["state"], c["state"]["protocol"]["native"]
    starts, ends = (PS.when(native["window"][k]) for k in ("starts_at", "ends_at"))

    def left(*moments) -> int:
        return int((min(moments) - now).total_seconds())
    if _holdout(c, "RESERVATION") != state["chunks"]:
        return {"step": "JOURNAL_RESERVATION"}
    if waiting := [e for e in state["events"].values() if e["disposed_at"] is None]:
        age = timedelta(seconds=state["protocol"]["sequencing"]["forecast_age_seconds"])
        # A forecast whose price could not be read any more is not worth a provider call.
        seconds = 0 if any(C.unreachable(state, e, now) for e in waiting) else min(
            left(ends, PS.when(e["expires_at"]), PS.when(e["cutoff"]), PS.when(e["reserved_at"]) + age) for e in waiting)
        return {"step": "PREPARE_SET_APPROVE_BATCH_REVIEW_FORECAST" if seconds > 0 else "JOURNAL_MISSING", "seconds_left": max(seconds, 0),
                "waiting": len(waiting)}
    if _holdout(c, "DECISION") != state["decisions"]:
        return {"step": "JOURNAL_DECISION"}
    if event := C.open_market(state):
        gone = C.unreachable(state, event, now)
        return {"step": "JOURNAL_DECISION" if gone else "DECIDE", "waiting": sum(e["decision"] is None for e in state["events"].values()),
                "seconds_left": None if gone else left(ends, PS.when(event["cutoff"]), PS.when(event["expires_at"]))}
    if C.is_development(c["plan"]):
        if C.rehearsal_over(state, now):
            return {"step": "FINISH"}
    elif len(state["events"]) >= native["enrolment_target"] or state["failures"] >= native["max_capture_failures"] or now >= ends:
        return {"step": "CLOSE"}
    elif native["evidence_origin"] == PS.CAPTURED and not {C.PRECOMMIT, C.SEQUENCING_REVIEW} <= state["witnesses"]:
        return {"step": "WITNESS", "seconds_left": max(left(starts), 0)}
    if now >= PS.when(c["plan"]["fee_policy"]["valid_until"]):
        return {"step": "WAIT_FOR_WINDOW_END", "seconds_left": left(ends)}
    return {"step": "RESERVE", "seconds_left": left(ends)} if now >= starts else {"step": "WAIT_FOR_WINDOW_START", "seconds_left": left(starts)}


# ------------------------------------------------------------------ what people outside this software still decide


def review(root_path: object, out_path: object, input_path: object = None) -> dict:
    """One private packet: what the order and the decision evidence are, what they do not show, and what a reviewer would have to
    name. The root is verified first. The packet accepts nothing and changes no native gate."""
    checked, c, out = verify(root_path), load(_root(root_path)), N.safe(out_path)
    PS.require(C.is_v3(c["plan"]), "THIRD_VERSION_ONLY")
    PS.require(not out.exists() and not out.is_relative_to(c["root"]), "OUTPUT_OVERLAPS_INPUT")
    if C.is_development(c["plan"]):
        return _development_review(c, checked, out, input_path)
    PS.require(input_path is None, "USAGE")
    protocol, rows = c["state"]["protocol"], [{"decision": decision, "stream": stream} for decision, stream in _decision_rows(c)]
    packet = {"schema_id": "s10-v2-review-packet-v1", "status": "AWAITING_INDEPENDENT_REVIEW", "campaign_id": c["plan"]["campaign_id"],
              "release": c["plan"]["release"], "evidence_origin": c["plan"]["evidence_origin"], "plan_sha256": c["plan_sha256"],
              "protocol_sha256": None if protocol is None else PS.digest(protocol),
              "sequencing": {"proposal": C.SEQUENCING_PROPOSAL, "proposal_sha256": C.SEQUENCING_SHA256, "subject_kind": C.SEQUENCING_REVIEW,
                             "subject_sha256": None if protocol is None else C.sequencing_subject(protocol),
                             "recorded": C.SEQUENCING_REVIEW in c["state"]["witnesses"]},
              "decision_point": C.POINT_IN_TIME_PROPOSAL, "decisions": rows, "summary": checked["decision_evidence"],
              "lossless_stream": {"shown": False, "needs": "a native V2 continuity contract and a numbered source that proves no message is missing"},
              "source_origin_proven": False, "trusted_time_proven": False, "native_continuity_gate": "BLOCKED", "canonical_study_acceptance": "MISSING"}
    N.write(out, packet)
    return {"status": "WRITTEN", "packet_sha256": PS.digest(packet), "decisions": len(rows), "native_continuity_gate": "BLOCKED", "accepted": False}


def _development_review(c: dict, checked: dict, out: Path, input_path: object) -> dict:
    """The packet of one rehearsal. Before ``start`` it names what the reviewer must accept; afterwards it puts the paired evidence and
    the missing continuity side by side."""
    protocol = c["state"]["protocol"]
    PS.require((input_path is None) == (protocol is not None), "USAGE")
    if protocol is None:
        protocol = C.validate_development(_input(input_path)[0])
        _plan_matches(c["plan"], protocol)
    rows = [{"decision": decision, "stream": stream} for decision, stream in _decision_rows(c)]
    packet = {"schema_id": "s10-v2-development-review-packet-v1", "status": "AWAITING_INDEPENDENT_REVIEW", "purpose": C.DEVELOPMENT_PURPOSE,
              "campaign_id": c["plan"]["campaign_id"], "release": c["plan"]["release"], "evidence_origin": c["plan"]["evidence_origin"],
              "plan_sha256": c["plan_sha256"], "protocol_sha256": PS.digest(protocol), "method": protocol["native"]["method"],
              "subject_kind": C.DEVELOPMENT_REVIEW, "subject_sha256": C.development_subject(c["plan_sha256"], protocol),
              "recorded": C.DEVELOPMENT_REVIEW in c["state"]["witnesses"], "sequencing": C.SEQUENCING_PROPOSAL, "protocol": protocol,
              "paired_decisions": {"grade": "POINT_IN_TIME_PAIR", "proposal": C.POINT_IN_TIME_PROPOSAL, "rows": rows, "summary": checked["decision_evidence"]},
              "continuity": {"shown": False, "native_continuity_gate": "BLOCKED", "proposal": C.CONTINUITY_PROPOSAL}, "delay_evidence": C.DELAY_EVIDENCE,
              "supply": checked["supply"], "power": C.power_plan(protocol["producer"]["workflow"], "1", {
                  name: one["groups_without_delay_and_with_an_exact_cent"] for name, one in (checked["supply"] or {"cohorts": {}})["cohorts"].items()}),
              "groups_for_used_elsewhere": sorted({*protocol["used_elsewhere"], *_claimed(c, c["markers"], False)[0]}),
              "qualifies_for_holdout": False, "source_origin_proven": False, "trusted_time_proven": False, "canonical_study_acceptance": "MISSING"}
    N.write(out, packet)
    return {"status": "WRITTEN", "packet_sha256": PS.digest(packet), "subject_kind": C.DEVELOPMENT_REVIEW, "subject_sha256": packet["subject_sha256"],
            "decisions": len(rows), "native_continuity_gate": "BLOCKED", "accepted": False}


def checklist(root_path: object, ports: Ports) -> dict:
    """Found or missing, for every outside record. Without a root everything is missing, and nothing here resolves an item."""
    c = None if root_path is None else load(_root(root_path))
    rows = C.prerequisites(c and c["plan"], sorted(c["admissions"]) if c else [], ports.stamp(), c["state"]["witnesses"] if c else set())
    return {"status": "CHECKLIST", "items": rows, "open": sum(r["state"] not in ("RECORDED", "NAMED", "OWNER_RECORDED") for r in rows)}


def cost(root_path: object, input_path: object) -> dict:
    """The campaign's cost state. Without a receipt it is unknown; with one, the native receipt and the native gate stay unknown."""
    c = load(_root(root_path))
    PS.require(C.is_v3(c["state"]["protocol"]), "THIRD_VERSION_ONLY")
    native = c["state"]["protocol"]["native"]
    campaign = {"campaign_id": c["plan"]["campaign_id"], "release": native["release"], "method_sha256": native["method"]["method_sha256"],
                "starts_at": native["window"]["starts_at"], "ends_at": native["window"]["ends_at"], "attempts": len(_evidence(c["root"]))}
    given = None if input_path is None else _input(input_path)[0]
    return {"status": "COST_STATE", "kept_attempts": campaign["attempts"],
            **C.cost_evidence(given, campaign=campaign, approvers=[r["approver"] for r, _ in c["records"].values()])}


def _closed_at(c: dict):
    found = [e["at"] for e in c["entries"] if e["kind"] in ("CLOSE", "FINISH")]
    PS.require(bool(found), "HOLDOUT_NOT_CLOSED")
    return PS.when(found[0])


def _verify_journal(c: dict) -> None:
    """The journal's own chain was re-read by ``load``; here its enrolments and labels must equal the sealed evidence."""
    state = C.new_state()
    for index, item in enumerate(c["entries"]):
        past = dict(c, state=state, entries=c["entries"][:index])
        state = C.apply(state, item)
        if item["kind"] == "ENROL":
            PS.require(_holdout(c)[len(past["state"]["chunks"])] == item["body"]["chunk"]
                       and item["body"] == _enrolment(past, item["body"]["chunk"], item["at"]), "ENROLMENT_MISMATCH")
        elif item["kind"] in ("RESERVE", "DECIDE"):  # with only the operations that existed at that moment
            then = dict(past, markers=[m for m in c["markers"] if PS.when(m["at"]) <= PS.when(item["at"])])
            PS.require(SEQUENCE[item["kind"].lower()](then, item["at"]) == [(item["kind"], item["body"])], "JOURNAL_MISMATCH")
        elif item["kind"] == "MISSING":
            PS.require((item["kind"], item["body"]) in _missing_bodies(past, item["at"]), "JOURNAL_MISMATCH")
        elif item["kind"] in P2_KINDS:
            from tools.alpha import run_v2_forecast_bridge as B  # the kept native evidence is opened and checked again
            PS.require(item["body"] == B.forecast_body(past, item["body"]["event_group"], item["body"]["producer"]["evidence"]), "FORECAST_MISMATCH")
        elif item["kind"] == "RESULT":
            before = [m for m in c["markers"] if PS.when(m["at"]) <= PS.when(item["at"])]
            PS.require(item["body"]["settlements"] == _settlements(dict(past, markers=before)), "RESULT_MISMATCH")
        elif item["kind"] in ("CLOSE", "FINISH"):
            _all_journaled(c, past["state"])


# ------------------------------------------------------------------ command


def run(args) -> dict:
    ports = Ports()
    if args.command == "plan":
        chosen = (args.prepare_seconds, args.review_seconds, args.record_seconds)
        first = (args.approve_seconds, args.overhead_seconds, args.capture_seconds)
        if any(x is not None for x in first):
            return C.predecision_plan(args.events, args.usable, args.attempted, args.seconds_per_request, {
                "prepare_seconds": chosen[0], "approve_seconds": first[0], "batch_seconds": C.P2_HOST_SECONDS, "overhead_seconds": first[1],
                "review_seconds": chosen[1], "capture_seconds": first[2], "record_seconds": chosen[2]})
        if any(x is not None for x in chosen):
            return C.forecast_plan(args.events, args.usable, args.attempted, args.seconds_per_request, {
                "prepare_seconds": chosen[0], "batch_seconds": C.P2_HOST_SECONDS, "review_seconds": chosen[1], "record_seconds": chosen[2]})
        return C.operation_plan(args.events, args.usable, args.attempted, args.seconds_per_request)
    if args.command == "sources":
        given = _input(args.input)[0] if args.input is not None else {"rights": []}
        PS.require(set(given) == {"rights"}, "INPUT_INVALID")
        return C.source_admission(given["rights"], ports.stamp())
    if args.command == "checklist":
        return checklist(args.root, ports)
    if args.command == "power":
        PS.require(args.input is not None, "USAGE")
        given = _input(args.input)[0]
        PS._fields(given, "workflow seconds_per_request groups", "INPUT_INVALID")
        return C.power_plan(given["workflow"], given["seconds_per_request"], given["groups"])
    PS.require(args.root is not None, "USAGE")
    if args.command == "census":
        return _attempt(args.root, "CENSUS", ports, args.allow_network, args.cohort)
    if args.command == "supply":
        return supply(args.root)
    if args.command == "reserve":
        return reserve(args.root, ports, args.allow_network)
    if args.command == "decide":
        return decide(args.root, ports, args.allow_network)
    if args.command == "cost":
        return cost(args.root, args.input)
    if args.command == "review":
        PS.require(args.out is not None, "USAGE")
        return review(args.root, args.out, args.input)
    if args.command == "next":
        return next_step(args.root, ports)
    if args.command == "admit":
        PS.require(args.plan is not None and args.approval is not None, "USAGE")
        return admit(args.root, args.plan, args.approval, ports)
    if args.command == "chunk":
        return chunk(args.root, ports, args.allow_network)
    if args.command == "channel":
        PS.require(args.chunk is not None, "USAGE")
        return channel(args.root, args.chunk, ports, args.allow_network)
    if args.command == "settle":
        return settle(args.root, args.development, ports, args.allow_network)
    if args.command == "study":
        PS.require(args.step is not None, "USAGE")
        return study(args.root, args.step, args.input, ports)
    if args.command == "develop":
        PS.require(args.input is not None and args.out is not None, "USAGE")
        return develop(args.root, args.input, args.out)
    return verify(args.root)


def main(argv: list[str] | None = None) -> int:
    try:
        parser = N.Parser(description=__doc__, allow_abbrev=False)
        parser.add_argument("command", choices=("admit", "chunk", "channel", "settle", "study", "develop", "verify", "plan", "next", "sources",
                                                "reserve", "decide", "review", "checklist", "cost", "census", "supply", "power"))
        for name in ("--root", "--plan", "--approval", "--input", "--out", "--seconds-per-request"):
            parser.add_argument(name)
        parser.add_argument("--cohort", choices=tuple(C.COHORTS))
        for name in ("--chunk", "--events", "--usable", "--attempted", "--prepare-seconds", "--review-seconds", "--record-seconds",
                     "--approve-seconds", "--overhead-seconds", "--capture-seconds"):
            parser.add_argument(name, type=int)
        parser.add_argument("--step", choices=("freeze", "witness", "enrol", "forecast", "close", "release", "result", "start", "finish", *SEQUENCE))
        for name in ("--development", "--allow-network"):
            parser.add_argument(name, action="store_true")
        result, code = run(parser.parse_args(argv)), 0
    except PS.StudyStop as stop:
        result, code = {"status": "REFUSED", "reason": str(stop)}, 1
    except Exception:  # noqa: BLE001 - closed refusal; paths, ids and source text are never echoed
        result, code = {"status": "REFUSED", "reason": "INPUT_REFUSED"}, 1
    print(N.canonical(result).decode("utf-8"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
