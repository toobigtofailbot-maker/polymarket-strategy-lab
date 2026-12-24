"""Simulated risk profiles (S10-CAP-REPO-AUDIT-ICM-CALIBRATION-01 R002): hand-made opportunities, no market data."""
import random
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from src.paper_trading import simulated_risk as SIM
from src.paper_trading.models import PaperTradingError
from src.paper_trading.risk import limits_hash

REPO = Path(__file__).resolve().parents[2]
S = SIM.NS


def row(i=0, entry="0.50", out="0.55", quantity="1000", market=None, at=None, hold=10, **changes):
    start = (at if at is not None else i * 100) * S
    return dict(dict(market_id=market or f"m{i}", asset_id=f"a{market or i}", entry_ns=start, exit_ns=start + hold * S, entry_price=entry, exit_price=out, quantity=quantity), **changes)


def test_simulated_risk_profiles() -> None:
    # By hand: 100 and 400 shares bought at 0.50, sold at 0.55; the second trade loses 0.10 per share.
    rows = [row(0), row(1, out="0.40")]
    small, large = SIM.simulate("SIM_BASELINE", rows), SIM.simulate("SIM_EXPLORATORY", rows)
    assert (small["pnl"], small["max_drawdown"], small["turnover"], small["max_exposure"]) == ("-5", "10", "100", "50")
    assert (large["pnl"], large["max_drawdown"], large["turnover"], large["max_exposure"]) == ("-20", "40", "400", "200")
    assert small["taken"] == large["taken"] == 2 and small["worst_5_percent_mean"] == "-10" and small["largest_market_share_of_gains"] == "1.0"
    assert SIM.simulate("SIM_BASELINE", rows, "0.01")["pnl"] == "-7" and small["fees"] == "UNKNOWN" and small["pnl_per_dollar_traded"] == "-0.05"
    # The displayed size, not the profile, limits a thin book: more allowed risk earns nothing where there is no depth.
    thin = [row(i, quantity="30") for i in range(3)]
    assert SIM.simulate("SIM_BASELINE", thin)["pnl"] == SIM.simulate("SIM_EXPLORATORY", thin)["pnl"] == "4.5"
    # Overlapping signals of one asset count once; concurrent ones stop at the native exposure caps, by their native names.
    assert SIM.simulate("SIM_BASELINE", [row(0, market="x"), row(1, market="x", at=5)])["refused"] == {"ALREADY_HELD": 1}
    crowd = [row(i, at=i) for i in range(9)]
    assert (SIM.simulate("SIM_BASELINE", crowd)["taken"], SIM.simulate("SIM_BASELINE", crowd)["refused"]) == (5, {"MAX_TOTAL_GROSS_EXPOSURE": 4})
    # A losing day stops the small profile at its loss cap; the wide one goes on losing: the freedom has a visible price.
    bad = [row(i, out="0.30") for i in range(9)]
    small, large = SIM.simulate("SIM_BASELINE", bad), SIM.simulate("SIM_EXPLORATORY", bad)
    assert small["refused"] == {"MAX_UTC_DAY_LOSS": 6} and small["pnl"] == "-60" and Decimal(large["pnl"]) < -300 and Decimal(large["max_drawdown"]) > 300
    # Nothing to trade gives no ratio, and the whole comparison is one fixed table with doing nothing beside it.
    empty = SIM.simulate("SIM_BASELINE", [])
    assert (empty["pnl"], empty["pnl_per_dollar_traded"], empty["worst_5_percent_mean"], empty["largest_market_share_of_gains"]) == ("0", None, None, None)
    table = SIM.compare(rows)
    assert [(r["profile"], r["adverse_per_share"]) for r in table["runs"]] == [(p, c) for p in SIM.PROFILES for c in ("0", "0.01", "0.02")] and table["no_trade"]["pnl"] == "0"

    # Whatever the opportunities: the account never goes below its reserve, the caps hold, and the same input gives the same bytes.
    rng = random.Random(3)
    for _ in range(60):
        rows, at = [], 0
        for i in range(rng.randrange(1, 40)):
            at += rng.randrange(0, 20)
            rows.append(row(i, f"0.{rng.randrange(1, 99):02d}", f"0.{rng.randrange(1, 99):02d}", str(rng.randrange(1, 2000)), f"m{rng.randrange(6)}", at, rng.randrange(1, 60)))
        for name, limits in SIM.PROFILES.items():
            got = SIM.simulate(name, rows)
            assert got == SIM.simulate(name, rows) and got["taken"] + sum(got["refused"].values()) >= len(rows) >= got["taken"]
            assert Decimal(got["max_exposure"]) <= Decimal(limits.max_total_gross_exposure) and Decimal(got["pnl"]) >= -Decimal(limits.initial_cash)
            assert Decimal(got["max_drawdown"]) >= max(Decimal(0), -Decimal(got["pnl"]))


@pytest.mark.parametrize("change", [dict(quantity="0"), dict(quantity="-1"), dict(quantity="NaN"), dict(quantity=5), dict(entry_price="0"), dict(entry_price="1"),
                                    dict(exit_price="1.2"), dict(exit_price="Infinity"), dict(exit_ns=0), dict(entry_ns=True), dict(entry_ns=-1), dict(market_id=""), dict(extra=1)])
def test_simulated_risk_refuses_bad_rows(change) -> None:
    with pytest.raises(PaperTradingError):
        SIM.simulate("SIM_BASELINE", [dict(row(3), **change)])
    for rows in (None, [row(3), row(2)], ["x"]):  # not a list, not in time order, not a row
        with pytest.raises(PaperTradingError):
            SIM.simulate("SIM_BASELINE", rows)


def test_simulated_risk_has_no_live_path() -> None:
    """The profiles are named only in this module and its research callers, and are not a live configuration."""
    for name in SIM.PROFILES:
        found = SIM.profile_record(name)
        assert (found["mode"], found["live_eligible"], found["limits_hash"]) == ("PAPER_SIMULATION_ONLY", False, limits_hash(SIM.PROFILES[name]))
    for name in ("", "LIVE", "BASELINE", "AGGRESSIVE", None):
        with pytest.raises(PaperTradingError, match="SIMULATION_PROFILE_INVALID"):
            SIM.simulate(name, [])
    # Loading the evaluator does not load the paper engine; only its one simulation command does.
    code = "import sys; import tools.alpha.run_hf_l2_research; print(sum(m.startswith('src.paper_trading') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-B", "-c", code], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip() == "0"
    users = {p.relative_to(REPO).as_posix() for folder in ("src", "tools") for p in (REPO / folder).rglob("*.py")
             if re.search(r"simulated_risk|SIM_BASELINE|SIM_EXPLORATORY|PAPER_SIMULATION_ONLY", p.read_text(encoding="utf-8"))}
    assert users == {"src/paper_trading/simulated_risk.py", "tools/alpha/run_hf_l2_research.py"}
