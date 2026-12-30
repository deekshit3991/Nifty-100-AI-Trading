"""Support levels on the weekly and daily chart, and the turn up from one on the 15-minute chart. buys.py says what is made of them.

* A support level is a price zone, at most 1.5% high, from which the price rose at least twice. Turns down in the same zone are counted too but are not needed. The level must show on both charts.
  Daily: the lowest or highest price of the 5 sessions on both sides, over the last 250 sessions. Weekly: of the 2 weeks on both sides, over the last 104 finished weeks.
  A turn counts only once the sessions or weeks after it are over, so nothing is known too early.
* It must be a fall to support: the price was 3% or more above the level in the last 20 sessions, and the last close was not below it.
  A company needs 60 sessions of history, and short special sessions are left out.
* The 15-minute chart says when. The price comes within 0.25% of the level's upper edge or into it. Then, on the same day, a green 15-minute candle closes above the level and above the high of the
  candle before it, no more than 2% above the level. A level is given up for the day once a 15-minute candle closes more than 1% below it.
* Results forbid a purchase when they come out later that day or on the next session, and in the 3 sessions after bad ones: net profit below a year before, or a share that did 2% or more worse than the
  Nifty 100 on the first session.
* A sector index is at support when, in the last 3 sessions, counting the day itself so far, it came within 0.5% of the upper edge of a level of its own or into it, after being 2% or more above it in the last
  20 sessions, and now stands between the level's lower edge and 2% above its upper edge. Where an index has no 15-minute bars, only finished days count.
* Inside one 15-minute candle the worst order is assumed: the stop before the target. A price that opens beyond the stop or target is sold at that open. Orders lose 0.05%, stops 0.1%. Zerodha's delivery
  charges are taken off. Dividends count.
"""
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from sqlalchemy import text

from . import trading as T

START, SIZE, WIDTH = date(2025, 1, 1), 100_000, .015
DAY_SIDE, DAY_BACK, WEEK_SIDE, WEEK_BACK = 5, 250, 2, 104
FELL, LOOK, NEAR, CHASE, BROKEN = .03, 20, .0025, .02, .01
QUIET, BAD_LAG = 3, .02
CLOSE = time(15, 30)
INDEX_FELL, INDEX_NEAR, INDEX_DAYS, FALLBACK = .02, .005, 3, "NIFTY 100"


@dataclass(frozen=True)
class Rules:
    stop: float
    target: float
    slip: float = 1  # smaller companies lose more on each order


# ---------- the charts ----------
@dataclass
class Level:
    low: float
    high: float
    chart: str  # "week" or "day"
    turns: list  # (first day, last day, price, "low" or "high")


@dataclass
class Chart:
    """One company. Prices before a demerger are scaled down so that the drop is not taken for a fall."""
    s: T.Stock
    bars: list  # (time in India, open, high, low, close, session number)
    releases: list = field(default_factory=list)  # (published, profit growth or None)
    index: dict = field(default_factory=dict)  # Nifty 100 closes
    scores: dict = field(default_factory=dict)  # valuation score of each evening
    sector: "Chart | None" = None  # the sector index
    quality: dict = field(default_factory=dict)  # quality score of each evening

    def __post_init__(self):
        x = self.s
        self.first, self._levels = {}, {}
        for n, b in enumerate(self.bars):
            self.first.setdefault(b[5], n)
        self.count = defaultdict(int)
        for b in self.bars:
            self.count[b[5]] += 1
        self.weeks, self.week = [], []  # [first day, last day, open, high, low, close], and the week of each session
        last = None
        for i, d in enumerate(x.dates):
            if (key := d.isocalendar()[:2]) != last:
                self.weeks.append([d, d, x.o[i], x.h[i], x.l[i], x.c[i]])
                last = key
            else:
                w = self.weeks[-1]
                w[1], w[3], w[4], w[5] = d, max(w[3], x.h[i]), min(w[4], x.l[i]), x.c[i]
            self.week.append(len(self.weeks) - 1)
        self.day_turns = turns(x.h, x.l, DAY_SIDE)
        self.week_turns = turns([w[3] for w in self.weeks], [w[4] for w in self.weeks], WEEK_SIDE)

    def levels(self, k: int) -> list[Level]:
        """Support levels known before session k."""
        if k not in self._levels:
            self._levels[k] = self._found(k)
        return self._levels[k]

    def _found(self, k: int) -> list[Level]:
        w, days, weeks = self.week[k], self.s.dates, self.weeks
        day = [(days[i], days[i], p, kind) for i, p, kind in self.day_turns if k - DAY_BACK <= i < k - DAY_SIDE]
        week = [(weeks[i][0], weeks[i][1], p, kind) for i, p, kind in self.week_turns if w - WEEK_BACK <= i < w - WEEK_SIDE]
        return [Level(g[0][2], g[-1][2], chart, sorted(g)) for chart, found in (("day", day), ("week", week)) for g in grouped(found)]


