import secrets
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, select, text

from ..core.config import settings
from ..core.crypto import encrypt
from ..core.db import session_scope
from ..core.timeutil import now_ist, now_utc
from ..derivatives import derivatives
from ..jobs import JOBS, enqueue
from ..jobs.macro import record
from ..jobs.universe import apply_constituents
from ..models import (Announcement, CorporateAction, DataSource, FinancialFact, FinancialFiling, Instrument,
                      KiteSession, MarketBar, PriceFlag, PriceRevision, QuoteSnapshot, ResultFlag,
                      ResearchAssessment, ResearchRun, UniverseSnapshot)
from ..regime import explain, load, market
from ..screen import one, overview
from ..sources import SourceError
from ..sources import kite as kite_source
from ..sources.nse import parse_constituents
from ..paper import overview as paper_overview
from ..strategy import STUDY, backtest, candlesticks, evening, longer_trades, named_strategies, quick_trades, six_strategies
from ..valuation import valuation

router = APIRouter()


def db():
    with session_scope() as s:
        yield s


def rows(result) -> list[dict]:
    return [dict(r) for r in result.mappings()]


@router.get("/health")
def health(s=Depends(db)):
    s.execute(text("select 1"))
    return {"ok": True}


# ---------- Kite login ----------
@router.get("/kite/login")
def kite_login(s=Depends(db)):
    if not settings().kite_api_key or not settings().kite_api_secret:
        raise HTTPException(400, "Add KITE_API_KEY and KITE_API_SECRET to .env, then run: docker compose up -d")
    row = s.get(KiteSession, 1) or KiteSession(id=1)
    row.pending_state, row.pending_until = secrets.token_urlsafe(32), now_utc() + timedelta(minutes=10)
    s.add(row)
    return RedirectResponse(kite_source.login_url(row.pending_state), 302)


@router.get("/kite/callback")
def kite_callback(request_token: str = "", state: str = "", status: str = "", s=Depends(db)):
    def back(result):
        return RedirectResponse(f"{settings().web_url}/?kite={result}", 303)
    row = s.get(KiteSession, 1)
    ok = row and row.pending_state and row.pending_until > now_utc() and secrets.compare_digest(
        row.pending_state.encode(), state.encode())
    if not ok or not request_token or status != "success":
        return back("failed")
    row.pending_state = None
    try:
        token = kite_source.exchange_token(request_token)
    except SourceError:
        return back("failed")
    row.token_encrypted, row.login_at = encrypt(token), now_utc()
    row.expires_at = kite_source.token_expiry(row.login_at)
    enqueue(s, "quotes", "login")  # skips itself when the market is closed
    enqueue(s, "prices", "login")
    enqueue(s, "derivatives", "login")
    return back("connected")


# ---------- status and jobs ----------
@router.get("/status")
def status(s=Depends(db)):
    k = s.get(KiteSession, 1)
    snap = s.scalar(select(UniverseSnapshot).order_by(UniverseSnapshot.id.desc()).limit(1))
    runs = {r["name"]: r for r in rows(s.execute(text("""
        select distinct on (name) name, status, started_at, finished_at, rows_written, progress, details, error
        from ingestion_run order by name, id desc""")))}
    queued = {n: t for n, t in s.execute(text("select name, run_after from job where status = 'queued'"))}
    last_good = dict(s.execute(text(
        "select name, max(finished_at) from ingestion_run where status = 'succeeded' group by name")).all())
    today = now_ist()
    research = s.scalar(select(ResearchRun).where(~ResearchRun.superseded).order_by(ResearchRun.run_date.desc()).limit(1))
    return {
        "now": now_utc(),
        "kite": {"configured": bool(settings().kite_api_key and settings().kite_api_secret),
                 "connected": bool(k and k.token_encrypted and k.expires_at > now_utc()),
                 "expires_at": k.expires_at if k else None},
        "universe": snap and {"date": snap.snapshot_date, "checked_at": snap.last_checked_at, "added": snap.added,
                              "removed": snap.removed, "bias_note": snap.bias_note},
        "research": {"last_run_date": research.run_date if research else None,
                     "missed_today": today.weekday() < 5 and today.hour >= 9
                     and (research is None or research.run_date < today.date())},
        "jobs": [{"name": n, "lane": JOBS[n][0], "queued_for": queued.get(n), "last_success": last_good.get(n),
                  "last_run": runs.get(n)} for n in JOBS],
        "issues": rows(s.execute(text("""
            select q.check_name, q.severity, i.symbol, q.on_date, q.message,
                   -- Everything else is a known limit of the source that no one can fix from here.
                   q.severity = 'error' or q.check_name = 'macro_stale'
                   or (q.check_name = 'missing_sessions' and q.on_date > current_date - 10) needs_action
            from data_quality_issue q
            left join instrument i on i.id = q.instrument_id
            order by needs_action desc, case q.severity when 'error' then 0 when 'warning' then 1 else 2 end, q.check_name, i.symbol
            limit 500"""))),
        "sources": rows(s.execute(select(DataSource.code, DataSource.name, DataSource.url, DataSource.storage_status,
                                         DataSource.terms_note).order_by(DataSource.name))),
    }


