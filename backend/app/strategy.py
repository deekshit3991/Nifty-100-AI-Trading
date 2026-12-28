"""QCR-01: buy a quality company after a short correction, once the price has started to recover. Research only: no orders.

The rules are the starting guesses in the PRD, plus a few it left open (marked "own choice"). All were fixed before the
first run and none is fitted. To test another value, add it to VARIATIONS, where every result is shown, rather than
changing RULES until the result looks good. Change VERSION whenever a rule changes.

What is known when: a signal uses the day's close and scores of that evening. The order goes in the next session, after
the open is known. The market score is not a rule; results are only split by it.
"""
import json
import random
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from itertools import accumulate
from math import floor
from pathlib import Path
from statistics import fmean, median

from sqlalchemy import text

from .screen import MIN_TRADED, QUALITY_MARK, VALUATION_MARK, sessions_until

VERSION = "1"
STUDY = "study-1"  # where study.py keeps its report


@dataclass(frozen=True)
class Rules:
    trend: bool = True  # above a 200-day average that is not falling
    depth: tuple = (1.2, 3.0)  # fall from the 20-session high, in usual daily ranges (ATR)
    length: tuple = (3, 10)  # sessions from high to low
    fresh: int = 3  # the low is at most this many sessions old; own choice
    volume: bool = True
    strength: bool = True
    chase: float = 0.5  # ATR above the trigger
    buffer: float = 0.2  # ATR below the low
    widest: float = 2.5  # ATR from entry to stop; own choice
    target: float = 2.0  # times the risk
    reward: float = 1.5  # least reward for each rupee risked, after costs; own choice
    hold: int = 10
    slip: float = 1.0  # multiple of the slippage below


RULES = Rules()
VARIATIONS = [
    ("Slippage 1.5 times as high", {"slip": 1.5}), ("Slippage twice as high", {"slip": 2.0}),
    ("Target of 1.8 times the risk", {"target": 1.8}), ("Target of 3 times the risk", {"target": 3.0}),
    ("Stop further below the low (0.5 ATR)", {"buffer": 0.5}), ("Deeper falls allowed (up to 4 ATR)", {"depth": (1.2, 4.0)}),
    ("Only falls of 2 ATR or more", {"depth": (2.0, 3.0)}), ("No volume rule", {"volume": False}),
    ("No relative strength rule", {"strength": False}), ("No long-term trend rule", {"trend": False}), ("Out after 5 sessions", {"hold": 5}),
    # Added after the first run, which showed that about half the orders were missed.
    ("Pay up to 1 ATR above the trigger", {"chase": 1.0}),
]

# Zerodha's delivery charges on NSE, from zerodha.com/charges on 28 December 2026, used for every past day
STT, STAMP, EXCHANGE, SEBI, GST, DP = 0.001, 0.00015, 0.0000307, 0.000001, 0.18, 15.34
SLIP, STOP_SLIP = 0.0005, 0.001  # share of the price lost on an ordinary order and on a stop; own choice

CAPITAL, TRADE_RISK, OPEN_RISK, NOTIONAL, GROSS, POSITIONS, PER_SECTOR = 1_000_000, 1000, 5000, 100_000, 500_000, 5, 2
RESULTS_WINDOW, LONG, RECENT = 3, 200, 20
ENOUGH_SCORED = 50  # companies with both scores before the screened period starts
DRAWS = 2000
MIN_TRADES = 100  # fewer than this says little either way; own choice


# ---------- prices ----------
@dataclass
class Stock:
    id: int
    symbol: str
    name: str
    industry: str
    dates: list = field(default_factory=list)
    o: list = field(default_factory=list)
    h: list = field(default_factory=list)
    l: list = field(default_factory=list)
    c: list = field(default_factory=list)
    v: list = field(default_factory=list)
    results: list = field(default_factory=list)  # days on which a quarter's results first came out
    dividends: list = field(default_factory=list)  # (ex-date, rupees on today's share basis)
    demergers: list = field(default_factory=list)  # (date, large)

    def prepare(self):
        n = len(self.dates)
        self.at = {d: i for i, d in enumerate(self.dates)}
        tr = [self.h[i] - self.l[i] if not i else max(self.h[i], self.c[i - 1]) - min(self.l[i], self.c[i - 1]) for i in range(n)]
        self.atr = [None] * n
        for i in range(13, n):  # Wilder's average
            self.atr[i] = fmean(tr[:14]) if i == 13 else (self.atr[i - 1] * 13 + tr[i]) / 14
        self._c, self._v = [0, *accumulate(self.c)], [0, *accumulate(self.v)]
        return self

    def average(self, i: int, n: int) -> float | None:
        return (self._c[i + 1] - self._c[i + 1 - n]) / n if i + 1 >= n else None

    def usual_volume(self, i: int) -> float | None:
        return (self._v[i] - self._v[i - RECENT]) / RECENT if i >= RECENT else None