def turns(highs: list, lows: list, side: int) -> list[tuple[int, float, str]]:
    out = []
    for i in range(side, len(lows) - side):
        if lows[i] == min(lows[i - side:i + side + 1]):
            out.append((i, lows[i], "low"))
        if highs[i] == max(highs[i - side:i + side + 1]):
            out.append((i, highs[i], "high"))
    return out


def grouped(found: list) -> list[list]:
    """Turns whose prices lie within 1.5%, at least two of them upwards."""
    out: list[list] = []
    for t in sorted(found, key=lambda t: t[2]):
        if out and t[2] <= out[-1][0][2] * (1 + WIDTH):
            out[-1].append(t)
        else:
            out.append([t])
    return [g for g in out if sum(t[3] == "low" for t in g) >= 2]


def load(s, inst, scores: dict, index_name: str = FALLBACK) -> Chart | None:
    """`scores` are the company's valuation scores, `index_name` its sector index."""
    i = {"i": inst.id}
    quarter = s.execute(text("""select ts at time zone 'Asia/Kolkata', session_date, open::float8, high::float8, low::float8, close::float8 from market_bar
        where instrument_id = :i and interval = '15minute' and session_date >= :d order by ts"""), i | {"d": START}).all()
    if not quarter:
        return None
    until = quarter[-1][1]
    x = T.daily(s, inst, until)
    if len(x.dates) < 60:
        return None
    smooth = T.without_gaps(x)
    scale = [a / b for a, b in zip(smooth.c, x.c)]
    factors = s.execute(text("select distinct ex_date, price_factor::float8 from corporate_action where instrument_id = :i and price_factor is not null and ex_date <= :d"), i | {"d": until}).all()
    for ex, amount, _ in s.execute(text("select distinct ex_date, cash_amount::float8, subject from corporate_action where instrument_id = :i and cash_amount is not null and ex_date <= :d order by 1"), i | {"d": until}):
        for later, f in factors:  # a dividend paid before a split is worth less on today's shares
            amount *= f if later > ex else 1
        k = bisect_left(x.dates, ex)
        smooth.dividends.append((ex, amount * (scale[k] if k < len(scale) else 1)))
    bars = [(t, o * f, h * f, l * f, c * f, k) for t, d, o, h, l, c in quarter if (k := x.at.get(d)) is not None for f in [scale[k]]]
    index = dict(s.execute(text("select b.session_date, b.close::float8 from market_bar b join instrument i on i.id = b.instrument_id where i.symbol = 'NIFTY 100' and b.interval = 'day'")).all())
    return Chart(smooth, bars, releases(s, inst.id), index, scores, sector_chart(s, index_name, until))


_indices: dict = {}  # the same few indices serve all companies


