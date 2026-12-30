"""What a company's page shows beside prices and filings: averages, support levels, owners, deals and the sector."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from sqlalchemy import select, text

from . import support as S
from . import trading as T
from . import valuation as V
from .core.timeutil import IST
from .models import Instrument


def rows(s, sql: str, **k) -> list[dict]:
    return [dict(r) for r in s.execute(text(sql), k).mappings()]


def ema(values: list[float], n: int) -> list[float]:
    out, a = [], 2 / (n + 1)
    for v in values:
        out.append(v if not out else out[-1] + a * (v - out[-1]))
    return out


def growth(s, ids: list[int]) -> dict[int, dict]:
    """Newest quarter against the same quarter a year before, consolidated where there is one. Files that contradict themselves are left out."""
    found: dict[int, dict] = defaultdict(dict)
    for i, basis, end, metric, value in s.execute(text("""select distinct on (f.instrument_id, f.basis, f.period_end, a.metric) f.instrument_id, f.basis, f.period_end, a.metric, a.value::float8
            from financial_filing f join financial_fact a on a.filing_id = f.id and a.metric in ('revenue', 'net_profit') and a.period_type = 'quarter'
            where f.status = 'parsed' and f.instrument_id = any(:ids) and not exists (select 1 from result_flag g where g.filing_id = f.id and g.kind in ('scale', 'year_to_date'))
            order by f.instrument_id, f.basis, f.period_end, a.metric, f.published_at desc"""), {"ids": ids}):
        found[i].setdefault((basis, end), {})[metric] = value
    out = {}
    for i, got in found.items():
        newest = max(end for _, end in got)
        basis = "consolidated" if ("consolidated", newest) in got else "standalone"
        now = got[basis, newest]
        old = next((v for (b, e), v in got.items() if b == basis and abs((newest - e).days - 365) <= 10), {})
        change = lambda k: 100 * (now[k] / old[k] - 1) if now.get(k) is not None and (old.get(k) or 0) > 0 else None
        out[i] = {"period": newest, "basis": basis, "revenue": now.get("revenue"), "profit": now.get("net_profit"), "profit_before": old.get("net_profit"), "revenue_growth": change("revenue"), "profit_growth": change("net_profit")}
    return out


def owners(s, ids: list[int], since: date) -> dict[int, list[dict]]:
    """Each quarter's owners from the newest file for it, oldest first."""
    out: dict[int, list[dict]] = defaultdict(list)
    for r in rows(s, """select distinct on (instrument_id, period_end) instrument_id, period_end, published_at, promoter_pct::float8 promoter, foreign_pct::float8 as foreign, domestic_pct::float8 domestic, mutual_pct::float8 mutual
            from shareholding where status = 'parsed' and domestic_pct is not null and instrument_id = any(:ids) and period_end >= :d and extract(month from period_end) in (3, 6, 9, 12)
            and period_end = (date_trunc('month', period_end) + interval '1 month - 1 day')::date order by instrument_id, period_end, published_at desc""", ids=ids, d=since):
        out[r.pop("instrument_id")].append(r)
    return out


