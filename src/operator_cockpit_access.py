"""S10-CAP-FINAL-CONTROL-CENTER-01 owner access for the private Control Center (off by default).

One owner file holds the digest of one secret. A session lives only in memory and in one HttpOnly cookie. No header ever
gives an identity: every rule below looks at the Host, at forwarding headers, at the Origin and at the session, and refuses
when it is unsure. This session is apart from the local command session and gives no command, order or account authority.
"""

from __future__ import annotations

import argparse
import calendar
from collections.abc import Iterable
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import threading
import time


SCHEMA = "s10-control-center-owner-v1"
COOKIE = "cc_owner"
CSRF_HEADER = "x-control-center-csrf"
MAX_FILE_BYTES, MAX_SIGN_IN_BYTES = 4096, 1024
MAX_DAYS, IDLE_SECONDS, SESSION_SECONDS = 90, 30 * 60, 8 * 3600
MAX_SESSIONS, MAX_WRONG, LOCK_SECONDS = 4, 5, 300

_LOOPBACK = re.compile(r"(127\.0\.0\.1|localhost):[0-9]{1,5}")
_ORIGIN = re.compile(r"https://([a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:[0-9]{1,5})?)")
_OWNER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_MOMENT = "%Y-%m-%dT%H:%M:%SZ"
_FORWARDING = ("x-forwarded-", "tailscale-user-")
_monotonic = time.monotonic
_wall = time.time

Headers = list[tuple[str, str]]


class AccessError(Exception):
    """One closed code; never a value from the request or from the owner file."""

    STATUS = {"HOST_REFUSED": 421, "PROXY_REFUSED": 403, "OWNER_SESSION_REQUIRED": 401, "COMMANDS_LOCAL_ONLY": 403,
              "ORIGIN_REFUSED": 403, "CSRF_REFUSED": 403, "OWNER_ACCESS_OFF": 403, "INVALID_INPUT": 400,
              "SECRET_WRONG": 401, "SIGN_IN_LOCKED": 429}

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = self.STATUS[code]


@dataclass(frozen=True)
class Owner:
    owner_id: str
    secret_sha256: str = field(repr=False)
    file_sha256: str = field(repr=False)


@dataclass
class OwnerSession:
    session_id: str
    owner_id: str
    csrf: str = field(repr=False)
    file_sha256: str = field(repr=False)
    started: float
    used: float
    ends_at: str


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def strict_json(raw: bytes) -> object:
    """JSON without duplicate names and without NaN or Infinity; ValueError for everything else."""
    def pairs(items: list) -> dict:
        found = dict(items)
        if len(found) != len(items):
            raise ValueError
        return found

    def constant(_name: str) -> None:
        raise ValueError

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
    except RecursionError:
        raise ValueError from None


