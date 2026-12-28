from datetime import date, datetime, time, timedelta

import pytest

from app import paper as P
from app import strategy as S
from app.study import BUY, SELL

FIRST = date(2026, 1, 1)


def market(scores=None, **stocks):
    """`stocks` maps a symbol to closes, or to (open, high, low, close) bars. Ids count from 1."""
    n = max(len(x) for x in stocks.values())
    days, made = [FIRST + timedelta(days=i) for i in range(n)], []
    for i, (symbol, bars) in enumerate(stocks.items(), 1):
        s = S.Stock(i, symbol, symbol.title(), "Metals")
        for d, b in zip(days, bars):
            if b is None:
                continue
            o, h, l, c = b if isinstance(b, tuple) else (b, b + 1, b - 1, b)
            for column, v in zip((s.dates, s.o, s.h, s.l, s.c, s.v), (d, o, h, l, c, 1000)):
                column.append(v)
        made.append(s.prepare())
    return P.Prices(S.Market(days, made, {d: (100.0, 100.0) for d in days}, scores or {}, {}))


def test_review_buys_equal_amounts_and_pays_costs():
    p, b = market(abc=[100, 100], xyz=[50, 50]), P.Book()
    P.review(b, p, 1, [1, 2])
    each = P.CAPITAL / 2 / (1 + BUY)
    assert b.cash == pytest.approx(0) and b.held[1].units * 100 == pytest.approx(each) and b.held[2].units * 50 == pytest.approx(each)
    assert b.costs == pytest.approx(P.CAPITAL - 2 * each) and b.value(p, 1) == pytest.approx(P.CAPITAL - b.costs)


def test_review_sells_leavers_and_trims_only_large_holdings():
    p, b = market(a=[100, 100, 100, 100], b=[100, 100, 110, 200], c=[100, 100, 100, 100], d=[100, 100, 100, 100]), P.Book()
    P.review(b, p, 1, [1, 2, 3])
    before = {i: x.units for i, x in b.held.items()}
    P.review(b, p, 2, [1, 2, 4])  # a tenth above its share is left alone
    assert set(b.held) == {1, 2, 4} and b.held[2].units == before[2] and b.held[1].units >= before[1]
    assert [x["id"] for x in b.closed] == [3] and b.closed[0]["result"] == pytest.approx(((before[3] * 100 * (1 - SELL) - S.DP) / b.closed[0]["paid"] - 1) * 100)
    P.review(b, p, 3, [1, 2, 4])  # doubled: cut back, and the money goes to the others
    assert b.held[2].units < before[2] and b.held[2].got > 0 and b.held[4].units * 100 > b.closed[0]["got"] * .99
    assert b.cash == pytest.approx(0, abs=1)


ORDER = [{"id": 1, "quality": 80, "atr": .02}]


def follow(*bars, orders=None):
    """Bought at the open of the first bar after a close of 100: the stop is 8 below."""
    p, b = market(abc=[100, *bars]), P.Book()
    for t in range(1, len(bars) + 1):
        P.trade(b, p, t, (orders or {1: ORDER}).get(t, []), [1])
    return p, b


def test_breakout_stop_gap_and_time():
    quiet = (100, 101, 99, 100)
    _, b = follow(quiet, (100, 101, 91, 95))
    assert (b.closed[0]["how"], b.closed[0]["sessions"]) == ("stop", 1)
    assert b.closed[0]["got"] == pytest.approx(P.CAPITAL / 10 / (1 + BUY) * .92 * (1 - SELL) - S.DP)
    _, b = follow(quiet, (90, 91, 89, 90))  # opened below the stop
    assert b.closed[0]["got"] == pytest.approx(P.CAPITAL / 10 / (1 + BUY) * .90 * (1 - SELL) - S.DP)
    _, b = follow((100, 101, 91, 95))  # on the first day, after the open
    assert b.closed[0]["how"] == "stop" and b.closed[0]["sessions"] == 0
    _, b = follow(*[quiet] * 20)
    assert not b.closed and len(b.held) == 1
    p, b = follow(*[quiet] * 20, (105, 106, 104, 105))
    x = b.closed[0]
    assert (x["how"], x["sessions"], x["until"]) == ("time", 20, p.days[21]) and x["lead"] == pytest.approx(x["result"] - 5)


