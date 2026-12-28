"""Paper tracking: two ideas followed with pretend money from 29 December 2026. No orders are placed.

The rules below were fixed on 29 December 2026, before the first session, and must not change while they are tracked. A changed
rule is a new idea: give it a new VERSION and a new start. Both ideas came from past data that had been looked at many times,
so only what happens from here on counts.

* "quality": every company with a quality score of 70 or more and a valuation score of 55 or more, in equal amounts. Reviewed at
  the first open of each month, from the scores of the evening before. A company is sold only when it no longer qualifies.
  One that has grown to more than a quarter above its equal share is cut back; spare money goes to those below theirs.
* "breakouts": a company with a quality score of 70 or more closes above its last 20 days' highs, above its 50-day average, which
  is above its 200-day average, on 1.5 times its usual volume. Bought at the next open, best quality first, up to 10 places of a
  tenth each. Sold at the open after 20 sessions, or at a stop 4 ATR below the purchase.
* "all": every company in the index, run like "quality". This is what both ideas have to beat.

Decisions are made in the evening and stored. They can change until the next session opens and never after that. One made later,
because the PC was off, is marked late; it still uses only what was known that evening. Results are worked out again each evening
from the stored decisions and today's prices, so splits, dividends and corrected closes come out right.
Parts of shares are allowed, so that the result shows the rule and not the size of the account.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from math import sqrt
from statistics import fmean, stdev

from sqlalchemy import text

from . import strategy as Q
from .regime import is_session
from .study import BUY, SELL, Panel

VERSION, BEGIN = "paper-1", date(2026, 12, 28)  # BEGIN: the first evening with a decision
CAPITAL, QUALITY, FAIR = Q.CAPITAL, 70, 55
SPREAD, PLACES, HOLD, STOP = 0.25, 10, 20, 4.0
NAMES = {"quality": "High quality at a fair price", "breakouts": "Breakouts in high-quality companies", "all": "All Nifty 100 companies, held equally", "index": "Nifty 100"}
MONTHS, TRADES, SURE = 12, 100, 2.0  # each idea is judged once, after this many full months or closed trades


# ---------- prices ----------
class Prices(Panel):
    """Adds a price line without demerger gaps, for signals and stops, and looks up the last known value of a holding."""

    def __init__(self, m: Q.Market):
        m.stocks = [s for s in m.stocks if s.dates]
        super().__init__(m, {})
        self.smooth = {s.id: without_gaps(s) for s in m.stocks}
        self.names = {s.id: s for s in m.stocks}

    def at_open(self, i: int, t: int) -> float | None:
        return self.open[i][t]

    def last(self, i: int, t: int) -> float:
        """The latest close up to session t."""
        while self.close[i][t] is None:
            t -= 1
        return self.close[i][t]

    def share(self, i: int, t: int, price: float) -> float:
        """A price of that day on the scale that includes dividends."""
        k = self.raw[i][t]
        return self.close[i][t] * price / self.smooth[i].c[k]


def without_gaps(s: Q.Stock) -> Q.Stock:
    """The same company with prices before a demerger scaled down, so that the drop is not taken for a loss."""
    if not s.demergers:
        return s
    o, h, l, c = (list(x) for x in (s.o, s.h, s.l, s.c))
    for d, _ in s.demergers:
        k = s.at.get(d)
        if k:
            f = o[k] / c[k - 1]
            for x in (o, h, l, c):
                x[:k] = [v * f for v in x[:k]]
    return Q.Stock(s.id, s.symbol, s.name, s.industry, s.dates, o, h, l, c, s.v).prepare()


def breakout(s: Q.Stock, k: int) -> bool:
    if k < 200:
        return False
    return s.c[k] > s.average(k, 50) > s.average(k, 200) and s.c[k] > max(s.h[k - 20:k]) and s.v[k] > 1.5 * s.usual_volume(k)


# ---------- money ----------
@dataclass
class Lot:
    units: float
    paid: float  # everything put in, with costs
    since: date
    at: int  # session of the purchase
    got: float = 0.0  # taken out along the way
    entry: float = 0.0
    stop: float = 0.0
    quality: float | None = None


@dataclass
class Book:
    cash: float = CAPITAL
    held: dict[int, Lot] = field(default_factory=dict)
    closed: list[dict] = field(default_factory=list)
    costs: float = 0.0
    missed: list[dict] = field(default_factory=list)

    def value(self, p: Prices, t: int) -> float:
        return self.cash + sum(x.units * p.last(i, t) for i, x in self.held.items())

    def buy(self, p: Prices, i: int, t: int, money: float):
        price = p.at_open(i, t)
        x = self.held.setdefault(i, Lot(0.0, 0.0, p.days[t], t))
        x.units += money / (1 + BUY) / price
        x.paid += money
        self.cash -= money
        self.costs += money - money / (1 + BUY)

    def sell(self, p: Prices, i: int, t: int, price: float, how: str = "", units: float | None = None, opened: bool = True, market=()):
        x = self.held[i]
        gross = (units or x.units) * price
        cost = gross * SELL + Q.DP
        self.cash += gross - cost
        self.costs += cost
        x.got += gross - cost
        if units:
            x.units -= units
            return
        del self.held[i]
        done = {"id": i, "since": x.since, "until": p.days[t], "sessions": t - x.at, "paid": x.paid, "got": x.got, "result": (x.got / x.paid - 1) * 100, "how": how}
        if market:
            others = [(p.open if opened else p.close)[j][t] / p.open[j][x.at] - 1 for j in market if p.open[j][x.at] and (p.open if opened else p.close)[j][t]]
            done["lead"] = done["result"] - fmean(others) * 100
        self.closed.append(done)


def review(b: Book, p: Prices, t: int, wanted: list[int]):
    """Hold the wanted companies in about equal amounts from this open."""
    here = lambda i: p.at_open(i, t) or p.last(i, t - 1)
    for i in [i for i in b.held if i not in wanted]:
        b.sell(p, i, t, here(i), "review")
    wanted = [i for i in wanted if i in b.held or p.at_open(i, t)]
    if not wanted:
        return
    each = (b.cash + sum(x.units * here(i) for i, x in b.held.items())) / len(wanted)
    for i, x in list(b.held.items()):
        if (over := x.units * here(i) - each) > SPREAD * each:
            b.sell(p, i, t, here(i), units=over / here(i))
    short = {i: gap for i in wanted if p.at_open(i, t) and (gap := each - (b.held[i].units * here(i) if i in b.held else 0)) > 0}
    share = min(1.0, b.cash / sum(short.values())) if short else 0
    for i, gap in short.items():
        b.buy(p, i, t, gap * share)


def trade(b: Book, p: Prices, t: int, orders: list[dict], market: list[int]):
    """One session of the breakouts: sales at the open, purchases, then stops."""
    for i in [i for i, x in b.held.items() if t - x.at >= HOLD and p.at_open(i, t)]:
        b.sell(p, i, t, p.at_open(i, t), "time", market=market)
    whole = b.value(p, t - 1)
    for d in orders:
        i, money = d["id"], min(whole / PLACES, b.cash)
        if i in b.held or not p.at_open(i, t) or money < whole / PLACES / 2 or len(b.held) >= PLACES:
            b.missed.append({"id": i, "date": p.days[t], "why": "No trading" if not p.at_open(i, t) else "No free place"})
            continue
        b.buy(p, i, t, money)
        s, k, x = p.smooth[i], p.raw[i][t], b.held[i]
        x.entry, x.quality = s.o[k], d["quality"]
        x.stop = s.o[k] - STOP * d["atr"] * s.c[k - 1]
    for i, x in list(b.held.items()):
        k = p.raw[i][t]
        if k is None or p.smooth[i].l[k] > x.stop:
            continue
        opened = t > x.at and p.smooth[i].o[k] <= x.stop
        b.sell(p, i, t, p.share(i, t, p.smooth[i].o[k] if opened else x.stop), "stop", opened=opened, market=market)


# ---------- the evening's decision ----------
def decide(p: Prices, t: int, b: Book, lists: list[tuple[date, set[int]]]) -> dict | None:
    """What each portfolio will do at the next open. None if the companies have not been scored yet.
    `lists` holds the index's companies from each date on; the newest one known that evening is used."""
    day = p.days[t]
    members = next((x for d, x in reversed(lists) if d <= day), lists[0][1])
    here = sorted(i for i in members if i in p.raw and p.raw[i][t] is not None)
    score = {i: p.m.scores.get((day, i), (None, None)) for i in here}
    if sum(q is not None for q, _ in score.values()) < Q.ENOUGH_SCORED:
        return None
    signals = []
    for i in here:
        s, k, q = p.smooth[i], p.raw[i][t], score[i][0]
        if q is not None and q >= QUALITY and breakout(s, k) and not breakout(s, k - 1):
            signals.append({"id": i, "quality": q, "atr": s.atr[k] / s.c[k]})
    signals.sort(key=lambda d: (-d["quality"], p.names[d["id"]].symbol))
    staying = [i for i, x in b.held.items() if t + 1 - x.at < HOLD]
    free = [d for d in signals if d["id"] not in staying]
    places = PLACES - len(staying)
    return {"all": here, "fair": [i for i in here if None not in score[i] and score[i][0] >= QUALITY and score[i][1] >= FAIR],
            "buy": free[:places], "passed": [d["id"] for d in free[places:]]}


