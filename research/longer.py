"""Do fewer, longer trades with a wider stop, in high-quality companies only, solve the problem of costs?

PLAN (written 29 December 2026, before any result of this file; the idea is the owner's)
* Daily bars, companies, costs and signals as in six_strategies.py. Costs of a round trip are about 0.34% however long the trade lasts.
* Purchases, always at the next open: "pullback" and "breakout" as defined there (first day of a signal), and "monthly", every company at the start of each month
  without any timing. Sold at the open after a fixed number of sessions, or earlier at a resting stop some ATR below the purchase. No profit target.
* Quality is the app's score that evening: "high" is the app's own mark of 70 or more; also shown are the best 25 scores, and high quality at a fair price
  (the app's screen). Scores cover nearly all companies from November 2024, so everything with quality starts there.
* Step 1, holding: pullback and breakout signals in all companies since October 2023, held 1, 3, 5, 10, 20, 60 and 120 sessions without a stop. The same signals each time.
* Step 2, stop: the same signals held 60 sessions with no stop or a stop of 2, 3, 4 or 6 ATR.
* Step 3, quality: signals since November 2024, held 60 sessions with a stop of 4 ATR, by quality group.
* The idea itself, fixed now: high quality, pullback, stop of 4 ATR, 60 sessions, one position at a time in each company. It passes if the average trade makes money after
  costs and beats holding all companies over the same days, up to the end of 2025 and in 2026, with t of 3 or more on that lead (monthly averages, allowing for the overlap).
* Shown but deciding nothing: all 36 combinations of purchase, 20/60/120 sessions and 2/4/6 ATR or no stop in high-quality companies, against holding all companies
  and against simply holding the high-quality ones; and an account of 10 lakh with 10 positions, best quality first.

Run: python longer.py [data folder]   (daily.csv, instruments.csv, flags.csv, and scores.csv with i, d, q, v)
"""
import json
import sys

import numpy as np
import pandas as pd

sys.argv = [sys.argv[0], *(sys.argv[1:] or ["/data"])]
import six_strategies as X  # noqa: E402
from six_strategies import CAPITAL, DATA, SIZE, SLIP, begins, charges, level  # noqa: E402

HOLDS, STOPS, SCORED = (1, 3, 5, 10, 20, 60, 120), (None, 2, 3, 4, 6), "2024-11-08"
MARK, FAIR, BEST = 70, 55, 25


def setup(cut=None):
    D = X.Data(cut)
    n, T = D.c.shape
    row, at = {i: k for k, i in enumerate(D.stocks.i)}, {d: k for k, d in enumerate(D.days)}
    s = pd.read_csv(DATA / "scores.csv")
    s = s[s.i.isin(row) & s.d.isin(at)]
    q, v = np.full((n, T), np.nan), np.full((n, T), np.nan)
    a, t = s.i.map(row).to_numpy(), s.d.map(at).to_numpy()
    q[a, t], v[a, t] = s.q.to_numpy(), s.v.to_numpy()
    D.quality = q
    with np.errstate(all="ignore"):
        D.groups = {"all": np.ones((n, T), bool), "high": q >= MARK, "best": pd.DataFrame(q).rank(ascending=False, method="first").to_numpy() <= BEST, "fair": (q >= MARK) & (v >= FAIR), "low": q < MARK}
    last = np.array([k + 1 < T and D.days[k + 1][:7] != D.days[k][:7] for k in range(T)])
    signal = {k: begins(D.rules[k][0]) for k in ("pullback", "breakout")}
    signal["monthly"] = ~np.isnan(D.c) & last & ~np.isnan(D.m200)
    D.signal = {k: x & D.known for k, x in signal.items()}
    D.scored = at[SCORED] if SCORED in at else next(k for k, d in enumerate(D.days) if d >= SCORED)
    # holding only the high-quality companies equally, changed each evening, before costs
    keep = np.concatenate([np.zeros((n, 1), bool), D.groups["high"][:, :-1]], axis=1)
    o, c = np.where(keep, D.o, np.nan), np.where(keep, D.c, np.nan)
    with np.errstate(all="ignore"):
        night = np.nan_to_num(np.nanmean(np.where(keep, D.o / X.prev(D.c) - 1, np.nan), axis=0))
        inside = np.nan_to_num(np.nanmean(c / o - 1, axis=0))
    close = np.cumprod((1 + night) * (1 + inside))
    D.good = close / (1 + inside), close
    return D


