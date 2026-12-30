import csv
import io
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D

import httpx
import pytest
from sqlalchemy import func, select

from app.core.timeutil import IST
from app.jobs import Context, Stopped
from app.jobs import prices
from app.models import (CorporateAction, Instrument, MarketBar, PriceFlag, PriceRevision, PriceSeries,
                        QuoteSnapshot)
from app.quality import run_checks
from app.sources import LoginRequired
from app.sources.kite import KiteClient

NAMES = {"101": ("NIFTY 50", "INDICES"), "1": ("RELIANCE", "NSE"), "2": ("INFY", "NSE")}
OVERSEAS = {"900": ("US500", "INDICES")}


class FakeKite:
    """A small Kite server. RELIANCE has a 1:1 bonus on 28 Oct 2024: earlier prices trade at double,
    and are restated to half once Kite applies it (`split` set)."""

    def __init__(self):
        self.split = self.skip = None
        self.listed = {"2": date(2024, 6, 3)}
        self.calls, self.fail_after = 0, None
        self.quotes, self.short, self.globals = {}, lambda token, day: False, len(OVERSEAS)

    def price(self, token, day):
        p = 100 + (day.toordinal() % 7)
        return p * 2 if token == "1" and not self.split and day < date(2024, 10, 28) else p

    def __call__(self, request):
        if request.url.path == "/quote":
            asked = request.url.params.get_list("i")
            return httpx.Response(200, json={"data": {k: v for k, v in self.quotes.items() if k in asked}})
        if request.url.path.count("/") == 2:
            exchange = request.url.path.split("/")[2]
            names = {"NSE": NAMES, "GLOBAL": OVERSEAS}.get(exchange, {})
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["instrument_token", "tradingsymbol", "segment", "instrument_type", "exchange"])
            w.writerows([t, n, seg, "EQ", exchange] for t, (n, seg) in names.items())
            return httpx.Response(200, text=out.getvalue())
        self.calls += 1
        if self.fail_after and self.calls > self.fail_after:
            return httpx.Response(403, json={"error_type": "TokenException", "message": "expired"})
        _, _, _, token, interval = request.url.path.split("/")
        a, z = (date.fromisoformat(request.url.params[k][:10]) for k in ("from", "to"))
        assert (z - a).days < {"day": 2000, "15minute": 200}[interval]
        candles, day = [], max(a, self.listed.get(token, a))
        while day <= z:
            if day.weekday() < 5 and (token, day) != self.skip:
                p = self.price(token, day)
                n = 1 if interval == "day" else 24 if self.short(token, day) else 25
                t0 = datetime.combine(day, time(0) if n == 1 else time(9, 15), IST)
                candles += [[(t0 + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%S%z"), p, p + 1, p - 1, p, 10]
                            for i in range(n)]
            day += timedelta(days=1)
        return httpx.Response(200, content=json.dumps({"data": {"candles": candles}}))


@pytest.fixture
def server():
    return FakeKite()


def load(server, end, ctx=None):
    kite = KiteClient("token", httpx.MockTransport(server), sleep=lambda _: None)
    ctx = ctx or Context()
    prices.run(ctx, kite, end)
    return ctx


def series(db, symbol, interval="day"):
    with db() as s:
        return s.execute(select(MarketBar.session_date, MarketBar.close).join(Instrument).where(
            Instrument.symbol == symbol, MarketBar.interval == interval).order_by(MarketBar.ts)).all()


def weekdays(a, z):
    return sum((a + timedelta(days=i)).weekday() < 5 for i in range((z - a).days + 1))


START, END = date(2023, 1, 1), date(2024, 10, 25)


def test_backfill_rerun_and_catch_up(db, stocks, server):
    ctx = load(server, END)
    assert "HDFCBANK" in ctx.details["unmapped"] and ctx.details["failed"] == {}
    n = weekdays(START, END)
    assert len(series(db, "RELIANCE")) == n
    assert len(series(db, "RELIANCE", "15minute")) == n * 25
    assert series(db, "INFY")[0][0] == date(2024, 6, 3)  # listed later; not a gap
    calls = server.calls
    load(server, END)
    assert server.calls == calls + server.globals  # only overseas indices are read again
    later = END + timedelta(days=30)  # the PC was off for a month
    load(server, later)
    assert len(series(db, "RELIANCE")) == weekdays(START, later)
    with db() as s:
        assert s.scalar(select(func.count()).select_from(PriceRevision)) == 0
        issues = run_checks(s)
    assert issues["bar_shape"] == issues["missing_sessions"] == issues["short_intraday"] == 0


def test_followed_company_keeps_prices_after_it_leaves(db, stocks, server):
    from app.jobs.universe import apply_constituents
    from app.models import BuyIdea
    load(server, date(2024, 1, 5))
    with db() as s:
        apply_constituents(s, stocks[1:], "test", b"v2")  # RELIANCE leaves
    load(server, date(2024, 1, 8))
    assert series(db, "RELIANCE")[-1][0] == date(2024, 1, 5)
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE"))
        s.add(BuyIdea(version="1", instrument_id=i, session_date=date(2024, 1, 5), live=True, given_at=datetime.now(IST), price=100, stop=90, target=110, quality=80, valuation=60, base=60, research=0, conviction=60, index_ok=False,
                      reasons={}, facts={}, exit_kind="open"))
    load(server, date(2024, 1, 9))
    assert series(db, "RELIANCE")[-1][0] == date(2024, 1, 9)


def test_bonus_restates_the_whole_history(db, stocks, server):
    load(server, END)
    before = dict(series(db, "RELIANCE"))
    server.split = date(2024, 10, 28)
    load(server, date(2024, 10, 29))
    after = dict(series(db, "RELIANCE"))
    assert after[date(2023, 1, 2)] == before[date(2023, 1, 2)] / 2
    assert after[date(2024, 10, 28)] > 90
    assert dict(series(db, "RELIANCE", "15minute"))[date(2023, 1, 2)] == before[date(2023, 1, 2)] / 2
    with db() as s:
        rev = s.scalars(select(PriceRevision)).one()
        assert rev.kind == "rebased" and rev.ratio == D("0.5")


def test_expired_login_keeps_progress_and_resumes(db, stocks, server):
    server.fail_after = 4
    with pytest.raises(LoginRequired):
        load(server, END)
    with db() as s:
        assert s.scalar(select(func.count()).select_from(PriceSeries)) == 4
    server.fail_after = None
    load(server, END)
    assert len(series(db, "RELIANCE", "15minute")) == weekdays(START, END) * 25


def test_shutdown_mid_backfill_resumes(db, stocks, server):
    ctx = Context()
    ctx.stop.set()
    with pytest.raises(Stopped):
        load(server, END, ctx)
    load(server, END)
    assert len(series(db, "RELIANCE")) == weekdays(START, END)


def test_missing_day_is_reported(db, stocks, server):
    server.skip = ("1", date(2024, 3, 13))
    load(server, END)
    with db() as s:
        assert run_checks(s)["missing_sessions"] == 1


def quote(day, price, **more):
    return {"timestamp": f"{day} 16:00:00", "last_price": price, "ohlc": {}, **more}


def at(monkeypatch, moment):
    """Move the clock everywhere these jobs read it."""
    from app.core import timeutil
    from app.jobs import quotes
    for module in (timeutil, prices, quotes):
        monkeypatch.setattr(module, "now_ist", lambda: moment)


def test_close_comes_from_quotes_then_from_the_official_bar(db, stocks, server, monkeypatch):
    monday = date(2024, 10, 21)
    server.quotes = {"NSE:RELIANCE": quote(monday, 500), "NSE:INFY": quote(date(2024, 10, 18), 999)}
    at(monkeypatch, datetime.combine(monday, time(16, 15), IST))
    load(server, None)

    def bar(symbol):
        with db() as s:
            return s.execute(select(MarketBar.close, MarketBar.high, MarketBar.source).join(Instrument).where(
                Instrument.symbol == symbol, MarketBar.interval == "day", MarketBar.session_date == monday)).one()
    assert bar("RELIANCE") == (500, 500, "kite_provisional")
    assert bar("INFY").close != 999 and bar("INFY").source == "kite_provisional"  # an old quote is ignored
    calls = server.calls
    load(server, None)  # same evening: no candles to read again
    assert server.calls == calls + server.globals
    at(monkeypatch, datetime.combine(monday + timedelta(days=1), time(9, 0), IST))
    load(server, None)
    assert bar("RELIANCE") == (server.price("1", monday), server.price("1", monday) + 1, "kite")
    with db() as s:
        assert s.scalar(select(func.count()).select_from(PriceRevision)) == 0


def test_auction_sessions_may_have_one_bar_fewer(db, stocks, server):
    end = date(2026, 12, 11)
    server.short = lambda token, d: token == "1" and date(2026, 8, 3) <= d <= date(2026, 12, 4)
    load(server, end)
    with db() as s:
        assert run_checks(s)["short_intraday"] == 0
    server.short = lambda token, d: False


def test_demergers_and_bad_bars_are_marked(db, stocks, server):
    load(server, END)
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE"))
        s.add(CorporateAction(instrument_id=i, ex_date=date(2024, 3, 2), subject="Demerger", action_types=["demerger"],
                              source_url="x"))  # a Saturday, so the next session is marked
        b = s.scalar(select(MarketBar).where(MarketBar.instrument_id == i, MarketBar.interval == "15minute",
                                             MarketBar.session_date == date(2024, 5, 7)).limit(1))
        b.high = b.high * 2
    for _ in range(2):  # rebuilding gives the same marks
        with db() as s:
            issues = run_checks(s)
    assert issues["bad_bars"] == 1 and issues["bar_shape"] == issues["intraday_vs_daily"] == 0
    with db() as s:
        assert s.execute(select(PriceFlag.kind, PriceFlag.session_date).order_by(PriceFlag.kind)).all() == [
            ("bad_bar", date(2024, 5, 7)), ("demerger", date(2024, 3, 4))]


def test_quote_snapshots_only_while_trading(db, stocks, server, monkeypatch):
    from app.jobs import quotes
    day = date(2024, 10, 21)
    depth = {"buy": [{"price": 99.9, "quantity": 5, "orders": 1}], "sell": [{"price": 100.1, "quantity": 5, "orders": 1}]}
    none = {"buy": [{"price": 0, "quantity": 0, "orders": 0}], "sell": [{"price": 101, "quantity": 1, "orders": 1}]}
    kite = KiteClient("token", httpx.MockTransport(server), sleep=lambda _: None)

    def take(moment, nifty_day):
        at(monkeypatch, moment)
        server.quotes = {"NSE:NIFTY 50": quote(nifty_day, 25000), "NSE:RELIANCE": quote(nifty_day, 100, depth=depth),
                         "NSE:INFY": quote(nifty_day, 101, depth=none)}
        ctx = Context()
        quotes.run(ctx, kite)
        return ctx.rows
    assert take(datetime.combine(day, time(18), IST), day) == 0  # after hours
    assert take(datetime.combine(day, time(11), IST), day - timedelta(days=3)) == 0  # holiday
    assert take(datetime.combine(day, time(11), IST), day) == 3
    with db() as s:
        spread = dict(s.execute(select(Instrument.symbol, QuoteSnapshot.spread_bps).join(
            Instrument, Instrument.id == QuoteSnapshot.instrument_id)).all())
    assert spread == {"NIFTY 50": None, "RELIANCE": 20, "INFY": None}


def test_global_indices_load_daily_only(db, stocks, server):
    load(server, END)
    assert len(series(db, "US500")) == weekdays(START, END) and not series(db, "US500", "15minute")