@dataclass
class Result:
    books: dict[str, Book]
    line: list[dict]
    reviews: list[date]
    due: bool


def play(p: Prices, start: int, decisions: dict[date, dict], choose=None) -> Result:
    """Follow the stored decisions from the evening of session `start`. `choose(t, book)` fills in evenings that have none."""
    books, line, reviews, due = {k: Book() for k in ("quality", "breakouts", "all")}, [], [], True
    for t in range(start, len(p.days)):
        day = p.days[t]
        if t > start:
            d = decisions.get(p.days[t - 1])
            due = due or day.month != p.days[t - 1].month
            if due and d:
                review(books["quality"], p, t, d["fair"])
                review(books["all"], p, t, d["all"])
                reviews.append(day)
                due = False
            trade(books["breakouts"], p, t, d["buy"] if d else [], d["all"] if d else list(p.names))
            line.append({"date": day, **{k: b.value(p, t) for k, b in books.items()}, "index": CAPITAL * p.m.index[day][1] / p.m.index[p.days[start + 1]][0]})
        if choose and not decisions.get(day):
            decisions[day] = choose(t, books["breakouts"])
    return Result(books, line, reviews, due)


# ---------- what it says so far ----------
def verdict(gaps: list[float], enough: bool) -> dict:
    """Early until there is enough; then ahead or behind only if luck alone is an unlikely reason. Later results do not change it."""
    t = fmean(gaps) / stdev(gaps) * sqrt(len(gaps)) if len(gaps) > 2 and stdev(gaps) else None
    if not enough or t is None:
        return {"verdict": "early", "t": t}
    return {"verdict": "ahead" if t >= SURE else "behind" if t <= -SURE else "unclear", "t": t}