@router.post("/jobs/{name}", status_code=202)
def start_job(name: str, s=Depends(db)):
    if name not in JOBS:
        raise HTTPException(404, "No such job")
    # Bring a waiting retry forward instead of adding a second copy.
    moved = s.execute(text("update job set run_after = now() where name = :n and status = 'queued'"), {"n": name}).rowcount
    return {"queued": bool(enqueue(s, name) or moved)}


@router.post("/universe/upload")
async def upload_universe(request: Request):
    """Fallback when NSE is unreachable: post the official CSV that you downloaded."""
    content = await request.body()
    if len(content) > 200_000:
        raise HTTPException(413, "File is too large")
    try:
        items = parse_constituents(content.decode("utf-8-sig"))
    except (SourceError, UnicodeDecodeError) as e:
        raise HTTPException(422, str(e))
    with session_scope() as s:
        return apply_constituents(s, items, "manual upload", content)


# ---------- data ----------
@router.get("/coverage")
def coverage(s=Depends(db)):
    return rows(s.execute(text("""
        with bars as (
            select instrument_id, min(session_date) filter (where interval = 'day') first_day,
                   max(session_date) filter (where interval = 'day') last_day,
                   count(*) filter (where interval = 'day') daily, count(*) filter (where interval = '15minute') intraday
            from market_bar group by 1),
        res as (
            select instrument_id, count(distinct period_end) filter (where status = 'parsed') quarters,
                   max(period_end) filter (where status = 'parsed') last_quarter,
                   count(*) filter (where status = 'failed') failed
            from financial_filing group by 1),
        act as (select instrument_id, count(*) n from corporate_action group by 1),
        ann as (select instrument_id, count(*) n from announcement group by 1),
        iss as (select instrument_id, count(*) n from data_quality_issue group by 1)
        select i.kind, i.symbol, i.name, i.industry, b.first_day, b.last_day, coalesce(b.daily, 0) daily,
               case when i.kind <> 'global' then (select count(*) from trading_session t
                   where t.session_date between b.first_day and b.last_day) end expected,
               coalesce(b.intraday, 0) intraday, coalesce(res.quarters, 0) quarters, res.last_quarter,
               coalesce(res.failed, 0) results_failed, coalesce(act.n, 0) actions, coalesce(ann.n, 0) filings,
               coalesce(iss.n, 0) issues
        from instrument i left join bars b on b.instrument_id = i.id left join res on res.instrument_id = i.id
        left join act on act.instrument_id = i.id left join ann on ann.instrument_id = i.id
        left join iss on iss.instrument_id = i.id
        where i.is_active order by i.kind desc, i.symbol""")))


