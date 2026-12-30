"""Deep research on one company. A Claude cloud task, started from the company's page, writes a report to the GitHub repo, and the app collects it.

The verdict is a label for the owner. It changes no score, no buy list and no purchase, and new quarterly results make it out of date.
Starting a run is never repeated by itself: the task has no way to recognise a second request, and each run counts towards the owner's Claude usage.
"""
import json
import logging
import re
import secrets
import threading
from datetime import date, timedelta

import httpx
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from . import screen as S
from .buy_page import restated
from .core.config import settings
from .core.db import session_scope
from .core.timeutil import IST, now_ist, now_utc
from .deep_check import problems
from .jobs.artifacts import save_artifact
from .models import DeepReport, Instrument, SourceArtifact
from .sources import SourceError
from .sources.github import RepoClient

log = logging.getLogger("deep_research")
TASKS = "https://api.anthropic.com/v1/claude_code/routines"
WAIT = timedelta(minutes=90)  # a run takes 6 to 10 minutes
ACTIVE = ("starting", "running")
NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[A-Z0-9&-]{1,20}-[A-Za-z0-9-]{6,40}\.json")
MAX_BYTES = 300_000
NO_REPORT = "No report came back within 90 minutes."
_one_at_a_time = threading.Lock()


class Refused(Exception):
    """The request cannot be carried out; the message says why."""


def rows(s, sql: str, **k) -> list[dict]:
    return [dict(r) for r in s.execute(text(sql), k).mappings()]


def ready() -> bool:
    return bool(settings().deep_research_task and settings().deep_research_token and settings().research_repo)


# ---------- what the run is told ----------
def crore(x: float | None) -> int | None:
    return None if x is None else round(x / 1e7)


def lines(r: S.Report, kind: str) -> dict:
    """One quarter in ₹ crore, with the figures that matter for that kind of company."""
    q, i, share = r.q.get, r.i.get, lambda x: None if not x else round(100 * x, 2)
    if kind == "bank":
        own = {"interest_earned": crore(q("InterestEarned")), "provisions": crore(q("ProvisionsOtherThanTaxAndContingencies")), "gross_bad_loans_pct": share(q("PercentageOfGrossNpa")), "net_bad_loans_pct": share(q("PercentageOfNpa")),
               "core_capital_pct": share(q("CET1Ratio")), "loans": crore(i("Advances")), "deposits": crore(i("Deposits"))}
    elif kind == "lender":
        own = {"total_income": crore(q("RevenueFromOperations")), "interest_cost": crore(q("FinanceCosts")), "loan_losses": crore(q("ImpairmentOnFinancialInstruments")), "loans": crore(i("Loans"))}
    elif kind == "insurer":
        own = {"net_premium": crore(q("NetPremiumIncome"))}
    else:
        own = {"revenue": crore(q("RevenueFromOperations")), "operating_profit": crore(S.ebitda(r.q)), "other_income": crore(q("OtherIncome")), "one_off_items": crore(q("ExceptionalItemsBeforeTax")) or None,
               "debt": crore(S.debt(r)) if r.i else None, "cash_and_short_investments": crore(S.cash(r)) if r.i else None}
    return {"quarter_end": r.end.isoformat(), "published": r.published.astimezone(IST).date().isoformat()} | {k: v for k, v in (own | {"net_profit": crore(S.profit(r)), "net_worth": crore(S.net_worth(r))}).items() if v is not None}


def latest_price(s, i: int) -> dict | None:
    """The price of the last minute if there is one from a later day than the last close."""
    return next(iter(rows(s, """select price, on_date from (select close::float8 as price, session_date as on_date, 1 as n from market_bar where instrument_id = :i and interval = 'day'
            union all select price::float8, (quoted_at at time zone 'Asia/Kolkata')::date, 0 from live_price where instrument_id = :i) p order by on_date desc, n desc limit 1""", i=i)), None)


