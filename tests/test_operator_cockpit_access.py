"""S10-CAP-FINAL-CONTROL-CENTER-01 R009 and R010: owner sign-in and the rules for hosts, proxies, origins and commands.

Every secret here is made in the test; none of them opens anything."""
from __future__ import annotations

import asyncio
import http.client
import json
import logging
import os
from pathlib import Path
import re
import shutil
import socket
import socketserver
import ssl
import subprocess
import threading
import time

from fastapi.testclient import TestClient
import pytest
import uvicorn

import src.operator_cockpit as cockpit
from src import operator_cockpit_access as access
from src import operator_cockpit_stream as stream

LOCAL, PUBLIC = "127.0.0.1:8000", "center.example.net"
ORIGIN = f"https://{PUBLIC}"


class Owner:
    """One cockpit with an owner file, and calls with exact headers."""

    def __init__(self, tmp_path, monkeypatch, *, public: str | None = ORIGIN, days: int = 30, **config) -> None:
        self.file = tmp_path / "owner.json"
        self.secret = access.new_owner_file(self.file, "owner-1", days)
        self.now = 1000.0
        monkeypatch.setattr(access, "_monotonic", lambda: self.now)
        self.app = cockpit.create_app(cockpit.CockpitConfig(None, None, owner_access_path=self.file, owner_public_origin=public, **config))
        self.client = TestClient(self.app)

    def call(self, method: str, path: str, host: str = LOCAL, *, cookie: str | None = None, csrf: str | None = None, headers=(), body: object = None):
        origin = ORIGIN if host == PUBLIC else f"http://{host}"
        sent = [("host", host)]
        if method == "POST" and not any(name == "origin" for name, _ in headers):
            sent.append(("origin", origin))
        if cookie is not None:
            sent.append(("cookie", f"cc_owner={cookie}"))
        if csrf is not None:
            sent.append(("x-control-center-csrf", csrf))
        if body is not None:
            sent.append(("content-type", "application/json"))
        self.client.cookies.clear()
        content = None if body is None else body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        return self.client.request(method, path, headers=[*sent, *((n, v) for n, v in headers if v is not None)], content=content)

    def sign_in(self, host: str = LOCAL) -> tuple[str, str]:
        answer = self.call("POST", "/api/chat/session", host, body={"secret": self.secret})
        assert answer.status_code == 200, answer.text
        return re.match(r"cc_owner=([^;]+);", answer.headers["set-cookie"]).group(1), answer.json()["csrf"]

    def code(self, *args, **more) -> tuple[int, str]:
        answer = self.call(*args, **more)
        return answer.status_code, answer.json()["error"]["code"]


@pytest.fixture
def owner(tmp_path, monkeypatch) -> Owner:
    return Owner(tmp_path, monkeypatch)


# ------------------------------------------------------------------ R009