@dataclass
class Market:
    sessions: list
    stocks: list
    index: dict  # Nifty 100: date -> (open, close)
    scores: dict  # (date, stock id) -> (quality, valuation)
    regime: dict
    minutes: object = None  # (stock id, date) -> [(high, low)] in 15-minute steps

    def __post_init__(self):
        self.number = {d: i for i, d in enumerate(self.sessions)}

    def meets(self, stock: Stock, day: date) -> bool | None:
        q, v = self.scores.get((day, stock.id), (None, None))
        return None if q is None or v is None else q >= QUALITY_MARK and v >= VALUATION_MARK


# ---------- the signal ----------
@dataclass
class Setup:
    """Each rule as key -> (value, passed). Prices are None until there is enough history."""
    gates: dict
    atr: float = 0
    high: float = 0
    high_day: date | None = None
    low: float = 0
    low_day: date | None = None
    trigger: float = 0
    limit: float = 0
    stop: float = 0

    def ok(self, *keys) -> bool:
        return all(self.gates[k][1] for k in keys or self.gates)


FIRST = ("clean", "traded", "results", "trend", "slope")  # whether the stock can be considered at all
CORRECTION = ("depth", "length", "fresh")
REVERSAL = ("trigger", "volume", "strength")


def setup(m: Market, s: Stock, i: int, r: Rules = RULES, due: int | None = None) -> Setup | None:
    """Every rule for one stock on the evening of session i. None while there is under a year of history.
    `due` is the number of sessions to the next results, if the exchange calendar gave it."""
    if i < LONG + RECENT - 1:
        return None
    day, atr, close = s.dates[i], s.atr[i], s.c[i]
    n = m.number[day]
    # A demerger drops the price without a loss: large ones upset the long average, any one the correction.
    unclean = any(-r.hold - 1 <= n - m.number[d] < (LONG + RECENT if large else RECENT + 1) for d, large in s.demergers if d in m.number)
    if due is None:
        k = bisect_left(s.results, day)
        due = bisect_left(m.sessions, s.results[k]) - n if k < len(s.results) else None
    now, before = s.average(i, LONG), s.average(i - RECENT, LONG)
    traded = median(s.c[k] * s.v[k] for k in range(i - RECENT + 1, i + 1))
    p = max(range(i - RECENT + 1, i + 1), key=lambda k: (s.h[k], k))
    low = min(range(p, i + 1), key=lambda k: (s.l[k], -k))
    depth, volume = (s.h[p] - s.l[low]) / atr, s.v[i] / s.usual_volume(i)
    ahead = (close / s.c[i - 1] - m.index[day][1] / m.index[m.sessions[n - 1]][1]) * 100
    trigger = s.h[i - 1]
    return Setup({
        "clean": (None, not unclean), "traded": (traded, traded >= MIN_TRADED), "results": (due, due is None or due > RESULTS_WINDOW),
        "trend": ((close / now - 1) * 100, not r.trend or close > now), "slope": ((now / before - 1) * 100, not r.trend or now >= before),
        "depth": (depth, r.depth[0] <= depth <= r.depth[1]), "length": (low - p, r.length[0] <= low - p <= r.length[1]),
        "fresh": (i - low, i - low <= r.fresh),
        "trigger": ((close / trigger - 1) * 100, close > trigger), "volume": (volume, not r.volume or volume > 1),
        "strength": (ahead, not r.strength or ahead > 0),
    }, atr, s.h[p], s.dates[p], s.l[low], s.dates[low], trigger, trigger + r.chase * atr, s.l[low] - r.buffer * atr)


def qcr(m, s, i, r=RULES):
    x = setup(m, s, i, r)
    return x if x and x.ok() else None


def dip(m, s, i, r=RULES):
    """Simple rival: the same correction, bought on the day of its low without waiting for a recovery."""
    x = setup(m, s, i, r)
    if not x or not x.ok(*FIRST, "depth", "length") or x.gates["fresh"][0]:
        return None
    return replace(x, limit=s.c[i] + r.chase * x.atr)


def pullback(m, s, i, r=RULES):
    """Simple rival: a dip to the 20-day average that closes back above it."""
    x = setup(m, s, i, r)
    if not x or not x.ok(*FIRST):
        return None
    a, b = s.average(i, 20), s.average(i - 1, 20)
    if not (s.l[i] <= a < s.c[i] and s.c[i - 1] > b):
        return None
    return replace(x, limit=s.c[i] + r.chase * x.atr, stop=min(s.l[i - 4:i + 1]) - r.buffer * x.atr)