def monthly(line: list[dict], key: str) -> list[float]:
    """Return less that of all companies, for each full calendar month."""
    ends, out = {}, []
    for x in line:
        ends[(x["date"].year, x["date"].month)] = x
    months = list(ends.values())
    for a, b in zip(months, months[1:-1]):  # the first part-month sets the start; the last may not be over
        out.append((b[key] / a[key] - b["all"] / a["all"]) * 100)
    return out


def session_after(day: date, closed: set[date]) -> date:
    day += timedelta(days=1)
    while not is_session(day, closed):
        day += timedelta(days=1)
    return day


def report(p: Prices, start: int, r: Result, decisions: dict[date, dict], closed: set[date]) -> dict:
    t, day = len(p.days) - 1, p.days[-1]
    now, following = decisions.get(day), session_after(day, closed)
    name = lambda i: {"id": i, "symbol": p.names[i].symbol, "name": p.names[i].name}
    score = lambda i: dict(zip(("quality", "valuation"), p.m.scores.get((day, i), (None, None))))
    last = r.line[-1] if r.line else {"date": day, **dict.fromkeys(("quality", "breakouts", "all", "index"), CAPITAL)}
    out = {"version": VERSION, "date": day, "start": session_after(p.days[start], closed) if t == start else p.days[start + 1], "capital": CAPITAL, "names": NAMES, "line": r.line, "next": following,
           "rules": {"quality": QUALITY, "fair": FAIR, "spread": SPREAD * 100, "places": PLACES, "hold": HOLD, "stop": STOP, "months": MONTHS, "trades": TRADES}, "portfolios": {}}
    review_day = following
    if not (r.due or following.month != day.month):
        while review_day.month == following.month:
            review_day = session_after(review_day, closed)
    out["review"] = {"next": review_day, "last": r.reviews[-1] if r.reviews else None}
    for k, b in r.books.items():
        value = last[k]
        out["portfolios"][k] = {"value": value, "return": (value / CAPITAL - 1) * 100, "lead": (value - last["all"]) / CAPITAL * 100, "lead_index": (value - last["index"]) / CAPITAL * 100, "fall": Q.drawdown([CAPITAL] + [x[k] for x in r.line]),
                                "cash": b.cash, "costs": b.costs, "holdings": len(b.held)}
    fair, held = set(now["fair"]) if now else None, r.books["quality"].held
    q = out["portfolios"]["quality"]
    gaps = monthly(r.line, "quality")
    q |= verdict(gaps[:MONTHS], len(gaps) >= MONTHS) | {"done": len(gaps), "of": MONTHS}
    q["companies"] = sorted(({**name(i), **score(i), "since": x.since, "value": x.units * p.last(i, t), "result": ((x.units * p.last(i, t) + x.got) / x.paid - 1) * 100, "leaving": fair is not None and i not in fair}
                             for i, x in held.items()), key=lambda x: -x["result"])
    q["joining"] = [{**name(i), **score(i)} for i in sorted(fair - held.keys(), key=lambda i: p.names[i].symbol)] if fair is not None else []
    q["closed"] = [{**name(x["id"]), **x} for x in reversed(r.books["quality"].closed)][:100]
    b, w = r.books["breakouts"], out["portfolios"]["breakouts"]
    by_month = {}
    for x in b.closed[:TRADES]:
        by_month.setdefault((x["since"].year, x["since"].month), []).append(x["lead"])
    w |= verdict([fmean(v) for v in by_month.values()], len(b.closed) >= TRADES) | {"done": len(b.closed), "of": TRADES}
    w["companies"] = [{**name(i), "quality": x.quality, "since": x.since, "entry": x.entry, "stop": x.stop, "close": p.smooth[i].c[p.raw[i][t]] if p.raw[i][t] is not None else None, "sessions": t - x.at + 1,
                       "value": x.units * p.last(i, t), "result": (x.units * p.last(i, t) / x.paid - 1) * 100, "leaving": t + 1 - x.at >= HOLD} for i, x in b.held.items()]
    w["buying"] = [{**name(d["id"]), "quality": d["quality"], "stop_below": STOP * d["atr"] * 100} for d in now["buy"]] if now else []
    w["passed"] = [name(i) for i in now["passed"]] if now else []
    w["closed"] = [{**name(x["id"]), **x} for x in reversed(b.closed)][:200]
    w["missed"] = [{**name(x["id"]), **x} for x in b.missed]
    if b.closed:
        w |= {"won": 100 * fmean(x["result"] > 0 for x in b.closed), "average": fmean(x["result"] for x in b.closed), "average_lead": fmean(x["lead"] for x in b.closed)}
    out["held"] = sorted({i for x in r.books.values() for i in x.held} | set(now["all"] if now else ()))  # may be bought at the next open
    return out


