import csv
import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D

import httpx
import pytest
from sqlalchemy import func, select

from app.core.timeutil import IST
from app.derivatives import derivatives
from app.jobs import Context, derivatives as job
from app.models import CorporateAction, FutureBar, Instrument, OptionStrike, OptionSummary
from app.sources import SourceError
from app.sources.kite import KiteClient

DAY = date(2026, 12, 28)
EXPIRIES = [date(2026, 12, 29), date(2027, 1, 25), date(2027, 2, 23)]
VOL = 0.25


class Server:
    """RELIANCE has futures and options, with every option priced at 25% volatility. INFY and HDFCBANK have none."""

    def __init__(self):
        self.day, self.first, self.scale, self.calls, self.broken = DAY, EXPIRIES[0], 1, [], None
        self.contracts = [(f"R{e:%y%b}FUT".upper(), "RELIANCE", e, 0, "FUT") for e in EXPIRIES]
        self.contracts += [(f"R{e:%y%b}{k}{t}".upper(), "RELIANCE", e, k, t) for e in EXPIRIES
                           for k in range(600, 1420, 20) for t in ("CE", "PE")]
        self.contracts += [("NIFTYFUT", "NIFTY", EXPIRIES[1], 0, "FUT")]

    def quote(self, key):
        stamp = {"timestamp": f"{self.day} 17:30:00", "last_trade_time": f"{self.day} 15:29:00"}
        if key == "NSE:RELIANCE":
            return {**stamp, "last_price": 1000}
        if key == "NSE:NIFTY 50":
            return {**stamp, "last_price": 25000}
        _, name, e, k, t = next(c for c in self.contracts if "NFO:" + c[0] == key)
        if t == "FUT":
            return {**stamp, "last_price": 1005, "oi": 1}
        value = job.option_value(t, 1005, k, max(1, (e - self.day).days) / 365, VOL)
        return {**stamp, "last_price": value, "volume": 5, "oi": (3000 if k == 1100 else 100) if t == "CE" else 200 if k == 900 else 50}

    def __call__(self, request):
        path = request.url.path
        self.calls.append(path)
        if path == "/quote":
            return httpx.Response(200, json={"data": {k: self.quote(k) for k in request.url.params.get_list("i")}})
        if path == "/instruments/NFO":
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["instrument_token", "tradingsymbol", "name", "expiry", "strike", "instrument_type", "segment"])
            w.writerows([s, s, n, e, k, t, "NFO-FUT" if t == "FUT" else "NFO-OPT"] for s, n, e, k, t in self.contracts)
            return httpx.Response(200, text=out.getvalue())
        if self.broken and self.broken in path:
            return httpx.Response(400, json={"message": "no"})
        assert request.url.params["continuous"] == request.url.params["oi"] == "1"
        a, z = (date.fromisoformat(request.url.params[k][:10]) for k in ("from", "to"))
        a = max(a, date(2026, 6, 1))
        days = [a + timedelta(days=n) for n in range((z - a).days + 1)]
        return httpx.Response(200, json={"data": {"candles": [
            [f"{d}T00:00:00+0530", 1, 1, 1, 1000 * self.scale, 7, 100] for d in days if d.weekday() < 5]}})


@pytest.fixture
def server():
    return Server()


def load(server, monkeypatch, moment):
    from app.core import timeutil
    for module in (timeutil, job):
        monkeypatch.setattr(module, "now_ist", lambda: moment)
    ctx = Context()
    job.run(ctx, KiteClient("token", httpx.MockTransport(server), sleep=lambda _: None))
    return ctx


def evening(day=DAY):
    return datetime.combine(day, time(16, 20), IST)


