"""What a company does: the figures from its filings, and a short text written by a Claude cloud task.

The text says how the company earns its money, what protects it, who it competes with and what is worth knowing. It changes no score and no list.
The app asks for it by itself for the newest buy list, your holdings and the companies you wait for, once each, after the close of a trading day. For any other company you press a button.
It uses the same cloud task as deep research; the request says which of the two is wanted.
"""
import json
import logging
import secrets
import threading
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from . import buys as B
from . import deep_research as D
from . import screen as S
from .core.db import session_scope
from .core.timeutil import IST, now_ist, now_utc
from .deep_check import business_problems
from .jobs.artifacts import save_artifact
from .models import BusinessText, Instrument, SourceArtifact
from .regime import holidays, is_session
from .sources import SourceError
from .sources.github import RepoClient

log = logging.getLogger("business")
A_RUN, A_DAY = 6, 12  # companies in one run, and those the app may ask for by itself in a day
FROM = time(15, 31)  # by itself only after the market has closed
AGAIN = timedelta(hours=20)  # after a run that failed
NO_TEXT = "No text came back within 90 minutes."
_one_at_a_time = threading.Lock()


# ---------- the figures ----------
def hundred(kind: str, end: date, f: dict) -> dict | None:
    """Where each ₹100 of a year's income went."""
    g, total = f.get, f.get("total_income")
    if not total or total <= 0 or g("profit_before_tax") is None or g("net_profit") is None:
        return None
    bank = kind == "bank"
    known = [("Interest on deposits and loans", g("interest_expended")) if bank else ("Interest on loans and leases", g("finance_cost")), ("Staff", g("employee_cost")), ("Wear and tear of buildings and equipment", g("depreciation")),
             ("Set aside for bad loans", g("provisions") if bank else None), ("Tax", g("profit_before_tax") - g("net_profit"))]
    known = [[n, round(100 * x / total, 1)] for n, x in known if x]
    profit = round(100 * g("net_profit") / total, 1)
    return {"year": end.isoformat(), "parts": [["Other running costs" if bank else "Materials and running costs", round(100 - sum(x for _, x in known) - profit, 1)], *known], "profit": profit}


def figures(s, inst: Instrument) -> dict | None:
    """Up to four years of sales and profit, two years of quarters, and the split of the last year. Amounts are in ₹ crore."""
    found = S.load(s, only=inst.id)[0]
    if not found:
        return None
    v = S.View(found[0], now_ist().date() + timedelta(days=1))  # including results of this evening
    kind = S.model_of(inst.symbol, inst.industry or "", v.template)[0] or "company"
    years: dict[date, dict] = {}
    for metric, end, value in s.execute(text("""select distinct on (a.metric, a.period_end) a.metric, a.period_end, a.value::float8 / 1e7 from financial_fact a join financial_filing f on f.id = a.filing_id
            where f.instrument_id = :i and f.basis = :b and f.status = 'parsed' and a.period_type = 'ytd' and a.period_end - a.period_start > 350 and not exists (select 1 from result_flag g where g.filing_id = f.id and g.kind = 'scale')
            order by a.metric, a.period_end, f.published_at desc"""), {"i": inst.id, "b": v.basis}):
        years.setdefault(end, {})[metric] = value
    last = max(years, default=None)
    sold = lambda f: f.get("total_income") if kind == "bank" else f.get("revenue")
    return {"kind": kind, "basis": v.basis, "years": [{"label": f"{e.year}", "sales": round(sold(f)), "profit": round(f.get("net_profit_owners") or f["net_profit"])} for e, f in sorted(years.items()) if sold(f) is not None and f.get("net_profit") is not None][-4:],
            "quarters": [D.lines(r, kind) for m in range(0, 27, 3) if (r := v.at(m))], "hundred": last and hundred(kind, last, years[last])}


