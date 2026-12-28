"""Six daily strategies and a market filter, as listed by the owner. Do they earn money after costs, and more than holding all the companies?

PLAN (written 28 December 2026, before any result of this file)
* Today's Nifty 100 companies, daily bars since January 2023. The 200-day average exists from about October 2023 and 12-month returns
  from January 2024, so the first period is short. Earlier prices of a demerged company are scaled so that the demerger gap disappears.
* Decisions use the finished day and are carried out at the next open. Costs on 1 lakh a trade: Zerodha delivery charges and 0.05% on every order.
  Trades still open at the end are valued at the last close.
* Settings the list leaves open, fixed here: ATR and ADX over 14 days. The first stop is a resting order. The trailing stop is the highest close
  minus 3 ATR (the usual Chandelier distance), never lowered, and acts on the close.
  Pullback: the low came within 1% of the 20- or 50-day average and RSI(14) was at 40 or less in the last 5 days; stop at the lowest low of 10 days;
  the trend has deteriorated on a close below the 200-day average, or below the 50-day average once the price has been above it.
  Contraction: Bollinger bandwidth was in the lowest 20% of 126 days on one of the 5 days before the breakout.
  Ranking: average rank of 3-, 6- and 12-month returns, on the last session of each week; top 15 that beat the Nifty 100 and are above both averages;
  bought on a breakout or pullback signal; sold below rank 30 or at the breakout's stops.
  Mean reversion: RSI(2) was below 10 in the 3 days before a close above the previous day's high; sold at RSI(2) above 70 or at the 20-day average; stop 2 ATR.
  Averages: the first day within 10 sessions of the cross with the close above both and ADX above 20.
* Market filter: Nifty 100 against its 200-day average, and breadth (share of companies above their 50-day average).
  "full": above, breadth over 60%. "none": below, breadth under 40%. Everything else is "some", also the two cases the list does not name.
  High VIX (highest 20% of 126 days) with breadth down 10 points in 10 sessions turns "full" into "some".
* A strategy passes on the same terms as the last study: the average trade makes money after costs and beats holding all the companies over the same
  days, in 2023-24, in 2025 and in 2026, with t of 3 or more by month. All years had been seen, so this is not a clean final check.
* Shown but deciding nothing: results by market state, two variations of each strategy, and accounts of 10 lakh with up to 10 positions of a tenth each
  (5 when the filter says "some", no new ones when it says "none"), taking the best-ranked signals first. The combined account uses the list's own table:
  breakout, pullback, contraction and ranking in "full"; mean reversion, contraction and ranking in "some"; nothing new in "none".

Run: python six_strategies.py [data folder]   (needs daily.csv, instruments.csv, flags.csv)
"""
import json
import sys

import numpy as np
import pandas as pd

sys.argv = [sys.argv[0], "check", *(sys.argv[1:] or ["/data"])]
from intraday_study import DATA, SIZE, SLIP  # noqa: E402
from intraday_study_2 import charges  # noqa: E402
from named_strategies import PERIODS, begins, level, prev, roll, tvalue  # noqa: E402

NAMES = {"breakout": "Momentum breakout", "pullback": "Trend pullback", "contraction": "Volatility contraction breakout", "ranking": "Relative strength ranking",
         "reversion": "Mean reversion", "averages": "50/200-day average crossover"}
STATES = ("full", "some", "none")
COMBINED = {"full": ("breakout", "pullback", "contraction", "ranking"), "some": ("reversion", "contraction", "ranking"), "none": ()}
CAPITAL, SLOTS = 1_000_000, {"full": 10, "some": 5, "none": 0}


def wilder(x, n):
    return pd.DataFrame(x.T).ewm(alpha=1 / n, min_periods=n * 2, adjust=False).mean().to_numpy().T


def rsi(c, n):
    change = c - prev(c)
    up, down = wilder(np.where(np.isnan(change), np.nan, np.maximum(change, 0)), n), wilder(np.where(np.isnan(change), np.nan, np.maximum(-change, 0)), n)
    return 100 * up / (up + down)


