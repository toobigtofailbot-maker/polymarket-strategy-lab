"""S10-CAP-FINAL-CONTROL-CENTER-01 conversation of the owner with the pinned native Hermes.

This module admits a question, collects its facts from the read projections of the page, starts one native turn for it and
keeps one record of it. A question ends once and is never run again. A proposal is text: this module has no way to approve
it or to carry it out, and it writes only below its own private directories.

A provider turn runs outside of this process: an attended command of the owner holds one window, or the models service of
the standing paper record offers one, and answers through the files of ``HandOver``. Under the standing record up to four
questions wait here in their order. This module holds no credential, no grant and no way to a provider.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
import unicodedata
import uuid

from src import operator_cockpit_access as access


STATUS = {"INVALID_INPUT": 400, "SECRET_REFUSED": 400, "NOT_FOUND": 404, "REPLAY_CONFLICT": 409, "CHAT_UNAVAILABLE": 409,
          "BUSY": 409, "RATE_LIMITED": 429}
RECORD_SCHEMA = "s10-control-center-chat-record-v1"
RECORD_KEYS = frozenset("schema request_id run_id client_request_id content_sha256 owner_id session_id conversation_id mode question context state states "
                        "facts_sha256 fact_count as_of profile answer proposal reason witness_id".split())
END_STATES = ("ANSWERED", "REFUSED", "FAILED", "CANCELLED", "TIMED_OUT", "INTERRUPTED")
MODES = ("ASK", "RESEARCH", "DIRECT")
VIEWS = ("overview", "paper", "strategy", "assessment", "role", "market", "experiment", "operations")
VIEWS_WITH_ID = ("strategy", "assessment", "role", "market", "experiment")
MAX_BODY_BYTES, MAX_QUESTION, MAX_REPLY_BYTES = 8192, 2000, 32768
MAX_RECORDS, MAX_RECORD_NS = 200, 30 * 86400 * 10**9
RATE_COUNT, RATE_NS = 10, 600 * 10**9
MAX_FACTS, MAX_FACT_BYTES, MAX_EARLIER, MAX_EARLIER_BYTES = 60, 24576, 6, 8192
RUN_SECONDS, RUNTIME_CHECK_SECONDS = 120, 300
WINDOW_SCHEMA, ASK_SCHEMA, ANSWER_SCHEMA = (f"s10-control-center-chat-{name}-v1" for name in ("window", "ask", "answer"))
WINDOW_KEYS = frozenset("schema window_id owner_id mode model effort ends_at_ns turns_allowed turns_used worker_sha256 closed".split())
STANDING_WINDOW_SCHEMA = "s10-control-center-chat-window-v2"  # of the models service: ``waits`` says why no question is answered now
STANDING_KEYS = WINDOW_KEYS | {"waits", "paused_until_ns", "busy"}
MAX_WAITING, MAX_WAIT_NS = 4, 900 * 10**9
ANSWER_KEYS = frozenset("schema window_id request_id nonce message_sha256 state code reply reply_sha256 witness_id".split())
WINDOW_MODES = {"PROTECTED_CUSTODY_REAL": ("PROVIDER_READY", "PROVIDER"), "PROTECTED_CUSTODY_SYNTHETIC": ("PROVIDER_TEST", "PROVIDER_TEST")}
MAX_ASK_NS, MIN_WINDOW_NS, MAX_FILE_BYTES = 10 * 10**9, 120 * 10**9, 1 << 20
AUTHORIZED_ELSEWHERE = {
    "RESEARCH_TASK": ("Decision of the owner on a research task", "Order it as a work package or put it into the research intake."),
    "PAUSE_STRATEGY": ("Local operator command session", "Operations page on the computer of the bot, command STRATEGY_PAUSE."),
    "RESUME_STRATEGY": ("Local operator command session", "Operations page on the computer of the bot, command STRATEGY_RESUME."),
    "QUARANTINE_STRATEGY": ("Local operator command session", "Operations page on the computer of the bot, command STRATEGY_QUARANTINE."),
    "CHANGE_POLICY": ("Local operator command session", "Operations page on the computer of the bot, command POLICY_ACTIVATE or POLICY_REVOKE."),
    "START_RESEARCH_TICK": ("Owner grant for the local research cycle", "Start command of the research cycle in the runbook."),
    "START_PAPER_RUN": ("Owner approval of a frozen paper plan", "Prepare and run commands of the paper runner in the runbook."),
    "OTHER": ("Decision of the owner", "Order it as a work package."),
}

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}")
_REQUEST_ID = re.compile(r"chatrequest-[0-9a-f]{32}")
_CONVERSATION_ID = re.compile(r"conversation-[0-9a-f]{32}")
_VALUE = re.compile(r"[A-Za-z0-9+-][A-Za-z0-9_.:+-]{0,199}")
_SECRET = re.compile(
    r"-----BEGIN|\bsk-[A-Za-z0-9_-]{8}|\bgh[pousr]_\w|\bgithub_pat_|\bxox[abeprs]-|\b(AKIA|ASIA)[0-9A-Z]{8}|\beyJ[A-Za-z0-9_-]{8,}\."
    r"|(?i:\b(pass ?word|passphrase|secret|api[ _-]?key|private[ _-]?key|bearer)\b\s*(is\b|[:=]|(?=\S*\d))\s*\S)"
    # A token of a market is an everyday word here, so only a value in the form of a key counts after it.
    r"|(?i:\btoken\b\s*(is\b|[:=])?\s*((?=[^\s:]*\d)(?=[^\s:]*[a-z])[^\s:]{8,}|(?!(?-i:[A-Z]+(_[A-Z]+)+)(?![\w-]))[a-z_-]{16,}))"
    r"|(?<![0-9A-Za-z])(?<!sha256:)(0x)?[0-9a-fA-F]{64}(?![0-9A-Za-z])")
_LONG = re.compile(r"(?<![A-Za-z0-9_+/:.-])[A-Za-z0-9_+/-]{32,}={0,2}")
_UUID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
# Small words that a sentence has and that the usual seed word list has not.
_SENTENCE = frozenset("and are but did does for from had has how its not our than the was were which who why with".split())
_SEED_WORDS = 12
_TURNING = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_MINUS = dict.fromkeys(map(ord, "\u2012\u2013\u2212\ufe63\uff0d"), "-")
# A minus apart from its number, not between two numbers. A dash between words stays a dash.
_SIGN = re.compile(r"(?<![0-9)%])(?<![0-9)%] )(\u2212|\bminus\b)\s+(?=[0-9])", re.IGNORECASE)
# A word of size or share belongs to the number: 100 in the facts is no ground for 100k or 100 %.
_NUMBER = re.compile(r"((?<![A-Za-z0-9])-?[0-9]+(?:[.,][0-9]+)*|[0-9]+(?:[.,][0-9]+)*)"
                     r"(\s*(?:(?:[$\u20ac\u00a3]|p?usd)\s*)?(?:%|(?:percent|per cent|bps|cents?|hundred|thousand|lakh|crore|mio|mn|million|bn|billion|trillion|[kmb])\b)|e[+-]?[0-9]+)?", re.IGNORECASE)
_DONE = r"(start|stop|paus|resum|cancel|plac|bought|sold|submit|execut|approv|chang|updat|delet|activat|revok|quarantin|launch|enabl|disabl|sent|ran|trigger|deploy|order|creat|clos|open)\w*"
_ALSO = r"( (just|now|already|also|then|since|\w+ly))*"
_CARRIED_OUT = re.compile(
    rf"\b(i|we)('ve| have| had|'m| am| are)?(, [^,.;]{{1,60}},)?{_ALSO}( (going to|went ahead and|gone ahead and|gone and|went on to|took the liberty of))?{_ALSO} {_DONE}\b"
    rf"|(?<!\bno )\b(order|trade|position|run|tick|task|command)s?( has| have| had| was| were| is| are| got)?{_ALSO}( been)?{_ALSO} (placed|submitted|started|executed|launched|triggered)\b"
    rf"|\byour (\w+ ){{0,2}}(strateg(y|ies)|(sleeve|account|setting|limit|order|position|run|task)s?|stud(y|ies))( has| have| had| is| are| was| were)?{_ALSO} (been|just|now)\b{_ALSO} {_DONE}\b"
    rf"|\b(has|have) (just|now) been {_DONE}\b"
    r"|\bnow (running|live|started|active|executing|trading)\b|\b(approved|done|started|placed|executed|cancelled|canceled) for you\b|\bon your behalf\b", re.IGNORECASE)

# An amount written as a word would pass every check of numbers.
_AMOUNT_WORD = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(thir|four|fif|six|seven|eigh|nine)teen|(twen|thir|for|fif|six|seven|eigh|nine)ty|"
    r"(hundred|thousand|million|billion|dozen|double|half)s?|halves|doubled|percent)\b", re.IGNORECASE)

class ChatError(Exception):
    """One closed code; never a part of the question."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = STATUS[code]


