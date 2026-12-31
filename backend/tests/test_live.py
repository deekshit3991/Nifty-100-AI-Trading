"""Prices once a minute, the first touch of a stop or target, and a login close to 15:00."""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select, text

from app import buy_page as P
from app import buys as B
from app import worker
from app.core.timeutil import IST, now_utc
from app.jobs import buys as J
from app.jobs import live as L
from app.jobs import screen as SC
from app.models import BuyDay, BuyIdea, BuyOrder, Instrument, Job, KiteSession, LivePrice

DAY = date(2026, 12, 30)  # a Wednesday
AFTER = DAY + timedelta(days=1)
at = lambda h, m, s=0, d=DAY: datetime.combine(d, time(h, m, s), IST)


class Kite:
    def __init__(self, **prices):
        self.prices, self.asked, self.http = prices, [], NS(close=lambda: None)

    def quotes(self, keys):
        self.asked.append(sorted(keys))
        return {f"NSE:{k}": {"last_price": v[0], "timestamp": f"{v[1]:%Y-%m-%d %H:%M:%S}", "ohlc": {"open": v[0], "low": v[2], "high": v[3], "close": 100}} for k, v in self.prices.items() if f"NSE:{k}" in keys}, []


@pytest.fixture
def held(db, stocks, monkeypatch):
    """RELIANCE bought at 100 on the 30th; INFY close to the list of that day."""
    monkeypatch.setitem(L._asked, "at", None)
    monkeypatch.setitem(L._asked, "ids", frozenset())
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE"))
        s.add(BuyDay(session_date=DAY, version=B.VERSION, live=True, decided_at=at(15, 1), companies=2, background={}, near=[{"symbol": "INFY", "price": 104, "low": 98, "high": 100, "away": 4.0}]))
        x = BuyIdea(version=B.VERSION, instrument_id=i, session_date=DAY, live=True, given_at=at(15, 1), price=100, stop=90, target=110, quality=80, valuation=60, base=62, research=0, conviction=62, index_ok=False,
                    reasons={"for": [], "against": []}, facts={})
        s.add(x)
        s.flush()
        o = BuyOrder(idea_id=x.id, instrument_id=i, quantity=100, status="held", approved_at=at(15, 5), bought_at=at(15, 15), entry=100, stop=90, target=110, last_price=101, last_date=DAY, profit=60, result_pct=.6, dividends=0, costs=40)
        s.add(o)
        s.flush()
        return o.id


def test_one_request_a_minute_and_no_history(db, held):
    kite = Kite(RELIANCE=(101, at(9, 20, 0, AFTER), 99, 102), INFY=(103, at(9, 20, 0, AFTER), 101, 104))
    assert L.poll(at(9, 20, 5, AFTER), kite) == 2 and len(kite.asked) == 1 and {"NSE:RELIANCE", "NSE:INFY"} <= set(kite.asked[0]) and "NSE:HDFCBANK" not in kite.asked[0]
    assert L.poll(at(9, 20, 45, AFTER), kite) == 0 and len(kite.asked) == 1
    kite.prices["RELIANCE"] = (102, at(9, 21, 5, AFTER), 99, 102)
    assert L.poll(at(9, 21, 10, AFTER), kite) == 2
    with db() as s:
        assert [float(p) for p in s.scalars(select(LivePrice.price).order_by(LivePrice.price))] == [102, 103]
        bank = s.scalar(select(Instrument.id).where(Instrument.symbol == "HDFCBANK"))
        s.add(BuyIdea(version=B.VERSION, instrument_id=bank, session_date=DAY, live=True, given_at=at(15, 1), price=100, stop=90, target=110, quality=80, valuation=60, base=62, research=0, conviction=62, index_ok=False, reasons={}, facts={}))
    L.poll(at(9, 21, 30, AFTER), kite)
    assert "NSE:HDFCBANK" in kite.asked[-1]  # new on the list, so it does not wait for the minute


@pytest.mark.parametrize("now", [at(9, 14), at(15, 31), datetime(2027, 1, 2, 11, 0, tzinfo=IST)])
def test_nothing_is_asked_while_the_market_is_closed(held, now):
    kite = Kite()
    assert L.poll(now, kite) == 0 and not kite.asked


def test_a_holiday_and_yesterdays_quotes(db, held):
    kite = Kite(RELIANCE=(80, at(15, 29), 80, 101))
    assert L.poll(at(10, 0, 0, AFTER), kite) == 0 and kite.asked  # Kite answers with the day before
    with db() as s:
        s.execute(text("insert into trading_holiday (holiday_date, description) values (:d, 'Test')"), {"d": AFTER})
        assert not s.scalars(select(LivePrice.price)).all()
    before = len(kite.asked)
    L.poll(at(11, 0, 0, AFTER), kite)
    assert len(kite.asked) == before