def lately(x, n):
    """True if it held on any of the last n days, today included."""
    return np.logical_or.reduce([x] + [np.concatenate([np.zeros((len(x), k), bool), x[:, :-k]], axis=1) for k in range(1, n)])


def before(x):
    return np.concatenate([np.zeros((len(x), 1), bool), x[:, :-1]], axis=1)


class Data:
    def __init__(self, cut=None):
        ins, d = pd.read_csv(DATA / "instruments.csv"), pd.read_csv(DATA / "daily.csv")
        self.stocks = ins[(ins.kind == "stock") & (ins.is_active == "t")].reset_index(drop=True)
        id_of = dict(zip(ins.symbol, ins.i))
        self.days = days = sorted(x for x in d[d.i == id_of["NIFTY 100"]].d.unique() if not cut or x <= cut)
        want = [*self.stocks.i, id_of["NIFTY 100"], id_of["INDIA VIX"]]
        d = d[d.i.isin(want) & d.d.isin(days)]
        a, b = d.i.map({i: k for k, i in enumerate(want)}).to_numpy(), d.d.map({x: k for k, x in enumerate(days)}).to_numpy()
        P = np.full((5, len(want), len(days)), np.nan)
        for k, x in enumerate("ohlcv"):
            P[k, a, b] = d[x].to_numpy()
        for i, x, kind in pd.read_csv(DATA / "flags.csv").itertuples(index=False):
            if kind == "demerger" and i in want and x in days:
                q, t = want.index(i), days.index(x)
                P[:4, q, :t] *= P[0, q, t] / P[3, q, t - 1]
        n = len(self.stocks)
        self.index, vix = P[3, n:n + 1], P[3, n + 1:]
        self.o, self.h, self.l, self.c, self.v = o, h, l, c, v = P[:, :n]
        self.everyone = level(o, c)
        self.year, self.month = np.array([int(x[:4]) for x in days]), np.array([int(x[:4]) * 12 + int(x[5:7]) for x in days])
        with np.errstate(all="ignore"):
            self.m20, self.m50, self.m200 = m20, m50, m200 = roll(c, 20, "mean"), roll(c, 50, "mean", 48), roll(c, 200, "mean", 190)
            pc = prev(c)
            swing = np.fmax(h - l, np.fmax(abs(h - pc), abs(l - pc)))
            self.atr = atr = wilder(swing, 14)
            rise, fall = h - prev(h), prev(l) - l
            plus, minus = np.where((rise > fall) & (rise > 0), rise, 0.0), np.where((fall > rise) & (fall > 0), fall, 0.0)
            plus[np.isnan(rise)], minus[np.isnan(rise)] = np.nan, np.nan
            dp, dm = wilder(plus, 14), wilder(minus, 14)
            adx = wilder(100 * abs(dp - dm) / (dp + dm), 14)
            r2, r14 = rsi(c, 2), rsi(c, 14)
            new_high, heavy = c > prev(roll(h, 20, "max")), v > 1.5 * prev(roll(v, 20, "mean"))
            wide = 4 * roll(c, 20, "std") / m20
            narrow = pd.DataFrame(wide.T).rolling(126, min_periods=120).rank(pct=True).to_numpy().T <= .2
            above = (c > m50) & (c > m200)
            trend = m50 > m200
            back_up = c > prev(h)
            touched = (l <= m20 * 1.01) | (l <= m50 * 1.01)
            pull = (c > m200) & trend & lately(touched, 5) & (r14 > 40) & before(lately(r14 <= 40, 5)) & back_up
            past = [c / prev(c, k) - 1 for k in (63, 126, 252)]
            lead = sum(x - (self.index / prev(self.index, k) - 1) for x, k in zip(past, (63, 126, 252))) / 3
            score = sum(pd.DataFrame(x).rank(pct=True).to_numpy() for x in past)
            place = pd.DataFrame(score).rank(ascending=False).to_numpy()
            week = [pd.Timestamp(x).isocalendar()[:2] for x in days]
            last = np.array([k + 1 == len(days) or week[k + 1] != week[k] for k in range(len(days))])
            if cut or pd.Timestamp(days[-1]).weekday() < 4:
                last[-1] = False  # the week is not over
            held_place = pd.DataFrame(np.where(last, place, np.nan)).ffill(axis=1).to_numpy()
            held_lead = pd.DataFrame(np.where(last, lead, np.nan)).ffill(axis=1).to_numpy()
            self.place = held_place
            top = (held_place <= 15) & (held_lead > 0) & above
            cross = trend & before(m50 <= m200)
            golden = lately(cross, 10) & trend & above & (adx > 20)
            golden &= ~before(lately(golden, 10))
            low10, atr2 = roll(l, 10, "min"), 2 * atr
            never = np.zeros(c.shape, bool)
            over = (r2 > 70) | (c >= m20)
            loud = above & trend & new_high & heavy
            quiet = (c > m200) & before(lately(narrow, 5)) & new_high & heavy
            fell = before(lately(r2 < 10, 3))
            out_rank = held_place > 30
            # signal, first stop (level, or None for 2 ATR below the entry), trailing distance in ATR, leave on the close, leave once the price has been above the 50-day average
            self.rules = {
                "breakout": (loud, None, 3, never, False), "pullback": (pull, low10, None, c < m200, True), "contraction": (quiet, None, 3, never, False),
                "ranking": (top & (loud | quiet | pull), None, 3, out_rank, False), "reversion": ((c > m200) & fell & back_up, None, None, over, False), "averages": (golden, None, 3, ~trend, False)}
            self.other = {
                "breakout": {"Trailing stop of 2 ATR": (loud, None, 2, never, False), "Without the volume rule": (above & trend & new_high, None, 3, never, False)},
                "pullback": {"Trailing stop of 3 ATR instead of the trend exit": (pull, low10, 3, never, False), "Without the RSI rule": ((c > m200) & trend & lately(touched, 5) & back_up, low10, None, c < m200, True)},
                "contraction": {"Trailing stop of 2 ATR": (quiet, None, 2, never, False), "Without the volume rule": ((c > m200) & before(lately(narrow, 5)) & new_high, None, 3, never, False)},
                "ranking": {"Bought at the weekly ranking, no stop": (top & last, None, "none", out_rank, False), "Trailing stop of 2 ATR": (top & (loud | quiet | pull), None, 2, out_rank, False)},
                "reversion": {"Bought at once, without waiting for the reversal": ((c > m200) & (r2 < 10), None, None, over, False), "Sold only at the 20-day average": ((c > m200) & fell & back_up & (c < m20), None, None, c >= m20, False)},
                "averages": {"No trailing stop": (golden, None, None, ~trend, False), "Without the ADX rule": (begins(trend & above & lately(cross, 10)), None, 3, ~trend, False)}}
            self.already_over = float((r2 > 70)[self.rules["reversion"][0]].mean() * 100)
            breadth = np.nansum(c > m50, axis=0) / np.maximum((~np.isnan(m50)).sum(0), 1) * 100
            up = (self.index > roll(self.index, 200, "mean"))[0]
            fear = (pd.DataFrame(vix.T).rolling(126, min_periods=120).rank(pct=True).to_numpy().T[0] >= .8) & (breadth - prev(breadth[None], 10)[0] <= -10)
        self.breadth = breadth
        self.state = np.where(~up & (breadth < 40), "none", np.where(up & (breadth > 60) & ~fear, "full", "some"))
        self.known = ~np.isnan(roll(self.index, 200, "mean"))[0]

    def play(self, a, t, rule):
        """One trade after a signal in company a on day t: entry day, exit day, prices, how it ended, sold at the open, first stop."""
        _, floor_, trail, leave, half = rule
        o, h, l, c, atr, T = self.o[a], self.h[a], self.l[a], self.c[a], self.atr[a], self.c.shape[1]
        if t + 1 >= T or not o[t + 1] > 0:
            return None
        buy = o[t + 1]
        stop = floor_[a, t] if floor_ is not None else 0.0 if trail == "none" else buy - 2 * atr[t]
        if not stop < buy:
            return None
        line, peak, been_up, why = stop, 0.0, False, ""
        for j in range(t + 1, T):
            if o[j] != o[j]:
                continue
            if why:
                return t + 1, j, buy, o[j], why, True, stop
            if j > t + 1 and o[j] <= stop:
                return t + 1, j, buy, o[j], "stop", True, stop
            if l[j] <= stop:
                return t + 1, j, buy, stop, "stop", False, stop
            peak = max(peak, c[j])
            if isinstance(trail, int):
                line = max(line, peak - trail * atr[j])
                if c[j] < line:
                    why = "trail"
            if half:
                been_up |= c[j] > self.m50[a, j]
                if been_up and c[j] < self.m50[a, j]:
                    why = "rule"
            if leave[a, j]:
                why = "rule"
        last = np.where(~np.isnan(c))[0][-1]
        return t + 1, last, buy, c[last], "open", False, stop

    def trades(self, rule):
        """One position at a time in each company."""
        rows = []
        for a in range(len(self.stocks)):
            free = 0
            for t in np.where(rule[0][a])[0]:
                if t >= free and self.known[t] and (x := self.play(a, t, rule)):
                    rows.append((a, t, *x))
                    free = x[1]  # a new signal may come on the evening of the sale
        return self.table(rows)

    def table(self, rows):
        x = pd.DataFrame(rows, columns=["a", "t", "i", "j", "buy", "sell", "how", "opened", "stop"])
        first, last = x.buy * (1 + SLIP), x.sell * (1 - np.where(x.how == "open", 0, SLIP))
        got = SIZE / first * last
        x["net"], x["gross"] = (got - SIZE - charges(SIZE, got)) / SIZE, x.sell / x.buy - 1
        x["excess"] = x.net - (np.where(x.opened, self.everyone[0][x.j], self.everyone[1][x.j]) / self.everyone[0][x.i] - 1)
        x["year"], x["month"], x["state"], x["sessions"], x["risk"] = self.year[x.i], self.month[x.i], self.state[x.t], x.j - x.i + 1, 1 - x.stop / x.buy
        return x

    def account(self, plan, start, filtered):
        """10 lakh, up to 10 positions of a tenth each. `plan` gives the strategies allowed in each market state."""
        cash, held, worth, invested, count = CAPITAL, {}, [], [], 0
        T = self.c.shape[1]
        price = pd.DataFrame(self.c).ffill(axis=1).to_numpy()
        for t in range(start, T):
            # purchases decided yesterday evening
            if t > start:
                state = self.state[t - 1] if filtered else "full"
                equity = cash + sum(q * price[a, t - 1] for a, (q, *_ ) in held.items())
                leaving = {a for a, (_, j, _, opened) in held.items() if j == t and opened}
                for a in leaving:  # sold at the open, before buying
                    q, _, sell, _ = held.pop(a)
                    cash += q * sell * (1 - SLIP) - (charges(0, q * sell * (1 - SLIP)))
                wanted = [(self.place[a, t - 1] if self.place[a, t - 1] == self.place[a, t - 1] else 999, a, k) for k in plan[self.state[t - 1] if filtered else "full"] for a in np.where(self.rules[k][0][:, t - 1])[0] if a not in held]
                for _, a, k in sorted(wanted):
                    money = min(equity / 10, cash)
                    if len(held) >= SLOTS[state] or money < equity / 20:
                        break
                    if a in held or not (x := self.play(a, t - 1, self.rules[k])):
                        continue
                    _, j, buy, sell, how, opened, _ = x
                    fee = money * (.00115 + .0000317 * 1.18)
                    held[a] = ((money - fee) / (buy * (1 + SLIP)), j if how != "open" else T, sell, opened)
                    cash -= money
                    count += 1
            for a in [a for a, (_, j, _, opened) in held.items() if j == t and not opened]:
                q, _, sell, _ = held.pop(a)
                cash += q * sell * (1 - SLIP) - charges(0, q * sell * (1 - SLIP))
            value = sum(q * price[a, t] for a, (q, *_ ) in held.items())
            worth.append(cash + value)
            invested.append(value / (cash + value))
        return {**self.curve(np.array(worth) / CAPITAL, start), "invested": float(np.mean(invested) * 100), "trades": count}

    def curve(self, w, start):
        years, out, base = self.year[start:], [], 1.0
        for y in sorted(set(years)):
            end = w[years == y][-1]
            out.append({"year": int(y), "return": float((end / base - 1) * 100)})
            base = end
        peak = np.maximum.accumulate(np.concatenate([[1.0], w]))[1:]
        return {"years": out, "total": float((w[-1] - 1) * 100), "a_year": float((w[-1] ** (252 / len(w)) - 1) * 100), "fall": float((w / peak - 1).min() * 100)}


