from datetime import date, timedelta

import pytest

from app import trading as T


def test_charges():
    # 1 lakh bought and sold: 200 STT, 15 stamp, 6.14 exchange, 0.20 SEBI, 1.14 GST, 15.34 for the sale
    assert T.charges(100_000, 100_000) == pytest.approx(237.82, abs=0.01)


def test_a_demerger_is_no_fall():
    days = [date(2025, 1, 1) + timedelta(days=n) for n in range(6)]
    flat = lambda v: [100.0 * v] * 3 + [60.0 * v] * 3
    x = T.Stock(1, "X", "X", "", days, flat(1), flat(1.01), flat(.99), flat(1), [10] * 6, demergers=[days[3]]).prepare()
    y = T.without_gaps(x)
    assert y.c == [60] * 6 and y.h[0] == pytest.approx(60.6) and y.at[days[3]] == 3 and x.c[0] == 100
    assert T.without_gaps(T.Stock(1, "X", "X", "", days, flat(1), flat(1), flat(1), flat(1), [10] * 6).prepare()).c[0] == 100


def test_sectors():
    assert T.sector_of("SBIN", "Financial Services") == "NIFTY PSU BANK" and T.sector_of("OTHER", "Financial Services") == "NIFTY FIN SERVICE" and T.sector_of("OTHER", "Consumer Services") is None


def test_rounded_for_storage():
    assert T.tidy({"a": 1.23456, "b": [date(2026, 1, 2), (2.0004, None)]}) == {"a": 1.235, "b": ["2026-01-02", [2.0, None]]}
