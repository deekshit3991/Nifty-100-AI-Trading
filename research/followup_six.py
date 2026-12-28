# after the results of six_strategies.py had been seen: when the gains came, how much the order of signals matters, and the filter on its own.
# Then writes backend/seed/six_strategies.json for the app.
import json
import sys

import numpy as np

sys.argv = ["x", "/data"]
import six_strategies as X  # noqa: E402

D, r = X.Data(), json.load(open("/data/six.json"))
start = D.days.index(r["accounts"]["start"])
real, rng = D.place.copy(), np.random.default_rng(1)


def side(x):
    keep = ("before", "after", "excess", "win", "loss", "risk")
    return {"trades": x["trades"], **{k: round(x[k], 2) for k in keep if k in x}, **({"won": round(x["won"], 1), "sessions": round(x["sessions"], 1)} if "won" in x else {})}


def curve(x):
    return {k: round(v, 1) if isinstance(v, float) else [{"year": y["year"], "return": round(y["return"], 1)} for y in v] if k == "years" else v for k, v in x.items()}


accounts = {x["key"]: x for x in r["accounts"]["rows"]}
rows = []
for x in r["rows"]:
    t = D.trades(D.rules[x["key"]])
    early, late = t[t.i < start], t[t.i >= start]
    rows.append({"key": x["key"], "name": x["name"], "passes": x["passes"], "all": side(x["all"]), "years": [side(v) for v in x["periods"].values()], "early": side(X.describe(early)), "since": side(X.describe(late)),
                 "states": {s: side(v) for s, v in x["states"].items()}, "other": [{"name": o["name"], **side(o), "years": [round(v, 2) for v in o["by_period"]]} for o in x["other"]],
                 "plain": curve(accounts[x["key"]]["plain"]), "filtered": curve(accounts[x["key"]]["filtered"])})
luck = []
for _ in range(20):
    D.place = np.where(np.isnan(real), np.nan, rng.random(real.shape))
    luck.append(D.account(X.COMBINED, start, True)["total"])
D.place = real
(O, C), w, share = D.everyone, [1.0], 0.0  # all companies held equally, 100, 50 or 0% invested by the evening before, 0.17% of every change lost to costs
for t in range(start, len(D.days)):
    now = {"full": 1.0, "some": .5, "none": 0.0}[D.state[t - 1]]
    v = w[-1] * (1 + share * (O[t] / C[t - 1] - 1)) * (1 - .0017 * abs(now - share))
    share = now
    w.append(v * (1 + share * (C[t] / O[t] - 1)))
a = r["accounts"]
out = {"until": r["until"], "first": r["first"], "periods": ["2023-24", "2025", "2026"], "charges": round(r["charges"], 3), "slip": r["slip"], "already_over": round(r["already_over"]), "rows": rows,
       "start": a["start"], "holding": curve(a["holding"]), "holding_filtered": curve(D.curve(np.array(w[1:]), start)), "index": curve(a["index"]), "combined": curve(a["combined"]), "combined_plain": curve(a["combined_plain"]),
       "combined_order": [round(min(luck), 1), round(max(luck), 1)], "states": [{**s, "next20": round(s["next20"], 2)} for s in r["states"]]}
json.dump(out, open("/seed/six_strategies.json", "w"), indent=1)
for x in rows:
    print(x["key"], "before start", x["early"].get("trades"), x["early"].get("after"), "since", x["since"]["trades"], x["since"]["after"], "excess", x["since"]["excess"])
print(out["holding"], out["holding_filtered"], out["index"], out["combined"], out["combined_order"], sep="\n")
