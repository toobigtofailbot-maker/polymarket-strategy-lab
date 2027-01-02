"""Read public sources for one typed need and seal the answer (S10-CAP-FINAL-PREDEPLOYMENT-INTELLIGENCE-01).

  read   --need FILE --store DIR [--choices FILE]       ask the approved cards in order until every field is settled
  cycle  --needs FILE --store DIR [--choices FILE]      the standing needs of the owner that are due today, at most eight
  verify --store DIR                                    offline: every stored receipt again from its own bytes
  supply --receipt FILE --store DIR --case FILE --out FILE
                                                        offline: put the facts of a verified receipt into one role case
  cards                                                 which sources are admitted, which are not, and why

This is the only network path of the research side and it runs apart from the research tick, which stays without a network. It
sends GET requests, and for the one admitted MCP tool the POST messages of that protocol, to the hosts of the closed cards. No
account, credential, cookie, proxy or order path exists here. Every name is resolved here, every resolved address has to be
public, and the connection goes to exactly that address. A refusal of a host is kept and never worked around.

Exit codes: 0 done, 1 refused or nothing settled, 2 usage.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import queue
import re
import socket
import ssl
import sys
import threading
import time
from urllib.parse import urljoin, urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.data_layer.analytical_research import source_broker as SB  # noqa: E402
from src.data_layer.analytical_research.research_optimization import CycleStop, _require, canonical, sha  # noqa: E402

USER_AGENT = "Mozilla/5.0 (compatible; public-research-reader/1.0)"
CONNECT_SECONDS, TOTAL_SECONDS, MAX_REDIRECTS, MAX_NEEDS = 10, 25, 3, 8
CYCLE_PATIENCE = 600  # seconds in which one daily run may pause or begin another need; the unit ends after 900
DENIED_WAIT = 3600
END_OF_TIME = datetime(9999, 12, 31, tzinfo=timezone.utc)  # the last day that a waiting mark can name
CHOICES_SCHEMA, STANDING_SCHEMA, MAX_STANDING = "s10-research-choices-v1", "s10-standing-needs-v1", 24
CODE_FILES = (Path(__file__), Path(SB.__file__))
_UTC = "%Y-%m-%dT%H:%M:%SZ"


class ReadStop(Exception):
    """One read ended without a document; the text is one closed outcome of the broker."""

    def __init__(self, outcome: str, wait: int = 0) -> None:
        super().__init__(outcome)
        self.outcome, self.wait = outcome, wait


def _now() -> datetime:
    return datetime.now(timezone.utc)


def code_sha256() -> str:
    return sha(b"".join(p.resolve().read_bytes().replace(b"\r\n", b"\n") for p in CODE_FILES))


# ------------------------------------------------------------------ network


def resolve(host: str) -> str:
    """The one address to connect to. One address that is not public refuses the whole name."""
    try:
        found = list(dict.fromkeys(i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)))
    except OSError:
        raise ReadStop("NETWORK_FAILED") from None
    if not found or not all(SB.public_address(a) for a in found):
        raise ReadStop("ADDRESS_REFUSED")
    return next((a for a in found if ":" not in a), found[0])


class _Pinned(http.client.HTTPSConnection):
    """TLS for the name of the host over a connection to the address that was checked; no second lookup can change it."""

    def __init__(self, host: str, address: str) -> None:
        super().__init__(host, 443, timeout=CONNECT_SECONDS, context=ssl.create_default_context())
        self._address = address

    def connect(self) -> None:
        self.sock = self._context.wrap_socket(socket.create_connection((self._address, 443), CONNECT_SECONDS), server_hostname=self.host)


def _retry_after(value: str | None, now: datetime) -> int:
    """The whole time that a host asks for, however long. Without a readable time one hour."""
    text = (value or "").strip()
    try:
        wait = int(text[-20:]) if re.fullmatch(r"0*\d{1,19}", text, re.A) else 10**19 if re.fullmatch(r"\d+", text, re.A) else int((parsedate_to_datetime(text) - now).total_seconds())
    except (TypeError, ValueError, OverflowError):
        wait = DENIED_WAIT
    return max(1, min(wait, int((END_OF_TIME - now).total_seconds())))


def request(url: str, host: str, seconds: float | None = None, **how) -> tuple[int, dict, bytes]:
    """One request with checked redirects. (status, lower-case headers, body); every other end is a ReadStop. The whole question
    ends after TOTAL_SECONDS, also when the name lookup, the connection or the headers hang: the work runs in a thread of its own.
    The end is final: after it no lookup, connection or request is admitted and no answer is taken. A lookup or connection that
    was admitted before may still finish, within its own limit; every open socket is cut before the caller goes on, so no request begins then."""
    seconds = TOTAL_SECONDS if seconds is None else seconds
    end, ended, done, live = time.monotonic() + seconds, threading.Event(), queue.SimpleQueue(), []

    def admit() -> None:
        # The event is asked last, after the work has put its socket into ``live``: so either this refuses or the end below finds that socket.
        if time.monotonic() >= end or ended.is_set():
            raise ReadStop("NETWORK_FAILED")

    def work() -> None:
        try:
            answer = _request(url, host, admit, live, **how)
            admit()
            done.put((True, answer))
        except BaseException as stop:  # noqa: BLE001 - it is raised again by the thread that waits
            done.put((False, stop))
    try:
        threading.Thread(target=work, daemon=True).start()
        good, value = done.get(timeout=seconds)
    except queue.Empty:
        raise ReadStop("NETWORK_FAILED") from None
    finally:  # also when the waiting itself is interrupted
        ended.set()
        for sock in live:
            try:
                socket.socket.shutdown(sock, socket.SHUT_RDWR)  # not the method of SSLSocket: it leaves TLS first, and a send in that moment would go out unencrypted
            except OSError:
                pass
    if good:
        return value
    raise value


def _request(url: str, host: str, admit, live: list, *, form: str, media: list[str], max_bytes: int, body: bytes | None = None, extra: dict | None = None) -> tuple[int, dict, bytes]:
    for _ in range(MAX_REDIRECTS + 1):
        if not (SB.allowed_url(url, host) and re.fullmatch(form, url.replace(f"{host}:443/", f"{host}/", 1), re.A)):
            raise ReadStop("REDIRECT_REFUSED")
        admit()
        connection = _Pinned(host, resolve(host))
        try:
            admit()
            connection.connect()
            live.append(connection.sock)  # the socket itself: http.client forgets it when the host announces its close, long before the body is read
            admit()
            parts = urlsplit(url)
            connection.request("GET" if body is None else "POST", parts.path + (f"?{parts.query}" if parts.query else ""), body, {
                "User-Agent": USER_AGENT, "Accept": ", ".join(media), "Accept-Encoding": "identity", "Connection": "close", **(extra or {})})
            answer = connection.getresponse()
            headers = {k.lower(): v for k, v in answer.getheaders()}
            if answer.status in (301, 302, 303, 307, 308) and body is None:
                url = urljoin(url, headers.get("location", ""))
                continue
            if answer.status in (429, 503):
                raise ReadStop("RATE_LIMITED", _retry_after(headers.get("retry-after"), _now()))
            if answer.status == 304:
                return 304, headers, b""
            if answer.status in (404, 410) and "retry-after" not in headers:
                raise ReadStop("NOT_FOUND")  # this address holds nothing; the host refused nobody
            if answer.status != 200 and (answer.status != 202 or body is None):
                raise ReadStop("HTTP_REFUSED", max(DENIED_WAIT, _retry_after(headers.get("retry-after"), _now())))
            kind = headers.get("content-type", "").partition(";")[0].strip().lower()
            if answer.status == 200 and (kind not in media or headers.get("content-encoding", "identity").lower() != "identity"):
                raise ReadStop("MEDIA_TYPE_REFUSED", DENIED_WAIT)
            data = bytearray()
            while chunk := answer.read1(65536):
                data += chunk
                if len(data) > max_bytes:
                    raise ReadStop("TOO_LARGE", DENIED_WAIT)
                admit()
            if not answer.chunked and answer.length != 0:  # fewer bytes than announced, or no way to know the end
                raise ReadStop("NETWORK_FAILED")
            return answer.status, headers, bytes(data)
        except (OSError, http.client.HTTPException, ValueError):
            raise ReadStop("NETWORK_FAILED") from None
        finally:
            connection.close()
    raise ReadStop("REDIRECT_REFUSED")


def _message(headers: dict, data: bytes, wanted: int) -> dict:
    """The JSON-RPC answer with this id, from a plain body or from an event stream."""
    try:
        texts = [data.decode("utf-8")]
        if headers.get("content-type", "").startswith("text/event-stream"):
            events = texts[0].replace("\r\n", "\n").split("\n\n")
            texts = ["\n".join(line[5:].removeprefix(" ") for line in e.split("\n") if line.startswith("data:")) for e in events]
        for text in filter(None, texts):
            value = json.loads(text)
            if type(value) is dict and value.get("id") == wanted and type(value.get("result")) is dict:
                return value
    except (ValueError, RecursionError):
        pass
    raise ReadStop("TOOL_DRIFT", DENIED_WAIT)


def tool_sha256(tool: dict) -> str:
    """What a pinned tool is: its name, the shape of its input and its promise to change nothing."""
    hints = tool["annotations"] if type(tool.get("annotations")) is dict else {}
    return sha(canonical({"name": tool.get("name"), "input": tool.get("inputSchema"), "read_only": hints.get("readOnlyHint"), "destructive": hints.get("destructiveHint")}))


def call_tool(c: dict, need: dict, send=None) -> bytes:
    """One session with one read-only tool. A tool that is not exactly the pinned one is not called.
    All its messages together are one question and share its time."""
    tool, session, end = c["tool"], {}, time.monotonic() + TOTAL_SECONDS

    def post(number: int | None, method: str, params: dict) -> tuple[dict, bytes]:
        body = {"jsonrpc": "2.0", "method": method, "params": params, **({} if number is None else {"id": number})}
        if (left := end - time.monotonic()) <= 0:
            raise ReadStop("NETWORK_FAILED")
        _status, headers, data = (send or request)(c["url"], c["host"], seconds=left, form=SB.address_form(c), media=c["media"], max_bytes=c["max_bytes"], body=canonical(body),
                                      extra={"Content-Type": "application/json", **session})
        return headers, data
    headers, data = post(1, "initialize", {"protocolVersion": tool["protocol"], "capabilities": {}, "clientInfo": {"name": "public-research-reader", "version": "1"}})
    if _message(headers, data, 1)["result"].get("protocolVersion") != tool["protocol"]:
        raise ReadStop("TOOL_DRIFT", DENIED_WAIT)
    session["MCP-Protocol-Version"] = tool["protocol"]
    if (name := headers.get("mcp-session-id")) and name.isascii() and name.isprintable() and len(name) <= 256:
        session["Mcp-Session-Id"] = name
    post(None, "notifications/initialized", {})
    listed = _message(*post(2, "tools/list", {}), 2)["result"].get("tools")
    exact = [t for t in listed if type(t) is dict and t.get("name") == tool["name"]] if type(listed) is list else []
    if len(exact) != 1 or tool_sha256(exact[0]) != tool["schema_sha256"]:
        raise ReadStop("TOOL_DRIFT", DENIED_WAIT)
    return canonical(_message(*post(3, "tools/call", {"name": tool["name"], "arguments": {tool["argument"]: need["params"]["words"]}}), 3))


# ------------------------------------------------------------------ store


def _load(path: Path, code: str) -> dict:
    try:
        value = json.loads(Path(path).read_bytes())
    except (OSError, ValueError, RecursionError):
        raise CycleStop(code) from None
    _require(type(value) is dict, code)
    return value


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f".{path.name}.{os.getpid()}")
    with open(draft, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(draft, path)


@contextmanager
def _locked(store: Path):
    """One reader at a time. The lock ends with the process, so a crash leaves nothing behind."""
    store.mkdir(parents=True, exist_ok=True)
    with open(store / "lock", "a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise CycleStop("STORE_BUSY") from None
        yield


def choices(path: Path | None) -> tuple[str, dict]:
    """(order, shares) that the research ledger recorded last; without the file the order of the catalog."""
    if path is None or not Path(path).exists():
        return SB.CATALOG_ORDER, {}
    value = _load(path, "CHOICES_INVALID")
    _require(value.get("schema_id") == CHOICES_SCHEMA and value.get("source_order") in (SB.CATALOG_ORDER, SB.OBSERVED_ORDER) and type(value.get("source_shares")) is dict
             and all(k in {c["source_id"] for c in SB.CARDS} and type(v) is float and 0 < v < 1 for k, v in value["source_shares"].items()), "CHOICES_INVALID")
    return value["source_order"], value["source_shares"]


def due(value: object, now: datetime, path: Path | None) -> tuple[list[dict], int]:
    """(needs due now, due ones left out) of the owner's standing list. DAILY: each run. WEEKLY: on Mondays. AFTER_FAILURE:
    while the research ledger names that failure as open. The rarer ones go first; the cutoff of each need is this moment."""
    rows = value.get("needs") if type(value) is dict and set(value) == {"schema_id", "needs"} and value["schema_id"] == STANDING_SCHEMA else None
    _require(type(rows) is list and 1 <= len(rows) <= MAX_STANDING, "NEED_INVALID")
    failures = _load(path, "CHOICES_INVALID").get("open_failures", []) if path is not None and Path(path).exists() else []
    groups: dict[str, list[dict]] = {"AFTER_FAILURE": [], "WEEKLY": [], "DAILY": []}
    for row in rows:
        _require(type(row) is dict and set(row) == {"when", "failure", "need"} and row["when"] in groups and (type(row["failure"]) is str) == (row["when"] == "AFTER_FAILURE")
                 and type(row["need"]) is dict and "cutoff" not in row["need"], "NEED_INVALID")
        need = SB.check_need({**row["need"], "cutoff": now.strftime(_UTC)})
        if row["when"] == "DAILY" or row["when"] == "WEEKLY" and now.weekday() == 0 or row["failure"] in failures:
            groups[row["when"]].append(need)
    names = [r["need"]["need_id"] for r in rows]
    _require(len(set(names)) == len(names), "NEED_INVALID")
    ready = [n for g in groups.values() for n in g]
    return ready[:MAX_NEEDS], len(ready[MAX_NEEDS:])


def patience(seconds: float):
    """A pause that the daily run may take before it asks the same source again, while it ends within its time."""
    end = time.monotonic() + seconds

    def pause(wanted: float) -> bool:
        if time.monotonic() + wanted > end:
            return False
        time.sleep(wanted)
        return True
    return pause


def _held(spot: Path, store: Path) -> dict | None:
    """The stored answer, or None when it is missing or damaged; then the source is asked again."""
    try:
        held = _load(spot, "CACHE_INVALID")
        SB.moment(held["received_at"])
        row = held["row"]
        raw = (store / "raw" / f"{row['raw_sha256']}.bin").read_bytes()
        whole = sha(raw) == row["raw_sha256"] and len(raw) == row["raw_bytes"] and SB.moment(row["first_seen_at"]) <= SB.moment(held["received_at"])
        return held if whole and set(row) == {"status", "media_type", "raw_sha256", "raw_bytes", "first_seen_at"} else None
    except (CycleStop, OSError, KeyError, TypeError, ValueError):
        return None


def _mark(path: Path, now: datetime) -> dict | None:
    """A waiting mark. A damaged one counts as a refusal of this moment, so it stops only its own source or host, for an hour."""
    if not path.exists():
        return None
    try:
        mark = _load(path, "CACHE_INVALID")
        SB.moment(mark["not_before"])
        if type(mark["last"]) is str:
            return mark
    except (CycleStop, KeyError, TypeError, ValueError):
        pass
    mark = {"not_before": (now + timedelta(seconds=DENIED_WAIT)).strftime(_UTC), "last": "HTTP_REFUSED"}
    _write(path, canonical(mark))
    return mark


def _first_seen(path: Path, now: str) -> str:
    """When these bytes came first; a damaged note is written again with this moment, which is never too early."""
    try:
        first = _load(path, "CACHE_INVALID")["first_seen_at"]
        SB.moment(first)
        return min(first, now)
    except (CycleStop, KeyError, TypeError, ValueError):
        _write(path, canonical({"first_seen_at": now}))
        return now


def _one(c: dict, need: dict, store: Path, clock, pause=None) -> dict:
    """One read of one card: from the store while it is fresh, else from the network when the source may be asked again."""
    url = SB.address(c, need)
    spot = store / "cache" / f"{hashlib.sha256((c['source_id'] + url + str(need['params'].get('words'))).encode()).hexdigest()}.json"
    pace, refused = store / "pace" / f"{c['source_id']}.json", store / "pace" / f"host-{c['host']}.json"  # a refusal counts for the whole host
    start, began = clock(), time.monotonic()
    held = _held(spot, store)
    row = {"source_id": c["source_id"], "url": url, "requested_at": start.strftime(_UTC), "status": None, "media_type": None, "raw_sha256": None, "raw_bytes": 0, "first_seen_at": None, "cache": "MISS"}

    def ended(outcome: str, **more) -> dict:
        return {**row, "received_at": max(clock(), start).strftime(_UTC), "elapsed_ms": int((time.monotonic() - began) * 1000), "outcome": outcome, **more}
    if held is not None and (start - SB.moment(held["received_at"])).total_seconds() <= min(need["max_age_seconds"], c["wait"] if c["perishable"] else need["max_age_seconds"]):
        return ended("OK", **{**held["row"], "requested_at": held["received_at"], "received_at": held["received_at"], "cache": "HIT"})
    marks = [_mark(p, start) for p in (pace, refused)]
    left = [0.0 if m is None else (SB.moment(m["not_before"]) - start).total_seconds() for m in marks]
    if max(left) > 0:  # only the own pause after a good answer may be waited out, never the mark of a refusal
        if left[1] > 0 or marks[0]["last"] not in ("OK", "NOT_MODIFIED", "NOT_FOUND") or pause is None or not pause(left[0]):
            return ended("QUOTA_WAIT")
        start = clock()
        row["requested_at"] = start.strftime(_UTC)
    wait, media, status = c["wait"], None, 200
    try:
        if c["method"] == "MCP":
            data, media = call_tool(c, need), "application/json"
        else:
            tag = {"If-None-Match": held["etag"]} if held and held.get("etag") else {}
            status, headers, data = request(url, c["host"], form=SB.address_form(c, url), media=c["media"], max_bytes=c["max_bytes"], extra=tag)
            media = headers.get("content-type", "").partition(";")[0].strip().lower() or None
            if status == 304:
                if not tag:
                    raise ReadStop("HTTP_REFUSED", DENIED_WAIT)  # an answer to a question that was not asked
                data, media = (store / "raw" / f"{held['row']['raw_sha256']}.bin").read_bytes(), held["row"]["media_type"]
        digest = sha(data)
        raw = store / "raw" / f"{digest}.bin"
        seen = store / "seen" / f"{digest}.json"
        done = ended("NOT_MODIFIED" if status == 304 else "OK", status=status, media_type=media, raw_sha256=digest, raw_bytes=len(data))
        if not raw.exists() or sha(raw.read_bytes()) != digest:
            _write(raw, data)
        done["first_seen_at"] = _first_seen(seen, done["received_at"])
        kept = {k: done[k] for k in ("status", "media_type", "raw_sha256", "raw_bytes", "first_seen_at")}
        etag = held.get("etag") if status == 304 else None if c["method"] == "MCP" else headers.get("etag")
        _write(spot, canonical({"received_at": done["received_at"], "row": kept, "etag": etag if etag and etag.isascii() and etag.isprintable() and len(etag) <= 200 else None}))
    except ReadStop as stop:
        done, wait, pace = ended(stop.outcome), max(wait, stop.wait), refused if stop.outcome in ("RATE_LIMITED", "HTTP_REFUSED") else pace
    _write(pace, canonical({"not_before": (clock() + timedelta(seconds=wait, microseconds=999999)).strftime(_UTC), "last": done["outcome"]}))
    return done


def read(need: dict, store: Path, order: str = SB.CATALOG_ORDER, shares: dict | None = None, clock=None, pause=None) -> dict:
    """Ask the chosen cards one after another until every field is settled or the budget of the need is used."""
    SB.check_need(need)
    shares, reads, raws, judged = shares or {}, [], {}, []
    for chosen in SB.select(need, shares, order)[:need["max_requests"]]:
        row = _one(SB.card(chosen["source_id"]), need, store, clock or _now, pause)
        if row["raw_sha256"] is not None:
            raws[row["raw_sha256"]] = (store / "raw" / f"{row['raw_sha256']}.bin").read_bytes()
        reads.append(row)
        judged = SB.build(need, order, shares, reads, raws, code_sha256())
        if SB.settled(need, judged["reads"]):
            break
    receipt = judged or SB.build(need, order, shares, reads, raws, code_sha256())
    _write(store / "receipts" / f"{receipt['receipt_id'].rpartition(':')[2]}.json", canonical(receipt))
    return receipt


def verify_receipt(path: Path, store: Path) -> dict:
    receipt = _load(path, "RECEIPT_INVALID")
    raws, reads = {}, receipt.get("reads")
    _require(type(reads) is list, "RECEIPT_INVALID")
    for r in reads:
        digest = r.get("raw_sha256") if type(r) is dict else None
        if digest is not None:
            _require(type(digest) is str and len(digest) == 64 and digest.isalnum(), "RECEIPT_INVALID")
            try:
                raws[digest] = (Path(store) / "raw" / f"{digest}.bin").read_bytes()
            except OSError:
                raise CycleStop("RAW_MISSING") from None
    SB.verify(receipt, raws)
    _require(Path(path).stem == receipt["receipt_id"].rpartition(":")[2], "RECEIPT_INVALID")
    return receipt


def summary(receipt: dict) -> dict:
    return {"receipt_id": receipt["receipt_id"], "known_since": receipt["known_since"], "fields": {f: v["state"] for f, v in receipt["fields"].items()},
            "reads": [{k: r[k] for k in ("source_id", "outcome", "content", "cache", "elapsed_ms", "raw_bytes")} for r in receipt["reads"]], "facts": receipt["facts"]}


def supply(receipt: dict, case_raw: bytes) -> bytes:
    """The case with the facts of one verified receipt beside the native ones of the role that asked. The native parser of the
    case decides whether the result is still a case; nobody approves or sends it here."""
    from tools.alpha import run_hermes_provider_specialists as OP
    case, need = OP.parse_real_case(case_raw), receipt["need"]
    _require("supplied" in case and need["role"] in case["supplied"], "ROLE_NOT_IN_CASE")
    _require(need["market_id"] in (None, case["question"]["market_id"]), "NEED_OF_ANOTHER_MARKET")
    _require(receipt["known_since"] <= case["question"]["source_cutoff"][:19] + "Z", "KNOWN_ONLY_AFTER_THE_CUTOFF_OF_THE_CASE")
    # A perishable value is as old as what it describes, every other one as its reading.
    since = [receipt["known_since"], *(v["published_at"] for f in receipt["fields"].values() for v in f["voices"] if v["published_at"] and SB.card(v["source_id"])["perishable"])]
    age = SB.moment(case["question"]["source_cutoff"][:19] + "Z") - SB.moment(min(since))
    _require(age.total_seconds() <= need["max_age_seconds"], "RECEIPT_TOO_OLD_FOR_THE_CASE")
    held = case["supplied"][need["role"]]
    _require(not {i["id"] for i in held} & {f["id"] for f in receipt["facts"]}, "FACT_ALREADY_SUPPLIED")
    case["supplied"][need["role"]] = [*held, *receipt["facts"]]
    raw = canonical(case)
    OP.parse_real_case(raw)
    return raw


def _code(stop: Exception) -> str:
    return str(stop) if type(stop) is CycleStop or type(stop).__name__ in ("CoopStop", "GroundingStop") else "IO_REFUSED" if isinstance(stop, OSError) else "INTERNAL_REFUSAL"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, flags in {"read": ("need", "store"), "cycle": ("needs", "store"), "verify": ("store",), "supply": ("receipt", "store", "case", "out"), "cards": ()}.items():
        command = sub.add_parser(name)
        for flag in flags:
            command.add_argument(f"--{flag}", type=Path, required=True)
        if name in ("read", "cycle"):
            command.add_argument("--choices", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "cards":
            result = {"status": "LISTED", "catalog_sha256": SB.CATALOG_SHA256, "not_admitted": SB.NOT_ADMITTED,
                      "cards": [{k: c[k] for k in ("source_id", "origin", "topic", "method", "rights")} for c in SB.CARDS]}
        elif args.command in ("read", "cycle"):
            needs, left = ([_load(args.need, "NEED_INVALID")], 0) if args.command == "read" else due(_load(args.needs, "NEED_INVALID"), _now(), args.choices)
            order, shares = choices(args.choices)
            pause, end, done = patience(CYCLE_PATIENCE) if args.command == "cycle" else None, time.monotonic() + CYCLE_PATIENCE, []
            refused = []
            with _locked(args.store):
                for n in needs:
                    if time.monotonic() > end:
                        left += 1
                        continue
                    try:
                        done.append(read(SB.check_need(n), args.store, order, shares, pause=pause))
                    except Exception as stop:  # noqa: BLE001 - one need that cannot be read never takes the others with it
                        if args.command == "read":
                            raise
                        refused.append(_code(stop))
            every = all(v["state"] in (*SB.DELIVERED, "LISTED") for r in done for v in r["fields"].values())
            result = {"status": "SETTLED" if every and not refused else "GAPS_LEFT", "left_for_later": left, "refused": refused, "receipts": [summary(r) for r in done]}
        elif args.command == "verify":
            found = [verify_receipt(p, args.store) for p in sorted((args.store / "receipts").glob("*.json"))]
            result = {"status": "VERIFIED", "receipts": len(found)}
        else:
            data = supply(verify_receipt(args.receipt, args.store), args.case.read_bytes())
            with open(args.out, "xb") as handle:
                handle.write(data)
            result = {"status": "CASE_WRITTEN", "sha256": sha(data)}
        # An open question is an honest answer and no failure of the unit; a run in which no need could be read at all is one.
        code = int(bool(result.get("refused")) and not result["receipts"])
    except Exception as stop:  # noqa: BLE001 - closed codes only; no text of a source or path is echoed
        result, code = {"status": "REFUSED", "code": _code(stop)}, 1
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
