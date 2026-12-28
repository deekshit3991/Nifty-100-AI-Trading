"""Part two of the 15-minute study: the same signals, held for up to 5 sessions instead of one day.

PLAN (written 28 December 2026, after part one's results for 2023-2025 were seen and before 2026 was opened)
* Everything is as in part one except: a trade may stay open until 15:15 on its fifth session; charges are those for delivery
  (0.1% STT each way); a price that opens beyond the stop or target is taken at that open; and the target and stop pairs are
  1/1 (the main one), 1/2, 1/3 and 0.5/2 percent. The last three win often and lose big, which is how many people trade small targets.
* Prices tend to rise over days, so a pattern must also beat buying at any time. t is counted by month, because trades overlap.
* A pattern passes if, with the main pair, it makes money after costs and beats buying at any time in 2023-2024 (t of 2 or more), 2025 and 2026.
* The model learns and is chosen as before, on 1/1 and 1/2.
"""
import json
import sys
import time

import numpy as np

import intraday_study as one
from intraday_study import DATA, EXITS, FIRST_DECISION, LAST, LAST_DECISION, PATTERNS, SIZE, SLIP, SUPPORTS

HOLD, PAIRS, FIRST = 5, {"1/1": (.01, .01), "1/2": (.01, .02), "1/3": (.01, .03), "0.5/2": (.005, .02)}, "1/1"


def charges(bought, sold):
    levy = .0000317 * 1.18
    return bought * (.001 + .00015 + levy) + sold * (.001 + levy) + 15.34