# ---------- loading ----------
def index_lists(s) -> list[tuple[date, set[int]]]:
    rows = s.execute(text("""select s.snapshot_date, array_agg(m.instrument_id) from universe_snapshot s join universe_member m on m.snapshot_id = s.id
        group by s.id order by s.snapshot_date, s.id""")).all()
    return [(d, set(ids)) for d, ids in rows]


def held(s) -> list[int]:
    """Companies held on paper, including any that have left the index. Their prices are still needed."""
    return s.scalar(text("select report -> 'held' from strategy_report where version = :v"), {"v": VERSION}) or []


def overview(s) -> dict:
    row = s.execute(text("select report, computed_at from strategy_report where version = :v"), {"v": VERSION}).mappings().first()
    if not row:
        return {"date": None, "rules": None}
    evenings = [dict(x) for x in s.execute(text("""select session_date date, decided_at, on_time, jsonb_array_length(decision -> 'fair') fair, decision -> 'buy' buy, first_values
        from paper_day where version = :v order by session_date desc limit 250"""), {"v": VERSION}).mappings()]
    symbols = dict(s.execute(text("select id, symbol from instrument where kind = 'stock'")).all())
    for x in evenings:
        x["buy"] = [symbols.get(d["id"]) for d in x["buy"]]
    return {**row["report"], "computed_at": row["computed_at"], "evenings": evenings}