def test_owner_access_is_off_by_default_and_fails_closed(tmp_path, monkeypatch, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    off = TestClient(cockpit.create_app(cockpit.CockpitConfig(None, None)))
    status = off.get("/api/chat/status").json()
    assert status["state"] == "OFF" and status["owner_access"] is False and status["session"] is None
    assert not any(p["met"] for p in status["prerequisites"])
    here = {"origin": "http://testserver"}
    # Without the access file nobody can sign in, and there is nothing to read.
    refused = off.post("/api/chat/session", json={"secret": "x"}, headers=here)
    assert (refused.status_code, refused.json()) == (403, {"error": {"code": "OWNER_ACCESS_OFF"}})
    assert off.get("/api/chat/requests").json() == {"error": {"code": "OWNER_SESSION_REQUIRED"}}

    owner = Owner(tmp_path, monkeypatch)
    for body, code in ((b"", "INVALID_INPUT"), (b"[]", "INVALID_INPUT"), ({"secret": 5}, "INVALID_INPUT"), ({"secret": owner.secret, "x": 1}, "INVALID_INPUT"),
                       ({}, "INVALID_INPUT"), (b'{"secret":"a","secret":"b"}', "INVALID_INPUT"), ({"secret": "x" * 1100}, "INVALID_INPUT"), ({"secret": "\u00e9"}, "INVALID_INPUT"),
                       ({"secret": "wrong"}, "SECRET_WRONG"), ({"secret": ""}, "SECRET_WRONG"), ({"secret": owner.secret + " "}, "SECRET_WRONG")):
        assert owner.code("POST", "/api/chat/session", body=body)[1] == code, body
    assert owner.code("POST", "/api/chat/session?x=1", body={"secret": owner.secret})[1] == "INVALID_INPUT"
    assert owner.code("POST", "/api/chat/session", headers=[("content-type", "text/plain")]) == (400, "INVALID_INPUT")
    cookie, csrf = owner.sign_in()  # a right secret ends the count of wrong ones
    assert owner.call("GET", "/api/chat/status", cookie=cookie).json()["session"]["csrf"] == csrf
    assert owner.call("GET", "/api/chat/status").json()["session"] is None and owner.call("GET", "/api/chat/status").json()["prerequisites"] is None

    # Five wrong secrets in a row: not even the right one for 300 seconds.
    assert [owner.code("POST", "/api/chat/session", body={"secret": "no"})[1] for _ in range(6)] == ["SECRET_WRONG"] * 5 + ["SIGN_IN_LOCKED"]
    owner.now += 299
    assert owner.code("POST", "/api/chat/session", body={"secret": owner.secret}) == (429, "SIGN_IN_LOCKED")
    owner.now += 1
    owner.sign_in()

    said = " ".join(r.getMessage() for r in caplog.records) + repr(access.OwnerAccess(owner.file, ORIGIN)) + repr(access.read_owner(owner.file))
    assert owner.secret not in owner.file.read_text() and all(s not in said for s in (owner.secret, cookie, csrf, access._digest(owner.secret)))
    assert repr(access.OwnerAccess(owner.file, ORIGIN)) == "OwnerAccess(on=True)"


def test_a_session_ends_by_time_revoke_number_and_file(owner) -> None:
    def alive(cookie) -> bool:
        return owner.call("GET", "/api/chat/status", cookie=cookie).json()["session"] is not None

    cookie, csrf = owner.sign_in()
    for _ in range(3):
        owner.now += 1799
        assert alive(cookie)  # each request keeps it for thirty minutes more
    owner.now += 1800
    assert not alive(cookie)
    cookie, csrf = owner.sign_in()
    for _ in range(16):
        owner.now += 1799
        assert alive(cookie)
    owner.now += 8 * 3600 - 16 * 1799  # eight hours after the sign-in, whatever was used
    assert not alive(cookie)

    kept = [owner.sign_in() for _ in range(5)]
    assert [alive(c) for c, _ in kept] == [False, True, True, True, True]
    cookie, csrf = kept[1]
    answer = owner.call("POST", "/api/chat/session/revoke", cookie=cookie, csrf=csrf)
    assert answer.json() == {"revoked": True} and "Max-Age=0" in answer.headers["set-cookie"] and answer.headers["cache-control"] == "no-store"
    assert [alive(c) for c, _ in kept] == [False, False, True, True, True]
    assert not alive("x" * 43) and owner.call("GET", "/api/chat/status", headers=[("cookie", f"cc_owner={kept[2][0]}; cc_owner={kept[3][0]}")]).json()["session"] is None

    good = owner.file.read_text()
    for changed in (good.replace("owner-1", "owner-2"), "{}", "", good + " "):
        assert alive(owner.sign_in()[0])
        cookie = owner.sign_in()[0]
        owner.file.write_text(changed)
        assert not alive(cookie)
        owner.file.write_text(good)
        assert not alive(cookie)  # it does not come back with the file
    cookie = owner.sign_in()[0]
    owner.file.unlink()
    assert not alive(cookie) and owner.code("POST", "/api/chat/session", body={"secret": owner.secret}) == (403, "OWNER_ACCESS_OFF")


def test_the_owner_file_is_closed_short_lived_and_made_once(tmp_path, monkeypatch, capsys) -> None:
    path = tmp_path / "owner.json"
    secret = access.new_owner_file(path, "owner-1", 90)
    assert len(secret) == 43 and access.read_owner(path).owner_id == "owner-1"
    with pytest.raises(FileExistsError):
        access.new_owner_file(path, "owner-1", 90)
    good = json.loads(path.read_text())
    moment = lambda days: time.strftime(access._MOMENT, time.gmtime(time.time() + days * 86400))  # noqa: E731
    for change in ({"schema": "x"}, {"owner_id": "a b"}, {"owner_id": 1}, {"secret_sha256": "A" * 64}, {"not_after": moment(-1)}, {"not_after": moment(91)}, {"not_after": "2026-1-1T00:00:00Z"},
                   {"not_after": "soon"}, {"more": "x"}):
        path.write_text(json.dumps({**good, **change}))
        assert access.read_owner(path) is None, change
    path.write_text(json.dumps(good)[:-1] + ', "owner_id": "owner-1"}')
    assert access.read_owner(path) is None
    path.write_text(json.dumps(good) + " " * 5000)
    assert access.read_owner(path) is None
    path.write_text(json.dumps(good))
    assert access.read_owner(path) is not None and access.read_owner(tmp_path) is None and access.read_owner(tmp_path / "none") is None
    os.link(path, tmp_path / "second.json")
    assert access.read_owner(path) is None
    (tmp_path / "second.json").unlink()
    if os.name == "posix":
        path.chmod(0o640)
        assert access.read_owner(path) is None
        path.chmod(0o600)
        (tmp_path / "link.json").symlink_to(path)
        assert access.read_owner(tmp_path / "link.json") is None
        assert (tmp_path / "owner.json").stat().st_mode & 0o777 == 0o600
    # The command needs a terminal, tells the secret once and refuses a path that exists.
    with pytest.raises(SystemExit):
        access.main(["--new", str(tmp_path / "new.json"), "--owner-id", "owner-1"])
    assert "TERMINAL_REQUIRED" in capsys.readouterr().err and not (tmp_path / "new.json").exists()
    for name in ("stdin", "stdout"):
        monkeypatch.setattr(access.sys, name, type("Terminal", (), {"isatty": lambda self: True, "write": lambda self, text: said.append(text), "flush": lambda self: None})())
    said: list[str] = []
    assert access.main(["--new", str(tmp_path / "new.json"), "--owner-id", "owner-1", "--days", "7"]) == 0
    told = "".join(said).split()[-1]
    assert access._digest(told) == json.loads((tmp_path / "new.json").read_text())["secret_sha256"]
    for argv in (["--new", str(path), "--owner-id", "owner-1"], ["--new", str(tmp_path / "x.json"), "--owner-id", "a b"], ["--new", str(tmp_path / "x.json"), "--owner-id", "a", "--days", "91"]):
        with pytest.raises(SystemExit):
            access.main(argv)
    assert not (tmp_path / "x.json").exists()


def test_a_stream_ends_with_its_owner_session(tmp_path, monkeypatch) -> None:
    owner = Owner(tmp_path, monkeypatch, streaming_enabled=True)
    cookie, csrf = owner.sign_in()

    async def tick(_seconds) -> None:
        ticks.append(1)
        if len(ticks) == 3:
            owner.now += 1800  # nobody used the session; the stream itself does not keep it alive
        assert len(ticks) < 9, "the stream outlived its session"

    ticks: list[int] = []
    monkeypatch.setattr(stream, "_sleep", tick)
    answer = owner.call("GET", "/api/stream/events?family=paper", cookie=cookie)
    assert answer.status_code == 200 and len(ticks) == 3 and answer.text.count("event:") + answer.text.count("data:") >= 3


# ------------------------------------------------------------------ R010

def test_hosts_proxies_origins_and_commands_follow_the_table(owner) -> None:
    cookie, csrf = owner.sign_in()
    far, far_csrf = owner.sign_in(PUBLIC)
    signed, far_signed = dict(cookie=cookie, csrf=csrf), dict(cookie=far, csrf=far_csrf)
    read = "/api/stream/status"
    # 1. The host.
    for host in ("evil.example", "127.0.0.1", "localhost", "127.0.0.1:8000.evil.example", "center.example.net.evil.example", "center.example.net:444", "0.0.0.0:8000", "[::1]:8000", "127.0.0.2:8000", ""):
        assert owner.code("GET", read, host, **signed) == (421, "HOST_REFUSED"), host
    assert owner.call("GET", read).status_code == 200 and owner.call("GET", read, "localhost:1").status_code == 200 and owner.call("GET", read, "LOCALHOST:1").status_code == 200
    # 2. A proxy in front of the local name, whatever it says about anybody.
    for name in ("Forwarded", "X-Forwarded-For", "x-forwarded-host", "X-Forwarded-Proto", "X-Real-IP", "Via", "Tailscale-User-Login", "tailscale-user-name"):
        assert owner.code("GET", read, headers=[(name, "owner-1")], **signed) == (403, "PROXY_REFUSED"), name
        assert owner.code("POST", "/api/chat/session", headers=[(name, "x")], body={"secret": owner.secret}) == (403, "PROXY_REFUSED")
    # 3. The public name needs a session for everything but the status and the sign-in; a header gives none.
    for path in (read, "/api/paper/summary", "/api/ops/portfolio", "/api/health", "/api/chat/requests", "/api/unknown", "/api/commands/status"):
        assert owner.code("GET", path, PUBLIC, headers=[("Tailscale-User-Login", "owner@example.net"), ("X-Forwarded-User", "owner-1"), ("Authorization", "Bearer x")]) == (401, "OWNER_SESSION_REQUIRED"), path
    assert owner.call("GET", read, PUBLIC, cookie=far, headers=[("X-Forwarded-For", "203.0.113.5")]).status_code == 200
    assert owner.call("GET", "/api/chat/status", PUBLIC).json()["prerequisites"] is None
    # 4. Commands stay on the computer.
    for method, path in (("GET", "/api/commands/status"), ("POST", "/api/commands/session"), ("POST", "/api/commands/session/revoke"), ("POST", "/api/commands/execute"), ("GET", "/api/commands"), ("PUT", "/api/commandsx")):
        assert owner.code(method, path, PUBLIC, **far_signed) == (403, "COMMANDS_LOCAL_ONLY"), path
    assert owner.call("GET", "/api/commands/status").json()["commands_enabled"] is False
    # 5. The origin of a question, before its session.
    for host, right, wrong in ((LOCAL, signed, ("https://evil.example", "null", "", "http://localhost:8000", "https://127.0.0.1:8000", "http://127.0.0.1:8000/", None)),
                               (PUBLIC, far_signed, ("http://center.example.net", "https://center.example.net:443", "https://evil.example", None))):
        for origin in wrong:
            for auth in (right, {}):
                expected = (401, "OWNER_SESSION_REQUIRED") if host == PUBLIC and not auth else (403, "ORIGIN_REFUSED")
                assert owner.code("POST", "/api/chat/requests", host, headers=[("origin", origin)], body={}, **auth) == expected, (host, origin)
            assert owner.code("POST", "/api/chat/session", host, headers=[("origin", origin)], body={"secret": owner.secret}) == (403, "ORIGIN_REFUSED")
        for site in ("cross-site", "same-site", "none", "SAME-ORIGIN"):
            assert owner.code("POST", "/api/chat/requests", host, headers=[("sec-fetch-site", site)], body={}, **right)[1] == "ORIGIN_REFUSED", site
        assert owner.code("POST", "/api/chat/requests", host, headers=[("sec-fetch-site", "same-origin")], body={}, **right) == (400, "INVALID_INPUT")
    twice = [("origin", f"http://{LOCAL}"), ("origin", "https://evil.example")]
    assert owner.code("POST", "/api/chat/requests", headers=twice, body={}, **signed) == (403, "ORIGIN_REFUSED")
    # 6. No session.
    for method, path in (("GET", "/api/chat/requests"), ("GET", "/api/chat/requests/x"), ("GET", "/api/chat"), ("POST", "/api/chat/requests"), ("POST", "/api/chat/requests/x/cancel"), ("POST", "/api/chat/session/revoke")):
        assert owner.code(method, path, csrf=csrf) == (401, "OWNER_SESSION_REQUIRED"), path
    # 7. The CSRF value of this session and no other.
    for value in (None, "", csrf + "x", far_csrf, "\u00e9"):
        for path in ("/api/chat/requests", "/api/chat/session/revoke", "/api/chat/requests/x/cancel"):
            answer = owner.client.post(path, headers=[("host", LOCAL), ("origin", f"http://{LOCAL}"), ("cookie", f"cc_owner={cookie}"), *([("x-control-center-csrf", value.encode())] if value is not None else [])])
            assert (answer.status_code, answer.json()["error"]["code"]) == (403, "CSRF_REFUSED"), value
    assert owner.code("POST", "/api/chat/requests", cookie=cookie, headers=[("x-control-center-csrf", csrf), ("x-control-center-csrf", csrf)], body={}) == (403, "CSRF_REFUSED")
    assert owner.code("POST", "/api/chat/requests", body={}, **signed) == (400, "INVALID_INPUT")


def test_no_answer_is_kept_and_no_stranger_sees_the_routes(owner) -> None:
    cookie, _csrf = owner.sign_in()
    for path in ("/api/stream/status", "/api/health", "/api/ops/portfolio", "/api/unknown", "/api/commands/status", "/api/chat/status"):
        answer = owner.call("GET", path, cookie=cookie)
        assert [v for k, v in answer.headers.multi_items() if k == "cache-control"] == ["no-store"], (path, answer.status_code)
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert owner.call("GET", path).status_code == 404, path
    plain = TestClient(cockpit.create_app(cockpit.CockpitConfig(None, None)))
    assert plain.get("/openapi.json").status_code == 200 and plain.get("/api/health").headers["cache-control"] == "no-store"


def test_the_cookie_is_narrow_and_only_secure_over_https(owner) -> None:
    for host, secure in ((LOCAL, False), (PUBLIC, True)):
        answer = owner.call("POST", "/api/chat/session", host, body={"secret": owner.secret})
        parts = answer.headers["set-cookie"].split("; ")
        assert parts[1:5] == ["Max-Age=28800", "Path=/api", "HttpOnly", "SameSite=Strict"] and parts[5:] == (["Secure"] if secure else [])
        token = parts[0].removeprefix("cc_owner=")
        assert len(token) == 43 and token not in answer.text and answer.headers["cache-control"] == "no-store"
        assert set(answer.json()) == {"session_id", "owner_id", "ends_at", "csrf"}


def test_without_owner_access_a_direct_reader_sees_no_difference_and_a_proxy_gets_no_command() -> None:
    app = cockpit.create_app(cockpit.CockpitConfig(None, None))
    client = TestClient(app)
    for host in ("anything.example", LOCAL, "testserver"):
        assert client.get("/api/stream/status", headers={"host": host}).status_code == 200
        assert client.get("/api/commands/status", headers={"host": host}).status_code == 200
        assert client.get("/api/stream/status", headers={"host": host, "x-forwarded-for": "1.2.3.4"}).status_code == 200
        for name in ("forwarded", "x-forwarded-for", "x-real-ip", "via", "tailscale-user-login"):
            for path in ("/api/commands/status", "/api/commands/execute", "/api/commands/session"):
                answer = client.request("GET" if path.endswith("status") else "POST", path, headers={"host": host, name: "x"})
                assert (answer.status_code, answer.json()["error"]["code"]) == (403, "COMMANDS_LOCAL_ONLY")
    # A request without any Host header, as the other tests of the cockpit send it, is still answered.
    from tests.test_operator_cockpit import _get

    assert _get(app, "/api/stream/status")[0] == 200


def test_start_options_are_checked_and_name_no_value(tmp_path, monkeypatch, capsys) -> None:
    import uvicorn

    started = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: started.append(options))
    base = ["--market-truth-store", "m", "--experiment-registry", "e"]
    file = tmp_path / "owner.json"
    access.new_owner_file(file, "owner-1", 5)
    for origin in ("http://center.example.net", "https://center.example.net/", "https://center.example.net/x", "https://center.example.net:443", "https://user@center.example.net", "center.example.net", "https://Center.example.net", "https://localhost"):
        with pytest.raises(SystemExit):
            cockpit.main([*base, "--owner-access-file", str(file), "--owner-public-origin", origin])
        said = capsys.readouterr().err
        assert "OWNER_ACCESS_CONFIG_INVALID" in said and origin not in said.split("error:")[-1]
    with pytest.raises(SystemExit):
        cockpit.main([*base, "--owner-public-origin", ORIGIN])
    assert started == []
    assert cockpit.main([*base, "--owner-access-file", str(file), "--owner-public-origin", ORIGIN + ":8443"]) == 0
    assert started == [{"host": "127.0.0.1", "port": 8000, "proxy_headers": False, "timeout_graceful_shutdown": 5}]


