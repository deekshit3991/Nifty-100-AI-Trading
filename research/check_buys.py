"""Check backend/app/buys.py with plain loops, straight from the stored bars, scores and filings. Prints differences, not profits.

plain    find every entry of the list and follow every trade of 40 companies again, written out separately, and compare the trades with backend/seed/buy_list.json if it is there
ahead    find the entries of 240 days again from charts that end at 15:00 that day, built the way the live list builds them

Run from the project folder: docker compose run --rm --no-deps -T -v ./backend/seed:/srv/seed migrate python - < research/check_buys.py"""
import json
import random
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from multiprocessing import get_context
from pathlib import Path
from statistics import median

from sqlalchemy import select, text

from app import buys as B
from app import support as S
from app.core.db import engine, session_scope
from app.models import Instrument

SEED = Path("/srv/seed/buy_list.json")
FROM = date(2025, 1, 1)


def fees(bought, sold):
    """Zerodha delivery: STT 0.1% each way, stamp 0.015% on the purchase, exchange 0.00307% and SEBI 0.0001% with 18% GST, and 15.34 for the sale."""
    return .001 * bought + .001 * sold + .00015 * bought + (bought + sold) * (.0000307 + .000001) * 1.18 + 15.34


def zones(points):
    """points: (when, price, is it a low). Lowest price first; a zone reaches 1.5% above its lowest point."""
    points, out = sorted(points, key=lambda p: p[1]), []
    while points:
        base = points[0][1]
        inside = [p for p in points if p[1] <= base * 1.015]
        points = points[len(inside):]
        if len([p for p in inside if p[2]]) >= 2:
            out.append((inside[0][1], inside[-1][1]))
    return out


def turning(rows, side):
    """rows: (when, high, low)"""
    out = []
    for i in range(len(rows)):
        if i < side or i + side >= len(rows):
            continue
        around = rows[i - side:i + side + 1]
        if all(rows[i][2] <= r[2] for r in around):
            out.append((i, rows[i][2], True))
        if all(rows[i][1] >= r[1] for r in around):
            out.append((i, rows[i][1], False))
    return out


