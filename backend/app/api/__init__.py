import secrets
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from ..core.config import settings
from ..core.crypto import encrypt
from ..core.db import session_scope
from ..core.timeutil import now_ist, now_utc
from ..derivatives import derivatives
from ..dictionary import TABLES
from ..explorer import QueryError, query, schema, statistics
from .. import business, buy_page, deep_research, views
from ..company import deep, holdings, listing, names
from ..jobs import JOBS, enqueue
from ..jobs import live
from ..jobs.buys import after_login
from ..jobs.macro import record
from ..jobs.universe import apply_constituents
from ..models import (Announcement, CorporateAction, DataSource, FinancialFact, FinancialFiling, Instrument,
                      KiteSession, MarketBar, PriceFlag, PriceRevision, QuoteSnapshot, ResultFlag,
                      ResearchAssessment, ResearchRun, StockView, UniverseSnapshot)
from ..regime import explain, load, market
from ..screen import one, overview
from ..sources import LoginRequired, SourceError
from ..sources import kite as kite_source
from ..sources.nse import parse_constituents
from ..valuation import valuation

router = APIRouter()


def db():
    with session_scope() as s:
        yield s


DB = Depends(db, scope="function")  # saved before the answer is sent, so a page that asks again at once sees the change, and a failed save is not reported as done


def rows(result) -> list[dict]:
    return [dict(r) for r in result.mappings()]


@router.get("/health")
def health(s=DB):
    s.execute(text("select 1"))
    return {"ok": True}


# ---------- Kite login ----------
@router.get("/kite/login")
def kite_login(s=DB):
    if not settings().kite_api_key or not settings().kite_api_secret:
        raise HTTPException(400, "Add KITE_API_KEY and KITE_API_SECRET to .env, then run: docker compose up -d")
    row = s.get(KiteSession, 1) or KiteSession(id=1)
    row.pending_state, row.pending_until = secrets.token_urlsafe(32), now_utc() + timedelta(minutes=10)
    s.add(row)
    return RedirectResponse(kite_source.login_url(row.pending_state), 302)


@router.get("/kite/callback")
def kite_callback(request_token: str = "", state: str = "", status: str = "", s=DB):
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
    later = after_login(s)  # today's list first, if it is due
    enqueue(s, "holdings", "login")
    enqueue(s, "quotes", "login")  # skips itself when the market is closed
    enqueue(s, "prices", "login", run_after=later)
    enqueue(s, "derivatives", "login", run_after=later)
    return back("connected")


# ---------- status and jobs ----------
@router.get("/status")
def status(s=DB):
    k = s.get(KiteSession, 1)
    snap = s.scalar(select(UniverseSnapshot).where(UniverseSnapshot.index_name == "NIFTY 100").order_by(UniverseSnapshot.id.desc()).limit(1))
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
def start_job(name: str, s=DB):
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
def coverage(s=DB):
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
def macro(s=DB):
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
         end: date | None = None, s=DB):
    i, end = find(s, symbol), end or now_ist().date()
    start = start or (settings().history_start if interval == "day" else end - timedelta(days=10))
    if interval == "15minute" and (end - start).days > 100:
        raise HTTPException(422, "Ask for at most 100 days of 15-minute bars")
    return rows(s.execute(select(MarketBar.ts, MarketBar.session_date, MarketBar.open, MarketBar.high, MarketBar.low,
                                 MarketBar.close, MarketBar.volume).where(
        MarketBar.instrument_id == i.id, MarketBar.interval == interval,
        MarketBar.session_date.between(start, end)).order_by(MarketBar.ts)))


@router.get("/instruments/{symbol}")
def instrument(symbol: str, s=DB):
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
def stock_valuation(symbol: str, s=DB):
    i = find(s, symbol)
    if i.kind != "stock":
        raise HTTPException(404, "Only stocks have a valuation")
    return valuation(s, i)


@router.get("/instruments/{symbol}/derivatives")
def stock_derivatives(symbol: str, s=DB):
    """Empty for a stock or index without futures."""
    return derivatives(s, find(s, symbol))


@router.get("/companies")
def companies(s=DB):
    """For the Companies page: price, support and the past year of each company."""
    return listing(s)


@router.get("/names")
def all_names(s=DB):
    """For the search: every company and index that can be opened."""
    return names(s)


@router.get("/holdings")
def own_shares(s=DB):
    """The company shares in your Kite account. Reading only."""
    return holdings(s)


@router.get("/screen")
def screen(s=DB):
    return overview(s)


@router.get("/instruments/{symbol}/screen")
def stock_screen(symbol: str, s=DB):
    return one(s, find(s, symbol).id)


@router.get("/pulse")
def pulse(s=DB):
    k = s.get(KiteSession, 1)
    return buy_page.pulse(s) | {"kite": {"configured": bool(settings().kite_api_key and settings().kite_api_secret), "connected": bool(k and k.token_encrypted and k.expires_at > now_utc()), "expires_at": k.expires_at if k else None}}


@router.get("/buys")
def buy_list(s=DB):
    """The latest buy list, by industry, with the argument for each company, and the purchases approved so far."""
    return buy_page.overview(s)


@router.get("/buys/{idea_id}/charts")
def buy_charts(idea_id: int, s=DB):
    found = buy_page.charts(s, idea_id)
    if not found:
        raise HTTPException(404, "No such recommendation")
    return found


