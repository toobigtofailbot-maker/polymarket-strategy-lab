"""Attended provider window for the conversation of the Control Center (S10-CAP-CONTROL-CENTER-OPERATIONAL-READINESS-01).

  describe --pin-root DIR --selection PRIVATE.json [--grant PRIVATE.json]
  serve    --pin-root DIR --selection PRIVATE.json --grant PRIVATE.json --preflight-record PRIVATE.json
           --chat-record PRIVATE.json --owner-access-file PRIVATE.json --directory DIR --work-root DIR

``describe`` prints the values that a chat grant has to name, and with a grant the two aliases for the operator records. It
grants nothing. ``serve`` runs in a terminal of the owner on the Linux host and holds one window of at most 900 seconds: one
grant, one native preflight, then one child process for each question of the signed-in owner, one after the other, up to the
number in the grant. Nothing is repeated. The window ends with its time, its number, the first failed turn, Ctrl-C, a lost
terminal or the end of this command; a running turn is then stopped. Only the custody module of the runtime reads the credential; this command never sees it.

Output: closed codes, times and counts. Exit codes: 0 done, 1 refused, 2 usage.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import signal
import sys
import threading
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import operator_cockpit_access as access  # noqa: E402
from src import operator_cockpit_chat as chat  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import conversation  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import delegated_specialists as DS  # noqa: E402
from src.research_runtime.hermes_controlled_runtime import oauth_plan_stage_b as custody_module  # noqa: E402

Refused = custody_module.SpecialistRefused
MODELS = {model: list(efforts) for model, efforts in DS.REASONING_EFFORTS.items()}
MAYBE_USED = "This grant may be used up. A new window needs a new grant."


def say(event: str, **facts: object) -> None:
    print(json.dumps({"event": event, **facts}, sort_keys=True), flush=True)


def take(hand: chat.HandOver, window_id: str, most_ns: int, tell: Callable[..., None] = say) -> dict | None:
    """The one new question of this window, or None. A damaged, old, foreign or known one is dropped and never run."""
    asked = hand.get("ask")
    if asked is None:
        return None
    hand.drop("ask")
    request = asked.get("request")
    right = (set(asked) == {"schema", "window_id", "request", "message_sha256", "asked_at_ns"} and asked["schema"] == chat.ASK_SCHEMA
             and asked["window_id"] == window_id and type(asked["asked_at_ns"]) is int
             and 0 <= time.time_ns() - asked["asked_at_ns"] <= most_ns
             and type(request) is dict and set(request) == {"schema_id", "request_id", "nonce", "system_text", "message"}
             and all(type(v) is str for v in request.values()) and request["schema_id"] == conversation.REQUEST_SCHEMA
             and re.fullmatch(r"chatrequest-[0-9a-f]{32}", request["request_id"]) is not None
             and re.fullmatch(r"[0-9a-f]{32}", request["nonce"]) is not None and request["system_text"] == conversation.SYSTEM_TEXT
             and len(request["message"].encode("utf-8", "replace")) <= conversation.MAX_MESSAGE_BYTES
             and hashlib.sha256(request["message"].encode("utf-8", "replace")).hexdigest() == asked["message_sha256"])
    if not right:
        tell("ASK_DROPPED")
        return None
    return request


class ChatWindow:
    """One grant, one window. Every question is counted on the disk before anything is started for it."""

    def __init__(self, custody: custody_module.ChatCustody, directory: Path, *, work_root: Path, tell: Callable[..., None] = say) -> None:
        self.custody, self.work_root, self.tell = custody, Path(work_root), tell
        self.hand = chat.HandOver(Path(directory))
        self.journal: Path | None = None
        self.used, self.closed = 0, None

    @property
    def window_id(self) -> str:
        return self.custody.grant_sha256

    def enter(self) -> None:
        """Take the directory for this command alone and clear what an earlier window left."""
        if not self.hand.directory.hold():
            raise Refused("DIRECTORY_IN_USE")

    def clear(self) -> None:
        self.hand.drop("window", "ask", "answer", *(p.stem for p in self.hand.directory.path.glob("cancel-chatrequest-*.json")))

    def leave(self) -> None:
        self.hand.directory.release()

    def open(self) -> None:
        code = conversation.runtime_refusal(self.custody.pin_root) or DS.work_root_refusal(self.work_root, conversation.host_private(DS))
        if code is not None:
            raise Refused(code)
        self.custody.admit()
        directory = self.hand.directory.path.absolute()
        if directory.resolve().is_relative_to(Path(self.custody.private_root).resolve()):
            raise Refused("HAND_OVER_INSIDE_PRIVATE_ROOT")  # the web server must never have a way into that directory
        self.enter()
        try:
            journal = directory / f"window-{self.custody.grant_sha256[:32]}"
            if journal.exists():
                raise Refused("CHAT_WINDOW_CONSUMED")
            self.clear()
            self.custody.preflight()
            try:
                journal.mkdir(mode=0o700)
            except FileExistsError:
                raise Refused("CHAT_WINDOW_CONSUMED") from None
            self.journal = journal
            self._publish()
        except BaseException:
            self.leave()
            raise
        grant = self.custody.grant
        self.tell("WINDOW_OPEN", turns=grant["max_turns"], seconds=self._left_ns() // 10**9, **self.custody.effects)

    def _left_ns(self) -> int:
        return self.custody.ends_at_ns - time.time_ns()

    def _publish(self) -> None:
        grant = self.custody.grant
        self.hand.put("window", {
            "schema": chat.WINDOW_SCHEMA, "window_id": self.custody.grant_sha256, "owner_id": grant["owner_id"], "mode": grant["mode"],
            "model": grant["model"], "effort": grant["effort"], "ends_at_ns": self.custody.ends_at_ns, "turns_allowed": grant["max_turns"],
            "turns_used": self.used, "worker_sha256": conversation.worker_digest(), "closed": self.closed})

    def _taken(self) -> dict | None:
        return take(self.hand, self.window_id, chat.MAX_ASK_NS, self.tell)

    def step(self) -> bool:
        """Answer at most one question. True when one was counted."""
        if self.closed is None and self.used >= self.custody.grant["max_turns"]:
            self.close("TURNS_USED")
        if self.closed is None and self._left_ns() < chat.MIN_WINDOW_NS:
            self.close("TIME_USED")
        request = self._taken() if self.closed is None else None
        if request is None:
            return False
        request_id = request["request_id"]
        try:
            with open(self.journal / f"{request_id}.json", "x", encoding="utf-8") as handle:  # counted before anything starts
                handle.write(json.dumps({"turn": self.used + 1, "counted_at_ns": time.time_ns()}))
        except FileExistsError:
            self.tell("ASK_DROPPED")
            return False
        self.used += 1
        self._publish()
        over, begun = threading.Event(), time.monotonic()

        def started(cancel: Callable[[], None]) -> None:
            def watch() -> None:
                while not over.wait(0.2):
                    if self.hand.cancelled(request_id):
                        cancel()
                        return

            threading.Thread(target=watch, daemon=True).start()

        grant = self.custody.grant
        profile = ":".join((chat.WINDOW_MODES[grant["mode"]][1], grant["model"], grant["effort"]))
        turn, effects = conversation.Turn("FAILED", "PROVIDER_OUTCOME_UNKNOWN"), "UNKNOWN"
        try:
            if self.hand.cancelled(request_id):
                turn, effects = conversation.Turn("CANCELLED", None), "NOTHING_STARTED"
            else:
                turn, effects = conversation.run_custody_turn(self.custody, request, work_root=self.work_root, profile=profile, started=started)
        except Exception:  # noqa: BLE001 - a lost child stays UNKNOWN; no text of the error is kept
            pass
        finally:
            over.set()
            if turn.state not in ("ANSWERED", "CANCELLED"):
                self.closed = "TURN_FAILED"
            (self.journal / f"{request_id}.end.json").write_text(json.dumps({"state": turn.state, "code": turn.code, "effects": effects}), encoding="utf-8")
            self._publish()
            self.hand.put("answer", {
                "schema": chat.ANSWER_SCHEMA, "window_id": self.window_id, "request_id": request_id, "nonce": request["nonce"],
                "message_sha256": hashlib.sha256(request["message"].encode("utf-8")).hexdigest(), "state": turn.state, "code": turn.code, "reply": turn.reply,
                "reply_sha256": None if turn.reply is None else hashlib.sha256(turn.reply.encode("utf-8", "replace")).hexdigest(), "witness_id": turn.witness_id})
            self.hand.drop(f"cancel-{request_id}")
        self.tell("TURN", number=self.used, state=turn.state, code=turn.code, seconds=round(time.monotonic() - begun, 1), effects=effects)
        return True

    def close(self, reason: str) -> None:
        if self.closed is None:
            self.closed = reason
            self._publish()

    def serve(self, pause: float = 0.2) -> None:
        """Until the window is closed. Whatever ends this command also ends the window."""
        try:
            while self.closed is None:
                if not self.step() and self.closed is None:
                    time.sleep(pause)
        finally:
            self.close("COMMAND_ENDED")
            end = time.monotonic() + 2  # the web server takes the last answer; what nobody took is removed
            try:
                while self.hand.get("answer") is not None and time.monotonic() < end:
                    time.sleep(0.05)
            finally:
                self.hand.drop("ask", "answer")
                self.leave()
                self.tell("WINDOW_CLOSED", reason=self.closed, turns_used=self.used)


@contextmanager
def ended_by_signals() -> Iterator[None]:
    """A lost terminal and a stop of the process end the command like Ctrl-C, so that no child and no file of a turn stays."""
    signals = [getattr(signal, name) for name in ("SIGHUP", "SIGTERM") if hasattr(signal, name)]

    def stop(*_: object) -> None:
        for one in signals:
            signal.signal(one, signal.SIG_IGN)  # a second one does not break the cleaning up
        raise KeyboardInterrupt

    earlier = [signal.signal(one, stop) for one in signals]
    try:
        yield
    finally:
        for one, handler in zip(signals, earlier):
            signal.signal(one, handler)


def describe(args: argparse.Namespace) -> dict:
    facts = custody_module.specialist_plan_facts(args.selection, args.pin_root)
    values = {"schema_id": "s10-hermes-chat-grant-v1", "purpose": "OWNER_CHAT", "mode": custody_module.SPECIALIST_REAL, **facts,
              "worker_sha256": conversation.worker_digest(), "models_and_efforts": MODELS, "max_turns": "1 to 10", "longest_validity_seconds": 900,
              "entitlement_confirmed": "only the owner can say this", "accepts_unknown_subscription_cost": "only the owner can say this"}
    aliases = None
    if args.grant is not None:
        digest = hashlib.sha256(args.grant.read_bytes()).hexdigest()[:32]
        aliases = {"preflight-only": f"cc-{digest}-p", "chat-dispatch": f"cc-{digest}-g"}
    return {"grant_values": values, "operator_record_aliases": aliases, "grants": "NOTHING"}


def standing_service() -> bool:
    """Whether the owner's standing paper record on this host lets the models service answer. A record that is not valid does not."""
    from src.data_layer.analytical_research.research_optimization import CycleStop
    from tools.deployment import run_autonomous_paper as service

    try:
        found = service.read_standing(service.World())
    except CycleStop as stop:
        return str(stop) not in ("RECORD_MISSING", "RECORD_FOREIGN_RELEASE", "RECORD_FOREIGN_HOST")  # a doubtful record is no permission
    return not found.final and found.record["provider"]["route"] != service.AP.ROUTE_OFF


