"""Data checks. Each run replaces the previous list, so a fixed problem disappears."""
from datetime import date, timedelta

from sqlalchemy import text

from ..core.config import settings
from ..core.timeutil import now_ist

# From this date a closing auction sets the close of most stocks. Until the second date it began at
# 15:15, so those stocks have one 15-minute bar fewer than the Nifty 50.
AUCTION_START, AUCTION_END = date(2026, 8, 3), date(2026, 12, 6)

# Marks on bars, rebuilt on every run. Each query returns (instrument_id, interval, ts, session_date, note).
MARKS = {
    "demerger": """
        with d as (select instrument_id, ts, session_date, open,
                          lag(close) over (partition by instrument_id order by ts) prev
                   from market_bar where interval = 'day')
        select distinct on (d.instrument_id, a.ex_date) d.instrument_id, 'day', d.ts, d.session_date,
               'Demerger: opened ' || round((d.open / d.prev - 1) * 100, 1)
               || '% from the previous close. Not an ordinary price move.'
        from corporate_action a join d on d.instrument_id = a.instrument_id and d.session_date >= a.ex_date
        where a.action_types @> '["demerger"]' and d.prev > 0 order by d.instrument_id, a.ex_date, d.ts""",
    "bad_bar": """
        select b.instrument_id, b.interval, b.ts, b.session_date,
               case when b.high > d.high * 1.01 or b.low < d.low * 0.99
                    then 'Outside the range of the daily bar (' || trim_scale(d.low) || ' to ' || trim_scale(d.high) || ')'
                    else 'High, low, open and close do not fit together' end
        from market_bar b join market_bar d on d.instrument_id = b.instrument_id and d.interval = 'day'
             and d.session_date = b.session_date
        where b.interval = '15minute' and (b.high > d.high * 1.01 or b.low < d.low * 0.99
              or b.low > least(b.open, b.close) or b.high < greatest(b.open, b.close))""",
}

# Results files that contradict themselves. Each query returns (filing_id, period_type, note).
# Profit less tax is not tested: every file adds up, even the wrong ones. EPS is not used, because
# share capital is often misfiled.
RESULT_MARKS = {
    # A minority loss entered without its minus sign is accepted: no figure we store is affected.
    "profit_split": """
        with x as (
            select n.filing_id, n.period_type, n.value np, o.value ow, r.nci::numeric nci
            from financial_fact n join financial_fact o on o.filing_id = n.filing_id and o.period_type = n.period_type
                 and o.metric = 'net_profit_owners'
            join financial_filing f on f.id = n.filing_id and f.template = 'company' and f.basis = 'consolidated'
            cross join lateral (select replace(f.raw_facts -> case n.period_type when 'quarter' then 'OneD' else 'FourD' end
                                       ->> 'ProfitOrLossAttributableToNonControllingInterests', ',', '') nci) r
            where n.metric = 'net_profit' and o.value <> 0 and r.nci ~ '^-?[0-9]+([.][0-9]+)?$')
        select filing_id, period_type,
               case period_type when 'quarter' then 'Quarter' else 'Year to date' end || ': net profit is ₹'
               || round(np / 1e7) || ' crore, but the owners'' share (' || round(ow / 1e7) || ') and minority share ('
               || round(nci / 1e7) || ') add up to ₹' || round((ow + nci) / 1e7) || ' crore'
        from x where least(abs(ow + nci - np), abs(ow - nci - np)) > greatest(abs(np) * 0.02, 1e7)""",
    # Only when the year began before the quarter. Some companies do not use an April to March year.
    "year_to_date": """
        select q.filing_id, 'ytd', 'Year-to-date revenue (₹' || round(y.value / 1e7) || ' crore) is '
               || case when y.value = q.value then 'the same as' else 'less than' end
               || ' the latest quarter alone (₹' || round(q.value / 1e7) || ' crore)'
        from financial_fact q join financial_fact y on y.filing_id = q.filing_id and y.metric = q.metric
             and y.period_type = 'ytd' and y.period_start < q.period_start
        where q.metric = 'revenue' and q.period_type = 'quarter' and q.value > 0 and y.value <= q.value""",
    # Revenue alone can jump (a merger, a dividend). Share capital moving with it means the units are wrong.
    "scale": """
        with x as (
            select f.id, f.instrument_id, f.basis, a.value rev, c.cap::numeric cap
            from financial_filing f join financial_fact a on a.filing_id = f.id and a.metric = 'revenue'
                 and a.period_type = 'quarter' and a.value > 0
            cross join lateral (select replace(f.raw_facts -> 'OneD' ->> 'PaidUpValueOfEquityShareCapital', ',', '') cap) c
            where c.cap ~ '^[0-9]+([.][0-9]+)?$'),
        m as (select instrument_id, basis, percentile_cont(0.5) within group (order by rev)::numeric rev,
                     percentile_cont(0.5) within group (order by cap)::numeric cap
              from x group by 1, 2 having count(*) >= 4)
        select x.id, 'all', 'Amounts look wrongly scaled: revenue is ₹' || round(x.rev / 1e7) || ' crore against a usual ₹'
               || round(m.rev / 1e7) || ' crore, and share capital is off in the same way'
        from x join m using (instrument_id, basis)
        where (x.rev * 5 < m.rev and x.cap * 5 < m.cap) or (x.rev > m.rev * 5 and x.cap > m.cap * 5 and m.cap > 0)""",
}