class Approval(BaseModel):
    quantity: int = Field(ge=1, le=10_000_000)


def carried_out(do):
    try:
        o = do()
    except buy_page.Refused as e:
        raise HTTPException(409, str(e))
    return {"id": o.id, "status": getattr(o, "status", None)}


@router.post("/buys/{idea_id}/approve", status_code=201)
def approve_buy(idea_id: int, body: Approval, s=DB):
    """Approve a purchase with pretend money. Nothing is sent to a broker."""
    return carried_out(lambda: buy_page.approve(s, idea_id, body.quantity))


@router.post("/buys/orders/{order_id}/sell")
def sell_buy(order_id: int, s=DB):
    return carried_out(lambda: buy_page.sell(s, order_id))


@router.post("/buys/orders/{order_id}/undo")
def undo_buy(order_id: int, s=DB):
    return carried_out(lambda: buy_page.undo(s, order_id))


# ---------- your view of a company ----------
Reason = Annotated[str, Field(min_length=1, max_length=60)]


class OwnView(BaseModel):
    kind: Literal["wait", "no"]
    level: float | None = Field(default=None, gt=0, lt=10_000_000)
    why: list[Reason] = Field(default=[], max_length=10)
    note: str = Field(default="", max_length=2000)


@router.get("/views")
def own_views(s=DB):
    """The companies whose price you wait for, those you are not interested in, and your earlier views."""
    return views.listing(s)


@router.post("/instruments/{symbol}/view", status_code=201)
def save_view(symbol: str, body: OwnView, s=DB):
    return carried_out(lambda: views.save(s, find(s, symbol), body.kind, body.level, body.why, body.note))


@router.post("/instruments/{symbol}/view/end")
def end_view(symbol: str, s=DB):
    return carried_out(lambda: views.end(s, find(s, symbol).id))


@router.post("/views/{view_id}/undo")
def undo_view(view_id: int, s=DB):
    """Take back what was just done: a new view goes, a removed one returns."""
    back = carried_out(lambda: views.undo(s, view_id) or StockView(id=0))
    return {"id": back["id"] or None}


@router.get("/instruments/{symbol}/live")
def live_price(symbol: str):
    """The price of this moment, straight from Kite, while the market is open."""
    try:
        return live.look(symbol)
    except live.Closed as e:
        raise HTTPException(409, str(e))
    except LoginRequired:
        raise HTTPException(409, "Log in to Kite to get live prices")
    except SourceError as e:
        raise HTTPException(502, str(e))


@router.get("/instruments/{symbol}/deep")
def deep_dive(symbol: str, s=DB):
    return deep(s, find(s, symbol))


# ---------- database page ----------
@router.get("/database")
def database(s=DB):
    return schema(s)


@router.get("/database/{table}/statistics")
def table_statistics(table: str):
    if table not in TABLES:
        raise HTTPException(404, "No such table")
    return statistics(table)


class Statement(BaseModel):
    sql: str


@router.post("/database/query")
def run_query(body: Statement):
    try:
        return query(body.sql)
    except QueryError as e:
        raise HTTPException(422, str(e))


@router.get("/regime")
def regime(day: date | None = None, s=DB):
    return market(s, day, now_utc())


@router.get("/regime/{day}/detail")
def regime_detail(day: date, s=DB):
    """Worked out on request from the stored prices, with the same code as the score."""
    m = load(s)
    if day not in m.sessions:
        raise HTTPException(404, "Not a trading session")
    return explain(m, day)


# ---------- research ----------
@router.get("/research")
def research(day: date | None = None, s=DB):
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


@router.get("/research/deep")
def deep_labels(s=DB):
    """The newest verdict on each company that was looked at, and the runs under way."""
    return deep_research.labels(s)


@router.get("/research/deep/{key}")
def deep_report(key: int, s=DB):
    found = deep_research.report(s, key)
    if not found:
        raise HTTPException(404, "No such report")
    return found


@router.get("/instruments/{symbol}/research")
def company_research(symbol: str, s=DB):
    return deep_research.page(s, find(s, symbol))


@router.post("/instruments/{symbol}/research", status_code=202)
def start_research(symbol: str):
    """Start one Claude cloud run on this company. It counts towards your Claude usage."""
    try:
        return {"id": deep_research.ask(symbol)}
    except deep_research.Refused as e:
        raise HTTPException(409, str(e))



@router.get("/business")
def business_labels(s=DB):
    """What each company does, in a sentence, where that has been written."""
    return business.labels(s)


@router.get("/instruments/{symbol}/business")
def company_business(symbol: str, s=DB):
    i = find(s, symbol)
    if i.kind != "stock":
        raise HTTPException(404, "Only a company has a business to describe")
    return business.page(s, i)


@router.post("/instruments/{symbol}/business", status_code=202)
def write_business(symbol: str):
    """Have Claude write or renew the text about this company. It counts towards your Claude usage."""
    try:
        return {"request_id": business.ask([symbol])}
    except deep_research.Refused as e:
        raise HTTPException(409, str(e))


class Review(BaseModel):
    decision: Literal["approved", "rejected"]


@router.post("/research/items/{item_id}/review")
def review(item_id: int, body: Review, s=DB):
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