def facts(s, inst: Instrument, request_id: str) -> dict:
    """What the app knows about the company: price, scores and reported quarters. Nothing about the owner or their purchases."""
    out = {"symbol": inst.symbol, "request_id": request_id, "company": inst.name, "industry": inst.industry}
    bars = s.execute(text("select session_date, high::float8, low::float8, close::float8 from market_bar where instrument_id = :i and interval = 'day' order by ts"), {"i": inst.id}).all()
    if bars:
        now, day, closes = latest_price(s, inst.id), bars[-1][0], [b[3] for b in bars]
        before = lambda n: next((b[3] for b in reversed(bars) if b[0] <= day - timedelta(days=n)), None)
        change = lambda n: round(100 * (closes[-1] / before(n) - 1), 1) if before(n) else None
        year = [b for b in bars if b[0] > day - timedelta(days=365)]
        out |= {"price": round(now["price"], 2), "price_date": now["on_date"].isoformat(), "price_history": {
            "high_52w": max(b[1] for b in year), "low_52w": min(b[2] for b in year), "change_pct": {"3_months": change(91), "1_year": change(365)},
            "averages": {f"{n}_day": round(sum(closes[-n:]) / n, 1) for n in (20, 50, 200) if len(closes) >= n}, "month_end_close": {f"{b[0]:%Y-%m}": round(b[3], 1) for b in bars[-280:]}}}
    score = S.one(s, inst.id)
    if score["date"]:
        d, number = score["detail"], lambda x: None if x is None else float(x)
        out["scores"] = {"date": score["date"].isoformat(), "quality": number(score["quality"]), "valuation": number(score["valuation"]), "note": "0 to 100; higher valuation score means cheaper",
                         "quality_parts": [{"name": p["name"], "score": p["score"], "inputs": [{"name": x["name"], "value": x["note"] if x["raw"] is None else x["raw"], "unit": x["unit"]} for x in p["inputs"]]} for p in d["quality"]],
                         "valuation_measures": [{"name": m["name"], "now": m["now"], "own_3y_middle": m["own_middle"], "peer_middle": m["peer_middle"]} for m in (d["valuation"] or {}).get("measures", [])]}
        out |= {"promoter_holding_pct": d["facts"].get("promoter_pct"), "promoter_shares_pledged_pct": d["facts"].get("pledged_pct")}
    c = S.load(s, only=inst.id)[0][0]
    v = S.View(c, now_ist().date() + timedelta(days=1))  # including results of this evening
    kind = S.model_of(inst.symbol, inst.industry or "", v.template)[0] or "company"
    out["results_inr_crore"] = {"basis": v.basis, "note": "Balance-sheet figures are given only for quarters that have one. Operating profit is before depreciation, interest and other income.",
                                "quarters": [lines(r, kind) for m in range(0, 27, 3) if (r := v.at(m))]}
    out["dividends_and_actions"] = rows(s, "select distinct ex_date::text, left(subject, 80) as subject from corporate_action where instrument_id = :i and ex_date > current_date - 730 order by 1", i=inst.id)
    return out


# ---------- starting a run ----------
def fire(message: str, transport=None) -> tuple[str | None, str | None]:
    """Start the cloud task once. Returns the link to the run, and why it did not start. With neither, Claude did not say whether it started."""
    try:
        with httpx.Client(timeout=60, transport=transport) as http:
            r = http.post(f"{TASKS}/{settings().deep_research_task}/fire", json={"text": message}, headers={
                "Authorization": f"Bearer {settings().deep_research_token}", "anthropic-version": "2023-06-01", "anthropic-beta": "experimental-cc-routine-2026-04-01"})
    except httpx.ConnectError:
        return None, "Claude could not be reached, so nothing was started. Check the internet connection."
    except httpx.HTTPError:
        return None, None
    if r.is_success:
        try:
            url = str(r.json().get("claude_code_session_url") or "")
        except (ValueError, AttributeError):
            url = ""
        return (url if url.startswith("https://claude.ai/") else None), None
    if r.status_code >= 500:
        return None, None
    return None, {401: "Claude did not accept the token. Make a new one on the task's page and put it in .env as DEEP_RESEARCH_TOKEN.", 403: "The token does not belong to this task. Check DEEP_RESEARCH_TASK and DEEP_RESEARCH_TOKEN in .env.",
                  404: "Claude does not know this task. Check DEEP_RESEARCH_TASK in .env.", 429: "Too many runs were started, or your Claude usage limit is reached. Try again later."}.get(r.status_code, f"Claude refused the request (HTTP {r.status_code}).")