@pytest.mark.parametrize("day, price, low, high, touched", [
    (AFTER, 95, 89.9, 101, "stop"), (AFTER, 105, 99, 110, "target"), (AFTER, 100, 90.1, 109.9, None), (AFTER, 100, 89, 111, "stop"),
    (DAY, 100, 85, 115, None), (DAY, 90, 85, 115, "stop")])  # on the day of the purchase the range may be from before it
def test_the_first_touch_is_noted(db, held, day, price, low, high, touched):
    L.poll(at(15, 20, 5, day), Kite(RELIANCE=(price, at(15, 20, 0, day), low, high)))
    with db() as s:
        o = s.get(BuyOrder, held)
        assert o.touched == touched and o.status == "held"  # nothing is sold
        assert not touched or (o.touched_on, o.touched_at) == (day, at(15, 20, 0, day))


def test_a_touch_is_shown_on_every_page_and_the_worth_follows_the_price(db, held, monkeypatch):
    L.poll(at(10, 0, 5, AFTER), Kite(RELIANCE=(111, at(10, 0, 0, AFTER), 100, 111.5)))
    monkeypatch.setattr(P, "now_ist", lambda: at(10, 0, 20, AFTER))
    with db() as s:
        p, d = P.pulse(s), P.overview(s)
    [a], [o] = p["alerts"], d["orders"]
    assert (a["symbol"], a["what"], a["price"]) == ("RELIANCE", "target", 111) and p["trades"] and p["list"]["left"] == 0 and p["list"]["until"] == at(9, 15, 0, AFTER)
    assert o["last_price"] == 111 and o["at"] == at(10, 0, 0, AFTER) and 10 < o["result_pct"] < 11 and 1000 < o["profit"] < 1100 and d["mine"]["profit"] == o["profit"]


def test_a_split_overnight_is_no_stop(db, held, monkeypatch):
    with db() as s:
        i = s.get(BuyOrder, held).instrument_id
        s.execute(text("insert into corporate_action (instrument_id, ex_date, subject, action_types, price_factor, source_url) values (:i, :d, 'Split', '[\"split\"]', 0.5, 'x')"), {"i": i, "d": AFTER})
    L.poll(at(10, 0, 5, AFTER), Kite(RELIANCE=(51, at(10, 0, 0, AFTER), 50, 52)))
    monkeypatch.setattr(P, "now_ist", lambda: at(10, 0, 20, AFTER))
    with db() as s:
        [o] = P.overview(s)["orders"]
        assert s.get(BuyOrder, held).touched is None and (o["quantity"], o["entry"], o["stop"], o["target"]) == (200, 50, 45, 55) and 1 < o["result_pct"] < 2


def test_no_login_no_prices(db, held):
    assert L.poll(at(10, 0, 0, AFTER)) == 0
    with db() as s:
        s.add(KiteSession(id=1, token_encrypted="x", expires_at=now_utc() - timedelta(hours=1)))
    assert L.poll(at(10, 5, 0, AFTER)) == 0 and L._asked["at"] is None


# ---------- a login close to 15:00 ----------
@pytest.fixture
def ready(db, stocks):
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "INFY"))
        s.execute(text("insert into trading_session (session_date) values ('2026-12-29')"))
        s.execute(text("insert into wide_score (session_date, instrument_id, version, quality, valuation, parts, computed_at) values ('2026-12-29', :i, '1', 80, 60, '{}', now())"), {"i": i})


@pytest.mark.parametrize("now, asks, waits", [((14, 49), False, False), ((14, 52), False, True), ((15, 0), True, True), ((15, 24), True, True), ((15, 25), False, False)])
def test_todays_list_goes_before_the_price_load(db, ready, now, asks, waits):
    with db() as s:
        later = J.after_login(s, at(*now))
        assert later == (at(15, 26) if waits else None) and (s.scalars(select(Job.name)).all() == ["buys_live"]) == asks


def test_a_login_when_the_list_cannot_or_need_not_be_given(db, ready):
    with db() as s:
        assert J.after_login(s, at(15, 5, 0, AFTER)) is None and not s.scalars(select(Job.name)).all()  # the 30th is not loaded: prices first
        assert J.awaited(s, at(15, 5)) and not J.awaited(s, at(14, 59)) and not J.awaited(s, at(15, 25))
        s.add(BuyDay(session_date=DAY, version=B.VERSION, live=True, decided_at=at(15, 1), companies=2, background={}, near=[]))
        s.flush()
        assert J.after_login(s, at(15, 5)) is None and not J.awaited(s, at(15, 5))


