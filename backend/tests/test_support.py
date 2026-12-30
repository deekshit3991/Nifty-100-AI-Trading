"""The support rules on small made-up charts."""
from datetime import date, datetime, time, timedelta

import pytest

from app import support as S
from app.trading import Stock

DAYS = [d for n in range(1100) if (d := date(2023, 1, 2) + timedelta(days=n)).weekday() < 5]
SLOTS = [(datetime(2000, 1, 1, 9, 15) + timedelta(minutes=15 * n)).time() for n in range(25)]
NEW = next(k for k, d in enumerate(DAYS) if d >= S.START)


def chart(days=None, quarters=None, until=NEW + 40, releases=(), dividends=()):
    """Every day opens and closes at 110 between 109 and 111, unless `days` says otherwise: {session: (o, h, l, c)}. `quarters`: {session: {candle number: (o, h, l, c)}}."""
    days, quarters = days or {}, quarters or {}
    rows = [days.get(k, (110, 111, 109, 110)) for k in range(until)]
    x = Stock(1, "X", "X", "", DAYS[:until], *(list(map(float, v)) for v in zip(*rows)), [1000] * until, list(dividends)).prepare()
    bars = [(datetime.combine(DAYS[k], t), *map(float, quarters.get(k, {}).get(n, (rows[k][0],) * 4 if k not in quarters else (110, 110, 110, 110))), k) for k in range(NEW, until) for n, t in enumerate(SLOTS)]
    return S.Chart(x, bars, sorted(releases), {})


DIPS = {NEW - 200: (101, 102, 100, 101), NEW - 150: (101, 102, 100.5, 101), NEW - 100: (101, 102, 101, 101.5)}
#  the third candle dips to the level, the fifth closes green above it and above the candle before
TOUCH = {n: (102, 102, 102, 102) for n in range(25)} | {2: (102, 102, 100.8, 101.2), 3: (101.2, 101.4, 101, 101.1), 4: (101.1, 102, 101, 101.9), 5: (102, 102.1, 101.9, 102)}
VISIT = DIPS | {NEW + 5: (102, 102.1, 100.8, 102)}


def signal(**k):
    return S.scan(chart(VISIT | k.pop("days", {}), {NEW + 5: TOUCH | k.pop("candles", {})}, **k))


def test_a_level_needs_two_turns_up_and_time_to_be_known():
    c = chart(DIPS)
    [day] = [z for z in c.levels(NEW) if z.chart == "day" and z.low < 105]  # the flat line itself is a level too
    assert (day.low, day.high) == (100, 101) and [t[3] for t in day.turns] == ["low"] * 3 and S.partner(day, c.levels(NEW)).chart == "week"
    known = NEW - 150 + S.DAY_SIDE  # the second turn is certain only after 5 more sessions
    assert not [z for z in c.levels(known) if z.chart == "day" and z.low < 102] and [z for z in c.levels(known + 1) if z.chart == "day" and z.low < 102]
    assert S.grouped([(1, 1, 100, "low"), (2, 2, 101, "high")]) == [] and S.grouped([(1, 1, 100, "low"), (2, 2, 101.6, "low")]) == []


def test_buys_after_the_green_candle():
    [x] = signal()
    assert x.k == NEW + 5 and SLOTS[x.n - x.touch] == time(10, 0) and x.n == x.sign + 1 and x.price == 102 and x.level.high == 101
    assert x.touch % 25 == 2 and x.sign % 25 == 4


@pytest.mark.parametrize("change", [
    {"candles": {4: (101.1, 101.3, 101, 101.3)}},  # not above the candle before
    {"candles": {3: (101.2, 101.4, 98, 98.5)}},  # broke the level first
    {"candles": {4: (101.1, 104, 101, 103.5)}},  # ran too far away
    {"days": {NEW + 4: (100, 100, 99, 99.5)}},  # already below the level the evening before
    {"days": {k: (102, 103, 101.8, 102) for k in range(NEW - 40, NEW + 5)}},  # did not fall to it
])
def test_no_purchase(change):
    assert signal(**change) == []


def test_results_forbid_a_purchase():
    at = lambda k, h=17: datetime.combine(DAYS[NEW + k], time(h))
    near = lambda out, growth=None: S.results_near(chart(VISIT, {NEW + 5: TOUCH}, releases=[(out, growth)]), NEW + 5, at(5, 11))
    assert "same day" in near(at(5)) and "next session" in near(at(6)) and near(at(7)) is None
    assert "fell 20%" in near(at(4), -.2) and "fell 20%" in near(at(3, 12), -.2) and near(at(2, 12), -.2) is None and near(at(4), .2) is None


def trade(moves, **k):
    """Bought at 100 at the open of a day; `moves` are the candles after that."""
    quarters = {NEW + d: {n: v for n, v in enumerate(row)} | {n: (row[-1][3],) * 4 for n in range(len(row), 25)} for d, row in enumerate(moves)}
    days = {NEW + d: (100, 100, 100, row[-1][3]) for d, row in enumerate(moves)}
    c = chart(days, quarters, until=NEW + len(moves), **k)
    return c, S.follow(c, 0, 100.0, S.Rules(.05, .05))


def test_stop_target_and_gaps():
    flat = (100, 100, 100, 100)
    _, t = trade([[flat, (100, 106, 94, 100)]])
    assert (t.how, t.exit) == ("stop", 95)  # both in one candle: the worse one counts
    _, t = trade([[flat, (100, 105.5, 99, 105)]])
    assert (t.how, t.exit, t.gap) == ("target", 105, False) and t.pct == pytest.approx(5 - .35, abs=.01)
    _, t = trade([[flat], [(92, 93, 91, 92)]])
    assert (t.how, t.exit, t.gap) == ("stop", 92, True)
    _, t = trade([[flat], [(108, 109, 107, 108)]])
    assert (t.how, t.exit, t.gap) == ("target", 108, True)
    _, t = trade([[flat], [flat]])
    assert t.how == "open"


def test_dividends_count_only_when_held_overnight():
    flat = (100, 100, 100, 100)
    c, t = trade([[flat], [flat]], dividends=[(DAYS[NEW + 1], 2.0)])
    _, bare = trade([[flat], [flat]], dividends=[(DAYS[NEW], 2.0)])
    assert t.dividends == 2 * t.qty and bare.dividends == 0 and t.pct - bare.pct == pytest.approx(2, abs=.01)


def index_chart(low=100.8, close=102.0, until=NEW + 40):
    """An index that turned up at 100 to 101 three times and comes back to it on the day before the visit."""
    return chart(DIPS | {NEW + 4: (103, 103, low, close), NEW + 5: (102, 102, 102, 102)}, until=until)


def test_the_index_must_stand_at_support():
    c = chart(VISIT, {NEW + 5: TOUCH})
    [x] = S.scan(c)
    at = c.bars[x.n][0]
    level = lambda **k: (setattr(c, "sector", index_chart(**k)), S.index_level(c, x.k, at))[1]
    z, other, now = level()
    assert (z.high, now) == (101, 102) and {z.chart, other.chart} == {"day", "week"}
    assert level(low=102, close=102.5) is None  # did not come down to it
    assert level(low=95, close=99) and S.index_level(c, x.k, datetime.combine(DAYS[x.k], time(9, 15))) is None  # by the evening it was below; at 102 the next day it stood on it again
    c.sector = None
    assert S.index_level(c, x.k, at) is None