def describe(x):
    if len(x) < 5:
        return {"trades": len(x)}
    won, lost = x.net[x.net > 0], x.net[x.net <= 0]
    return {"trades": len(x), "before": x.gross.mean() * 100, "after": x.net.mean() * 100, "won": (x.net > 0).mean() * 100, "win": won.mean() * 100 if len(won) else 0.0, "loss": lost.mean() * 100 if len(lost) else 0.0,
            "excess": x.excess.mean() * 100, "t": tvalue(x.net, x.month), "t_excess": tvalue(x.excess, x.month), "sessions": x.sessions.mean(), "risk": x.risk.mean() * 100, "worst": x.net.min() * 100}


def main():
    D = Data()
    report = {"until": D.days[-1], "first": D.days[int(np.argmax(D.known))], "charges": float(charges(SIZE, SIZE) / SIZE * 100), "slip": SLIP * 100, "already_over": D.already_over, "rows": []}
    kept = {}
    for key, rule in D.rules.items():
        x = kept[key] = D.trades(rule)
        r = {"key": key, "name": NAMES[key], "all": describe(x), "periods": {p: describe(x[x.year.isin(y)]) for p, y in PERIODS.items()}, "states": {s: describe(x[x.state == s]) for s in STATES},
             "endings": x.how.value_counts(normalize=True).mul(100).round(1).to_dict(), "other": [{"name": n, **describe(y := D.trades(q)), "by_period": [describe(y[y.year.isin(w)]).get("after") for w in PERIODS.values()]} for n, q in D.other[key].items()],
             "without_best": describe(x.sort_values("net", ascending=False).iloc[max(1, len(x) // 100):])}
        r["passes"] = all(v.get("after", -1) > 0 and v["excess"] > 0 for v in r["periods"].values()) and (r["all"].get("t") or 0) >= 3
        report["rows"].append(r)
    start = int(np.argmax((~np.isnan(D.place)).any(axis=0)))
    everyone, index = D.everyone[1][start:] / D.everyone[1][start - 1], D.index[0, start:] / D.index[0, start - 1]
    report["accounts"] = {"start": D.days[start], "holding": D.curve(everyone, start), "index": D.curve(index, start),
                          "rows": [{"key": k, "name": NAMES[k], "plain": D.account({s: (k,) for s in STATES}, start, False), "filtered": D.account({s: (k,) for s in STATES}, start, True)} for k in NAMES],
                          "combined": D.account(COMBINED, start, True), "combined_plain": D.account({s: tuple(NAMES) for s in STATES}, start, False)}
    known = D.known & (np.arange(len(D.days)) + 21 < len(D.days))
    after20 = np.array([D.everyone[0][min(t + 21, len(D.days) - 1)] / D.everyone[0][min(t + 1, len(D.days) - 1)] - 1 for t in range(len(D.days))]) * 100
    report["states"] = [{"state": s, "sessions": int((D.known & (D.state == s)).sum()), "next20": float(after20[known & (D.state == s)].mean()) if (known & (D.state == s)).any() else None,
                         "spells": int(sum(1 for t in range(1, len(D.days)) if D.known[t] and D.state[t] == s and (D.state[t - 1] != s or not D.known[t - 1])))} for s in STATES]
    (DATA / "six.json").write_text(json.dumps(report, default=float))
    pd.concat(kept).to_csv(DATA / "six-trades.csv")


if __name__ == "__main__":
    main()