def sector_view(s, symbol: str | None) -> dict | None:
    """The sector index, and the Nifty 100 companies counted to it."""
    inst = symbol and s.execute(text("select id, symbol from instrument where kind = 'index' and symbol = :s"), {"s": symbol}).first()
    firms = {r["id"]: r for r in rows(s, "select id, symbol, name, industry from instrument where kind = 'stock' and is_active") if T.sector_of(r["symbol"], r["industry"]) == symbol} if inst else {}
    if not firms:
        return None
    ids = [*firms, inst.id]
    closes = defaultdict(list)
    for i, c in s.execute(text("""select instrument_id, close::float8 from market_bar where interval = 'day' and instrument_id = any(:ids) and session_date > current_date - 130 order by ts"""), {"ids": ids}):
        closes[i].append(c)
    move = lambda i, n: 100 * (closes[i][-1] / closes[i][-1 - n] - 1) if len(closes[i]) > n else None
    history, grown, held = V.load(s, list(firms), date.today() - timedelta(days=600)), growth(s, list(firms)), owners(s, list(firms), date.today() - timedelta(days=400))
    members = []
    for i, f in firms.items():
        last, own = (history.get(i) or [None])[-1], held.get(i, [])
        step = own[-1] if len(own) > 1 and (own[-1]["period_end"] - own[-2]["period_end"]).days <= 100 else None
        members.append({"symbol": f["symbol"], "name": f["name"], "month": move(i, 20), "quarter": move(i, 60), "pe": V.ratio(closes[i][-1], last["eps"]) if last and closes[i] else None, "pb": V.ratio(closes[i][-1], last["book"]) if last and closes[i] else None,
                        "profit_growth": grown.get(i, {}).get("profit_growth"), "period": grown.get(i, {}).get("period"), "institutions": own[-1]["foreign"] + own[-1]["domestic"] if own else None,
                        "change": step and step["foreign"] + step["domestic"] - own[-2]["foreign"] - own[-2]["domestic"]})
    middle = lambda k: median(v) if len(v := [m[k] for m in members if m[k] is not None]) >= 2 else None
    return {"symbol": symbol, "month": move(inst.id, 20), "quarter": move(inst.id, 60),
            "members": sorted(members, key=lambda m: -(m["quarter"] if m["quarter"] is not None else -999)), "middle": {k: middle(k) for k in ("pe", "pb", "profit_growth", "quarter", "change")}}


def levels(x: T.Stock) -> list[dict]:
    """The nearest support levels at or under the last close, as the buy list sees them: on the weekly and on the daily chart."""
    c, price = S.Chart(x, []), x.c[-1]
    found = c.levels(len(x.dates) - 1)
    near = sorted((z for z in found if z.chart == "day" and z.low <= price and S.partner(z, found)), key=lambda z: -z.high)[:3]
    return [{"low": z.low, "high": z.high, "times": sum(t[3] == "low" for t in z.turns), "last": max(t[1] for t in z.turns)} for z in near]


FOLLOWED = "(is_active or in_500 or id in (select instrument_id from holding))"
_listed: dict = {}


def listing(s) -> dict:
    """For every company the app follows: the price, the nearest support and the past year. Kept until new prices are loaded or the list of companies changes."""
    key = s.execute(text(f"""select max(session_date), (select max(id) from ingestion_run where name in ('prices', 'universe') and status = 'succeeded'), (select count(*) from instrument where kind = 'stock' and {FOLLOWED}) from trading_session""")).one()
    if _listed.get("key") != tuple(key):
        firms = s.scalars(select(Instrument).where(Instrument.kind == "stock", text(FOLLOWED)).order_by(Instrument.symbol)).all()
        out = []
        for inst in firms:
            x = T.daily(s, inst)
            if len(x.dates) < 60:
                continue
            c, zone = x.c[-251:], next(iter(levels(T.without_gaps(x))), None)
            out.append({"symbol": inst.symbol, "price": c[-1], "day": 100 * (c[-1] / c[-2] - 1), "year": 100 * (c[-1] / c[0] - 1) if len(x.c) > 250 else None, "line": c[::-5][::-1],
                        "support": zone and {"low": zone["low"], "high": zone["high"], "away": 100 * max(0, c[-1] / zone["high"] - 1)}})
        _listed.update(key=tuple(key), value=T.tidy({"date": key[0], "rows": out}, 4))
    return _listed["value"]