def test_breakout_places_and_missed():
    p, b = market(**{f"s{i}": [100, 100, 100] for i in range(12)}, gone=[100, None, None]), P.Book()
    P.trade(b, p, 1, [{"id": i, "quality": 80, "atr": .02} for i in range(1, 12)] + [{"id": 13, "quality": 80, "atr": .02}], [1])
    assert len(b.held) == 10 and [(x["id"], x["why"]) for x in b.missed] == [(11, "No free place"), (13, "No trading")]
    assert b.held[1].paid == P.CAPITAL / 10 and b.cash == pytest.approx(0)


def test_demerger_is_no_loss():
    p, b = follow((100, 101, 99, 100), (70, 71, 69, 70))
    assert b.closed[0]["how"] == "stop"
    p = market(abc=[100, 100, 70, 70])
    p.m.stocks[0].demergers = [(p.days[2], True)]
    p, b = P.Prices(p.m), P.Book()
    P.trade(b, p, 1, ORDER, [1]), P.trade(b, p, 2, [], [1])
    assert not b.closed and b.value(p, 2) == pytest.approx(P.CAPITAL - b.costs) and p.smooth[1].c == [70] * 4


def test_two_dividends_on_one_day_both_count():
    p = market(abc=[100, 100, 100])
    p.m.stocks[0].dividends = [(p.days[2], 5.0), (p.days[2], 2.0)]
    assert P.Prices(p.m).close[1] == [100, 100, pytest.approx(107)]


def rising(after=()):
    """A slow rise for 230 sessions, then a busy close above the last 20 highs."""
    return [100 + i * .1 for i in range(230)] + [126, *after]


def scored(p, rows):
    p.m.scores.update({(d, i): x for d in p.days for i, x in rows.items()})
    return p


def test_decision_uses_only_that_evening(monkeypatch):
    monkeypatch.setattr(S, "ENOUGH_SCORED", 2)
    rows, lists = {1: (75, 40), 2: (90, 60), 3: (69, 90)}, [(FIRST, {1, 2, 3})]
    found = []
    for after in ((), (50, 300, 10)):
        p = market(one=rising(after), two=rising(after), three=rising(after))
        for s in p.smooth.values():
            s.v[230] = 5000
            s.prepare()
        found.append(P.decide(scored(p, rows), 230, P.Book(), lists))
    assert found[0] == found[1]
    d = found[0]
    assert d["all"] == [1, 2, 3] and d["fair"] == [2] and [x["id"] for x in d["buy"]] == [2, 1]  # best quality first; 69 is not enough
    b = P.Book(held={2: P.Lot(1, 1, FIRST, 229)})
    assert [x["id"] for x in P.decide(p, 230, b, lists)["buy"]] == [1]  # held already
    b = P.Book(held={2: P.Lot(1, 1, FIRST, 211)})
    assert len(P.decide(p, 230, b, lists)["buy"]) == 2  # leaves at the next open, so it may be bought again
    b = P.Book(held={i: P.Lot(1, 1, FIRST, 229) for i in range(10, 19)})
    d = P.decide(p, 230, b, lists)
    assert [x["id"] for x in d["buy"]] == [2] and d["passed"] == [1]
    assert P.decide(p, 230, P.Book(), lists + [(p.days[100], {1}), (p.days[232], {2, 3})]) is None  # only one company in that evening's list
    p.m.scores.clear()
    assert P.decide(p, 230, P.Book(), lists) is None


def test_reviews_start_at_once_then_monthly_and_wait_for_scores():
    p = market(abc=[100] * 70, xyz=[100] * 70)
    d = {"all": [1, 2], "fair": [1], "buy": [], "passed": []}
    decisions = {x: d for x in p.days if x != date(2026, 1, 31)}
    r = P.play(p, 5, decisions)
    assert r.reviews == [p.days[6], date(2026, 2, 2), date(2026, 3, 1)] and not r.due
    assert set(r.books["quality"].held) == {1} and set(r.books["all"].held) == {1, 2} and r.books["quality"].costs == pytest.approx(P.CAPITAL * (1 - 1 / (1 + BUY)))
    assert len(r.line) == 64 and r.line[0]["index"] == P.CAPITAL


def test_verdict_and_months():
    line = [{"date": date(2026, 1, 1) + timedelta(days=i), "quality": 100 * 1.001 ** i, "all": 100} for i in range(100)]
    gaps = P.monthly(line, "quality")
    assert len(gaps) == 2 and gaps[0] == pytest.approx((1.001 ** 28 - 1) * 100)  # February and March; January only sets the start, April is not over
    good = [1, 1.2, .8, 1.1]
    assert P.verdict(good, False)["verdict"] == "early" and P.verdict(good, True)["verdict"] == "ahead"
    assert P.verdict([-x for x in good], True)["verdict"] == "behind" and P.verdict([1, -1, .5, -.4], True)["verdict"] == "unclear" and P.verdict([], True)["verdict"] == "early"