# Each query returns (instrument_id, on_date, message).
CHECKS = {
    "bad_bars": ("info", """
        select instrument_id, max(session_date), count(*) || ' 15-minute bars from Kite are wrong and marked; see the stock page'
        from price_flag where kind = 'bad_bar' group by 1"""),
    "bar_shape": ("error", """
        select instrument_id, session_date, interval || ' bar: high, low, open and close do not fit together'
        from market_bar b where (low > least(open, close) or high < greatest(open, close) or low <= 0 or volume < 0)
          and not exists (select 1 from price_flag g where (g.instrument_id, g.interval, g.ts, g.kind)
                          = (b.instrument_id, b.interval, b.ts, 'bad_bar'))
        limit 500"""),
    "missing_sessions": ("warning", """
        with first as (select instrument_id, min(session_date) d from market_bar where interval = 'day' group by 1)
        select f.instrument_id, max(t.session_date), count(*) || ' sessions have no daily bar since ' || min(f.d)
               || ', first ' || min(t.session_date)
        from first f join price_series p on p.instrument_id = f.instrument_id and p.interval = 'day'
        join instrument i on i.id = f.instrument_id and i.is_active and i.kind <> 'global'
        join trading_session t on t.session_date between f.d and p.loaded_to
        left join market_bar b on b.instrument_id = f.instrument_id and b.interval = 'day'
             and b.session_date = t.session_date
        where b.instrument_id is null group by 1"""),
    "short_intraday": ("warning", """
        with n as (select instrument_id, session_date, count(*) c from market_bar where interval = '15minute' group by 1, 2)
        select d.instrument_id, max(d.session_date), count(*) || ' sessions have fewer 15-minute bars than Nifty 50, first '
               || min(d.session_date)
        from market_bar d join trading_session t on t.session_date = d.session_date and t.bars_15m is not null
        join instrument i on i.id = d.instrument_id and i.kind <> 'global'
        join (select instrument_id, min(session_date) d from n group by 1) first on first.instrument_id = d.instrument_id
        join price_series p on p.instrument_id = d.instrument_id and p.interval = '15minute' and d.session_date <= p.loaded_to
        left join n on n.instrument_id = d.instrument_id and n.session_date = d.session_date
        where d.interval = 'day' and coalesce(n.c, 0) < t.bars_15m
              - case when i.kind = 'stock' and d.session_date between :auction_start and :auction_end then 1 else 0 end
              -- Kite has little 15-minute history for some newer indices; that is not a gap.
              and (i.kind = 'stock' or d.session_date >= first.d)
        group by 1"""),
    "intraday_vs_daily": ("warning", """
        with n as (select instrument_id, session_date, max(high) h, min(low) l from market_bar b
                   where interval = '15minute' and not exists (
                       select 1 from price_flag g where (g.instrument_id, g.interval, g.ts, g.kind)
                       = (b.instrument_id, b.interval, b.ts, 'bad_bar')) group by 1, 2)
        select d.instrument_id, max(d.session_date), count(*) || ' sessions where 15-minute and daily high/low differ by over 1%'
        from market_bar d join n using (instrument_id, session_date)
        where d.interval = 'day' and (n.h / d.high > 1.01 or n.l / d.low < 0.99
              -- The closing auction can set the day's high or low, and has no 15-minute bar.
              or (d.session_date < :auction_start and (n.h / d.high < 0.99 or n.l / d.low > 1.01))) group by 1"""),
    "results_file_failed": ("warning", """
        select instrument_id, max(period_end), count(*) || ' results files could not be read'
        from financial_filing where status = 'failed' group by 1"""),
    "results_contradict": ("warning", """
        select f.instrument_id, max(f.period_end), count(distinct f.id)
               || ' results files contradict themselves and are marked; see the stock page'
        from result_flag g join financial_filing f on f.id = g.filing_id group by 1"""),
    "macro_stale": ("warning", """
        select null::int, max(o.observation_date), m.name || case when max(o.observation_date) is null
               then ' has no values' else ' is older than ' || m.stale_after_days || ' days' end
        from macro_series m left join macro_observation o on o.series_code = m.code and o.is_latest
        group by m.code having max(o.observation_date) is null
               or max(o.observation_date) < cast(:today as date) - m.stale_after_days"""),
    "macro_starts_late": ("info", """
        select null::int, min(o.observation_date), m.name || ' only starts on ' || min(o.observation_date)
        from macro_series m join macro_observation o on o.series_code = m.code
        group by m.code having min(o.observation_date) > cast(:start as date) + 45"""),
}


