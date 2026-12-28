"""Do candlestick patterns help? 11 bullish patterns and their 11 bearish mirror images, on 15-minute and daily bars.

PLAN (written 29 December 2026, before any result of this file)
* Data, costs and periods as in named_strategies.py: today's Nifty 100 companies since January 2023, Zerodha charges on 1 lakh, 0.05% lost on every order.
* A pattern is known when its last bar closes. The trade starts at the next open. The stop is the pattern's lowest low (highest high for a short sale),
  the target is twice that risk. Trades with a risk under 0.1% are left out. If one bar holds both stop and target, the stop counts.
  15-minute bars: bought or sold short, decided 09:45 to 14:30, out by 15:15. Daily bars: bought only, out after at most 10 sessions.
* "Long" means a body larger than the average body of the 14 bars before; "small" means under half of it. A reversal pattern needs a fall first:
  the close before it is below the average of the last 10 closes. Bearish patterns are the same rules turned upside down.
* Every signal counts as a trade. A trade that meets a day with a bad bar or a demerger is left out.
* A pattern passes on the usual terms: money after costs in 2023-24, in 2025 and in 2026, with t of 3 or more (by day, or by month on daily bars);
  daily ones must also beat holding all the companies over the same days in each period. 33 tests are made and all years had been seen before.
* Compared with: the same trade on randomly chosen bars that also follow a fall (stop at the low of the last 2 bars), so the pattern itself is judged.
* Shown but deciding nothing: other exits, five kinds of support, waiting for the next bar to confirm, and what followed bearish patterns on daily bars.

Run: python candles.py [data folder]   (same CSV files as named_strategies.py)
"""
import json
import sys

import numpy as np
import pandas as pd

sys.argv = [sys.argv[0], *(sys.argv[1:] or ["/data"])]
import named_strategies as N  # noqa: E402
from named_strategies import DATA, LAST, PERIODS, SIZE, SLIP, SLOTS, day_charges, delivery_charges, prev, roll, tvalue  # noqa: E402

# key: (bullish name, bearish name, bars in the pattern)
PATTERNS = {
    "hammer": ("Hammer", "Shooting star", 1), "inverted": ("Inverted hammer", "Hanging man", 1), "doji": ("Dragonfly doji", "Gravestone doji", 1),
    "engulfing": ("Bullish engulfing", "Bearish engulfing", 2), "piercing": ("Piercing line", "Dark cloud cover", 2), "harami": ("Bullish harami", "Bearish harami", 2),
    "tweezer": ("Tweezer bottom", "Tweezer top", 2), "star": ("Morning star", "Evening star", 3), "three": ("Three white soldiers", "Three black crows", 3),
    "marubozu": ("Bullish marubozu", "Bearish marubozu", 1), "inside": ("Inside bar, broken upwards", "Inside bar, broken downwards", 3)}
EXITS = {"Target twice the risk": 2.0, "Target equal to the risk": 1.0, "Target three times the risk": 3.0, "No target": None}
MAIN, HOLD = "Target twice the risk", 10
SUPPORTS = {"heavy": "Volume at least 1.5 times the usual", "low": "At the lowest low (or highest high) of 20 bars", "market": "Nifty 100 moving the same way",
            "trend": "50-day trend the same way", "oi": "Open interest building the same way"}


def flip(bars, side):
    """Prices upside down for short sales, so that every rule is written once."""
    o, h, l, c = bars
    return bars if side > 0 else (-o, -l, -h, -c)


def patterns(bars):
    o, h, l, c = bars
    with np.errstate(all="ignore"):
        body, size = abs(c - o), h - l
        usual = prev(roll(body, 14, "mean", 12))
        long, small, up, down = body > usual, body < usual / 2, c > o, c < o
        top, bottom = np.maximum(o, c), np.minimum(o, c)
        above, below = h - top, bottom - l
        fell = c < roll(c, 10, "mean", 8)
        P = lambda x, k=1: np.concatenate([np.zeros((len(x), k), x.dtype) if x.dtype == bool else np.full((len(x), k), np.nan), x[:, :-k]], axis=1)
        after = lambda k: P(fell, k)  # it had fallen before a pattern of k bars
        o1, c1, h1, l1 = P(o), P(c), P(h), P(l)
        middle = (o1 + c1) / 2
        big = size > .8 * prev(roll(size, 14, "mean", 12))
        out = {
            "hammer": after(1) & big & (body <= size / 3) & (below >= 2 * body) & (above <= .1 * size),
            "inverted": after(1) & big & (body <= size / 3) & (above >= 2 * body) & (below <= .1 * size),
            "doji": after(1) & big & (body <= .1 * size) & (below >= .6 * size) & (above <= .1 * size),
            "engulfing": after(2) & P(down) & up & (o <= c1) & (c >= o1) & (body > P(body)) & long,
            "piercing": after(2) & P(down & long) & up & (o <= c1) & (c > middle) & (c < o1),
            "harami": after(2) & P(down & long) & up & small & (o >= c1) & (c <= o1),
            "tweezer": after(2) & P(down) & up & (abs(l - l1) <= .05 * size),
            "star": after(3) & P(down & long, 2) & P(small) & up & (c > (P(o, 2) + P(c, 2)) / 2),
            "three": after(3) & up & P(up) & P(up, 2) & long & P(long) & P(long, 2) & (c > c1) & (c1 > P(c, 2)) & (o <= c1) & (o1 <= P(c, 2)) & (above <= .25 * size) & P(above <= .25 * size),
            "marubozu": up & (body >= .9 * size) & (body > 1.5 * usual),
            "inside": P(h, 1) <= P(h, 2)}
        out["inside"] = out["inside"] & (l1 >= P(l, 2)) & (c > P(h, 2)) & up
    return out