@router.get("/macro")
def macro(s=Depends(db)):
    return rows(s.execute(text("""
        select m.code, m.name, m.unit, m.source, o.observation_date, o.value, o.source_url,
               (select count(*) from macro_observation c where c.series_code = m.code and c.is_latest) observations,
               (select min(observation_date) from macro_observation c where c.series_code = m.code) first_date,
               o.observation_date is null or o.observation_date < current_date - m.stale_after_days stale
        from macro_series m left join lateral (
            select * from macro_observation x where x.series_code = m.code and x.is_latest
            order by observation_date desc limit 1) o on true order by m.source, m.name""")))


def find(s, symbol: str) -> Instrument:
    i = s.scalar(select(Instrument).where(Instrument.symbol == symbol))
    if not i:
        raise HTTPException(404, "Unknown symbol")
    return i


@router.get("/instruments/{symbol}/bars")
def bars(symbol: str, interval: Literal["day", "15minute"] = "day", start: date | None = None,
         end: date | None = None, s=Depends(db)):
    i, end = find(s, symbol), end or now_ist().date()
    start = start or (settings().history_start if interval == "day" else end - timedelta(days=10))
    if interval == "15minute" and (end - start).days > 100:
        raise HTTPException(422, "Ask for at most 100 days of 15-minute bars")
    return rows(s.execute(select(MarketBar.ts, MarketBar.session_date, MarketBar.open, MarketBar.high, MarketBar.low,
                                 MarketBar.close, MarketBar.volume).where(
        MarketBar.instrument_id == i.id, MarketBar.interval == interval,
        MarketBar.session_date.between(start, end)).order_by(MarketBar.ts)))


@router.get("/instruments/{symbol}")
def instrument(symbol: str, s=Depends(db)):
    i = find(s, symbol)
    A, F, N, R = CorporateAction, FinancialFiling, Announcement, PriceRevision
    Q, P = QuoteSnapshot, PriceFlag
    filings = s.scalars(select(F).where(F.instrument_id == i.id).order_by(
        F.period_end.desc(), F.basis, F.published_at.desc())).all()
    facts: dict[int, list] = {}
    for f in s.scalars(select(FinancialFact).join(F).where(F.instrument_id == i.id)):
        facts.setdefault(f.filing_id, []).append({
            "metric": f.metric, "period_type": f.period_type, "period_start": f.period_start,
            "period_end": f.period_end, "value": f.value, "unit": f.unit})
    notes: dict[int, list[str]] = {}
    for g in s.scalars(select(ResultFlag).join(F).where(F.instrument_id == i.id).order_by(
            ResultFlag.kind, ResultFlag.period_type)):
        notes.setdefault(g.filing_id, []).append(g.note)
    return {
        "symbol": i.symbol, "name": i.name, "isin": i.isin, "industry": i.industry, "kind": i.kind,
        "actions": rows(s.execute(select(A.ex_date, A.subject, A.action_types, A.price_factor, A.cash_amount,
                                         A.source_url).where(A.instrument_id == i.id).order_by(A.ex_date.desc()))),
        "results": [{"id": f.id, "period_end": f.period_end, "basis": f.basis, "is_revision": f.is_revision,
                     "published_at": f.published_at, "status": f.status, "error": f.error, "template": f.template,
                     "source_url": f.xbrl_url, "facts": facts.get(f.id, []),
                     "flags": notes.get(f.id, [])} for f in filings],
        "announcements": rows(s.execute(select(N.category, N.summary, N.attachment_url, N.published_at).where(
            N.instrument_id == i.id).order_by(N.published_at.desc()).limit(300))),
        "flags": rows(s.execute(select(P.session_date, P.ts, P.interval, P.kind, P.note).where(
            P.instrument_id == i.id).order_by(P.ts.desc()))),
        "provisional_close": s.scalar(select(func.max(MarketBar.session_date)).where(
            MarketBar.instrument_id == i.id, MarketBar.interval == "day", MarketBar.source == "kite_provisional")),
        "quote": next(iter(rows(s.execute(select(Q.quoted_at, Q.last_price, Q.best_bid, Q.best_ask, Q.spread_bps,
                                                 Q.lower_circuit, Q.upper_circuit).where(
            Q.instrument_id == i.id).order_by(Q.captured_at.desc()).limit(1)))), None),
        "revisions": rows(s.execute(select(R.kind, R.ratio, R.detected_at).where(
            R.instrument_id == i.id).order_by(R.id.desc()).limit(20))),
    }


