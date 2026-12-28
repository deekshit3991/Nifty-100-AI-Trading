"""Daily market score: a description of market conditions. It is not a forecast, and it does not block or trigger trades.

The score for a session uses only what was known that evening. A missing or old input makes its component, and so
the whole score, UNKNOWN; nothing is filled in. Change VERSION whenever a weight, input or formula changes.
"""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import log, sqrt
from statistics import NormalDist, fmean, pstdev

from sqlalchemy import select

from .core.timeutil import IST
from .models import (Instrument, MacroObservation, MacroSeries, MarketBar, PriceFlag, RegimeScore, TradingHoliday,
                     TradingSession)

VERSION = "1"
WINDOW = 252  # one year of sessions
WARMUP = WINDOW + 35  # a year of 20-session changes, plus up to two weeks before macro values are out
GREEN, AMBER = 65, 45
MIN_COVERAGE = 0.9
EVENING = time(17, 0)  # by now the day's prices should be in

# The sector index that stands for each NSE industry. Industries without a suitable index are left out.
SECTORS = {
    "Financial Services": "NIFTY FIN SERVICE", "Automobile and Auto Components": "NIFTY AUTO", "Healthcare": "NIFTY HEALTHCARE",
    "Metals & Mining": "NIFTY METAL", "Fast Moving Consumer Goods": "NIFTY FMCG", "Information Technology": "NIFTY IT",
    "Power": "NIFTY ENERGY", "Oil Gas & Consumable Fuels": "NIFTY ENERGY", "Construction Materials": "NIFTY CEMENT",
    "Consumer Durables": "NIFTY CONSR DURBL", "Realty": "NIFTY REALTY", "Telecommunication": "NIFTY INFRA",
    "Services": "NIFTY INFRA", "Construction": "NIFTY INFRA",
}

SECTOR_NAMES = {
    "NIFTY FIN SERVICE": "Financial services", "NIFTY AUTO": "Automobiles", "NIFTY HEALTHCARE": "Healthcare", "NIFTY METAL": "Metals",
    "NIFTY FMCG": "Consumer goods (FMCG)", "NIFTY IT": "Information technology", "NIFTY ENERGY": "Energy and power",
    "NIFTY CEMENT": "Cement", "NIFTY CONSR DURBL": "Consumer durables", "NIFTY REALTY": "Real estate", "NIFTY INFRA": "Infrastructure",
}

# component -> (name, weight, {input: (name, weight within the component, unit, source)})
METHOD = {
    "trend": ("Nifty trend", 25, {
        "above20": ("Nifty 50 and 100 against their 20-day average", 20, "%", "kite"),
        "above50": ("Against their 50-day average", 25, "%", "kite"),
        "above200": ("Against their 200-day average", 25, "%", "kite"),
        "slope": ("Change in the 50-day average over 20 sessions", 15, "%", "kite"),
        "move5": ("Return over 5 sessions", 7.5, "%", "kite"),
        "move20": ("Return over 20 sessions", 7.5, "%", "kite")}),
    "breadth": ("Market breadth", 25, {
        "share20": ("Stocks above their 20-day average", 35, "% of stocks", "kite"),
        "share50": ("Stocks above their 50-day average", 35, "% of stocks", "kite"),
        "share_up5": ("Stocks up over 5 sessions", 15, "% of stocks", "kite"),
        "advancing": ("Rising stocks among those that moved that day", 15, "% of stocks", "kite")}),
    "volatility": ("India VIX", 15, {
        "vix": ("India VIX level", 70, "", "kite"),
        "vix_change": ("Change over 5 sessions", 30, "%", "kite")}),
    "sectors": ("Sector leadership", 15, {
        "sector_share": ("Sector indices above their 20-day average", 50, "% of sectors", "kite"),
        "sector_strength": ("Average sector return less Nifty 100, 20 sessions", 30, "% points", "kite"),
        "leaders": ("Stocks above their 20-day average in the three strongest sectors", 20, "% of stocks", "kite")}),
    "global": ("Global conditions", 20, {
        "us_trend": ("S&P 500 against its 20, 50 and 200-day averages", 30, "% on average", "fred"),
        "us10y": ("US 10-year yield, change over 20 readings", 20, "% points", "fred"),
        "usdinr": ("US dollar in rupees, change over 20 readings", 20, "%", "fred"),
        "brent": ("Brent crude, change over 20 readings", 20, "%", "fred"),
        "us_vix": ("US VIX level", 10, "", "fred")}),
}