def lowest(bars, k):
    return roll(bars[2], k, "min")


def play(bars, a, t, stop, times, end, target_first=False):
    """Results of buying at the open after bar t, for many signals at once: entry, exit, how (1 stop, 2 target, 3 time), exit bar, sold at the open."""
    o, h, l, c = bars
    n = len(a)
    buy = o[a, t + 1]
    goal = buy + (times * (buy - stop) if times else np.inf)
    sold, how, when, opened, broken = np.full(n, np.nan), np.zeros(n, int), np.zeros(n, int), np.zeros(n, bool), np.isnan(buy)
    for s in range(int((end - t).max())):
        j = np.minimum(t + 1 + s, end)
        live = np.isnan(sold) & ~broken & (t + 1 + s <= end)
        if not live.any():
            break
        O, H, L, C = o[a, j], h[a, j], l[a, j], c[a, j]
        broken |= live & np.isnan(O)
        live &= ~broken

        def done(x, price, kind, at_open):
            sold[x], how[x], when[x], opened[x] = price[x], kind, j[x], at_open
            live[x] = False
        if s:
            done(live & (O <= stop), O, 1, True)
            done(live & (O >= goal), O, 2, True)
        first, second = ((H > goal, goal, 2), (L <= stop, stop, 1))[:: 1 if target_first else -1]
        done(live & first[0], first[1], first[2], False)
        done(live & second[0], second[1], second[2], False)
        done(live & (j == end), C, 3, False)
    return buy, sold, how, when, opened