# ---------- asking for a text ----------
def ask(symbols: list[str], by_itself: bool = False, transport=None) -> str:
    if not D.ready():
        raise D.Refused("The Claude task is not set up. Add RESEARCH_REPO, DEEP_RESEARCH_TASK and DEEP_RESEARCH_TOKEN to .env, then run: docker compose up -d")
    now = now_ist()
    request_id, sent = f"biz-{now:%Y%m%d}-{secrets.token_hex(3)}", []
    try:
        with session_scope() as s:  # saved before the call, so a run that was started is never forgotten
            for inst in s.scalars(select(Instrument).where(Instrument.symbol.in_(symbols), Instrument.kind == "stock").order_by(Instrument.symbol)):
                s.add(BusinessText(instrument_id=inst.id, request_id=request_id, status="starting", by_itself=by_itself, asked_at=now))
                sent.append({"symbol": inst.symbol, "company": inst.name, "industry": inst.industry, "figures_inr_crore": figures(s, inst)})
            if not sent:
                raise D.Refused("This is for companies only")
            message = json.dumps({"job": "business", "request_id": request_id, "companies": sent}, ensure_ascii=False)
    except IntegrityError:
        raise D.Refused("The text about this company is being written already")
    url, error = D.fire(message, transport)
    with session_scope() as s:
        s.execute(update(BusinessText).where(BusinessText.request_id == request_id, BusinessText.status == "starting").values(status="failed" if error else "running", run_url=url, error=error, finished_at=now_utc() if error else None))
    if error:
        raise D.Refused(error)
    return request_id


MISSING = """with wanted as (
        select instrument_id, 1 as rank from buy_idea where version = :v and session_date = (select max(session_date) from buy_day where version = :v)
        union all select instrument_id, 2 from stock_view where kind = 'wait' and ended_at is null
        union all select instrument_id, 3 from holding where instrument_id is not null)
    select i.symbol from wanted w join instrument i on i.id = w.instrument_id and i.kind = 'stock'
    where not exists (select 1 from business_text b where b.instrument_id = i.id and (b.status in ('starting', 'running', 'done') or b.asked_at > :since)) group by i.symbol order by min(w.rank), i.symbol"""


def fill(now: datetime | None = None, transport=None) -> str | None:
    """By itself, after the close: the companies you are most likely to look at that have no text yet, a few at a time."""
    now = (now or now_ist()).astimezone(IST)
    if now.time() < FROM or not D.ready():
        return None
    with session_scope() as s:
        if not is_session(now.date(), holidays(s)) or s.scalar(select(BusinessText.id).where(BusinessText.status.in_(D.ACTIVE)).limit(1)):
            return None
        asked = s.scalar(select(func.count()).select_from(BusinessText).where(BusinessText.by_itself, BusinessText.asked_at >= datetime.combine(now.date(), time(0), IST)))
        missing = list(s.scalars(text(MISSING), {"v": B.VERSION, "since": now - AGAIN}))[:min(A_RUN, max(0, A_DAY - asked))]
    if not missing:
        return None
    try:
        got = ask(missing, True, transport)
        log.info("%s asks for %s", got, ", ".join(missing))
        return got
    except D.Refused as e:
        log.warning("%s", e)
        return None


# ---------- collecting ----------
def store(s, name: str, content: bytes) -> str | None:
    """Keep a text, also one that was not asked for here. Returns why it was refused."""
    try:
        got = json.loads(content.decode("utf-8-sig"))
        bad = business_problems(got, name)
    except ValueError:
        got, bad = {}, ["it is not valid JSON"]
    symbol = got.get("symbol") if isinstance(got, dict) else None
    inst = s.scalar(select(Instrument).where(Instrument.symbol == symbol, Instrument.kind == "stock")) if isinstance(symbol, str) else None
    x = inst and s.scalar(select(BusinessText).where(BusinessText.instrument_id == inst.id, text("cast(:name as text) like '%-' || right(request_id, 6) || '.json'")).params(name=name).order_by(BusinessText.id.desc()).limit(1))
    if not bad and not inst:
        bad = [f"{symbol} is not a company in this app"]
    elif not bad and got["run_date"] > now_ist().date().isoformat():
        bad = ["its date is in the future"]
    if bad:
        why = f"The text did not pass the checks: {'; '.join(bad[:3])}"[:500]
        if x and x.status != "done":
            x.status, x.error, x.finished_at = "failed", why, now_utc()
        return why
    if not x:
        x = BusinessText(instrument_id=inst.id, request_id=got["request_id"], by_itself=False, asked_at=now_utc())
        s.add(x)
    x.status, x.error, x.finished_at, x.body, x.written_on = "done", None, now_utc(), got, date.fromisoformat(got["run_date"])
    s.flush()
    return None


