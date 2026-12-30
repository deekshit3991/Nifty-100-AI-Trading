"""The buy list: good companies of the Nifty 500 at an attractive price and at support. The rules, the order of the list and the argument for each company.

PLAN (written 29 December 2026, while the 400 companies outside the Nifty 100 were being loaded and before any result of them; the idea, the 10% stop and the 10% target are the owner's)
* Companies: today's Nifty 500. The 400 outside the Nifty 100 have been in no study before. The test is judged on them alone. The Nifty 100 and all 500 are shown beside it and decide nothing.
* Quality: the app's quality score (screen.py) was 70 or more the evening before. Valuation: its valuation score was 55 or more. Both marks are the app's own from before. Here the peers are those of the whole
  Nifty 500. Companies without a score are left out: insurers, holding companies, brokers and those with too few results.
* Support, on three charts, as described in support.py: a level on the weekly and on the daily chart, a fall to it, and a green 15-minute candle that closes back above it.
* Decided at 15:00. The candle has to be finished by then, and at 15:00 the price must still be between the lower edge of the level and 2% above its upper edge. Bought at the open of the 15:15 candle, which leaves
  15 minutes to read and approve.
* Not bought when results are due by the end of the next session or in the 3 sessions after bad results (support.py), nor when less than 5 crore rupees change hands on a usual day (middle of 20 sessions).
* Stop 10% below and target 10% above the purchase, no trailing, no time limit, 1 lakh a trade, one trade at a time per company. Trades that are still open count at the last price, after charges.
  Outside the Nifty 100 each order loses three times as much to the spread: 0.15%, and 0.3% at a stop.
* It works if, for the 400 companies, the average after costs is above zero and above that of holding the average one of them over the same days, for purchases in 2025 and in 2026, with 100 trades or more and t of 3 or
  more by month of purchase (Newey-West, 3 months). Today's members applied to the past flatter every result; the comparison with holding the same companies takes out only part of that.
* The sector index at its own support (support.py, at 15:00) is a filter that can be switched on. Shown beside the result, deciding nothing. So are the conditions one by one.
* Order of the list: 35% quality score, 35% valuation score, 15% support (40 points for the two turns up needed on each chart, 10 more for each further one, 100 at most) and 15% sector index (100 at its own
  support, 50 when 5% or more below its highest price of 60 sessions, else 0). The test also shows whether the upper half of the trades by this order did better than the lower half.
* Claude's daily research moves a company up or down by at most 15 points: filings of the last 30 days count 10 when of high importance and 5 when of medium, themes of the latest file 3. It is too new to be tested.
  The market score is shown but moves nothing: it was tested before and did not help.
* Three simpler support rules were tried on the Nifty 100 before this one and did not pass, the closest of them to this one with 268 trades and 0.2 points a trade behind holding. That is why only the 400 others decide.
* The owner asked to see the list whatever the test says. If it does not pass, the page says so. From 30 December 2026 every entry given at 15:00 is followed as it was given.
"""
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from statistics import median

from sqlalchemy import text

from . import support as S
from .screen import PUBLIC_BANKS, QUALITY_MARK, VALUATION_MARK
from .trading import sector_of

VERSION, BEGIN = "1", date(2026, 12, 30)
DECIDE, LAST, BUY = time(15, 0), time(14, 45), time(15, 15)
LIQUID, DAYS = 5e7, 20  # rupees a day
HIGH_DAYS, CORRECTED = 60, .05
RULES, SMALL_SLIP = S.Rules(stop=.10, target=.10), 3
NEWS_DAYS, NEWS_LIMIT = 30, 15
WEIGHTS = {"quality": .35, "valuation": .35, "support": .15, "sector": .15}
PRIVATE_BANKS = {"AUBANK", "BANDHANBNK", "CUB", "FEDERALBNK", "IDBI", "IDFCFIRSTB", "INDUSINDBK", "J&KBANK", "KARURVYSYA", "RBLBANK", "YESBANK"}


def index_of(symbol: str, industry: str | None) -> str:
    return "NIFTY PSU BANK" if symbol in PUBLIC_BANKS else "NIFTY PVT BANK" if symbol in PRIVATE_BANKS else sector_of(symbol, industry) or S.FALLBACK


def load(s, inst) -> S.Chart | None:
    """A company's charts with its scores among the Nifty 500."""
    q, v = {}, {}
    for d, a, b in s.execute(text("select session_date, quality::float8, valuation::float8 from wide_score where instrument_id = :i and version = (select max(version) from wide_score)"), {"i": inst.id}):
        q[d], v[d] = a, b
    c = S.load(s, inst, v, index_of(inst.symbol, inst.industry))
    if c:
        c.quality = q
    return c


