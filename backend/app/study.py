"""Which measures have come before better returns? A study with its plan fixed before any result was seen.

PLAN (written 28 December 2026)
* Learning period: signals from January 2024 to the end of 2025. Final check: 2026, looked at once, after the learning
  results are final. (The QCR-01 backtest had already been seen for 2026; none of the measures below had.)
* Each evening every company is ranked on each measure. The test is whether that ranking agrees with the ranking of
  returns over the next 20 sessions, from the next open. 5 and 60 sessions are shown but decide nothing.
* A measure passes if it agrees in the expected direction, with t of 2 or more allowing for overlapping days, and in both
  2024 and 2025. With 15 measures, about one in three such studies would pass one by luck alone.
* Portfolios are fixed too: the 15 best companies in equal amounts, looked at monthly, each kept until it leaves the best
  30, bought at the open after the month ends, with full charges and slippage. They are compared with holding all the companies equally,
  which has the same bias from using today's list, and with random portfolios that trade as often.
* A portfolio passes if it beats holding all companies in 2024, 2025 and 2026, and at least 95% of random portfolios.
"""
import random
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date
from math import log, sqrt
from statistics import fmean, median, pstdev

from sqlalchemy import text

from . import strategy as Q
from .screen import known_from

LEARN, CHECK = date(2024, 1, 1), date(2026, 1, 1)
AHEAD, SHOWN = 20, (5, 20, 60)
YEAR, MONTH, HALF = 252, 21, 126
TOP, KEEP, FRESH = 15, 30, 60  # FRESH: sessions a results-day move stays in use
FEWEST = 30  # companies needed to rank a day

MEASURES = {  # higher is expected to be better
    "momentum": ("Price strength over 6 and 12 months", "Leaves out the latest month and divides by how much the price swings"),
    "high": ("Closeness to the 12-month high", "Close divided by the highest price of a year"),
    "industry": ("Strength of its industry", "Average 6-month return of its industry, leaving out the latest month"),
    "fell5": ("Fell over the last 5 sessions", "The larger the fall, the higher the rank"),
    "fell20": ("Fell over the last 20 sessions", "The larger the fall, the higher the rank"),
    "dip": ("Size of fall while in a long-term rise", "Fall from the 20-session high in ATR, only above the 200-day average"),
    "calm": ("Small price swings", "The less the price moved day to day over 6 months, the higher the rank"),
    "busy": ("Rising interest", "Value traded over 20 sessions against 120 sessions"),
    "quality": ("Quality score", "From the stock screen"),
    "valuation": ("Valuation score", "From the stock screen; higher means cheaper"),
    "growth": ("Profit growth", "Latest quarter's profit against the same quarter a year before"),
    "reaction": ("Price reaction to results", "Move against the Nifty 100 around the latest results, for 60 sessions"),
    "foreign": ("Foreign investors buying", "Change in their holding since the quarter before"),
    "oi": ("Open interest rising with the price", "20-session change in futures open interest, reversed if the price fell against the index"),
    "premium": ("Futures above the share price", "Nearest futures price against the share price"),
}
PORTFOLIOS = {
    "momentum": ("Price strength", ("momentum",)), "calm": ("Small price swings", ("calm",)), "both": ("Price strength and small swings", ("momentum", "calm")),
    "screen": ("Quality and valuation", ("quality", "valuation")), "results": ("Good results, well received", ("reaction", "growth")),
}