def expected_quarters(start: date, today: date) -> list[date]:
    """Quarter ends whose results should be out: due within 60 days, published since `start`."""
    out, y, q = [], start.year - 1, 4
    while True:
        end = date(y + (q == 4), q * 3 % 12 + 1, 1) - timedelta(days=1)
        if end + timedelta(days=60) > today:
            return out
        if end >= start - timedelta(days=1):
            out.append(end)
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)


def run_checks(s) -> dict[str, int]:
    today, start = now_ist().date(), settings().history_start
    s.execute(text("delete from data_quality_issue"))
    add = text("""insert into data_quality_issue (check_name, severity, instrument_id, on_date, message)
                  values (:c, :v, :i, :d, :m)""")
    s.execute(text("delete from price_flag"))
    for kind, sql in MARKS.items():
        s.execute(text(f"insert into price_flag (instrument_id, interval, ts, session_date, note, kind) select q.*, :k from ({sql}) q"),
                  {"k": kind})
    s.execute(text("delete from result_flag"))
    for kind, sql in RESULT_MARKS.items():
        s.execute(text(f"insert into result_flag (filing_id, period_type, note, kind) select q.*, :k from ({sql}) q"),
                  {"k": kind})
    counts = {}
    for name, (severity, sql) in CHECKS.items():
        params = {k: v for k, v in {"today": today, "start": start, "auction_start": AUCTION_START,
                                     "auction_end": AUCTION_END}.items() if f":{k}" in sql}
        rows = s.execute(text(sql), params).all()
        counts[name] = len(rows)
        for i, d, m in rows:
            s.execute(add, {"c": name, "v": severity, "i": i, "d": d, "m": m})
    missing = s.execute(text("""
        select i.id, count(*), string_agg(to_char(q.d, 'Mon YYYY'), ', ' order by q.d)
        from instrument i cross join unnest(cast(:q as date[])) as q(d)
        where i.kind = 'stock' and i.is_active and exists (select 1 from financial_filing)
          and not exists (select 1 from financial_filing f where f.instrument_id = i.id
                          and f.period_end = q.d and f.status = 'parsed')
        group by i.id"""), {"q": expected_quarters(start, today)}).all()
    for i, n, names in missing:
        s.execute(add, {"c": "missing_results", "v": "warning", "i": i, "d": None,
                        "m": f"No results loaded for {n} quarters: {names}"})
    return counts | {"missing_results": len(missing)}