def read_owner(path: Path) -> Owner | None:
    """The owner of a right, private and current file, else None."""
    try:
        info = os.lstat(path)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= MAX_FILE_BYTES
                or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                or os.name == "posix" and (info.st_mode & 0o077 or info.st_uid != os.geteuid())):
            return None
        with open(path, "rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
        data = strict_json(raw)
        if (len(raw) > MAX_FILE_BYTES or type(data) is not dict or set(data) != {"schema", "owner_id", "secret_sha256", "not_after"}
                or data["schema"] != SCHEMA or any(type(v) is not str for v in data.values())
                or not _OWNER_ID.fullmatch(data["owner_id"]) or not _DIGEST.fullmatch(data["secret_sha256"])):
            return None
        end = time.strptime(data["not_after"], _MOMENT)
        left = calendar.timegm(end) - _wall()
        if time.strftime(_MOMENT, end) != data["not_after"] or not 0 < left <= MAX_DAYS * 86400:
            return None
        return Owner(data["owner_id"], data["secret_sha256"], hashlib.sha256(raw).hexdigest())
    except (OSError, ValueError, OverflowError):
        return None


def check_origin(value: str) -> str:
    """One https origin without path, user or default port."""
    if type(value) is not str or not _ORIGIN.fullmatch(value) or value.endswith(":443"):
        raise ValueError("OWNER_ORIGIN_INVALID")
    return value


class OwnerAccess:
    """Sign-in, the sessions of this process and the rules for hosts, proxies, origins and commands."""

    def __init__(self, path: Path | None, public_origin: str | None = None) -> None:
        if path is None and public_origin is not None:
            raise ValueError("OWNER_ORIGIN_NEEDS_ACCESS_FILE")
        self.path = path
        self.public_origin = None if public_origin is None else check_origin(public_origin)
        self._sessions: dict[str, OwnerSession] = {}
        self._wrong, self._locked_until = 0, 0.0
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return f"OwnerAccess(on={self.on})"

    @property
    def on(self) -> bool:
        return self.path is not None

    @property
    def public_host(self) -> str | None:
        return None if self.public_origin is None else self.public_origin.removeprefix("https://")

    # ------------------------------------------------------------------ sessions

    def sign_in(self, raw: bytes) -> tuple[OwnerSession, str]:
        """A new session and its cookie value."""
        owner = read_owner(self.path) if self.path is not None else None
        if owner is None:
            raise AccessError("OWNER_ACCESS_OFF")
        try:
            data = strict_json(raw)
        except ValueError:
            data = None
        if len(raw) > MAX_SIGN_IN_BYTES or type(data) is not dict or set(data) != {"secret"} or type(data["secret"]) is not str \
                or not data["secret"].isascii():
            raise AccessError("INVALID_INPUT")
        now = _monotonic()
        with self._lock:
            if now < self._locked_until:
                raise AccessError("SIGN_IN_LOCKED")
            if not hmac.compare_digest(_digest(data["secret"]), owner.secret_sha256):
                self._wrong += 1
                if self._wrong >= MAX_WRONG:
                    self._wrong, self._locked_until = 0, now + LOCK_SECONDS
                raise AccessError("SECRET_WRONG")
            self._wrong = 0
            token = secrets.token_urlsafe(32)
            session = OwnerSession("ownersession:" + secrets.token_hex(8), owner.owner_id, secrets.token_urlsafe(32), owner.file_sha256,
                                   now, now, time.strftime(_MOMENT, time.gmtime(_wall() + SESSION_SECONDS)))
            while len(self._sessions) >= MAX_SESSIONS:
                self._sessions.pop(min(self._sessions, key=lambda k: self._sessions[k].started))
            self._sessions[_digest(token)] = session
            return session, token

    def session(self, headers: Headers, *, use: bool = True) -> OwnerSession | None:
        """The session of the one cookie of a request. ``use`` False looks without keeping it alive."""
        tokens = [value.strip().removeprefix(COOKIE + "=") for name, line in headers if name == "cookie"
                  for value in line.split(";") if value.strip().startswith(COOKIE + "=")]
        if len(tokens) != 1 or self.path is None:
            return None
        owner, key, now = read_owner(self.path), _digest(tokens[0]), _monotonic()
        with self._lock:
            if owner is None:
                self._sessions.clear()
            for other in [k for k, s in self._sessions.items() if owner is None or s.file_sha256 != owner.file_sha256
                          or not 0 <= now - s.used < IDLE_SECONDS or not 0 <= now - s.started < SESSION_SECONDS]:
                del self._sessions[other]
            found = self._sessions.get(key)
            if found is not None and use:
                found.used = now
            return found

    def revoke(self, session: OwnerSession) -> None:
        with self._lock:
            for key in [k for k, s in self._sessions.items() if s is session]:
                del self._sessions[key]

    def cookie(self, token: str | None, headers: Headers) -> str:
        """The Set-Cookie line of a new session, or with None the one that clears it."""
        age = SESSION_SECONDS if token else 0
        secure = "; Secure" if self.is_public(headers) else ""
        return f"{COOKIE}={token or ''}; Max-Age={age}; Path=/api; HttpOnly; SameSite=Strict{secure}"

    # ------------------------------------------------------------------ rules

    def is_public(self, headers: Headers) -> bool:
        return self.public_host is not None and _values(headers, "host") == [self.public_host]

    def refusal(self, method: str, path: str, headers: Headers) -> str | None:
        """The first rule that applies to a request below /api, from top to bottom; None lets it pass."""
        hosts = _values(headers, "host")
        host = hosts[0] if len(hosts) == 1 else ""
        local, public = _LOOPBACK.fullmatch(host) is not None, self.is_public(headers)
        forwarded = any(n in ("forwarded", "x-real-ip", "via") or n.startswith(_FORWARDING) for n, _ in headers)
        chat = _below(path, "/api/chat")
        sign_in = method == "POST" and path == "/api/chat/session"
        status = method == "GET" and path == "/api/chat/status"
        if self.on and not (local or public):
            return "HOST_REFUSED"
        if self.on and local and forwarded:
            return "PROXY_REFUSED"
        session = self.session(headers)
        if public and session is None and not (sign_in or status):
            return "OWNER_SESSION_REQUIRED"
        if path.startswith("/api/commands") and (public or forwarded):
            return "COMMANDS_LOCAL_ONLY"
        if not chat:
            return None
        if method == "POST":
            origin = self.public_origin if public else "http://" + host
            if _values(headers, "origin") != [origin] or _values(headers, "sec-fetch-site") not in ([], ["same-origin"]):
                return "ORIGIN_REFUSED"
        if session is None and not (sign_in or status):
            return "OWNER_SESSION_REQUIRED"
        if method == "POST" and not sign_in:
            given = _values(headers, CSRF_HEADER)
            if len(given) != 1 or not hmac.compare_digest(given[0].encode("utf-8"), session.csrf.encode("utf-8")):
                return "CSRF_REFUSED"
        return None


def _below(path: str, root: str) -> bool:
    return path == root or path.startswith(root + "/")


def _values(headers: Iterable[tuple[str, str]], name: str) -> list[str]:
    return [value for found, value in headers if found == name]


def text_headers(raw: Iterable[tuple[bytes, bytes]]) -> Headers:
    """Names, and the value of Host, in small letters."""
    pairs = [(name.decode("latin-1").lower(), value.decode("latin-1")) for name, value in raw]
    return [(name, value.lower() if name == "host" else value) for name, value in pairs]


class OwnerBoundary:
    """ASGI layer around the whole application: the rules run before any route."""

    def __init__(self, app, access: OwnerAccess) -> None:
        self.app, self.access = app, access

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and _below(scope["path"], "/api"):
            code = self.access.refusal(scope["method"], scope["path"], text_headers(scope["headers"]))
            if code is not None:
                body = json.dumps({"error": {"code": code}}).encode("ascii")
                await send({"type": "http.response.start", "status": AccessError.STATUS[code], "headers": [
                    (b"content-type", b"application/json"), (b"cache-control", b"no-store"), (b"content-length", str(len(body)).encode("ascii"))]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def new_owner_file(path: Path, owner_id: str, days: int) -> str:
    """Write a new owner file once and give its secret back; an existing path is refused."""
    if not _OWNER_ID.fullmatch(owner_id) or not 1 <= days <= MAX_DAYS:
        raise ValueError("OWNER_FILE_INPUT_INVALID")
    secret = secrets.token_urlsafe(32)
    end = time.strftime(_MOMENT, time.gmtime(_wall() + days * 86400 - 60))
    body = json.dumps({"schema": SCHEMA, "owner_id": owner_id, "secret_sha256": _digest(secret), "not_after": end}, indent=1) + "\n"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii", newline="\n") as handle:
        handle.write(body)
    return secret


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the owner file of the private Control Center.")
    parser.add_argument("--new", required=True, type=Path, metavar="FILE")
    parser.add_argument("--owner-id", required=True)
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args(argv)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("TERMINAL_REQUIRED")
    try:
        secret = new_owner_file(args.new, args.owner_id, args.days)
    except FileExistsError:
        parser.error("OWNER_FILE_EXISTS")
    except (OSError, ValueError):
        parser.error("OWNER_FILE_NOT_WRITTEN")
    print("Secret, shown only now and stored nowhere:\n" + secret)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
