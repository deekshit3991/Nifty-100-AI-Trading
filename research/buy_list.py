"""Run the plan of backend/app/buys.py on today's Nifty 500 and write backend/seed/buy_list.json for the Buys page.

COUNT=1 prints only how many companies and signals there are, and no result. It was used before the first run to see that the data is complete.

Run from the project folder: docker compose run --rm --no-deps -T -v ./backend/seed:/srv/seed migrate python - < research/buy_list.py"""
import json
import os
from collections import Counter, defaultdict
from math import sqrt
from multiprocessing import get_context
from statistics import fmean, median

from sqlalchemy import select, text

from app import buys as B
from app import support as S
from app.core.db import engine, session_scope
from app.models import Instrument
from app.trading import tidy

ONLY_COUNT = os.environ.get("COUNT") == "1"
STEPS = {"rules": {}, "index": {"index": True}, "no_quality": {"quality": None}, "no_value": {"value": None}, "support": {"quality": None, "value": None}}
NAMES = {"index": "With the sector index at support too", "no_quality": "Without the quality mark", "no_value": "Without the valuation mark", "support": "At support, whatever the scores"}


def one(i):
    with session_scope() as s:
        inst = s.get(Instrument, i)
        c, large = B.load(s, inst), inst.is_active
    if not c:
        return {"symbol": inst.symbol, "large": large, "missing": True}
    x, r = c.s, B.rules_of(large)
    picks, day = B.scan(c), x.dates
    out = {"symbol": x.symbol, "name": x.name, "industry": x.industry, "large": large, "picks": len(picks), "bars": len(c.bars), "scored": sum(q is not None and v is not None for q, v in ((c.quality.get(d), c.scores.get(d)) for d in day if d >= S.START)),
           "why": Counter((B.lacking(p) or "on the list")[:24] for p in picks), "days": Counter(day[p.k] for p in picks if not B.lacking(p))}
    if ONLY_COUNT:
        return out
    row = lambda p, t: {"symbol": x.symbol, "a": day[t.k], "z": day[c.bars[t.end][5]], "pct": t.pct, "before": t.before, "how": t.how, "held": c.bars[t.end][5] - t.k,
                        "at": c.bars[t.n][0].isoformat(), "sold": c.bars[t.end][0].isoformat(), "entry": t.entry, "exit": t.exit, "order": B.conviction(p) if p and None not in (p.quality, p.value) else None}
    for key, wanted in STEPS.items():
        out[key] = [row(p, t) for p, t in B.play(c, picks, r, **wanted)]
    at = [next((n for n in range(c.first[k], c.first[k] + c.count[k]) if c.bars[n][0].time() >= B.BUY), None) for k in c.first if c.count[k] >= 20]
    out["every"] = [row(None, S.follow(c, n, c.bars[n][1], r)) for n in at if n is not None][::3]  # a third of the days is plenty
    out["moves"] = {d: b / a - 1 for d, a, b in zip(day[1:], x.c, x.c[1:])}
    a = next((k for k, d in enumerate(day) if d >= S.START), 0)
    out["hold"], out["closes"] = 100 * (x.c[-1] / x.c[max(0, a - 1)] - 1), {d: v for d, v in zip(day, x.c) if d >= S.START}
    return out


def level(got):
    """Holding all these companies in equal amounts."""
    out, v = {}, 1.0
    for d in sorted({d for x in got for d in x["moves"]}):
        v *= 1 + fmean(x["moves"][d] for x in got if d in x["moves"])
        out[d] = v
    return out


def total(trades, everyone):
    """Open trades count at the last price. t allows for overlapping months (Newey-West, 3 months)."""
    if not trades:
        return {"trades": 0}
    lead = [(t["a"], t["pct"] - 100 * (everyone[t["z"]] / everyone[t["a"]] - 1)) for t in trades]
    m, months = fmean(v for _, v in lead), defaultdict(float)
    for d, v in lead:
        months[d.year, d.month] += v - m
    won, lost = [t["pct"] for t in trades if t["pct"] > 0], [t["pct"] for t in trades if t["pct"] <= 0]
    n, span = len(months), [months.get((y, q), 0.0) for y in (2025, 2026) for q in range(1, 13)]
    spread = sum(v * v for v in span) + 2 * sum((1 - k / 4) * sum(a * b for a, b in zip(span, span[k:])) for k in (1, 2, 3))
    return {"trades": len(trades), "open": sum(t["how"] == "open" for t in trades), "won": 100 * len(won) / len(trades), "after": fmean(t["pct"] for t in trades), "before": fmean(t["before"] for t in trades),
            "win": fmean(won) if won else None, "loss": fmean(lost) if lost else None, "lead": m, "t": m * len(trades) / sqrt(spread) * sqrt((n - 1) / n) if n > 1 and spread > 0 else None, "sessions": fmean(t["held"] for t in trades)}