def ask(symbol: str, transport=None) -> int:
    if not ready():
        raise Refused("Deep research is not set up. Add RESEARCH_REPO, DEEP_RESEARCH_TASK and DEEP_RESEARCH_TOKEN to .env, then run: docker compose up -d")
    now = now_ist()
    request_id = f"run-{now:%Y%m%d}-{secrets.token_hex(3)}"  # no company name in it: a run once "corrected" bhartihexa to bhartihexacom
    try:
        with session_scope() as s:  # saved before the call, so a run that was started is never forgotten
            inst = s.scalar(select(Instrument).where(Instrument.symbol == symbol, Instrument.kind == "stock"))
            if not inst:
                raise Refused("Deep research is for companies only")
            x = DeepReport(instrument_id=inst.id, request_id=request_id, status="starting", asked_at=now, sent=facts(s, inst, request_id))
            s.add(x)
            s.flush()
            key, message = x.id, json.dumps(x.sent, ensure_ascii=False)
    except IntegrityError:
        raise Refused("Research on this company is running already")
    url, error = fire(message, transport)
    with session_scope() as s:
        s.execute(update(DeepReport).where(DeepReport.id == key, DeepReport.status == "starting").values(
            status="failed" if error else "running", run_url=url, error=error, finished_at=now_utc() if error else None))
    if error:
        raise Refused(error)
    return key


# ---------- collecting reports ----------
def read(x, name: str) -> list[str]:
    """What is wrong with a report. Those of the first two prompt versions had no notes on payments and, in version 1, looser estimates."""
    old = x.get("prompt_version") if isinstance(x, dict) else None
    if old not in ("1", "2"):
        return problems(x, name)
    for p in x["payments_to_promoter"] if isinstance(x.get("payments_to_promoter"), list) else []:
        if isinstance(p, dict):
            p.setdefault("note", None)
    return [b for b in problems(x | {"prompt_version": "3"}, name) if "so note must say why" not in b and not (old == "1" and b.startswith("scenarios: ") and "back check" not in b)]


def store(s, name: str, content: bytes) -> str | None:
    """Keep a report, also one that was not asked for here. Returns why it was refused."""
    x = s.scalar(select(DeepReport).where(text("cast(:name as text) like '%-' || request_id || '.json'")).params(name=name)) or s.scalar(  # or a run still waiting whose number was not copied exactly: its random ending is enough
        select(DeepReport).where(DeepReport.status != "done", DeepReport.sent.is_not(None), text("cast(:name as text) like '%-' || right(request_id, 6) || '.json'")).params(name=name).limit(1))
    try:
        got = json.loads(content.decode("utf-8-sig"))
        bad = read(got, name)
    except ValueError:
        got, bad = None, ["it is not valid JSON"]
    inst = None if bad else s.scalar(select(Instrument).where(Instrument.symbol == got["symbol"], Instrument.kind == "stock"))
    if not bad and not inst:
        bad = [f"{got['symbol']} is not a company in this app"]
    elif not bad and x and x.instrument_id != inst.id:
        bad = ["it is about another company"]
    elif not bad and got["run_date"] > now_ist().date().isoformat():
        bad = ["its date is in the future"]
    if bad:
        why = f"The report did not pass the checks: {'; '.join(bad[:3])}"[:500]
        if x and x.status != "done":
            x.status, x.error, x.finished_at = "failed", why, now_utc()
        return why
    if not x:
        x = DeepReport(instrument_id=inst.id, request_id=got["request_id"], asked_at=now_utc())
        s.add(x)
    x.status, x.error, x.finished_at, x.report = "done", None, now_utc(), got
    x.run_date, x.verdict, x.headline = date.fromisoformat(got["run_date"]), got["verdict"], got["headline"]
    s.flush()
    return None