# ---------- when a macro value could first be known in India ----------
def usable_from(code: str, seen: date) -> date:
    """FRED's file has no release dates, so these follow each publisher's usual timetable, on the late side."""
    if code == "USDINR":  # weekly on Monday evening in the US, for the week before; a day more for a holiday
        return seen - timedelta(days=seen.weekday()) + timedelta(days=9)
    if code == "BRENT":  # weekly in midweek
        d = seen + timedelta(days=3)
        return d + timedelta(days=(4 - d.weekday()) % 7)
    d = seen
    for _ in range(2 if code == "US10Y" else 1):
        d += timedelta(days=3 if d.weekday() == 4 else 2 if d.weekday() == 5 else 1)
    return d


# ---------- turning a raw value into 0 to 100 ----------
def cdf(x: float) -> float:
    return 100 * NormalDist().cdf(x)


def percentile(values: list[float]) -> float:
    """Where the last value stands among all of them. Equal values share the middle."""
    x = values[-1]
    return 100 * (sum(v < x for v in values) + 0.5 * sum(v == x for v in values)) / len(values)


def mean_last(c: list[float], n: int, back: int = 0) -> float:
    return fmean(c[len(c) - back - n:len(c) - back])


def trend(c: list[float]) -> dict[str, tuple[float, float]] | None:
    """Each measure as (raw %, score). 50 means exactly on the average or unchanged. The distance is compared with
    what a series this volatile over the past year would show by chance, so 84 is one typical move above."""
    if len(c) <= WINDOW:
        return None
    r = [log(b / a) for a, b in zip(c[-WINDOW - 1:], c[-WINDOW:])]
    vol = pstdev(r)
    if not vol:
        return None

    def result(ratio, weights):
        return (ratio - 1) * 100, cdf(log(ratio) / (vol * sqrt(sum(w * w for w in weights))))
    out = {f"above{n}": result(c[-1] / mean_last(c, n), [(n - j) / n for j in range(1, n)]) for n in (20, 50, 200)}
    out["slope"] = result(mean_last(c, 50) / mean_last(c, 50, 20), [min(j, 20, 70 - j) / 50 for j in range(1, 70)])
    for n in (5, 20):
        out[f"move{n}"] = result(c[-1] / c[-1 - n], [1] * n)
    return out


@dataclass
class Series:
    dates: list[date]
    values: list[float]
    known: list[date] | None = None  # when each value became usable, if later than its date
    max_age: int = 0

    def until(self, day: date) -> tuple[list[float], date | None]:
        """Values known on the evening of `day`, and the date of the last. Empty if that one is too old."""
        n = bisect_right(self.known or self.dates, day)
        if not n or (day - self.dates[n - 1]).days > self.max_age:
            return [], self.dates[n - 1] if n else None
        return self.values[:n], self.dates[n - 1]


@dataclass
class Market:
    sessions: list[date]
    indices: dict[str, Series]
    macro: dict[str, Series]
    stocks: dict[str, Series]
    industry: dict[str, str]
    breaks: dict[str, set]  # demerger days, where a price is not comparable with the one before


def load(s) -> Market:
    bars, kinds, industry = defaultdict(lambda: Series([], [])), {}, {}
    for symbol, kind, sector, day, close in s.execute(
            select(Instrument.symbol, Instrument.kind, Instrument.industry, MarketBar.session_date, MarketBar.close)
            .join(MarketBar, MarketBar.instrument_id == Instrument.id)
            .where(MarketBar.interval == "day", Instrument.is_active, Instrument.kind.in_(("stock", "index")))
            .order_by(Instrument.id, MarketBar.ts)):
        kinds[symbol], industry[symbol] = kind, sector
        bars[symbol].dates.append(day)
        bars[symbol].values.append(float(close))
    macro = {}
    for code, age in s.execute(select(MacroSeries.code, MacroSeries.stale_after_days).where(MacroSeries.source == "fred")).all():
        o = s.execute(select(MacroObservation.observation_date, MacroObservation.value).where(
            MacroObservation.series_code == code, MacroObservation.is_latest).order_by(MacroObservation.observation_date)).all()
        macro[code] = Series([d for d, _ in o], [float(v) for _, v in o], [usable_from(code, d) for d, _ in o], age)
    breaks = defaultdict(set)
    for symbol, day in s.execute(select(Instrument.symbol, PriceFlag.session_date).join(
            Instrument, Instrument.id == PriceFlag.instrument_id).where(PriceFlag.kind == "demerger")):
        breaks[symbol].add(day)
    return Market(list(s.scalars(select(TradingSession.session_date).order_by(TradingSession.session_date))),
                  {k: v for k, v in bars.items() if kinds[k] == "index"}, macro,
                  {k: v for k, v in bars.items() if kinds[k] == "stock"}, industry, breaks)