def one(D, a, t, hold, stop):
    """Entry and exit bar, prices, sold at the open, stopped. Nothing if the full holding time is not over yet."""
    o, l = D.o[a], D.l[a]
    e = t + 1
    if e + hold >= len(o) or not o[e] > 0:
        return None
    end = e + hold
    if stop:
        floor_ = o[e] - stop * D.atr[a, t]
        hit = np.where(l[e:end] <= floor_)[0]
        if len(hit):
            j = e + hit[0]
            gap = hit[0] > 0 and o[j] <= floor_
            return e, j, o[e], o[j] if gap else floor_, bool(gap), True
    while not o[end] > 0:
        end += 1
        if end >= len(o):
            return None
    return e, end, o[e], o[end], True, False


def trades(D, where, hold, stop, single=False):
    rows = []
    for a in range(len(where)):
        free = 0
        for t in np.where(where[a])[0]:
            if t >= free and (x := one(D, a, t, hold, stop)):
                rows.append((a, t, *x))
                free = x[1] if single else 0
    x = pd.DataFrame(rows, columns=["a", "t", "i", "j", "buy", "sell", "opened", "stopped"])
    got = SIZE / (x.buy * (1 + SLIP)) * x.sell * (1 - SLIP)
    x["net"], x["gross"] = (got - SIZE - charges(SIZE, got)) / SIZE, x.sell / x.buy - 1
    same = lambda w: np.where(x.opened, w[0][x.j], w[1][x.j]) / w[0][x.i] - 1
    x["lead"], x["lead_good"] = x.net - same(D.everyone), x.net - same(D.good)
    x["year"], x["month"], x["bars"] = D.year[x.i], D.month[x.i], x.j - x.i
    return x


def overlap_t(x, column, lag):
    """t of the monthly averages, allowing for trades that overlap the following months (Newey-West)."""
    m = x.groupby("month")[column].mean()
    if len(m) < 12:
        return None
    e = (m - m.mean()).to_numpy()
    var = (e @ e + 2 * sum((1 - k / (lag + 1)) * (e[k:] @ e[:-k]) for k in range(1, lag + 1))) / len(e)
    return float(m.mean() / np.sqrt(var / len(e))) if var > 0 else None


def describe(x, lag=3):
    if len(x) < 5:
        return {"trades": len(x)}
    won, lost = x.net[x.net > 0], x.net[x.net <= 0]
    return {"trades": len(x), "before": x.gross.mean() * 100, "after": x.net.mean() * 100, "lead": x.lead.mean() * 100, "lead_good": x.lead_good.mean() * 100, "won": (x.net > 0).mean() * 100,
            "win": won.mean() * 100 if len(won) else 0.0, "loss": lost.mean() * 100 if len(lost) else 0.0, "stopped": x.stopped.mean() * 100, "worst": x.net.min() * 100, "bars": x.bars.mean(), "t_lead": overlap_t(x, "lead", lag)}