def again(s, i):
    """Every signal, and the way out of a trade, from raw bars."""
    day = [tuple(r) for r in s.execute(text("select session_date, open::float8, high::float8, low::float8, close::float8 from market_bar where instrument_id = :i and interval = 'day' order by 1"), {"i": i})]
    quarter = defaultdict(list)
    for d, t, *x in s.execute(text("select session_date, ts at time zone 'Asia/Kolkata', open::float8, high::float8, low::float8, close::float8 from market_bar where instrument_id = :i and interval = '15minute' order by ts"), {"i": i}):
        quarter[d].append((t, *x))
    cash = [(d, a) for d, a, _ in s.execute(text("select distinct ex_date, cash_amount::float8, subject from corporate_action where instrument_id = :i and cash_amount is not null"), {"i": i})]
    split = [(d, f) for d, f in s.execute(text("select distinct ex_date, price_factor::float8 from corporate_action where instrument_id = :i and price_factor is not null"), {"i": i})]
    signals = []
    for k, (d, *_) in enumerate(day):
        bars = quarter[d]
        if d < FROM or len(bars) < 20 or k < 60:
            continue
        monday = d - timedelta(days=d.weekday())
        daily = zones([p for p in turning([(x[0], x[2], x[3]) for x in day[:k]], 5) if p[0] >= k - 250])
        weeks = {}
        for x in day[:k]:
            w = x[0] - timedelta(days=x[0].weekday())
            if w < monday:
                a = weeks.get(w, (w, 0, 1e12))
                weeks[w] = (w, max(a[1], x[2]), min(a[2], x[3]))
        weeks = [weeks[w] for w in sorted(weeks)]
        weekly = zones([p for p in turning(weeks, 2) if p[0] >= len(weeks) - 104])
        meet = lambda a, b: a[0] <= b[1] * 1.005 and b[0] <= a[1] * 1.005
        both = [("day", z) for z in daily if any(meet(z, y) for y in weekly)] + [("week", z) for z in weekly if any(meet(z, y) for y in daily)]
        peak = max(x[2] for x in day[k - 20:k])
        both = sorted([(kind, z) for kind, z in both if day[k - 1][4] >= z[0] and peak >= z[1] * 1.03], key=lambda x: (-x[1][1], x[0]))
        best = None
        for j in range(len(bars) - 1):
            for kind, (low, high) in both:
                first = next((m for m in range(j + 1) if bars[m][3] <= high * 1.0025), None)
                if first is None or any(b[4] < low * .99 for b in bars[first:j + 1]):
                    continue
                ago = bars[j - 1] if j else quarter[day[k - 1][0]][-1] if quarter[day[k - 1][0]] and day[k - 1][0] >= FROM else None
                t, o, h, l, c = bars[j]
                if ago and c > high and c > o and c > ago[2] and c <= high * 1.02:
                    best = (bars[j + 1][0], bars[j + 1][1], low, high)
                    break
            if best:
                break
        if best:
            signals.append(best)
    line = [(d, *b) for d, *_ in day if d >= FROM for b in quarter[d]]
    close = {x[0]: x[4] for x in day}
    spot = {b[1]: n for n, b in enumerate(line)}

    def out(at, price):
        stop, target = price * .9, price * 1.1
        n = spot[at]
        while n < len(line):
            d, t, o, h, l, c = line[n]
            if l <= stop:
                return t, min(o, stop), "stop"
            if h >= target:
                return t, max(o, target), "target"
            n += 1
        return line[-1][1], close[line[-1][0]], "open"

    def money(at, price, sold, got, how, spread):
        buy, sell = price * (1 + .0005 * spread), got * (1 - (.001 if how == "stop" else .0005) * spread)
        q = int(100_000 // buy) or 1
        extra = 0
        for d, a in cash:
            if at.date() < d <= sold.date():
                for e, f in split:
                    a *= f if e > d else 1
                extra += a
        return 100 * (q * (sell - buy + extra) - fees(q * buy, q * sell)) / (q * buy)
    return signals, out, money


def index_there(s, kept, symbol, at):
    """Does the index stand at a support level at this moment? Levels from the days before, today only from candles that were over."""
    if symbol not in kept:
        i = s.scalar(text("select id from instrument where kind = 'index' and symbol = :s"), {"s": symbol})
        kept[symbol] = ([tuple(r) for r in s.execute(text("select session_date, open::float8, high::float8, low::float8, close::float8 from market_bar where instrument_id = :i and interval = 'day' order by 1"), {"i": i})],
                        [tuple(r) for r in s.execute(text("select ts at time zone 'Asia/Kolkata', low::float8, close::float8 from market_bar where instrument_id = :i and interval = '15minute' and session_date >= '2025-01-01' order by ts"), {"i": i})])
    rows, candles = kept[symbol]
    past, today = [r for r in rows if r[0] < at.date()], [c for c in candles if c[0].date() == at.date() and c[0] < at]
    daily = zones([p for p in turning([(r[0], r[2], r[3]) for r in past], 5) if p[0] >= len(past) - 250])
    monday, weeks = at.date() - timedelta(days=at.weekday()), defaultdict(list)
    for r in past:
        if (w := r[0] - timedelta(days=r[0].weekday())) < monday:
            weeks[w].append(r)
    weeks = [(w, max(r[2] for r in g), min(r[3] for r in g)) for w, g in sorted(weeks.items())]
    weekly = zones([p for p in turning(weeks, 2) if p[0] >= len(weeks) - 104])
    lowest, now = min([r[3] for r in past[-2:]] + [c[1] for c in today]), today[-1][2] if today else past[-1][4]
    top = max(r[2] for r in past[-20:])
    good = lambda z, others: any(z[0] <= y[1] * 1.005 and y[0] <= z[1] * 1.005 for y in others) and top >= z[1] * 1.02 and lowest <= z[1] * 1.005 and z[0] <= now <= z[1] * 1.02
    return any(good(z, weekly) for z in daily) or any(good(z, daily) for z in weekly)


def results(s, i):
    """(when, profit growth) of each quarter's first results."""
    first = {}
    for end, basis, at, profit in s.execute(text("""select period_end, basis, published_at at time zone 'Asia/Kolkata', (select max(value)::float8 from financial_fact a where a.filing_id = f.id and metric = 'net_profit' and period_type = 'quarter')
            from financial_filing f where instrument_id = :i and not is_revision order by published_at"""), {"i": i}):
        first.setdefault((end, basis), (at, profit))
    out = []
    for end in {e for e, _ in first}:
        growth = None
        for basis in ("consolidated", "standalone"):
            old = [first[e, b] for e, b in first if b == basis and 355 <= (end - e).days <= 375]
            now = first.get((end, basis))
            if growth is None and now and old and now[1] is not None and old[0][1] and old[0][0] < now[0]:
                growth = (now[1] - old[0][1]) / abs(old[0][1])
        out.append((min(at for (e, _), (at, _) in first.items() if e == end), growth))
    return out


def forbidden(releases, days, close, wide, at):
    """Results due by the end of the next session, or bad ones in the last 3 sessions."""
    k = days.index(at.date())
    following = days[k + 1] if k + 1 < len(days) else at.date() + timedelta(days=1)
    for out, growth in releases:
        if out > at:
            if out.date() <= following:
                return True
            continue
        reacts = next((n for n, d in enumerate(days) if d > out.date() or d == out.date() and out.time() < time(15, 30)), None)
        if reacts is None or not reacts <= k <= reacts + 2:
            continue
        if growth is not None and growth < 0:
            return True
        if k > reacts > 0 and days[reacts] in wide and days[reacts - 1] in wide and close[reacts] / close[reacts - 1] - wide[days[reacts]] / wide[days[reacts - 1]] <= -.02:
            return True
    return False


def plain(i):
    said, kept = [], {}
    with session_scope() as s:
        x = s.get(Instrument, i)
        c = B.load(s, x)
        if not c:
            return x.symbol, 0, 0, 0, 0, []
        signals, out, money = again(s, i)
        rows = s.execute(text("select session_date, close::float8, volume::float8 from market_bar where instrument_id = :i and interval = 'day' order by 1"), {"i": i}).all()
        candles = {t: (o, k) for t, o, k in s.execute(text("select ts at time zone 'Asia/Kolkata', open::float8, close::float8 from market_bar where instrument_id = :i and interval = '15minute' and session_date >= '2025-01-01'"), {"i": i})}
        scores = {d: (q, v) for d, q, v in s.execute(text("select session_date, quality::float8, valuation::float8 from wide_score where instrument_id = :i"), {"i": i})}
        wide = dict(s.execute(text("select session_date, close::float8 from market_bar b join instrument n on n.id = b.instrument_id where n.symbol = 'NIFTY 100' and interval = 'day'")).all())
        releases, days, close = results(s, i), [r[0] for r in rows], [r[1] for r in rows]
        sector = B.index_of(x.symbol, x.industry)
        begins = s.scalar(text("select min(session_date) from market_bar b join instrument n on n.id = b.instrument_id where n.kind = 'index' and n.symbol = :s and interval = 'day'"), {"s": sector})
        sector = "NIFTY 100" if begins is None or begins > date(2023, 2, 1) else sector
        mine = []
        for bought, _, low, high in signals:
            day = bought.date()
            three, last = datetime.combine(day, time(15)), candles.get(datetime.combine(day, time(14, 45)))
            if bought > three or not last or not low <= last[1] <= high * 1.02:
                continue
            k = days.index(day)
            quality, value = scores.get(days[k - 1], (None, None))
            traded = median(r[1] * r[2] for r in rows[k - 20:k])
            good = quality is not None and value is not None and quality >= 69.95 and value >= 54.95 and traded >= 5e7 and not forbidden(releases, days, close, wide, three)
            mine.append((day, last[1], good, quality, value, round(traded), index_there(s, kept, sector, three), min((t for t in candles if t.date() == day and t.time() >= time(15, 15)), default=None)))
    picks = B.scan(c)
    theirs = [(c.s.dates[p.k], p.price, not B.lacking(p), p.quality, p.value, round(p.traded), bool(p.index), c.bars[p.buy][0] if p.buy else None) for p in picks]
    if mine != theirs:
        said.append((x.symbol, "entries differ", sorted(set(mine) ^ set(theirs), key=str)[:4]))
    trades, busy = [], date(2000, 1, 1)
    for day, _, good, *_, at in mine:
        if good and at and day > busy:
            price = candles[at][0]
            sold, got, how = out(at, price)
            trades.append((at, sold, how, round(got, 4), round(money(at, price, sold, got, how, 1 if x.is_active else 3), 4)))
            busy = sold.date()
    got = [(c.bars[t.n][0], c.bars[t.end][0], t.how, round(t.exit, 4), round(t.pct, 4)) for _, t in B.play(c, picks, B.rules_of(x.is_active))]
    if trades != got:
        said.append((x.symbol, "trades differ", trades, got))
    stored = 0
    if SEED.exists():
        there = sorted((t["at"], t["sold"], t["how"]) for t in json.loads(SEED.read_text())["list"] if t["symbol"] == x.symbol)
        stored = len(there)
        if there != sorted((a.isoformat(), b.isoformat(), how) for a, b, how, *_ in trades):
            said.append((x.symbol, "the stored trades differ", there, trades))
    return x.symbol, len(mine), sum(m[2] for m in mine), len(trades), stored, said


def ending(c, day):
    """The charts as they stood the evening before `day`."""
    k = c.s.at[day]
    s = replace(c.s, dates=c.s.dates[:k], **{f: getattr(c.s, f)[:k] for f in "ohlcv"}).prepare()
    return S.Chart(s, [b for b in c.bars if b[5] < k], c.releases, {d: v for d, v in c.index.items() if d < day}, {d: v for d, v in c.scores.items() if d < day}, None, {d: v for d, v in c.quality.items() if d < day})


def ahead(i):
    with session_scope() as s:
        c = B.load(s, s.get(Instrument, i))
    if not c or not c.sector:
        return 0, 0, []
    full, days, bad = {c.s.dates[p.k]: p for p in B.scan(c)}, [c.s.dates[k] for k in c.first if k > 60 and c.count[k] >= 25 and c.s.dates[k] in c.sector.s.at], []
    draw = random.Random(i)
    chosen = draw.sample(days, min(2, len(days))) + draw.sample(sorted(set(full) & set(days)), min(4, len(set(full) & set(days))))
    early = lambda x, day: [(*b[:5], 0) for b in x.bars if b[0].date() == day and b[0].time() < time(15)]
    for day in chosen:
        cut = B.with_today(ending(c, day), day, early(c, day))
        today = early(c.sector, day)
        cut.sector = B.with_today(ending(c.sector, day), day, today) if today else c.sector
        a, b = full.get(day), next(iter(B.scan(cut, day)), None)
        same = lambda p: p and (p.price, p.quality, p.value, p.traded, p.signal.level, p.signal.other, p.signal.touch, p.signal.sign, p.index, p.below, p.blocked, B.lacking(p))
        # a release within two days is known from the notices when the list is live, and the next session is not on the calendar of the cut charts
        near = a and b and same(a) != same(b) and same(a)[:10] == same(b)[:10] and "Results were due" in f"{a.blocked}{b.blocked}"
        if same(a) != same(b) and not near:
            bad.append((c.s.symbol, day, same(a), same(b)))
    return len(chosen), sum(d in full for d in chosen), bad


def main():
    with session_scope() as s:
        clean = "id not in (select instrument_id from price_flag where kind = 'demerger' and session_date > '2023-01-01')"  # raw bars have a gap there
        ids = [list(s.scalars(select(Instrument.id).where(Instrument.in_500, Instrument.is_active == large, text(clean)).order_by(Instrument.symbol))) for large in (False, True)]
    engine().dispose()
    draw = random.Random(11)
    some = [i for group, n in zip(ids, (32, 8)) for i in draw.sample(group, min(n, len(group)))]
    with get_context("fork").Pool(10) as pool:
        a, b = pool.map_async(plain, some, chunksize=1), pool.map_async(ahead, some, chunksize=1)
        a, b = a.get(), b.get()
    wrong = [w for *_, said in a for w in said]
    print(f"plain: {len(a)} companies, {sum(x[1] for x in a)} times at support at 15:00, {sum(x[2] for x in a)} on the list, {sum(x[3] for x in a)} trades, {sum(x[4] for x in a)} of them stored; {len(wrong)} differ")
    missed = [w for *_, bad in b for w in bad]
    print(f"ahead: {sum(x[0] for x in b)} days cut off at 15:00, {sum(x[1] for x in b)} at support; {len(missed)} differ")
    for w in (wrong + missed)[:8]:
        print("  ", w)


main()