def test_the_boundary_looks_before_the_routes(owner) -> None:
    async def no_app(scope, receive, send) -> None:
        raise AssertionError("a refused request reached the application")

    async def send(message) -> None:
        sent.append(message)

    sent: list[dict] = []
    layer = access.OwnerBoundary(no_app, access.OwnerAccess(owner.file, None))
    scope = {"type": "http", "method": "GET", "path": "/api/health", "headers": [(b"host", b"evil.example")]}
    asyncio.run(layer(scope, None, send))
    assert sent[0]["status"] == 421 and json.loads(sent[1]["body"]) == {"error": {"code": "HOST_REFUSED"}}


# ------------------------------------------------------------------ S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01 R002

class PrivateProxy(socketserver.ThreadingTCPServer):
    """A small HTTPS proxy in the way that is documented for a private one: it keeps the Host, adds forwarding headers and
    passes everything on as it comes, a stream too. It proves the rules of this server and nothing about Tailscale."""

    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64  # a page opens many connections at once

    def __init__(self, directory: Path, target: int) -> None:
        tool = shutil.which("openssl")
        if tool is None:
            pytest.skip("openssl is not installed: no certificate for the local HTTPS proxy")
        self.key, self.cert, self.target, self.added = directory / "proxy.key", directory / "proxy.pem", target, b""
        subprocess.run([tool, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={PUBLIC}", "-addext", f"subjectAltName=DNS:{PUBLIC}",
                        "-keyout", str(self.key), "-out", str(self.cert)], check=True, capture_output=True, env={**os.environ, "MSYS_NO_PATHCONV": "1"})
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(self.cert, self.key)
        super().__init__(("127.0.0.1", 0), self.Way)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    class Way(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            try:
                with self.server.tls.wrap_socket(self.request, server_side=True) as page, socket.create_connection(("127.0.0.1", self.server.target)) as server:
                    asked = b""
                    while b"\r\n\r\n" not in asked:
                        part = page.recv(65536)
                        if not part:
                            return
                        asked += part
                    head, body = asked.split(b"\r\n\r\n", 1)
                    lines = [line for line in head.split(b"\r\n") if not line.lower().startswith((b"connection:", b"tailscale-user-"))]
                    length = next((int(line.split(b":")[1]) for line in lines if line.lower().startswith(b"content-length:")), 0)
                    while len(body) < length:
                        body += page.recv(65536)
                    lines += [b"X-Forwarded-For: 203.0.113.5", b"X-Forwarded-Proto: https", b"X-Forwarded-Host: " + PUBLIC.encode(), b"Connection: close"]
                    server.sendall(b"\r\n".join(lines) + self.server.added + b"\r\n\r\n" + body)
                    while part := server.recv(65536):
                        page.sendall(part)
            except OSError:
                pass  # one side left


class PrivatePage:
    """A browser of the owner: HTTPS to the public name, and only its cookie."""

    def __init__(self, proxy: PrivateProxy) -> None:
        self.proxy, self.trust = proxy, ssl.create_default_context(cafile=proxy.cert)

    def open(self, method: str, path: str, headers=(), body: bytes | None = None, host: str = PUBLIC) -> http.client.HTTPResponse:
        link = self.trust.wrap_socket(socket.create_connection(("127.0.0.1", self.proxy.server_address[1]), timeout=20), server_hostname=PUBLIC)
        call = http.client.HTTPSConnection(PUBLIC, timeout=20)
        call.sock = link
        call.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for name, value in [("Host", host), *headers, *([("Content-Length", str(len(body)))] if body is not None else [])]:
            call.putheader(name, value)
        call.endheaders(body)
        answer = call.getresponse()
        answer.link = call  # kept open as long as the answer is
        return answer

    def code(self, *args, **more) -> tuple[int, str | None]:
        answer = self.open(*args, **more)
        body = answer.read()
        return answer.status, json.loads(body)["error"]["code"] if answer.status >= 400 else None


def test_the_whole_dashboard_works_through_a_private_https_proxy(tmp_path, monkeypatch) -> None:
    from tests.test_operator_cockpit import _prod_dist

    owner = Owner(tmp_path, monkeypatch, streaming_enabled=True, frontend_dist=_prod_dist(tmp_path), chat_directory=tmp_path / "chat")
    monkeypatch.setattr(stream, "BASE_TICK_SECONDS", 1)
    server = uvicorn.Server(uvicorn.Config(owner.app, host="127.0.0.1", port=0, proxy_headers=False, timeout_graceful_shutdown=5, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    proxy = PrivateProxy(tmp_path, server.servers[0].sockets[0].getsockname()[1])
    page = PrivatePage(proxy)
    try:
        reads = sorted(re.sub(r"\{[^}]+\}", "x", route.path) for route in owner.app.routes if route.path.startswith("/api/") and "GET" in (route.methods or ()))
        reads = [path + ("?family=paper" if path.endswith("/stream/events") else "") for path in reads if not path.startswith("/api/commands")]
        assert len(reads) >= 25 and "/api/chat/requests" in reads and "/api/paper/summary" in reads
        # Signed out: the page itself loads, also under a deep link, and says nothing; every read refuses.
        for path in ("/", "/overview", "/hermes", "/paper?tab=risk", "/assets/app-123.js"):
            assert page.open("GET", path).status == 200, path
        refused = (401, "OWNER_SESSION_REQUIRED")
        for path in reads:
            if path != "/api/chat/status":
                assert page.code("GET", path) == refused, path
        # Sign-in from the origin of the page only; the cookie stays on this one name and only over HTTPS.
        secret = json.dumps({"secret": owner.secret}).encode()
        kind = ("Content-Type", "application/json")
        for origin in ("https://evil.example", "http://" + PUBLIC, "null"):
            assert page.code("POST", "/api/chat/session", [kind, ("Origin", origin)], secret) == (403, "ORIGIN_REFUSED")
        assert page.code("POST", "/api/chat/session", [kind, ("Origin", ORIGIN), ("Sec-Fetch-Site", "cross-site")], secret) == (403, "ORIGIN_REFUSED")

        def sign_in() -> tuple[tuple[str, str], str]:
            answer = page.open("POST", "/api/chat/session", [kind, ("Origin", ORIGIN), ("Sec-Fetch-Site", "same-origin")], secret)
            line = answer.headers["Set-Cookie"]
            assert answer.status == 200 and line.split("; ")[1:] == ["Max-Age=28800", "Path=/api", "HttpOnly", "SameSite=Strict", "Secure"]
            return ("Cookie", line.split(";")[0]), json.loads(answer.read())["csrf"]

        cookie, csrf = sign_in()
        for path in reads:
            answer = page.open("GET", path, [cookie])
            # A route without its store, or with this id that is none, answers in its own words, never with a refusal of the owner.
            assert answer.status in (200, 400, 404, 409, 503), (path, answer.status)
            assert answer.headers["Access-Control-Allow-Origin"] is None and answer.headers["Set-Cookie"] is None, path
            if path.startswith("/api/stream/events"):
                assert b"event: resync" in answer.readline() + answer.readline() + answer.readline()
            answer.link.close()
        for path in ("/api/paper/summary", "/api/chat/status", "/overview"):  # a foreign page gets no permission to read
            for origin in ("https://evil.example", "http://localhost:5173", "http://127.0.0.1:5173"):
                assert page.open("GET", path, [cookie, ("Origin", origin)]).headers["Access-Control-Allow-Origin"] is None, (path, origin)
        # The conversation: its session, and the CSRF value for each change.
        assert json.loads(page.open("GET", "/api/chat/status", [cookie]).read())["session"]["owner_id"] == "owner-1"
        asked = json.dumps({"client_request_id": "00000000-0000-4000-8000-000000000001", "conversation_id": None, "mode": "ASK", "question": "Why?", "context": None}).encode()
        way = [cookie, kind, ("Origin", ORIGIN)]
        assert page.code("POST", "/api/chat/requests", way, asked) == (403, "CSRF_REFUSED")
        assert page.code("POST", "/api/chat/requests", [*way, ("X-Control-Center-Csrf", csrf)], asked) == (409, "CHAT_UNAVAILABLE")  # no Hermes here
        # Commands stay closed, with and without a session.
        for method, path in (("GET", "/api/commands/status"), ("POST", "/api/commands/session"), ("POST", "/api/commands/execute")):
            assert page.code(method, path, way, b"{}") == (403, "COMMANDS_LOCAL_ONLY") and page.code(method, path, way[1:], b"{}") == refused, path
        # Two cookies, another name, the loopback name, forged identity: none is a way in.
        assert page.code("GET", reads[0], [cookie, cookie]) == refused
        for host in ("evil.example", PUBLIC + ":8443", "127.0.0.1"):
            assert page.code("GET", reads[0], [cookie], host=host) == (421, "HOST_REFUSED"), host
        assert page.code("GET", reads[0], [cookie], host=LOCAL) == (403, "PROXY_REFUSED")
        for forged in (b"\r\nTailscale-User-Login: owner@example.net", b"\r\nX-Forwarded-User: owner-1\r\nAuthorization: Bearer x"):
            proxy.added = forged
            assert page.code("GET", reads[0]) == refused
        proxy.added = b""
        # Revoked, then expired: every read is closed again, and a new sign-in opens it.
        assert page.open("POST", "/api/chat/session/revoke", [*way, ("X-Control-Center-Csrf", csrf)], b"").status == 200
        assert all(page.code("GET", path, [cookie]) == refused for path in reads if path != "/api/chat/status")
        cookie, csrf = sign_in()
        assert page.open("GET", reads[0], [cookie]).status in (200, 503)
        owner.now += access.IDLE_SECONDS
        assert page.code("GET", reads[0], [cookie]) == refused
    finally:
        proxy.shutdown()
        proxy.server_close()
        server.should_exit = True
        thread.join(15)
    assert not thread.is_alive()


# ------------------------------------------------------------------ R003

def test_the_page_takes_everything_away_without_a_session(tmp_path) -> None:
    from tests.test_operator_cockpit import FRONTEND, run_page_code

    api = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    app = (FRONTEND / "app.tsx").read_text(encoding="utf-8")
    page = (FRONTEND / "views/chat.tsx").read_text(encoding="utf-8")
    commands = (FRONTEND / "commands.tsx").read_text(encoding="utf-8")
    # The real transport and the real state of the page, without the query library.
    code = api[api.index("export const API_BASE"):api.index("export type ListResponse")] + api[api.index("const BACKEND_ERROR_CODES"):api.index("// Query keys are grouped")]
    out = run_page_code(tmp_path, code, r"""
const sent = [];
let next = null;
globalThis.fetch = async (url, options) => {
  sent.push([url, options.method, options.credentials, Object.keys(options.headers).join()]);
  if (next === "LOST") throw new TypeError("network");
  const [status, body] = next;
  return { ok: status < 400, status, headers: { get: () => null }, json: async () => body };
};
let told = 0;
const forget = watchOwner(() => { told += 1; });
const read = async (answer) => { next = answer; try { await getJson("/x"); return ["OK", ownerGate()]; } catch (error) { return [error.code, ownerGate()]; } };
const no = (status, code) => [status, { error: { code, detail: "private" } }];
const out = { steps: [] };
const step = async (name, answer) => out.steps.push([name, ...(await read(answer))]);
await step("plain", [200, {}]);
await step("lost", "LOST");
await step("unknown code", no(401, "SOMETHING_NEW"));
await step("source", no(503, "SOURCE_UNAVAILABLE"));
await step("first refusal", no(401, "OWNER_SESSION_REQUIRED"));
await step("a later one changes nothing", no(421, "HOST_REFUSED"));
ownerEvent("SESSION_SEEN"); ownerEvent("TRY_AGAIN");
await step("signed in", [200, {}]);
await step("between two reads", no(401, "OWNER_SESSION_REQUIRED"));
ownerEvent("TRY_AGAIN");
await step("host", no(421, "HOST_REFUSED"));
ownerEvent("TRY_AGAIN");
await step("proxy", no(403, "PROXY_REFUSED"));
out.told = told; forget(); ownerEvent("TRY_AGAIN"); out.after = told;
out.sent = [...new Set(sent.map((one) => one.join(" ")))];
""")
    assert out["steps"] == [
        ["plain", "OK", "OPEN"], ["lost", "NETWORK_UNAVAILABLE", "OPEN"], ["unknown code", "INTERNAL_ERROR", "OPEN"], ["source", "SOURCE_UNAVAILABLE", "OPEN"],
        ["first refusal", "OWNER_SESSION_REQUIRED", "SIGN_IN"], ["a later one changes nothing", "HOST_REFUSED", "SIGN_IN"], ["signed in", "OK", "OPEN"],
        ["between two reads", "OWNER_SESSION_REQUIRED", "ENDED"], ["host", "HOST_REFUSED", "REFUSED"], ["proxy", "PROXY_REFUSED", "REFUSED"]]
    assert out["after"] == out["told"] == 8 and out["sent"] == ["/api/x GET same-origin Accept"]
    # One gate around everything: a closed page renders no workspace, navigation, stream or command area, and clears the memory.
    gate = app[app.index("function ClosedPage("):app.index("function Workspaces(")]
    assert 'return gate === "OPEN" ? <Workspaces /> : <ClosedPage gate={gate} />;' in gate and "queryClient.clear();" in gate
    assert "useSyncExternalStore(watchOwner, ownerGate)" in gate and all(part not in gate for part in ("Route", "NavItem", "Stream", "Command", "navigate", "useQuery("))
    assert app.count("<Workspaces />") == 1 and "<OwnerLine />" in app[app.index("function Workspaces("):] and app.count("<SignIn ") == 1
    for words in ("Sign in", "Session ended", "Address refused", "SSH tunnel"):
        assert words in app
    # Sign-out: the server first, then the memory; without an answer the page says that the session may still be open.
    line = page[page.index("export function OwnerLine("):page.index("function Conversation(")]
    assert line.index("await signOut(session.csrf);") < line.index("queryClient.removeQueries(") < line.index("queryClient.resetQueries()")
    assert "The session may still be open; press Sign out once more." in line and "The session could not be read." in line and line.index("status.isError ?") < line.index("queryKey: chatStatusQuery.queryKey") < line.index(") : null;")
    assert line.index("return false;\n      }") < line.index("queryClient.removeQueries(")  # nothing is dropped as if it had worked
    # Commands send no cookie, and nothing of the owner goes to an address, a log or a storage of the browser.
    post = api[api.index("async function postCommand("):]
    assert api.count('credentials: "same-origin"') == 1 and post.count('credentials: "omit"') == 1 and api.count("credentials:") == 2
    for banned in ("localStorage", "sessionStorage", "document.cookie", "console."):
        assert banned not in api + app + page + commands, banned
    assert "Authorization" not in app + page