def main():
    D = setup()
    cost = float(charges(SIZE, SIZE) / SIZE * 100 + 2 * SLIP * 100)
    timed = D.signal["pullback"] | D.signal["breakout"]
    full = timed & (np.arange(len(D.days)) + 1 + max(HOLDS) < len(D.days))
    since = lambda x: x & (np.arange(len(D.days)) >= D.scored)
    parts = lambda x: {"early": describe(x[x.year <= 2025]), "late": describe(x[x.year == 2026])}
    out = {"until": D.days[-1], "first": D.days[int(np.argmax(D.known))], "scored": D.days[D.scored], "cost": cost,
           "holds": [{"sessions": k, "cost_a_year": cost * 252 / k, **describe(trades(D, full, k, None), 1 + k // 21)} for k in HOLDS],
           "stops": [{"stop": m, **describe(trades(D, timed, 60, m))} for m in STOPS],
           "quality": [{"group": g, **describe(x := trades(D, since(timed) & D.groups[g], 60, 4)), **parts(x)} for g in ("all", "high", "best", "fair", "low")]}
    x = trades(D, since(D.signal["pullback"]) & D.groups["high"], 60, 4, single=True)
    x.to_csv(DATA / "longer-trades.csv")
    r = {**describe(x), **parts(x)}
    r["passes"] = all(r[p].get("after", -1) > 0 and r[p].get("lead", -1) > 0 for p in ("early", "late")) and (r["t_lead"] or 0) >= 3
    out["idea"] = r
    out["grid"] = [{"buy": b, "sessions": k, "stop": m, **describe(y := trades(D, since(D.signal[b]) & D.groups["high"], k, m, single=True)), **parts(y)} for b in D.signal for k in (20, 60, 120) for m in (None, 2, 4, 6)]
    # simply holding groups of companies equally, changed at each month's open, with costs on the changes
    start = next(k for k in range(D.scored, len(D.days)) if D.days[k][:7] != D.days[k - 1][:7])
    price = pd.DataFrame(D.c).ffill(axis=1).to_numpy()
    out["holding"] = []
    for g in ("all", "high", "best", "fair", "low"):
        cash, own, w, traded = float(CAPITAL), {}, [], 0.0
        for t in range(start, len(D.days)):
            if t == start or D.days[t][:7] != D.days[t - 1][:7]:
                want = [a for a in np.where(D.groups[g][:, t - 1])[0] if D.o[a, t] > 0]
                worth = cash + sum(n * (D.o[a, t] if D.o[a, t] > 0 else price[a, t - 1]) for a, n in own.items())
                each = worth / len(want)
                for a in set(own) | set(want):
                    p = D.o[a, t] if D.o[a, t] > 0 else price[a, t - 1]
                    gap = (each if a in want else 0) - own.get(a, 0) * p
                    traded += abs(gap)
                    cash -= gap + (gap * (.00115 + .0000317 * 1.18 + SLIP) if gap > 0 else -gap * (.001 + .0000317 * 1.18 + SLIP) + (15.34 if gap < 0 else 0))
                    own[a] = own.get(a, 0) + gap / p
                own = {a: n for a, n in own.items() if a in want}
            w.append(cash + sum(n * price[a, t] for a, n in own.items()))
        out["holding"].append({"group": g, "companies": len(own), "turnover": traded / 2 / CAPITAL / (len(w) / 252), **D.curve(np.array(w) / CAPITAL, start)})
    out["holding_start"] = D.days[start]
    # the idea as an account: 10 positions of a tenth each, best quality first
    held, cash, w, inv, count = {}, float(CAPITAL), [], [], 0
    where = D.signal["pullback"] & D.groups["high"]
    for t in range(start, len(D.days)):
        for a in [a for a, h in held.items() if h[1] == t and h[3]]:
            got = held[a][0] * held[a][2] * (1 - SLIP)
            cash += got - charges(0, got)
            del held[a]
        equity = cash + sum(h[0] * price[a, t - 1] for a, h in held.items())
        for a in sorted(np.where(where[:, t - 1])[0], key=lambda a: -D.quality[a, t - 1]):
            money = min(equity / 10, cash)
            if a in held or len(held) >= 10 or money < equity / 20 or not D.o[a, t] > 0:
                continue
            x = one(D, a, t - 1, 60, 4)
            if x is None:  # not over yet: stopped so far, or still held
                stop = D.o[a, t] - 4 * D.atr[a, t - 1]
                hit = np.where(D.l[a, t:] <= stop)[0]
                x = (t, t + hit[0], D.o[a, t], min(stop, D.o[a, t + hit[0]]), False, True) if len(hit) else (t, 10**9, D.o[a, t], 0, False, False)
            held[a] = (money * (1 - .00115 - .0000317 * 1.18) / (x[2] * (1 + SLIP)), x[1], x[3], x[4])
            cash, count = cash - money, count + 1
        for a in [a for a, h in held.items() if h[1] == t and not h[3]]:
            got = held[a][0] * held[a][2] * (1 - SLIP)
            cash += got - charges(0, got)
            del held[a]
        value = sum(h[0] * price[a, t] for a, h in held.items())
        w.append(cash + value)
        inv.append(value / (cash + value))
    out["account"] = {**D.curve(np.array(w) / CAPITAL, start), "invested": float(np.mean(inv) * 100), "trades": count}
    (DATA / "longer.json").write_text(json.dumps(out, default=float))


if __name__ == "__main__":
    main()