# ---------- costs and size ----------
def charges(bought: float, sold: float) -> float:
    levy = (EXCHANGE + SEBI) * (1 + GST)
    return bought * (STT + STAMP + levy) + sold * (STT + levy) + DP


def size(limit: float, stop: float, r: Rules = RULES) -> int:
    """PRD 6.2: shares such that a stop-out, with costs and slippage, loses no more than the budget."""
    if stop >= limit:
        return 0
    slip = (limit * SLIP + stop * STOP_SLIP) * r.slip
    rough = min(TRADE_RISK / (limit - stop), NOTIONAL / limit) * limit
    return max(0, min(floor((TRADE_RISK - charges(rough, rough)) / (limit - stop + slip)), floor(NOTIONAL / limit)))


# ---------- one trade ----------
@dataclass
class Trade:
    stock: Stock
    signal: date
    setup: Setup
    why_not: str = ""  # the order was not placed or did not fill
    entry_day: date | None = None
    entry: float = 0
    target: float = 0
    qty: int = 0
    exit_day: date | None = None
    exit: float = 0
    how: str = ""  # target | stop | gap | time | open
    dividends: float = 0
    sessions: int = 0
    worst: float = 0  # deepest point against the trade, in R
    index: float = 0  # Nifty 100 over the same days, %

    @property
    def risk(self) -> float:
        return self.qty * (self.entry - self.setup.stop)

    @property
    def gross(self) -> float:
        return self.qty * (self.exit - self.entry + self.dividends)

    @property
    def costs(self) -> float:
        return charges(self.qty * self.entry, self.qty * self.exit)

    @property
    def net(self) -> float:
        return self.gross - self.costs

    @property
    def r(self) -> float:
        return self.net / self.risk

    @property
    def pct(self) -> float:
        return self.net / (self.qty * self.entry) * 100


def first_hit(bars: list, stop: float, target: float) -> str:
    """Which came first inside a day. If one 15-minute bar holds both, or there are no bars, assume the stop."""
    for high, low in bars:
        if low <= stop:
            return "stop"
        if high > target:
            return "target"
    return "stop"


def trade(m: Market, s: Stock, i: int, x: Setup, r: Rules = RULES) -> Trade | None:
    """Follow one signal from the next open. None if the next session has not happened yet."""
    t, n = Trade(s, s.dates[i], x), m.number[s.dates[i]]
    if n + 1 >= len(m.sessions):
        return None
    j = i + 1
    if j >= len(s.dates) or s.dates[j] != m.sessions[n + 1]:
        t.why_not = "Not traded the next session"
        return t
    t.entry_day, first = s.dates[j], s.o[j]
    if first > x.limit:
        t.why_not = "Opened above the most we would pay"
        return t
    if first <= x.stop:
        t.why_not = "Opened below the stop"
        return t
    t.entry = first * (1 + SLIP * r.slip)
    each = t.entry - x.stop
    t.target, t.qty = t.entry + r.target * each, size(max(x.limit if x.limit < float("inf") else 0, t.entry), x.stop, r)
    if each > r.widest * x.atr:
        t.why_not = "Stop too far away"
        return t
    if not t.qty:
        t.why_not = "One share is over the risk or size limit"
        return t
    win = t.qty * r.target * each - charges(t.qty * t.entry, t.qty * t.target)
    loss = t.qty * (each + x.stop * STOP_SLIP * r.slip) + charges(t.qty * t.entry, t.qty * x.stop)
    if win < r.reward * loss:
        t.why_not = "Too little reward after costs"
        return t
    low = t.entry
    for k in range(j, min(j + r.hold, len(s.dates) - 1) + 1):
        t.exit_day, t.sessions = s.dates[k], k - j
        t.dividends += sum(amount for ex, amount in s.dividends if k > j and s.dates[k - 1] < ex <= s.dates[k])
        stopped, reached = s.l[k] <= x.stop, s.h[k] > t.target
        if k > j and s.o[k] <= x.stop:
            t.exit, t.how = s.o[k] * (1 - STOP_SLIP * r.slip), "gap"
        elif k > j and s.o[k] >= t.target:
            t.exit, t.how = s.o[k], "target"
        elif stopped and (not reached or first_hit(m.minutes(s.id, s.dates[k]) if m.minutes else [], x.stop, t.target) == "stop"):
            t.exit, t.how = x.stop * (1 - STOP_SLIP * r.slip), "stop"
        elif reached:
            t.exit, t.how = t.target, "target"
        elif k == j + r.hold:
            t.exit, t.how = s.c[k] * (1 - SLIP * r.slip), "time"
        else:
            low = min(low, s.l[k])
            continue
        low = min(low, t.exit if t.how in ("stop", "gap") else s.l[k] if t.how == "time" else low)
        break
    else:
        t.exit, t.how = s.c[-1], "open"
    t.worst = (low - t.entry) / each
    t.index = (m.index[t.exit_day][1] / m.index[t.entry_day][0] - 1) * 100
    return t