def outcomes(prices, target, stop):
    o, h, l, c = prices
    n, days, slots = c.shape
    O, H, L, C = (x.reshape(n, -1) for x in (o, h, l, c))
    T = O.shape[1]
    net, gross, how = np.full((n, T), np.nan), np.full((n, T), np.nan), np.zeros((n, T), np.int8)
    at = np.arange(T)
    entry_at = at + 1
    slot = at % slots
    ok = (slot >= FIRST_DECISION) & (slot <= LAST_DECISION) & (at // slots + HOLD <= days)
    t = at[ok]
    end_at = (t // slots + HOLD) * slots - 1
    raw = O[:, entry_at[t]]
    entry = raw * (1 + SLIP)
    goal, low = entry * (1 + target), entry * (1 - stop)
    sold, end = np.full(entry.shape, np.nan), np.zeros(entry.shape, np.int8)
    broken = np.zeros(entry.shape, bool)
    with np.errstate(all="ignore"):
        for step in range(HOLD * slots):
            j = t + 1 + step
            live = (j <= end_at)[None, :] & np.isnan(sold) & ~broken
            if not live.any():
                break
            j = np.minimum(j, T - 1)
            oj, hj, lj = O[:, j], H[:, j], L[:, j]
            broken |= live & np.isnan(oj)
            live &= ~broken
            if step:
                x = live & (oj <= low)
                sold[x], end[x] = oj[x] * (1 - SLIP), 1
                x = live & (oj >= goal)
                sold[x], end[x] = oj[x], 2
                live &= np.isnan(sold)
            x = live & (lj <= low)
            sold[x], end[x] = low[x] * (1 - SLIP), 1
            x = live & (lj > low) & (hj > goal)
            sold[x], end[x] = goal[x], 2
        x = np.isnan(sold) & ~broken
        sold[x], end[x] = (C[:, end_at] * (1 - SLIP))[x], 3
        shares = SIZE / entry
        net[:, t] = (shares * sold - SIZE - charges(SIZE, shares * sold)) / SIZE
        gross[:, t] = np.where(end == 2, sold, sold / (1 - SLIP)) / raw - 1
        how[:, t] = end
    return net.reshape(c.shape), gross.reshape(c.shape), how.reshape(c.shape)


def main():
    stage, t0 = sys.argv[1], time.time()
    ins, stocks, days, row, id_of, g = one.load()
    years, month = np.array([int(d[:4]) for d in days]), np.array([int(d[:4]) * 12 + int(d[5:7]) for d in days])
    month -= month.min()
    P, S, X, prices = one.build(stocks, days, row, id_of, g)
    outs = {k: outcomes(prices, *e) for k, e in PAIRS.items()}
    periods = {"learn": (2023, 2024), "choose": (2025,)} | ({"check": (2026,)} if stage == "check" else {})
    by_day = one.by_day
    one.by_day = lambda values, day: by_day(values, month[day])
    every = np.zeros(prices[3].shape, bool)
    every[:, :, FIRST_DECISION:LAST_DECISION + 1] = True
    signals = {k: one.first_only(p) for k, p in P.items()}
    tell = lambda s, e: {q: one.describe(s, outs[e], years, y) for q, y in periods.items()}
    report = {"cost": float(charges(SIZE, SIZE) / SIZE * 100), "slip": SLIP * 100, "until": days[-1], "main": FIRST, "exits": list(PAIRS), "hold": HOLD, "any_time": {e: tell(every, e) for e in PAIRS}, "patterns": [], "supports": []}
    base = report["any_time"][FIRST]
    for k, name in PATTERNS.items():
        r = {"key": k, "name": name, "results": {e: tell(signals[k], e) for e in PAIRS}}
        m = r["results"][FIRST]
        r["passes"] = all(m[q].get("average", -1) > max(0, base[q]["average"]) for q in periods) and m["learn"].get("t", 0) >= 2
        report["patterns"].append(r)
    union = np.logical_or.reduce(list(signals.values()))
    report["all_patterns"] = tell(union, FIRST)
    for k, name in SUPPORTS.items():
        report["supports"].append({"key": k, "name": name, "with": tell(union & S[k], FIRST), "without": tell(union & ~S[k], FIRST)})
    count = sum(s.astype(np.int8) for s in S.values())
    report["support_count"] = [{"count": n, **tell(union & (count == n), FIRST)} for n in range(8)]
    # where the return of a day comes from: between the close and the next open, or during trading
    c, o = prices[3][:, :, LAST], prices[0][:, :, 0]
    with np.errstate(all="ignore"):
        night, inside = o[:, 1:] / c[:, :-1] - 1, c / o - 1
    known = np.isin(years, sum(periods.values(), ()))
    report["night"], report["inside"] = float(np.nanmean(np.where(abs(night) < .2, night, np.nan)[:, known[1:]]) * 100), float(np.nanmean(inside[:, known]) * 100)

    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    a, d, k = np.where(every & ~np.isnan(prices[3]) & (np.arange(len(days)) >= 25)[None, :, None])
    F = np.stack([np.asarray(X[n])[a, d, k] for n in X], axis=1).astype(np.float32)
    F[~np.isfinite(F)] = np.nan
    # trades of the last days of 2024 end in 2025, so they are left out of learning
    train = np.isin(years[d], (2023, 2024)) & (d < np.where(years == 2025)[0][0] - HOLD)
    lo, hi, middle = *np.nanpercentile(F[train][::7], [1, 99], axis=0), np.nanmedian(F[train][::7], axis=0)
    Z = np.clip(np.where(np.isnan(F), middle, F), lo, hi)
    Z = (Z - Z[train].mean(0)) / (Z[train].std(0) + 1e-9)
    models, picks = [], {}
    for e in ("1/1", "1/2"):
        y = outs[e][0][a, d, k]
        use = train & ~np.isnan(y)
        for kind, model, inputs in (("Simple weights", Ridge(alpha=1000.0), Z),
                                    ("Decision trees", HistGradientBoostingRegressor(max_iter=250, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=2000, l2_regularization=10, early_stopping=False, random_state=1), F)):
            model.fit(inputs[use], y[use])
            guess = model.predict(inputs)
            score = np.full(every.shape, np.nan)
            score[a, d, k] = guess
            for rule, limit in (("expects a gain after costs", 0.0), ("best 1% of moments", float(np.percentile(guess[train], 99)))):
                mask = np.zeros(every.shape, bool)
                mask[one.pick(score, limit, outs[e][0], np.isin(years, (2025, 2026) if stage == "check" else (2025,)))] = True
                fair = (years[d] == 2025) & ~np.isnan(y)
                models.append({"model": kind, "exit": e, "rule": rule, "agreement": float(np.corrcoef(guess[fair], y[fair])[0, 1]), **{q: one.describe(mask, outs[e], years, w) for q, w in periods.items() if q != "learn"}})
                picks[len(models) - 1] = (mask, e)
    good = [n for n, r in enumerate(models) if r["choose"].get("trades", 0) >= 200]
    best = max(good, key=lambda n: models[n]["choose"].get("average", -9)) if good else None
    if stage == "check":
        for n, r in enumerate(models):
            if n != best:
                r.pop("check")
    report |= {"models": models, "best": best, "inputs": len(X)}
    (DATA / f"report2-{stage}.json").write_text(json.dumps(report))
    print(f"saved after {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
