import random
from collections import defaultdict
from copy import copy
from datetime import date, timedelta

import pytest

from app import strategy as Q
from app import study as S

N = 330


@pytest.fixture(scope="module")
def panel():
    """Forty made-up companies whose prices wander at random."""
    rng, days = random.Random(1), [date(2025, 1, 1) + timedelta(days=i) for i in range(N)]
    stocks = []
    for i in range(1, 41):
        s, c = Q.Stock(i, f"S{i}", f"S{i}", f"I{i % 5}", list(days)), 100.0
        for _ in days:
            o = c * (1 + rng.gauss(0, .005))
            c = o * (1 + rng.gauss(0, .01))
            s.o.append(o), s.h.append(max(o, c) * 1.002), s.l.append(min(o, c) * .998), s.c.append(c), s.v.append(rng.randint(1, 9) * 100_000)
        stocks.append(s)
    return build(stocks, days, {i: [(days[k], k / 100 + i) for k in (200, 290)] for i in range(1, 41)})


def build(stocks, days, growth):
    m = Q.Market(days, [s.prepare() for s in stocks], {d: (100.0, 100.0) for d in days}, {}, {})
    facts = {"growth": growth, "foreign": {}, "oi": defaultdict(dict), "near": defaultdict(dict), "results": {s.id: [(days[280], 279)] for s in stocks}}
    return S.Panel(m, facts)


def test_ranks_and_agreement():
    assert S.ranks({1: 5, 2: 5, 3: 9}) == {1: .25, 2: .25, 3: 1.0}
    x = {i: i for i in range(40)}
    assert S.agreement(x, {i: i ** 3 for i in x}) == pytest.approx(1) and S.agreement(x, {i: -i for i in x}) == pytest.approx(-1)
    assert S.agreement(x, {i: i for i in range(20)}) is None


def test_t_value_allows_for_overlap():
    rng = random.Random(2)
    x = [rng.gauss(.1, 1) for _ in range(400)]
    slow = [v for v in x[:100] for _ in range(4)]  # the same information four times over
    plain = sum(slow) / 400 / S.pstdev(slow) * 20
    assert 0.4 < S.t_value(slow, 4) / plain < 0.75
    assert S.t_value(x[:5], 4) is None


def test_measures_ignore_later_days(panel):
    t = 300
    m = panel.m
    cut = [copy(s) for s in m.stocks]
    for s in cut:
        for a in ("dates", "o", "h", "l", "c", "v"):
            setattr(s, a, getattr(s, a)[:t + 1])
    now, then = panel.measures(t), build(cut, m.sessions[:t + 1], panel.facts["growth"]).measures(t)
    assert len(now["momentum"]) == 40 and now["growth"][3] == pytest.approx(5.9) and len(now["reaction"]) == 40
    for k in S.MEASURES:
        assert now[k] == pytest.approx(then[k]), k


def test_demerger_and_dividend_are_not_losses():
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(20)]
    s = Q.Stock(1, "A", "A", "I", days, [100] * 10 + [60] * 10, [101] * 20, [59] * 20, [100] * 10 + [60] * 5 + [54] * 5, [1] * 20)
    s.demergers, s.dividends = [(days[10], True)], [(days[15], 6.0)]
    p = S.Panel(Q.Market(days, [s.prepare()], {d: (1.0, 1.0) for d in days}, {}, {}), {})
    assert p.close[1][-1] / p.close[1][0] == pytest.approx(1, abs=.02)


def test_follow_money(panel):
    at = [260, 280, 300]
    one = {1}
    free = S.follow(panel, at, [one] * 3, costs=False)[0]
    assert S.compound(free) == pytest.approx((panel.close[1][-1] / panel.open[1][260] - 1) * 100)
    paid, line, _ = S.follow(panel, at, [one] * 3, path=True)
    assert 0.1 < S.compound(free) - S.compound(paid) < 0.3 and len(line) == N - 260  # bought once, never sold
    assert S.follow(panel, at, [set()] * 3)[0] == [0, 0, 0]


def test_choose_keeps_until_out_of_reach(panel):
    order = {k: dict.fromkeys(range(1, 41), 0.0) for k in S.MEASURES}
    first, second = copy(order), copy(order)
    first["calm"] = {i: -i for i in range(1, 41)}  # 1 is best
    second["calm"] = {i: -((i + 20) % 40) for i in range(1, 41)}  # 20 is best; 1 to 9 fall to places 22 to 30
    a, b = S.choose(panel, [260, 280], ("calm",), {259: first, 279: second})
    assert a == set(range(1, 16)) and b & a == set(range(1, 10)) and len(b) == 15 and 20 in b
