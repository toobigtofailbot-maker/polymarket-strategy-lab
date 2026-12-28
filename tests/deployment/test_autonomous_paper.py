"""S10-CAP-AUTONOMOUS-PAPER-SYSTEM-01: the standing record, the three services and their whole chain.

Every test builds the production layout in a temporary tree. The uid-0 trust rule is exercised by replacing one module constant
in-process; its production value is asserted. The feed and the model of these tests are FIXTURE: they prove the mechanism and
say nothing about a market or a profit. Linux-only (flock, POSIX ownership).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid"), reason="Linux-only: flock and POSIX ownership")

from src.data_layer.analytical_research import research_adaptation as RA  # noqa: E402
from src.data_layer.analytical_research.research_optimization import CycleStop  # noqa: E402
from src.research_runtime import autonomous_paper as AP  # noqa: E402
from tools.deployment import run_autonomous_paper as W  # noqa: E402
from tools.deployment import run_research_cycle as RR  # noqa: E402
from tools.deployment import runtime_baseline as RB  # noqa: E402

RELEASE, S = "e" * 40, 1_000_000_000
START = 1_798_761_600 * S  # 2027-01-01T00:00:00Z
H = 3600 * S


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def utc(ns: int) -> str:
    from src.data_layer.analytical_research import research_cycle as RC
    return RC.ns_utc(ns)


def exploration(**change) -> dict:
    return dict(dict(schema_id="s10-paper-exploration-v1", target_percent=10, upper_percent=20, window=20, standard_first=4, thesis_percent="1", aggregate_percent="5",
                     daily_loss_percent="2", comparator_percent=20, min_edge="0.02", seed="SYNTHETIC-SEED"), **change)


def record(*path_and_value, fixture=True, provider=None, **change) -> dict:
    """One right record; ``path_and_value`` = ("paper.shares", "5") changes one leaf, DROP removes it."""
    value = dict(
        schema_id=AP.RECORD_SCHEMA, authorization_id="standing-fixture-01", mode="PAPER_ONLY", owner=dict(name="Fixture Owner", owner_id="fixture-owner"),
        issued=utc(START), valid_from=utc(START), entries_until=utc(START + 20 * 24 * H), valid_until=utc(START + 21 * 24 * H), release=RELEASE,
        host_sha256=sha(b"f" * 32),
        sources=dict(market=dict(source=AP.FIXTURE_SOURCE if fixture else AP.PUBLIC_SOURCE, rights_statement="Synthetic pages of this test."),
                     cards=["fed-press-feed", "fed-calendar-page", "nws-observation"],
                     topics=[dict(topic_id="fed-decision", words=["fed"], need=dict(topic="MONETARY_POLICY", params={}, fields=["monetary_statement_date"], authority=None, max_age_seconds=7776000, min_origins=2, max_requests=2)),
                             dict(topic_id="weather-austin", words=["temperature", "austin"], need=dict(topic="WEATHER", params=dict(station="KAUS"), fields=["temperature_c"], authority="weather.gov", max_age_seconds=7200, min_origins=2, max_requests=1))]),
        universe=dict(pages_per_scan=2, markets_per_segment=8, min_hours_to_end=1, max_hours_to_end=2000, min_open_interest="0", min_volume="0", excluded_words=["parlay"], rows_per_segment=60_000),
        paper=dict(shares="10", min_edge="0.02", latency_ms=1000, data_age_seconds=60, markout_seconds=30, holding_hours=48,
                   risk_limits=dict(initial_cash="1000", max_single_order_notional="100", max_per_market_gross_exposure="100", max_total_gross_exposure="600", max_session_drawdown="500",
                                    max_utc_day_loss="500", minimum_free_cash_reserve="0", max_open_orders=20, max_position_quantity="100"),
                   fee_bound=dict(fee_rate="0.05", fee_exponent=1), exploration=exploration(), open_entries=dict(theme=1, topic=4, all=6)),
        learning=dict(schema_id=RA.PROFILE_SCHEMA_V2, targets=[RA.IDEAS], max_jobs=24, policy_sha256=next(k for k, p in RA.POLICIES.items() if "review" in p["lesson"]), admitted_lessons=[]),
        provider=provider or dict(route="OFF"), storage=dict(max_bytes=1 << 34, max_days=30), timing=dict(segment_seconds=300))
    value.update(change)
    value = copy.deepcopy(value)
    for path, leaf in path_and_value:
        at = value
        *way, last = path.split(".")
        for step in way:
            at = at[int(step) if step.isdigit() else step]
        if leaf is DROP:
            del at[last]
        else:
            at[last] = leaf
    return value


DROP = object()


def route(**change) -> dict:
    return dict(dict(route=AP.ROUTE_FIXTURE, statements=dict.fromkeys(AP.STATEMENTS, True), selection_sha256="a" * 64, quota_root="/var/lib/polymarket/quota", allowance_bp=[4000, 5000],
                     chat_headroom_bp=[1000, 1000], campaigns_per_day=20, turns_per_day=40, forecast_valid_minutes=600, chat=dict(model="gpt-5.5", effort="medium", turns_per_claim=4)), **change)


def raw_of(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True).encode()


class Clock:
    """The time of one test. Waiting moves it; nothing here sleeps."""

    def __init__(self, at=START + H) -> None:
        self.at, self.waits, self.then = at, [], None

    def __call__(self) -> int:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.at += int(seconds * S)
        if self.then is not None:
            self.then(self)


@pytest.fixture
def host(tmp_path, monkeypatch):
    """The production layout; what production gives to root belongs to the test user here."""
    assert W.TRUSTED_OWNER_UID == 0 and str(W.RECORD_DIR) == "/etc/polymarket/autonomous-paper" and str(W.STATE_ROOT) == "/var/lib/polymarket/autonomous_paper"
    folder, state, machine = tmp_path / "etc", tmp_path / "state", tmp_path / "machine-id"
    folder.mkdir(mode=0o755)
    state.mkdir(mode=0o750)
    machine.write_bytes(b"f" * 32 + b"\n")
    for module, name, value in ((W, "TRUSTED_OWNER_UID", os.geteuid()), (W, "RECORD_DIR", folder), (W, "STATE_ROOT", state), (RB, "MACHINE_ID_PATH", machine), (RR, "active_release", lambda: RELEASE)):
        monkeypatch.setattr(module, name, value)
    return tmp_path


def install(value: dict | bytes, mode=0o644) -> str:
    raw, path = value if type(value) is bytes else raw_of(value), W.RECORD_DIR / W.RECORD_NAME
    if path.is_symlink() or path.exists():
        path.unlink()
    path.write_bytes(raw)
    path.chmod(mode)
    return sha(raw)


def world(clock=None, **more) -> W.World:
    clock = clock or Clock()
    return W.World(fixture=True, clock=clock, sleep=clock.sleep, **more)


def refusal(call, *args, **how) -> str | None:
    try:
        call(*args, **how)
    except CycleStop as stop:
        return str(stop)
    return None


LEAVES = [
    ("RECORD_FIELDS_INVALID", ("live", True)), ("RECORD_FIELDS_INVALID", ("mode", DROP)), ("RECORD_INVALID", ("schema_id", "x")), ("RECORD_INVALID", ("authorization_id", "short")),
    ("RECORD_INVALID", ("release", "e" * 39)), ("MODE_NOT_PAPER_ONLY", ("mode", "LIVE")), ("MODE_NOT_PAPER_ONLY", ("mode", "paper_only")), ("OWNER_INVALID", ("owner.owner_id", "")), ("OWNER_INVALID", ("owner.more", 1)),
    ("RECORD_FOREIGN_RELEASE", ("release", "d" * 40)), ("RECORD_FOREIGN_HOST", ("host_sha256", "0" * 64)),
    ("RECORD_TIMES_INVALID", ("valid_until", utc(START + 31 * 24 * H + S))), ("RECORD_TIMES_INVALID", ("entries_until", utc(START + 22 * 24 * H))), ("RECORD_TIMES_INVALID", ("valid_from", utc(START - S))),
    ("RECORD_TIMES_INVALID", ("issued", "2027-01-01")), ("RECORD_TIMES_INVALID", ("issued", 1)),
    ("SOURCES_INVALID", ("sources.market.source", "OTHER")), ("SOURCES_INVALID", ("sources.market.rights_statement", " ")), ("SOURCES_INVALID", ("sources.cards", ["gdelt"])),
    ("TOPICS_INVALID", ("sources.topics", [])), ("TOPICS_INVALID", ("sources.topics.0.words", [])), ("TOPICS_INVALID", ("sources.topics.0.topic_id", "weather-austin")),
    ("TOPICS_INVALID", ("sources.topics.1.need.params", dict(station="../x"))), ("TOPIC_WITHOUT_ADMITTED_SOURCE", ("sources.cards", ["nws-observation"])),
    ("UNIVERSE_INVALID", ("universe.max_hours_to_end", 1)), ("UNIVERSE_INVALID", ("universe.rows_per_segment", 60_001)), ("UNIVERSE_INVALID", ("universe.excluded_words", ["A"])),
    ("MARKETS_FEWER_THAN_OPEN_ENTRIES", ("universe.markets_per_segment", 5)), ("RISK_LIMITS_INVALID", ("paper.risk_limits.max_session_drawdown", "1001")),
    ("RISK_LIMITS_INVALID", ("paper.risk_limits.max_position_quantity", DROP)), ("RISK_LIMITS_INVALID", ("paper.risk_limits.initial_cash", 1000)), ("RISK_LIMITS_INVALID", ("paper.risk_limits.max_open_orders", 51)),
    ("FEE_BOUND_INVALID", ("paper.fee_bound.fee_rate", "0")), ("FEE_BOUND_INVALID", ("paper.fee_bound.fee_rate", "0.21")), ("OPEN_ENTRIES_INVALID", ("paper.open_entries.all", 9)),
    ("OPEN_ENTRIES_INVALID", ("paper.open_entries.theme", 0)), ("OPEN_ENTRIES_INVALID", ("paper.open_entries.topic", 7)), ("EXPLORATION_INVALID", ("paper.exploration.upper_percent", 21)),
    ("EXPLORATION_INVALID", ("paper.exploration.thesis_percent", "x")), ("ADAPTATION_PROFILE_INVALID", ("learning.max_jobs", 25)), ("STORAGE_INVALID", ("storage.more", 1)), ("TIMING_INVALID", ("timing.segment_seconds", True)),
]


def test_nothing_runs_without_one_exact_root_owned_paper_record(host, monkeypatch, capsys):
    """R001"""
    read = lambda: refusal(W.read_standing, world())  # noqa: E731
    begun = []
    run = lambda part="step": W.serve(part, lambda gate, w: begun.append(part) or (lambda found: 1), world())  # noqa: E731
    assert read() == "RECORD_MISSING" and refusal(run) == "RECORD_MISSING"  # off without a record
    install(record())
    assert read() is None and W.read_standing(world()).allows == "ACTIVE"
    for code, change in LEAVES:
        install(record(change))
        assert read() == code, (code, change)
    for part, name, (low, high) in ((p, n, span) for p, spans in AP.WHOLE.items() for n, span in spans.items()):
        for bad in (low - 1, high + 1, str(low), float(low), True, None):
            install(record((f"{part}.{name}", bad)))
            assert read() in ("RECORD_INVALID" if type(bad) is float else f"{part.upper()}_INVALID",), (part, name, bad)
    for part, name, (low, high) in ((p, n, span) for p, spans in AP.AMOUNT.items() for n, span in spans.items()):
        for bad in (str(AP.Decimal(high) + 1), "-1", "1e1", "NaN", " 1", 1, None, *(["0"] if AP.Decimal(low) > 0 else [])):
            install(record((f"{part}.{name}", bad)))
            assert read() == f"{part.upper()}_INVALID", (part, name, bad)
    # The provider: all four statements of the owner, one route, and never a real route beside a synthetic feed.
    install(record(provider=route()))
    assert read() is None
    said = lambda **change: dict(dict.fromkeys(AP.STATEMENTS, True), **change)  # noqa: E731
    for name in AP.STATEMENTS:
        for bad in (said(**{name: False}), said(**{name: "true"}), said(**{name: 1}), {k: True for k in AP.STATEMENTS if k != name}):
            install(record(provider=route(statements=bad)))
            assert read() == "PROVIDER_STATEMENT_MISSING"
    for code, change in (("PROVIDER_ROUTE_INVALID", dict(route="API_KEY")), ("FIXTURE_AND_REAL_MIXED", dict(route=AP.ROUTE_PLAN)), ("PROVIDER_INVALID", dict(allowance_bp=[8501, 1])),
                         ("PROVIDER_INVALID", dict(chat_headroom_bp=[4001, 0])), ("PROVIDER_INVALID", dict(quota_root="relative")), ("PROVIDER_INVALID", dict(quota_root="/a/../b")), ("PROVIDER_INVALID", dict(more=1)),
                         ("PROVIDER_INVALID", dict(chat=dict(model="m", effort="e", turns_per_claim=11))), ("PROVIDER_INVALID", dict(campaigns_per_day=101)), ("PROVIDER_INVALID", dict(turns_per_day=201)),
                         ("PROVIDER_INVALID", dict(forecast_valid_minutes=4))):
        install(record(provider=route(**change)))
        assert read() == code, change
    install(record(provider=dict(route="OFF", more=1)))
    assert read() == "PROVIDER_INVALID"
    # The bytes.
    good = raw_of(record())
    for raw in (b"", b"[]", b"{", b"x" * 70_000, good[:-1] + b',"mode":"PAPER_ONLY"}', good.replace(b'"max_days": 30', b'"max_days": NaN'), good.replace(b'"max_days": 30', b'"max_days": 3e1')):
        install(raw)
        assert read() == "RECORD_INVALID", raw[:30]
    # A real record never meets a synthetic world, and the other way round.
    install(record(fixture=False))
    assert read() == "FIXTURE_AND_REAL_MIXED" and refusal(W.read_standing, W.World(clock=Clock())) is None
    install(record())
    assert refusal(W.read_standing, W.World(clock=Clock())) == "FIXTURE_AND_REAL_MIXED"
    # Who can write it.
    path = W.RECORD_DIR / W.RECORD_NAME
    for mode in (0o664, 0o646, 0o666):
        install(record(), mode)
        assert read() == "RECORD_UNTRUSTED"
    install(record())
    os.link(path, host / "second-name")
    assert read() == "RECORD_UNTRUSTED"
    (host / "second-name").unlink()
    assert read() is None
    W.RECORD_DIR.chmod(0o775)
    assert read() == "RECORD_UNTRUSTED"
    W.RECORD_DIR.chmod(0o755)
    path.rename(host / "elsewhere")
    path.symlink_to(host / "elsewhere")
    assert read() == "RECORD_UNTRUSTED"
    path.unlink()
    path.mkdir()
    assert read() == "RECORD_UNTRUSTED"
    path.rmdir()
    install(record())
    with monkeypatch.context() as patch:
        patch.setattr(W, "TRUSTED_OWNER_UID", os.geteuid() + 1)
        assert read() == "RECORD_UNTRUSTED" and refusal(W.cmd_authorize, path) == refusal(W.cmd_revoke) == refusal(W.cmd_resume) == "OWNER_ROOT_REQUIRED"
    assert begun == []
    # The template grants nothing, and only a typed digest at a terminal installs a record.
    path.unlink()
    assert W.main(["template"]) == 0
    draft = json.loads(capsys.readouterr().out)
    install(draft)
    assert read() is not None and refusal(W.cmd_authorize, path) is not None
    path.unlink()
    given, typed = host / "given.json", []
    now = __import__("time").time_ns()
    given.write_bytes(raw_of(record(fixture=False, issued=utc(now - S), valid_from=utc(now - S), entries_until=utc(now + H), valid_until=utc(now + 2 * H))))
    assert W.main(["authorize", "--record", str(given)]) == 1 and json.loads(capsys.readouterr().out)["reason"] == "OPERATOR_TERMINAL_REQUIRED"
    monkeypatch.setattr(RR, "_typed_digest", lambda: typed[-1])
    for word in ("", "yes", sha(b"other"), sha(given.read_bytes()).upper()):
        typed.append(word)
        assert refusal(W.cmd_authorize, given) == "TYPED_DIGEST_MISMATCH" and not path.exists()
    typed.append(sha(given.read_bytes()))
    assert W.cmd_authorize(given)["status"] == "RECORD_INSTALLED" and path.read_bytes() == given.read_bytes() and path.stat().st_mode & 0o777 == 0o644
    given.write_bytes(raw_of(record()))
    assert refusal(W.cmd_authorize, given) == "FIXTURE_AND_REAL_MIXED"
    # One function of the system writes into the folder of the record, and only the three commands of root call it.
    source = Path(W.__file__).read_text(encoding="utf-8")
    assert source.count("_install(") == 3 and "RECORD_DIR" not in Path(AP.__file__).read_text(encoding="utf-8")


def test_stop_revoke_and_expiry_end_every_part_and_children_stay_inside(host, monkeypatch):
    """R002"""
    monkeypatch.setattr(RR, "_typed_digest", lambda: "x")
    digest = install(record())
    for part in W.PARTS:
        clock, steps, closed = Clock(START - 25 * S), [], []

        class Work:
            def __call__(self, found):
                steps.append((clock(), found.allows))
                return 24 * 3600

            def close(self, reason):
                closed.append(reason)

        clock.then = lambda c: (c.at == START + 5 * S + 3 * 24 * H and W.cmd_stop(), len(c.waits) == 12 and W.cmd_resume())
        out = W.serve(part, lambda gate, w: Work(), world(clock))
        assert out == dict(status="ENDED", reason="EXPIRED") and closed == ["EXPIRED"]
        # Not before its time, many steps without any input, waiting at STOP with ten seconds, only exits at the end.
        assert clock.waits[:3] == [10] * 3 and steps[0] == (START + 5 * S, "ACTIVE") and clock.waits[6:12] == [10] * 6 and len(steps) == 21
        assert [a for _, a in steps] == ["ACTIVE"] * 20 + ["EXITS_ONLY"]
    # Revoked: at once, for every part, and the same bytes never work again.
    clock, steps = Clock(), []
    clock.then = lambda c: len(c.waits) == 2 and W.cmd_revoke()
    assert W.serve("step", lambda gate, w: lambda found: steps.append(1) or 60, world(clock)) == dict(status="ENDED", reason="REVOKED") and len(steps) == 2
    install(record())
    assert W.read_standing(world()).allows == "REVOKED" and W.serve("collect", lambda gate, w: pytest.fail("began"), world())["reason"] == "REVOKED"
    revoked = W.RECORD_DIR / W.REVOKED_NAME
    for raw, code in ((b"{}", "REVOCATIONS_INVALID"), (b"", "REVOCATIONS_INVALID"), (json.dumps(dict(schema_id=W.REVOKED_SCHEMA, revoked=["x"])).encode(), "REVOCATIONS_INVALID")):
        revoked.write_bytes(raw)
        assert refusal(W.read_standing, world()) == code  # a damaged list is no empty list
    revoked.chmod(0o666)
    assert refusal(W.read_standing, world()) == "REVOCATIONS_UNTRUSTED"
    revoked.unlink()
    # Another record while a service runs: this service ends, it does not go on under new limits.
    clock = Clock()
    clock.then = lambda c: install(record(("paper.shares", "11")))
    assert W.serve("models", lambda gate, w: lambda found: 1, world(clock)) == dict(status="ENDED", reason="RECORD_CHANGED")
    # One process for each part.
    install(record())
    clock = Clock()
    second = []

    def again(_clock):
        second.append(refusal(W.serve, "step", lambda gate, w: None, world()))
        W.cmd_revoke()
    clock.then = again
    W.serve("step", lambda gate, w: lambda found: 1, world(clock))
    assert second == ["ALREADY_RUNNING"]
    # A derived receipt is narrower than its record, names its source, and its consumer checks everything again.
    value, now = AP.check_record(raw_of(record()), W._exploration_ok), START + H
    receipt = AP.child(value, digest, "MODEL_TASK", 1, dict(contract="x"), now)
    assert receipt["source"] == "DERIVED_FROM_STANDING_AUTHORIZATION" and receipt["not_after_ns"] == now + 900 * S and "owner" not in json.dumps(receipt)
    ask = lambda r=receipt, kind="MODEL_TASK", used=(), at=now, sha256=digest: refusal(AP.check_child, r, value, sha256, kind, set(used), at)  # noqa: E731
    assert ask() is None and ask(used=[2]) is None
    assert ask(used=[1]) == "DERIVED_ORDINAL_USED" and ask(sha256="0" * 64) == "DERIVED_FROM_ANOTHER_RECORD" and ask(kind="SOURCE_NEED") == "DERIVED_RECEIPT_INVALID"
    assert ask(at=now + 900 * S) == ask(at=now - 1) == "DERIVED_RECEIPT_EXPIRED"
    for change, code in ((dict(not_after_ns=now + 900 * S + 1), "DERIVED_RECEIPT_TOO_WIDE"), (dict(made_at_ns=START - 1, not_after_ns=now), "DERIVED_RECEIPT_TOO_WIDE"), (dict(source="OPERATOR_ATTESTATION"), "DERIVED_RECEIPT_INVALID"),
                         (dict(ordinal=0), "DERIVED_RECEIPT_INVALID"), (dict(ordinal=True), "DERIVED_RECEIPT_INVALID"), (dict(more=1), "DERIVED_RECEIPT_INVALID")):
        assert ask(dict(receipt, **change)) == code, change
    end = AP.utc_ns(value["valid_until"])
    assert AP.child(value, digest, "SOURCE_NEED", 7, {}, end - 5 * S)["not_after_ns"] == end
    assert AP.model_bounds(AP.check_record(raw_of(record(provider=route())), W._exploration_ok), digest)["allowance_bp"] == [4000, 5000]