def collect(repo: RepoClient, run_id: int | None = None) -> list[str]:
    """Texts not seen before, oldest first."""
    got = []
    with _one_at_a_time:
        for f in sorted(repo.listing("business"), key=lambda f: f["name"]):
            if not D.NAME.fullmatch(f["name"]) or f["size"] > D.MAX_BYTES:
                continue
            url = repo.blob_url(f["sha"])
            with session_scope() as s:
                if s.scalar(select(SourceArtifact.id).where(SourceArtifact.url == url).limit(1)):
                    continue
                content = repo.blob(f["sha"])
                save_artifact(s, "claude", url, content, run_id)
                if why := store(s, f["name"], content):
                    log.warning("%s: %s", f["name"], why)
            got.append(f["name"])
    return got


def poll():
    """While a run is under way, look for its files. Then see whether a company still has no text."""
    with session_scope() as s:
        active = s.scalar(select(BusinessText.id).where(BusinessText.status.in_(D.ACTIVE)).limit(1))
    if not active:
        fill()
        return
    try:
        for name in collect(RepoClient()):
            log.info("received %s", name)
    except (SourceError, RuntimeError) as e:
        log.warning("%s", e)
    with session_scope() as s:
        s.execute(update(BusinessText).where(BusinessText.status.in_(D.ACTIVE), BusinessText.asked_at < now_utc() - D.WAIT).values(status="failed", error=NO_TEXT, finished_at=now_utc()))


# ---------- for the pages ----------
def labels(s) -> list[dict]:
    """Every company that has a text or was asked for: the sentence for the lists, and how the last run went."""
    done = {r.pop("instrument_id"): r for r in D.rows(s, """select distinct on (instrument_id) instrument_id, id, written_on, body ->> 'short' as short, body ->> 'line' as line from business_text where status = 'done' order by instrument_id, written_on desc, id desc""")}
    last = D.rows(s, "select distinct on (b.instrument_id) b.instrument_id, i.symbol, i.name, b.status, b.by_itself, b.asked_at, b.run_url, b.error from business_text b join instrument i on i.id = b.instrument_id order by b.instrument_id, b.asked_at desc, b.id desc")
    return [{"symbol": r["symbol"], "name": r["name"], "asked_at": r["asked_at"], "by_itself": r["by_itself"], "running": r["status"] in D.ACTIVE, "run_url": r["run_url"], "failed": r["error"] if r["status"] == "failed" else None, "text": done.get(r["instrument_id"])} for r in last]


def page(s, inst: Instrument) -> dict:
    x = s.scalar(select(BusinessText).where(BusinessText.instrument_id == inst.id, BusinessText.status == "done").order_by(BusinessText.written_on.desc(), BusinessText.id.desc()).limit(1))
    body = x and x.body
    if body:  # a rival links to its own page if the app has one
        list_ = body["rivals"]["list"]
        known = set(s.scalars(select(Instrument.symbol).where(Instrument.kind == "stock", Instrument.symbol.in_([r["symbol"] for r in list_ if r["symbol"]]))))
        body = body | {"rivals": body["rivals"] | {"list": [r | {"symbol": r["symbol"] if r["symbol"] in known else None} for r in list_]}}
    return {"ready": D.ready(), "figures": figures(s, inst), "text": body, "written_on": x and x.written_on, "run_url": x and x.run_url}