# ---------- the five components: input -> (raw, score, date of the data) ----------
Found = dict[str, tuple[float, float, date]]


def trend_part(m: Market, day: date) -> Found:
    both = [trend(m.indices[x].until(day)[0]) if x in m.indices else None for x in ("NIFTY 50", "NIFTY 100")]
    if None in both:
        return {}
    return {k: (fmean(b[k][0] for b in both), fmean(b[k][1] for b in both), day) for k in METHOD["trend"][2]}


def stock_moves(m: Market, day: date) -> tuple[dict[str, dict[str, bool]], int, int, int]:
    """For each stock: above its averages, and up over 5 sessions. Also rising, falling and expected counts."""
    out: dict[str, dict[str, bool]] = {}
    rising = falling = expected = 0
    for symbol, x in m.stocks.items():
        expected += x.dates[0] <= day
        c, _ = x.until(day)
        n, own = len(c), {}
        broken = m.breaks.get(symbol, set())
        # Usable when the last `k` bars exist and no demerger falls between them.
        ok = {k: n >= k and not broken.intersection(x.dates[n - k + 1:n]) for k in (2, 6, 20, 50)}
        for k in (20, 50):
            if ok[k]:
                own[f"share{k}"] = c[-1] > mean_last(c, k)
        if ok[6]:
            own["share_up5"] = c[-1] > c[-6]
        if ok[2]:
            own["seen"] = True
            rising, falling = rising + (c[-1] > c[-2]), falling + (c[-1] < c[-2])
        out[symbol] = own
    return out, rising, falling, expected


def share(flags: list[bool]) -> float:
    return 100 * sum(flags) / len(flags)


def breadth_part(moves, day: date) -> Found:
    stocks, rising, falling, expected = moves
    out = {}
    for key in ("share20", "share50", "share_up5"):
        flags = [v[key] for v in stocks.values() if key in v]
        if expected and len(flags) >= MIN_COVERAGE * expected:
            out[key] = (share(flags),) * 2 + (day,)
    if rising + falling and sum("seen" in v for v in stocks.values()) >= MIN_COVERAGE * expected:
        out["advancing"] = (100 * rising / (rising + falling),) * 2 + (day,)
    return out


def changes(c: list[float], n: int, percent=True) -> list[float]:
    """The last year of n-step changes, or nothing if there is less than a year."""
    if len(c) < WINDOW + n:
        return []
    c = c[-WINDOW - n:]
    return [(b / a - 1) * 100 if percent else b - a for a, b in zip(c, c[n:])]


def calm(values: list[float], as_of: date) -> tuple[float, float, date]:
    """High compared with the past year scores low."""
    return values[-1], 100 - percentile(values), as_of


def volatility_part(m: Market, day: date) -> Found:
    c, _ = m.indices["INDIA VIX"].until(day) if "INDIA VIX" in m.indices else ([], None)
    move = changes(c, 5)
    return {"vix": calm(c[-WINDOW:], day), "vix_change": calm(move, day)} if move else {}


