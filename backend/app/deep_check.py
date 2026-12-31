"""Checks a deep research report, and a text about what a company does. claude/deep_research_prompt.md holds an exact copy, which Claude runs before saving."""
import datetime, json, os, re, sys
SRC = ["t10", 1, 8]
POINT = {"title": "t80", "detail": "t400", "sources": SRC}
SPEC = {
 "schema_version": (1,), "prompt_version": ("3",), "request_id": "t40", "symbol": "t20", "company": "t100",
 "run_date": "d", "price": {"value": "n?", "date": "d?"},
 "verdict": ("clear", "clear_with_conditions", "avoid", "not_enough_evidence"),
 "headline": "t120", "summary": "t600", "must_believe": "t400",
 "next_results": {"date": "d?", "note": "t200"},
 "conditions": [{"text": "t300", "status": ("met", "not_met", "unknown"), "evidence": "t300", "sources": SRC}, 0, 5],
 "at_gain_10": {"default": ("exit", "hold"), "why": "t500", "hold_only_if": ["t300", 1, 4]},
 "at_loss_10": "t500",
 "reasons_for": [POINT, 1, 3], "reasons_against": [POINT, 1, 3],
 "questions": [{"id": (1, 2, 3, 4, 5, 6, 7), "answer": "t1200", "confidence": ("high", "medium", "low"), "sources": SRC}, 7, 7],
 "payments_to_promoter": [{"item": "t100", "previous_year": "n?", "latest_year": "n?", "latest_year_end": "d", "unit": "t20", "note": "t200?", "sources": SRC}, 0, 8],
 "estimate": {"method": "t800", "back_check": "t500", "back_check_error_pct": "n?", "next_quarter": "t400?"},
 "scenarios": [{"name": "t80", "assumption": "t300", "value_per_share": "n", "change_pct": "n"}, 0, 6],
 "would_change_verdict": ["t300", 1, 6],
 "scores_missed": [{"score": "t60", "gap": "t400", "sources": SRC}, 0, 6],
 "not_checked": ["t300", 0, 12],
 "sources": [{"id": "t10", "title": "t200", "url": "t2000?", "date": "d?", "opened": "b",
   "kind": ("app", "filing", "company", "regulator", "market_data", "press", "broker")}, 2, 60],
}
ICONS = ("bank", "bed", "bike", "bolt", "building", "car", "chip", "cup", "drop", "factory", "flask", "gear", "leaf", "melt", "mine", "paper", "people", "person", "phone", "pill", "plane", "rupee", "screen", "shield", "shop", "tower", "truck", "wrench")
BUSINESS = {
 "schema_version": (1,), "prompt_version": ("b1",), "request_id": "t40", "symbol": "t20", "company": "t100", "run_date": "d",
 "line": "t110", "short": "t60", "since": "n",
 "facts": [{"value": "t18", "label": "t40", "sources": SRC}, 2, 2],
 "steps": [{"icon": ICONS, "title": "t34", "text": "t70"}, 3, 3],
 "parts": {"title": "t60", "list": [{"name": "t40", "pct": "n"}, 0, 5], "sources": ["t10", 0, 8]},
 "moats": [{"name": "t36", "strength": (1, 2, 3), "text": "t80"}, 3, 4], "weak": "t140",
 "rivals": {"title": "t90", "unit": "t14?", "list": [{"name": "t40", "symbol": "t20?", "value": "n?", "note": "t80?", "me": "b"}, 2, 6], "sources": SRC},
 "flags": [{"tone": ("good", "watch"), "title": "t34", "text": "t90", "sources": SRC}, 3, 4],
 "story": [{"year": "n", "text": "t60"}, 3, 5],
 "not_checked": ["t200", 0, 6],
 "sources": [{"id": "t10", "title": "t200", "url": "t2000?", "date": "d?", "opened": "b",
   "kind": ("app", "filing", "company", "regulator", "market_data", "press", "broker")}, 2, 20],
}
def is_date(v):
    try: return isinstance(v, str) and str(datetime.date.fromisoformat(v)) == v
    except ValueError: return False
def check(v, s, at, bad):
    if isinstance(s, dict):
        if not isinstance(v, dict): return bad.append(f"{at}: must be an object")
        for k in sorted(set(s) ^ set(v)): bad.append(f"{at}.{k}: {'missing' if k in s else 'not allowed'}")
        for k in s.keys() & v.keys(): check(v[k], s[k], f"{at}.{k}", bad)
    elif isinstance(s, list):
        if not isinstance(v, list) or not s[1] <= len(v) <= s[2]: return bad.append(f"{at}: needs a list of {s[1]} to {s[2]}")
        for i, x in enumerate(v): check(x, s[0], f"{at}[{i}]", bad)
    elif isinstance(s, tuple):
        if isinstance(v, bool) or v not in s: bad.append(f"{at}: must be one of {s}")
    elif not (v is None and s.endswith("?")):
        kind, size = s[0], s[1:].rstrip("?")
        ok = {"t": lambda: isinstance(v, str) and 0 < len(v.strip()) and len(v) <= int(size), "d": lambda: is_date(v),
              "n": lambda: isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e12, "b": lambda: isinstance(v, bool)}[kind]()
        if not ok: bad.append(f"{at}: does not fit {s}")