def run(m: Market, rule, start: date, end: date, r: Rules = RULES, screened: bool = False) -> list[Trade]:
    """Every signal as its own trade, one at a time in each stock."""
    out = []
    for s in m.stocks:
        busy = None
        for i in range(bisect_left(s.dates, start), bisect_right(s.dates, end)):
            day = s.dates[i]
            if (busy and day < busy) or (screened and not m.meets(s, day)):
                continue
            if (x := rule(m, s, i, r)) and (t := trade(m, s, i, x, r)):
                out.append(t)
                if not t.why_not:
                    busy = t.exit_day
    return sorted(out, key=lambda t: (t.signal, -t.setup.gates["volume"][0], t.stock.symbol))


def filled(trades):
    return [t for t in trades if not t.why_not]


def closed(trades):
    return [t for t in filled(trades) if t.how != "open"]


# ---------- the account ----------
def account(m: Market, trades: list[Trade], start: date, end: date) -> dict:
    """The PRD's limits on ₹10 lakh. Places are given out the evening before, busiest reversal first, so an order that
    does not fill still used its place, and a place freed today can be used tomorrow."""
    taken, skipped, by_day = [], Counter(), defaultdict(list)
    for t in trades:
        by_day[t.signal].append(t)
    for day in sorted(by_day):
        held = [t for t in taken if t.exit_day > day or (t.how == "open" and t.entry_day <= m.sessions[-1])]
        sectors, risk = Counter(t.stock.industry for t in held), sum(t.risk for t in held)
        worth, places = sum(t.qty * t.entry for t in held), len(held)
        for t in by_day[day]:
            qty = t.qty or size(t.setup.limit, t.setup.stop)
            if places >= POSITIONS or worth + qty * t.setup.limit > GROSS or risk + TRADE_RISK > OPEN_RISK:
                skipped["No free place"] += 1
            elif sectors[t.stock.industry] >= PER_SECTOR:
                skipped["Two already held in the sector"] += 1
            else:
                places, worth, risk = places + 1, worth + qty * t.setup.limit, risk + TRADE_RISK
                sectors[t.stock.industry] += 1
                if t.why_not:
                    skipped[t.why_not] += 1
                else:
                    taken.append(t)
    days = [d for d in m.sessions if start <= d <= end]
    nav, invested = [], []
    for d in days:
        value = held = 0
        for t in taken:
            if t.entry_day > d:
                continue
            if t.exit_day <= d and t.how != "open":
                value += t.net
            else:
                close = t.stock.c[bisect_right(t.stock.dates, d) - 1]
                paid = sum(a for ex, a in t.stock.dividends if t.entry_day < ex <= d)
                value += t.qty * (close - t.entry + paid) - charges(t.qty * t.entry, 0) + DP
                held += t.qty * close
        nav.append(CAPITAL + value)
        invested.append(held / nav[-1])
    done = closed(taken)
    streak = longest = 0
    for t in sorted(done, key=lambda t: (t.exit_day, t.stock.symbol)):
        streak = streak + 1 if t.net < 0 else 0
        longest = max(longest, streak)
    moves = [(b - a) for a, b in zip([CAPITAL, *nav], nav)]
    weeks = defaultdict(float)
    for d, x in zip(days, moves):
        weeks[d.isocalendar()[:2]] += x
    return {"trades": len(done), "open": len(taken) - len(done), "profit": nav[-1] - CAPITAL, "return": (nav[-1] / CAPITAL - 1) * 100,
            "drawdown": drawdown([CAPITAL, *nav]), "worst_day": min(moves), "worst_week": min(weeks.values()), "losing_streak": longest,
            "invested": fmean(invested) * 100, "turnover": sum(t.qty * (t.entry + t.exit) for t in done) / CAPITAL,
            "costs": sum(t.costs for t in done), "skipped": dict(skipped.most_common()), "taken": {(t.stock.id, t.signal) for t in taken}}


def drawdown(values: list[float]) -> float:
    top, worst = values[0], 0.0
    for v in values:
        top = max(top, v)
        worst = min(worst, v / top - 1)
    return worst * 100