class Panel:
    """Every series lined up on the market's sessions. Prices include dividends, and leave out the overnight gap of a demerger."""

    def __init__(self, m: Q.Market, facts: dict):
        self.m, self.days, self.stocks, self.facts = m, m.sessions, m.stocks, facts
        n = len(self.days)
        self.close, self.open, self.first, self.raw = {}, {}, {}, {}
        for s in m.stocks:
            close, opened, raw, last, adjust = [None] * n, [None] * n, [None] * n, None, 1.0
            parted = {d for d, _ in s.demergers}
            for k, d in enumerate(s.dates):
                at = m.number.get(d)
                if at is None:
                    continue
                if last:
                    if d in parted:
                        adjust *= last / s.o[k]
                    dividend = sum(a for x, a in s.dividends if s.dates[k - 1] < x <= d)  # there can be two on one day
                    adjust *= (1 + dividend / s.c[k])
                close[at], opened[at], raw[at], last = s.c[k] * adjust, s.o[k] * adjust, k, s.c[k]
            self.close[s.id], self.open[s.id], self.raw[s.id] = close, opened, raw
            self.first[s.id] = m.number[s.dates[0]]
        self.index = [m.index[d][1] for d in self.days]

    def move(self, i: int, a: int, b: int) -> float | None:
        c = self.close[i]
        return c[b] / c[a] - 1 if a >= 0 and c[a] and c[b] else None

    def ahead(self, i: int, t: int, h: int) -> float | None:
        """Return from the next open to the open h sessions later."""
        o = self.open[i]
        return o[t + 1 + h] / o[t + 1] - 1 if t + 1 + h < len(o) and o[t + 1] and o[t + 1 + h] else None

    def swing(self, i: int, t: int, n: int) -> float | None:
        c = [x for x in self.close[i][max(0, t - n):t + 1] if x]
        return pstdev([log(b / a) for a, b in zip(c, c[1:])]) if t >= n and len(c) >= 0.95 * n else None

    def measures(self, t: int) -> dict[str, dict[int, float]]:
        """All measures on the evening of session t, from what was known then."""
        out, day, f = {k: {} for k in MEASURES}, self.days[t], self.facts
        half, year = {}, {}
        for s in self.stocks:
            i, k = s.id, self.raw[s.id][t]
            if k is None or t - self.first[i] < YEAR:
                continue
            sd = self.swing(i, t, YEAR)
            half[i], year[i] = self.move(i, t - HALF, t - MONTH), self.move(i, t - YEAR, t - MONTH)
            if sd and half[i] is not None and year[i] is not None:
                out["momentum"][i] = (half[i] / sqrt(HALF - MONTH) + year[i] / sqrt(YEAR - MONTH)) / sd
            out["high"][i] = self.close[i][t] / max(x for x in self.close[i][t - YEAR:t + 1] if x)
            for key, n in (("fell5", 5), ("fell20", 20)):
                if (x := self.move(i, t - n, t)) is not None:
                    out[key][i] = -x
            if s.c[k] > s.average(k, 200):
                high = max(s.h[k - 19:k + 1])
                out["dip"][i] = (high - s.c[k]) / s.atr[k]
            if sd6 := self.swing(i, t, HALF):
                out["calm"][i] = -sd6
            value = [s.c[j] * s.v[j] for j in range(k - 119, k + 1)]
            out["busy"][i] = fmean(value[-20:]) / fmean(value)
            q, v = self.m.scores.get((day, i), (None, None))
            if q is not None:
                out["quality"][i] = q
            if v is not None:
                out["valuation"][i] = v
            for key, rows in (("growth", f["growth"]), ("foreign", f["foreign"])):
                got = rows.get(i, [])
                n = bisect_right([d for d, _ in got], day)
                if n and (day - got[n - 1][0]).days <= 120:
                    out[key][i] = got[n - 1][1]
            got = f["results"].get(i, [])
            n = bisect_right([d for d, _ in got], day) - 1
            while n >= 0:  # the latest results whose first two sessions are over
                a = got[n][1]
                if a >= 0 and a + 2 <= t:
                    if t - a <= FRESH and (x := self.move(i, a, a + 2)) is not None:
                        out["reaction"][i] = x - (self.index[a + 2] / self.index[a] - 1)
                    break
                n -= 1
            oi = f["oi"].get(i, {})
            now, then, x = oi.get(day), oi.get(self.days[t - 20]), self.move(i, t - 20, t)
            if now and then and x is not None:
                against = x - (self.index[t] / self.index[t - 20] - 1)
                out["oi"][i] = (now / then - 1) * (1 if against > 0 else -1)
            if near := f["near"].get(i, {}).get(day):
                out["premium"][i] = near / s.c[k] - 1
        groups = defaultdict(list)
        for s in self.stocks:
            if half.get(s.id) is not None:
                groups[s.industry].append((s.id, half[s.id]))
        for rows in groups.values():
            if len(rows) >= 3:
                for i, _ in rows:
                    out["industry"][i] = fmean(x for _, x in rows)
        return out