def sector_chart(s, symbol: str, until: date) -> Chart | None:
    if (symbol, until) not in _indices:
        inst = s.execute(text("select id, symbol, name from instrument where kind = 'index' and symbol = :s"), {"s": symbol}).first()
        x = T.daily(s, inst, until) if inst else None
        if symbol != FALLBACK and (not x or not x.dates or x.dates[0] > date(2023, 2, 1)):
            return sector_chart(s, FALLBACK, until)
        if not x or not x.dates:
            return None
        bars = [(t, o, h, l, c, x.at[d]) for t, d, o, h, l, c in s.execute(text("""select ts at time zone 'Asia/Kolkata', session_date, open::float8, high::float8, low::float8, close::float8 from market_bar
            where instrument_id = :i and interval = '15minute' and session_date between :a and :d order by ts"""), {"i": inst.id, "a": START, "d": until}) if d in x.at]
        if len(_indices) > 60:
            _indices.clear()
        _indices[symbol, until] = Chart(x, bars)
    return _indices[symbol, until]


def releases(s, i: int) -> list[tuple[datetime, float | None]]:
    """When each quarter's results first came out, and the net profit against a year before from the first file that had both. Consolidated goes first."""
    found = defaultdict(dict)
    for e, basis, at, profit in s.execute(text("""select f.period_end, f.basis, f.published_at at time zone 'Asia/Kolkata', (select max(a.value)::float8 from financial_fact a where a.filing_id = f.id
            and a.metric = 'net_profit' and a.period_type = 'quarter') from financial_filing f where f.instrument_id = :i and not f.is_revision order by f.published_at"""), {"i": i}):
        found[e].setdefault(basis, (at, profit))
    out = []
    for e, files in found.items():
        at, growth = min(t for t, _ in files.values()), None
        before = next((v for q, v in found.items() if 355 <= (e - q).days <= 375), {})
        for basis in ("consolidated", "standalone"):
            now, old = files.get(basis), before.get(basis)
            if growth is None and now and old and now[1] is not None and old[1] and old[0] < now[0]:
                growth = (now[1] - old[1]) / abs(old[1])
        out.append((at, growth))
    return sorted(out, key=lambda r: r[0])


# ---------- signals ----------
@dataclass
class Signal:
    """The turn up from a level."""
    n: int  # the 15-minute candle after the green one
    k: int  # its session
    price: float  # at which that candle opened
    level: Level
    other: Level  # the same level on the other chart
    touch: int
    sign: int  # the green candle


def partner(x: Level, levels: list[Level]) -> Level | None:
    near = [z for z in levels if z.chart != x.chart and z.low <= x.high * 1.005 and x.low <= z.high * 1.005]
    return max(near, key=lambda z: min(z.high, x.high) - max(z.low, x.low), default=None)


def index_level(c: Chart, k: int, at: datetime) -> tuple[Level, Level, float] | None:
    """The support level at which the sector index stands at this time, if it does."""
    x = c.sector
    j = x.s.at.get(c.s.dates[k]) if x else None
    if j is None or j < 60:
        return None
    today = [b for b in x.bars[x.first[j]:x.first[j] + x.count[j]] if b[0] < at] if j in x.first else []  # candles that were over
    lowest, now = min([*x.s.l[j - INDEX_DAYS + 1:j], *(b[3] for b in today)]), today[-1][4] if today else x.s.c[j - 1]
    levels, peak = x.levels(j), max(x.s.h[j - LOOK:j])
    good = [(z, p) for z in levels if peak >= z.high * (1 + INDEX_FELL) and lowest <= z.high * (1 + INDEX_NEAR) and z.low <= now <= z.high * (1 + CHASE) and (p := partner(z, levels))]
    if not good:
        return None
    z, p = max(good, key=lambda g: (g[0].high, g[0].chart))
    return z, p, now


def results_near(c: Chart, k: int, at: datetime) -> str | None:
    """Why results forbid a purchase at this time, if they do."""
    dates = c.s.dates
    for out, growth in c.releases:
        when = f"{out.day} {out:%b %Y}"
        if out > at:
            following = dates[k + 1] if k + 1 < len(dates) else dates[k] + timedelta(days=1)
            if out.date() <= following:
                return f"Results were due {'the same day' if out.date() == dates[k] else 'before the end of the next session'} ({when})"
            continue
        f = bisect_left(dates, out.date() if out.time() < CLOSE else out.date() + timedelta(days=1))  # the first session that could trade on them
        if not f <= k < f + QUIET:
            continue
        if growth is not None and growth < 0:
            return f"Results of {when} were bad: profit fell {-growth * 100:.0f}% on the year"
        if k > f > 0 and (a := c.index.get(dates[f - 1])) and (b := c.index.get(dates[f])):
            lag = c.s.c[f] / c.s.c[f - 1] - b / a
            if lag <= -BAD_LAG:
                return f"Results of {when} were taken badly: the share did {-lag * 100:.1f} points worse than the Nifty 100"
    return None