def sector_part(m: Market, day: date, stocks) -> Found:
    names = sorted(set(SECTORS.values()))
    base = changes(m.indices["NIFTY 100"].until(day)[0], 20) if "NIFTY 100" in m.indices else []
    closes = {n: m.indices[n].until(day)[0] for n in names if n in m.indices}
    moves = {n: changes(c, 20) for n, c in closes.items()}
    if not base or len(moves) < len(names) or not all(moves.values()):
        return {}
    lead = [fmean(v[i] for v in moves.values()) - base[i] for i in range(WINDOW)]
    best = sorted(names, key=lambda n: -moves[n][-1])[:3]
    members = [v["share20"] for k, v in stocks.items() if "share20" in v and SECTORS.get(m.industry[k]) in best]
    above = share([c[-1] > mean_last(c, 20) for c in closes.values()])
    out = {"sector_share": (above, above, day), "sector_strength": (lead[-1], percentile(lead), day)}
    if members:
        out["leaders"] = (share(members),) * 2 + (day,)
    return out


def global_part(m: Market, day: date) -> Found:
    out, got = {}, {code: x.until(day) for code, x in m.macro.items()}
    c, seen = got.get("SP500", ([], None))
    if t := trend(c):
        parts = [t[f"above{n}"] for n in (20, 50, 200)]
        out["us_trend"] = (fmean(p[0] for p in parts), fmean(p[1] for p in parts), seen)
    for key, code in (("us10y", "US10Y"), ("usdinr", "USDINR"), ("brent", "BRENT")):
        c, seen = got.get(code, ([], None))
        if move := changes(c, 20, percent=code != "US10Y"):
            out[key] = calm(move, seen)
    c, seen = got.get("VIX_US", ([], None))
    if len(c) >= WINDOW:
        out["us_vix"] = calm(c[-WINDOW:], seen)
    return out


def regime_of(score: float | None) -> str:
    return "UNKNOWN" if score is None else "GREEN" if score >= GREEN else "AMBER" if score >= AMBER else "RED"


def score_day(m: Market, day: date) -> dict:
    moves = stock_moves(m, day)
    found = {"trend": trend_part(m, day), "breadth": breadth_part(moves, day), "volatility": volatility_part(m, day),
             "sectors": sector_part(m, day, moves[0]), "global": global_part(m, day)}
    components, total = {}, 0.0
    for key, (_, weight, inputs) in METHOD.items():
        got, missing = found[key], [k for k in inputs if k not in found[key]]
        value = None if missing else sum(inputs[k][1] * got[k][1] for k in inputs) / 100
        total = None if value is None or total is None else total + weight * value / 100
        components[key] = {"score": None if value is None else round(value, 2), "missing": missing, "inputs": {
            k: {"raw": round(raw, 4), "score": round(points, 2), "as_of": seen.isoformat()} for k, (raw, points, seen) in got.items()}}
    # Rounded first, so the label always agrees with the number shown.
    score = None if total is None else round(total, 2)
    return {"score": score, "regime": regime_of(score), "components": components}