def with_today(c: S.Chart, day: date, candles: list[tuple]) -> S.Chart:
    """The charts as they stand at 15:00 on `day`: `candles` are its finished 15-minute candles (time in India, open, high, low, close, volume)."""
    x, k, now = c.s, len(c.s.dates), candles[-1][4]
    fresh = [candles[0][1], max(b[2] for b in candles), min(b[3] for b in candles), now, sum(b[5] for b in candles)]
    s = replace(x, dates=[*x.dates, day], **{f: [*getattr(x, f), v] for f, v in zip("ohlcv", fresh)}).prepare()
    at = datetime.combine(day, DECIDE)  # the candle that is just beginning: nothing is known of it but its first price
    return S.Chart(s, [*c.bars, *((*b[:5], k) for b in candles), (at, now, now, now, now, k)], c.releases, c.index, c.scores, c.sector, c.quality)


def rules_of(large: bool) -> S.Rules:
    return RULES if large else replace(RULES, slip=SMALL_SLIP)


# ---------- the signal at 15:00 ----------
@dataclass
class Pick:
    """A company at support at 15:00 on session `k`, whatever its scores."""
    k: int
    price: float  # at 15:00
    signal: S.Signal
    buy: int | None  # the 15:15 candle; none while the day is not over
    quality: float | None
    value: float | None
    traded: float
    index: tuple | None  # the sector index at its own support
    below: float | None  # how far the index stands below its highest price of 60 sessions
    blocked: str | None

    @property
    def ups(self) -> int:
        return sum(t[3] == "low" for z in (self.signal.level, self.signal.other) if z for t in z.turns)


def below_high(c: S.Chart, k: int, at: datetime) -> float | None:
    x = c.sector
    j = x.s.at.get(c.s.dates[k]) if x else None
    if not j:
        return None
    today = [b for b in x.bars[x.first[j]:x.first[j] + x.count[j]] if b[0] < at] if j in x.first else []
    now = today[-1][4] if today else x.s.c[j - 1]
    return 1 - now / max([*x.s.h[max(0, j - HIGH_DAYS):j], *(b[2] for b in today)])


def scan(c: S.Chart, since: date | None = None) -> list[Pick]:
    out, x = [], c.s
    for g in S.scan(c, since):
        if c.bars[g.n][0].time() > DECIDE:
            continue
        day = range(c.first[g.k], c.first[g.k] + c.count[g.k])
        last = next((n for n in day if c.bars[n][0].time() == LAST), None)
        if last is None or not g.level.low <= c.bars[last][4] <= g.level.high * (1 + S.CHASE):
            continue
        at, eve = datetime.combine(x.dates[g.k], DECIDE), x.dates[g.k - 1]
        out.append(Pick(g.k, c.bars[last][4], g, next((n for n in day if c.bars[n][0].time() >= BUY), None), c.quality.get(eve), c.scores.get(eve),
                        median(x.c[j] * x.v[j] for j in range(max(0, g.k - DAYS), g.k)), S.index_level(c, g.k, at), below_high(c, g.k, at), S.results_near(c, g.k, at)))
    return out


def lacking(p: Pick, quality: float | None = QUALITY_MARK, value: float | None = VALUATION_MARK, index: bool = False) -> str | None:
    """The first thing that keeps the company off the list."""
    for score, mark, name in ((p.quality, quality, "quality"), (p.value, value, "valuation")):
        if mark and score is None:
            return f"There was no {name} score"
        if mark and round(score, 1) < mark:
            return f"The {name} score was {score:.1f}, below {mark:g}"
    if p.traded < LIQUID:
        return f"Only ₹{p.traded / 1e7:.1f} crore changes hands on a usual day"
    return p.blocked or ("Its sector index was not at support" if index and not p.index else None)


def play(c: S.Chart, picks: list[Pick], r: S.Rules, **wanted) -> list[tuple[Pick, S.Trade]]:
    """One trade at a time, bought at 15:15."""
    out, busy = [], -1
    for p in picks:
        if p.k <= busy or p.buy is None or lacking(p, **wanted):
            continue
        t = S.follow(c, p.buy, c.bars[p.buy][1], r)
        out.append((p, t))
        busy = c.bars[t.end][5]
    return out


# ---------- the order of the list ----------
def points(p: Pick) -> dict[str, float]:
    return {"quality": p.quality, "valuation": p.value, "support": min(100, 40 + 10 * (p.ups - 4)), "sector": 100 if p.index else 50 if (p.below or 0) >= CORRECTED else 0}


def conviction(p: Pick) -> float:
    return sum(WEIGHTS[k] * v for k, v in points(p).items())


# ---------- Claude's research and the market ----------
@dataclass
class News:
    items: dict[int, list[dict]]  # filings of the last 30 days, newest first
    themes: list[dict]
    run: dict | None  # the latest file
    market: dict | None


