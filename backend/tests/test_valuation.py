from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app import valuation as v
from app.core.timeutil import IST

CR = 10**7
ENDS = [date(2024, 3, 31), date(2024, 6, 30), date(2024, 9, 30), date(2024, 12, 31), date(2025, 3, 31)]
OUT = [date(2024, 5, 10), date(2024, 8, 10), date(2024, 11, 10), date(2025, 2, 10), date(2025, 5, 10)]


def filing(n, eps=10, basis="consolidated", capital=100, profit=100, equity=2000, flags=(), hour=12, day=None):
    """10 crore shares of ₹10 each: profit of ₹100 crore is ₹10 a share, equity of ₹2,000 crore is ₹200."""
    published = datetime.combine(day or OUT[n], datetime.min.time(), IST).replace(hour=hour)
    return SimpleNamespace(id=n, basis=basis, template="company", period_end=ENDS[n], published_at=published,
                           eps_company=str(eps), eps_bank=None, eps_insurer=None, capital=str(capital * CR), face="10",
                           equity_owners=None, equity=str(equity * CR), share_capital=None, reserves=None,
                           profit=profit * CR, flags=list(flags))


def last(rows, splits=()):
    return v.steps(v.read(rows, list(splits)))[-1]


def test_four_quarters_are_needed_and_count_from_publication():
    steps = v.steps(v.read([filing(n, hour=18) for n in range(4)], []))
    assert [s["eps"] for s in steps if s["eps"]] == [40]
    assert steps[-1]["start"] == date(2025, 2, 11)  # published after the close, so usable the next day
    assert last([filing(n) for n in (0, 1, 3, 4)])["eps"] is None  # a quarter is missing


def test_eps_moves_to_todays_share_basis_after_a_split():
    # Halved on 1 March 2025: the four earlier reports are on the old basis, the fifth is on the new one.
    rows = [filing(n) for n in range(4)] + [filing(4, eps=5, capital=200)]
    got = last(rows, [(date(2025, 3, 1), 0.5)])
    assert got["eps"] == pytest.approx(20) and got["book"] == pytest.approx(100)


def test_misfiled_share_capital_and_eps_are_repaired():
    assert last([filing(n, capital=1 if n == 3 else 100) for n in range(4)])["book"] == pytest.approx(200)
    assert last([filing(0), filing(1), filing(2), filing(3, eps=1000)])["eps"] == pytest.approx(40)
    # When the profit itself is marked as doubtful, the reported EPS stands.
    rows = [filing(0), filing(1), filing(2), filing(3, eps=12, profit=9000, flags=["profit_split"])]
    assert last(rows)["eps"] == pytest.approx(42)


def test_large_share_issue_counts_at_once_when_the_file_supports_it():
    rows = [filing(n) for n in range(4)] + [filing(4, eps=8, capital=125)]
    assert [round(x.shares / CR, 1) for x in v.read(rows[2:], [])][-1] == 12.5  # the vote alone would be split
    odd = filing(4, eps=10, capital=125)  # its own EPS says nothing changed
    assert v.read([filing(3), odd], [])[-1].shares == pytest.approx(10 * CR)


def test_without_hindsight_later_files_do_not_settle_a_share_count():
    rows = [filing(0, capital=100, profit=0), *(filing(n, capital=200, eps=5) for n in range(1, 5))]
    assert v.read(rows, [])[0].shares == pytest.approx(20 * CR)
    assert v.read(rows, [], hindsight=False)[0].shares == pytest.approx(10 * CR)


def test_misfiled_balance_sheet_is_skipped():
    assert last([filing(n, equity=20 if n == 3 else 2000) for n in range(4)])["book"] == pytest.approx(200)


def test_standalone_published_first_does_not_replace_consolidated():
    rows = [filing(n) for n in range(4)] + [filing(n, eps=1, profit=10, basis="standalone") for n in range(5)]
    assert last(rows)["basis"] == "consolidated"
    assert last([filing(n, eps=1, profit=10, basis="standalone") for n in range(4)])["basis"] == "standalone"


def test_losses_have_no_ratio():
    assert v.ratio(100, -5) is None and v.ratio(100, None) is None and v.ratio(100, 5) == 20
    assert v.agreed([1, 1, 50, 50]) is None and v.agreed([]) is None