# ---------- what lies behind one day's score ----------
def names_of(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def explain_trend(m: Market, day: date) -> dict:
    out = []
    for symbol in ("NIFTY 50", "NIFTY 100"):
        c = m.indices[symbol].until(day)[0] if symbol in m.indices else []
        if t := trend(c):
            out.append({"symbol": symbol, "close": c[-1], "averages": [
                {"days": n, "value": mean_last(c, n), "distance": t[f"above{n}"][0], "score": t[f"above{n}"][1]} for n in (20, 50, 200)]})
    if not out:
        return {"summary": "Not enough index history.", "rows": []}
    side = {k: [f"{a['days']}-day" for a in out[0]["averages"] if (a["distance"] > 0) == k] for k in (True, False)}
    text = [f"{word} its {names_of(side[k])} average{'s' if len(side[k]) > 1 else ''}" for k, word in ((True, "above"), (False, "below")) if side[k]]
    return {"summary": f"The Nifty 50 is {' and '.join(text)}.", "rows": out}


def explain_breadth(m: Market, day: date, stocks: dict) -> dict:
    out = []
    for symbol, own in stocks.items():
        c = m.stocks[symbol].until(day)[0]
        if not c:
            continue
        out.append({"symbol": symbol, "industry": m.industry[symbol],
                    "day": (c[-1] / c[-2] - 1) * 100 if "seen" in own else None,
                    "move5": (c[-1] / c[-6] - 1) * 100 if "share_up5" in own else None,
                    **{f"above{n}": (c[-1] / mean_last(c, n) - 1) * 100 if f"share{n}" in own else None for n in (20, 50)}})
    known = [r for r in out if r["above20"] is not None]
    if not known:
        return {"summary": "No stock has enough prices.", "rows": out}
    by = defaultdict(list)
    for r in known:
        by[r["industry"]].append(r["above20"] > 0)
    groups = sorted(({"industry": k, "above": sum(v), "stocks": len(v)} for k, v in by.items()),
                    key=lambda g: (g["above"] / g["stocks"], -g["stocks"]))
    above = sum(r["above20"] > 0 for r in known)
    return {"summary": f"{above} of {len(known)} stocks are above their 20-day average.", "industries": groups,
            "rows": sorted(out, key=lambda r: (r["above20"] is None, r["above20"] or 0))}


def reading(name: str, c: list[float], n: int, seen: date | None, percent=True) -> dict:
    """A value, what it was `n` steps earlier, and its range over the past year."""
    year = c[-WINDOW:]
    return {"name": name, "now": c[-1], "before": c[-1 - n], "steps": n, "change": (c[-1] / c[-1 - n] - 1) * 100 if percent else c[-1] - c[-1 - n],
            "change_unit": "%" if percent else "% points", "low": min(year), "high": max(year), "as_of": seen}


def explain_volatility(m: Market, day: date) -> dict:
    c, seen = m.indices["INDIA VIX"].until(day) if "INDIA VIX" in m.indices else ([], None)
    if len(c) < WINDOW:
        return {"summary": "India VIX is missing.", "rows": []}
    below = 100 - percentile(c[-WINDOW:])
    return {"summary": f"India VIX is {c[-1]:.2f}, lower than on {below:.0f}% of days in the past year.", "rows": [reading("India VIX", c, 5, seen)]}


def explain_sectors(m: Market, day: date, stocks: dict) -> dict:
    base = m.indices["NIFTY 100"].until(day)[0] if "NIFTY 100" in m.indices else []
    out = []
    for symbol, name in SECTOR_NAMES.items():
        c = m.indices[symbol].until(day)[0] if symbol in m.indices else []
        if len(c) < 21 or len(base) < 21:
            continue
        move = (c[-1] / c[-21] - 1) * 100
        members = [{"symbol": k, "above20": (m.stocks[k].until(day)[0][-1] / mean_last(m.stocks[k].until(day)[0], 20) - 1) * 100}
                   for k, v in stocks.items() if SECTORS.get(m.industry[k]) == symbol and "share20" in v]
        out.append({"symbol": symbol, "name": name, "above20": (c[-1] / mean_last(c, 20) - 1) * 100, "move20": move,
                    "relative": move - (base[-1] / base[-21] - 1) * 100, "members": sorted(members, key=lambda x: x["above20"])})
    if not out:
        return {"summary": "Sector prices are missing.", "rows": []}
    out.sort(key=lambda r: r["move20"])
    for n, r in enumerate(reversed(out)):
        r["leader"] = n < 3
    up = sorted((r for r in out if r["above20"] > 0), key=lambda r: -r["above20"])
    text = f"{len(up) or 'None'} of {len(out)} sectors {'is' if len(up) == 1 else 'are'} above {'its' if len(up) == 1 else 'their'} 20-day average"
    text += f" ({names_of([r['name'] for r in up])})" if 0 < len(up) <= 3 else ""
    return {"summary": f"{text}. Weakest over 20 sessions: {names_of([r['name'] for r in out[:3]])}.", "rows": out}


def explain_global(m: Market, day: date) -> dict:
    out = []
    for code, name in (("SP500", "S&P 500"), ("US10Y", "US 10-year yield (%)"), ("USDINR", "US dollar in rupees"),
                       ("BRENT", "Brent crude ($)"), ("VIX_US", "US VIX")):
        c, seen = m.macro[code].until(day) if code in m.macro else ([], None)
        if len(c) > 20:
            out.append(reading(name, c, 20, seen, percent=code != "US10Y"))
    return {"summary": "", "rows": out}


# input -> (words when it scores well, words when it scores badly)
GLOBAL_WORDS = {"us_trend": ("strong US shares", "weak US shares"), "us10y": ("falling US yields", "rising US yields"),
                "usdinr": ("a firm rupee", "a weak rupee"), "brent": ("softer oil prices", "rising oil prices"),
                "us_vix": ("low US volatility", "high US volatility")}


def explain(m: Market, day: date) -> dict:
    """The figures behind each component, and one sentence on why it scored as it did."""
    stocks = stock_moves(m, day)[0]
    out = {"trend": explain_trend(m, day), "breadth": explain_breadth(m, day, stocks), "volatility": explain_volatility(m, day),
           "sectors": explain_sectors(m, day, stocks), "global": explain_global(m, day)}
    got = global_part(m, day)
    helps, hurts = ([w[side] for k, w in GLOBAL_WORDS.items() if k in got and test(got[k][1])]
                    for side, test in enumerate((lambda v: v >= 60, lambda v: v <= 40)))
    text = [f"{word}: {names_of(v)}" for word, v in (("Helping", helps), ("Hurting", hurts)) if v]
    out["global"]["summary"] = ". ".join(text) + "." if text else "Every reading is near the middle of its usual range."
    return out


# ---------- which session a score should exist for ----------
def is_session(day: date, holidays: set[date]) -> bool:
    return day.weekday() < 5 and day not in holidays


def expected_session(now: datetime, holidays: set[date]) -> date:
    """The latest session whose prices should be loaded by now."""
    local = now.astimezone(IST)
    day = local.date() if local.time() >= EVENING else local.date() - timedelta(days=1)
    while not is_session(day, holidays):
        day -= timedelta(days=1)
    return day


def next_open(day: date, holidays: set[date]) -> datetime:
    day += timedelta(days=1)
    while not is_session(day, holidays):
        day += timedelta(days=1)
    return datetime.combine(day, time(9, 15), IST)


def holidays(s) -> set[date]:
    return set(s.scalars(select(TradingHoliday.holiday_date)))


# ---------- for the Market page ----------
def described(row: RegimeScore) -> dict:
    parts = []
    for key, (name, weight, inputs) in METHOD.items():
        c = row.components[key]
        parts.append({"key": key, "name": name, "weight": weight, "score": c["score"], "inputs": [
            {"key": k, "name": label, "weight": w, "unit": unit, "source": source,
             **(c["inputs"].get(k) or {"raw": None, "score": None, "as_of": None})} for k, (label, w, unit, source) in inputs.items()]})
    return {"date": row.session_date, "score": row.score, "regime": row.regime, "computed_at": row.computed_at,
            "published_score": row.published_score, "published_regime": row.published_regime, "published_at": row.published_at,
            "components": parts}


def track_record(rows: list[RegimeScore], nifty: dict[date, float]) -> list[dict]:
    """What the Nifty 50 did over the 20 sessions after each label. The periods overlap, so this is a rough guide."""
    after = defaultdict(list)
    for a, b in zip(rows, rows[20:]):
        if a.session_date in nifty and b.session_date in nifty:
            after[a.regime].append(100 * (nifty[b.session_date] / nifty[a.session_date] - 1))
    return [{"regime": k, "sessions": len(v), "average": fmean(v), "rose": share([x > 0 for x in v]), "worst": min(v),
             "swing": pstdev(v)} for k in ("GREEN", "AMBER", "RED", "UNKNOWN") if (v := after[k])]


def market(s, day: date | None, now: datetime) -> dict:
    R = RegimeScore
    rows = s.scalars(select(R).where(R.version == VERSION).order_by(R.session_date)).all()
    due = expected_session(now, holidays(s))
    if not rows:
        return {"version": VERSION, "due": due, "current": False, "day": None, "previous": None, "history": [], "record": []}
    at = next((i for i, r in enumerate(rows) if r.session_date == day), None) if day else len(rows) - 1
    nifty = {d: float(c) for d, c in s.execute(select(MarketBar.session_date, MarketBar.close).join(
        Instrument, Instrument.id == MarketBar.instrument_id).where(
        Instrument.kind == "index", Instrument.symbol == "NIFTY 50", MarketBar.interval == "day"))}
    return {"version": VERSION, "due": due,
            # An old score must not be read as today's market.
            "current": rows[-1].session_date >= due,
            "day": None if at is None else described(rows[at]), "previous": described(rows[at - 1]) if at else None,
            "record": track_record(rows, nifty),
            "history": [{"date": r.session_date, "score": r.score, "regime": r.regime, "nifty": nifty.get(r.session_date)} for r in rows]}