# ---------- what the trades say ----------
def interval(trades: list[Trade], seed: int = 1) -> list[float] | None:
    """90% range for the average result. Whole months are redrawn, because trades of the same weeks move together."""
    months = defaultdict(list)
    for t in trades:
        months[t.entry_day.year, t.entry_day.month].append(t.r)
    if len(months) < 6:
        return None
    pots, rng = [(sum(x), len(x)) for x in months.values()], random.Random(seed)
    means = []
    for _ in range(DRAWS):
        got = rng.choices(pots, k=len(pots))
        means.append(sum(a for a, _ in got) / sum(n for _, n in got))
    means.sort()
    return [means[int(0.05 * DRAWS)], means[int(0.95 * DRAWS)]]


def summary(trades: list[Trade]) -> dict:
    done = closed(trades)
    out = {"signals": len(trades), "trades": len(done)}
    if not done:
        return out
    rs, how = [t.r for t in done], Counter(t.how for t in done)
    gain, lost = sum(x for x in rs if x > 0), -sum(x for x in rs if x < 0)
    return out | {
        "won": 100 * sum(x > 0 for x in rs) / len(rs), "average": fmean(rs), "median": median(rs), "range": interval(done),
        "before_costs": fmean(t.gross / t.risk for t in done), "costs": fmean(t.costs / t.risk for t in done), "pct": fmean(t.pct for t in done),
        "over_index": fmean(t.pct - t.index for t in done), "profit_factor": gain / lost if lost else None, "sessions": fmean(t.sessions for t in done),
        "target": 100 * how["target"] / len(done), "stop": 100 * (how["stop"] + how["gap"]) / len(done), "gap": how["gap"], "time": 100 * how["time"] / len(done),
        "worst": min(rs), "tail": fmean(sorted(rs)[:max(1, len(rs) // 20)]), "adverse": median(t.worst for t in done)}


def verdict(trades: list[Trade]) -> str:
    done = closed(trades)
    if len(done) < MIN_TRADES:
        return "few"
    low, high = interval(done) or (-1, 1)
    return "gain" if low > 0 else "loss" if high < 0 else "unclear"


def split(trades: list[Trade], key) -> list[dict]:
    groups = defaultdict(list)
    for t in closed(trades):
        groups[key(t)].append(t)
    return [{"name": str(k), "trades": len(g), "average": fmean(t.r for t in g), "won": 100 * sum(t.r > 0 for t in g) / len(g), "total": sum(t.r for t in g)}
            for k, g in sorted(groups.items(), key=lambda x: str(x[0]))]


def by_chance(m: Market, trades: list[Trade], screened: bool, r: Rules = RULES) -> dict | None:
    """The same days and the same stop distance, in other eligible stocks picked at random."""
    pools, actual, rng = [], [], random.Random(7)
    busy = {(t.stock.id, t.signal) for t in trades}
    for t in closed(trades):
        far, pool = (t.entry - t.setup.stop) / t.setup.atr, []
        for s in m.stocks:
            i = s.at.get(t.signal)
            if i is None or (s.id, t.signal) in busy or (screened and not m.meets(s, t.signal)) or i + 1 >= len(s.dates):
                continue
            x = setup(m, s, i, r)
            if x and x.ok(*FIRST):
                got = trade(m, s, i, replace(x, limit=float("inf"), stop=s.o[i + 1] - far * x.atr), replace(r, widest=99, reward=0))
                if got and not got.why_not and got.how != "open":
                    pool.append(got.r)
        if pool:
            pools.append(pool)
            actual.append(t.r)
    if not pools:
        return None
    mine = fmean(actual)
    draws = [fmean(rng.choice(p) for p in pools) for _ in range(DRAWS)]
    return {"trades": len(pools), "average": fmean(fmean(p) for p in pools), "mine": mine, "beaten": 100 * sum(d < mine for d in draws) / DRAWS}


def holding(m: Market, start: date, end: date) -> dict:
    """Simply holding, over the same days and without costs or dividends."""
    days = [d for d in m.sessions if start <= d <= end]
    index = [m.index[d][1] / m.index[days[0]][0] for d in days]
    there = [(s, s.o[s.at[days[0]]]) for s in m.stocks if days[0] in s.at]
    same = [fmean(s.c[bisect_right(s.dates, d) - 1] / first for s, first in there) for d in days]
    return {"index": (index[-1] - 1) * 100, "index_drawdown": drawdown(index), "equal": (same[-1] - 1) * 100, "equal_drawdown": drawdown(same),
            "stocks": len(there)}


def funnel(m: Market, start: date, end: date, screened: bool) -> list[dict]:
    """How many stock-days are left after each rule in turn."""
    left, total = Counter(), 0
    for s in m.stocks:
        for i in range(bisect_left(s.dates, start), bisect_right(s.dates, end)):
            total += 1
            if not (x := setup(m, s, i)):
                continue
            if screened:
                if not m.meets(s, s.dates[i]):
                    continue
                left["screen"] += 1
            for k in GATES:
                if not x.gates[k][1]:
                    break
                left[k] += 1
    return [{"name": "Stock-days looked at", "left": total}] + [{"name": name, "left": left[k]} for k, name in ({"screen": "Meets both screen marks"} if screened else {}).items()] \
        + [{"name": GATES[k][0], "left": left[k]} for k in GATES]


# key -> (name, what is needed, unit)
GATES = {
    "clean": ("No recent demerger", "none in the way", ""), "traded": ("Easy to trade", "₹20 crore a day", "crore"),
    "results": ("No results due", "more than 3 sessions away", "sessions"), "trend": ("Above its 200-day average", "above 0%", "%"),
    "slope": ("200-day average not falling", "0% or more over 20 sessions", "%"), "depth": ("Fall from the 20-session high", "1.2 to 3 ATR", "ATR"),
    "length": ("Sessions from high to low", "3 to 10", "sessions"), "fresh": ("Sessions since the low", "3 or fewer", "sessions"),
    "trigger": ("Close against the day before's high", "above 0%", "%"), "volume": ("Volume against its 20-session average", "above 1x", "x"),
    "strength": ("Day's move less the Nifty 100's", "above 0 points", "points"),
}
HOW = {"target": "Target reached", "stop": "Stopped out", "gap": "Opened below the stop", "time": "Time ran out", "open": "Still open"}


# ---------- loading ----------
def load(s, also=()) -> Market:
    """Every company in the index now, and `also` those with these ids that have left it."""
    stocks = {i: Stock(i, symbol, name, industry or "") for i, symbol, name, industry in s.execute(text(
        "select id, symbol, name, industry from instrument where kind = 'stock' and (is_active or id = any(:also)) order by symbol"), {"also": list(also)})}
    ids = list(stocks)
    for i, day, o, h, l, c, v in s.execute(text("""select instrument_id, session_date, open, high, low, close, volume from market_bar
            where interval = 'day' and instrument_id = any(:ids) order by ts"""), {"ids": ids}):
        x = stocks[i]
        for column, value in zip((x.dates, x.o, x.h, x.l, x.c, x.v), (day, float(o), float(h), float(l), float(c), int(v))):
            column.append(value)
    # The day results came out stands in for the date announced beforehand, which the exchange requires but we have only from now on.
    for i, day in s.execute(text("""select instrument_id, min(published_at at time zone 'Asia/Kolkata')::date d from financial_filing
            where instrument_id = any(:ids) and not is_revision group by instrument_id, period_end order by d"""), {"ids": ids}):
        stocks[i].results.append(day)
    factors = defaultdict(list)
    actions = s.execute(text("""select distinct instrument_id, ex_date, subject, price_factor, cash_amount from corporate_action
        where instrument_id = any(:ids) and ex_date <= current_date order by ex_date"""), {"ids": ids}).all()
    for a in actions:
        if a.price_factor is not None:
            factors[a.instrument_id].append((a.ex_date, float(a.price_factor)))
    for a in actions:
        if a.cash_amount is not None:
            amount = float(a.cash_amount)
            for ex, factor in factors[a.instrument_id]:
                amount *= factor if ex > a.ex_date else 1
            stocks[a.instrument_id].dividends.append((a.ex_date, amount))
    for i, day in s.execute(text("select instrument_id, session_date from price_flag where kind = 'demerger' and instrument_id = any(:ids)"), {"ids": ids}):
        x = stocks[i]
        k = bisect_left(x.dates, day)
        x.demergers.append((day, 0 < k < len(x.dates) and x.o[k] < 0.9 * x.c[k - 1]))
    index = {d: (float(o), float(c)) for d, o, c in s.execute(text("""select b.session_date, b.open, b.close from market_bar b
        join instrument i on i.id = b.instrument_id where i.symbol = 'NIFTY 100' and b.interval = 'day' order by b.ts"""))}
    scores = {(d, i): (None if q is None else float(q), None if v is None else float(v)) for d, i, q, v in s.execute(text(
        "select session_date, instrument_id, quality, valuation from stock_score where version = (select max(version) from stock_score)"))}
    regime = dict(s.execute(text("select session_date, regime from regime_score where version = (select max(version) from regime_score)")).all())
    kept = {}

    def minutes(i, day):
        if (i, day) not in kept:
            kept[i, day] = [(float(h), float(l)) for h, l in s.execute(text("""select high, low from market_bar where instrument_id = :i
                and interval = '15minute' and session_date = :d order by ts"""), {"i": i, "d": day})]
        return kept[i, day]
    return Market(sorted(index), [x.prepare() for x in stocks.values() if x.dates], index, scores, regime, minutes)


# ---------- the report ----------
def tidy(x, digits=3):
    if isinstance(x, float):
        return round(x, digits)
    if isinstance(x, dict):
        return {k: tidy(v, digits) for k, v in x.items()}
    return [tidy(v, digits) for v in x] if isinstance(x, (list, tuple)) else x.isoformat() if isinstance(x, date) else x


def described(t: Trade, m: Market, taken: set) -> dict:
    x = t.setup
    q, v = m.scores.get((t.signal, t.stock.id), (None, None))
    out = {"symbol": t.stock.symbol, "industry": t.stock.industry, "signal": t.signal, "gates": {k: g[0] for k, g in x.gates.items()}, "high": x.high, "high_day": x.high_day,
           "low": x.low, "low_day": x.low_day, "atr": x.atr, "trigger": x.trigger, "limit": x.limit, "stop": x.stop, "quality": q, "valuation": v,
           "regime": m.regime.get(t.signal), "why_not": t.why_not, "in_account": (t.stock.id, t.signal) in taken}
    if not t.why_not:
        out |= {"entry_day": t.entry_day, "entry": t.entry, "target": t.target, "qty": t.qty, "exit_day": t.exit_day, "exit": t.exit, "how": t.how,
                "sessions": t.sessions, "net": t.net, "costs": t.costs, "r": t.r, "pct": t.pct, "index": t.index}
    return out


def group_of(m: Market, t: Trade) -> str:
    q, v = m.scores.get((t.signal, t.stock.id), (None, None))
    if q is None or v is None:
        return "No score"
    return {(True, True): "Meets both marks", (True, False): "Quality only", (False, True): "Valuation only", (False, False): "Neither"}[q >= QUALITY_MARK, v >= VALUATION_MARK]


RIVALS = (("qcr", "QCR-01", qcr), ("dip", "Buy the fall, without waiting", dip), ("pullback", "Dip to the 20-day average", pullback))


def period(m: Market, start: date, end: date, screened: bool) -> dict:
    """The strategy over one period, with everything it is compared with."""
    runs = {k: run(m, rule, start, end, screened=screened) for k, _, rule in RIVALS}
    mine = runs["qcr"]
    acct = account(m, mine, start, end)
    taken = acct.pop("taken")
    half = [d for d in m.sessions if start <= d <= end]
    middle = half[len(half) // 2]
    splits = {"Year": lambda t: t.entry_day.year, "Half of the period": lambda t: f"1. Before {middle:%b %Y}" if t.entry_day < middle else f"2. From {middle:%b %Y}",
              "Market score": lambda t: (m.regime.get(t.signal) or "UNKNOWN").capitalize(), "Sector": lambda t: t.stock.industry, "How it ended": lambda t: HOW[t.how]}
    if not screened:
        splits["Stock screen that evening"] = lambda t: group_of(m, t)
    per_stock = sorted(split(mine, lambda t: t.stock.symbol), key=lambda x: -x["total"])
    return {
        "start": start, "end": end, "sessions": len(half), "verdict": verdict(mine), "screened": screened, "strategy": summary(mine), "account": acct,
        "rivals": [{"name": name, **summary(runs[k]), "account": account(m, runs[k], start, end)["return"]} for k, name, _ in RIVALS],
        "chance": by_chance(m, mine, screened), "holding": holding(m, start, end), "not_filled": dict(Counter(t.why_not for t in mine if t.why_not).most_common()),
        "splits": [{"name": k, "rows": split(mine, f)} for k, f in splits.items()], "best": per_stock[:3], "worst": per_stock[-3:][::-1],
        "variations": [{"name": name, **{k: v for k, v in summary(run(m, qcr, start, end, replace(RULES, **change), screened)).items() if k in ("trades", "won", "average", "range")}}
                       for name, change in VARIATIONS],
        "funnel": funnel(m, start, end, screened), "trades": [described(t, m, taken) for t in reversed(mine)]}


def starts(m: Market) -> tuple[date, date | None]:
    """The first day with a long enough history, and the first with enough companies scored."""
    first = m.sessions[min(LONG + RECENT - 1, len(m.sessions) - 1)]
    scored = Counter(d for (d, _), (q, v) in m.scores.items() if q is not None and v is not None)
    return first, min((d for d, n in scored.items() if n >= ENOUGH_SCORED), default=None)


def report(m: Market, step=lambda text: None) -> dict:
    first, screened = starts(m)
    end, out = m.sessions[-1], {}
    if screened:
        step("Testing with the stock screen")
        out["screen"] = period(m, screened, end, True)
        step("Testing without the screen, same period")
        out["same"] = period(m, screened, end, False)
    step("Testing without the screen, full period")
    out["full"] = period(m, first, end, False)
    return tidy({"periods": out, "rules": asdict(RULES), "stocks": len(m.stocks)})


# ---------- this evening ----------
def candidates(m: Market, live: dict[int, dict], due: dict[int, int]) -> list[dict]:
    """Every company on the latest evening, with each rule. `live` is the latest screen detail; `due` counts sessions to results."""
    out, day = [], m.sessions[-1]
    for s in m.stocks:
        row = {"symbol": s.symbol, "name": s.name, "industry": s.industry, "state": "none", "gates": None}
        i, screen = s.at.get(day), live.get(s.id, {})
        q, v = m.scores.get((day, s.id), (None, None))
        row |= {"quality": q, "valuation": v, "screen": screen.get("result", "none"), "checks": screen.get("checks", [])}
        x = setup(m, s, i, due=due.get(s.id)) if i is not None else None
        if x:
            first, fallen = x.ok(*FIRST), x.ok(*CORRECTION)
            row["gates"] = [{"key": k, "value": g[0], "ok": g[1]} for k, g in x.gates.items()]
            row |= {"high": x.high, "high_day": x.high_day, "low": x.low, "low_day": x.low_day, "close": s.c[i], "atr": x.atr}
            if first and fallen:
                row["state"] = "waiting"
                if x.ok(*REVERSAL):
                    row["state"] = {"meets": "signal", "check": "read", "hold": "hold"}.get(row["screen"], "unscreened")
                    each = x.limit - x.stop
                    qty = size(x.limit, x.stop) if each <= RULES.widest * x.atr else 0
                    row["order"] = {"trigger": x.trigger, "limit": x.limit, "stop": x.stop, "target": x.limit + RULES.target * each, "qty": qty, "value": qty * x.limit,
                                    "risk": qty * (each + x.limit * SLIP + x.stop * STOP_SLIP) + charges(qty * x.limit, qty * x.stop) if qty else 0}
        out.append(row)
    return tidy(out)


# ---------- for the Strategy page ----------
def due_in(s, day: date, closed_days: set) -> dict[int, int]:
    """Sessions from `day` to each company's next results, from the exchange calendar as last seen."""
    out = {}
    for i, on in s.execute(text("""select instrument_id, min(on_date) from exchange_notice where kind = 'results' and on_date > :d and last_seen_at >=
            (select max(started_at) from ingestion_run where name = 'notices' and status = 'succeeded') group by 1"""), {"d": day}):
        out[i] = sessions_until(day, on, closed_days)
    return out


def screen_details(s, day: date) -> dict[int, dict]:
    return {i: {"result": result, "checks": checks or []} for i, result, checks in s.execute(text("""select instrument_id, detail ->> 'result', detail -> 'checks'
        from stock_score where session_date = :d and detail is not null and version = (select max(version) from stock_score)"""), {"d": day})}


def evening(s) -> dict:
    row = s.execute(text("""select session_date date, candidates, computed_at, published_at from strategy_day
        where version = :v order by session_date desc limit 1"""), {"v": VERSION}).mappings().first()
    limits = {"capital": CAPITAL, "trade_risk": TRADE_RISK, "notional": NOTIONAL, "gross": GROSS, "positions": POSITIONS, "per_sector": PER_SECTOR}
    return {**(row or {"date": None}), "version": VERSION, "limits": limits, "rules": [{"key": k, "name": n, "need": need, "unit": unit} for k, (n, need, unit) in GATES.items()]}


def quick_trades() -> dict:
    """The finished study of 15-minute patterns. Its code is in the research folder."""
    return json.loads((Path(__file__).resolve().parents[1] / "seed" / "intraday_study.json").read_text())


def named_strategies() -> dict:
    """The finished study of EMA crossovers, mean reversion and VWAP. Its code is in the research folder."""
    return json.loads((Path(__file__).resolve().parents[1] / "seed" / "named_strategies.json").read_text())


def six_strategies() -> dict:
    """The finished study of six daily strategies and a market filter. Its code is in the research folder."""
    return json.loads((Path(__file__).resolve().parents[1] / "seed" / "six_strategies.json").read_text())


def candlesticks() -> dict:
    """The finished study of candlestick patterns. Its code is in the research folder."""
    return json.loads((Path(__file__).resolve().parents[1] / "seed" / "candles.json").read_text())


def longer_trades() -> dict:
    """The finished study of longer trades with wider stops in high-quality companies. Its code is in the research folder."""
    return json.loads((Path(__file__).resolve().parents[1] / "seed" / "longer.json").read_text())


def backtest(s, version: str = VERSION) -> dict:
    row = s.execute(text("select session_date date, report, computed_at from strategy_report where version = :v"), {"v": version}).mappings().first()
    return dict(row) if row else {"date": None}