def names(s) -> list[dict]:
    """Every company, index and fund that can be opened, for the search, with the last close, and whether you hold it or it is on the newest buy list."""
    return rows(s, f"""select symbol, name, industry, kind, is_active large, c.closes[1] price, 100 * (c.closes[1] / nullif(c.closes[2], 0) - 1) as day, id in (select instrument_id from holding where instrument_id is not null) held,
            id in (select instrument_id from buy_idea where (version, session_date) = (select version, session_date from buy_day order by session_date desc, version desc limit 1)) listed
        from instrument i left join lateral (select array_agg(close::float8 order by ts desc) closes from (
            select close, ts from market_bar b where b.instrument_id = i.id and b.interval = 'day' order by ts desc limit 2) x) c on true
        where {FOLLOWED} order by kind desc, symbol""")


def holdings(s) -> dict:
    """The shares in your Kite account, and the funds the app follows, at the newest price the app has, with its scores and the nearest support beside them."""
    run = s.execute(text("select finished_at, details from ingestion_run where name = 'holdings' and status = 'succeeded' order by id desc limit 1")).first()
    out = rows(s, """select h.exchange, coalesce(i.symbol, h.symbol) symbol, coalesce(i.name, h.symbol) as name, i.industry, coalesce(i.kind, 'stock') kind, h.instrument_id id, h.quantity, h.average_price::float8 average, h.last_price::float8 price, h.previous_close::float8 before,
            h.read_at as at, w.quality::float8, w.valuation::float8, w.result, w.why, w.results_on, p.price::float8 live, p.previous_close::float8 live_before, p.quoted_at
        from holding h left join instrument i on i.id = h.instrument_id left join live_price p on p.instrument_id = h.instrument_id
        left join lateral (select quality, valuation, detail ->> 'result' result, coalesce(nullif(detail ->> 'why_quality', ''), nullif(detail ->> 'why_valuation', '')) why, detail -> 'facts' ->> 'results_on' results_on from wide_score w where w.instrument_id = h.instrument_id and detail is not null order by session_date desc limit 1) w on true order by 2""")
    for h in out:
        i, live, before, quoted = (h.pop(k) for k in ("id", "live", "live_before", "quoted_at"))
        x = T.daily(s, s.get(Instrument, i)) if i else None
        if x and len(x.dates) > 1:
            newer = quoted and quoted.astimezone(IST).date() > x.dates[-1]
            h.update({"price": live, "before": before, "at": quoted, "on": None} if newer else {"price": x.c[-1], "before": x.c[-2], "at": None, "on": x.dates[-1]})
        zone = next(iter(levels(T.without_gaps(x))), None) if x and len(x.dates) >= 60 else None
        h["support"] = zone and {"low": zone["low"], "high": zone["high"], "away": 100 * max(0, h["price"] / zone["high"] - 1)}
    return {"read_at": run and run.finished_at, "left_out": (run.details or {}).get("left_out", []) if run else [], "shares": out}


def deep(s, inst) -> dict:
    raw, stock = T.daily(s, inst), inst.kind == "stock"
    if len(raw.dates) < 30:
        return {"averages": [], "zones": [], "owners": [], "deals": [], "results": None, "sector": None}
    x = T.without_gaps(raw)
    back = [r / c for r, c in zip(raw.c, x.c)]  # to quoted prices, before a demerger
    e20, e50 = ema(x.c, 20), ema(x.c, 50)
    return {"averages": [{"date": d, "a20": e20[k] * back[k] if k >= 40 else None, "a50": e50[k] * back[k] if k >= 100 else None, "a200": a * back[k] if (a := x.average(k, 200)) else None} for k, d in enumerate(x.dates)],
            "zones": levels(x), "owners": owners(s, [inst.id], date(2022, 12, 1)).get(inst.id, []) if stock else [],
            "deals": rows(s, """select deal_date, kind, client, side, quantity, price::float8, (quantity * price)::float8 as value, institution from large_deal where instrument_id = :i order by deal_date desc, value desc limit 60""", i=inst.id) if stock else [],
            "results": growth(s, [inst.id]).get(inst.id) if stock else None, "sector": sector_view(s, T.sector_of(inst.symbol, inst.industry) if stock else inst.symbol)}