class _Refused(Exception):
    pass


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _seen(text: str) -> str:
    """The text without characters that nobody sees, which could split a word for a check and not for a reader."""
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def looks_secret(text: str) -> bool:
    """Text in the form of a key, token, private key or seed phrase. Digests that say sha256: and UUIDs are ids."""
    text = _seen(text)
    if _SECRET.search(text):
        return True
    for found in _LONG.finditer(text):
        word = found.group()
        if any(c.isdigit() for c in word) and any(c.isalpha() for c in word) and not _UUID.fullmatch(word):
            return True
    row = 0  # neighbouring words that a seed phrase could have, whatever numbers, commas or line ends stand between them
    for word in re.findall(r"[^\W\d_]+", text.lower()):
        row = row + 1 if re.fullmatch(r"[a-z]{3,8}", word) and word not in _SENTENCE else 0
        if row == _SEED_WORDS:
            return True
    return False


def _plain_text(value: object, most: int) -> bool:
    return (type(value) is str and 0 < len(value) <= most and bool(value.strip())
            and all(c == "\n" or unicodedata.category(c) not in ("Cc", "Cs") and c not in _TURNING for c in value))


def parse_question(raw: bytes) -> dict[str, Any]:
    """The closed form of one question."""
    try:
        if len(raw) > MAX_BODY_BYTES:
            raise ValueError
        data = access.strict_json(raw)
        if type(data) is not dict or set(data) != {"client_request_id", "conversation_id", "mode", "question", "context"}:
            raise ValueError
        given, conversation, context = data["client_request_id"], data["conversation_id"], data["context"]
        if (type(given) is not str or str(uuid.UUID(given)) != given or data["mode"] not in MODES
                or conversation is not None and (type(conversation) is not str or not _CONVERSATION_ID.fullmatch(conversation))
                or not _plain_text(data["question"], MAX_QUESTION)):
            raise ValueError
        if context is not None:
            if type(context) is not dict or set(context) != {"view", "id"} or context["view"] not in VIEWS:
                raise ValueError
            if context["id"] is not None and (context["view"] not in VIEWS_WITH_ID or type(context["id"]) is not str
                                              or not _ID.fullmatch(context["id"])):
                raise ValueError
    except (ValueError, TypeError):
        raise ChatError("INVALID_INPUT") from None
    if looks_secret(data["question"]):
        raise ChatError("SECRET_REFUSED")
    return data


# ------------------------------------------------------------------ facts