def ranks(values: dict[int, float]) -> dict[int, float]:
    """0 for the lowest to 1 for the highest; equal values share their middle."""
    order, out, a = sorted(values, key=values.get), {}, 0
    while a < len(order):
        b = a
        while b + 1 < len(order) and values[order[b + 1]] == values[order[a]]:
            b += 1
        for k in range(a, b + 1):
            out[order[k]] = (a + b) / 2 / max(1, len(order) - 1)
        a = b + 1
    return out


def agreement(a: dict, b: dict) -> float | None:
    """Rank correlation over the companies that have both."""
    both = [i for i in a if i in b]
    if len(both) < FEWEST:
        return None
    x, y = ranks({i: a[i] for i in both}), ranks({i: b[i] for i in both})
    mx, my = fmean(x.values()), fmean(y.values())
    top = sum((x[i] - mx) * (y[i] - my) for i in both)
    low = sqrt(sum((v - mx) ** 2 for v in x.values()) * sum((v - my) ** 2 for v in y.values()))
    return top / low if low else None


def t_value(x: list[float], lag: int) -> float | None:
    """How many standard errors the average is from zero, allowing for overlap (Newey-West)."""
    n = len(x)
    if n < 3 * lag:
        return None
    m = fmean(x)
    e = [v - m for v in x]
    var = sum(v * v for v in e) / n + 2 * sum((1 - k / (lag + 1)) * sum(e[j] * e[j - k] for j in range(k, n)) / n for k in range(1, lag + 1))
    return m / sqrt(var / n) if var > 0 else None


