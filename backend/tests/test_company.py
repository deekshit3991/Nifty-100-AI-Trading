"""What a company's page shows beside prices and filings."""
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app import company as C
from app.core.timeutil import IST, now_ist
from app.models import Instrument, MarketBar, PriceFlag

from test_support import DIPS, NEW, chart


def test_levels_are_those_of_the_buy_list():
    x = chart(DIPS).s
    [z] = [z for z in C.levels(x) if z["low"] < 105]
    assert (z["low"], z["high"], z["times"], z["last"]) == (100, 101, 3, x.dates[NEW - 100])


@pytest.fixture
def client(db, stocks):
    from fastapi.testclient import TestClient

    from app.main import app
    with db() as s:
        ids = dict(s.execute(select(Instrument.symbol, Instrument.id)).all())
        today = now_ist().date()
        for n, d in enumerate([today - timedelta(days=k) for k in range(260, 0, -1)]):
            for symbol in ("INFY", "NIFTY IT"):
                p = 100 + n % 7 if n >= 200 or symbol != "INFY" else 200 + n % 7
                s.add(MarketBar(instrument_id=ids[symbol], interval="day", ts=datetime.combine(d, time(), IST), session_date=d, open=p, high=p + 1, low=p - 1, close=p, volume=10, source="kite"))
        d = today - timedelta(days=60)
        s.add(PriceFlag(instrument_id=ids["INFY"], interval="day", ts=datetime.combine(d, time(), IST), session_date=d, kind="demerger", note="x"))
        s.get(Instrument, ids["INFY"]).industry = "Information Technology"
    return TestClient(app)


def test_the_page(client):
    d = client.get("/api/v1/instruments/INFY/deep").json()
    assert set(d) == {"averages", "zones", "owners", "deals", "results", "sector"} and len(d["averages"]) == 260 and d["averages"][10] == {"date": d["averages"][10]["date"], "a20": None, "a50": None, "a200": None}
    assert d["averages"][-1]["a20"] == pytest.approx(103, abs=2) and d["averages"][199]["a20"] == pytest.approx(203, abs=4)  # before the demerger in prices of that time
    assert d["sector"]["symbol"] == "NIFTY IT" and [m["symbol"] for m in d["sector"]["members"]] == ["INFY"] and "trail" not in d["sector"]
    d = client.get("/api/v1/instruments/NIFTY%20IT/deep").json()
    assert d["owners"] == [] and d["results"] is None and d["sector"]["members"]
    assert client.get("/api/v1/instruments/RELIANCE/deep").json()["averages"] == [] and client.get("/api/v1/instruments/NOPE/deep").status_code == 404


@pytest.mark.parametrize("path", ["strategy", "strategy/backtest", "paper", "ideas", "ideas/trades", "instruments/INFY/support"])
def test_older_strategies_are_gone(client, path):
    assert client.get(f"/api/v1/{path}").status_code == 404
