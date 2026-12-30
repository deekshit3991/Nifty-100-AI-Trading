"""The shares in your Kite account, and the search over every company."""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from app import screen as S
from app.core.timeutil import IST, now_ist, now_utc
from app.jobs import Context, companies, filings, holdings, live, prices
from app.jobs.universe import funds, members, wider
from app.models import Holding, Instrument, Job, KiteSession, LivePrice, MarketBar
from app.sources.nse import Constituent

from test_jobs import FakeCompany, widen


def share(symbol, isin, quantity=10, average=100, exchange="NSE", **more):
    return {"tradingsymbol": symbol, "isin": isin, "exchange": exchange, "quantity": quantity, "t1_quantity": 0, "average_price": average, "last_price": 110, "close_price": 105, **more}


class Kite:
    def __init__(self, *shares):
        self.shares, self.lists, self.http = shares, 0, NS(close=lambda: None)

    def holdings(self):
        return list(self.shares)

    def instruments(self, exchange):
        self.lists += 1
        return [{"tradingsymbol": t, "name": n, "segment": "NSE", "instrument_type": "EQ", "instrument_token": str(k)} for k, (t, n) in enumerate((("TINY", "TINY WORKS"), ("GOLDBEES", "NIPPON INDIA GOLD BEES ETF")))], b""


RELIANCE, GOLD = share("RELIANCE", "INE002A01018", 5, 1200.5, "BSE", t1_quantity=3, collateral_quantity=2), share("GOLDBEES", "INF204KB17I5", 40, 90)
SILVER = share("SILVERBEES", "INF204KC1402")
TINY, FOREIGN = share("TINY", "INE999Z01011"), share("ONLYBSE", "INE888Z01012", exchange="BSE")
ALL = lambda s: {h.symbol: h for h in s.scalars(select(Holding))}


def test_only_company_shares_and_all_of_them(db, stocks):
    ctx, kite = Context(), Kite(RELIANCE, SILVER, share("SOLD", "INE777Z01013", 0), share("654GS2034", "IN0020240019"), share("INFY", "INE009A01021", 0, 0, mtf={"quantity": 4, "average_price": 1500}))
    holdings.run(ctx, kite)
    with db() as s:
        got = ALL(s)
        assert {k: (v.quantity, float(v.average_price)) for k, v in got.items()} == {"RELIANCE": (10, 1200.5), "INFY": (4, 1500)}
        assert ctx.details == {"left_out": ["654GS2034", "SILVERBEES"], "joined": []} and kite.lists == 0
        assert not s.scalars(select(Job)).all()
    holdings.run(Context(), Kite())  # everything sold
    with db() as s:
        assert not ALL(s)


def test_a_share_outside_the_lists_joins_the_companies(db, stocks, monkeypatch):
    with db() as s:
        widen(s)
    ctx = Context()
    holdings.run(ctx, Kite(TINY, FOREIGN))
    with db() as s:
        got, new = ALL(s), s.scalar(select(Instrument).where(Instrument.symbol == "TINY"))
        assert (new.name, new.isin, new.is_active, new.in_500, new.industry) == ("Tiny Works", "INE999Z01011", False, False, None) and got["TINY"].instrument_id == new.id and got["ONLYBSE"].instrument_id is None
        assert ctx.details["joined"] == ["TINY"] and {j.name for j in s.scalars(select(Job))} == {"prices", "companies"}
        assert [i.symbol for i in wider(s)] == ["ABB", "TINY", "ZEEL"] and "TINY" not in [i.symbol for i in members(s)]
        assert {c.symbol: c.peer for c in S.load(s, True)[0]} == {"ABB": True, "RELIANCE": True, "TINY": False, "ZEEL": True} and "TINY" not in [c.symbol for c in S.load(s)[0]]
    nse = FakeCompany()
    nse.total = lambda: [Constituent("TINY", "INE999Z01011", "Tiny Works Ltd.", "Capital Goods")]
    companies.run(Context(), client=nse)
    with db() as s:
        new = s.scalar(select(Instrument).where(Instrument.symbol == "TINY"))
        assert (new.name, new.industry) == ("Tiny Works Ltd.", "Capital Goods") and "TINY" in nse.seen
    holdings.run(again := Context(), Kite(TINY))
    assert again.details["joined"] == []
    holdings.run(Context(), Kite())  # sold: it stays in the database, and is no longer loaded
    with db() as s:
        assert [i.symbol for i in wider(s)] == ["ABB", "ZEEL"] and s.scalar(select(Instrument.id).where(Instrument.symbol == "TINY"))