@router.get("/instruments/{symbol}/valuation")
def stock_valuation(symbol: str, s=Depends(db)):
    i = find(s, symbol)
    if i.kind != "stock":
        raise HTTPException(404, "Only stocks have a valuation")
    return valuation(s, i)


@router.get("/instruments/{symbol}/derivatives")
def stock_derivatives(symbol: str, s=Depends(db)):
    """Empty for a stock or index without futures."""
    return derivatives(s, find(s, symbol))


@router.get("/screen")
def screen(s=Depends(db)):
    return overview(s)


@router.get("/instruments/{symbol}/screen")
def stock_screen(symbol: str, s=Depends(db)):
    return one(s, find(s, symbol).id)


@router.get("/strategy")
def strategy(s=Depends(db)):
    return evening(s)


@router.get("/strategy/backtest")
def strategy_backtest(s=Depends(db)):
    return backtest(s)


@router.get("/strategy/study")
def strategy_study(s=Depends(db)):
    return backtest(s, STUDY)


@router.get("/strategy/intraday")
def strategy_intraday():
    return quick_trades()


@router.get("/strategy/named")
def strategy_named():
    return named_strategies()


@router.get("/strategy/six")
def strategy_six():
    return six_strategies()


@router.get("/strategy/candles")
def strategy_candles():
    return candlesticks()


@router.get("/strategy/longer")
def strategy_longer():
    return longer_trades()


@router.get("/paper")
def paper(s=Depends(db)):
    return paper_overview(s)


@router.get("/regime")
def regime(day: date | None = None, s=Depends(db)):
    return market(s, day, now_utc())


@router.get("/regime/{day}/detail")
def regime_detail(day: date, s=Depends(db)):
    """Worked out on request from the stored prices, with the same code as the score."""
    m = load(s)
    if day not in m.sessions:
        raise HTTPException(404, "Not a trading session")
    return explain(m, day)


# ---------- research ----------
@router.get("/research")
def research(day: date | None = None, s=Depends(db)):
    q = select(ResearchRun).where(~ResearchRun.superseded).order_by(ResearchRun.run_date.desc())
    dates = list(s.scalars(select(ResearchRun.run_date).where(~ResearchRun.superseded).order_by(
        ResearchRun.run_date.desc()).limit(60)))
    run = s.scalar((q.where(ResearchRun.run_date == day) if day else q).limit(1))
    if not run:
        return {"dates": dates, "run": None, "items": []}
    X = ResearchAssessment
    items = s.execute(select(X.id, X.kind, X.source_url, X.payload, X.needs_review, X.review_status,
                             Instrument.symbol).outerjoin(Instrument, Instrument.id == X.instrument_id).where(
        X.run_id == run.id).order_by(X.needs_review.desc(), X.id))
    return {"dates": dates, "items": rows(items), "run": {
        "run_date": run.run_date, "imported_at": run.imported_at, "model": run.model, "macro_summary": run.macro_summary,
        "executive_summary": run.executive_summary, "watch": run.watch or [],
        "gaps": run.gaps, "rejected_items": run.rejected_items}}


class Review(BaseModel):
    decision: Literal["approved", "rejected"]


@router.post("/research/items/{item_id}/review")
def review(item_id: int, body: Review, s=Depends(db)):
    x = s.get(ResearchAssessment, item_id, with_for_update=True)
    if not x:
        raise HTTPException(404, "No such item")
    if x.review_status != "pending":
        raise HTTPException(409, f"Already {x.review_status}")
    x.review_status, x.reviewed_at = body.decision, now_utc()
    if x.kind == "proposal" and body.decision == "approved":
        p = x.payload
        record(s, p["series_code"], [(date.fromisoformat(p["observation_date"]), Decimal(str(p["value"])))], x.source_url)
    return {"status": x.review_status}
