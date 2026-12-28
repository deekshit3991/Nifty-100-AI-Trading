"""Do EMA 9/18 crossovers, mean reversion and VWAP strategies earn money after costs, traded the way they are usually taught?

PLAN (written 28 December 2026, before any result of this file)
* Part one tested a 9/21 crossover, two VWAP patterns and an RSI rebound, bought only, with fixed targets and stops. New here:
  each strategy leaves by its own rule, same-day strategies are also sold short, and some run on daily bars.
* A decision uses finished bars only and is carried out at the next bar's open. One position at a time in each stock.
* Same-day strategies decide until 14:30 and are out by 15:15. Overnight strategies are bought only, because shares cannot be
  held short overnight. A trade that meets a day with a bad bar or a demerger is left out.
* Costs on 1 lakh a trade: Zerodha's intraday or delivery charges, plus 0.05% lost on every order.
* 16 strategies, listed below with their settings. The settings are the textbook ones and are not tuned.
* All years had been seen in earlier studies, so nothing here is a clean final check and the bar is higher. A strategy passes if the
  average trade makes money after costs in 2023-24, in 2025 and in 2026, with t of 3 or more over all years (counted by day,
  or by month for overnight trades). An overnight strategy must also beat holding all the companies over the same hours in each period.
* Shown but deciding nothing: four kinds of support, and four other pairs of average lengths.

Run: python named_strategies.py [data folder]   (same CSV files as intraday_study.py, with the open added to daily.csv)
"""
import json
import sys
import time

import numpy as np
import pandas as pd

sys.argv = [sys.argv[0], "check", *(sys.argv[1:] or ["/data"])]  # intraday_study reads its data folder from the second place
from intraday_study import DATA, LAST, SIZE, SLIP, charges as day_charges, load  # noqa: E402
from intraday_study_2 import charges as delivery_charges  # noqa: E402

SLOTS = LAST + 1
PERIODS = {"learn": (2023, 2024), "choose": (2025,), "check": (2026,)}
OTHER_LENGTHS = ((5, 20), (9, 21), (12, 26), (20, 50))
# key: (family, name, how it leaves, 15-minute or daily bars, side, same day, stop, longest hold in bars, first decision slot)
RULES = {
    "ema_day_buy": ("EMA crossover", "EMA 9 crosses above EMA 18", "When it crosses back, or at 15:15", "15m", 1, True, None, None, 0),
    "ema_day_short": ("EMA crossover", "EMA 9 crosses below EMA 18, sold short", "When it crosses back, or at 15:15", "15m", -1, True, None, None, 0),
    "ema_swing": ("EMA crossover", "EMA 9 crosses above EMA 18, held overnight", "When it crosses back", "15m", 1, False, None, None, 0),
    "ema_daily": ("EMA crossover", "EMA 9 crosses above EMA 18 on daily bars", "When it crosses back", "day", 1, False, None, None, 0),
    "ema_daily_trend": ("EMA crossover", "The same, only above the 200-day average", "When it crosses back", "day", 1, False, None, None, 0),
    "band_day_buy": ("Mean reversion", "Falls below the lower Bollinger band", "At the 20-bar average, 1% stop, or 15:15", "15m", 1, True, .01, None, 0),
    "band_day_short": ("Mean reversion", "Rises above the upper Bollinger band, sold short", "At the 20-bar average, 1% stop, or 15:15", "15m", -1, True, .01, None, 0),
    "market_day_buy": ("Mean reversion", "Falls 1.5% behind the Nifty 100 today", "When half the gap closes, 1% stop, or 15:15", "15m", 1, True, .01, None, 1),
    "market_day_short": ("Mean reversion", "Gets 1.5% ahead of the Nifty 100 today, sold short", "When half the gap closes, 1% stop, or 15:15", "15m", -1, True, .01, None, 1),
    "band_daily": ("Mean reversion", "Falls below the lower Bollinger band on daily bars", "At the 20-day average, or after 20 sessions", "day", 1, False, None, 20, 0),
    "rsi2_daily": ("Mean reversion", "2-day RSI below 10, above the 200-day average", "Above the 5-day average, or after 10 sessions", "day", 1, False, None, 10, 0),
    "vwap_trend_buy": ("VWAP", "Closes above VWAP", "Closes below VWAP, or at 15:15", "15m", 1, True, None, None, 1),
    "vwap_trend_short": ("VWAP", "Closes below VWAP, sold short", "Closes above VWAP, or at 15:15", "15m", -1, True, None, None, 1),
    "vwap_fade_buy": ("VWAP", "Falls 2 deviations below VWAP", "Back at VWAP, 1% stop, or 15:15", "15m", 1, True, .01, None, 3),
    "vwap_fade_short": ("VWAP", "Rises 2 deviations above VWAP, sold short", "Back at VWAP, 1% stop, or 15:15", "15m", -1, True, .01, None, 3),
    "vwap_daily": ("VWAP", "Closes above the 20-day VWAP on daily bars", "Closes below it", "day", 1, False, None, None, 0),
}
SUPPORTS = {"heavy": "Volume at least 1.5 times the usual", "market": "Nifty 100 moving the same way", "trend": "50-day trend the same way", "oi": "Open interest building the same way over 5 days"}