def test_scores_that_come_in_late_ask_for_the_list(db, monkeypatch):
    monkeypatch.setattr(SC, "score", lambda ctx, wide: True)
    for now, jobs in (at(14, 0), {"buys"}), (at(15, 10), {"buys", "buys_live"}):
        monkeypatch.setattr(J, "now_ist", lambda: now)
        SC.run_wide(None)
        with db() as s:
            assert set(s.scalars(select(Job.name))) == jobs


def test_the_worker_asks_for_prices():
    assert worker.poll_prices is L.poll


# ---------- the price of the company you are looking at ----------
class One(Kite):
    def quotes(self, keys, tries=5):
        got, raw = super().quotes(keys)
        return {k: q | {"volume": 1234, "depth": {"buy": [{"price": 100.5, "quantity": 5}], "sell": [{"price": 101.5, "quantity": 7}]}} for k, q in got.items()}, raw


@pytest.fixture
def looking(held, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(L, "time_now", lambda: clock[0])
    monkeypatch.setattr(L, "_seen", {})
    return lambda s: clock.__setitem__(0, clock[0] + s)


def test_the_live_price_of_one_company(db, looking):
    kite = One(HDFCBANK=(101, at(11, 0, 4, AFTER), 99, 102))
    x = L.look("HDFCBANK", kite, at(11, 0, 5, AFTER))
    assert x == {"price": 101, "low": 99, "high": 102, "close": 100, "at": at(11, 0, 4, AFTER), "bid": 100.5, "ask": 101.5, "volume": 1234} and kite.asked == [["NSE:HDFCBANK"]]
    looking(1)
    assert L.look("HDFCBANK", kite, at(11, 0, 6, AFTER)) == x and len(kite.asked) == 1  # a second tab does not ask again
    looking(1.5)
    kite.prices["HDFCBANK"] = (102, at(11, 0, 7, AFTER), 99, 102)
    assert L.look("HDFCBANK", kite, at(11, 0, 8, AFTER))["price"] == 102 and len(kite.asked) == 2
    with db() as s:
        assert [float(p) for p in s.scalars(select(LivePrice.price))] == [102]  # the other pages see it too


def test_looking_also_notes_a_touch(db, looking, held):
    L.look("RELIANCE", One(RELIANCE=(89, at(11, 0, 0, AFTER), 89, 102)), at(11, 0, 5, AFTER))
    with db() as s:
        assert s.get(BuyOrder, held).touched == "stop"


@pytest.mark.parametrize("symbol, now, words", [
    ("RELIANCE", at(9, 14, 0, AFTER), "opens at 09:15"), ("RELIANCE", at(15, 31, 0, AFTER), "closed at 15:30"), ("RELIANCE", datetime(2027, 1, 2, 11, 0, tzinfo=IST), "no trading today"),
    ("RELIANCE", at(9, 15, 2, AFTER), "no price of today"), ("NOPE", at(11, 0, 0, AFTER), "no live price"), ("NIFTY 50", at(11, 0, 0, AFTER), "no live price")])
def test_why_there_is_no_live_price(db, looking, symbol, now, words):
    with pytest.raises(L.Closed, match=words):
        L.look(symbol, One(RELIANCE=(101, at(15, 29), 99, 102)), now)
    with db() as s:
        assert not s.scalars(select(LivePrice.price)).all()


def test_the_page_says_why_there_is_no_live_price(looking, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    ask = lambda: TestClient(app).get("/api/v1/instruments/RELIANCE/live")
    monkeypatch.setattr(L, "now_ist", lambda: at(16, 0, 0, AFTER))
    r = ask()
    assert r.status_code == 409 and "closed at 15:30" in r.json()["detail"]
    monkeypatch.setattr(L, "now_ist", lambda: at(11, 0, 0, AFTER))
    r = ask()
    assert r.status_code == 409 and r.json()["detail"] == "Log in to Kite to get live prices"
    kite = One(RELIANCE=(101, at(11, 0, 0, AFTER), 99, 102))
    monkeypatch.setattr(L, "current_client", lambda: kite)
    r = ask()
    assert r.status_code == 200 and r.json()["price"] == 101 and kite.http.timeout == L.PATIENCE
    monkeypatch.setattr(L, "PATIENCE", .01)
    L._one_at_a_time.acquire()
    try:
        r = ask()
    finally:
        L._one_at_a_time.release()
    assert r.status_code == 502 and "slow" in r.json()["detail"]
