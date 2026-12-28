from datetime import date, timedelta

import pytest

from app import strategy as S


def make(closes, spread=1.0, volume=3_000_000, **changes):
    """A stock and a flat market. `changes` maps a session to (open, high, low, close)."""
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(len(closes))]
    s = S.Stock(1, "ABC", "Abc", "Metals", days)
    for i, c in enumerate(closes):
        o, h, l, c = changes.get(f"d{i}", (c, c + spread, c - spread, c))
        s.o.append(o), s.h.append(h), s.l.append(l), s.c.append(c), s.v.append(volume)
    return s.prepare(), S.Market(days, [s], {d: (100.0, 100.0) for d in days}, {}, {})


def corrected(after=()):
    """A slow rise, a fall of 3 rupees over 5 sessions, then a busy recovery on session 236."""
    rise = [100 + i * 0.1 for i in range(230)]
    top = rise[-1]
    closes = rise + [top - 1, top - 1.5, top - 2, top - 2.5, top - 3] + [top - 2.9, top - 1.5] + list(after)
    s, m = make(closes)
    s.v[236] *= 2
    s.prepare()
    return s, m, 236, top


def test_signal_needs_every_rule():
    s, m, i, top = corrected()
    x = S.qcr(m, s, i)
    assert x and x.high == pytest.approx(top + 1) and x.low == pytest.approx(top - 4)
    assert x.trigger == s.h[i - 1] and x.stop == pytest.approx(x.low - 0.2 * x.atr) and x.limit == pytest.approx(x.trigger + 0.5 * x.atr)
    assert S.qcr(m, s, i - 1) is None  # not yet above the high of the day before
    assert not S.setup(m, s, i, due=3).ok("results") and S.setup(m, s, i, due=4).ok("results")
    s.v[i] = s.v[i - 1] // 2
    assert S.qcr(m, s.prepare(), i) is None


def test_signal_ignores_later_days():
    s, m, i, _ = corrected(after=[150, 20, 90])
    cut, _, _, _ = corrected()
    assert S.setup(m, s, i) == S.setup(m, cut, i)


def test_demerger_blocks():
    s, m, i, _ = corrected(after=[120] * 5)
    for k, large, clean in ((i - 5, False, False), (i - 30, False, True), (i - 30, True, False), (i + 4, True, False)):
        s.demergers = [(s.dates[k], large)]
        assert S.setup(m, s, i).ok("clean") is clean


def play(*bars, minutes=None, limit=101.0, stop=98.0, atr=2.0, **rules):
    """Signal on session 0 at 100, then the given (open, high, low, close) bars."""
    s, m = make([100] * (len(bars) + 1), **{f"d{i + 1}": b for i, b in enumerate(bars)})
    m.minutes = minutes
    return S.trade(m, s, 0, S.Setup({}, atr=atr, limit=limit, stop=stop), S.replace(S.RULES, **rules))


def test_no_trade_before_next_session():
    assert play() is None


@pytest.mark.parametrize("bar, why", [((101.5, 102, 100, 101), "Opened above the most we would pay"), ((97.9, 99, 97, 98), "Opened below the stop")])
def test_order_dropped(bar, why):
    t = play(bar)
    assert t.why_not == why and not S.filled([t])


def test_stop_target_gap_and_time():
    quiet = (100, 100.5, 99.5, 100)
    entry = 100 * 1.0005
    t = play(quiet, (100, 100.5, 97.5, 98))
    assert (t.how, t.exit) == ("stop", pytest.approx(98 * 0.999)) and t.r < -1
    t = play(quiet, (100, 110, 99.5, 105))
    assert (t.how, t.exit) == ("target", pytest.approx(entry + 2 * (entry - 98)))
    t = play(quiet, (90, 95, 89, 94))
    assert (t.how, t.exit) == ("gap", pytest.approx(90 * 0.999)) and t.r < -4 and t.worst == pytest.approx((t.exit - entry) / (entry - 98))
    t = play(*[quiet] * 12)
    assert (t.how, t.sessions) == ("time", 10)
    assert play(*[quiet] * 5).how == "open"
    target = entry + 2 * (entry - 98)
    assert play(quiet, (100, target, 99.5, 100)).how == "open"  # touching the target is not enough to be filled


def test_same_day_order_comes_from_minutes():
    both = (100, 110, 97, 105)
    assert play(both).how == "stop"
    assert play(both, minutes=lambda i, d: [(100, 99), (110, 99), (100, 97)]).how == "target"
    assert play(both, minutes=lambda i, d: [(110, 97)]).how == "stop"


def test_charges_and_size():
    # 1 lakh bought and sold: 200 STT, 15 stamp, 6.14 exchange, 0.20 SEBI, 1.14 GST, 15.34 for the sale
    assert S.charges(100_000, 100_000) == pytest.approx(237.82, abs=0.01)
    qty = S.size(1000, 980)
    assert 0 < qty < 50 and qty * (20 + 0.5 + 0.98) + S.charges(qty * 1000, qty * 980) <= 1000
    assert S.size(1000, 999) <= 100 and S.size(980, 980) == 0 and S.size(150_000, 140_000) == 0


def test_dividend_counts_only_while_held():
    s, m = make([100] * 14)
    s.dividends = [(s.dates[1], 5.0), (s.dates[3], 2.0)]
    t = S.trade(m, s, 0, S.Setup({}, atr=2.0, limit=101.0, stop=98.0))
    assert t.how == "time" and t.dividends == 2.0