def news(s, day: date) -> News:
    """What was known by the end of `day`: filings, themes and the market score of the evening before."""
    items = defaultdict(list)
    for i, d, url in s.execute(text("""select a.instrument_id, a.payload, a.source_url from research_assessment a join research_run r on r.id = a.run_id
            where a.kind = 'filing' and a.instrument_id is not null and not r.superseded and a.review_status <> 'rejected' and not (a.needs_review and a.review_status = 'pending')
              and (a.payload ->> 'published_at')::timestamptz > :a and r.run_date <= :z order by a.payload ->> 'published_at' desc"""),
                               {"a": datetime.combine(day - timedelta(days=NEWS_DAYS), time()), "z": day}):
        items[i].append({"impact": d.get("impact"), "importance": d.get("materiality"), "fact": (d.get("reported_facts") or [d.get("category") or "Filing"])[0], "meaning": d.get("interpretation"),
                         "on": (d.get("published_at") or "")[:10], "url": url})
    run = s.execute(text("""select run_date, executive_summary, macro_summary, watch from research_run where not superseded and run_date between :a and :z
        order by run_date desc, id desc limit 1"""), {"a": day - timedelta(days=7), "z": day}).mappings().first()
    market = s.execute(text("select session_date, score::float8, regime from regime_score where session_date <= :d and version = (select max(version) from regime_score) order by session_date desc limit 1"), {"d": day}).mappings().first()
    return News(dict(items), [x for x in (run["watch"] if run else None) or [] if isinstance(x, dict)], run and {"date": run["run_date"], "summary": run["executive_summary"], "macro": run["macro_summary"]},
                market and {"date": market["session_date"], "score": market["score"], "regime": market["regime"]})


def moved(n: News, i: int, symbol: str) -> tuple[float, list[dict]]:
    """How far the research moves a company, and by what."""
    out = [{"points": (1 if x["impact"] == "positive" else -1) * (10 if x["importance"] == "high" else 5), "text": x["fact"], "meaning": x["meaning"], "on": x["on"], "url": x["url"]}
           for x in n.items.get(i, []) if x["impact"] in ("positive", "negative") and x["importance"] in ("high", "medium")]
    out += [{"points": 3 if t["outlook"] == "tailwind" else -3, "text": t.get("theme"), "meaning": t.get("why_it_matters"), "on": n.run["date"].isoformat(), "url": None}
            for t in n.themes if t.get("outlook") in ("tailwind", "headwind") and symbol in (t.get("symbols") or [])]
    return max(-NEWS_LIMIT, min(NEWS_LIMIT, sum(x["points"] for x in out))), out


# ---------- the argument ----------
rupees, said = S.rupees, S.said
listed = lambda items: items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def number(v: float, unit: str) -> str:
    return f"{v:.0f}%" if unit == "%" and abs(v) >= 10 else f"{v:.1f}%" if unit == "%" else f"{v:.1f} times" if unit == "x" else f"{v:.0f} {unit}".strip()


def zone(z: S.Level) -> str:
    return f"₹{z.low:,.0f} to ₹{z.high:,.0f}" if z.high >= 500 else f"{rupees(z.low)} to {rupees(z.high)}"


def thesis(p: Pick, d: dict | None) -> str:
    """The case in one sentence."""
    m = next((m for m in ((d or {}).get("valuation") or {}).get("measures") or [] if m["now"]), None)
    cheap = [f"{100 * (1 - m['now'] / m[k]):.0f}% below {t} {name}" for k, t in (("own_middle", "its usual"), ("peer_middle", "the middle of its peers in")) if m[k] and m["now"] <= .97 * m[k]
             for name in [m["name"].split(",")[0].lower()]][:1] if m else []
    price = f"that trades {cheap[0]}" if cheap else f"whose price is attractive for its record and growth ({p.value:.0f} of 100)"
    held = max(sum(t[3] == "low" for t in z.turns) for z in (p.signal.level, p.signal.other) if z)
    return f"{'A very good' if p.quality >= 85 else 'A good'} company {price} and has just turned up from a price level that held {S.times(held)} before."