def trades(f, side, a, t, stop, times, target_first=False):
    same = f.kind == "15m"
    T = f.bars[3].shape[1]
    end = (t // SLOTS) * SLOTS + LAST if same else t + HOLD
    ok = end < T
    a, t, stop, end = a[ok], t[ok], stop[ok], end[ok]
    bars = flip(f.bars, side)
    risk = (bars[0][a, t + 1] - stop) / abs(bars[0][a, t + 1])
    ok = risk >= .001
    a, t, stop, end, risk = a[ok], t[ok], stop[ok], end[ok], risk[ok]
    if not len(a):
        return pd.DataFrame()
    buy, sold, how, when, opened = play(bars, a, t, stop, times, end, target_first)
    ok = ~np.isnan(sold)
    a, t, risk, buy, sold, how, when, opened = (x[ok] for x in (a, t, risk, abs(buy), abs(sold), how, when, opened))
    first, last = buy * (1 + side * SLIP), sold * (1 - side * SLIP)
    other = SIZE / first * last
    b, s = (np.full(len(a), float(SIZE)), other) if side > 0 else (other, np.full(len(a), float(SIZE)))
    net = (s - b - (day_charges if same else delivery_charges)(b, s)) / SIZE
    market = np.where(opened, f.everyone[0][when], f.everyone[1][when]) / f.everyone[0][t + 1] - 1
    return pd.DataFrame({"a": a, "t": t, "gross": side * (sold / buy - 1), "net": net, "excess": net - side * market, "risk": risk, "how": how, "bars": when - t, "year": f.year[t + 1], "group": (f.day if same else f.month)[t + 1]})


def describe(x):
    if len(x) < 5:
        return {"trades": len(x)}
    won, lost = x.net[x.net > 0], x.net[x.net <= 0]
    return {"trades": len(x), "before": x.gross.mean() * 100, "after": x.net.mean() * 100, "excess": x.excess.mean() * 100, "won": (x.net > 0).mean() * 100, "win": won.mean() * 100 if len(won) else 0.0,
            "loss": lost.mean() * 100 if len(lost) else 0.0, "risk": x.risk.mean() * 100, "target": (x.how == 2).mean() * 100, "stop": (x.how == 1).mean() * 100, "bars": x.bars.mean(), "t": tvalue(x.net, x.group), "t_before": tvalue(x.gross, x.group)}


def periods(x):
    return {p: describe(x[x.year.isin(y)]) for p, y in PERIODS.items()} if len(x) else {p: {"trades": 0} for p in PERIODS}


def allowed(f, x):
    """Bars on which a decision may be made."""
    x = x.copy()
    x[:, -1] = False
    if f.kind == "15m":
        slot = np.arange(x.shape[1]) % SLOTS
        x[:, (slot < 1) | (slot > 20)] = False
    return x


def main():
    F, stocks, days, every = N.frames()
    report = {"until": str(days[-1]), "slip": SLIP * 100, "charges": {"day": float(day_charges(SIZE, SIZE) / SIZE * 100), "days": float(delivery_charges(SIZE, SIZE) / SIZE * 100)}, "main": MAIN, "rows": [], "groups": []}
    keep, rng = {}, np.random.default_rng(1)
    for kind, side in (("15m", 1), ("15m", -1), ("day", 1)):
        f, group, warn = F[kind], [], []
        bars = flip(f.bars, side)
        P = patterns(bars)
        low20 = lowest(bars, 20)
        S = f.supports[side]
        for key, (good, bad, k) in PATTERNS.items():
            x, stop = allowed(f, P[key]), lowest(bars, k)
            a, t = np.where(x)
            main_ = trades(f, side, a, t, stop[a, t], EXITS[MAIN])
            row = {"key": key, "kind": kind, "side": side, "name": good if side > 0 else bad, "all": describe(main_), "periods": periods(main_),
                   "exits": [{"name": e, **describe(trades(f, side, a, t, stop[a, t], m))} for e, m in EXITS.items() if e != MAIN]}
            row["passes"] = all(v.get("after", -1) > 0 and (kind == "15m" or v["excess"] > 0) for v in row["periods"].values()) and (row["all"].get("t") or 0) >= 3
            report["rows"].append(row)
            main_["low"] = low20[main_.a, main_.t] >= stop[main_.a, main_.t]
            for q in ("heavy", "market", "trend", "oi"):
                main_[q] = np.broadcast_to(S[q], x.shape)[main_.a, main_.t]
            main_["key"], main_["name"] = key, row["name"]
            # wait one bar: it must close above the pattern's highest high
            high = roll(bars[1], k, "max")
            y = np.zeros(x.shape, bool)
            y[:, 1:] = x[:, :-1] & (bars[3][:, 1:] > high[:, :-1])
            if kind == "15m":
                y[:, np.arange(y.shape[1]) % SLOTS < 2] = False
            a, t = np.where(allowed(f, y))
            wait = trades(f, side, a, t, np.minimum(stop[a, t - 1], bars[2][a, t]), EXITS[MAIN])
            row["confirmed"] = describe(wait)
            group.append(main_)
            warn.append(wait)
        g = pd.concat(group)
        keep[f"{kind}{side}"] = g
        # the same trade on randomly chosen bars after a fall
        with np.errstate(all="ignore"):
            fell = prev((bars[3] < roll(bars[3], 10, "mean", 8)).astype(float)) == 1
        a, t = np.where(allowed(f, fell))
        pick = rng.permutation(len(a))[:200_000]
        a, t = a[pick], t[pick]
        plain = trades(f, side, a, t, lowest(bars, 2)[a, t], EXITS[MAIN])
        a, t, st = g.a.to_numpy(), g.t.to_numpy(), None
        five = g[g.heavy & g.low & g.market & g.trend & g.oi]
        report["groups"].append({"kind": kind, "side": side, "all": describe(g), "periods": periods(g), "random": describe(plain), "random_periods": periods(plain), "confirmed": describe(pd.concat(warn)),
                                 "supports": [{"name": n, "with": describe(g[g[q]]), "without": describe(g[~g[q]])} for q, n in SUPPORTS.items()], "all_supports": describe(five), "all_supports_periods": periods(five),
                                 "four": describe(four := g[g.heavy & g.low & g.market & g.trend]), "four_periods": periods(four)})
    # bearish patterns on daily bars: what came next, against all companies, bought at the next open
    f = F["day"]
    P = patterns(flip(f.bars, -1))
    o = f.bars[0]
    report["warnings"] = []
    for key, (_, bad, _) in PATTERNS.items():
        a, t = np.where(allowed(f, P[key]))
        ok = t + 1 + HOLD < o.shape[1]
        a, t = a[ok], t[ok]
        r = {"name": bad, "signals": len(a)}
        for n in (5, HOLD):
            x = o[a, t + 1 + n] / o[a, t + 1] - f.everyone[0][t + 1 + n] / f.everyone[0][t + 1]
            good = ~np.isnan(x)
            r[str(n)] = {"move": float(x[good].mean() * 100), "t": tvalue(x[good], f.month[t + 1][good]), "years": [float(x[good & np.isin(f.year[t + 1], y)].mean() * 100) for y in PERIODS.values()]}
        report["warnings"].append(r)
    (DATA / "candles.json").write_text(json.dumps(report, default=float))
    pd.concat(keep).to_csv(DATA / "candle-trades.csv")


if __name__ == "__main__":
    main()