def daily(p: Panel, start: date, end: date) -> dict:
    """measure -> horizon -> [(day, agreement, best fifth less average)], plus the larger half of companies at 20 sessions.
    A day counts only if its whole horizon ends before `end`."""
    out = {k: {h: [] for h in (*SHOWN, "large")} for k in MEASURES}
    stop = bisect_left(p.days, end)
    for t in range(max(YEAR, bisect_left(p.days, start)), stop):
        horizons = [h for h in SHOWN if t + 1 + h < stop]
        if not horizons:
            break
        got = p.measures(t)
        size = {s.id: median(s.c[j] * s.v[j] for j in range(k - 119, k + 1)) for s in p.stocks if (k := p.raw[s.id][t]) is not None and k >= 119}
        middle = median(size.values())
        for h in horizons:
            later = {s.id: x for s in p.stocks if (x := p.ahead(s.id, t, h)) is not None}
            for key, values in got.items():
                have = {i: v for i, v in values.items() if i in later}
                ic = agreement(have, later)
                if ic is None:
                    continue
                best = sorted(have, key=have.get)[-max(1, len(have) // 5):]
                out[key][h].append((p.days[t], ic, fmean(later[i] for i in best) - fmean(later[i] for i in have)))
                if h == AHEAD:
                    big = {i: v for i, v in have.items() if size.get(i, 0) >= middle}
                    a, b = ranks(big), ranks({i: later[i] for i in big})
                    if len(big) >= 20 and len(set(a.values())) > 1:
                        ma, mb = fmean(a.values()), fmean(b.values())
                        out[key]["large"].append((p.days[t], sum((a[i] - ma) * (b[i] - mb) for i in big) / sqrt(sum((v - ma) ** 2 for v in a.values()) * sum((v - mb) ** 2 for v in b.values())), 0))
    return out


def judge(series: dict) -> dict:
    out = {}
    for key, by in series.items():
        row = {"name": MEASURES[key][0]}
        for h, rows in by.items():
            x = [r[1] for r in rows]
            row[str(h)] = {"days": len(x), "agreement": fmean(x), "t": t_value(x, h if isinstance(h, int) else AHEAD), "best_fifth": fmean(r[2] for r in rows) * 100} if x else None
        years = defaultdict(list)
        for d, ic, _ in by[AHEAD]:
            years[d.year].append(ic)
        row["years"] = {y: fmean(v) for y, v in sorted(years.items())}
        main = row[str(AHEAD)]
        row["passes"] = bool(main and main["t"] and main["t"] >= 2 and len(row["years"]) == 2 and all(v > 0 for v in row["years"].values()))
        out[key] = row
    return out


# ---------- portfolios ----------
BUY = Q.STT + Q.STAMP + (Q.EXCHANGE + Q.SEBI) * (1 + Q.GST) + Q.SLIP
SELL = Q.STT + (Q.EXCHANGE + Q.SEBI) * (1 + Q.GST) + Q.SLIP


def months(p: Panel, start: date) -> list[int]:
    """The first session of each month: orders go in at its open, from the evening before."""
    return [t for t in range(YEAR + 1, len(p.days)) if p.days[t].month != p.days[t - 1].month and p.days[t] >= start]


def combined(got: dict, keys) -> dict[int, float]:
    each = [ranks(got[k]) for k in keys]
    return {i: fmean(r[i] for r in each) for i in each[0] if all(i in r for r in each)}


def choose(p: Panel, at: list[int], keys, seen: dict) -> list[set | None]:
    """The companies held from each month's open."""
    held, out = set(), []
    for t in at:
        order = combined(seen[t - 1], keys)
        order = sorted((i for i in order if p.open[i][t]), key=order.get, reverse=True)
        if len(order) < FEWEST:
            held, _ = set(), out.append(None)
            continue
        keep = held & set(order[:KEEP])
        held = keep | set([i for i in order if i not in keep][:TOP - len(keep)])
        out.append(held)
    return out


def follow(p: Panel, at: list[int], picks: list[set | None], capital: float = Q.CAPITAL, path: bool = False, costs: bool = True):
    """Growth of the money month by month, in equal amounts, after costs. `path` adds the daily values."""
    value, held, growth, line, traded = capital, {}, [], [], 0.0
    for n, t in enumerate(at):
        end = at[n + 1] if n + 1 < len(at) else None
        before, want = value, {i: value / len(picks[n]) for i in picks[n]} if picks[n] else {}
        for i in held.keys() | want.keys():
            gap = want.get(i, 0) - held.get(i, 0)
            traded += abs(gap)
            if costs:
                value -= gap * BUY if gap > 0 else -gap * SELL + (Q.DP if gap < 0 else 0)
        share = value / before
        want = {i: x * share for i, x in want.items()}
        idle = 0 if want else value

        def worth(i, x, k, opened):
            series = p.open[i] if opened else p.close[i]
            while series[k] is None:
                k -= 1
            return x * series[k] / p.open[i][t]
        if path:
            for k in range(t, end or len(p.days)):
                line.append((p.days[k], idle + sum(worth(i, x, k, False) for i, x in want.items())))
        held = {i: worth(i, x, end if end else len(p.days) - 1, bool(end)) for i, x in want.items()}
        value = idle + sum(held.values())
        growth.append(value / before - 1)
    return growth, line, traded / 2 / capital


def compound(x) -> float:
    out = 1.0
    for v in x:
        out *= 1 + v
    return (out - 1) * 100


def tested(p: Panel, at: list[int], picks, everyone, seed: int = 5) -> dict:
    """One portfolio against holding all companies and against random ones, by calendar year."""
    first = next((n for n, x in enumerate(picks) if x), None)
    if first is None:
        return {}
    at, picks, everyone = at[first:], picks[first:], everyone[first:]
    mine, line, turn = follow(p, at, picks, path=True)
    base, base_line, _ = follow(p, at, everyone, path=True)
    years = defaultdict(list)
    for n, t in enumerate(at):
        years[p.days[t].year].append(n)
    gap = [a - b for a, b in zip(mine, base)]
    swaps, rng, beaten, tries = [len(b - a) for a, b in zip(picks, picks[1:]) if a and b], random.Random(seed), 0, 500
    for _ in range(tries):
        held, out = set(rng.sample(sorted(everyone[0]), TOP)), []
        for n in range(len(at)):
            pool = [i for i in sorted(everyone[n]) if i not in held]
            held = {i for i in held if i in everyone[n]}
            swap = swaps[n - 1] if n and n - 1 < len(swaps) else 0
            held -= set(rng.sample(sorted(held), min(swap, len(held))))
            held |= set(rng.sample(pool, TOP - len(held)))
            out.append(set(held))
        beaten += compound(follow(p, at, out)[0]) < compound(mine)
    values, all_values = [Q.CAPITAL] + [v for _, v in line], [Q.CAPITAL] + [v for _, v in base_line]
    index = [p.index[t] for t in range(at[0] - 1, len(p.days))]
    sd = pstdev(gap) if len(gap) > 2 else 0
    return {"from": p.days[at[0]], "months": len(at), "return": compound(mine), "everyone": compound(base), "index": (index[-1] / index[0] - 1) * 100,
            "years": {y: {"return": compound(mine[n] for n in x), "everyone": compound(base[n] for n in x), "ahead": sum(gap[n] > 0 for n in x), "months": len(x)} for y, x in years.items()},
            "ahead": sum(g > 0 for g in gap), "gap": fmean(gap) * 100, "t": fmean(gap) / sd * sqrt(len(gap)) if sd else None, "beaten": 100 * beaten / tries,
            "drawdown": Q.drawdown(values), "everyone_drawdown": Q.drawdown(all_values), "index_drawdown": Q.drawdown(index),
            "swaps": fmean(swaps) if swaps else 0, "turnover": turn / len(at) * 12, "worst_month": min(mine) * 100, "holds": sorted(picks[-1]) if picks[-1] else []}


# ---------- loading ----------
def load(s) -> Panel:
    m = Q.load(s)
    ids = [x.id for x in m.stocks]
    facts = {"growth": defaultdict(list), "foreign": defaultdict(list), "results": defaultdict(list), "oi": defaultdict(dict), "near": defaultdict(dict)}
    profits = defaultdict(dict)
    for i, basis, end, moment, value in s.execute(text("""select f.instrument_id, f.basis, f.period_end, f.published_at, a.value from financial_filing f
            join financial_fact a on a.filing_id = f.id and a.metric = 'net_profit' and a.period_type = 'quarter'
            where f.status = 'parsed' and f.instrument_id = any(:ids) and not exists (select 1 from result_flag g where g.filing_id = f.id and g.kind in ('scale', 'year_to_date'))
            order by f.published_at, f.id"""), {"ids": ids}):
        profits[i].setdefault((basis, end), (known_from(moment), float(value)))  # the first version, as it was read then
    for i, rows in profits.items():
        found = {}
        for (basis, end), (known, value) in rows.items():
            old = next((v for (b, e), (_, v) in rows.items() if b == basis and abs((end - e).days - 365) <= 10), None)
            if old and old > 0 and (basis.lower().startswith("con") or end not in found):
                found[end] = (known, (value - old) / old)
        facts["growth"][i] = sorted(found.values())
    held = defaultdict(dict)
    for i, end, moment, share in s.execute(text("""select instrument_id, period_end, published_at, foreign_pct from shareholding
            where status = 'parsed' and foreign_pct is not null and instrument_id = any(:ids) order by published_at"""), {"ids": ids}):
        held[i].setdefault(end, (known_from(moment), float(share)))
    for i, rows in held.items():
        ends = sorted(rows)
        facts["foreign"][i] = sorted((rows[b][0], rows[b][1] - rows[a][1]) for a, b in zip(ends, ends[1:]) if 60 <= (b - a).days <= 125)
    for i, moment in s.execute(text("""select instrument_id, min(published_at) from financial_filing where instrument_id = any(:ids) and not is_revision
            group by instrument_id, period_end order by 2"""), {"ids": ids}):
        known = known_from(moment)  # the last close before the news is the session before this one
        facts["results"][i].append((known, bisect_left(m.sessions, known) - 1))
    factors = defaultdict(list)
    for i, ex, factor in s.execute(text("select distinct instrument_id, ex_date, price_factor from corporate_action where price_factor > 0 and ex_date <= current_date")):
        factors[i].append((ex, float(factor)))
    for i, day, oi, near in s.execute(text("""select instrument_id, session_date, sum(oi), max(close) filter (where position = 1) from future_bar
            where instrument_id = any(:ids) group by 1, 2"""), {"ids": ids}):
        size = float(oi)
        for ex, factor in factors[i]:
            size /= factor if day < ex else 1
        facts["oi"][i][day] = size
        if near:
            facts["near"][i][day] = float(near)
    return Panel(m, facts)


# ---------- the report ----------
PASS_SHARE = 95


def checks(p: Panel, at: list[int], seen: dict, everyone: list[set]) -> list[dict]:
    """Attempts to break the one portfolio that came close. Thought of after its result was seen, so they can only count against it."""
    keys, out = PORTFOLIOS["screen"][1], []

    def add(name, at, picks, everyone):
        n = next((k for k, x in enumerate(picks) if x), None)
        if n is not None:
            out.append({"name": name, "return": compound(follow(p, at[n:], picks[n:])[0]), "everyone": compound(follow(p, at[n:], everyone[n:])[0])})
    picks = choose(p, at, keys, seen)
    add("As planned", at, picks, everyone)
    for later in (5, 10, 15):
        when = [t + later for t in at if t + later < len(p.days)]
        add(f"Bought {later} sessions later each month", when, choose(p, when, keys, {t - 1: p.measures(t - 1) for t in when}), eligible(p, when))
    gain = defaultdict(float)
    for n, t in enumerate(at[:-1]):
        for i in picks[n] or ():
            if p.open[i][at[n + 1]]:
                gain[i] += p.open[i][at[n + 1]] / p.open[i][t] - 1
    best = set(sorted(gain, key=gain.get)[-3:])
    names = ", ".join(sorted(s.symbol for s in p.stocks if s.id in best))
    add(f"Without its three best companies ({names})", at, [x and x - best for x in picks], everyone)
    return out


def eligible(p: Panel, at: list[int]) -> list[set]:
    """Every company with a year of prices the evening before."""
    return [{s.id for s in p.stocks if p.raw[s.id][t - 1] is not None and p.open[s.id][t] and t - 1 - p.first[s.id] >= YEAR} for t in at]


def bias(p: Panel, at: list[int], everyone: list[set], real: dict) -> list[dict]:
    """What using today's list adds: these companies held equally, against NSE's own equal-weight index of the companies in it at the time."""
    line = dict(follow(p, at, everyone, path=True, costs=False)[1])
    out, days = [], [d for d in p.days if d in line and d in real]
    for y in sorted({d.year for d in days}):
        inside = [d for d in days if d.year == y]
        before = [d for d in days if d.year < y]
        a, b = before[-1] if before else inside[0], inside[-1]
        out.append({"year": y, "ours": (line[b] / line[a] - 1) * 100, "real": (real[b] / real[a] - 1) * 100})
    return out


def report(p: Panel, real: dict, step=lambda text: None) -> dict:
    step("Ranking companies on each measure, 2024 and 2025")
    judged = judge(daily(p, LEARN, CHECK))
    at = months(p, LEARN)
    step("Testing the portfolios")
    seen, everyone, names, rows = {t - 1: p.measures(t - 1) for t in at}, eligible(p, at), {s.id: s.symbol for s in p.stocks}, []
    for key, (name, keys) in PORTFOLIOS.items():
        r = tested(p, at, choose(p, at, keys, seen), everyone)
        if r:
            r["holds"] = sorted(names[i] for i in r["holds"])
            r["passes"] = r["beaten"] >= PASS_SHARE and all(y["return"] > y["everyone"] for y in r["years"].values())
            rows.append({"key": key, "name": name, "uses": [MEASURES[k][0] for k in keys], **r})
    return Q.tidy({"measures": [{"key": k, "about": MEASURES[k][1], **v} for k, v in judged.items()], "portfolios": rows, "checks": checks(p, at, seen, everyone),
                   "bias": bias(p, at, everyone, real), "until": p.days[-1], "top": TOP, "keep": KEEP, "pass_share": PASS_SHARE})