def scan(c: Chart, since: date | None = None) -> list[Signal]:
    """The first turn up of each session."""
    x, out = c.s, []
    for k in range(bisect_left(x.dates, since or START), len(x.dates)):
        if k < 60 or k not in c.first or c.count[k] < 20:  # special short sessions are left out
            continue
        levels, peak, before = c.levels(k), max(x.h[k - LOOK:k]), x.c[k - 1]
        waiting = [z for z in levels if before >= z.low and peak >= z.high * (1 + FELL) and partner(z, levels)]
        waiting.sort(key=lambda z: (-z.high, z.chart))
        touched: dict[int, int] = {}
        a, found = c.first[k], None
        for n in range(a, a + c.count[k] - 1):  # after the last candle nothing can be bought that day
            _, o, _, l, close, _ = c.bars[n]
            for j, z in enumerate(waiting):
                if touched.get(j) == -1:
                    continue
                if j not in touched and l <= z.high * (1 + NEAR):
                    touched[j] = n
                if j in touched and close < z.low * (1 - BROKEN):
                    touched[j] = -1
                elif j in touched and close > z.high and close > o and n and close > c.bars[n - 1][2] and close <= z.high * (1 + CHASE):
                    found = Signal(n + 1, k, c.bars[n + 1][1], z, partner(z, levels), touched[j], n)
                    break
            if found:
                out.append(found)
                break
    return out


# ---------- one trade ----------
@dataclass
class Trade:
    n: int
    k: int
    entry: float
    stop: float
    target: float
    end: int = -1  # 15-minute candle of the sale
    exit: float = 0.0
    how: str = "open"  # target, stop or open
    gap: bool = False
    qty: int = 0
    pct: float = 0.0
    before: float = 0.0
    profit: float = 0.0
    costs: float = 0.0
    dividends: float = 0.0


def follow(c: Chart, n: int, entry: float, r: Rules) -> Trade:
    """What a stop and a target make of a purchase at the open of candle n. An open trade counts at the last price."""
    bars, x = c.bars, c.s
    t = Trade(n, bars[n][5], entry, entry * (1 - r.stop), entry * (1 + r.target))
    for j in range(n, len(bars)):
        _, o, h, l, _, _ = bars[j]
        if l <= t.stop:
            t.end, t.exit, t.gap, t.how = j, min(o, t.stop), o < t.stop, "stop"
            break
        if h >= t.target:
            t.end, t.exit, t.gap, t.how = j, max(o, t.target), o > t.target, "target"
            break
    else:
        t.end, t.exit = len(bars) - 1, x.c[bars[-1][5]]
    buy, sell = entry * (1 + T.SLIP * r.slip), t.exit * (1 - (T.STOP_SLIP if t.how == "stop" else T.SLIP) * r.slip)
    t.qty = max(1, int(SIZE // buy))
    paid, got = t.qty * buy, t.qty * sell
    t.dividends = t.qty * sum(a for d, a in x.dividends if x.dates[t.k] < d <= x.dates[bars[t.end][5]])
    t.costs = T.charges(paid, got) + t.qty * (buy - entry + t.exit - sell)
    t.profit = got + t.dividends - paid - T.charges(paid, got)
    t.pct, t.before = 100 * t.profit / paid, 100 * (t.exit + t.dividends / t.qty - entry) / entry
    return t


# ---------- in words ----------
rupees = lambda v: f"₹{v + 1e-9:,.2f}"
said = lambda d: f"{d.day} {d:%b %Y}"
times = lambda n: {1: "once", 2: "twice"}.get(n, f"{n} times")