def argue(c: S.Chart, p: Pick, d: dict | None, n: News, adjusted: tuple[float, list[dict]], due: date | None = None) -> tuple[list[dict], list[dict]]:
    """Why to buy, and what speaks against it. `d` is what stood behind the scores the evening before."""
    good, bad, x, z = [], [], c.s, p.signal
    name = x.symbol
    say = lambda where, kind, words, url=None: where.append({"kind": kind, "text": words, "url": url})
    parts = sorted(((q["name"].lower(), q["score"]) for q in (d or {}).get("quality") or [] if q["score"] is not None), key=lambda q: -q[1])
    strong = [f"{a} ({b:.0f})" for a, b in parts[:2] if b >= 70]
    facts = [f"{i['name']}: {number(i['raw'], i['unit'])}, against {number(i['peer'], i['unit'])} for its peers" for q in (d or {}).get("quality") or [] if q["key"] in ("returns", "assets", "cash")
             for i in q["inputs"][:1] if i["raw"] is not None and i["peer"] is not None and (i["score"] or 0) >= 60]
    say(good, "quality", f"A good business: quality score {p.quality:.0f} of 100" + (f", strongest in {listed(strong)}" if strong else "") + (f". {facts[0]}" if facts else "") + ".")
    v = (d or {}).get("valuation")
    m = next((m for m in (v or {}).get("measures") or [] if m["now"]), None)
    words = f"An attractive price: valuation score {p.value:.0f} of 100"
    if m:
        beside = [f"{m[k]:g} {t}" for k, t in (("own_middle", "usually"), ("peer_middle", "for its peers")) if m[k]]
        words += f". {m['name'].split(',')[0]} is {m['now']:g}" + (f", against {listed(beside)}" if beside else "")
    g = (v or {}).get("growth") or {}
    if g.get("raw") is not None and g["raw"] > 0:
        words += f". Yearly profit grew {number(g['raw'], '%')}"
    say(good, "valuation", words + ".")
    pair = {y.chart: y for y in (z.level, z.other) if y}
    ups = {k: sum(t[3] == "low" for t in y.turns) for k, y in pair.items()}
    seen = listed([f"{S.times(ups[k])} on the {w} chart" for k, w in (("week", "weekly"), ("day", "daily")) if k in ups])
    away = 100 * (p.price / z.level.high - 1)
    say(good, "support", f"At support: {zone(z.level)} has turned the price up {seen}. It came down to {rupees(c.bars[z.touch][3])} and closed back above the level by "
        f"{c.bars[z.n][0]:%H:%M}. At 15:00 it stood at {rupees(p.price)}, " + (f"{away:.1f}% above the level." if away >= .05 else "inside the level."))
    sector = c.sector.s.symbol if c.sector else None
    whose = "The Nifty 100, which stands in for a sector index," if sector == S.FALLBACK else sector
    if p.index:
        say(good, "sector", f"{whose} is at a support level of its own, {p.index[0].low:,.0f} to {p.index[0].high:,.0f}.")
    elif sector and p.below is not None:
        fell = p.below >= CORRECTED
        say(good if fell else bad, "sector", f"{whose} stands {100 * p.below:.0f}% below its highest price of the last {HIGH_DAYS} sessions, " + ("so it has corrected, but it is not at a support level of its own." if fell else "so it has not corrected and is not at support."))
    for e in adjusted[1]:
        say(good if e["points"] > 0 else bad, "research", f"Claude's research, {said(date.fromisoformat(e['on']))}: {e['text'].rstrip('.')}." + (f" {e['meaning']}" if e["meaning"] else ""), e["url"])
    weak = [f"{a} ({b:.0f})" for a, b in reversed(parts) if b < 50][:2]
    if weak:
        say(bad, "quality", f"Weak in {listed(weak)}.")
    peers = next((q for q in (v or {}).get("parts") or [] if q["key"] == "peers"), None)
    if peers and peers["score"] is not None and peers["score"] < 40:
        say(bad, "valuation", f"Dearer than most of its peers ({v['group']}): {peers['score']:.0f} of 100 on that part.")
    if g.get("raw") is not None and g["raw"] < 0:
        say(bad, "valuation", f"Yearly profit fell {number(-g['raw'], '%')}, so the low price may be deserved.")
    for k in (d or {}).get("checks") or []:
        if k["kind"] in ("surveillance", "audit"):
            say(bad, "check", k["text"], k.get("url"))
    if due:
        say(bad, "results", f"Results are due on {said(due)}. They can carry the price past the stop.")
    if n.market and n.market["score"] is not None:
        say(good if n.market["regime"] == "GREEN" else bad, "market", f"Market score {n.market['score']:.0f} of 100, {n.market['regime'].capitalize()}. It describes the mood and did not predict returns in our tests.")
    say(bad, "stop", f"If {name} closes below {rupees(z.level.low)}, the support has failed. The stop at {rupees(p.price * (1 - RULES.stop))} is a loss of about ₹10,000 on ₹1 lakh.")
    return good, bad


# ---------- not yet at support ----------
def next_level(c: S.Chart) -> tuple[S.Level, float] | None:
    """The nearest support level under the last close, on both charts, and how far down it is."""
    k, price = len(c.s.dates) - 1, c.s.c[-1]
    levels = c.levels(k)
    under = [z for z in levels if z.high <= price and S.partner(z, levels)]
    return (z := max(under, key=lambda z: z.high), 1 - z.high / price) if under else None
