"""V2 prospective campaign command: source contract, admission, bounded capture, finalized payout, whole rehearsal.

Every byte is synthetic, every clock is fixed and no socket can open."""
from __future__ import annotations

import asyncio
from contextlib import nullcontext
import copy
import io
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import json
import os
import socket
import sys
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.data_layer import test_v2_prospective_campaign as T
from tests.tools.alpha import test_near_term_market_screener as S
from tools.alpha import run_v2_forecast_bridge as B
from tools.alpha import run_v2_prospective_campaign as R

C, N, PS, NS = R.C, R.N, R.PS, R.NS
START = N.timestamp(T.at(0))
SCOPES = ("DISCOVERY", "CAPTURE", "CHANNEL", "SETTLEMENT", "STUDY")
END = 2**256


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    # asyncio needs its own local wake-up pair, so the name lookup and the outgoing connection are closed instead.
    for name in ("getaddrinfo", "create_connection"):
        monkeypatch.setattr(socket, name, lambda *a, **k: pytest.fail("network"))


# ------------------------------------------------------------------ a pure keccak-256, only to check the pinned constants


def keccak(data: bytes) -> str:
    mask = (1 << 64) - 1

    def rol(x: int, n: int) -> int:
        return ((x << n % 64) | (x >> (64 - n % 64))) & mask if n % 64 else x
    block = bytearray(data) + b"\x01"
    block += bytes(-len(block) % 136)
    block[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for begin in range(0, len(block), 136):
        for j in range(17):
            a[j % 5][j // 5] ^= int.from_bytes(block[begin + 8 * j:begin + 8 * j + 8], "little")
        r = 1
        for _ in range(24):
            c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
            d = [c[(x - 1) % 5] ^ rol(c[(x + 1) % 5], 1) for x in range(5)]
            a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
            x, y, current = 1, 0, a[1][0]
            for t in range(24):
                x, y = y, (2 * x + 3 * y) % 5
                current, a[x][y] = a[x][y], rol(current, (t + 1) * (t + 2) // 2)
            for y in range(5):
                row = [a[x][y] for x in range(5)]
                for x in range(5):
                    a[x][y] = row[x] ^ ((~row[(x + 1) % 5]) & row[(x + 2) % 5] & mask)
            for j in range(7):
                r = ((r << 1) ^ ((r >> 7) * 0x71)) % 256
                if r & 2:
                    a[0][0] ^= 1 << ((1 << j) - 1)
    return b"".join(a[j % 5][j // 5].to_bytes(8, "little") for j in range(4)).hex()


# ------------------------------------------------------------------ one synthetic venue, chain and state root


def word(value: int) -> str:
    return "0x" + format(value % END, "064x")


def vector(*weights: int) -> str:
    return "0x" + "".join(format(v, "064x") for v in (32, len(weights), *weights))


def market(i: int, end: float, *, event: int | None = None, **changes) -> dict:
    """One Gamma row with the real structured V2 identity; ``end`` is seconds after START."""
    positions = C.binary_positions(T.condition(i))
    return S.v2_market(i, **{"conditionId": T.condition(i), "positionIds": positions, "clobTokenIds": json.dumps(positions), "outcomes": '["Reds","Blues"]',
                             "endDate": T.at(end), "question": f"Who wins {i}?", "description": f"Resolves on the official result of {i}.",
                             "resolutionSource": "https://example.test/result", "events": [{"id": str(event or i)}], **changes})


class Chain:
    """Two seconds per block. Payout ``events`` are (condition, weights, time, log index)."""

    def __init__(self, world):
        self.world, self.events, self.tweak, self.calls = world, [], None, []

    def number(self, ns: int) -> int:
        return (ns - START) // (2 * NS) + 60_000

    def header(self, number: int) -> dict:
        return {"number": hex(number), "hash": word(10**9 + number), "timestamp": hex(START // NS + 2 * (number - 60_000))}

    def log(self, event: tuple) -> dict:
        condition, weights, when, index = event
        number = self.number(when)
        return {"address": C.BINARY_MODULE, "topics": [C.RESOLVED_TOPIC, condition], "data": vector(*weights), "removed": False, "blockNumber": hex(number),
                "blockHash": word(10**9 + number), "transactionHash": word(int(condition, 16) * 7 + number), "logIndex": hex(index)}

    def answer(self, method: str, params: list) -> object:
        self.calls.append((method, params))
        found = self._answer(method, params)
        return self.tweak(method, params, found) if self.tweak else found

    def _answer(self, method: str, params: list) -> object:
        finalized = self.number(self.world.ns - 60 * NS)
        if method == "eth_chainId":
            return "0x89"
        if method == "eth_getBlockByNumber":
            return self.header(finalized if params[0] == "finalized" else int(params[0], 16))
        if method == "eth_getStorageAt":
            return C._address_word({C.POSITION_MANAGER: C.POSITION_MANAGER_IMPL, C.BINARY_MODULE: C.BINARY_MODULE_IMPL}[params[0]])
        if method == "eth_getLogs":
            low, high = int(params[0]["fromBlock"], 16), int(params[0]["toBlock"], 16)
            return [self.log(e) for e in self.events if e[0] in params[0]["topics"][1] and low <= self.number(e[2]) <= high]
        if method == "eth_getTransactionReceipt":
            log = next(x for x in map(self.log, self.events) if x["transactionHash"] == params[0])
            return {"transactionHash": params[0], "status": "0x1", "blockHash": log["blockHash"], "blockNumber": log["blockNumber"], "logs": [log]}
        data, block = params[0]["data"], int(params[1], 16)
        signature, argument = next(k for k, v in C.SELECTORS.items() if v == data[:10]), data[10:]
        if signature in ("hasResult(bytes31)", "getResult(bytes31)"):
            known = [e for e in self.events if e[0] == "0x" + argument and self.number(e[2]) <= block]
            return word(bool(known)) if signature.startswith("has") else vector(*known[0][1])
        return {"moduleById(uint256)": C._address_word(C.BINARY_MODULE), "moduleId()": word(1), "RESOLUTION_CHAIN()": word(0),
                "POSITION_MANAGER()": C._address_word(C.POSITION_MANAGER)}[signature]


class Socket:
    """One scripted connection: each frame is bytes, or an exception to raise; afterwards silence."""

    def __init__(self, world, script):
        self.world, self.script, self.sent = world, list(script), []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def send(self, message):
        self.sent.append(message)

    async def recv(self):
        self.world.tick(1)
        if not self.script:
            raise asyncio.TimeoutError
        item = self.script.pop(0)
        item = item(self.world) if callable(item) else item
        if isinstance(item, BaseException):
            raise item
        return item


def second_right(right: dict, **changes) -> dict:
    """The owner's per-source row of the second version."""
    return {**right, "host": C.SOURCES[right["source"]], "use": C.SOURCE_USE[right["source"]], "locality": C.LOCALITY, "terms_sha256": "7" * 64,
            "retain_until": "2027-03-01T00:00:00Z", **changes}


class World:
    """One campaign in one private root, with its own clock, venue, chain and typed digests."""

    def __init__(self, tmp_path, monkeypatch, *, seconds: float = -3600, budgets: dict | None = None, policy: dict | None = None, protocol=T.protocol_v2,
                 **plan):
        self.dir = tmp_path / f"world-{len(list(tmp_path.iterdir()))}"
        self.dir.mkdir()
        self.root, self.ns, self.mono = self.dir / "state", START + int(seconds * NS), 0.0
        self.pages, self.change, self.response, self.pace = [[]], (lambda b, n: b), None, 0.5
        self.urls, self.connections, self.typed, self.chain, self.script = [], [], None, Chain(self), []
        chosen = budgets or C.operation_plan(223, 1, 1, "0.5")["budgets"]
        sources = sorted({s for scope in chosen for s in C.SCOPE_SOURCES[scope]})
        native = plan.pop("native", {})
        self.protocol = protocol(policy, **native) if policy else T.protocol(**native)
        self.plan = {"schema_id": C.PLAN_SCHEMA, "campaign_id": "fixture-campaign", "release": T.RELEASE, "evidence_origin": PS.FIXTURE,
                     "source_contract_sha256": C.SOURCE_CONTRACT_SHA256, "purpose": C.PURPOSE, "budgets": chosen, "limits": self.protocol["limits"],
                     "egress": {"control": "fixture network policy", "hosts": sorted(C.SOURCES[s] for s in sources)},
                     "rights": [{"source": s, "purpose": C.PURPOSE, "basis_sha256": "9" * 64, "automated_access": True, "private_retention": True,
                                 "redistribution": False, "reviewed_at": "2026-12-19T00:00:00Z", "valid_until": "2027-01-19T00:00:00Z"} for s in sources],
                     "starts_at": "2026-12-19T00:00:00Z", "ends_at": "2026-12-26T00:00:00Z", **plan}
        if policy:
            self.plan.update(schema_id=C.PLAN_SCHEMA_V2, fee_policy=policy, rights=[second_right(r) for r in self.plan["rights"]])
        self.ports = R.Ports(read=self.read, post=self.post, connect=self.connect, clock_ns=lambda: self.ns, monotonic=lambda: self.mono)
        monkeypatch.setattr(R, "_release", lambda: self.plan["release"])
        if os.name == "nt":  # the native lock is POSIX only; the Linux run uses the real one
            monkeypatch.setattr(R, "_hold", lambda root: nullcontext())
        self.monkeypatch = monkeypatch

    # -- clock and transports

    def at(self, seconds: float) -> "World":
        self.ns = START + int(seconds * NS)
        return self

    def tick(self, seconds: float) -> None:
        self.ns += int(seconds * NS)
        self.mono += seconds

    def read(self, url: str, timeout: float, maximum: int) -> tuple:
        assert 0 < timeout <= 15 and maximum == 2 * C.MIB
        self.urls.append(url)
        self.tick(self.pace)
        override = self.response(url, len(self.urls)) if self.response else None
        if override is not None:
            return override
        if "/markets?" in url:
            i = int(url.split("offset=")[1]) // 100
            value = self.pages[i] if i < len(self.pages) else []
        else:
            position = url.split("token_id=")[1]
            one = next(m for page in self.pages for m in page if position in m["positionIds"])
            value = self.change(S.v2_book(one, position, timestamp=str(self.ns // 10**6)), len(self.urls))
        return "HTTP_2XX", value if type(value) is bytes else json.dumps(value).encode()

    def post(self, url: str, data: bytes, timeout: float, maximum: int) -> tuple:
        assert url == R.RPC_URL and 0 < timeout <= 15 and maximum == 2 * C.MIB
        self.tick(0.05)
        asked = json.loads(data)
        return "HTTP_2XX", json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": self.chain.answer(asked["method"], asked["params"])}).encode()

    def connect(self, url: str, size: int) -> Socket:
        assert url == R.WS.MARKET_WS_URL and size == R.FRAME_BYTES
        self.connections.append(Socket(self, self.script))
        return self.connections[-1]

    # -- owner files and commands

    def file(self, value: object) -> object:
        path = self.dir / f"input-{len(list(self.dir.iterdir()))}.json"
        path.write_bytes(json.dumps(value).encode())
        return path

    def record(self, scope: str, plan_raw: bytes, **changes) -> dict:
        plan = json.loads(plan_raw)
        return {"schema_id": C.APPROVAL_SCHEMA, "record_id": f"fixture-{scope.lower()}", "approver": "fixture owner", "scope": scope,
                "plan_sha256": N.digest(plan_raw), "subject_sha256": PS.digest(self.protocol) if scope == "STUDY" else None, "release": plan["release"],
                "sources": C.SCOPE_SOURCES[scope], "rights_sha256": PS.digest(C.rights_of(plan, scope)), "budget": plan["budgets"][scope],
                "state_root": str(self.root), "purpose": plan["purpose"], "valid_from": "2026-12-19T00:00:00Z", "valid_until": "2027-01-10T00:00:00Z",
                "cost_ceiling_usd": 0, **changes}

    def admit(self, *scopes: str, typed: str | None = None, plan: dict | None = None, ports=None, **changes) -> dict:
        path = self.file(plan or self.plan)
        for scope in scopes:
            approval = self.file(self.record(scope, path.read_bytes(), **changes))
            self.monkeypatch.setattr(R, "_typed_digest", lambda: N.digest(approval.read_bytes()) if typed is None else typed)
            result = R.admit(self.root, path, approval, ports or self.ports)
        return result

    def chunk(self, **kwargs) -> dict:
        return R.chunk(self.root, kwargs.get("ports", self.ports), kwargs.get("allow", True))

    def channel(self, number: int, *script) -> dict:
        self.script = list(script)
        return R.channel(self.root, number, self.ports, True)

    def reserve(self) -> dict:
        return R.reserve(self.root, self.ports, True)

    def decide(self) -> dict:
        return R.decide(self.root, self.ports, True)

    def settle(self, development: bool = False) -> dict:
        return R.settle(self.root, development, self.ports, True)

    def study(self, step: str, value: object = None) -> dict:
        return R.study(self.root, step, None if value is None else self.file(value), self.ports)

    def manifest(self, folder: str, ordinal: int = 1) -> dict:
        return json.loads((self.root / folder / f"{ordinal:04d}/manifest.json").read_bytes())

    def states(self, ordinal: int = 1) -> dict:
        return {m["market_id"]: m["state"] for m in self.manifest("chunks", ordinal)["core"]["markets"]}

    def verify(self) -> dict:
        before = (len(self.urls), len(self.chain.calls))
        found = R.verify(self.root)
        assert (len(self.urls), len(self.chain.calls)) == before and found["network_attempts"] == 0
        return found


def refuses(code: str, call, *args, **kwargs) -> None:
    with pytest.raises(PS.StudyStop, match=f"^{code}$"):
        call(*args, **kwargs)


def books_of(world: World) -> int:
    return sum("/book?" in u for u in world.urls)


# ------------------------------------------------------------------ R001


def test_v2_campaign_source_contract(capsys):
    assert keccak(b"") == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"  # the published empty-input digest
    for signature, selector in C.SELECTORS.items():
        assert "0x" + keccak(signature.encode())[:8] == selector
    assert "0x" + keccak(C.SOURCE_CONTRACT["interface"]["event"].encode()) == C.RESOLVED_TOPIC
    assert hex(int(keccak(b"eip1967.proxy.implementation"), 16) - 1) == C.IMPLEMENTATION_SLOT

    contract = C.SOURCE_CONTRACT
    assert len(contract["upstream"]["commit"]) == 40 and contract["upstream"]["use"] == "REFERENCE_FACTS_ONLY_NO_CODE_COPIED"
    assert contract["chain"]["chain_id"] == 137 and contract["result"]["denominator"] == 1_000_000
    addresses = [contract["deployment"][m][k] for m in ("position_manager", "binary_module") for k in ("proxy", "implementation")]
    assert len(set(addresses)) == 4 and all(len(a) == 42 and a == a.lower() for a in addresses)
    assert C.SOURCE_CONTRACT_SHA256 == PS.digest(contract)
    # Read methods only; nothing that signs, sends or touches an account exists, even by name.
    assert set(C.RPC_METHODS) == {"eth_chainId", "eth_getBlockByNumber", "eth_getStorageAt", "eth_call", "eth_getLogs", "eth_getTransactionReceipt"}
    for method in ("eth_sendRawTransaction", "eth_sign", "eth_accounts", "eth_sendTransaction"):
        refuses("RPC_METHOD_REFUSED", R.rpc_bytes, {"method": method, "params": []}, 1)
    assert R.RPC_URL.split("/")[2] == C.SOURCES["POLYGON_RPC"] and R.WS.MARKET_WS_URL.split("/")[2] == C.SOURCES["MARKET_CHANNEL"]

    # The dated fee review is the screener's own and cannot extend itself.
    assert (N.timestamp(C.FEE_FROM), N.timestamp(C.FEE_UNTIL)) == (N.V2_FEE_FROM, N.V2_FEE_EXPIRY)
    assert contract["fees"] == {**contract["fees"], "until": "2026-12-26T00:00:00Z", "automatic_extension": False, "midpoint": "BOUNDED_NOT_EXACT"}
    # Four facts, kept apart; published source plus passing tests is neither permission nor runtime evidence.
    assert C.contract_states(False, False) == {"software": "VERIFIED_BY_FIXTURES_ONLY", "source_contract": "VERIFIED_AGAINST_PUBLISHED_SOURCE",
                                               "access_and_retention": "UNRESOLVED_NO_REQUEST", "runtime_evidence": "ABSENT"}
    assert C.contract_states(True, False)["runtime_evidence"] == "ABSENT"
    assert all("does_not_cover" in a and "forecasts" in a["does_not_cover"] for a in contract["alternatives"])

    # Only the pinned hosts resolve, on port 443.
    rule = R.egress_rule(["clob.polymarket.com"])
    rule("socket.getaddrinfo", ("clob.polymarket.com", 443, 0, 1, 0))
    rule("socket.connect", (None, ("192.0.2.1", 443)))
    for event, args in (("socket.getaddrinfo", ("example.test", 443, 0, 1, 0)), ("socket.connect", (None, ("192.0.2.1", 80)))):
        with pytest.raises(PermissionError, match="^EGRESS_REFUSED$"):
            rule(event, args)
    refuses("HOST_REFUSED", R._post, "https://example.test/", b"{}", 1, 1)

    # The command is default-off and says nothing about its input.
    for argv, reason in ((["chunk", "--root", "x"], "NETWORK_NOT_ENABLED"), (["settle", "--root", "x"], "NETWORK_NOT_ENABLED"),
                         (["channel", "--root", "x", "--chunk", "1"], "NETWORK_NOT_ENABLED"), (["verify"], "USAGE"), (["admit", "--root", "x"], "USAGE"),
                         (["verify", "--root", "relative/private-name"], "INPUT_REFUSED"), (["order"], "INPUT_REFUSED"), ([], "INPUT_REFUSED")):
        assert R.main(argv) == 1
        assert json.loads(capsys.readouterr().out) == {"status": "REFUSED", "reason": reason}


# ------------------------------------------------------------------ R002


def test_v2_campaign_admission_and_custody(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch)

    # The plan: closed fields, own source contract, resolved rights, named hosts, no ceiling above the software's.
    def plan_refuses(code: str, change) -> None:
        value = copy.deepcopy(world.plan)
        change(value)
        refuses(code, C.validate_plan, value)
    plan_refuses("PLAN_INVALID", lambda p: p.update(extra=1))
    plan_refuses("PLAN_INVALID", lambda p: p.update(purpose="TRADING"))
    plan_refuses("PLAN_INVALID", lambda p: p.update(evidence_origin="REAL"))
    plan_refuses("SOURCE_CONTRACT_MISMATCH", lambda p: p.update(source_contract_sha256="0" * 64))
    plan_refuses("EGRESS_INVALID", lambda p: p["egress"]["hosts"].append("example.test"))
    plan_refuses("RIGHTS_UNRESOLVED", lambda p: p["rights"].pop())
    for key, value, code in (("automated_access", False, "RIGHTS_UNRESOLVED"), ("automated_access", "ambiguous", "RIGHTS_UNRESOLVED"),
                             ("private_retention", None, "RIGHTS_UNRESOLVED"), ("redistribution", True, "RAW_SHARING_REFUSED"),
                             ("basis_sha256", "", "RIGHTS_UNRESOLVED"), ("valid_until", "2026-12-18T00:00:00Z", "RIGHTS_UNRESOLVED")):
        plan_refuses(code, lambda p: p["rights"][0].update({key: value}))
    for scope, key, value in (("DISCOVERY", "requests", 21), ("CAPTURE", "requests", 65), ("CAPTURE", "seconds", 241), ("CAPTURE", "bytes", 64 * C.MIB),
                              ("SETTLEMENT", "requests", 321), ("CHANNEL", "requests", 2), ("STUDY", "requests", 1)):
        plan_refuses("BUDGET_ABOVE_CEILING", lambda p: p["budgets"][scope]["per_operation"].update({key: value}))
    plan_refuses("BUDGET_INVALID", lambda p: p["budgets"]["CAPTURE"].update(requests=10**6))

    # One owner record per scope, every shared field equal, the digest typed by a person.
    for code, changes in (("APPROVAL_MISMATCH", {"plan_sha256": "0" * 64}), ("APPROVAL_MISMATCH", {"rights_sha256": "0" * 64}),
                          ("APPROVAL_MISMATCH", {"release": "f" * 40}), ("APPROVAL_MISMATCH", {"sources": ["CLOB_BOOK"]}),
                          ("APPROVAL_MISMATCH", {"state_root": str(tmp_path)}), ("APPROVAL_MISMATCH", {"budget": {}}),
                          ("PAID_SOURCE_REFUSED", {"cost_ceiling_usd": 1}), ("PAID_SOURCE_REFUSED", {"cost_ceiling_usd": False}),
                          ("APPROVAL_INVALID", {"schema_id": PS.APPROVAL_SCHEMA}), ("APPROVAL_INVALID", {"schema_id": "s10-v2-priority-approval-v1"}),
                          ("APPROVAL_INVALID", {"subject_sha256": "0" * 64}), ("APPROVAL_DIGEST_MISMATCH", {"typed": "0" * 64}),
                          ("APPROVAL_DIGEST_MISMATCH", {"typed": ""}), ("GRANT_EXPIRED", {"valid_until": "2026-12-19T01:00:00Z"}),
                          ("GRANT_NOT_OPEN", {"valid_from": "2026-12-25T00:00:00Z"})):
        refuses(code, world.admit, "DISCOVERY", **changes)
    refuses("APPROVAL_INVALID", world.admit, "STUDY", subject_sha256=None)
    refuses("MIXED_EVIDENCE_ORIGIN", world.admit, "DISCOVERY", ports=R.Ports())  # a fixture plan never meets the real transport
    refuses("MIXED_EVIDENCE_ORIGIN", world.admit, "DISCOVERY", plan={**world.plan, "evidence_origin": PS.CAPTURED})  # nor the other way round
    refuses("RELEASE_MISMATCH", world.admit, "DISCOVERY", plan={**world.plan, "release": "f" * 40})
    assert not (world.root / "plan.json").exists() and not (world.root / "approvals").exists()
    # No code path writes an owner record: the command copies the given bytes or stops.
    refuses("OPERATOR_TERMINAL_REQUIRED", _typed_from_pipe, monkeypatch)

    world.pages = [[market(i, 3600) for i in range(1, 4)]]
    refuses("NETWORK_NOT_ENABLED", world.chunk, allow=False)
    world.admit("DISCOVERY")
    refuses("SCOPE_ALREADY_ADMITTED", world.admit, "DISCOVERY")
    refuses("SCOPE_NOT_ADMITTED", world.chunk)  # discovery alone never requests a price
    refuses("PLAN_CHANGED", world.admit, "CAPTURE", plan={**world.plan, "campaign_id": "another"})
    refuses("APPROVAL_REUSED", world.admit, "CAPTURE", record_id="fixture-discovery")
    world.admit("CAPTURE", "CHANNEL", "SETTLEMENT", "STUDY")
    refuses("MIXED_EVIDENCE_ORIGIN", world.chunk, ports=R.Ports())
    monkeypatch.setattr(R, "_release", lambda: "f" * 40)
    refuses("RELEASE_MISMATCH", world.chunk)
    refuses("RELEASE_MISMATCH", world.study, "enrol")
    monkeypatch.setattr(R, "_release", lambda: T.RELEASE)
    (world.root / "KILL").touch()
    refuses("KILL", world.chunk)
    (world.root / "KILL").unlink()
    assert world.urls == [] and not (world.root / "markers").exists()

    # The marker is durable before the first request and is never given back, whatever fails later.
    def crash(url, number):
        assert (world.root / "markers/00001.json").exists() and (world.root / "chunks/0001/request-001.json").exists()
        raise KeyboardInterrupt
    world.response = crash
    with pytest.raises(KeyboardInterrupt):
        world.chunk()
    assert len(world.urls) == 1
    world.response = None
    assert world.chunk()["ordinal"] == 2
    found = world.verify()
    assert (found["operations"], found["uncertain"], found["report"]) == ({"CHUNK": 2}, 1, None)
    assert (found["source_origin_proven"], found["trusted_time_proven"]) == (False, False)
    assert (found["contract_states"]["runtime_evidence"], found["contract_states"]["access_and_retention"]) == ("ABSENT", "UNRESOLVED_NO_REQUEST")

    # Stops inside one operation, checked before every request and reproduced by the offline reader.
    def stopped(reason: str, response=None, **kwargs) -> World:
        one = World(tmp_path, monkeypatch, **kwargs)
        one.pages = [[market(i, kwargs.get("seconds", -3600) + 7000) for i in range(1, 4)]]
        one.admit("DISCOVERY", "CAPTURE")
        one.response = response and (lambda url, n: response(one, url, n))
        assert one.chunk()["stop_reason"] == reason
        assert one.verify()["operations"] == {"CHUNK": 1}
        return one

    def kill(one, url, n):
        if n == 3:
            (one.root / "KILL").touch()

    def slow(one, url, n):
        one.tick(14)
        one.mono += 100
    killed = stopped("KILL", kill)
    assert len(killed.urls) == 3 and killed.states() == {"1": "USABLE", "2": "NOT_OBSERVED", "3": "NOT_OBSERVED"}
    stopped(N.READ_DEADLINE, slow)  # a body that arrives after its own deadline is never used
    late = World(tmp_path, monkeypatch)
    late.pages = [[market(i, 3400) for i in range(1, 4)]]
    late.admit("DISCOVERY", "CAPTURE")
    readings = iter([0, 1, 2, *[240] * 99])  # the page answers in time; the ceiling passes before the first book request
    assert late.chunk(ports=replace(late.ports, monotonic=lambda: next(readings)))["stop_reason"] == "DEADLINE" and books_of(late) == 0
    late.verify()
    assert len(stopped("REQUEST_BUDGET", budgets=tight(capture=3)).urls) == 4
    heavy = stopped("BYTE_BUDGET", budgets=tight(capture_bytes=3 * C.MIB), response=lambda one, url, n: padded(one, url))
    assert len(heavy.urls) == 2 and heavy.manifest("chunks")["used"]["CAPTURE"]["bytes"] < 3 * C.MIB
    expiring = stopped("EXPIRY", lambda one, url, n: one.tick(1), seconds=6 * 86400 - 3)  # the dated fee policy ends at day six
    assert expiring.ns >= N.V2_FEE_EXPIRY
    refuses("GRANT_EXPIRED", expiring.chunk)
    # The whole grant is finite: the last allowed operation, then nothing.
    finite = World(tmp_path, monkeypatch, budgets=tight(operations=1))
    finite.pages = [[]]
    finite.admit("DISCOVERY", "CAPTURE")
    finite.chunk()
    refuses("BUDGET_EXHAUSTED", finite.chunk)

    # Any change of any retained byte or relation is found offline.
    def rewrite(path, change) -> None:
        value = json.loads(path.read_bytes())
        change(value)
        path.write_bytes(N.canonical(value) + b"\n")
    folder = killed.root / "chunks/0001"
    for name, change in (("plan.json", lambda v: v.update(campaign_id="other")), ("approvals/CAPTURE.json", lambda v: v.update(approver="someone else")),
                         ("admissions/CAPTURE.json", lambda v: v.update(at="2026-12-19T22:00:00Z")), ("markers/00001.json", lambda v: v.update(ordinal=2)),
                         ("markers/00001.json", lambda v: v["reserved"]["CAPTURE"].update(requests=1)),
                         ("chunks/0001/started.json", lambda v: v["facts"].update(excluded_groups=["event:2"])),
                         ("chunks/0001/receipt-002.json", lambda v: v.update(received_utc="2026-12-19T23:59:59Z")),
                         ("chunks/0001/receipt-002.json", lambda v: v.update(url=v["url"][:-1] + "9")),
                         ("chunks/0001/selection.json", lambda v: v["selected"].reverse()),
                         ("chunks/0001/manifest.json", lambda v: v["core"]["markets"][0]["row"].update(labels=["Blues", "Reds"])),
                         ("chunks/0001/manifest.json", lambda v: v["external_stop"].update(reason="DEADLINE")),
                         ("chunks/0001/manifest.json", lambda v: v.update(evidence_origin=PS.CAPTURED)),
                         ("chunks/0001/manifest.json", lambda v: v["used"]["CAPTURE"].update(requests=1))):
        path = killed.root / name
        kept = path.read_bytes()
        rewrite(path, change)
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(killed.root)
        path.write_bytes(kept)
    raw = folder / "raw-002.bin"
    raw.write_bytes(raw.read_bytes().replace(b"0.50", b"0.51"))
    with pytest.raises((PS.StudyStop, ValueError)):
        R.verify(killed.root)
    raw.write_bytes(raw.read_bytes().replace(b"0.51", b"0.50"))
    killed.verify()
    for extra in (folder / "note.txt", killed.root / "markers/00003.json", killed.root / "chunks/0002"):
        extra.mkdir() if extra.suffix == "" else extra.write_bytes(b"{}\n")
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(killed.root)
        extra.rmdir() if extra.is_dir() else extra.unlink()
    killed.verify()


def _typed_from_pipe(monkeypatch) -> None:
    from tools.alpha import run_operational_completion as OC
    monkeypatch.setattr(sys, "stdin", io.StringIO("0" * 64))
    OC._typed_digest()


def padded(world: World, url: str) -> tuple | None:
    """A valid book of about 1.9 MiB."""
    if "/book?" not in url:
        return None
    position = url.split("token_id=")[1]
    one = next(m for page in world.pages for m in page if position in m["positionIds"])
    return "HTTP_2XX", json.dumps(S.v2_book(one, position, timestamp=str(world.ns // 10**6))).encode() + b" " * (19 * C.MIB // 10)


def tight(*, operations: int = 1, capture: int = 64, capture_bytes: int = 40 * C.MIB, seconds: int = 240) -> dict:
    out = {}
    for scope, requests, size in (("DISCOVERY", 20, 24 * C.MIB), ("CAPTURE", capture, capture_bytes)):
        each = {"requests": requests, "bytes": size, "seconds": seconds}
        out[scope] = {"operations": operations, **{k: v * operations for k, v in each.items()}, "per_operation": each}
    return out


# ------------------------------------------------------------------ R003


def frame(**fields) -> object:
    return lambda world: json.dumps({"timestamp": str(world.ns // 10**6), **fields}).encode()


def test_v2_campaign_scaled_capture(tmp_path, monkeypatch):
    def world_with(rows, *, pages=None, **kwargs) -> World:
        world = World(tmp_path, monkeypatch, **kwargs)
        world.pages = pages or [rows]
        world.admit("DISCOVERY", "CAPTURE", "CHANNEL")
        return world

    # One frozen order: cutoff, then numeric market id; one market per event; every other row under exactly one reason.
    rows = [market(9, 2500), market(10, 2500), market(2, 2600, event=10), market(3, 3000), market(4, 2400, description=""), market(5, 2400, events=[]),
            market(6, 2400, negRisk=True), market(7, 2400, closed=True), market(8, -3500), market(11, 9000),
            market(12, 2400, positionIds=["1014", "1015"], clobTokenIds='["1014","1015"]'), market(13, 2400, positionIds=C.binary_positions(T.condition(13))[::-1])]
    world = world_with(rows)
    result = world.chunk()
    selection = json.loads((world.root / "chunks/0001/selection.json").read_bytes())
    assert [(s["market_id"], s["event_group"]) for s in selection["selected"]] == [("9", "event:9"), ("10", "event:10"), ("3", "event:3")]
    assert result["unselected"] == {**dict.fromkeys(R.UNSELECTED, 0), "INELIGIBLE": result["unselected"]["INELIGIBLE"], "ID_LAYOUT_UNSUPPORTED": 2,
                                    "EVENT_IDENTITY_AMBIGUOUS": 1, "RULE_TEXT_MISSING": 1, "LEAD_TOO_SHORT": 1, "EVENT_GROUP_REPEATED": 1}
    assert sum(result["unselected"].values()) + 3 == len(rows) and result["pagination_complete"] and result["counts"] == {"USABLE": 3}
    assert selection["external_universe_completeness"] == "UNPROVEN"
    # The decision instant is the arrival of the second book; labels and position order are the source's own.
    one = world.manifest("chunks")["core"]["markets"][0]["row"]
    receipts = [json.loads((world.root / f"chunks/0001/receipt-{i:03d}.json").read_bytes()) for i in (2, 3)]
    assert one["decided_at"] == receipts[1]["received_utc"] and one["labels"] == ["Reds", "Blues"]
    assert one["market"]["token_ids"] == C.binary_positions(T.condition(9)) and one["books"][0]["asks"][0] == {
        "price": "0.5", "size": "100", "fee": "0.0125", "fee_upper": "0.0125"}
    world.verify()

    # The full chunk: 32 markets, 64 books, one page here; 20 + 64 = 84 requests is the hard maximum.
    big = world_with([market(i, 3600) for i in range(1, 41)])
    full = big.chunk()
    assert (full["counts"], full["unselected"]["NOT_REACHED"], books_of(big), len(big.urls)) == ({"USABLE": 32}, 8, 64, 65)
    assert len(json.loads((big.root / "chunks/0001/selection.json").read_bytes())["not_reached"]) == 8
    # The next chunk never selects an event again and continues with the rest.
    big.at(-3000)
    assert big.chunk()["unselected"]["EVENT_GROUP_USED"] == 32 and set(big.states(2)) == {str(i) for i in range(33, 41)}
    big.verify()

    # Pages: a short page ends discovery, the page cap leaves it visibly incomplete, a repeated full page stops everything.
    def page(n):
        return [market(i, 9000) for i in range(100 * n + 1, 100 * n + 101)]
    capped = world_with([], pages=[page(n) for n in range(21)])
    result = capped.chunk()
    assert (len(capped.urls), result["pagination_complete"], result["stop_reason"]) == (20, False, None) and result["used"]["DISCOVERY"]["requests"] == 20
    same = world_with([], pages=[page(0), page(0)])
    assert same.chunk()["stop_reason"] == "SORT_OR_PAGINATION_UNVERIFIED" and books_of(same) == 0
    capped.verify()

    # A well-formed but old book skips only its market; nothing takes its place.
    old = world_with([market(i, 3600) for i in range(1, 35)])
    old.change = lambda b, n: dict(b, timestamp=str(old.ns // 10**6 - 30_001)) if n in (2, 5) else b
    assert old.chunk()["counts"] == {"STALE_AT_RECEIPT": 2, "USABLE": 30} and books_of(old) == 62
    assert old.manifest("chunks")["core"]["selection"]["unselected"]["NOT_REACHED"] == 2
    old.verify()
    thin = world_with([market(1, 3600), market(2, 3600)])
    thin.change = lambda b, n: dict(b, asks=[]) if n == 2 else b
    assert thin.chunk()["counts"] == {"EMPTY_OR_ONE_SIDED": 1, "USABLE": 1}

    # Identity, schema, future time, transport, oversize and crossed books stop the chunk; earlier valid pairs stay.
    for change, response, reason in (
            (lambda w: lambda b, n: dict(b, asset_id="5") if n == 4 else b, None, "V2_BOOK_INVALID"),
            (lambda w: lambda b, n: dict(b, market=T.condition(99)) if n == 4 else b, None, "V2_BOOK_INVALID"),
            (lambda w: lambda b, n: dict(b, timestamp=str(w.ns // 10**6 + 5000)) if n == 4 else b, None, "V2_BOOK_INVALID"),
            (lambda w: lambda b, n: dict(b, bids=[{"price": "0.60", "size": "1"}]) if n == 4 else b, None, "V2_BOOK_INVALID"),
            (lambda w: lambda b, n: b"[1" if n == 4 else b, None, "RESPONSE_UNAVAILABLE_OR_INVALID"),
            (None, lambda url, n: ("HTTP_5XX", None) if n == 4 else None, "RESPONSE_UNAVAILABLE_OR_INVALID"),
            (None, lambda url, n: ("REDIRECT_REFUSED", None) if n == 4 else None, "RESPONSE_UNAVAILABLE_OR_INVALID"),
            (None, lambda url, n: ("HTTP_2XX", b" " * (2 * C.MIB + 1)) if n == 4 else None, "RESPONSE_UNAVAILABLE_OR_INVALID"),
            (None, lambda url, n: ("HTTP_5XX", None) if n == 1 else None, "RESPONSE_UNAVAILABLE_OR_INVALID")):
        bad = world_with([market(i, 3600) for i in range(1, 4)])
        bad.change, bad.response = change(bad) if change else bad.change, response
        result = bad.chunk()
        assert result["stop_reason"] == reason and len(bad.urls) == (4 if response is None or bad.states() else 1)
        assert bad.states() in ({"1": "USABLE", "2": "BOOK_UNUSABLE", "3": "NOT_OBSERVED"}, {})
        bad.verify()

    # The market channel: one connection for the selected positions, and only what the frames themselves show.
    pair = world_with([market(1, 3600), market(2, 3600)])
    pair.chunk()
    (a, b), (c, d) = (C.binary_positions(T.condition(i)) for i in (1, 2))
    one, two = T.condition(1), T.condition(2)

    def book(asset, market_id, **extra):
        return frame(event_type="book", asset_id=asset, market=market_id, bids=[], asks=[], **extra)

    def change(asset, market_id, **extra):
        return frame(event_type="price_change", market=market_id, price_changes=[{"asset_id": asset, "price": "0.5", "size": "1", "side": "BUY", **extra}])
    result = pair.channel(1, book(a, one, epoch="e", seq=5), change(a, one, epoch="e", seq=6), change(a, one, epoch="e", seq=7), change(a, one, epoch="e", seq=7),
                          book(b, one, epoch="e", seq=1), change(b, one, epoch="e", seq=3), book(c, two), change(c, two), "PONG",
                          frame(event_type="market_resolved", market=one, winning_asset_id=a), frame(event_type="new_market", id="7"), ConnectionError("gone"))
    assert result["end_reason"] == "DISCONNECTED" and result["native_continuity_gate"] == "BLOCKED"
    assert result["states"] == {"NO_SNAPSHOT": 1, "SNAPSHOT_ONLY": 0, "OBSERVED_CONTINUOUS": 1, "UNNUMBERED": 1, "GAP": 1}
    view = pair.manifest("channels")["core"]["view"]
    assert view["positions"][a]["duplicates"] == 1 and view["positions"][d]["state"] == "NO_SNAPSHOT" and view["source_losslessness"] == "UNPROVEN"
    assert len(pair.connections) == 1 and json.loads(pair.connections[0].sent[0])["assets_ids"] == sorted([a, b, c, d], key=int)
    refuses("RECONNECT_REFUSED", pair.channel, 1)
    refuses("CHUNK_NOT_RECORDED", pair.channel, 9)
    assert pair.verify()["operations"] == {"CHANNEL": 1, "CHUNK": 1}
    # New epoch, replaced snapshot, silence, foreign asset, future time, no connection, frame ceiling.
    budgets = C.operation_plan(223, 1, 1, "0.5", 10)["budgets"]
    for script, end, states, refusal in (
            ((book(a, one, epoch="e", seq=1), change(a, one, epoch="f", seq=2)), "HEARTBEAT_LOST", "GAP", None),
            ((book(a, one, epoch="e", seq=1), book(a, one, epoch="e", seq=9)), "HEARTBEAT_LOST", "GAP", None),
            ((change(a, one, epoch="e", seq=1),), "HEARTBEAT_LOST", "NO_SNAPSHOT", None),
            ((book(a, one, epoch="e", seq=1),) + ("PONG",) * 400, "DEADLINE", "SNAPSHOT_ONLY", None),
            ((book("77", one, epoch="e", seq=1),), "HEARTBEAT_LOST", None, "CHANNEL_ASSET_UNREQUESTED"),
            ((book(a, two, epoch="e", seq=1),), "HEARTBEAT_LOST", None, "CHANNEL_ASSET_UNREQUESTED"),
            ((book(a, one, epoch="e", seq=1, timestamp="1999999999999"),), "HEARTBEAT_LOST", None, "CHANNEL_FUTURE_TIME"),
            ((b"not json",), "HEARTBEAT_LOST", None, "CHANNEL_FRAME_INVALID"), ((book(a, one, epoch="e"),), "HEARTBEAT_LOST", None, "CHANNEL_FRAME_INVALID"),
            ((ConnectionError("no"),), "CONNECT_FAILED", "NO_SNAPSHOT", None), ((b" " * (R.FRAME_BYTES + 1),), "FRAME_TOO_LARGE", "NO_SNAPSHOT", None)):
        single = world_with([market(1, 3600)], budgets=budgets)
        single.chunk()
        result = single.channel(1, *script)
        core = single.manifest("channels")["core"]
        assert (result["end_reason"], core["refusal"]) == (end, refusal)
        assert (core["view"] and core["view"]["positions"][a]["state"]) == states
        single.verify()


# ------------------------------------------------------------------ R004


def settle_one(world: World, *markets, limit: int = 320) -> dict:
    """The pure session over the synthetic chain, one question at a time."""
    session, value = C.settlement_session(list(markets), limit), None
    try:
        while True:
            value = world.chain.answer(*session.send(value))
    except StopIteration as done:
        return done.value


def bound(i: int, committed: float = 0, **changes) -> dict:
    return {"event_group": f"event:{i}", "market_id": str(i), "condition_id": T.condition(i), "committed_at": T.at(committed), "capture_sha256": "1" * 64,
            "rule_sha256": "2" * 64, **changes}


def test_v2_campaign_finalized_outcome(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, seconds=40_000)
    chain = world.chain
    chain.events = [(T.condition(1), (1_000_000, 0), START + 5000 * NS, 3), (T.condition(2), (0, 1_000_000), START + 9000 * NS, 4),
                    (T.condition(3), (500_000, 500_000), START + 6000 * NS, 5), (T.condition(4), (300_000, 700_000), START + 6000 * NS, 6),
                    (T.condition(6), (1_000_000, 0), START + 39_990 * NS, 7)]
    found = settle_one(world, *(bound(i) for i in range(1, 7)))
    by_id = {v["market_id"]: v for v in found["verdicts"]}
    assert [(by_id[k]["status"], by_id[k]["reason"], by_id[k]["winning_index"]) for k in "123456"] == [
        ("FINAL_FULL", None, 0), ("FINAL_FULL", None, 1), ("FINAL_NONBINARY", "PAYOUT_NOT_FULL", None), ("FINAL_NONBINARY", "PAYOUT_NOT_FULL", None),
        ("UNRESOLVED", "NO_RESULT_AT_FINALIZED_BLOCK", None),
        ("UNRESOLVED", "NO_RESULT_AT_FINALIZED_BLOCK", None)]  # resolved seconds ago, but not yet in a finalized block
    assert by_id["4"]["payout"] == [300_000, 700_000] and by_id["1"]["resolved_at"] == T.at(5000) and by_id["1"]["log_index"] == 3
    assert by_id["1"]["capture_sha256"] == "1" * 64 and by_id["1"]["rule_sha256"] == "2" * 64
    # Every view call names the pinned finalized block; every log query is bounded to one contract, one event, 2,000 blocks.
    pinned = hex(chain.number(world.ns - 60 * NS))
    assert all(p[1] == pinned and p[0]["to"] in (C.POSITION_MANAGER, C.BINARY_MODULE) for m, p in chain.calls if m == "eth_call")
    logs = [p[0] for m, p in chain.calls if m == "eth_getLogs"]
    assert logs and all(int(q["toBlock"], 16) - int(q["fromBlock"], 16) < C.BLOCK_SPAN and q["address"] == C.BINARY_MODULE for q in logs)
    assert {m for m, _ in chain.calls} == set(C.RPC_METHODS)

    # Wrong chain, revision, routing or identity, or a moving finalized block: the whole session is unusable.
    def when(method, change, match=lambda p: True):
        return lambda m, p, found: change(found) if m == method and match(p) else found

    def call(signature):
        return lambda p: p[0]["data"].startswith(C.SELECTORS[signature])
    other = "0x" + "9" * 40
    for tweak, code in (
            (when("eth_chainId", lambda r: "0x1"), "WRONG_CHAIN"), (when("eth_chainId", lambda r: 137), "RPC_RESPONSE_INVALID"),
            (when("eth_getStorageAt", lambda r: C._address_word(other)), "CONTRACT_REVISION_UNKNOWN"),
            (when("eth_getStorageAt", lambda r: word(0), lambda p: p[0] == C.BINARY_MODULE), "CONTRACT_REVISION_UNKNOWN"),
            (when("eth_call", lambda r: C._address_word(other), call("moduleById(uint256)")), "MODULE_ROUTING_MISMATCH"),
            (when("eth_call", lambda r: word(2), call("moduleId()")), "MODULE_IDENTITY_MISMATCH"),
            (when("eth_call", lambda r: C._address_word(other), call("POSITION_MANAGER()")), "MODULE_IDENTITY_MISMATCH"),
            (when("eth_call", lambda r: word(1), call("RESOLUTION_CHAIN()")), "MODULE_IDENTITY_MISMATCH"),
            (when("eth_call", lambda r: word(2), call("hasResult(bytes31)")), "RPC_RESPONSE_INVALID"),
            (when("eth_call", lambda r: "0x", call("hasResult(bytes31)")), "RPC_RESPONSE_INVALID"),
            (when("eth_getBlockByNumber", lambda r: None, lambda p: p[0] == "finalized"), "RPC_BLOCK_INVALID"),
            (when("eth_getBlockByNumber", lambda r: dict(r, hash=word(1)), lambda p: p[0] == pinned), "FINALIZED_BLOCK_CHANGED"),
            (when("eth_getLogs", lambda r: [dict(x, address=other) for x in r]), "RPC_LOG_UNREQUESTED"),
            (when("eth_getLogs", lambda r: [dict(x, topics=[x["topics"][0], T.condition(50)]) for x in r]), "RPC_LOG_UNREQUESTED"),
            (when("eth_getLogs", lambda r: [dict(x, topics=[word(1), x["topics"][1]]) for x in r]), "RPC_LOG_UNREQUESTED"),
            (when("eth_getLogs", lambda r: [dict(x, removed=True) for x in r]), "LOG_REMOVED"), (when("eth_getLogs", lambda r: {}), "RPC_LOG_INVALID")):
        chain.tweak = tweak
        refuses(code, settle_one, world, bound(1))
    # A defect of one market leaves that market unsupported, never final.
    for tweak, code in (
            (when("eth_call", lambda r: vector(1_000_000, 1), call("getResult(bytes31)")), "PAYOUT_DENOMINATOR_INVALID"),
            (when("eth_call", lambda r: vector(1_000_000), call("getResult(bytes31)")), "PAYOUT_ENCODING_INVALID"),
            (when("eth_call", lambda r: vector(500_000, 500_000, 0), call("getResult(bytes31)")), "PAYOUT_ENCODING_INVALID"),
            (when("eth_call", lambda r: vector(0, 1_000_000), call("getResult(bytes31)")), "EVENT_AND_VIEW_CONFLICT"),
            (when("eth_getLogs", lambda r: []), "RESOLUTION_EVENT_NOT_FOUND"), (when("eth_getLogs", lambda r: r * 2), "CONFLICTING_RESOLUTION_EVENTS"),
            (when("eth_getTransactionReceipt", lambda r: dict(r, status="0x0")), "RECEIPT_NOT_SUCCESSFUL"),
            (when("eth_getTransactionReceipt", lambda r: None), "RECEIPT_NOT_SUCCESSFUL"),
            (when("eth_getTransactionReceipt", lambda r: dict(r, blockHash=word(1))), "RECEIPT_BLOCK_MISMATCH"),
            (when("eth_getTransactionReceipt", lambda r: dict(r, logs=[])), "RECEIPT_LOG_MISMATCH"),
            (when("eth_getBlockByNumber", lambda r: dict(r, hash=word(1)), lambda p: p[0] == hex(chain.number(START + 5000 * NS))),
             "RESOLUTION_BLOCK_NOT_CANONICAL")):
        chain.tweak = tweak
        only = settle_one(world, bound(1))["verdicts"][0]
        assert (only["status"], only["reason"], only["winning_index"]) == ("UNSUPPORTED", code, None)
    chain.tweak = None
    assert settle_one(world, bound(1, 5000))["verdicts"][0]["reason"] == "RESOLVED_BEFORE_COMMITMENT"
    # Foreign layouts never reach the chain; the request ceiling ends a search without inventing a result.
    before = len(chain.calls)
    refuses("MODULE_UNSUPPORTED", settle_one, world, bound(1, condition_id="0x" + format((2 << 248) | (5 << 120), "064x")))
    refuses("CONDITION_LAYOUT_UNSUPPORTED", settle_one, world, bound(1, condition_id="0x" + format((1 << 248) | (5 << 120) | (3 << 104), "064x")))
    refuses("SETTLEMENT_MARKETS_INVALID", settle_one, world, bound(1), bound(1))
    assert len(chain.calls) == before
    assert settle_one(world, bound(1), limit=16)["verdicts"][0]["reason"] == "RESOLUTION_EVENT_SEARCH_BUDGET"
    for raw in (b'{"jsonrpc":"2.0","id":2,"result":1}', b'{"jsonrpc":"2.0","id":1,"error":{},"result":1}', b"[]", b"",
                b'{"jsonrpc":"2.0","id":1,"id":1,"result":1}', b'{"jsonrpc":"2.0","id":true,"result":1}'):
        refuses("RPC_RESPONSE_INVALID", C.rpc_result, raw, 1)

    # The one real POST: no proxy, no redirect, bounded size and total time, and no exception text.
    class Answer(io.BytesIO):
        read1 = io.BytesIO.read

    class Opener:
        def __init__(self, result):
            self.result = result

        def open(self, request, timeout):
            assert request.get_method() == "POST" and request.full_url == R.RPC_URL and 0 < timeout <= 15
            if isinstance(self.result, Exception):
                raise self.result
            return Answer(self.result)
    for result, expected in ((b"{}", ("HTTP_2XX", b"{}")), (b"x" * 11, ("OVERSIZE", None)), (N.RedirectRefused(), ("TRANSPORT_UNAVAILABLE", None)),
                             (OSError("private"), ("TRANSPORT_UNAVAILABLE", None)),
                             (R.urllib.error.HTTPError(R.RPC_URL, 429, "x", {}, io.BytesIO()), ("HTTP_4XX", None)),
                             (R.urllib.error.HTTPError(R.RPC_URL, 503, "x", {}, io.BytesIO()), ("HTTP_5XX", None))):
        with monkeypatch.context() as patch:
            handlers: list = []
            patch.setattr(R.urllib.request, "build_opener", lambda *found: handlers.extend(found) or Opener(result))
            assert R._post(R.RPC_URL, b"{}", 15, 10) == expected
            assert handlers[0].proxies == {} and isinstance(handlers[1], N.NoRedirect)

    # Through the command: past the cutoff only, its own consumed operation, and an unusable source stays unsupported.
    one = World(tmp_path, monkeypatch)
    one.pages = [[market(1, 3600), market(2, 3600)]]
    one.admit("DISCOVERY", "CAPTURE", "CHANNEL")
    one.chunk()
    refuses("SCOPE_NOT_ADMITTED", one.settle, True)
    one.admit("SETTLEMENT")
    refuses("NOTHING_TO_SETTLE", one.settle, True)  # before the cutoff there is nothing to ask
    refuses("HOLDOUT_NOT_CLOSED", one.settle, False)
    # The venue message says index 1 won market 1; the chain says index 0. Neither is believed.
    one.channel(1, frame(event_type="market_resolved", market=T.condition(1), winning_asset_id=C.binary_positions(T.condition(1))[1]), ConnectionError())
    one.at(8000)
    one.chain.events = [(T.condition(1), (1_000_000, 0), START + 4000 * NS, 1), (T.condition(2), (1_000_000, 0), START + 4000 * NS, 2)]
    one.chain.tweak = when("eth_chainId", lambda r: "0x1")
    assert one.settle(True) == {"status": "SETTLEMENT_RECORDED", "ordinal": 1, "session": "UNSUPPORTED", "reason": "WRONG_CHAIN", "markets": 2,
                                "requests": 1, "counts": {}}
    one.chain.tweak = None
    assert one.settle(True)["counts"] == {"FINAL_FULL": 2}
    final = R._final(R.load(one.root), R.load(one.root)["markers"])
    assert (final[T.condition(1)]["status"], final[T.condition(1)]["reason"]) == ("UNSUPPORTED", "CONFLICTING_EVIDENCE")
    assert final[T.condition(2)]["status"] == "FINAL_FULL"
    refuses("NOTHING_TO_SETTLE", one.settle, True)
    assert one.verify()["operations"] == {"CHANNEL": 1, "CHUNK": 1, "SETTLEMENT": 2}


# ------------------------------------------------------------------ R008


def test_v2_campaign_integrated_rehearsal(tmp_path, monkeypatch, capsys):
    """Freeze, seven bounded chunks, forecasts, close, finalized payouts, one look: 223 events without one network call."""
    world = World(tmp_path, monkeypatch, seconds=-12 * 3600)
    world.admit("DISCOVERY", "CAPTURE", "CHANNEL", "SETTLEMENT")
    refuses("SCOPE_NOT_ADMITTED", world.study, "freeze", world.protocol)

    # A development chunk first; its settled rows are retrospective and cannot serve a holdout inside the embargo.
    world.pages = [[market(i, -11 * 3600) for i in (901, 902)]]
    assert world.chunk()["role"] == "DEVELOPMENT"
    world.chain.events = [(T.condition(i), (1_000_000, 0), START - 38_000 * NS, i) for i in (901, 902)]
    world.at(-36_000)
    assert world.settle(True)["counts"] == {"FINAL_FULL": 2}
    out = world.dir / "development.json"
    given = world.file({"decision_rule": T.RULE, "size": world.protocol["native"]["size"], "cost_usd": "0", "forecasts": {"event:901": "0.9", "event:902": "0.9"}})
    assert R.develop(world.root, given, out) == {"status": "WRITTEN", "events": 2, "claim": "RETROSPECTIVE_DEVELOPMENT_ONLY"}
    rows = json.loads(out.read_bytes())["development"]
    tuned = T.protocol(development=rows, split={"development_start": T.at(-13 * 3600), "selection_start": T.at(-5 * 3600), "development_end": T.at(-3600),
                                               "embargo_seconds": 7 * 86400})
    refuses("PROTOCOL_EMBARGO_INVALID", C.validate_protocol, tuned)

    # Freeze: only the exact protocol the owner's study record names, and only before its window.
    world.admit("STUDY")
    changed = copy.deepcopy(world.protocol)
    changed["native"]["study_label"] = "another-study"
    refuses("PROTOCOL_NOT_APPROVED", world.study, "freeze", changed)
    world.at(1)
    refuses("NOT_PROSPECTIVE", world.study, "freeze", world.protocol)  # a late freeze cannot be dated back
    world.at(-3600)
    world.study("freeze", world.protocol)
    refuses("WINDOW_CLOSED", world.chunk)

    # Seven chunks of at most 32. Market 901's event returns in every page and is never selected again.
    last, begun = 7, 300
    for n in range(last):
        ids = range(32 * n + 1, 32 * n + 33)
        opened = begun + 1800 * n
        world.at(opened)
        world.pages = [[market(2000 + n, opened + 3000, event=901), *(market(i, opened + 3600) for i in ids)]]
        result = world.chunk()
        assert (result["role"], result["unselected"]["EVENT_GROUP_USED"], result["counts"]) == ("HOLDOUT", 1, {"USABLE": 32})
        # 65 requests at half a second each: well inside 240 s, so 84 would be too.
        assert result["used"]["DISCOVERY"]["requests"] + result["used"]["CAPTURE"]["requests"] == 65 and world.ns - START - opened * NS < 240 * NS
        refuses("CHUNK_NOT_DISPOSED", world.chunk)
        made = world.study("enrol")
        events = [e for e in R.load(world.root)["state"]["events"].values() if e["forecast"] is None]
        if n == 0:
            group = events[0]["event_group"]
            forecast = {"event_group": group, "p0": "0.9", "source_sha256": "4" * 64, "cost_usd": "0.01", "acceptance": None}
            refuses("EVENT_NOT_ENROLLED", world.study, "forecast", {"forecasts": [dict(forecast, event_group="event:901")]})
            kept, world.ns = world.ns, world.ns + 301 * NS
            refuses("FORECAST_LATE", world.study, "forecast", {"forecasts": [forecast]})
            world.ns = kept
        world.study("forecast", {"forecasts": [{"event_group": e["event_group"], "p0": "0.9", "source_sha256": "4" * 64, "cost_usd": "0.01", "acceptance": None}
                                               for e in events]})
        refuses("HOLDOUT_NOT_CLOSED", world.settle)
    assert made["counts"]["enrolled"] == 223 and made["counts"]["refused"] == 1  # the 224th was observed and stays counted
    refuses("TARGET_REACHED", world.chunk)
    refuses("JOURNAL_ORDER_INVALID", world.study, "release")

    # Payouts: nine in ten for index 0, three splits, one never resolved, one resolved only after the first session.
    world.at(6 * 3600)
    world.study("close")
    world.chain.events += [(T.condition(i), (500_000, 500_000) if i in (5, 6, 7) else (0, 1_000_000) if i % 10 == 0 else (1_000_000, 0),
                            START + (5 * 3600 if i != 9 else 8 * 3600) * NS + i * NS, i) for i in range(1, 224) if i != 8]
    sessions = [world.settle()["counts"] for _ in range(7)]
    assert sum(s.get("FINAL_FULL", 0) for s in sessions) == 223 - 3 - 2 and sum(s.get("FINAL_NONBINARY", 0) for s in sessions) == 3
    world.at(9 * 3600)
    assert world.settle()["counts"] == {"FINAL_FULL": 1, "UNRESOLVED": 1}
    refuses("FIRST_LOOK_NOT_DUE", world.study, "release")  # no early look
    world.at(3 * 86400 + 7200 + 86400)
    world.study("release")
    result = world.study("result")
    refuses("JOURNAL_ORDER_INVALID", world.study, "result")  # and no second one
    assert result["evidence_class"] == "TECHNICAL_FIXTURE_MEASUREMENT"

    found = world.verify()
    assert found["operations"] == {"CHUNK": 8, "SETTLEMENT": 9} and found["uncertain"] == 0
    report, counts = found["report"], found["report"]["measurement"]["counts"]
    assert (counts["enrolled"], counts["traded"], counts["scored"], counts["unresolved"], counts["required"]) == (223, 223, 219, 4, 200)
    assert report["measurement"]["status"] == "PASS" and report["counts"]["selected"] == 224
    assert [g["gate"] for g in report["gates"] if g["state"] == "MISSING"] == ["EVIDENCE_ORIGIN", "NATIVE_CONTINUITY", "CANONICAL_STUDY_ACCEPTANCE"]
    assert (report["study_accepted"], report["hunter_or_p2"], report["paper_or_live"]) == (False, False, False)

    # The journal and the sealed evidence must agree; swapping one label, time or payout is found.
    for index, change in ((3, lambda b: b["events"][0]["labels"].reverse()), (3, lambda b: b["events"][0].update(decided_at=T.at(301))),
                          (-1, lambda b: b["settlements"]["event:1"].update(winning_index=1))):
        c = R.load(world.root)
        path = sorted((world.root / "journal").iterdir())[index if index < 0 else next(i for i, e in enumerate(c["entries"]) if e["kind"] == "ENROL")]
        kept, value = path.read_bytes(), json.loads(path.read_bytes())
        change(value["body"])
        path.write_bytes(N.canonical(value) + b"\n")
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(world.root)
        path.write_bytes(kept)
    # Fixture evidence cannot be promoted: neither the plan's origin nor the real transport accepts this root.
    refuses("MIXED_EVIDENCE_ORIGIN", world.chunk, ports=R.Ports())
    promoted = json.loads((world.root / "plan.json").read_bytes())
    kept = (world.root / "plan.json").read_bytes()
    (world.root / "plan.json").write_bytes(json.dumps({**promoted, "evidence_origin": PS.CAPTURED}).encode())
    with pytest.raises(PS.StudyStop, match="^APPROVAL_MISMATCH$"):
        R.verify(world.root)
    (world.root / "plan.json").write_bytes(kept)

    # A recorded campaign would still need the outside precommit witness before its first holdout chunk.
    recorded = R.load(world.root)
    recorded["plan"]["evidence_origin"] = PS.CAPTURED
    recorded["state"] = C.replay(recorded["entries"][:1])
    recorded["markers"] = recorded["markers"][:2]
    refuses("PRECOMMIT_EVIDENCE_MISSING", R._chunk_check, recorded, START + 300 * NS)

    # A partial chunk keeps its valid pairs, refuses the rest by name and counts as a capture failure.
    partial = World(tmp_path, monkeypatch, seconds=-7200)
    partial.admit(*SCOPES)
    partial.study("freeze", partial.protocol)
    partial.at(60)
    partial.pages = [[market(i, 3600) for i in range(1, 4)]]
    partial.change = lambda b, n: dict(b, timestamp=str(partial.ns // 10**6 - 60_000)) if n == 2 else b
    partial.response = lambda url, n: ("HTTP_5XX", None) if n == 5 else None
    partial.chunk()
    assert partial.states() == {"1": "STALE_AT_RECEIPT", "2": "USABLE", "3": "BOOK_UNUSABLE"}
    counts = partial.study("enrol")["counts"]
    assert (counts["selected"], counts["enrolled"], counts["refused"], counts["failures"]) == (3, 1, 2, 1)

    # A chunk whose process died stays uncertain, is never repeated, and its selected events are spent.
    def dies(url, n):
        if n == 8:
            raise KeyboardInterrupt
    partial.at(1800)
    partial.pages, partial.change, partial.response = [[market(i, 5400) for i in range(2, 7)]], (lambda b, n: b), dies
    with pytest.raises(KeyboardInterrupt):
        partial.chunk()
    counts = partial.study("enrol")["counts"]
    assert (counts["failures"], counts["refused"], counts["enrolled"]) == (2, 5, 1)
    partial.response = None
    partial.at(3000)
    assert partial.chunk()["counts"] == {} and partial.verify()["uncertain"] == 1

    # The plan after merge: five owner records for the campaign, none per chunk, every total finite.
    assert R.main(["plan", "--events", "223", "--usable", "1", "--attempted", "3", "--seconds-per-request", "1"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert (plan["status"], plan["spend_usd"], plan["owner_records"]["per_chunk"]) == ("NOT_STARTED_NOT_AUTHORIZED", 0, 0)
    assert plan["owner_records"]["one_each_for_the_campaign"] == sorted(SCOPES) and plan["chunks"]["holdout_at_this_yield"] == 21
    assert plan["chunk_fits_deadline"] and plan["expected_chunk_seconds"] == "84" and plan["holdout_needs_fee_revalidation"]
    C.validate_plan({**world.plan, "budgets": plan["budgets"]})
    assert all(b["requests"] == b["operations"] * b["per_operation"]["requests"] for b in plan["budgets"].values())
    assert not C.operation_plan(223, 1, 3, "3")["chunk_fits_deadline"]  # three seconds a request would not fit 84 of them
    refuses("PLAN_INPUT_INVALID", C.operation_plan, 223, 0, 3, "1")
    assert PS.when(C.FEE_FROM) + timedelta(seconds=PS.MIN_EMBARGO) >= PS.when(C.FEE_UNTIL)


# ------------------------------------------------------------------ second version: source admission, journal consumer, throughput


YES_NO = {"outcomes": '["Yes", "No"]'}


def second(tmp_path, monkeypatch, **plan) -> World:
    return World(tmp_path, monkeypatch, policy=T.fee_policy(), **plan)


def test_v2_readiness_source_admission(tmp_path, monkeypatch, capsys):
    world, now = second(tmp_path, monkeypatch), T.at(0)
    rights = world.plan["rights"]
    assert C.validate_plan(world.plan) == world.plan and {r["source"] for r in rights} == set(C.SOURCES)

    # Nothing given: every source and every scope that needs one is blocked, each with its own missing condition.
    none = C.source_admission([], now)
    assert [(r["state"], r["reason"]) for r in none["sources"]] == [("BLOCKED_RIGHTS", "OWNER_DETERMINATION_MISSING")] * 4
    assert none["scopes_blocked"] == sorted(s for s, need in C.SCOPE_SOURCES.items() if need)
    assert {(r["source"], r["host"], r["purpose"], r["locality"]) for r in none["sources"]} == {(s, h, C.PURPOSE, C.LOCALITY) for s, h in C.SOURCES.items()}
    full = C.source_admission(rights, now)
    assert full["blocked"] == full["scopes_blocked"] == [] and {r["state"] for r in full["sources"]} == {"OWNER_RECORDED"}
    # Software, the source contract, rights and evidence stay four separate answers.
    assert none["states"] == {"software": "VERIFIED_BY_FIXTURES_ONLY", "source_contract": "VERIFIED_AGAINST_PUBLISHED_SOURCE",
                              "access_and_retention": "UNRESOLVED_NO_REQUEST", "runtime_evidence": "ABSENT"}
    assert full["states"] == {**none["states"], "access_and_retention": C.contract_states(True, False)["access_and_retention"]}
    assert full["states"]["runtime_evidence"] == "ABSENT"

    # One unresolved source blocks only its own scopes; a wrong row blocks the source and the whole plan.
    for source, scopes in (("CLOB_BOOK", ["CAPTURE"]), ("POLYGON_RPC", ["SETTLEMENT"]), ("MARKET_CHANNEL", ["CHANNEL"]), ("GAMMA_MARKETS", ["DISCOVERY"])):
        found = C.source_admission([r for r in rights if r["source"] != source], now)
        assert found["blocked"] == [source] and set(scopes) <= set(found["scopes_blocked"])
    wrong = (dict(host="example.test"), dict(use="anything"), dict(locality="SHARED"), dict(terms_sha256="unknown"), dict(retain_until="2026-12-18T00:00:00Z"),
             dict(automated_access=False), dict(private_retention=False), dict(redistribution=True), dict(basis_sha256=None), dict(purpose="TRADING"))
    for change in wrong:
        row = {**rights[0], **change}
        assert C.source_admission([row, *rights[1:]], now)["blocked"] == [row["source"]]
        with pytest.raises(PS.StudyStop):
            C.validate_plan({**world.plan, "rights": [row, *rights[1:]]})
    missing = {k: v for k, v in rights[0].items() if k != "terms_sha256"}
    refuses("RIGHTS_UNRESOLVED", C.validate_plan, {**world.plan, "rights": [missing, *rights[1:]]})
    refuses("RETENTION_ENDS_BEFORE_CAMPAIGN", C.validate_plan, {**world.plan, "rights": [{**rights[0], "retain_until": "2026-12-25T00:00:00Z"}, *rights[1:]]})
    for when in ("2026-12-18T23:59:59Z", "2027-01-19T00:00:00Z"):
        assert {r["reason"] for r in C.source_admission(rights, when)["sources"]} == {"OWNER_DETERMINATION_NOT_CURRENT"}
    for given in ([rights[0], rights[0]], [{"source": "OTHER"}], {}, [None]):
        refuses("RIGHTS_UNRESOLVED", C.source_admission, given, now)

    # The other licensed route is described with its limits; it is not admitted and no host of it can be reached.
    route = none["alternate"]
    assert route["state"] == "NOT_ADMITTED" and {"order books", "forecasts"} <= set(route["does_not_cover"]) and route["cost"] and route["rights"]
    assert not any("dune" in host for host in C.SOURCES.values())

    # The reviewed fee policy belongs to the plan; v1 and v2 never mix.
    for code, change in (("PLAN_INVALID", lambda p: p.pop("fee_policy")), ("FEE_POLICY_INVALID", lambda p: p["fee_policy"].update(reviewer="")),
                         ("FEE_POLICY_WINDOW_INVALID", lambda p: p["fee_policy"].update(valid_until="2027-01-19T00:00:00Z")),
                         ("PLAN_INVALID", lambda p: p.update(schema_id=C.PLAN_SCHEMA))):
        plan = copy.deepcopy(world.plan)
        change(plan)
        refuses(code, C.validate_plan, plan)
    world.admit("DISCOVERY", "CAPTURE", "STUDY")
    old = World(tmp_path, monkeypatch)
    refuses("PROTOCOL_NOT_OF_THIS_PLAN", R._plan_matches, world.plan, old.protocol)
    refuses("PROTOCOL_NOT_OF_THIS_PLAN", R._plan_matches, old.plan, world.protocol)
    refuses("PROTOCOL_NOT_OF_THIS_PLAN", R._plan_matches, world.plan, T.protocol_v2(T.fee_policy(policy_id="another-review")))

    # After the review ends nothing is captured, and the refusal comes before the first request.
    late = second(tmp_path, monkeypatch, starts_at="2026-12-19T00:00:00Z", ends_at="2026-12-28T00:00:00Z")
    late.admit("DISCOVERY", "CAPTURE")
    late.at(6 * 86400)
    with pytest.raises(PS.StudyStop):
        late.chunk()
    assert late.urls == [] and world.urls == []

    path = world.file({"rights": rights[1:]})
    assert R.main(["sources", "--input", str(path)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert rights[0]["source"] in printed["blocked"] and str(tmp_path) not in json.dumps(printed)


def stand_in(world: World, group: str, p0: str = "0.9", **item) -> dict:
    """A forecast input whose native verifier is replaced (the bridge suite runs the real one). Custody and journal are real."""
    folder = world.dir / f"batch-{len(list(world.dir.iterdir()))}"
    (folder / "inputs").mkdir(parents=True)
    (folder / "receipt.json").write_text(json.dumps({"group": group, "p0": p0}), encoding="utf-8")
    registry = world.dir / f"registry-{len(list(world.dir.iterdir()))}.sqlite3"
    registry.write_bytes(b"registry")
    return {"event_group": group, "batch": str(folder), "registry": str(registry), "specialist_acceptance": {"decision": "ACCEPTED"}, "acceptance": None, **item}


def stand_in_verifier(c: dict, group: str, batch, registry, acceptance) -> dict:
    found = json.loads((batch / "receipt.json").read_bytes())
    PS.require(found["group"] == group, "CASE_NOT_THIS_EVENT")
    PS.require(type(acceptance) is dict, "SPECIALIST_ACCEPTANCE_MISSING")
    event = c["state"]["events"][group]
    return {"p0": found["p0"], "method_sha256": T.METHOD, "producer": {
        "receipt_id": "receipt-" + group, "rubric_commitment": "sha256:" + "2" * 64, "specialist_acceptance_sha256": PS.digest(acceptance),
        "specialist_state": "FIXTURE_ACCEPTANCE_NOT_INDEPENDENT", "grounding_receipt_id": "grounding", "case_sha256": "4" * 64, "registry_head": "5" * 64,
        "plan_sha256": "6" * 64, "as_of": B._known_at(event),
        **({"reservation_sha256": event["chunk_sha256"], "oldest_source_at": event["reserved_at"]} if "reserved_at" in event else {})}}


def test_v2_readiness_journal_consumer(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "verified", stand_in_verifier)
    world = second(tmp_path, monkeypatch)
    world.admit(*SCOPES)
    world.study("freeze", world.protocol)
    groups = []
    for n in range(1, 5):
        world.at(600 * n)
        # A market whose index 0 is not Yes, or whose rule cannot be given whole, is left out by name before any price.
        world.pages = [[market(50 + n, 600 * n + 3000), market(60 + n, 600 * n + 3000, outcomes='["No", "Yes"]'),
                        market(70 + n, 600 * n + 3000, description="r" * 3001, **YES_NO), market(n, 600 * n + 3600, **YES_NO)]]
        before = books_of(world)
        result = world.chunk()
        assert result["counts"] == {"USABLE": 1} and books_of(world) - before == 2
        assert (result["unselected"][C.P2_INELIGIBLE], result["unselected"][C.P2_RULE_REASON]) == (2, 1)
        world.study("enrol")
        groups.append(f"event:{n}")
        if n == 1:
            # No typed probability, digest or method gets in: the input names evidence, and everything else is derived from it.
            typed = {"event_group": "event:1", "p0": "0.9", "source_sha256": "4" * 64, "cost_usd": "0.01", "acceptance": None}
            for given in (typed, {**stand_in(world, "event:1"), "p0": "0.9"}, {k: v for k, v in stand_in(world, "event:1").items() if k != "batch"}):
                refuses("INPUT_INVALID", world.study, "forecast", {"forecasts": [given]})
            refuses("EVENT_NOT_ENROLLED", world.study, "forecast", {"forecasts": [stand_in(world, "event:99")]})
            assert not (world.root / "forecasts").exists()
            # A refused attempt stays in the root with its reason; the event can still be answered by another batch.
            refuses("CASE_NOT_THIS_EVENT", world.study, "forecast", {"forecasts": [{**stand_in(world, "event:2"), "event_group": "event:1"}]})
            refuses("SPECIALIST_ACCEPTANCE_MISSING", world.study, "forecast", {"forecasts": [stand_in(world, "event:1", specialist_acceptance=None)]})
            made = world.study("forecast", {"forecasts": [stand_in(world, "event:1")]})
            assert made["evidence_class"] == "TECHNICAL_FIXTURE_MEASUREMENT"
            refuses("FORECAST_REPEATED", world.study, "forecast", {"forecasts": [stand_in(world, "event:1", "0.8")]})
        if n == 2:
            refuses("FIXTURE_PROMOTION_REFUSED", world.study, "forecast",
                    {"forecasts": [stand_in(world, "event:2", acceptance=T.acceptance(C.FORECAST_SUBJECT, "1" * 64, T.at(1210)))]})
            world.at(600 * n + 320)
            refuses("FORECAST_LATE", world.study, "forecast", {"forecasts": [stand_in(world, "event:2")]})
        if n == 3:
            world.study("forecast", {"forecasts": [stand_in(world, "event:3", "0.52")]})

    c = R.load(world.root)
    body = next(e["body"] for e in c["entries"] if e["kind"] == "FORECAST_P2")
    event = c["state"]["events"]["event:1"]
    assert (body["p0"], body["reference_p0"], body["cost_usd"], body["method_sha256"]) == ("0.9", event["reference_p0"], None, T.METHOD)
    assert body["measure"] == C.measure(c["state"]["protocol"]["native"], event, "0.9") and body["source_sha256"] == C.producer_sha256(body["producer"])
    found = world.verify()
    assert found["forecast_attempts"] == {"admitted": 2, "not_admitted": {"CASE_NOT_THIS_EVENT": 1, "NOT_JOURNALED": 2, "SPECIALIST_ACCEPTANCE_MISSING": 1}}
    assert found["report"]["missing_forecasts"] == sorted(PS.digest(g) for g in ("event:2", "event:4"))
    assert (found["report"]["counts"]["enrolled"], found["report"]["counts"]["missing_forecast"]) == (4, 2)
    assert found["decision_evidence"] == {"counts": {"NOT_OBSERVED": 8, "POINT_IN_TIME_PAIR": 4}, "source_completeness": "UNPROVEN",
                                          "native_continuity_gate": "BLOCKED", "proposal": "PROPOSED_NOT_ACCEPTED"}

    # The verifier opens the kept evidence again: any changed byte, missing file, extra file or rewritten journal body is found.
    kept = world.root / "forecasts" / f"{body['producer']['evidence']:04d}"
    for path, value in ((kept / "batch/receipt.json", b'{"group":"event:1","p0":"0.8"}'), (kept / "batch/receipt.json", b'{"group": "event:1", "p0": "0.9"} '),
                        (kept / "registry.sqlite3", b"other"), (kept / "record.json", b"{}"), (kept / "batch/extra.json", b"{}"), (kept / "extra.json", b"{}")):
        saved = path.read_bytes() if path.exists() else None
        path.unlink(missing_ok=True)
        path.write_bytes(value)
        with pytest.raises((PS.StudyStop, ValueError, KeyError, TypeError)):
            R.verify(world.root)
        path.unlink()
        if saved is not None:
            path.write_bytes(saved)
    entry_path = next(p for p in (world.root / "journal").iterdir() if json.loads(p.read_bytes())["kind"] == "FORECAST_P2")
    original, value = entry_path.read_bytes(), json.loads(entry_path.read_bytes())
    value["body"]["p0"] = "0.8"
    entry_path.write_bytes(N.canonical(value) + b"\n")
    with pytest.raises(PS.StudyStop):
        R.verify(world.root)
    entry_path.write_bytes(original)
    assert world.verify() == found

    # Every enrolled event stays in the denominator. The two without a forecast are missing, not dropped.
    world.at(3 * 86400)
    world.study("close")
    world.chain.events = [(T.condition(i), (1_000_000, 0), START + 5 * 3600 * NS, i) for i in range(1, 5)]
    assert world.settle()["counts"] == {"FINAL_FULL": 4}
    world.at(3 * 86400 + 7200 + 86400)
    world.study("release")
    world.study("result")
    counts = world.verify()["report"]["measurement"]["counts"]
    assert counts["enrolled"] == 4 and counts["scored"] < 4

    # A recorded campaign of the first version takes no typed probability any more. Its old journals still replay.
    monkeypatch.setattr(R.Ports, "require_origin", lambda self, plan: None)
    recorded = World(tmp_path, monkeypatch, evidence_origin=PS.CAPTURED, native={"evidence_origin": PS.CAPTURED})
    recorded.admit("STUDY")
    recorded.study("freeze", recorded.protocol)
    refuses("FORECAST_PRODUCER_UNVERIFIED", recorded.study, "forecast", {"forecasts": [typed]})
    # The named reviewer cannot be the owner who approved a scope.
    same = second(tmp_path, monkeypatch)
    same.protocol["producer"]["reviewer"] = "Fixture Owner "
    same.admit("STUDY")
    refuses("REVIEWER_NOT_INDEPENDENT", same.study, "freeze", same.protocol)
    after = second(tmp_path, monkeypatch)
    after.admit("STUDY")
    after.study("freeze", after.protocol)
    refuses("REVIEWER_NOT_INDEPENDENT", after.admit, "SETTLEMENT", approver="side27")
    assert after.verify()["status"] == "VERIFIED"  # the refused approval was not written
    after.admit("SETTLEMENT")


def test_v2_readiness_throughput_and_settlement(tmp_path, monkeypatch, capsys):
    # The native host limit of one batch decides the chunk size: one event per five minutes, worst case, never 32.
    assert C.chunk_capacity(T.WORKFLOW, 300) == 1 and C.P2_HOST_SECONDS == 180
    assert C.chunk_capacity({**T.WORKFLOW, "review_seconds": 91}, 300) == 0
    for change in (dict(batch_seconds=60), dict(prepare_seconds=0), dict(review_seconds="90")):
        refuses("WORKFLOW_INVALID", C.chunk_capacity, {**T.WORKFLOW, **change}, 300)

    monkeypatch.setattr(B, "verified", stand_in_verifier)
    world = second(tmp_path, monkeypatch)
    world.admit(*SCOPES)

    def ahead(step: str, **facts) -> dict:
        found = R.next_step(world.root, world.ports)
        assert found["step"] == step and all(found[k] == v for k, v in facts.items()), found
        return found
    ahead("FREEZE")
    world.study("freeze", world.protocol)
    ahead("WAIT_FOR_WINDOW_START", seconds_left=3600)
    spent = []
    for n in range(1, 5):
        world.at(400 * n)
        ahead("CHUNK")
        world.pages = [[market(n, 400 * n + 3600, **YES_NO), market(100 + n, 400 * n + 3600, **YES_NO)]]  # one is taken, the other stays counted
        begun = world.ns
        world.chunk()
        ahead("ENROL")
        world.study("enrol")
        left = ahead("PREPARE_BATCH_REVIEW_FORECAST", waiting=1)["seconds_left"]
        assert 290 <= left <= 300
        # Prepare, one native batch at its host limit, the independent review: the forecast still lands inside the cadence.
        for part in ("prepare_seconds", "batch_seconds", "review_seconds"):
            world.tick(T.WORKFLOW[part] + (16 if n == 3 and part == "review_seconds" else 0))
        given = {"forecasts": [stand_in(world, f"event:{n}")]}
        if n == 3:  # sixteen seconds too many: late, refused and reported missing
            refuses("FORECAST_LATE", world.study, "forecast", given)
            ahead("CHUNK")
        else:
            world.study("forecast", given)
            spent.append((world.ns - begun) / NS)
    assert max(spent) < 300
    world.at(3 * 86400 - 1)
    ahead("CHUNK", seconds_left=1)
    world.at(3 * 86400)
    ahead("CLOSE")
    world.study("close")
    world.chain.events = [(T.condition(i), (1_000_000, 0), START + (3 * 86400 - 3600) * NS, i) for i in range(1, 5)]
    world.at(3 * 86400 + 600)
    ahead("SETTLE", waiting=4)
    assert world.settle()["counts"] == {"FINAL_FULL": 4}
    ahead("WAIT_FOR_RELEASE", waiting=0)
    world.at(3 * 86400 + 7200 + 86400)
    ahead("RELEASE")
    world.study("release")
    ahead("RESULT")
    world.study("result")
    ahead("VERIFY")
    report = world.verify()["report"]
    assert (report["counts"]["enrolled"], report["counts"]["missing_forecast"]) == (4, 1) and report["missing_forecasts"] == [PS.digest("event:3")]
    refuses("SECOND_VERSION_ONLY", lambda: (lambda w: (w.admit("STUDY"), R.next_step(w.root, w.ports)))(World(tmp_path, monkeypatch)))

    # How far back one session finds a payout is a stated limit, measured here against the real session.
    chain = World(tmp_path, monkeypatch).at(30 * 86400)
    for markets in (1, 4, 32):
        chain.chain.calls.clear()
        chain.chain.events = [(T.condition(i), (1_000_000, 0), START, i) for i in range(1, markets + 1)]
        settle_one(chain, *(bound(i) for i in range(1, markets + 1)))
        queries = sum(m == "eth_getLogs" for m, _ in chain.chain.calls)
        stated = C.settlement_lookback(markets)
        assert queries >= stated["log_queries"] and stated["seconds"] == stated["log_queries"] * C.BLOCK_SPAN * C.BLOCK_SECONDS, (queries, stated)
        chain.chain.events = [(T.condition(i), (1_000_000, 0), chain.ns - (stated["seconds"] - 600) * NS, i) for i in range(1, markets + 1)]
        found = settle_one(chain, *(bound(i) for i in range(1, markets + 1)))
        assert {v["status"] for v in found["verdicts"]} == {"FINAL_FULL"}, found

    # Capture, provider batches, reviews and settlement are reserved apart. Without a measured yield it is only a scenario.
    plan = C.forecast_plan(200, 1, 1, "1", T.WORKFLOW)
    assert (plan["basis"], plan["status"], plan["chunk"]["markets"], plan["blockers"]) == ("SCENARIO_NOT_FORECAST", "NOT_STARTED_NOT_AUTHORIZED", 1, [])
    assert plan["reserved"]["NATIVE_P2_BATCH"] == {"plans": 200, "provider_requests": 400, "owner_grants": 200, "cost": "UNKNOWN_SUBSCRIPTION_QUOTA", "retries": 0}
    assert plan["reserved"]["INDEPENDENT_REVIEW"]["receipts"] == 200 and plan["attended_seconds"] == 200 * (22 + 300)
    assert C.forecast_plan(200, 1, 1, "1", T.WORKFLOW, True)["basis"] == "MEASURED_YIELD"
    assert "CADENCE_TOO_SHORT_FOR_ONE_FORECAST" in C.forecast_plan(200, 1, 1, "1", {**T.WORKFLOW, "review_seconds": 120})["blockers"]
    assert "OPERATIONS_ABOVE_CEILING" in C.forecast_plan(200, 1, 10, "1", T.WORKFLOW)["blockers"]
    refuses("PLAN_INPUT_INVALID", C.forecast_plan, 200, 2, 1, "1", T.WORKFLOW)
    argv = ["plan", "--events", "200", "--usable", "1", "--attempted", "1", "--seconds-per-request", "1"]
    assert R.main([*argv, "--prepare-seconds", "15", "--review-seconds", "90", "--record-seconds", "15"]) == 0
    assert json.loads(capsys.readouterr().out) == plan


# ------------------------------------------------------------------ third version: reserve, commit, then read one price


def third(tmp_path, monkeypatch, *, captured: bool = False, **plan) -> World:
    world = World(tmp_path, monkeypatch, policy=T.fee_policy(), budgets=C.operation_plan(223, 1, 5, "0.5")["budgets"], protocol=T.protocol_v3, **plan)
    world.plan["schema_id"] = C.PLAN_SCHEMA_V3
    return world


def venue(world: World, *ids: int, lead: float = 3600, **changes) -> None:
    """The published markets now, each closing ``lead`` seconds from now."""
    seconds = (world.ns - START) / NS
    world.pages = [[market(i, seconds + lead, **{**YES_NO, **changes}) for i in ids]]


def commit(world: World, *groups: str, **item) -> dict:
    return world.study("forecast", {"forecasts": [stand_in(world, g, **item) for g in groups]})


def test_v2_predecision_reservation(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "verified", stand_in_verifier)
    world = third(tmp_path, monkeypatch)
    venue(world, 90)
    refuses("NETWORK_NOT_ENABLED", R.reserve, world.root if world.root.exists() else tmp_path, world.ports, False)
    world.admit("DISCOVERY")
    refuses("SCOPE_NOT_ADMITTED", world.reserve)  # nothing is taken that could never be priced
    world.admit("CAPTURE", "STUDY", "SETTLEMENT", "CHANNEL")
    refuses("OPERATION_INVALID", world.chunk)  # the older price-first operation does not exist here
    assert world.urls == [] and not (world.root / "markers").exists()

    # A plan and a protocol of different versions never meet.
    refuses("PROTOCOL_NOT_OF_THIS_PLAN", R._plan_matches, {**world.plan, "schema_id": C.PLAN_SCHEMA_V2}, world.protocol)
    refuses("PROTOCOL_NOT_OF_THIS_PLAN", R._plan_matches, world.plan, {**world.protocol, "schema_id": C.PROTOCOL_SCHEMA_V2})

    # Before the freeze everything is development. The markets taken there can never come back into the holdout.
    assert world.reserve()["role"] == "DEVELOPMENT"
    world.study("freeze", world.protocol)
    refuses("WINDOW_CLOSED", world.reserve)

    # One page set with every kind of market. Nothing but the pages is asked, and each market that is not taken has one counted reason.
    world.at(600)
    rows = [market(1, 4200, **YES_NO), market(2, 4100, **YES_NO), market(3, 4100, event=2, **YES_NO), market(4, 4300, **YES_NO), market(5, 4000),
            market(6, 4000, outcomes='["No", "Yes"]'), market(7, 4000, description="r" * 3001, **YES_NO), market(8, 900, **YES_NO),
            market(90, 4000, **YES_NO), market(9, 4000, event="elsewhere", **YES_NO), market(10, 4000, events=[], **YES_NO),
            market(11, 4000, description="", **YES_NO)]
    before, world.pages = len(world.urls), [rows]
    made = world.reserve()
    assert (made["role"], made["counts"], made["used"].keys()) == ("HOLDOUT", {"RESERVED": 2}, {"DISCOVERY"})
    assert books_of(world) == 0 and all("/markets?" in u for u in world.urls[before:])
    core = world.manifest("reservations", 2)["core"]
    assert [e["event_group"] for e in core["events"]] == ["event:2", "event:1"]  # cutoff first, then market id; no price was known
    assert {k: v for k, v in core["selection"]["unselected"].items() if v} == {
        C.P2_INELIGIBLE: 2, C.P2_RULE_REASON: 1, "LEAD_TOO_SHORT": 1, "EVENT_GROUP_USED": 2, "EVENT_GROUP_REPEATED": 1, "NOT_REACHED": 1,
        "EVENT_IDENTITY_AMBIGUOUS": 1, "RULE_TEXT_MISSING": 1}
    assert sum(core["selection"]["unselected"].values()) + 2 == core["selection"]["raw_rows"] == len(rows) and core["selection"]["pagination_complete"]
    one = core["events"][0]
    page = json.loads((world.root / "reservations/0002/receipt-001.json").read_bytes())
    assert one["page"] == {"raw_sha256": page["raw_sha256"], "receipt_sha256": PS.digest(page), "received_at": core["reserved_at"]}
    assert one["market"] == {"market_id": "2", "condition_id": T.condition(2), "token_ids": C.binary_positions(T.condition(2))}
    assert not {"reference_p0", "books", "tick"} & set(one)
    facts = json.loads((world.root / "reservations/0002/started.json").read_bytes())["facts"]
    assert facts["expires_at"] == "2026-12-26T00:00:00.000000Z" or PS.when(facts["expires_at"]) == PS.when("2026-12-26T00:00:00Z")  # the fee review ends first

    # It must be journaled as it is, then every market of it disposed of, before another one can start.
    refuses("RESERVATION_NOT_DISPOSED", world.reserve)
    assert R.next_step(world.root, world.ports)["step"] == "JOURNAL_RESERVATION"
    world.study("reserve")
    refuses("NOTHING_TO_RESERVE", world.study, "reserve")
    refuses("RESERVATION_NOT_DISPOSED", world.reserve)
    refuses("USAGE", world.study, "enrol")
    world.study("missing")
    refuses("RESERVATION_NOT_DISPOSED", world.reserve)  # stated missing, but their one price attempt is still owed
    for _ in range(2):
        world.tick(1)
        world.decide()
        world.study("decide")

    # A reservation that dies after its marker is spent. Its markets stay refused, its failure is counted, and nothing is retried.
    world.at(2000)
    venue(world, 20, 21)
    seal = R._seal

    def crash(path, value):
        if path.name == "manifest.json":
            raise KeyboardInterrupt
        seal(path, value)
    monkeypatch.setattr(R, "_seal", crash)
    with pytest.raises(KeyboardInterrupt):
        world.reserve()
    monkeypatch.setattr(R, "_seal", seal)
    refuses("RESERVATION_NOT_DISPOSED", world.reserve)
    world.study("reserve")
    world.at(2100)
    venue(world, 20, 21, 22)
    world.reserve()
    last = world.manifest("reservations", 4)["core"]
    assert [e["event_group"] for e in last["events"]] == ["event:22"] and last["selection"]["unselected"]["EVENT_GROUP_USED"] == 2
    world.study("reserve")
    found = world.verify()
    counts = found["report"]["counts"]
    assert (counts["enrolled"], counts["refused"], counts["failures"], found["uncertain"]) == (3, 2, 1, 1)

    # Deadline, kill and expiry stop before the next request; the grant and the window are checked before the marker.
    world.study("missing")
    world.tick(1)
    world.decide()
    world.study("decide")
    (world.root / "KILL").touch()
    refuses("KILL", world.reserve)
    (world.root / "KILL").unlink()
    world.at(3 * 86400)
    refuses("WINDOW_CLOSED", world.reserve)
    spent = third(tmp_path, monkeypatch, seconds=7 * 86400)
    refuses("GRANT_EXPIRED", spent.admit, "DISCOVERY")

    # Any changed identity, order, exclusion or count in the sealed reservation is found offline.
    folder = world.root / "reservations/0002"
    for name, change in (("manifest.json", lambda v: v["core"]["events"].reverse()), ("manifest.json", lambda v: v["core"]["events"][0].update(terms_sha256="0" * 64)),
                         ("selection.json", lambda v: v["unselected"].update(NOT_REACHED=0)), ("started.json", lambda v: v["facts"].update(journal=2)),
                         ("started.json", lambda v: v["facts"].update(excluded_groups=[])), ("started.json", lambda v: v["facts"].update(expires_at=T.at(0)))):
        kept = (folder / name).read_bytes()
        value = json.loads(kept)
        change(value)
        (folder / name).write_bytes(N.canonical(value) + b"\n")
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(world.root)
        (folder / name).write_bytes(kept)
    world.verify()


def test_v2_predecision_fresh_decision_capture(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(B, "verified", stand_in_verifier)
    world = third(tmp_path, monkeypatch)
    world.admit(*SCOPES)
    world.study("freeze", world.protocol)
    ordinal, priced = iter(range(1, 99)), iter(range(1, 99))

    def ahead(step: str) -> None:
        assert R.next_step(world.root, world.ports)["step"] == step

    def taken(seconds: float, *ids: int) -> None:
        world.at(seconds)
        venue(world, *ids)
        ahead("RESERVE")
        assert world.reserve()["ordinal"] == next(ordinal)
        world.study("reserve")
        ahead("PREPARE_SET_APPROVE_BATCH_REVIEW_FORECAST")

    def once(state: str, *, books: int = 2) -> dict:
        """One attempt: its state, and exactly how many books it asked for."""
        before = books_of(world)
        ahead("DECIDE")
        made = world.decide()
        assert (made["counts"], books_of(world) - before) == ({state: 1}, books) and made["ordinal"] == next(priced)
        return made
    taken(600, 1, 2)
    refuses("FORECASTS_NOT_COMMITTED", world.decide)  # no price before both forecasts stand
    commit(world, "event:1")
    refuses("FORECASTS_NOT_COMMITTED", world.decide)
    refuses("FORECAST_REPEATED", world.study, "forecast", {"forecasts": [stand_in(world, "event:1", p0="0.2")]})
    commit(world, "event:2", p0="0.5")
    assert books_of(world) == 0
    world.tick(600)

    # The next market in the frozen order, its two books, one instant, the frozen rule on the committed number.
    once("USABLE")
    refuses("DECISION_NOT_DISPOSED", world.decide)  # its journal entry comes before any other price
    ahead("JOURNAL_DECISION")
    world.study("decide")
    entry = R.load(world.root)["entries"][-1]["body"]
    manifest = world.manifest("decisions")["core"]["markets"][0]
    assert entry["event_group"] == "event:1" and entry["row"] == manifest["row"] and entry["measure"]["decision"] == "TRADE"
    assert (manifest["decision"]["grade"], len(manifest["decision"]["books"])) == ("POINT_IN_TIME_PAIR", 2)
    assert max(b["age_ms_at_decision"] for b in manifest["decision"]["books"]) <= 30_000
    once("USABLE")
    world.study("decide")
    assert R.load(world.root)["entries"][-1]["body"]["measure"]["reason"] == "EDGE_BELOW_RULE"
    refuses("NOTHING_TO_DECIDE", world.decide)

    # A changed market is never priced: its books are not even asked for. The attempt is spent and the market stays counted.
    for n, (state, change) in enumerate((("TERMS_CHANGED", dict(description="Another rule.")), ("TERMS_CHANGED", dict(orderPriceMinTickSize="0.001")),
                                         ("TERMS_CHANGED", dict(feeSchedule={"rate": "0.07", "exponent": 1, "takerOnly": True, "rebateRate": "0"})),
                                         ("MARKET_NOT_LISTED", None), ("INELIGIBLE", dict(closed=True)), (C.P2_INELIGIBLE, dict(outcomes='["No", "Yes"]')))):
        i = 10 + n
        taken(2000 + 100 * n, i)
        commit(world, f"event:{i}")
        world.tick(20)
        world.pages = [[{**m, **change} for m in world.pages[0]] if change else []]
        once(state, books=0)
        world.study("decide")
        assert (R.load(world.root)["entries"][-1]["body"]["reason"], R.load(world.root)["entries"][-1]["body"]["row"]) == (state, None)

    # Stale books, a stop inside the pair and a crash are one spent attempt each. None is asked again.
    taken(3000, 20)
    commit(world, "event:20")
    world.change = lambda b, n: dict(b, timestamp=str(world.ns // 10**6 - 31_000))
    once("STALE_AT_RECEIPT", books=1)
    world.study("decide")
    world.change = lambda b, n: b
    taken(3100, 21)
    commit(world, "event:21")
    world.response = lambda url, n: ("TIMEOUT", None) if "/book?" in url else None
    made = once("BOOK_UNUSABLE", books=1)
    world.response = None
    world.study("decide")
    assert made["stop_reason"] is not None and C.report(R.load(world.root)["state"])["counts"]["failures"] == 1
    taken(3200, 22)
    commit(world, "event:22")

    def crash(url, number):
        if "/book?" in url:
            raise KeyboardInterrupt
    world.response = crash
    with pytest.raises(KeyboardInterrupt):
        world.decide()
    world.response, _ = None, next(priced)
    refuses("DECISION_NOT_DISPOSED", world.decide)
    world.study("decide")
    assert R.load(world.root)["entries"][-1]["body"]["reason"] == "DECISION_UNCERTAIN"

    # Priced, but journaled too late: the price is not used and not read again.
    taken(3300, 23)
    commit(world, "event:23")
    once("USABLE")
    world.tick(301)
    world.study("decide")
    assert (R.load(world.root)["entries"][-1]["body"]["reason"], R.load(world.root)["entries"][-1]["body"]["measure"]) == ("DECISION_LATE", None)
    # A missing forecast keeps its market, its price attempt and its place in the denominator, and gives no measurement.
    taken(3700, 24)
    world.study("missing")
    once("USABLE")
    world.study("decide")
    assert (R.load(world.root)["entries"][-1]["body"]["reason"], R.load(world.root)["entries"][-1]["body"]["measure"]) == ("FORECAST_MISSING", None)
    # The committed number is too old when the price is read.
    taken(3800, 25)
    commit(world, "event:25")
    world.tick(3001)
    once("USABLE")
    world.study("decide")
    assert R.load(world.root)["entries"][-1]["body"]["reason"] == "FORECAST_STALE"
    # Nobody asked before the cutoff: the market is disposed of with that reason, and only then.
    taken(7000, 26)
    commit(world, "event:26")
    refuses("DECISION_STILL_POSSIBLE", world.study, "decide")
    world.tick(3600)
    refuses("CUTOFF_PASSED", world.decide)
    world.study("decide")
    # Without a forecast its absence is stated first, and no provider call is suggested for a price that cannot be read any more.
    taken(11_000, 27)
    world.tick(3600)
    ahead("JOURNAL_MISSING")
    refuses("FORECASTS_NOT_COMMITTED", world.study, "decide")
    world.study("missing")
    ahead("JOURNAL_DECISION")
    world.study("decide")

    found = world.verify()
    sequence, counts = found["report"]["sequence"], found["report"]["counts"]
    assert (sequence["reserved"], sequence["committed_before_price"], sequence["stated_missing"], sequence["undecided"]) == (16, 14, 2, 0)
    assert counts["enrolled"] == 16 and counts["missing_forecast"] == 14 and len(found["report"]["missing_forecasts"]) == 14
    assert sequence["without_measurement"] == {
        "TERMS_CHANGED": 3, "MARKET_NOT_LISTED": 1, "INELIGIBLE": 1, C.P2_INELIGIBLE: 1, "STALE_AT_RECEIPT": 1, "BOOK_UNUSABLE": 1, "DECISION_UNCERTAIN": 1,
        "DECISION_LATE": 1, "FORECAST_MISSING": 1, "FORECAST_STALE": 1, "CUTOFF_PASSED": 2}
    assert found["operations"] == {"DECISION": 14, "RESERVATION": 15} and found["uncertain"] == 1

    # Offline, a swapped price, commitment, reason or order is found.
    journal = world.root / "journal"
    for name, old, new in (("decisions/0001/manifest.json", b'"reference_p0":"0.', b'"reference_p0":"0.0'),
                           ("decisions/0001/started.json", b'"commitment_sha256":"', b'"commitment_sha256":"0'),
                           ("journal/00003.json", b'"p0":"0.9"', b'"p0":"0.8"')):
        kept = (world.root / name).read_bytes()
        assert old in kept, name
        (world.root / name).write_bytes(kept.replace(old, new))
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(world.root)
        (world.root / name).write_bytes(kept)
    assert len(list(journal.iterdir())) == len(R.load(world.root)["entries"]) and world.verify() == found

    # A recorded campaign cannot even start before the outside review of this order, whatever a caller passes.
    c = R.load(world.root)
    real = copy.deepcopy(c["state"])
    real["protocol"]["native"]["evidence_origin"], real["witnesses"] = PS.CAPTURED, {C.PRECOMMIT}
    for check in (R._reservation_check, R._decision_check):
        refuses("SEQUENCING_NOT_ACCEPTED", check, dict(c, state=real), world.ns)
    refuses("MIXED_EVIDENCE_ORIGIN", R.decide, world.root, R.Ports(), True)
    for command in ("reserve", "decide"):
        assert R.main([command, "--root", "x"]) == 1
        assert json.loads(capsys.readouterr().out) == {"status": "REFUSED", "reason": "NETWORK_NOT_ENABLED"}


def test_v2_predecision_continuity_and_admission(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(B, "verified", stand_in_verifier)
    # With no plan at all, every outside record is named once as missing, and nothing claims a right.
    assert R.main(["checklist"]) == 0
    nothing = json.loads(capsys.readouterr().out)
    assert nothing["open"] == len(nothing["items"]) and [i["state"] for i in nothing["items"] if i["item"] == "SOURCE_RIGHTS"] == ["BLOCKED_RIGHTS"] * 4
    assert {i["item"] for i in nothing["items"]} == {
        "SOURCE_RIGHTS", "FEE_REVIEW", "EGRESS_CONTROL", "SCOPE_APPROVAL", "PROVIDER_TRANSFER_RIGHTS", "NATIVE_GRANT", "PREFLIGHT_OPERATOR_RECORD",
        "SPECIALIST_OPERATOR_RECORD", "RUBRIC_COMMITMENT", "TYPED_SET_DIGEST", "SPECIALIST_ACCEPTANCE", "FORECAST_ACCEPTANCE", "OUTSIDE_WITNESS",
        "NATIVE_CONTINUITY", "EXACT_COST"}

    world = third(tmp_path, monkeypatch)
    world.admit("DISCOVERY", "CAPTURE", "CHANNEL", "STUDY")
    world.study("freeze", world.protocol)
    given = {(i["item"], i["subject"]): i["state"] for i in R.checklist(world.root, world.ports)["items"]}
    assert given[("SCOPE_APPROVAL", "CAPTURE")] == "RECORDED" and given[("SCOPE_APPROVAL", "SETTLEMENT")] == "MISSING"
    assert given[("FEE_REVIEW", None)] == "RECORDED" and given[("OUTSIDE_WITNESS", C.SEQUENCING_REVIEW)] == "MISSING"
    assert (given[("NATIVE_CONTINUITY", None)], given[("EXACT_COST", None)]) == ("BLOCKED", "UNKNOWN")
    # The fee review ends on its own date. Nothing renews it, for a request or for the list.
    late = replace(world.ports, clock_ns=lambda: N.timestamp("2026-12-26T00:00:00Z"))
    assert {i["state"] for i in R.checklist(world.root, late)["items"] if i["item"] == "FEE_REVIEW"} == {"MISSING"}

    world.at(600)
    venue(world, 1, 2)
    world.reserve()
    world.study("reserve")
    commit(world, "event:1", "event:2")
    for _ in range(2):
        world.tick(1)
        world.decide()
        world.study("decide")
    # A connection opened after the decision shows nothing about that instant; a gap is named as a gap.
    refuses("CHUNK_NOT_RECORDED", world.channel, 3)
    tokens = C.binary_positions(T.condition(1))
    world.channel(1, *(frame(event_type="book", asset_id=t, market=T.condition(1), bids=[{"price": "0.48", "size": "100"}],
                             asks=[{"price": "0.50", "size": "100"}], hash="h") for t in tokens))

    out = world.dir / "packet.json"
    before = {p: p.read_bytes() for p in world.root.rglob("*") if p.is_file()}
    said = R.review(world.root, out)
    assert {p: p.read_bytes() for p in world.root.rglob("*") if p.is_file()} == before and len(json.dumps(said)) < 300
    packet = json.loads(out.read_bytes())
    assert (said["accepted"], said["decisions"], packet["status"]) == (False, 2, "AWAITING_INDEPENDENT_REVIEW")
    # The packet puts the three uses apart and names exactly what a reviewer would have to accept for this protocol.
    assert set(packet["sequencing"]["proposal"]["uses"]) == {"development_testing", "prospective_point_in_time", "canonical_native_study"}
    assert packet["sequencing"]["subject_sha256"] == C.sequencing_subject(world.protocol) and packet["sequencing"]["recorded"] is False
    first, other = packet["decisions"]
    assert {x["state"] for x in first["stream"]["positions"]} <= {"STARTED_AFTER_DECISION", "UNNUMBERED"} and first["stream"]["covers_decision"] is False
    assert {x["state"] for x in other["stream"]["positions"]} == {"NOT_OBSERVED"}
    assert all({"raw_sha256", "receipt_sha256", "received_at", "venue_time_ms", "age_ms_at_decision"} <= set(b) for b in first["decision"]["books"])
    assert (packet["lossless_stream"]["shown"], packet["native_continuity_gate"], packet["canonical_study_acceptance"]) == (False, "BLOCKED", "MISSING")
    assert packet["decision_point"]["status"] == packet["sequencing"]["proposal"]["status"] == "PROPOSED_NOT_ACCEPTED"
    refuses("OUTPUT_OVERLAPS_INPUT", R.review, world.root, out)
    refuses("OUTPUT_OVERLAPS_INPUT", R.review, world.root, world.root / "packet.json")

    # The cost state from the same root: unknown without a receipt, and the approver cannot review it.
    assert R.cost(world.root, None)["state"] == "UNKNOWN" and R.cost(world.root, None)["kept_attempts"] == 2
    bill = {"schema_id": C.COST_SCHEMA, "campaign_id": "fixture-campaign", "release": T.RELEASE, "method_sha256": T.METHOD, "provider": "fixture provider",
            "basis": "PROVIDER_USAGE_RECORD", "rule": C.COST_RULE, "period_from": T.at(0), "period_until": T.at(3 * 86400), "charge_usd": "0.2",
            "overhead_usd": "0.05", "document_sha256": "1" * 64, "reviewer": "fixture cost reviewer", "review_record_sha256": "2" * 64,
            "reviewed_at": T.at(4 * 86400), "consumers": [{"campaign_id": "fixture-campaign", "completed": 2, "failed": 1, "refused": 0}]}
    billed = R.cost(world.root, world.file(bill))
    assert (billed["state"], billed["evidenced_allocation_usd"], billed["native_cost_gate"]) == ("ALLOCATION_PROPOSED_NOT_ACCEPTED", "0.25", "UNKNOWN")
    refuses("REVIEWER_NOT_INDEPENDENT", R.cost, world.root, world.file({**bill, "reviewer": "fixture owner"}))
    refuses("COST_ATTEMPTS_OMITTED", R.cost, world.root, world.file({**bill, "consumers": [{**bill["consumers"][0], "completed": 1, "failed": 0}]}))

    # Neither the packet, the list nor the cost moved a gate.
    gates = {g["gate"]: g["state"] for g in world.verify()["report"]["gates"]}
    assert (gates["NATIVE_CONTINUITY"], gates["CANONICAL_STUDY_ACCEPTANCE"], gates["ALL_COSTS_AND_EXACT_FEES"]) == ("MISSING",) * 3
    # Holdout before the native embargo has passed is refused by the native rule itself.
    early = T.protocol_v3()
    early["native"]["split"]["development_end"] = "2026-12-01T00:00:00Z"
    refuses("PROTOCOL_EMBARGO_INVALID", C.validate_protocol, early)
    # Older roots have no such packet.
    old = second(tmp_path, monkeypatch)
    old.admit("DISCOVERY", "CAPTURE")
    refuses("THIRD_VERSION_ONLY", R.review, old.root, old.dir / "packet.json")
    refuses("OPERATION_INVALID", old.reserve)


# ------------------------------------------------------------------ development version: census, then one finite rehearsal


DEVELOPMENT_BUDGETS = {s: {"operations": n, **{k: n * v for k, v in each.items()}, "per_operation": each} for s, n, each in (
    ("DISCOVERY", 30, {"requests": 20, "bytes": 24 * C.MIB, "seconds": 240}), ("CAPTURE", 6, {"requests": 8, "bytes": 16 * C.MIB, "seconds": 240}),
    ("CHANNEL", 1, {"requests": 1, "bytes": 8 * C.MIB, "seconds": 300}), ("SETTLEMENT", 3, C.CEILINGS["SETTLEMENT"]), ("STUDY", 1, C.CEILINGS["STUDY"]))}


def development(tmp_path, monkeypatch, *, cohort: str = "UP_TO_2H", sets: tuple = (1, 2), budgets: dict | None = None, **plan) -> World:
    """An empty development root with its own plan and protocol. No holdout document exists anywhere."""
    world = World(tmp_path, monkeypatch, policy=T.fee_policy(), budgets=budgets or DEVELOPMENT_BUDGETS,
                  protocol=lambda policy, **native: T.protocol_development(policy, cohort=cohort, sets=sets, **native), **plan)
    world.plan.update(schema_id=C.PLAN_SCHEMA_DEVELOPMENT, purpose=C.DEVELOPMENT_PURPOSE, cohorts=list(C.COHORTS))
    return world


def listed(world: World, rows: list) -> None:
    """A venue that answers the real end-date filter and offset, in a stable order."""
    world.pages = [rows]

    def answer(url: str, _number: int):
        if "/markets?" not in url:
            return None
        asked = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        inside = [m for m in rows if type(m.get("endDate")) is not str or N.timestamp(asked["end_date_min"]) <= N.timestamp(m["endDate"]) <= N.timestamp(asked["end_date_max"])]
        return "HTTP_2XX", json.dumps(inside[int(asked["offset"]):][:100]).encode()
    world.response = answer


def begun(world: World) -> World:
    world.admit(*SCOPES)
    world.study("start", {"protocol": world.protocol, "review": None})
    return world


def census(world: World, cohort: str) -> dict:
    return R._attempt(world.root, "CENSUS", world.ports, True, cohort)


def test_v2_development_market_supply(tmp_path, monkeypatch, capsys):
    world = development(tmp_path, monkeypatch, budgets={**DEVELOPMENT_BUDGETS})
    world.at(0)
    hour = 3600
    yes = dict(YES_NO)
    rows = [market(1, hour, **yes), market(2, hour, event=1, **yes), market(3, hour), market(4, hour, outcomes='["No", "Yes"]'), market(5, 600, **yes),
            market(6, hour, description="", **yes), market(7, hour, description="r" * 3001, **yes), market(8, hour, events=[], **yes),
            market(9, hour, negRisk=True, **yes), market(10, hour, version="v1", **yes), market(11, hour, active=False, **yes),
            market(12, hour, secondsDelay=1, **yes), market(13, hour, secondsDelay="soon", **yes), market(14, hour, feeSchedule=None, **yes),
            market(15, hour + 1, conditionId="0x02" + T.condition(15)[4:], **yes),
            market(20, 5 * hour, event=1, **yes), market(21, 2 * hour, **yes), market(22, 4 * hour, **yes), market(30, 48 * hour, **yes),
             market(23, 10 * hour, **yes), market(23, 14 * hour, **yes), market(24, 20 * hour, feeSchedule={"rate": 0.05, "exponent": 1, "takerOnly": True, "rebateRate": 0}, **yes)]
    rows += [dict(rows[0])]  # the source repeats one row
    listed(world, rows)
    refuses("DEVELOPMENT_PLAN_ONLY", census, _second_root(tmp_path, monkeypatch), "UP_TO_2H")
    world.admit("DISCOVERY")  # a census needs no price scope, no study and no protocol
    refuses("COHORT_INVALID", census, world, "ANY")
    refuses("COHORT_INVALID", census, world, None)
    assert R.supply(world.root)["supply"] is None

    made = census(world, "UP_TO_2H")
    assert (made["status"], made["role"], made["stop_reason"], made["counts"]["SLICES_COMPLETE"]) == ("CENSUS_RECORDED", "DEVELOPMENT", None, 1)
    refuses("CENSUS_COMPLETE", census, world, "UP_TO_2H")
    made = census(world, "OVER_2H_TO_24H")
    assert made["counts"]["PAGES"] == 11 and books_of(world) == 0
    found = R.supply(world.root)["supply"]
    short, longer = found["cohorts"]["UP_TO_2H"], found["cohorts"]["OVER_2H_TO_24H"]
    # Each row is counted once, with one reason, and the counts add up.
    assert short["excluded"] == {C.P2_INELIGIBLE: 2, "LEAD_TOO_SHORT": 1, "RULE_TEXT_MISSING": 1, C.P2_RULE_REASON: 1, "EVENT_IDENTITY_AMBIGUOUS": 1,
                                 "NEG_RISK_UNSUPPORTED": 1, "IDENTITY_UNKNOWN": 1, "STATUS_NOT_ACTIVE": 1, "ID_LAYOUT_UNSUPPORTED": 1}
    assert (short["raw_rows"], short["unique_rows"], short["repeated_rows"], short["changed_between_reads"]) == (17, 16, 1, 0)
    assert sum(short["excluded"].values()) + short["eligible_markets"] == short["unique_rows"]
    assert (short["eligible_markets"], short["eligible_groups"]) == (6, 5)  # two markets of one event are one independent group
    assert short["delay"] == {"NONE": 4, "POSITIVE": 1, "UNKNOWN": 1} and sum(short["fee"].values()) == 6 and short["fee"]["UNKNOWN"] == 1
    assert short["groups_without_delay_and_with_an_exact_cent"] == 2 and short["pagination_complete"]
    # The row exactly on the bound is listed by both filters. It belongs to the first cohort only.
    # One id with two different rows in two filters is a conflict, as it is inside one filter; a numeric fee rate keeps its value.
    assert longer["excluded"] == {"OUTSIDE_COHORT": 1, "PAGE_CONFLICT": 1} and (longer["eligible_markets"], longer["eligible_groups"]) == (3, 3)
    assert longer["fee"] == {"EXACT_AT_SOME_CENTS": 3} and longer["pagination_complete"]
    assert (found["rows_in_several_cohorts"], found["groups_in_several_cohorts"], found["distinct_eligible_groups"]) == (1, 1, 7)
    assert found["not_read"] == ["OVER_24H_TO_7D"] and found["claim"] == "DEVELOPMENT_COUNTS_NOT_REPRESENTATIVE"
    assert found["external_universe_completeness"] == "UNPROVEN" and not any(x in json.dumps(found) for x in ("event:", "0x01", "midpoint"))

    # Seven days are 72 filters. One operation reads at most its page limit, the next one goes on where it stopped, and the plan ends it.
    parts = [census(world, "OVER_24H_TO_7D") for _ in range(4)]
    assert [p["counts"]["PAGES"] for p in parts] == [20, 20, 20, 12]
    refuses("CENSUS_COMPLETE", census, world, "OVER_24H_TO_7D")
    week = R.supply(world.root)["supply"]["cohorts"]["OVER_24H_TO_7D"]
    assert week["slices"] == {"total": 72, "read": 72, "complete": 72} and week["eligible_groups"] == 1
    checked = world.verify()
    assert checked["supply"] == R.supply(world.root)["supply"] and checked["qualifies_for_holdout"] is False and checked["report"] is None
    assert R.main(["supply", "--root", str(world.root)]) == 0 and str(world.dir) not in capsys.readouterr().out
    for name, change in (("manifest.json", lambda v: v["core"].update(next_slice=None)), ("manifest.json", lambda v: v["core"]["counts"].update(ROWS=0)),
                         ("started.json", lambda v: v["facts"].update(first_slice=5)), ("started.json", lambda v: v["facts"].update(cohort="UP_TO_2H")),
                         ("started.json", lambda v: v["facts"].update(anchor_ns=v["facts"]["anchor_ns"] + NS))):
        path = world.root / "census/0003" / name
        kept = path.read_bytes()
        value = json.loads(kept)
        change(value)
        path.write_bytes(N.canonical(value) + b"\n")
        with pytest.raises((PS.StudyStop, ValueError)):
            R.verify(world.root)
        path.write_bytes(kept)

    # A cut-off page list is partial and says so; a failed page is not asked again; a census that takes too long ends.
    crowded = development(tmp_path, monkeypatch)
    crowded.plan["limits"] = crowded.protocol["limits"] = {**crowded.plan["limits"], "max_pages": 3}
    listed(crowded.at(0), [market(i, hour, **yes) for i in range(1, 401)])
    crowded.admit("DISCOVERY")
    assert census(crowded, "UP_TO_2H")["counts"] == {"PAGES": 3, "ROWS": 300, "SLICES_COMPLETE": 0}
    refuses("CENSUS_COMPLETE", census, crowded, "UP_TO_2H")
    partial = R.supply(crowded.root)["supply"]["cohorts"]["UP_TO_2H"]
    assert (partial["pagination_complete"], partial["slices"], partial["eligible_groups"]) == (False, {"total": 1, "read": 1, "complete": 0}, 300)
    crowded.response = lambda url, n: ("HTTP_5XX", None)
    assert census(crowded, "OVER_2H_TO_24H")["stop_reason"] == "RESPONSE_UNAVAILABLE_OR_INVALID"
    assert crowded.manifest("census", 2)["core"]["next_slice"] == 1
    crowded.tick(C.CENSUS_SECONDS)
    refuses("CENSUS_OVER", census, crowded, "OVER_2H_TO_24H")
    crowded.verify()

    # A rehearsal names one cohort before capture. It takes the earliest usable cutoffs, then market id, and replaces nothing.
    rehearsal = begun(development(tmp_path, monkeypatch, cohort="OVER_2H_TO_24H")).at(0)
    listed(rehearsal, [market(41, 9 * hour, **yes), market(40, 9 * hour, **yes), market(42, 3 * hour), market(43, hour, **yes), market(44, 30 * hour, **yes),
                       market(45, 5 * hour, event=40, **yes), market(46, 6 * hour, secondsDelay=3, **yes)])
    rehearsal.reserve()
    core = rehearsal.manifest("reservations")["core"]
    assert [e["market"]["market_id"] for e in core["events"]] == ["45"] and core["selection"]["cohort"] == "OVER_2H_TO_24H"
    assert core["selection"]["unselected"][C.P2_INELIGIBLE] == 1 and core["selection"]["unselected"]["EVENT_GROUP_REPEATED"] == 1
    assert core["selection"]["pagination_complete"] and len(core["selection"]["slices"]) == 11 and books_of(rehearsal) == 0
    # A delay is no reason to pick another market: it stays in the fixed order and is judged later.
    assert core["selection"]["unselected"]["NOT_REACHED"] == 2
    narrow = development(tmp_path, monkeypatch, cohort="OVER_24H_TO_7D")
    narrow.plan["cohorts"] = ["UP_TO_2H"]
    narrow.admit(*SCOPES)
    refuses("PROTOCOL_NOT_OF_THIS_PLAN", narrow.study, "start", {"protocol": narrow.protocol, "review": None})
    for cohorts in ([], ["UP_TO_2H", "UP_TO_2H"], ["OVER_2H_TO_24H", "UP_TO_2H"], ["ANY"], "UP_TO_2H"):
        refuses("COHORT_INVALID", C.validate_plan, {**world.plan, "cohorts": cohorts})
    wide = copy.deepcopy(world.plan)
    wide["budgets"]["DISCOVERY"].update(operations=41)
    refuses("BUDGET_ABOVE_CEILING", C.validate_plan, wide)


def _second_root(tmp_path, monkeypatch) -> World:
    old = third(tmp_path, monkeypatch)
    old.admit("DISCOVERY", "CAPTURE")
    return old


def test_v2_development_decision_diagnostics(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(B, "verified", stand_in_verifier)
    world = development(tmp_path, monkeypatch)
    venue(world, 1)
    world.admit(*SCOPES)
    for call in (world.reserve, world.decide):
        refuses("REHEARSAL_NOT_STARTED", call)
    assert world.urls == [] and R.next_step(world.root, world.ports)["step"] == "REVIEW_AND_START"
    world.study("start", {"protocol": world.protocol, "review": None})
    refuses("WINDOW_CLOSED", world.reserve)

    # One market first. Its delay is published as one second, so the native rule refuses and no diagnostic puts a price on that second.
    world.at(600)
    venue(world, 1, 2, secondsDelay=1)
    assert world.reserve()["counts"] == {"RESERVED": 1}
    assert R.next_step(world.root, world.ports)["step"] == "JOURNAL_RESERVATION"
    world.study("reserve")
    refuses("FORECASTS_NOT_COMMITTED", world.decide)
    commit(world, "event:1")
    world.tick(1)
    assert R.next_step(world.root, world.ports)["step"] == "DECIDE"
    books = books_of(world)
    assert world.decide()["counts"] == {"USABLE": 1} and books_of(world) == books + 2
    refuses("DECISION_NOT_DISPOSED", world.decide)
    world.study("decide")
    refuses("NOTHING_TO_DECIDE", world.decide)  # one price per market
    one = R.verify(world.root)["report"]["decisions"][0]
    assert (one["forecast"], one["decision"], one["reason"]) == ("COMMITTED", "REFUSED", "DELAY_NOT_MODELED")
    assert one["diagnostics"]["delay"] == {"state": "POSITIVE", "seconds": 1, "cost": "UNKNOWN"}
    assert one["diagnostics"]["margin_basis"] == "OBSERVED_BOOK_WITHOUT_THE_UNKNOWN_COST_OF_THE_DELAY"
    assert one["diagnostics"]["claim"] == "DIAGNOSTIC_ONLY_NOT_AN_EXECUTION" and not {"filled", "payout", "pnl"} & set(one["diagnostics"])

    # Then two: one without a forecast, one whose rule changes after it. Both stay counted, and nothing takes their place.
    world.at(2000)
    venue(world, 5, 6, 7)
    assert world.reserve()["counts"] == {"RESERVED": 2}
    world.study("reserve")
    commit(world, "event:6")
    world.study("missing")
    world.tick(1)
    world.pages = [[{**m, "description": m["description"] + " Amended."} if str(m["id"]) == "6" else m for m in world.pages[0]]]
    for state in ("USABLE", "TERMS_CHANGED"):
        assert world.decide()["counts"] == {state: 1}
        world.study("decide")
        world.tick(1)
    refuses("REHEARSAL_SETS_USED", world.reserve)
    refuses("REHEARSAL_NOT_FINISHED", world.settle, True)
    assert R.next_step(world.root, world.ports)["step"] == "FINISH"
    world.study("finish")
    assert R.next_step(world.root, world.ports)["step"] == "VERIFY"
    refuses("REHEARSAL_FINISHED", world.reserve)
    found = world.verify()
    report = found["report"]
    assert report["sequence"] == {"reserved": 3, "committed_before_price": 2, "stated_missing": 1, "priced": 2, "undecided": 0,
                                  "without_measurement": {"FORECAST_MISSING": 1, "TERMS_CHANGED": 1}}
    assert [d["diagnostics"] is None for d in report["decisions"]] == [False, False, True]
    assert report["decisions"][1]["diagnostics"]["sides"][0]["modelled_margin_per_share"] is None  # no forecast, no margin
    assert report["cost"] == {"native_receipt": "UNKNOWN", "native_cost_gate": "UNKNOWN", "rule": C.COST_RULE} and R.cost(world.root, None)["state"] == "UNKNOWN"
    assert report["delay_evidence"]["status"] == "REQUIRED_NOT_AVAILABLE"
    assert found["settlements"] == {"NOT_OBSERVED": 3} and found["qualifies_for_holdout"] is False

    # Payouts are read only now, and only as development.
    world.at(3 * 3600)
    assert R.next_step(world.root, world.ports)["step"] == "SETTLE"
    refuses("DEVELOPMENT_NEVER_QUALIFIES", world.settle)
    world.chain.events = [(T.condition(1), (1_000_000, 0), START + 10_000 * NS, 1)]
    world.settle(True)
    assert world.verify()["settlements"] == {"FINAL_FULL": 1, "NOT_OBSERVED": 2}
    refuses("DEVELOPMENT_NEVER_QUALIFIES", R.develop, world.root, world.file({}), world.dir / "rows.json")

    # Fee states are told apart: exact, bounded by rounding, unknown. A bounded fee never becomes a charge, and the rule still refuses it.
    native = world.protocol["native"]
    exact, bounded = T.row(1, 0), T.row(1, 0, books=[T.book("0.48", T.level("0.51")), T.book("0.48", T.level("0.51"))])
    unknown = copy.deepcopy(exact)
    unknown["books"][0]["asks"][0].update(fee=None, fee_upper=None)
    fees = {name: C.decision_diagnostics(native, row, "0.9")["sides"][0] for name, row in (("EXACT", exact), ("BOUNDED", bounded), ("UNKNOWN", unknown))}
    assert {k: v["fee"]["state"] for k, v in fees.items()} == {k: k for k in fees}
    true = D("0.05") * D("0.51") * D("0.49") * 10
    assert D(fees["BOUNDED"]["fee"]["lower"]) < true < D(fees["BOUNDED"]["fee"]["upper"])
    assert fees["EXACT"]["fee"] == {"state": "EXACT", "lower": "0.125", "upper": "0.125"} and fees["UNKNOWN"]["modelled_margin_per_share"] is None
    assert (C.measure(native, bounded, "0.9")["reason"], C.measure(native, unknown, "0.9")["reason"]) == ("FEE_NOT_EXACT",) * 2
    # 0.9 against ten shares at 0.5 and a fee of 0.0125 each; every stated adverse step costs exactly that much.
    assert fees["EXACT"]["modelled_margin_per_share"] == {"0": "0.3875", "0.01": "0.3775", "0.03": "0.3575", "0.05": "0.3375"}
    other = C.decision_diagnostics(native, exact, "0.9")["sides"][1]
    assert other["modelled_margin_per_share"]["0"] == "-0.4125" and (other["spread"], other["visible_ask_shares"]) == ("0.02", "100")
    thin = C.decision_diagnostics(native, T.row(1, 0, books=[T.book("0.48", T.level("0.5", "4")), T.book()]), "0.9")["sides"][0]
    assert (thin["covers_size"], thin["visible_ask_shares"], thin["modelled_margin_per_share"]) == (False, "4", None)
    split = C.decision_diagnostics(native, T.row(1, 0, books=[T.book("0.48", T.level("0.5", "4"), T.level("0.6", "50")), T.book()]), "0.9")["sides"][0]
    assert split["principal"] == "5.6" and split["fee"]["state"] == "EXACT" and split["fee"]["upper"] == "0.122"
    # Parts of a share are rounded per level: 9.9999 at 0.0125 is 0.12499875 and may be charged as 0.125, so both ends go outward.
    part = C.decision_diagnostics(native, T.row(1, 0, books=[T.book("0.48", T.level("0.5", "9.9999"), T.level("0.6", "50")), T.book()]), "0.9")["sides"][0]
    assert part["fee"] == {"state": "BOUNDED", "lower": "0.12489", "upper": "0.12501"}
    assert C.decision_diagnostics(native, T.row(1, 0, seconds_delay=None), "0.9")["delay"] == {"state": "UNKNOWN", "seconds": None, "cost": "UNKNOWN"}

    # A stale book and a price that is journaled too late are spent attempts of their own.
    late = begun(development(tmp_path, monkeypatch, sets=(1, 2))).at(600)
    venue(late, 1)
    late.reserve()
    late.study("reserve")
    commit(late, "event:1")
    late.change = lambda body, n: {**body, "timestamp": str(int(body["timestamp"]) - 31_000)}
    assert late.decide()["counts"] == {"STALE_AT_RECEIPT": 1}
    late.study("decide")
    late.change = lambda body, n: body
    venue(late, 2, 3)
    late.reserve()
    late.study("reserve")
    commit(late, "event:2", "event:3")
    late.decide()
    late.tick(301)
    late.study("decide")
    late.at(4300)
    assert R.next_step(late.root, late.ports)["step"] == "JOURNAL_DECISION"
    late.study("decide")
    late.study("finish")
    assert late.verify()["report"]["sequence"]["without_measurement"] == {"CUTOFF_PASSED": 1, "DECISION_LATE": 1, "STALE_AT_RECEIPT": 1}

    # The native planning command, from one private file and without a root.
    given = late.file({"workflow": T.WORKFLOW_V3, "seconds_per_request": "1", "groups": {"UP_TO_2H": 3}})
    capsys.readouterr()
    assert R.main(["power", "--input", str(given)]) == 0 and json.loads(capsys.readouterr().out)["targets"][0]["supply"]["UP_TO_2H"]["looks"] == 75
    assert R.main(["power"]) == 1 and json.loads(capsys.readouterr().out)["reason"] == "USAGE"