def test_options_are_summed_over_all_strikes_but_stored_near_the_price(db, stocks, server, monkeypatch):
    ctx = load(server, monkeypatch, evening())
    assert ctx.details["no_futures"] == ["HDFCBANK", "INFY", "NIFTY BANK"]
    with db() as s:
        near, following = s.scalars(select(OptionSummary).order_by(OptionSummary.expiry)).all()
        assert (near.expiry, following.expiry) == (EXPIRIES[0], EXPIRIES[1])  # the third month is left out
        assert following.call_oi == 3000 + 40 * 100 and following.put_oi == 200 + 40 * 50
        assert (following.top_call_strike, following.top_put_strike) == (1100, 900)
        assert float(following.implied_volatility) == pytest.approx(VOL, abs=0.001)
        assert near.implied_volatility is None  # one day to expiry
        low, high = s.execute(select(func.min(OptionStrike.strike), func.max(OptionStrike.strike))).one()
        assert (low, high) == (860, 1140)
        out = derivatives(s, s.scalar(select(Instrument).where(Instrument.symbol == "RELIANCE")))
    month = out["options"]["expiries"][1]
    assert month["put_call_ratio"] == pytest.approx(2200 / 7000)
    assert month["expected_move"] == pytest.approx(VOL * (28 / 365) ** 0.5, abs=0.001) and len(month["strikes"]) == 15


def test_options_wait_for_the_close_and_keep_the_evening_copy(db, stocks, server, monkeypatch):
    def count():
        with db() as s:
            return s.scalar(select(func.count()).select_from(OptionSummary))
    load(server, monkeypatch, datetime.combine(DAY, time(11), IST))
    assert count() == 0  # market open
    server.day = date(2026, 12, 27)
    load(server, monkeypatch, evening(date(2026, 12, 27)))
    assert count() == 0  # a Sunday without trading
    server.day = DAY
    load(server, monkeypatch, evening())
    load(server, monkeypatch, evening())
    assert count() == 2
    server.quote = lambda key: {"timestamp": f"{DAY} 17:30:00", "last_price": 1, "oi": 0, "volume": 0}
    load(server, monkeypatch, datetime.combine(DAY + timedelta(days=1), time(8), IST))
    assert count() == 2


def test_futures_history_and_restatement(db, stocks, server, monkeypatch):
    load(server, monkeypatch, evening(date(2026, 12, 24)))
    calls = len(server.calls)
    load(server, monkeypatch, evening(date(2026, 12, 24)))
    assert not [c for c in server.calls[calls:] if "historical" in c]  # already loaded
    server.scale = 0.5
    load(server, monkeypatch, evening())
    with db() as s:
        i = s.scalar(select(Instrument).where(Instrument.symbol == "RELIANCE"))
        closes = s.execute(select(FutureBar.close, func.count()).where(FutureBar.instrument_id == i.id).group_by(FutureBar.close)).all()
        assert closes == [(500, 3 * 150)]  # three months, from June to Friday; today is not settled yet
        s.add_all(CorporateAction(instrument_id=i.id, ex_date=d, subject="Bonus", action_types=["bonus"],
                                  price_factor=D("0.5"), source_url="x") for d in (date(2026, 12, 25), date(2027, 1, 20)))
        s.flush()
        rows = derivatives(s, i)["open_interest"]
        assert not derivatives(s, i)["just_expired"]
        s.get(FutureBar, (i.id, 1, date(2026, 12, 25))).oi = 900
        s.flush()
        assert derivatives(s, i)["just_expired"]
    # Old open interest is doubled for the bonus that has happened, not for the one still to come.
    assert [r["oi"] for r in rows[-2:]] == [600, 300]


def test_expired_contracts_and_failures(db, stocks, server, monkeypatch):
    server.day = date(2026, 12, 30)
    ctx = load(server, monkeypatch, evening(date(2026, 12, 30)))
    assert not [c for c in server.calls if "historical" in c] and ctx.details["options"]["expiries"] == 2
    server.contracts = [c for c in server.contracts if c[2] > date(2026, 12, 30)]
    server.broken = "27FEBFUT"
    with pytest.raises(SourceError):
        load(server, monkeypatch, evening(date(2026, 12, 30)))
    with db() as s:
        assert set(s.scalars(select(FutureBar.position))) == {1}  # the rest is kept


def test_volatility_needs_a_possible_price():
    assert job.implied_volatility("CE", 1, 1000, 900, 0.1) is None  # below what it is worth if used now
    assert job.implied_volatility("PE", job.option_value("PE", 1000, 950, 0.1, 0.4), 1000, 950, 0.1) == pytest.approx(0.4)
    assert job.at_the_money([{"strike": 900, "call_iv": 0.2, "put_iv": None}], 1000) is None
    wide = {"last_trade_time": "2026-12-24 11:00:00", "last_price": 9, "depth": {"buy": [{"price": 10}], "sell": [{"price": 20}]}}
    assert job.fair_price(wide, DAY) is None
