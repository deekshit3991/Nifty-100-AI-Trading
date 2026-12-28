"""Can 15-minute patterns, with volume and other support, earn a quick 0.5 to 1% after costs? The plan is fixed before any result.

PLAN (written 28 December 2026)
* Data: today's Nifty 100 companies, 15-minute bars since January 2023. 2023-2024 is for learning, 2025 for choosing, and
  2026 is opened once at the end, after everything else is final.
* A decision uses only finished bars. Between 09:45 and 14:30 it may lead to one purchase at the next bar's open.
  The trade ends the same day: at the target, at the stop, or by 15:15. If one bar holds both target and stop, the stop counts;
  the opposite assumption is shown too, so the truth lies between the two.
* Target and stop, four pairs: 0.5/0.5, 0.75/0.5 (the main one), 1/0.5 and 1/1 percent.
* Costs: Zerodha's intraday charges on 1 lakh a trade, plus 0.05% lost on each order except at the target.
* 14 patterns and 7 kinds of support, all listed below. A pattern takes its first signal of the day in each stock.
  It passes if the average trade makes money after costs in 2023-2024 (t of 2 or more, counted by day), in 2025, and in 2026.
* A model may also combine everything. It learns on 2023-2024 only. Two kinds, four target pairs and two entry rules
  are compared on 2025; the best with at least 200 trades is tried once on 2026. It takes at most 5 trades a day.

Run: python intraday_study.py learn | check   (needs numpy, pandas and scikit-learn, and the CSV files in the data folder)
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(sys.argv[2] if len(sys.argv) > 2 else "/data")
LAST = 23  # the bar that ends at 15:15; most of these stocks have had no ordinary trading after it since August 2026
FIRST_DECISION, LAST_DECISION = 1, 20  # bars ending 09:45 and 14:30
SLIP, SIZE = 0.0005, 100_000
EXITS = {"0.5/0.5": (.005, .005), "0.75/0.5": (.0075, .005), "1/0.5": (.01, .005), "1/1": (.01, .01)}
MAIN = "0.75/0.5"
SECTORS = {
    "Financial Services": "NIFTY FIN SERVICE", "Automobile and Auto Components": "NIFTY AUTO", "Healthcare": "NIFTY HEALTHCARE",
    "Metals & Mining": "NIFTY METAL", "Fast Moving Consumer Goods": "NIFTY FMCG", "Information Technology": "NIFTY IT",
    "Power": "NIFTY ENERGY", "Oil Gas & Consumable Fuels": "NIFTY ENERGY", "Consumer Durables": "NIFTY CONSR DURBL", "Realty": "NIFTY REALTY",
    "Telecommunication": "NIFTY INFRA", "Services": "NIFTY INFRA", "Construction": "NIFTY INFRA"}

PATTERNS = {
    "opening_range": "Closes above the first half hour's high, on heavy volume",
    "vwap_reclaim": "Closes back above the day's average price (VWAP) after an hour below, on heavy volume",
    "vwap_pullback": "Dips to VWAP in a rising day and closes above it",
    "prior_high": "Closes above yesterday's high, on heavy volume",
    "squeeze": "Breaks out of an unusually narrow range, on heavy volume",
    "flag": "Rises 1% in an hour, rests on lighter volume, then makes a new high",
    "engulfing": "Bullish engulfing bar at the day's low, on heavy volume",
    "rsi": "RSI rises back above 30",
    "gap_down": "Opens 1% or more lower, then closes above the first bar's high",
    "gap_up": "Opens 1% or more higher, then closes above the first bar's high",
    "average_cross": "9-bar average crosses above the 21-bar average, on heavy volume",
    "leader": "Beats the Nifty 100 by 0.75% on the day, at a new high, on heavy volume",
    "oi_breakout": "Price and open interest both rose yesterday; closes above the first half hour's high",
    "volume_shock": "Three times the usual volume, closing near the bar's high",
}
SUPPORTS = {
    "market_up": "Nifty 100 above its open", "sector_up": "Its sector index above its open", "rising_trend": "Above its 50-day average",
    "oi_building": "Price and open interest both up over 5 days", "very_heavy": "Volume at least twice the usual", "calm_market": "India VIX lower than 5 days ago",
    "strong_stock": "Beating the Nifty 100 today",
}


def charges(bought, sold):
    """Zerodha, intraday, NSE, December 2026: brokerage of 20 rupees or 0.03% an order, STT 0.025% on the sale, stamp duty 0.003% on the purchase."""
    fee = np.minimum(20, bought * .0003) + np.minimum(20, sold * .0003)
    exchange, sebi = (bought + sold) * .0000307, (bought + sold) * .000001
    return fee + sold * .00025 + bought * .00003 + exchange + sebi + .18 * (fee + exchange + sebi)


def load():
    ins = pd.read_csv(DATA / "instruments.csv")
    stocks = ins[(ins.kind == "stock") & (ins.is_active == "t")].reset_index(drop=True)
    bars = pd.read_csv(DATA / "bars.csv", dtype={"i": np.int32, "k": np.int16, "o": np.float32, "h": np.float32, "l": np.float32, "c": np.float32, "v": np.float64})
    bars = bars[bars.k.between(0, LAST)]
    id_of = dict(zip(ins.symbol, ins.i))
    n100 = bars[bars.i == id_of["NIFTY 100"]].groupby("d").size()
    days = np.array(sorted(n100[n100 == LAST + 1].index))  # full sessions only
    day_no = {d: n for n, d in enumerate(days)}
    bars = bars[bars.d.isin(day_no)]
    want = list(stocks.i) + [id_of[x] for x in sorted(set(SECTORS.values()) | {"NIFTY 100", "INDIA VIX"})]
    row = {i: n for n, i in enumerate(want)}
    bars = bars[bars.i.isin(row)]
    a, b, k = bars.i.map(row).to_numpy(), bars.d.map(day_no).to_numpy(), bars.k.to_numpy()
    grid = {}
    for x in "ohlcv":
        g = np.full((len(want), len(days), LAST + 1), np.nan, np.float32)
        g[a, b, k] = bars[x].to_numpy()
        grid[x] = g
    flags = pd.read_csv(DATA / "flags.csv")
    for i, d in zip(flags.i, flags.d):  # days with a bad bar or a demerger are left out
        if i in row and d in day_no:
            for x in grid.values():
                x[row[i], day_no[d]] = np.nan
    whole = ~np.isnan(grid["c"]).any(axis=2) & (np.nan_to_num(grid["v"]).sum(axis=2) > 0)
    whole[len(stocks):] = ~np.isnan(grid["c"][len(stocks):]).any(axis=2)
    for x in grid.values():
        x[~whole] = np.nan
    return ins, stocks, days, row, id_of, grid


def daily_table(name, column, stocks, days, row):
    t = pd.read_csv(DATA / name)
    t = t[t.i.isin(set(stocks.i)) & t.d.isin(set(days))]
    out = np.full((len(stocks), len(days)), np.nan)
    out[t.i.map(row).to_numpy(), t.d.map({d: n for n, d in enumerate(days)}).to_numpy()] = t[column].to_numpy()
    return out


def back(x, n):
    """The value n days earlier."""
    out = np.full_like(x, np.nan)
    out[:, n:] = x[:, :-n]
    return out


def trailing(x, n, how="mean"):
    r = pd.DataFrame(x.T).rolling(n, min_periods=max(2, int(n * .8)))
    return getattr(r, how)().to_numpy().T


def build(stocks, days, row, id_of, g):
    n = len(stocks)
    o, h, l, c, v = (g[x][:n].astype(np.float64) for x in "ohlcv")
    X = {}
    with np.errstate(all="ignore"):
        cum = np.cumsum(v, axis=2)
        vwap = np.cumsum((h + l + c) / 3 * v, axis=2) / cum
        usual = np.stack([back(trailing(v[:, :, k], 20), 1) for k in range(LAST + 1)], axis=2)  # the same quarter hour over 20 earlier sessions
        rel, rel_day = v / usual, cum / np.cumsum(usual, axis=2)
        high, low = np.maximum.accumulate(h, axis=2), np.minimum.accumulate(l, axis=2)
        before = np.concatenate([np.full_like(h[:, :, :1], np.nan), high[:, :, :-1]], axis=2)
        dc, dh, dl = daily_table("daily.csv", "c", stocks, days, row), daily_table("daily.csv", "h", stocks, days, row), daily_table("daily.csv", "l", stocks, days, row)
        pc, ph, pl = back(dc, 1)[:, :, None], back(dh, 1)[:, :, None], back(dl, 1)[:, :, None]
        first = o[:, :, :1]
        gap, move = first / pc - 1, c / first - 1

        def flat(x):
            return pd.DataFrame(x.reshape(n, -1).T)

        def square(x):
            return x.to_numpy().T.reshape(c.shape)
        fc = flat(c)
        change = fc.diff()
        up, down = change.clip(lower=0).ewm(alpha=1 / 14, min_periods=30).mean(), (-change.clip(upper=0)).ewm(alpha=1 / 14, min_periods=30).mean()
        rsi = square(100 - 100 / (1 + up / down))
        e9, e21 = square(fc.ewm(span=9, min_periods=30).mean()), square(fc.ewm(span=21, min_periods=30).mean())
        swing = square((flat(h) - flat(l)).rolling(20, min_periods=16).mean()) / c
        span8 = square((flat(h).rolling(8).max() - flat(l).rolling(8).min()) / fc)
        narrow = span8 / square(flat(span8).rolling(100, min_periods=60).mean())
        high8, narrow_before = square(flat(h).rolling(8).max().shift(1)), square(flat(narrow).shift(1))
        lag = lambda x, k: np.concatenate([np.full_like(x[:, :, :k], np.nan), x[:, :, :-k]], axis=2)

        index = g["c"][row[id_of["NIFTY 100"]]].astype(np.float64), g["o"][row[id_of["NIFTY 100"]]].astype(np.float64)
        market = np.broadcast_to((index[0] / index[1][:, :1] - 1)[None], c.shape)
        market4 = np.broadcast_to((index[0] / np.concatenate([index[1][:, :1].repeat(4, 1), index[0][:, :-4]], 1) - 1)[None], c.shape)
        sector = np.full_like(c, np.nan)
        for name, idx in SECTORS.items():
            who = np.where(stocks.industry == name)[0]
            q = row[id_of[idx]]
            sector[who] = (g["c"][q] / g["o"][q][:, :1] - 1)[None]
        vix = g["c"][row[id_of["INDIA VIX"]]].astype(np.float64)
        vix_day = vix[:, -1]
        vix_old = np.concatenate([np.full(5, np.nan), vix_day[:-5]])
        vix_prev = np.concatenate([[np.nan], vix_day[:-1]])

        oi, near = daily_table("futures.csv", "oi", stocks, days, row), daily_table("futures.csv", "near", stocks, days, row)
        splits = pd.read_csv(DATA / "splits.csv")
        for i, d, f in zip(splits.i, splits.d, splits.f):
            if i in row and row[i] < n:
                oi[row[i], days < d] /= f
        oi1, oi5, ret1, ret5, ret20 = oi / back(oi, 1) - 1, oi / back(oi, 5) - 1, dc / back(dc, 1) - 1, dc / back(dc, 5) - 1, dc / back(dc, 20) - 1
        m50, m200 = dc / trailing(dc, 50) - 1, dc / trailing(dc, 200) - 1
        wide = trailing((dh - dl) / dc, 14)
        prev = lambda x: np.broadcast_to(back(x, 1)[:, :, None], c.shape)  # as known the evening before
        results = np.full((n, len(days)), 60.0)
        res = pd.read_csv(DATA / "results.csv")
        for i, t in zip(res.i, res.t):
            if i in row and row[i] < n:
                k = np.searchsorted(days, t[:10]) + (t[11:16] > "09:00")  # first session that knew it from the start
                stop = min(k + 60, len(days))
                results[row[i], k:stop] = np.minimum(results[row[i], k:stop], np.arange(stop - k))

        slot = np.broadcast_to(np.arange(LAST + 1)[None, None], c.shape)
        half = np.nanmax(h[:, :, :2], axis=2, keepdims=True)
        heavy, against = rel >= 1.5, move - market
        P = {
            "opening_range": (slot >= 2) & (c > half) & heavy,
            "vwap_reclaim": np.logical_and.reduce([lag(c, k) < lag(vwap, k) for k in range(1, 5)]) & (c > vwap) & heavy,
            "vwap_pullback": np.logical_and.reduce([lag(c, k) > lag(vwap, k) for k in range(1, 5)]) & (l <= vwap * 1.0005) & (c > vwap) & (c > o) & (c > first),
            "prior_high": (c > ph) & (np.where(slot > 0, lag(c, 1), first) <= ph) & heavy,
            "squeeze": (narrow_before < .5) & (c > high8) & heavy,
            "flag": (slot >= 8) & (lag(c, 4) / lag(c, 8) - 1 >= .01) & (np.minimum.reduce([lag(l, k) for k in (1, 2, 3)]) >= lag(c, 4) - .5 * (lag(c, 4) - lag(c, 8)))
                    & (sum(lag(v, k) for k in (1, 2, 3)) / 3 < sum(lag(v, k) for k in (4, 5, 6, 7)) / 4) & (c > np.maximum.reduce([lag(h, k) for k in (1, 2, 3)])),
            "engulfing": (slot >= 1) & (lag(c, 1) < lag(o, 1)) & (c > o) & (c >= lag(o, 1)) & (o <= lag(c, 1)) & (np.minimum(l, lag(l, 1)) <= low * 1.002) & heavy,
            "rsi": (rsi > 30) & (square(flat(rsi).shift(1)) <= 30),
            "gap_down": (slot >= 1) & (gap <= -.01) & (c > h[:, :, :1]), "gap_up": (slot >= 1) & (gap >= .01) & (c > h[:, :, :1]),
            "average_cross": (e9 > e21) & (square(flat(e9).shift(1)) <= square(flat(e21).shift(1))) & heavy,
            "leader": (against >= .0075) & (market > 0) & (c > before) & heavy,
            "oi_breakout": (slot >= 2) & (c > half) & (prev(ret1) > .01) & (prev(oi1) > .02),
            "volume_shock": (rel >= 3) & (c > o) & (c >= h - .25 * (h - l)),
        }
        S = {"market_up": market > 0, "sector_up": sector > 0, "rising_trend": prev(m50) > 0, "oi_building": (prev(oi5) > .03) & (prev(ret5) > 0),
             "very_heavy": rel >= 2, "calm_market": np.broadcast_to((vix_prev < np.concatenate([[np.nan], vix_old[:-1]]))[None, :, None], c.shape), "strong_stock": against > 0}
        X = {"slot": slot, "ret1": c / np.where(slot > 0, lag(c, 1), first) - 1, "ret2": c / np.where(slot > 1, lag(c, 2), first) - 1, "ret4": c / np.where(slot > 3, lag(c, 4), first) - 1,
             "move": move, "gap": np.broadcast_to(gap, c.shape), "vwap": c / vwap - 1, "from_high": c / high - 1, "from_low": c / low - 1, "prior_high": c / ph - 1, "prior_low": c / pl - 1,
             "prior_close": c / pc - 1, "bar_place": (c - l) / (h - l), "bar_size": (h - l) / c / swing, "rsi": rsi, "averages": e9 / e21 - 1, "swing": swing, "narrow": narrow,
             "volume": rel, "volume_day": rel_day, "market": market, "market4": market4, "sector": sector, "against": against, "against_sector": move - sector,
             "vix": np.broadcast_to(vix_prev[None, :, None], c.shape), "vix_move": np.broadcast_to((vix / vix_prev[:, None] - 1)[None], c.shape),
             "ret1d": prev(ret1), "ret5d": prev(ret5), "ret20d": prev(ret20), "trend50": prev(m50), "trend200": prev(m200), "day_range": prev(wide), "oi1": prev(oi1), "oi5": prev(oi5),
             "premium": prev(near / dc - 1), "results": np.broadcast_to(results[:, :, None], c.shape),
             "weekday": np.broadcast_to(np.array([pd.Timestamp(d).weekday() for d in days])[None, :, None], c.shape)}
        breadth = np.nanmean(np.where(np.isnan(c), np.nan, c > vwap), axis=0)
        X["breadth"] = np.broadcast_to(breadth[None], c.shape)
    X |= {f"is_{k}": p for k, p in P.items()}
    return P, S, X, (o, h, l, c)


def outcomes(prices, target, stop, kind=False, slip=SLIP):
    """Result of buying after each decision bar, as a share of the money used: before charges and slippage, after both, and how it ended.
    `kind` counts the target first when one bar holds both."""
    o, h, l, c = prices
    shape = c.shape
    net, gross, how = np.full(shape, np.nan), np.full(shape, np.nan), np.zeros(shape, np.int8)
    with np.errstate(all="ignore"):
        for d in range(FIRST_DECISION, LAST_DECISION + 1):
            entry = o[:, :, d + 1] * (1 + slip)
            goal, floor_ = entry * (1 + target), entry * (1 - stop)
            sold, end = np.full(entry.shape, np.nan), np.zeros(entry.shape, np.int8)
            for j in range(d + 1, LAST + 1):
                left = np.isnan(sold)
                if j > d + 1:
                    x = left & (o[:, :, j] <= floor_)
                    sold[x], end[x] = o[:, :, j][x] * (1 - slip), 1
                    x = left & (o[:, :, j] >= goal)
                    sold[x], end[x] = o[:, :, j][x], 2
                    left = np.isnan(sold)
                hit, reached = l[:, :, j] <= floor_, h[:, :, j] > goal
                x = left & hit & ~(reached & kind)
                sold[x], end[x] = floor_[x] * (1 - slip), 1
                x = left & reached & (kind | ~hit)
                sold[x], end[x] = goal[x], 2
            x = np.isnan(sold)
            sold[x], end[x] = c[:, :, LAST][x] * (1 - slip), 3
            shares = SIZE / entry
            net[:, :, d] = (shares * sold - SIZE - charges(SIZE, shares * sold)) / SIZE
            clean = np.where(end == 1, sold / (1 - slip), np.where(end == 3, sold / (1 - slip), sold))
            gross[:, :, d] = clean / o[:, :, d + 1] - 1
            how[:, :, d] = end
    bad = np.isnan(c[:, :, LAST])
    net[bad], gross[bad] = np.nan, np.nan
    return net, gross, how


def first_only(p):
    """The first signal of the day in each stock, among the bars on which a decision is allowed."""
    q = np.zeros(p.shape, bool)
    q[:, :, FIRST_DECISION:LAST_DECISION + 1] = p[:, :, FIRST_DECISION:LAST_DECISION + 1]
    return q & (np.cumsum(q, axis=2) == 1)


def by_day(values, day):
    """Average trade, and t from the daily totals, because trades on one day rise and fall together."""
    ok = ~np.isnan(values)
    values, day = values[ok], day[ok]
    if len(values) < 30:
        return {"trades": int(len(values))}
    mean = values.mean()
    sums = np.bincount(day, weights=values - mean)
    days = np.unique(day)
    error = np.sqrt((sums[days] ** 2).sum() * len(days) / (len(days) - 1)) / len(values)
    return {"trades": int(len(values)), "average": float(mean * 100), "t": float(mean / error)}


def describe(signal, out, years, year):
    net, gross, how = out
    a, d, k = np.where(signal & np.isin(years, year)[None, :, None])
    r = by_day(net[a, d, k], d)
    if "average" in r:
        ends = how[a, d, k][~np.isnan(net[a, d, k])]
        r |= {"before_costs": float(np.nanmean(gross[a, d, k]) * 100), "won": float((net[a, d, k] > 0).mean() * 100), "target": float((ends == 2).mean() * 100),
              "stop": float((ends == 1).mean() * 100), "time": float((ends == 3).mean() * 100)}
    return r


def pick(score, floor_, net, days_mask, most=5):
    """At most five trades a day, taken as they come: at each quarter hour the highest scores first, one trade a day in each stock."""
    chosen = []
    for d in np.where(days_mask)[0]:
        used, room = set(), most
        for k in range(FIRST_DECISION, LAST_DECISION + 1):
            x = score[:, d, k]
            for a in np.argsort(-np.nan_to_num(x, nan=-9)):
                if not room or not x[a] > floor_:
                    break
                if a not in used and not np.isnan(net[a, d, k]):
                    used.add(a)
                    chosen.append((a, d, k))
                    room -= 1
            if not room:
                break
    return tuple(np.array(chosen, int).T) if chosen else (np.array([], int),) * 3


def main():
    stage, t0 = sys.argv[1], time.time()
    say = lambda *x: print(f"[{time.time() - t0:.0f}s]", *x, flush=True)
    ins, stocks, days, row, id_of, g = load()
    years = np.array([int(d[:4]) for d in days])
    P, S, X, prices = build(stocks, days, row, id_of, g)
    say("sessions", len(days), "stock-days", int((~np.isnan(prices[3][:, :, 0])).sum()))
    outs = {k: outcomes(prices, *e) for k, e in EXITS.items()}
    periods = {"learn": (2023, 2024), "choose": (2025,)} | ({"check": (2026,)} if stage == "check" else {})
    everything = np.zeros(prices[3].shape, bool)
    everything[:, :, FIRST_DECISION:LAST_DECISION + 1] = True
    signals = {k: first_only(p) for k, p in P.items()}
    report = {"cost": float(charges(SIZE, SIZE) / SIZE * 100), "slip": SLIP * 100, "size": SIZE, "until": days[-1], "main": MAIN, "exits": list(EXITS), "patterns": [], "supports": []}
    report["any_time"] = {e: {q: describe(everything, outs[e], years, y) for q, y in periods.items()} for e in EXITS}
    generous = outcomes(prices, *EXITS[MAIN], kind=True)
    for k, name in PATTERNS.items():
        r = {"key": k, "name": name, "results": {e: {q: describe(signals[k], outs[e], years, y) for q, y in periods.items()} for e in EXITS},
             "generous": {q: describe(signals[k], generous, years, y) for q, y in periods.items()}}
        m = r["results"][MAIN]
        r["passes"] = all(m[q].get("average", -1) > 0 for q in periods) and m["learn"].get("t", 0) >= 2
        report["patterns"].append(r)
    union = np.logical_or.reduce(list(signals.values()))
    report["all_patterns"] = {q: describe(union, outs[MAIN], years, y) for q, y in periods.items()}
    count = sum(s.astype(np.int8) for s in S.values())
    for k, name in SUPPORTS.items():
        report["supports"].append({"key": k, "name": name, "with": {q: describe(union & S[k], outs[MAIN], years, y) for q, y in periods.items()},
                                   "without": {q: describe(union & ~S[k], outs[MAIN], years, y) for q, y in periods.items()}})
    report["support_count"] = [{"count": n, **{q: describe(union & (count == n), outs[MAIN], years, y) for q, y in periods.items()}} for n in range(8)]
    say("patterns done")

    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    names = list(X)
    where = everything & ~np.isnan(prices[3]) & (np.arange(len(days)) >= 25)[None, :, None]
    a, d, k = np.where(where)
    F = np.stack([np.asarray(X[n])[a, d, k] for n in names], axis=1).astype(np.float32)
    F[~np.isfinite(F)] = np.nan
    train = np.isin(years[d], (2023, 2024))
    lo, hi = np.nanpercentile(F[train][::7], [1, 99], axis=0)
    middle = np.nanmedian(F[train][::7], axis=0)
    Z = np.clip(np.where(np.isnan(F), middle, F), lo, hi)
    mu, sd = Z[train].mean(0), Z[train].std(0) + 1e-9
    Z = (Z - mu) / sd
    say("rows", len(F), "for learning", int(train.sum()), "inputs", len(names))
    models, picks = [], {}
    for e in EXITS:
        y = outs[e][0][a, d, k]
        use = train & ~np.isnan(y)
        for kind, model, inputs in (("Simple weights", Ridge(alpha=1000.0), Z),
                                    ("Decision trees", HistGradientBoostingRegressor(max_iter=250, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=2000, l2_regularization=10, early_stopping=False, random_state=1), F)):
            model.fit(inputs[use], y[use])
            guess = model.predict(inputs)
            score = np.full(where.shape, np.nan)
            score[a, d, k] = guess
            for rule, limit in (("expects a gain after costs", 0.0), ("best 1% of moments", float(np.percentile(guess[train], 99)))):
                got = pick(score, limit, outs[e][0], np.isin(years, (2025, 2026) if stage == "check" else (2025,)))
                mask = np.zeros(where.shape, bool)
                mask[got] = True
                r = {"model": kind, "exit": e, "rule": rule, **{q: describe(mask, outs[e], years, w) for q, w in periods.items() if q != "learn"}}
                c = np.corrcoef(guess[(years[d] == 2025) & ~np.isnan(y)], y[(years[d] == 2025) & ~np.isnan(y)])[0, 1]
                r["agreement"] = float(c)
                models.append(r)
                picks[len(models) - 1] = (mask, e)
            say(kind, e)
    good = [n for n, r in enumerate(models) if r["choose"].get("trades", 0) >= 200]
    best = max(good, key=lambda n: models[n]["choose"].get("average", -9)) if good else None
    if stage == "check":  # only the chosen model may look at 2026
        for n, r in enumerate(models):
            if n != best:
                r.pop("check")
        if best is not None:
            mask, e = picks[best]
            aa, dd, kk = np.where(mask & (years == 2026)[None, :, None])
            net = outs[e][0][aa, dd, kk]
            report["best_months"] = [{"month": m, "trades": int(x.size), "average": float(x.mean() * 100)} for m in sorted({days[q][:7] for q in dd}) if (x := net[[days[q][:7] == m for q in dd]]).size]
    report |= {"models": models, "best": best, "inputs": len(names)}
    (DATA / f"report-{stage}.json").write_text(json.dumps(report))
    say("saved")


if __name__ == "__main__":
    main()