def account(got, everyone, key="rules"):
    """10 lakh, 1 lakh a trade, at most 10 at a time. On a day with too many, the highest on the list first."""
    days, closes = [d for d in sorted(everyone) if d >= S.START], {x["symbol"]: x["closes"] for x in got}
    held, taken, missed = [], [], 0
    for t in sorted((t for x in got for t in x[key]), key=lambda t: (t["at"], -(t["order"] or 0), t["symbol"])):
        held = [h for h in held if h["how"] == "open" or h["sold"] >= t["at"]]
        if len(held) < 10:
            held.append(t), taken.append(t)
        else:
            missed += 1
    curve, top, fall = [], 0, 0
    for d in days:
        value = 1e6 + sum(1000 * t["pct"] if t["z"] <= d and t["how"] != "open" else 1e5 * (closes[t["symbol"]].get(d, t["entry"]) / t["entry"] - 1) for t in taken if t["a"] <= d)
        top = max(top, value)
        fall = min(fall, value / top - 1)
        curve.append(value)
    start = max((d for d in everyone if d < S.START), default=days[0])
    best, worst = everyone[start], 0
    for d in days:
        best = max(best, everyone[d])
        worst = min(worst, everyone[d] / best - 1)
    return {"trades": len(taken), "missed": missed, "value": curve[-1], "fall": 100 * fall, "holding": 1e6 * everyone[days[-1]] / everyone[start], "holding_fall": 100 * worst}


def judged(got):
    everyone = level(got)
    pool = lambda key: [t for x in got for t in x[key]]
    main = pool("rules")
    years = {y: total([t for t in main if t["a"].year == y], everyone) for y in (2025, 2026)}
    a, middle = total(main, everyone), median(t["order"] for t in main) if main else 0
    return {"companies": len(got), "all": a, "years": years, "steps": [{"key": k, "name": NAMES[k], **total(pool(k), everyone)} for k in NAMES], "every": total(pool("every"), everyone),
            "upper": total([t for t in main if t["order"] > middle], everyone), "lower": total([t for t in main if t["order"] <= middle], everyone), "account": account(got, everyone),
            "months": [{"month": f"{y}-{m:02}", **{k: v for k, v in total(g, everyone).items() if k in ("trades", "won", "after", "lead")}} for y in (2025, 2026) for m in range(1, 13) if (g := [t for t in main if (t["a"].year, t["a"].month) == (y, m)])],
            "passes": all(y["trades"] and y["after"] > 0 and y["lead"] > 0 for y in years.values()) and a["trades"] >= 100 and (a["t"] or 0) >= 3}


def main():
    with session_scope() as s:
        ids = list(s.scalars(select(Instrument.id).where(Instrument.in_500).order_by(Instrument.symbol)))
    engine().dispose()
    with get_context("fork").Pool(12) as pool:
        got = pool.map(one, ids, chunksize=4)
    print(f"{len(ids)} companies, without prices: {[x['symbol'] for x in got if x.get('missing')]}")
    got = [x for x in got if not x.get("missing")]
    if ONLY_COUNT:
        for name, part in (("outside the Nifty 100", [x for x in got if not x["large"]]), ("Nifty 100", [x for x in got if x["large"]])):
            why, days = sum((x["why"] for x in part), Counter()), sum((x["days"] for x in part), Counter())
            print(name, len(part), "companies,", sum(x["scored"] > 0 for x in part), "ever scored,", sum(x["picks"] for x in part), "times at support at 15:00:", dict(why.most_common(12)))
            print("   on the list:", sum(days.values()), "entries on", len(days), "days; most in a day", max(days.values(), default=0), "; companies", sum("on the list" in x["why"] for x in part))
        return
    parts = {"new": judged([x for x in got if not x["large"]]), "large": judged([x for x in got if x["large"]]), "all": judged(got)}
    trades = sorted((t for x in got for t in x["rules"]), key=lambda t: t["at"], reverse=True)
    out = {"until": max(d for x in got for d in x["closes"]), "parts": parts, "passes": parts["new"]["passes"],
           "list": [{k: t[k] for k in ("symbol", "at", "entry", "sold", "exit", "how", "pct", "order")} for t in trades]}
    json.dump(tidy(out), open("/srv/seed/buy_list.json", "w"), indent=1)
    line = lambda n, x: print(f"  {n:40}" + ("none" if not x["trades"] else f"{x['trades']:6} trades, open {x['open']}, won {x['won']:.1f}%, before {x['before']:+.2f}%, after {x['after']:+.2f}%, win {x['win'] or 0:+.2f}, loss {x['loss'] or 0:+.2f}, lead {x['lead']:+.2f}, t {x['t'] or 0:.1f}, {x['sessions']:.0f} sessions"))
    for name, p in parts.items():
        print(name, p["companies"], "companies", "PASSES" if p["passes"] else "does not pass")
        line("the rules", p["all"])
        for y, v in p["years"].items():
            line(str(y), v)
        for v in p["steps"]:
            line(v["name"], v)
        line("upper half of the list", p["upper"]), line("lower half of the list", p["lower"]), line("bought at 15:15 every third day", p["every"])
        print("   account", tidy(p["account"], 1))


main()