def collect(repo: RepoClient, run_id: int | None = None) -> list[str]:
    """Reports not seen before, oldest first."""
    got = []
    with _one_at_a_time:
        for f in sorted(repo.listing("deep"), key=lambda f: f["name"]):
            if not NAME.fullmatch(f["name"]) or f["size"] > MAX_BYTES:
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
    """While a run is under way, look for its report. A report that comes in later still replaces the failure."""
    with session_scope() as s:
        if not s.scalar(select(DeepReport.id).where(DeepReport.status.in_(ACTIVE)).limit(1)):
            return
    try:
        for name in collect(RepoClient()):
            log.info("received %s", name)
    except (SourceError, RuntimeError) as e:
        log.warning("%s", e)
    with session_scope() as s:
        s.execute(update(DeepReport).where(DeepReport.status.in_(ACTIVE), DeepReport.asked_at < now_utc() - WAIT).values(status="failed", error=NO_REPORT, finished_at=now_utc()))


# ---------- for the pages ----------
OUTDATED = """exists (select 1 from financial_filing f where f.instrument_id = d.instrument_id and not f.is_revision and f.published_at > d.asked_at
    and f.period_end > coalesce((select max(p.period_end) from financial_filing p where p.instrument_id = d.instrument_id and p.published_at <= d.asked_at), '2000-01-01'))"""


def labels(s) -> list[dict]:
    """The newest verdict of every company that was ever looked at, whether a run is under way, and why the last one failed."""
    done = {r.pop("instrument_id"): r for r in rows(s, f"""select distinct on (d.instrument_id) d.instrument_id, d.id, d.verdict, d.headline, d.run_date, d.report -> 'at_gain_10' ->> 'default' as at_gain, {OUTDATED} outdated
        from deep_report d where d.status = 'done' order by d.instrument_id, d.run_date desc, d.finished_at desc""")}
    last = rows(s, """select distinct on (d.instrument_id) d.instrument_id, i.symbol, i.name, d.status, d.asked_at, d.run_url, d.error from deep_report d join instrument i on i.id = d.instrument_id order by d.instrument_id, d.asked_at desc""")
    return [{"symbol": r["symbol"], "name": r["name"], "asked_at": r["asked_at"], "running": r["status"] in ACTIVE, "run_url": r["run_url"], "failed": r["error"] if r["status"] == "failed" else None, "report": done.get(r["instrument_id"])} for r in last]


def report(s, key: int) -> dict | None:
    """One report with the price since."""
    x = next(iter(rows(s, f"""select d.id, d.instrument_id, i.symbol, i.name, d.run_date, d.asked_at, d.finished_at, d.run_url, d.report, {OUTDATED} outdated from deep_report d join instrument i on i.id = d.instrument_id where d.id = :k and d.status = 'done'""", k=key)), None)
    if not x:
        return None
    i, then = x.pop("instrument_id"), x["report"]["price"]
    now = latest_price(s, i)
    split = restated(s, i, date.fromisoformat(then["date"]), now["on_date"]) if then["date"] and now else 1.0  # figures in the report are in the shares of that day
    return x | {"now": now, "split": split, "since": 100 * (now["price"] / (then["value"] * split) - 1) if now and then["value"] else None}


def page(s, inst: Instrument) -> dict:
    """For a company's page: its newest report, and the earlier ones by name."""
    got = rows(s, "select id, run_date, verdict, headline from deep_report where instrument_id = :i and status = 'done' order by run_date desc, finished_at desc", i=inst.id)
    return {"ready": ready(), "report": report(s, got[0]["id"]) if got else None, "earlier": got[1:]}