def test_account_limits():
    trades = []
    for k in range(8):
        s, m = make([100] * 14)
        s.id, s.symbol, s.industry = k, f"S{k}", f"I{k // 3}"
        t = S.trade(m, s, 0, S.Setup({"volume": (1, True)}, atr=2.0, limit=101.0, stop=98.0))
        trades.append(t)
    a = S.account(m, trades, m.sessions[0], m.sessions[-1])
    assert a["trades"] == 5 and sum(a["skipped"].values()) == 3 and a["profit"] == pytest.approx(sum(t.net for t in trades[:5]))


def test_quick_trades_summary():
    d = S.quick_trades()
    assert len(d["patterns"]) == 14 and not any(p["passes"] for p in d["patterns"])
    for p in d["patterns"]:  # costs are the only difference between the two averages
        assert 0.15 < p["day"]["before"] - p["day"]["after"] < 0.19 and 0.29 < p["days"]["before"] - p["days"]["after"] < 0.33


def test_named_strategies_summary():
    d = S.named_strategies()
    assert len(d["rows"]) == 16 and not any(x["passes"] for x in d["rows"])
    for x in d["rows"]:
        assert sum(y["trades"] for y in x["years"]) == x["all"]["trades"]
        low, high = (0.17, 0.20) if x["same_day"] else (0.32, 0.36)  # charges and slippage are the only difference
        assert low < x["all"]["before"] - x["all"]["after"] < high
        assert any(y["after"] < 0 or (not x["same_day"] and y["excess"] < 0) for y in x["years"])  # why it does not pass


def test_six_strategies_summary():
    d = S.six_strategies()
    assert len(d["rows"]) == 6 and not any(x["passes"] for x in d["rows"])
    for x in d["rows"]:
        assert sum(y["trades"] for y in x["years"]) == x["all"]["trades"] == x["early"]["trades"] + x["since"]["trades"] == sum(y["trades"] for y in x["states"].values())
        assert 0.32 < x["all"]["before"] - x["all"]["after"] < 0.36  # charges and slippage are the only difference
        assert any(y["after"] < 0 or y["excess"] < 0 for y in x["years"])  # why it does not pass


def test_candlesticks_summary():
    d = S.candlesticks()
    assert len(d["rows"]) == 33 and not any(x["passes"] for x in d["rows"]) and len(d["groups"]) == 3
    for x in d["rows"]:
        assert sum(y["trades"] for y in x["years"]) == x["all"]["trades"]
        low, high = (0.32, 0.36) if x["daily"] else (0.17, 0.20)  # charges and slippage are the only difference
        assert low < x["all"]["before"] - x["all"]["after"] < high
        assert any(y["after"] < 0 or (x["daily"] and y["excess"] < 0) for y in x["years"])  # why it does not pass
    for g in d["groups"]:
        assert g["all"]["trades"] == sum(x["all"]["trades"] for x in d["rows"] if (x["daily"], x["short"]) == (g["daily"], g["short"]))


def test_longer_trades_summary():
    d = S.longer_trades()
    assert not d["idea"]["passes"] and len(d["grid"]) == 36 and [x["sessions"] for x in d["holds"]] == [1, 3, 5, 10, 20, 60, 120]
    assert len({x["trades"] for x in d["holds"]}) == 1  # the same signals each time
    for x in (*d["holds"], *d["stops"], *d["quality"], d["idea"], *d["grid"]):
        assert 0.3 < x["before"] - x["after"] < 0.4  # charges and slippage are the only difference
    for x in d["holds"]:
        assert x["cost_a_year"] == pytest.approx(d["cost"] * 252 / x["sessions"], rel=0.02)


def test_verdict_and_interval():
    s, m = make([100] * 14)
    t = S.trade(m, s, 0, S.Setup({}, atr=2.0, limit=101.0, stop=98.0))
    assert S.verdict([t] * 99) == "few" and S.verdict([t] * 100) == "unclear"  # one month cannot give a range


def test_job_stores_evening_and_report(stocks):
    from sqlalchemy import text
    from app.jobs import Context, strategy
    from app.models import Instrument, MarketBar
    from app.core.timeutil import IST
    from datetime import datetime, time
    days, d = [], date(2025, 1, 1)
    while len(days) < 240:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    with stocks_session() as s:
        ids = [i for i, in s.execute(text("select id from instrument where kind = 'stock' or symbol = 'NIFTY 100'"))]
        for i in ids:
            s.add_all(MarketBar(instrument_id=i, interval="day", ts=datetime.combine(x, time(9, 15), IST), session_date=x, open=100, high=101, low=99, close=100 + n * .01,
                                volume=5_000_000, source="kite") for n, x in enumerate(days))
    strategy.run(Context())
    with stocks_session() as s:
        now, test = S.evening(s), S.backtest(s)
    assert now["date"] == days[-1] and len(now["candidates"]) == 3 and all(c["state"] == "none" and len(c["gates"]) == 11 for c in now["candidates"])
    assert set(test["report"]["periods"]) == {"full"} and test["report"]["periods"]["full"]["strategy"] == {"signals": 0, "trades": 0}


def stocks_session():
    from app.core.db import session_scope
    return session_scope()