def roll(x, n, how, least=None):
    return getattr(pd.DataFrame(x.T).rolling(n, min_periods=least or n), how)().to_numpy().T


def ema(x, n):
    return pd.DataFrame(x.T).ewm(span=n, adjust=False, min_periods=n * 3).mean().to_numpy().T


def prev(x, n=1):
    out = np.full(x.shape, np.nan)
    out[:, n:] = x[:, :-n]
    return out


def begins(now):
    """True only on the first bar of a run."""
    out = now.copy()
    out[:, 1:] &= ~now[:, :-1]
    out[:, 0] = False
    return out


def crossed(fast, slow):
    ok = ~np.isnan(prev(fast)) & ~np.isnan(prev(slow))
    return ok & (fast > slow) & (prev(fast) <= prev(slow)), ok & (fast < slow) & (prev(fast) >= prev(slow))


def simulate(bars, enter, leave, side, same_day, stop, longest, first):
    """Every trade of one strategy as (stock, decision bar, entry bar, exit bar, entry price, exit price, how it ended, exit was at the open)."""
    o, h, l, c = bars
    n, T = c.shape
    held, wait_in, wait_out = np.zeros(n, bool), np.zeros(n, bool), np.zeros(n, bool)
    price, since = np.full(n, np.nan), np.zeros(n, int)
    out = []

    def close(who, t, at, how, opened):
        for a in np.where(who)[0]:
            if at[a] == at[a]:
                out.append((a, since[a] - 1, since[a], t, price[a], at[a], how, opened))
        held[who] = wait_out[who] = False

    for t in range(T):
        slot = t % SLOTS if same_day else 0
        gone = held & np.isnan(o[:, t])
        held[gone] = wait_out[gone] = False  # left out
        if (x := held & wait_out).any():
            close(x, t, o[:, t], "rule", True)
        x = wait_in & ~held & ~np.isnan(o[:, t])
        held |= x
        price[x], since[x] = o[x, t], t
        wait_in[:] = False
        if stop and held.any():
            level = price * (1 - side * stop)
            x = held & (since < t) & (side * (o[:, t] - level) <= 0)
            if x.any():
                close(x, t, o[:, t], "stop", True)
            x = held & (side * ((l if side > 0 else h)[:, t] - level) <= 0)
            if x.any():
                close(x, t, level, "stop", False)
        if same_day and slot == LAST:
            if held.any():
                close(held.copy(), t, c[:, t], "time", False)
            continue
        wait_out = held & (leave[:, t] | (t - since + 1 >= longest if longest else False))
        if not same_day or first <= slot <= 20:
            wait_in = enter[:, t] & ~held
    return out