def serve(args: argparse.Namespace) -> None:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Refused("TERMINAL_REQUIRED")
    if standing_service():  # its turns are counted in the one usage ledger; a second window beside it would not be
        raise Refused("STANDING_SERVICE_ACTIVE")
    owner = access.read_owner(args.owner_access_file)
    if owner is None:
        raise Refused("OWNER_ACCESS_FILE_INVALID")
    custody = custody_module.ChatCustody(args.pin_root, selection_path=args.selection, grant_path=args.grant,
                                         preflight_record=args.preflight_record, chat_record=args.chat_record, owner_id=owner.owner_id)
    window = ChatWindow(custody, args.directory, work_root=args.work_root)
    with ended_by_signals():
        window.open()
        window.serve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, needed in (("describe", ("--pin-root", "--selection")),
                         ("serve", ("--pin-root", "--selection", "--grant", "--preflight-record", "--chat-record", "--owner-access-file", "--directory", "--work-root"))):
        command = commands.add_parser(name)
        for option in needed:
            command.add_argument(option, required=True, type=Path)
        if name == "describe":
            command.add_argument("--grant", type=Path)
    args = parser.parse_args(argv)
    try:
        if sys.platform != "linux":
            raise Refused("PLATFORM_UNSUPPORTED")
        if args.command == "describe":
            print(json.dumps(describe(args), indent=2, sort_keys=True))
        else:
            serve(args)
    except Refused as refusal:
        code = str(refusal)
        say("REFUSED", code=code, **({"note": MAYBE_USED} if code in ("PUBLICATION_AMBIGUOUS", "CHAT_WINDOW_CONSUMED") else {}))
        return 1
    except KeyboardInterrupt:
        return 0
    except Exception as error:  # noqa: BLE001 - the kind of the error only, never its text
        say("REFUSED", code="COMMAND_FAILED", kind=type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