def _moment(value: object) -> str | None:
    if type(value) is int and 0 < value < 4102444800 * 10**9:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(value // 10**9))
    return value if type(value) is str and _VALUE.fullmatch(value) else None


class _Facts:
    """Facts in order, each a value that is an id, code, count, amount or time, or null with its reason."""

    def __init__(self, reads: Mapping[str, Callable[..., Any]]) -> None:
        self.reads, self.items, self._bytes, self.cycle = reads, [], 2, []

    def read(self, source: str, *args: object) -> Any:
        """The projection, or None after one fact that says why there is none."""
        if source not in self.reads:
            self._add(f"{source}.source", f"Source {source}", None, "NOT_CONFIGURED", source, None, "RECORDED")
            return None
        try:
            found = self.reads[source](*args)
            if source in ("paper", "paper_performance", "paper_positions", "paper_risk"):  # another cycle may close between two reads
                if self.cycle and self.cycle[0] != found.get("cycle"):
                    self._add(f"{source}.source", f"Source {source}", None, "ANOTHER_CYCLE_CLOSED", source, None, "RECORDED")
                    return None
                self.cycle = [found.get("cycle")]
            return found
        except Exception as error:  # noqa: BLE001 - a closed word; the text of the error is never passed on
            code = "NOT_FOUND" if getattr(error, "code", None) == "NOT_FOUND" else "SOURCE_UNAVAILABLE"
            self._add(f"{source}.source", f"Source {source}", None, code, source, None, "RECORDED")
            return None

    def add(self, source: str, name: str, label: str, value: object, *, as_of: object = None, reason: str = "NOT_RECORDED",
            kind: str = "VERIFIED") -> None:
        if type(value) is bool:
            value = "YES" if value else "NO"
        elif type(value) in (int, float):
            value = str(value)
        if value is not None and (type(value) is not str or not _VALUE.fullmatch(value)):
            value, reason = None, "TEXT_NOT_PASSED"
        self._add(f"{source}.{name}", label, value, reason, source, _moment(as_of), kind)

    def _add(self, name: str, label: str, value: str | None, reason: str, source: str, as_of: str | None, kind: str) -> None:
        fact = {"id": name, "label": label, "value": value, "reason": None if value is not None else reason, "source": source,
                "as_of": as_of, "kind": kind}
        size = len(_canonical(fact)) + 1
        if len(self.items) < MAX_FACTS and self._bytes + size <= MAX_FACT_BYTES and all(f["id"] != name for f in self.items):
            self.items.append(fact)
            self._bytes += size


def _paper_facts(facts: _Facts) -> None:
    summary = facts.read("paper")
    if summary is None:
        return
    at, cycle = summary["last_market_receive_ns"], summary.get("cycle")
    if cycle is not None:  # the autonomous paper system: every paper amount below belongs to this closed cycle
        facts.add("paper", "cycle", "Closed paper cycle of these amounts", cycle, as_of=at)
        facts.add("paper", "account", "State of this paper account", summary["account"], as_of=at)
    for name, label, reason in (
            ("control_state", "Paper control state", ""), ("equity", "Paper equity in pUSD", "HELD_POSITION_WITHOUT_PRICE"),
            ("cash", "Paper cash in pUSD", ""), ("free_cash", "Paper free cash in pUSD", ""), ("realized_pnl", "Paper realized result in pUSD", ""),
            ("unrealized_pnl", "Paper unrealized result in pUSD", "HELD_POSITION_WITHOUT_PRICE"), ("open_order_count", "Paper open orders", ""),
            ("fill_count", "Paper fills", "")):
        facts.add("paper", name, label, summary[name], as_of=at, reason=reason or "NOT_RECORDED")
    course = facts.read("paper_performance")
    if course is None:
        return
    fall, gaps, at = course["drawdown"], course["gaps"], course["head"]["event_time_ns"]
    facts.add("paper_performance", "sequence", "Last paper event sequence", course["head"]["sequence"], as_of=at)
    facts.add("paper_performance", "drawdown", "Largest paper fall from a high in pUSD" if cycle is None else "Largest paper fall within this cycle in pUSD", fall and fall["amount"], as_of=at, reason="NO_KNOWN_EQUITY")
    facts.add("paper_performance", "drawdown_state", "Completeness of the largest paper fall", fall and fall["state"], as_of=at, reason="NO_KNOWN_EQUITY")
    facts.add("paper_performance", "source_gaps", "Recorded source gaps", gaps["source_gaps"], as_of=at)
    facts.add("paper_performance", "positions_without_price", "Paper positions without price", len(gaps["positions_without_price"]), as_of=at)
    facts.add("paper_performance", "orders_blocked", "New paper orders blocked by a missing price", gaps["orders_blocked"], as_of=at)


def _autonomous_facts(facts: _Facts, loop: Mapping[str, Any]) -> None:
    """The same recorded state as on the page. What is not known has a reason instead of a number."""
    status = loop["status"]
    parts, paper, cycles, usage = status["parts"], status["paper"], status["cycles"], status["parts"]["models"]["usage"]
    known = lambda value: None if value == "UNKNOWN" else value  # noqa: E731
    old = loop["condition"] == "STALE"
    rows = [("condition", "Autonomous paper system condition", loop["condition"]), ("data", "Autonomous paper data source", known(status["source_label"])), ("results", "Autonomous paper results", status["result_label"]),
            *((f"{name}.state", f"Autonomous paper {name} service state", None if old else part["state"]) for name, part in parts.items()),
            *((f"{name}.reason", f"Autonomous paper {name} service reason", part["reason"]) for name, part in parts.items() if part["reason"] is not None),
            ("segments", "Sealed market segments", status["feed"]["segments_sealed"]), ("cycles", "Finished paper cycles", cycles["finished"]), ("orders", "Simulated orders of the autonomous paper system", cycles["orders"]),
            ("fills", "Simulated fills of the autonomous paper system", cycles["fills"]), *((k, f"Virtual {k} of the autonomous paper system", known(paper[k])) for k in ("equity", "cash", "realized", "unrealized", "fees")),
            ("positions", "Virtual positions of the autonomous paper system", len(paper["positions"])), ("signals", "Forecasts of the autonomous paper system in use", sum(s["state"] == "USABLE" for s in status["signals"])),
            ("campaigns", "Model campaigns today", usage and usage["campaigns_today"]), ("turns", "Model conversation turns today", usage and usage["turns_today"])]
    for name, label, value in rows:
        facts.add("research_loop", name, label, value, as_of=status["at"], kind="RECORDED", reason="STATUS_IS_OLD" if old else "NOT_KNOWN")


def _overview_facts(facts: _Facts) -> None:
    _paper_facts(facts)
    market = facts.read("market")
    if market is not None:
        for name, label in (("normalized_count", "Recorded market observations"), ("accepted_count", "Accepted market observations"),
                            ("quarantined_count", "Quarantined market observations"), ("open_gap_count", "Open market gaps")):
            facts.add("market", name, label, market[name], as_of=market["latest_received_at"], kind="RECORDED")
    registry = facts.read("experiments")
    if registry is not None:
        facts.add("experiments", "count", "Registered experiments", registry["experiment_count"])
        facts.add("experiments", "evidence_count", "Experiment evidence receipts", registry["evidence_count"])
    gateway = facts.read("gateway")
    if gateway is not None:
        facts.add("gateway", "authority_state", "Execution authority state", gateway["authority_state"])
        facts.add("gateway", "reconciliation_state", "Execution reconciliation state", gateway["reconciliation_state"])
    loop = facts.read("research_loop")
    if loop is not None and "parts" in loop["status"]:
        _autonomous_facts(facts, loop)
    elif loop is not None:
        status = loop["status"]
        for name, label, value in (("condition", "Research cycle condition", loop["condition"]), ("tick", "Last research tick status", status["tick"]["status"]),
                                   ("next_tick", "Next research tick time", status["next_tick_utc"]), ("starts_used", "Research starts used", status["starts_used"]),
                                   ("max_starts", "Research starts allowed", status["max_starts"])):
            facts.add("research_loop", name, label, value, as_of=status["as_of"], kind="RECORDED")
    portfolio = facts.read("portfolio")
    if portfolio is not None:
        policy, capacity, at = portfolio["active_policy"], portfolio["capacity"], portfolio["evaluated_at_ns"]
        facts.add("portfolio", "active_policy", "Active portfolio policy", policy and policy["policy_id"], as_of=at, reason="NO_ACTIVE_POLICY")
        facts.add("portfolio", "capacity", "Portfolio capacity status", capacity["status"], as_of=at)
        facts.add("portfolio", "reserved_total", "Reserved strategy budget in USD", capacity["reserved_budget_usd"]["total"], as_of=at)


def _rows(facts: _Facts, source: str, key: str, name: str | None) -> list[tuple[int, Mapping[str, Any]]]:
    """At most five rows with their numbers; a named one that is not there becomes a fact of its own."""
    rows = facts.read(source)
    if rows is None:
        return []
    found = [r for r in rows if name in (None, r[key])][:5]
    if not found and name is not None:
        facts.add(source, "named", "The one that the question names", None, reason="NOT_IN_THE_LATEST_ROWS")
    return list(enumerate(found, 1))


def _context_facts(facts: _Facts, view: str, name: str | None) -> None:
    if view == "paper":
        for number, row in enumerate((facts.read("paper_positions") or {"items": ()})["items"], 1):
            facts.add("paper_positions", f"{number}.asset", f"Paper position {number} asset", row["asset_id"])
            facts.add("paper_positions", f"{number}.quantity", f"Paper position {number} quantity", row["quantity"])
            facts.add("paper_positions", f"{number}.mark", f"Paper position {number} price", row["mark"], reason="HELD_POSITION_WITHOUT_PRICE")
        risk = facts.read("paper_risk")
        if risk is not None:
            facts.add("paper_risk", "deny_count", "Paper orders denied by risk", risk["deny_count"])
            facts.add("paper_risk", "latest", "Latest paper risk decision", risk["latest_decision"] and risk["latest_decision"]["result"], reason="NO_DECISION")
    elif view == "strategy":
        for number, row in _rows(facts, "strategies", "strategy_version_id", name):
            held = row["current_allocation"]
            # The time of creation belongs to the version alone; the row has no time for its present state.
            facts.add("strategies", f"{number}.id", f"Strategy {number} version", row["strategy_version_id"], as_of=row["created_time_ns"])
            facts.add("strategies", f"{number}.health", f"Strategy {number} health", row["current_health_state"])
            facts.add("strategies", f"{number}.evidence", f"Strategy {number} evidence posture", row["evidence_posture"])
            facts.add("strategies", f"{number}.budget", f"Strategy {number} reserved budget in USD", held and held["active_budget_usd"], reason="NO_ALLOCATION")
            facts.add("strategies", f"{number}.restrictions", f"Strategy {number} active restrictions", row["active_restriction_count"])
    elif view == "assessment":
        for number, row in _rows(facts, "assessments", "assessment_id", name):
            for key, label in (("assessment_id", "id"), ("strategy_version_id", "strategy"), ("lifecycle_action", "advised action"),
                               ("recommended_health_state", "advised health"), ("confidence_label", "confidence")):
                facts.add("assessments", f"{number}.{key}", f"Assessment {number} {label}", row[key], as_of=row["decision_time_ns"])
    elif view in ("role", "operations"):
        found = facts.read("improvement")
        if found is not None:
            _improvement_facts(facts, found["projection"], name if view == "role" else None, view == "operations")
    elif view == "market":
        for number, row in _rows(facts, "market_recent", "market_id", name):
            for key, label in (("event_kind", "kind"), ("status", "status"), ("book_ready", "book ready"), ("market_id", "market")):
                facts.add("market_recent", f"{number}.{key}", f"Market observation {number} {label}", row[key], as_of=row["received_at"], kind="RECORDED")
    elif view == "experiment":
        for number, row in _rows(facts, "experiment_rows", "experiment_id", name):
            for key, label in (("experiment_id", "id"), ("lifecycle_state", "state"), ("result_status", "result"), ("trial_number", "trial")):
                facts.add("experiment_rows", f"{number}.{key}", f"Experiment {number} {label}", row[key],
                          as_of=row["preregistered_at"] if key == "experiment_id" else None)  # its state and result came later


def _improvement_facts(facts: _Facts, data: Mapping[str, Any], role: str | None, operations: bool) -> None:
    section = data.get("operations")
    if operations:
        if section is None:
            facts.add("improvement", "operations", "Recorded operations section", None, kind="RECORDED")
            return
        at = section["generated_at"]
        for key, label in (("mode", "Recorded operations mode"), ("kill_state", "Recorded kill switch state"), ("cost_per_event_usd", "Recorded cost per event in USD")):
            facts.add("improvement", key, label, section[key], as_of=at, kind="RECORDED", reason="UNKNOWN_COST" if key.startswith("cost") else "NOT_RECORDED")
        for number, code in enumerate(section["blockers"][:12], 1):
            facts.add("improvement", f"blocker.{number}", f"Recorded blocker {number}", code, as_of=at, kind="RECORDED")
        return
    number = 0
    for case in data["cases"]:
        for cell in case["roles"]:
            if role in (None, cell["role"]) and number < 8:
                number += 1
                for key, label in (("role", "name"), ("state", "state"), ("reason", "reason")):
                    facts.add("improvement", f"role.{number}.{key}", f"Specialist role {number} {label}", cell[key], kind="RECORDED")
    if number == 0 and role is not None:
        facts.add("improvement", "named", "The one that the question names", None, reason="NOT_FOUND", kind="RECORDED")


def collect_facts(reads: Mapping[str, Callable[..., Any]], context: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """At most sixty bounded facts: always the overview, and first those of the named context."""
    facts = _Facts(reads)
    if context is not None:
        _context_facts(facts, context["view"], context["id"])
    _overview_facts(facts)
    return facts.items


# ------------------------------------------------------------------ reply

def _numbers(text: str) -> set[str]:
    """The numbers of a text in one spelling. A digit of another script is kept as it is and so never matches."""
    text = _SIGN.sub("-", _seen(text)).translate(_MINUS)
    text = re.sub(r"(?<![0-9])[.,](?=[0-9])", "0.", text)  # .5 is a half, not a five
    found = {c for c in text if c.isnumeric() and not c.isascii()}
    for word, size in _NUMBER.findall(text):
        plain = re.sub(r",(?=[0-9]{3}(?![0-9]))", "", word)
        try:
            plain = format(Decimal(plain).normalize(), "f")
        except InvalidOperation:
            pass
        found.add(plain + size.strip().lower())
    return found


def proves(text: str, fact: Mapping[str, Any]) -> bool:
    """True when the whole text only repeats one fact: [the] label, one of : is are was were, value [as of time] [from source] [.]

    No other word may stand anywhere, because even a small one before the label or the value can turn the meaning."""
    if fact["value"] is None:
        return False
    label, value, source = (re.escape(fact[key]) for key in ("label", "value", "source"))
    at = "" if fact["as_of"] is None else rf"( (?i:as of|at) {re.escape(fact['as_of'])})?"
    return re.fullmatch(rf"(?i:the )?(?i:{label})( ?: ?| (?i:is|are|was|were) ){value}{at}( (?i:from|in) {source})?\.?", " ".join(text.split())) is not None


def check_reply(text: str, mode: str, question: str, facts: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The answer and the proposal of a reply, each statement marked as proven or not; _Refused with one code for a refused one."""
    def need(condition: object, code: str) -> None:
        if not condition:
            raise _Refused(code)

    data = None
    if len(text.encode("utf-8", "replace")) <= MAX_REPLY_BYTES:
        try:
            data = access.strict_json(text.encode("utf-8"))
        except ValueError:
            pass
    need(type(data) is dict and set(data) == {"summary", "unknowns", "assumptions", "challenge", "proposal"}, "REPLY_FORM")
    lists = [data[key] for key in ("unknowns", "assumptions")]
    need(all(type(v) is list and len(v) <= 20 and all(_plain_text(t, 500) for t in v) for v in lists)
         and type(data["summary"]) is list and 1 <= len(data["summary"]) <= 12
         and all(type(s) is dict and set(s) == {"fact", "text"} and (s["fact"] is None or type(s["fact"]) is str) and _plain_text(s["text"], 1000) for s in data["summary"])
         and (data["challenge"] is None or _plain_text(data["challenge"], 2000)), "REPLY_FORM")
    proposal, purpose = data["proposal"], []
    if proposal is not None:
        need(type(proposal) is dict and set(proposal) == {"kind", "purpose"} and _plain_text(proposal["purpose"], 1000)
             and type(proposal["kind"]) is str and proposal["kind"] in AUTHORIZED_ELSEWHERE, "REPLY_FORM")
        purpose = [proposal["purpose"]]
    need((proposal is None) == (mode == "ASK") and (mode != "RESEARCH" or proposal["kind"] == "RESEARCH_TASK")
         and (mode != "DIRECT" or proposal["kind"] != "RESEARCH_TASK"), "REPLY_PROPOSAL")
    known = {fact["id"]: fact for fact in facts}
    names = list(dict.fromkeys(s["fact"] for s in data["summary"] if s["fact"] is not None))
    need(all(name in known for name in names), "EVIDENCE_NOT_SUPPLIED")
    cited = [known[name] for name in names]
    given_text = " ".join(str(part) for fact in cited for part in fact.values() if part is not None)
    # The name of a fact is no ground: ".1" at its end is no 0.1.
    allowed = _numbers(question) | _numbers(" ".join(str(part) for fact in cited for key, part in fact.items() if key != "id" and part is not None))
    texts = [*(s["text"] for s in data["summary"]), *data["unknowns"], *data["assumptions"], *([data["challenge"]] if data["challenge"] else []), *purpose]
    need(all(_numbers(t) <= allowed for t in texts), "NUMBER_NOT_GROUNDED")
    need(not any(_AMOUNT_WORD.search(_seen(unicodedata.normalize("NFKC", t))) for t in texts), "AMOUNT_AS_WORD")
    need(all(c.isascii() or not c.isalpha() or c in given_text for t in texts for c in t), "OTHER_SCRIPT")
    for part in texts:
        spoken = " ".join(_seen(unicodedata.normalize("NFKC", part)).replace("\u2019", "'").split())
        need(not _CARRIED_OUT.search(spoken), "CLAIMS_AN_ACTION")
        for fact in facts:  # an id or value that the host itself supplied is no secret
            for given in (fact["value"], fact["id"]):
                if given is not None and len(given) >= 16:
                    spoken = spoken.replace(given, " ")
        need(not looks_secret(spoken), "SECRET_IN_REPLY")
    statements = [{**s, "proven": s["fact"] is not None and proves(s["text"], known[s["fact"]])} for s in data["summary"]]
    need(data["unknowns"] or any(s["proven"] for s in statements), "NOTHING_PROVEN")
    # summary and evidence stay for a reader of the earlier form. effects is a word of this module and never of the reply.
    answer = {"summary": " ".join(s["text"] for s in statements), "evidence": cited, "unknowns": data["unknowns"], "assumptions": data["assumptions"],
              "challenge": data["challenge"], "statements": statements, "effects": "NONE"}
    if proposal is None:
        return answer, None
    permission, way = AUTHORIZED_ELSEWHERE[proposal["kind"]]
    return answer, {"kind": proposal["kind"], "purpose": proposal["purpose"], "state": "PENDING_AUTHORIZATION", "started": False,
                    "permission_needed": permission, "native_way": way}


# ------------------------------------------------------------------ private directory

class _Directory:
    """One plain private directory with one JSON file for each record, held by one process."""

    def __init__(self, path: Path) -> None:
        self.path, self._held, self.locked = path, None, False  # locked: another process holds it
        self._known: dict[str, tuple[tuple[int, ...], dict[str, Any]]] = {}  # records already checked, by the identity of their file

    def hold(self) -> bool:
        if self._held is not None:
            return True
        try:
            if any(p.is_symlink() for p in (self.path, *self.path.parents)):
                return False
            self.path.mkdir(mode=0o700, exist_ok=True)
            if os.name == "posix" and (self.path.stat().st_mode & 0o077 or self.path.stat().st_uid != os.geteuid()):
                return False
            handle = os.open(self.path / "owner.lock", os.O_RDWR | os.O_CREAT, 0o600)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(handle)
                self.locked = True
                return False
            self._held = handle
            for part in self.path.glob("*.part"):
                part.unlink()
            return True
        except OSError:
            return False

    def release(self) -> None:
        if self._held is not None:
            os.close(self._held)
            self._held = None

    def put(self, name: str, record: dict[str, Any]) -> None:
        part, final = (self.path / f"{name}{end}" for end in (".part", ".json"))
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as handle:
            handle.write(_canonical({"record": record, "sha256": _sha(record)}))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(part, final)

    def write(self, record: dict[str, Any]) -> None:
        self.put(record["request_id"], record)

    def read(self, request_id: str) -> dict[str, Any] | None:
        """The record, or None when the file is missing, changed or no plain file."""
        path = self.path / f"{request_id}.json"
        try:
            info = path.lstat()
            identity = (info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            kept = self._known.pop(request_id, None)
            if kept is not None and kept[0] == identity:
                self._known[request_id] = kept
                return kept[1]
            if path.is_symlink() or not path.is_file() or info.st_size > 1 << 20:
                return None
            data = access.strict_json(path.read_bytes())
            record = data["record"]
            if (set(data) != {"record", "sha256"} or _sha(record) != data["sha256"] or set(record) != RECORD_KEYS or record["schema"] != RECORD_SCHEMA
                    or record["request_id"] != request_id or type(record["states"][0]["at_ns"]) is not int):
                return None
            self._known[request_id] = (identity, record)
            return record
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return None

    def names(self) -> list[str]:
        return [p.stem for p in self.path.glob("chatrequest-*.json")]

    def remove(self, request_id: str) -> None:
        self._known.pop(request_id, None)
        (self.path / f"{request_id}.json").unlink(missing_ok=True)


def _day_time(ns: int) -> str | None:
    """None for a time that has no day, such as the end of a stop that only a new record takes away."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ns // 10**9)) if ns < 1 << 62 else None


class HandOver:
    """The private directory between the web server and the attended command that holds a provider window.

    The command keeps the lock of the directory as long as it runs. Every file is written whole with its digest, and a
    damaged or changed one counts as none."""

    _probing = threading.Lock()

    def __init__(self, path: Path) -> None:
        self.directory = _Directory(path)

    def held(self) -> bool:
        """Another process holds the directory now."""
        with self._probing:  # a second look at the same time would take this one for the holder
            probe = _Directory(self.directory.path)
            if not probe.path.is_dir() or probe.hold():
                probe.release()
                return False
            return probe.locked

    def put(self, name: str, record: dict[str, Any]) -> None:
        self.directory.put(name, record)

    def get(self, name: str) -> dict[str, Any] | None:
        path = self.directory.path / f"{name}.json"
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
                return None
            data = access.strict_json(path.read_bytes())
            if type(data) is not dict or set(data) != {"record", "sha256"} or type(data["record"]) is not dict or _sha(data["record"]) != data["sha256"]:
                return None
            return data["record"]
        except (OSError, ValueError):
            return None

    def drop(self, *names: str) -> None:
        for name in names:
            try:
                (self.directory.path / f"{name}.json").unlink(missing_ok=True)
            except OSError:
                pass  # a file that stays is refused by its request id or its age

    def mark_cancelled(self, request_id: str) -> None:
        try:
            self.put(f"cancel-{request_id}", {"request_id": request_id})
        except OSError:
            pass  # the turn then ends at its own limit

    def cancelled(self, request_id: str) -> bool:
        return self.get(f"cancel-{request_id}") == {"request_id": request_id}


class Chat:
    """Admission, records and the one run. All methods may be called from any thread."""

    def __init__(self, owner: access.OwnerAccess, directory: Path | None, hermes_root: Path | None, offline_test: bool,
                 reads: Mapping[str, Callable[..., Any]], provider_directory: Path | None = None) -> None:
        self.owner, self.hermes_root, self.offline_test, self.reads = owner, hermes_root, offline_test, reads
        self._files = None if directory is None else _Directory(directory)
        self._hand = None if provider_directory is None else HandOver(provider_directory)
        self._lock = threading.RLock()
        self._running: dict[str, Any] | None = None  # request_id, cancelled, stopped, cancel, thread
        self._waiting: list[dict[str, Any]] = []  # the same for the questions behind it, in their order; a restart ends them
        self._runtime: tuple[float, bool] | None = None
        with self._lock:
            if self._files is not None and self._files.hold():
                self._records()  # what an earlier process left open ends here

    # ---------------------------------------------------------------- state

    def _runtime_met(self) -> bool:
        if self.hermes_root is None:
            return False
        now = time.monotonic()
        if self._runtime is None or now - self._runtime[0] > RUNTIME_CHECK_SECONDS:
            from src.research_runtime.hermes_controlled_runtime import conversation

            try:
                met = conversation.runtime_refusal(self.hermes_root) is None
            except OSError:
                met = False
            self._runtime = (now, met)
        return self._runtime[1]

    def _window(self, owner_id: str) -> dict[str, Any] | None:
        """The provider window that an attended command holds open for this owner now, or None."""
        if self._hand is None or self.offline_test:
            return None
        window = self._hand.get("window")
        if window is None or window.get("owner_id") != owner_id:
            return None
        standing = window.get("schema") == STANDING_WINDOW_SCHEMA
        if set(window) != (STANDING_KEYS if standing else WINDOW_KEYS) or not standing and window["schema"] != WINDOW_SCHEMA:
            return None
        if standing and not (all(v is None or type(v) is str and re.fullmatch(r"[A-Z][A-Z0-9_]{2,95}", v) for v in (window["waits"], window["busy"]))
                             and (window["paused_until_ns"] is None or type(window["paused_until_ns"]) is int)):
            return None
        from src.research_runtime.hermes_controlled_runtime import conversation

        numbers = [window[key] for key in ("ends_at_ns", "turns_allowed", "turns_used")]
        if (any(type(n) is not int for n in numbers) or any(type(window[key]) is not str for key in ("window_id", "mode", "model", "effort"))
                or window["mode"] not in WINDOW_MODES or window["closed"] is not None or window["worker_sha256"] != conversation.worker_digest()
                or numbers[0] - time.time_ns() < MIN_WINDOW_NS or not 0 <= numbers[2] <= numbers[1] - (not standing) or not self._hand.held()):
            return None
        return window

    def _state(self) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None]:
        with self._lock:
            owner = None if self.owner.path is None else access.read_owner(self.owner.path)
            held = self._files is not None and self._files.hold()
            runtime = self._runtime_met()
        window = self._window(owner.owner_id) if owner is not None and held and runtime else None
        state = ("OFF" if owner is None or self._files is None else "DIRECTORY_IN_USE" if not held else "RUNTIME_MISSING" if not runtime
                 else "OFFLINE_TEST" if self.offline_test else "PROVIDER_NOT_AUTHORIZED" if window is None else "PROVIDER_PAUSED" if window.get("waits") else WINDOW_MODES[window["mode"]][0])
        return state, [{"name": "OWNER_ACCESS_FILE", "met": owner is not None}, {"name": "CHAT_DIRECTORY", "met": held}, {"name": "HERMES_RUNTIME", "met": runtime},
                       {"name": "PROVIDER_ROUTE", "met": window is not None}, {"name": "OFFLINE_TEST_FLAG", "met": self.offline_test}], window

    def status(self, session: access.OwnerSession | None) -> dict[str, Any]:
        state, prerequisites, window = self._state()
        shown = None if session is None or window is None else {
            "model": window["model"], "effort": window["effort"], "turns_left": window["turns_allowed"] - window["turns_used"],
            "ends_at": _day_time(window["ends_at_ns"])}
        if shown is not None and "waits" in window:
            with self._lock:
                waiting = [w["request_id"] for w in self._waiting]
            shown["standing"] = {"waits": window["waits"], "busy": window["busy"], "waiting": waiting, "most_waiting": MAX_WAITING,
                                 "paused_until": _day_time(window["paused_until_ns"]) if 0 < (window["paused_until_ns"] or 0) < 1 << 61 else None}  # later means: not by itself
        return {"state": state, "owner_access": self.owner.on, "session": None if session is None else session_view(session), "window": shown,
                "prerequisites": prerequisites if session is not None or not self.owner.on else None}

    # ---------------------------------------------------------------- records

    def _read(self, request_id: str) -> dict[str, Any] | None:
        record = self._files.read(request_id)
        if record is not None and record["state"] not in END_STATES and all(r is None or r["request_id"] != request_id for r in (self._running, *self._waiting)):
            record = self._end(record, "INTERRUPTED", "SERVER_STOPPED")
        return record

    def _records(self) -> tuple[list[dict[str, Any]], int]:
        """All right records, newest first, and the number of changed files. Too old and too many ones go."""
        names = self._files.names()
        found = [r for r in map(self._read, names) if r is not None]
        found.sort(key=lambda r: (r["states"][0]["at_ns"], r["request_id"]), reverse=True)
        damaged, oldest = len(names) - len(found), time.time_ns() - MAX_RECORD_NS
        kept = [r for r in found[:MAX_RECORDS] if r["states"][0]["at_ns"] >= oldest or r["state"] not in END_STATES]
        for record in found:
            if record not in kept:
                self._files.remove(record["request_id"])
        return kept, damaged

    def _end(self, record: dict[str, Any], state: str, reason: str | None = None, **more: Any) -> dict[str, Any]:
        ended = {**record, **more, "state": state, "reason": reason, "states": [*record["states"], {"state": state, "at_ns": time.time_ns()}]}
        try:
            self._files.write(ended)
        except OSError:
            pass  # the open record on the disk is read as INTERRUPTED from now on
        return ended

    def _own(self, owner_id: str, request_id: str) -> dict[str, Any]:
        with self._lock:
            held = _REQUEST_ID.fullmatch(request_id) and self._files is not None and self._files.hold()
            record = self._read(request_id) if held else None
        if record is None or record["owner_id"] != owner_id:
            raise ChatError("NOT_FOUND")
        return record

    def one(self, owner_id: str, request_id: str) -> dict[str, Any]:
        return self._own(owner_id, request_id)

    def history(self, owner_id: str) -> dict[str, Any]:
        with self._lock:
            if self._files is None or not self._files.hold():
                raise ChatError("CHAT_UNAVAILABLE")
            records, damaged = self._records()
        items = [r for r in records if r["owner_id"] == owner_id]
        return {"items": items, "count": len(items), "damaged_records": damaged}

    # ---------------------------------------------------------------- one question

    def ask(self, session: access.OwnerSession, raw: bytes) -> tuple[int, dict[str, Any]]:
        question = parse_question(raw)
        content, owner_id = _sha(question), session.owner_id
        state, _, window = self._state()
        with self._lock:
            everyone = self._records()[0] if self._files is not None and self._files.hold() else []
            records = [r for r in everyone if r["owner_id"] == owner_id]
            for record in records:
                if record["client_request_id"] == question["client_request_id"]:
                    if record["content_sha256"] != content:
                        raise ChatError("REPLAY_CONFLICT")
                    return 200, record
            if question["conversation_id"] is not None and all(r["conversation_id"] != question["conversation_id"] for r in records):
                raise ChatError("INVALID_INPUT")
            if state != "OFFLINE_TEST" and window is None or state == "PROVIDER_PAUSED":
                raise ChatError("CHAT_UNAVAILABLE")
            standing = window is not None and "waits" in window
            if self._running is not None and (not standing or len(self._waiting) >= MAX_WAITING - 1):
                raise ChatError("BUSY")
            now = time.time_ns()
            if sum(now - r["states"][0]["at_ns"] < RATE_NS for r in records) >= RATE_COUNT:
                raise ChatError("RATE_LIMITED")
            conversation = question["conversation_id"] or f"conversation-{uuid.uuid4().hex}"
            record = {"schema": RECORD_SCHEMA, "request_id": f"chatrequest-{uuid.uuid4().hex}", "run_id": f"chatrun-{uuid.uuid4().hex}",
                      "client_request_id": question["client_request_id"], "content_sha256": content, "owner_id": owner_id,
                      "session_id": session.session_id, "conversation_id": conversation, "mode": question["mode"], "question": question["question"],
                      "context": question["context"], "state": "QUEUED", "states": [{"state": "QUEUED", "at_ns": now}], "facts_sha256": None,
                      "fact_count": None, "as_of": None, "answer": None, "proposal": None, "reason": None,
                      "witness_id": None, "profile": "OFFLINE_TEST_TRANSPORT" if window is None else ":".join((WINDOW_MODES[window["mode"]][1], window["model"], window["effort"]))}
            try:
                self._files.write(record)
            except OSError:
                raise ChatError("CHAT_UNAVAILABLE") from None
            for old in everyone[MAX_RECORDS - 1:]:
                self._files.remove(old["request_id"])
            earlier = [{"question": r["question"], "summary": " ".join(s["text"] for s in r["answer"].get("statements", ()) if s["proven"]) or "No proven statement.", "note": "EARLIER_TALK"} for r in records
                       if r["conversation_id"] == conversation and r["state"] == "ANSWERED"][:MAX_EARLIER]
            while len(_canonical(earlier)) > MAX_EARLIER_BYTES:
                earlier.pop()
            running = {"request_id": record["request_id"], "cancelled": False, "stopped": False, "cancel": None, "record": record,
                       "ends": time.monotonic() + (MAX_WAIT_NS / 10**9 if standing else RUN_SECONDS)}
            running["thread"] = threading.Thread(target=self._run, args=(record, earlier[::-1], running, window), daemon=True)
            self._waiting.append(running)
            if self._running is None and not self._next():
                raise ChatError("CHAT_UNAVAILABLE")
        return 202, record

    def _next(self) -> bool:
        """Begin the question that waits longest. One runs at a time."""
        self._running = None
        while self._waiting:
            running = self._waiting.pop(0)
            self._running = running
            try:
                running["thread"].start()
                return True
            except RuntimeError:  # the computer gives no more threads
                self._running = None
                self._end(running["record"], "FAILED", "INTERNAL_ERROR")
        return False

    def sign_out(self, owner_id: str) -> None:
        """The owner left: what still waits is not asked any more. A question that runs has been counted and goes on."""
        with self._lock:
            left = [w for w in self._waiting if w["record"]["owner_id"] == owner_id]
            self._waiting = [w for w in self._waiting if w not in left]
            for one in left:
                self._end(one["record"], "CANCELLED")

    def close(self, seconds: float = 10) -> None:
        """The server stops: end the one run, so that no process and no request file of it stays behind."""
        with self._lock:
            running, waiting, self._waiting = self._running, self._waiting, []
            for one in waiting:
                self._end(one["record"], "INTERRUPTED", "SERVER_STOPPED")
            if running is not None:
                running["stopped"] = True
        if running is not None:
            if running["cancel"] is not None:
                running["cancel"]()
            running["thread"].join(seconds)

    def cancel(self, owner_id: str, request_id: str) -> dict[str, Any]:
        """Ask a running question to end; an ended one stays as it is."""
        with self._lock:
            record = self._own(owner_id, request_id)
            waits = next((w for w in self._waiting if w["request_id"] == request_id), None)
            if waits is not None:  # nothing of it has begun
                self._waiting.remove(waits)
                return self._end(record, "CANCELLED")
            running = self._running if record["state"] not in END_STATES else None
            if running is not None:
                running["cancelled"] = True
        if running is not None and running["cancel"] is not None:
            running["cancel"]()
        return record

    def _through(self, window: dict[str, Any], request: dict[str, Any], running: dict[str, Any], started: Callable[..., None],
                 seconds: float) -> tuple[str, str | None, str | None, str | None]:
        """Ask the attended command once and wait for its answer to exactly this request: (state, code, reply, witness id)."""
        hand, request_id, end = self._hand, request["request_id"], time.monotonic() + seconds
        digest = hashlib.sha256(request["message"].encode("utf-8")).hexdigest()
        hand.drop("answer")
        hand.put("ask", {"schema": ASK_SCHEMA, "window_id": window["window_id"], "request": request, "message_sha256": digest, "asked_at_ns": time.time_ns()})
        started(lambda: hand.mark_cancelled(request_id))
        try:
            while True:
                held = hand.held()  # asked before the look at the answer: the command writes it before it ends
                answer = hand.get("answer")
                if answer is not None:
                    reply = answer.get("reply")
                    right = (set(answer) == ANSWER_KEYS and answer["schema"] == ANSWER_SCHEMA and answer["window_id"] == window["window_id"]
                             and (answer["request_id"], answer["nonce"], answer["message_sha256"]) == (request_id, request["nonce"], digest)
                             and answer["state"] in ("ANSWERED", "FAILED", "CANCELLED", "TIMED_OUT")
                             and (answer["code"] is None or type(answer["code"]) is str and re.fullmatch(r"[A-Z][A-Z0-9_]{2,95}", answer["code"]))
                             and (type(reply) is str and hashlib.sha256(reply.encode("utf-8", "replace")).hexdigest() == answer["reply_sha256"]
                                  and type(answer["witness_id"]) is str if answer["state"] == "ANSWERED" else reply is None))
                    return (answer["state"], answer["code"], reply, answer["witness_id"]) if right else ("FAILED", "ANSWER_FOREIGN", None, None)
                if running["cancelled"] or running["stopped"]:
                    end = min(end, time.monotonic() + 5)
                if not held or "waits" in window and (hand.get("window") or window)["window_id"] != window["window_id"]:
                    return "FAILED", "PROVIDER_WINDOW_ENDED", None, None  # nobody, or another process of the service, holds it now
                if time.monotonic() >= end:
                    hand.mark_cancelled(request_id)
                    return "TIMED_OUT", "TIME_LIMIT", None, None
                time.sleep(0.1)
        finally:
            hand.drop("ask", "answer")  # the text of a refused reply stays nowhere

    def _run(self, record: dict[str, Any], earlier: list[dict[str, Any]], running: dict[str, Any], window: dict[str, Any] | None) -> None:
        from src.research_runtime.hermes_controlled_runtime import conversation

        begun, state, reason, more = time.monotonic(), "FAILED", "INTERNAL_ERROR", {}

        def started(cancel: Callable[[], None]) -> None:
            with self._lock:
                running["cancel"] = cancel
                late = running["cancelled"] or running["stopped"]
            if late:
                cancel()

        try:
            with self._lock:
                record = {**record, "state": "RUNNING", "states": [*record["states"], {"state": "RUNNING", "at_ns": time.time_ns()}]}
                self._files.write(record)
            facts = collect_facts(self.reads, record["context"])
            more = {"facts_sha256": _sha(facts), "fact_count": len(facts), "as_of": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            request = conversation.prepare(record["request_id"], {"mode": record["mode"], "question": record["question"], "facts": facts, "earlier": earlier})
            standing = window is not None and "waits" in window
            if standing:  # the service may have begun anew, or have paused, while this one waited
                window = self._window(record["owner_id"])
            left = running["ends"] - time.monotonic() if standing else RUN_SECONDS - (time.monotonic() - begun)
            if running["cancelled"] or running["stopped"]:
                state, reason = "CANCELLED", None
            elif left <= 0:
                state, reason = "TIMED_OUT", "TIME_LIMIT"
            elif standing and (window is None or window.get("waits", "OTHER_WINDOW")):
                state, reason = "FAILED", "PROVIDER_WINDOW_ENDED" if window is None else window.get("waits", "PROVIDER_WINDOW_ENDED")
            else:
                turn = (conversation.run_turn(self.hermes_root, request, started=started, timeout_seconds=left) if window is None
                        else conversation.Turn(*self._through(window, request, running, started, left)))
                state, reason = turn.state, turn.code
                if state == "ANSWERED":
                    more["witness_id"] = turn.witness_id
                    try:
                        more["answer"], more["proposal"] = check_reply(turn.reply, record["mode"], record["question"], facts)
                    except _Refused as refusal:
                        state, reason = "REFUSED", str(refusal)
        except Exception:  # noqa: BLE001 - one closed word; nothing of the error is kept
            state, reason = "FAILED", "INTERNAL_ERROR"
        with self._lock:
            if running["cancelled"] or running["stopped"]:
                state, reason = ("CANCELLED", None) if running["cancelled"] else ("INTERRUPTED", "SERVER_STOPPED")
                more.update(answer=None, proposal=None)
            self._end(record, state, reason, **more)
            self._next()


def session_view(session: access.OwnerSession) -> dict[str, Any]:
    return {"session_id": session.session_id, "owner_id": session.owner_id, "ends_at": session.ends_at, "csrf": session.csrf}