def sources(x, bad):
    src = {s["id"]: s for s in x["sources"]}
    if len(src) != len(x["sources"]): bad.append("sources: ids repeat")
    for s in x["sources"]:
        if s["kind"] != "app" and not re.fullmatch(r"https?://\S+", s["url"] or ""): bad.append(f"source {s['id']}: needs a web link")
    return src
def names(x, name, bad):
    if not re.fullmatch(r"[A-Z0-9&-]{1,20}", x["symbol"]) or not re.fullmatch(r"[A-Za-z0-9-]{6,40}", x["request_id"]): bad.append("symbol or request_id: wrong characters")
    if name != f"{x['run_date']}-{x['symbol']}-{x['request_id']}.json": bad.append("file name does not match its contents")
def business_problems(x, name):
    bad = []
    check(x, BUSINESS, "file", bad)
    if bad: return bad
    src, year = sources(x, bad), int(x["run_date"][:4])
    for at, used in [("parts", x["parts"]), ("rivals", x["rivals"])] + [(f"{k}[{i}]", v) for k in ("facts", "flags") for i, v in enumerate(x[k])]:
        for u in sorted(set(used["sources"]) - set(src)): bad.append(f"{at}: unknown source {u}")
        if used["sources"] and not any(src.get(u, {}).get("opened") for u in used["sources"]): bad.append(f"{at}: no opened source")
    parts, rivals, years = x["parts"]["list"], x["rivals"]["list"], [s["year"] for s in x["story"]]
    if len(parts) == 1 or parts and not 98 <= sum(p["pct"] for p in parts) <= 102: bad.append("parts: must add up to 100, or be left empty")
    if any(p["pct"] <= 0 for p in parts) or parts and not x["parts"]["sources"]: bad.append("parts: each must be above 0 and the list needs a source")
    if sum(r["me"] for r in rivals) != 1: bad.append("rivals: exactly one entry is the company itself")
    if len({r["value"] is None for r in rivals}) != 1 or any((r["value"] or 0) < 0 for r in rivals): bad.append("rivals: give every one a value, or none")
    if years != sorted(years) or not all(1600 < y <= year + 15 and y == int(y) for y in years + [x["since"]]) or x["since"] > year: bad.append("story, since: years must be whole and in order")
    if "watch" not in [f["tone"] for f in x["flags"]]: bad.append("flags: needs at least one to watch")
    names(x, name, bad)
    return bad
def problems(x, name):
    bad = []
    check(x, SPEC, "file", bad)
    if bad: return bad
    src = sources(x, bad)
    for key in ("conditions", "reasons_for", "reasons_against", "questions", "payments_to_promoter", "scores_missed"):
        for i, item in enumerate(x[key]):
            for u in sorted(set(item["sources"]) - set(src)): bad.append(f"{key}[{i}]: unknown source {u}")
            if key != "questions" and not any(src.get(u, {}).get("opened") for u in item["sources"]): bad.append(f"{key}[{i}]: no opened source")
    for i, p in enumerate(x["payments_to_promoter"]):
        a, b = p["previous_year"], p["latest_year"]
        if a and b and not 0.5 <= b / a <= 2 and not p["note"]: bad.append(f"payments_to_promoter[{i}]: more than doubled or halved, so note must say why")
    if [q["id"] for q in x["questions"]] != [1, 2, 3, 4, 5, 6, 7]: bad.append("questions: must be 1 to 7 in order")
    if x["verdict"] == "clear_with_conditions" and len(x["conditions"]) < 3: bad.append("conditions: needs 3 to 5")
    err, price, moves = x["estimate"]["back_check_error_pct"], x["price"]["value"], [s["change_pct"] for s in x["scenarios"]]
    if moves and (err is None or abs(err) > 20): bad.append("scenarios: must be empty when the back check fails")
    if moves and price:
        for want, words in ((0, "today's conditions must give today's price"), (10, "needs one for a 10% rise"), (-10, "needs one for a 10% fall")):
            if not any(abs(m - want) <= 1 for m in moves): bad.append(f"scenarios: {words}")
    for s in x["scenarios"]:
        if price and abs((s["value_per_share"] / price - 1) * 100 - s["change_pct"]) > 1: bad.append(f"scenario {s['name']}: change_pct does not match")
    names(x, name, bad)
    return bad
if __name__ == "__main__":
    x = json.load(open(sys.argv[1], encoding="utf-8"))
    bad = (business_problems if "moats" in x else problems)(x, os.path.basename(sys.argv[1]))
    print("\n".join(bad) or "OK"); sys.exit(bool(bad))