def level(o, c):
    """All companies held equally: its value at each open and each close."""
    with np.errstate(all="ignore"):
        night, inside = np.nan_to_num(np.nanmean(o / prev(c) - 1, axis=0)), np.nan_to_num(np.nanmean(c / o - 1, axis=0))
    at_open, at_close, now = np.empty(len(night)), np.empty(len(night)), 1.0
    for t in range(len(night)):
        at_open[t] = now = now * (1 + night[t])
        at_close[t] = now = now * (1 + inside[t])
    return at_open, at_close


def table(raw, side, same_day, everyone, year, group):
    if not raw:
        return pd.DataFrame(columns=["a", "at", "gross", "net", "excess", "year", "group", "bars", "how"])
    a, at, i, j, buy, sell, how, opened = map(np.array, zip(*raw))
    first, last = buy * (1 + side * SLIP), sell * (1 - side * SLIP)
    size = SIZE / first
    bought, sold = (np.full(len(a), float(SIZE)), size * last) if side > 0 else (size * last, np.full(len(a), float(SIZE)))
    net = (sold - bought - (day_charges if same_day else delivery_charges)(bought, sold)) / SIZE
    others = np.where(opened, everyone[0][j], everyone[1][j]) / everyone[0][i] - 1
    return pd.DataFrame({"a": a, "at": at, "gross": side * (sell / buy - 1), "net": net, "excess": net - side * others, "year": year[i], "group": group[i], "bars": j - i, "how": how})


def tvalue(x, group):
    if len(x) < 30:
        return None
    sums = pd.Series(np.asarray(x) - np.mean(x)).groupby(np.asarray(group)).sum()
    k = len(sums)
    return float(np.mean(x) / (np.sqrt((sums ** 2).sum() * k / (k - 1)) / len(x))) if k > 1 else None


def describe(t):
    if len(t) < 5:
        return {"trades": len(t)}
    won, lost = t.net[t.net > 0], t.net[t.net <= 0]
    return {"trades": len(t), "before": t.gross.mean() * 100, "after": t.net.mean() * 100, "won": (t.net > 0).mean() * 100, "win": won.mean() * 100 if len(won) else 0.0,
            "loss": lost.mean() * 100 if len(lost) else 0.0, "excess": t.excess.mean() * 100, "t": tvalue(t.net, t.group), "t_before": tvalue(t.gross, t.group), "bars": t.bars.mean()}