def test_the_gold_fund_has_prices_and_no_scores(db, stocks, web):
    holdings.run(ctx := Context(), kite := Kite(GOLD, RELIANCE))
    with db() as s:
        gold = s.scalar(select(Instrument).where(Instrument.symbol == "GOLDBEES"))
        assert (gold.kind, gold.name, gold.industry, gold.is_active, gold.in_500) == ("fund", "Nippon India Gold BeES", "Gold fund", False, False) and ALL(s)["GOLDBEES"].instrument_id == gold.id
        assert ctx.details == {"left_out": [], "joined": ["GOLDBEES"]} and [j.name for j in s.scalars(select(Job))] == ["prices"]  # it has no results to load
        assert [i.symbol for i in funds(s)] == ["GOLDBEES"] and "GOLDBEES" in [i.symbol for i in live.wanted(s)]
        assert "GOLDBEES" not in [i.symbol for i in members(s) + wider(s)] and "GOLDBEES" not in [c.symbol for wide in (True, False) for c in S.load(s, wide)[0]]
        assert prices.map_instruments(s, kite.instruments("NSE")[0], [gold]) == ({gold.id: "1"}, [])
        for n in range(80, 0, -1):
            d = now_ist().date() - timedelta(days=n)
            s.add(MarketBar(instrument_id=gold.id, interval="day", ts=datetime.combine(d, time(), IST), session_date=d, open=100, high=101, low=99, close=100 + n / 100, volume=10, source="kite"))
    h = next(x for x in web.get("/api/v1/holdings").json()["shares"] if x["symbol"] == "GOLDBEES")
    assert (h["kind"], h["quantity"], h["price"], h["quality"], h["valuation"], h["why"]) == ("fund", 40, 100.01, None, None, None)
    assert next(x for x in web.get("/api/v1/names").json() if x["symbol"] == "GOLDBEES")["kind"] == "fund" and "GOLDBEES" not in {x["symbol"] for x in web.get("/api/v1/companies").json()["rows"]}
    assert web.get("/api/v1/instruments/GOLDBEES").json()["kind"] == "fund" and web.get("/api/v1/instruments/GOLDBEES/deep").json()["sector"] is None and web.get("/api/v1/instruments/GOLDBEES/derivatives").status_code == 200
    holdings.run(again := Context(), Kite(GOLD))
    assert again.details["joined"] == []
    holdings.run(Context(), Kite(RELIANCE))  # sold: no longer loaded
    with db() as s:
        assert not funds(s)


def test_a_new_isin_after_a_split_is_the_same_company(db, stocks):
    holdings.run(ctx := Context(), Kite(share("RELIANCE", "INE002A01026")))
    with db() as s:
        assert ctx.details["joined"] == [] and ALL(s)["RELIANCE"].instrument_id == s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE"))


def test_others_are_not_compared_with_a_share_outside_the_lists():
    tracks = [NS(c=NS(symbol=f"S{n}", industry="Oil", peer=n > 0), model="company", worth=lambda d: None, yields={date(2026, 1, 1): {"earnings": n}}) for n in range(3)]
    assert S.peers_on(tracks, date(2026, 1, 1)) == {("Oil", "earnings"): [1, 2]}


@pytest.fixture
def web(db, stocks):
    from fastapi.testclient import TestClient

    from app.main import app
    with db() as s:
        i, today = s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE")), now_ist().date()
        for n in range(80, 0, -1):
            d = today - timedelta(days=n)
            s.add(MarketBar(instrument_id=i, interval="day", ts=datetime.combine(d, time(), IST), session_date=d, open=1000 + n, high=1001 + n, low=999 + n, close=1000 + n, volume=10, source="kite"))
    return TestClient(app)


def test_the_portfolio_page(db, web):
    assert web.get("/api/v1/holdings").json() == {"read_at": None, "left_out": [], "shares": []}
    holdings.run(Context(), Kite(RELIANCE, FOREIGN))
    other, h = web.get("/api/v1/holdings").json()["shares"]
    assert (other["symbol"], other["price"], other["before"], other["support"]) == ("ONLYBSE", 110, 105, None)
    assert (h["symbol"], h["name"], h["quantity"], h["average"], h["price"], h["before"]) == ("RELIANCE", "Reliance Industries Ltd.", 10, 1200.5, 1001, 1002) and h["on"] == str(now_ist().date() - timedelta(days=1))
    with db() as s:
        s.add(LivePrice(instrument_id=s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE")), price=1010, previous_close=1001, quoted_at=now_utc(), fetched_at=now_utc()))
    h = web.get("/api/v1/holdings").json()["shares"][1]
    assert (h["price"], h["before"], h["on"]) == (1010, 1001, None) and h["at"]
    with db() as s:
        assert "RELIANCE" in [i.symbol for i in live.wanted(s)] and "INFY" not in [i.symbol for i in live.wanted(s)]


def test_the_search_knows_every_company(db, web):
    with db() as s:
        widen(s)
    holdings.run(Context(), Kite(RELIANCE))
    got = {x["symbol"]: x for x in web.get("/api/v1/names").json()}
    assert {"RELIANCE", "INFY", "ABB", "ZEEL", "NIFTY 50"} <= set(got) and got["ABB"]["price"] is None and not got["ABB"]["large"]
    r = got["RELIANCE"]
    assert (r["price"], r["held"], r["listed"], r["large"]) == (1001, True, False, True) and r["day"] == pytest.approx(100 * (1001 / 1002 - 1)) and not got["INFY"]["held"]
    assert {x["symbol"] for x in web.get("/api/v1/companies").json()["rows"]} == {"RELIANCE"}  # the others have no prices


def test_filings_of_the_wider_list_are_kept(db, stocks):
    with db() as s:
        widen(s)
    row = {"symbol": "ZEEL", "an_dt": "29-Dec-2026 10:00:00", "seq_id": "7", "desc": "News", "attchmntText": "x", "attchmntFile": None}
    filings.run(ctx := Context(), client=NS(announcements=lambda d: ([row] if d == now_ist().date() else [], "https://x", b"[]")))
    assert ctx.rows == 1


def test_a_login_reads_the_account(db, web, monkeypatch):
    from app.api import kite_source
    monkeypatch.setattr(kite_source, "exchange_token", lambda t: "token")
    with db() as s:
        s.add(KiteSession(id=1, pending_state="abc", pending_until=now_utc() + timedelta(minutes=5)))
    web.get("/api/v1/kite/callback?request_token=r&state=abc&status=success", follow_redirects=False)
    with db() as s:
        assert "holdings" in s.scalars(select(Job.name)).all()