def test_job_keeps_decisions_once_the_market_opens(stocks, monkeypatch):
    from sqlalchemy import text
    from app.core.db import session_scope
    from app.core.timeutil import IST
    from app.jobs import Context, paper
    from app.jobs.universe import members
    from app.models import MarketBar, StockScore
    from app.sources.nse import Constituent
    from app.jobs.universe import apply_constituents
    monkeypatch.setattr(S, "ENOUGH_SCORED", 2)
    days, d = [], date(2026, 6, 1)
    while d <= date(2026, 12, 31):
        if d.weekday() < 5 and d != date(2026, 12, 25):
            days.append(d)
        d += timedelta(days=1)
    clock = lambda d, h: monkeypatch.setattr(paper, "now_utc", lambda: datetime.combine(d, time(h), IST))

    def add(upto, after=None, quality=80):
        with session_scope() as s:
            s.execute(text("update universe_snapshot set snapshot_date = '2026-06-01' where id = 1"))
            ids = [i for i, in s.execute(text("select id from instrument where kind = 'stock' or symbol = 'NIFTY 100'"))]
            stocks_ = {i for i, in s.execute(text("select id from instrument where kind = 'stock' and is_active"))}
            for x in (x for x in days if x <= upto and (after is None or x > after)):
                s.add_all(MarketBar(instrument_id=i, interval="day", ts=datetime.combine(x, time(9, 15), IST), session_date=x, open=100, high=101, low=99, close=100, volume=1000, source="kite") for i in ids)
                s.add_all(StockScore(session_date=x, instrument_id=i, version="1", quality=quality, valuation=60, parts={}, computed_at=datetime.combine(x, time(16), IST)) for i in stocks_)

    def rows():
        with session_scope() as s:
            return {x.session_date: x for x in s.execute(text("select * from paper_day order by session_date"))}, P.overview(s)
    begin = date(2026, 12, 28)
    add(date(2026, 12, 24))
    paper.run(Context())
    assert rows()[1]["date"] is None  # not started
    add(begin, date(2026, 12, 24))
    clock(begin, 17)
    paper.run(Context())
    kept, page = rows()
    assert kept[begin].on_time and len(kept[begin].decision["fair"]) == 3 and page["start"] == page["next"] == page["review"]["next"] == "2026-12-29"
    assert len(page["portfolios"]["quality"]["joining"]) == 3 and page["portfolios"]["quality"]["verdict"] == "early" and page["line"] == []
    with session_scope() as s:
        s.execute(text("update stock_score set quality = 10 where session_date = :d and instrument_id = (select min(id) from instrument where kind = 'stock')"), {"d": begin})
    clock(date(2026, 12, 29), 9)  # before 09:15: the newest scores still count
    paper.run(Context())
    assert len(rows()[0][begin].decision["fair"]) == 2
    with session_scope() as s:
        s.execute(text("update stock_score set quality = 80"))
    clock(date(2026, 12, 29), 10)  # the market is open: fixed
    paper.run(Context())
    kept, _ = rows()
    assert len(kept[begin].decision["fair"]) == 2 and kept[begin].on_time

    # Two sessions later: the evening in between was missed, and one company has left the index.
    with session_scope() as s:
        apply_constituents(s, stocks[:2], "test", b"v2")
        s.execute(text("update universe_snapshot set snapshot_date = '2026-12-30' where id = 2"))
        assert len(members(s)) == 2 and len(P.held(s)) == 3
    add(date(2026, 12, 30), begin)
    clock(date(2026, 12, 30), 17)
    paper.run(Context())
    kept, page = rows()
    assert [(d.day, x.on_time, len(x.decision["all"])) for d, x in kept.items()] == [(28, True, 3), (29, False, 3), (30, True, 2)]
    assert page["portfolios"]["quality"]["holdings"] == 2 and page["portfolios"]["all"]["holdings"] == 3 and len(page["line"]) == 2
    assert page["review"] == {"next": "2027-01-01", "last": "2026-12-29"} and [x["on_time"] for x in page["evenings"]] == [True, False, True]
    first = kept[date(2026, 12, 30)].first_values
    add(date(2026, 12, 31), date(2026, 12, 30))
    clock(date(2026, 12, 31), 17)
    paper.run(Context())
    assert rows()[0][date(2026, 12, 30)].first_values == first


def test_page_before_the_first_run(db):
    with db() as s:
        assert P.overview(s) == {"date": None, "rules": None} and P.held(s) == []