class Frame:
    """Bars of one length with all signals and supports. `cut` hides everything after that session, to prove no later data is used."""

    def __init__(self, kind, o, h, l, c, v, market, trend, oi, days):
        self.kind, self.bars, per = kind, (o, h, l, c), len(days) and c.shape[1] // len(days)
        n, T = c.shape
        self.year, self.day = np.repeat([int(d[:4]) for d in days], per), np.repeat(np.arange(len(days)), per)
        self.month = np.repeat([int(d[:4]) * 12 + int(d[5:7]) for d in days], per)
        self.everyone = level(o, c)
        E, X = {}, {}
        with np.errstate(all="ignore"):
            mean, sd = roll(c, 20, "mean", 16), roll(c, 20, "std", 16)
            low, high = c < mean - 2 * sd, c > mean + 2 * sd
            self.lengths = {f"{a}/{b}": crossed(ema(c, a), ema(c, b)) for a, b in ((9, 18), *OTHER_LENGTHS)}
            up, down = self.lengths["9/18"]
            tp = (h + l + c) / 3
            if kind == "15m":
                E |= {"ema_day_buy": up, "ema_day_short": down, "ema_swing": up, "band_day_buy": begins(low), "band_day_short": begins(high)}
                X |= {"ema_day_buy": down, "ema_day_short": up, "ema_swing": down, "band_day_buy": c >= mean, "band_day_short": c <= mean}
                D = lambda x: np.nancumsum(x.reshape(n, -1, SLOTS), axis=2).reshape(n, T)
                vol = D(v)
                vwap = D(tp * v) / vol
                away = (c - vwap) / np.sqrt(np.maximum(D(tp * tp * v) / vol - vwap ** 2, 0))
                slot = np.arange(T) % SLOTS
                start = slot == 1  # the first decision of the day may take the side the price is already on
                above, below = c > vwap, c < vwap
                E |= {"vwap_trend_buy": begins(above) | (above & start), "vwap_trend_short": begins(below) | (below & start),
                      "vwap_fade_buy": begins(away <= -2) & (slot >= 3), "vwap_fade_short": begins(away >= 2) & (slot >= 3)}
                X |= {"vwap_trend_buy": below, "vwap_trend_short": above, "vwap_fade_buy": c >= vwap, "vwap_fade_short": c <= vwap}
                gap = c / np.repeat(o[:, ::SLOTS], SLOTS, axis=1) - 1 - market
                E |= {"market_day_buy": begins(gap <= -.015), "market_day_short": begins(gap >= .015)}
                X |= {"market_day_buy": gap >= -.0075, "market_day_short": gap <= .0075}
                usual = np.stack([prev(roll(v[:, k::SLOTS], 20, "mean", 16)) for k in range(SLOTS)], axis=2).reshape(n, T)
            else:
                m200, m5 = roll(c, 200, "mean", 190), roll(c, 5, "mean")
                change = pd.DataFrame(c.T).diff()
                gain, fall = change.clip(lower=0).ewm(alpha=.5, min_periods=20).mean(), (-change.clip(upper=0)).ewm(alpha=.5, min_periods=20).mean()
                rsi = (100 - 100 / (1 + gain / fall)).to_numpy().T
                vwap = roll(tp * v, 20, "sum", 16) / roll(np.where(np.isnan(tp), np.nan, v), 20, "sum", 16)
                over, under = crossed(c, vwap)
                E |= {"ema_daily": up, "ema_daily_trend": up & (c > m200), "band_daily": begins(low), "rsi2_daily": begins(rsi < 10) & (c > m200), "vwap_daily": over}
                X |= {"ema_daily": down, "ema_daily_trend": down, "band_daily": c >= mean, "rsi2_daily": c > m5, "vwap_daily": c < vwap}
                usual = prev(roll(v, 20, "mean", 16))
            self.enter, self.leave = E, X
            s = lambda side: {"heavy": v / usual >= 1.5, "market": side * np.broadcast_to(market, c.shape) > 0, "trend": side * trend > 0, "oi": (oi[0] > .03) & (side * oi[1] > 0)}
            self.supports = {1: s(1), -1: s(-1)}

    def trades(self, key, lengths=None):
        _, _, _, _, side, same_day, stop, longest, first = RULES[key]
        enter, leave = (self.enter[key], self.leave[key]) if not lengths else self.lengths[lengths][::side]
        return table(simulate(self.bars, enter, leave, side, same_day, stop, longest, first), side, same_day, self.everyone, self.year, self.day if same_day else self.month)


def frames(cut=None):
    ins, stocks, days, row, id_of, g = load()
    n = len(stocks)
    d = pd.read_csv(DATA / "daily.csv")
    every = sorted(d[d.i == id_of["NIFTY 100"]].d.unique())
    if cut:
        keep = days <= cut
        days, every = days[keep], [x for x in every if x <= cut]
        g = {k: x[:, keep] for k, x in g.items()}
        d = d[d.d <= cut]
    at = {x: k for k, x in enumerate(every)}
    d = d[d.i.isin(row) & d.d.isin(at)]
    daily = {}
    for x in "ohlcv":
        t = np.full((len(row), len(every)), np.nan)
        t[d.i.map(row).to_numpy(), d.d.map(at).to_numpy()] = d[x].to_numpy()
        daily[x] = t
    flags = pd.read_csv(DATA / "flags.csv")
    for i, day in zip(flags.i, flags.d):
        if i in row and day in at:
            for t in daily.values():
                t[row[i], at[day]] = np.nan
    f = pd.read_csv(DATA / "futures.csv")
    f = f[f.i.isin(set(stocks.i)) & f.d.isin(at)]
    oi = np.full((n, len(every)), np.nan)
    oi[f.i.map(row).to_numpy(), f.d.map(at).to_numpy()] = f.oi.to_numpy()
    for i, day, factor in pd.read_csv(DATA / "splits.csv").itertuples(index=False):
        if i in row and row[i] < n:
            oi[row[i], np.array(every) < day] /= factor
    q = row[id_of["NIFTY 100"]]
    o, h, l, c, v = (daily[x][:n] for x in "ohlcv")
    with np.errstate(all="ignore"):
        trend = c / roll(c, 50, "mean", 45) - 1
        built = np.stack([oi / prev(oi, 5) - 1, c / prev(c, 5) - 1])
        index = daily["c"][q][None]
        market = index / roll(index, 20, "mean", 16) - 1
    # daily decisions fall after the close, so that day's own figures are known; same-day decisions use the evening before
    slow = Frame("day", o, h, l, c, v, market, trend, built, every)
    where = np.array([at[x] for x in days])
    spread = lambda x: np.repeat(prev(x)[:, where], SLOTS, axis=1)
    flat = lambda x: g[x][:n].astype(np.float64).reshape(n, -1)
    index = (g["c"][q] / g["o"][q][:, :1] - 1).astype(np.float64).reshape(1, -1)
    fast = Frame("15m", *(flat(x) for x in "ohlcv"), index, spread(trend), np.stack([spread(built[0]), spread(built[1])]), list(days))
    return {"15m": fast, "day": slow}, stocks, days, every


def main():
    start = time.time()
    F, stocks, days, every = frames()
    print(f"[{time.time() - start:.0f}s] sessions", len(days), "daily", len(every), flush=True)
    report = {"until": str(days[-1]), "slip": SLIP * 100, "charges": {"day": float(day_charges(SIZE, SIZE) / SIZE * 100), "days": float(delivery_charges(SIZE, SIZE) / SIZE * 100)}, "rows": []}
    everything = {}
    for key, (family, name, leaves, kind, side, same_day, *_) in RULES.items():
        f = F[kind]
        t = everything[key] = f.trades(key)
        r = {"key": key, "family": family, "name": name, "leaves": leaves, "same_day": same_day, "bars": kind, "all": describe(t),
             "periods": {p: describe(t[t.year.isin(y)]) for p, y in PERIODS.items()}, "endings": t.how.value_counts(normalize=True).mul(100).round(1).to_dict()}
        r["passes"] = all(x.get("after", -1) > 0 and (same_day or x["excess"] > 0) for x in r["periods"].values()) and (r["all"].get("t") or 0) >= 3
        a, k = t["a"].to_numpy(int), t["at"].to_numpy(int)
        s = {q: np.broadcast_to(x, f.bars[3].shape)[a, k] for q, x in f.supports[side].items()}
        r["supports"] = {q: {"with": describe(t[x]), "without": describe(t[~x])} for q, x in s.items()}
        r["every_support"] = describe(t[np.logical_and.reduce(list(s.values()))])
        if key in ("ema_day_buy", "ema_day_short", "ema_swing", "ema_daily"):
            r["lengths"] = {f"{x}/{y}": describe(f.trades(key, f"{x}/{y}")) for x, y in OTHER_LENGTHS}
        report["rows"].append(r)
        print(f"[{time.time() - start:.0f}s]", key, flush=True)
    (DATA / "named.json").write_text(json.dumps(report, default=float))
    pd.concat(everything).to_csv(DATA / "named-trades.csv")


if __name__ == "__main__":
    main()
