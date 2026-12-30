import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app import worker
from app.core.config import settings
from app.core.timeutil import IST, now_ist, now_utc
from app.jobs import Context, enqueue, filings, macro, research_import, results
from app.jobs.universe import apply_constituents, members
from app.models import (Announcement, FinancialFact, FinancialFiling, IngestionRun, Instrument, Job, KiteSession,
                        MacroObservation, ResearchAssessment, ResearchRun, ResultFlag)
from app.quality import run_checks
from app.sources import LoginRequired, SourceBlocked, SourceError
from app.sources import kite as kite_source
from app.sources.nse import Constituent, Filing

HEADERS = {"X-App": "nifty100"}


@pytest.fixture
def client(db):
    from app.main import app
    return TestClient(app, follow_redirects=False)


# ---------- universe ----------
def test_universe_changes_and_renames(db, stocks):
    with db() as s:
        ids = {i.symbol: i.id for i in members(s)}
        new = [stocks[0], Constituent("INFOSYS", "INE009A01021", "Infosys Ltd.", "IT"),  # renamed
               Constituent("HDFCBANK", "INE040A01099", "HDFC Bank Ltd.", "Banks"),       # new ISIN after a split
               Constituent("TCS", "INE467B01029", "TCS", "IT")]
        out = apply_constituents(s, new, "test", b"v2")
        assert (out["added"], out["removed"]) == (["TCS"], [])
        now = {i.symbol: i.id for i in members(s)}
        assert now["INFOSYS"] == ids["INFY"] and now["HDFCBANK"] == ids["HDFCBANK"]
        assert apply_constituents(s, new, "test", b"v2")["changed"] is False


# ---------- queue and schedule ----------
def test_schedule_catches_up_once(db):
    monday = datetime(2026, 12, 28, 5, 0, tzinfo=IST)
    slot = worker.Slot("prices", datetime(2026, 1, 1, 16, 15).time())
    assert worker.last_due(slot, monday) == datetime(2026, 12, 25, 16, 15, tzinfo=IST)  # Friday
    worker.enqueue_due(now_utc())
    worker.enqueue_due(now_utc())
    with db() as s:
        assert s.scalar(select(func.count()).select_from(Job)) == len({x.job for x in worker.SCHEDULE})
        assert enqueue(s, "prices") is None


@pytest.mark.parametrize("error,job_status,run_status", [
    (None, "succeeded", "succeeded"), (SourceError("down"), "queued", "failed"),
    (SourceBlocked("403"), "failed", "failed"), (LoginRequired("x"), "needs_login", "needs_login"),
    (ValueError("bug"), "failed", "failed")])
def test_job_outcomes(db, monkeypatch, error, job_status, run_status):
    def run(ctx):
        if error:
            raise error
    monkeypatch.setattr(macro, "run", run)
    with db() as s:
        enqueue(s, "macro")
    worker.execute(*worker.claim("general"), threading.Event())
    with db() as s:
        job, r = s.scalars(select(Job)).one(), s.scalars(select(IngestionRun)).one()
        assert (job.status, r.status) == (job_status, run_status)
        if job_status == "queued":
            assert job.run_after > now_utc()


def test_crash_recovery(db):
    with db() as s:
        enqueue(s, "macro")
    assert worker.claim("general") and worker.claim("general") is None
    worker.recover()
    assert worker.claim("general")


# ---------- macro and results ----------
def test_macro_revision_keeps_the_old_value(db):
    day = date(2026, 1, 5)
    with db() as s:
        assert macro.record(s, "US10Y", [(day, D("4.5"))], "u") == 1
        assert macro.record(s, "US10Y", [(day, D("4.5"))], "u") == 0
        assert macro.record(s, "US10Y", [(day, D("4.6"))], "u") == 1
        q = select(MacroObservation.value, MacroObservation.is_latest).where(
            MacroObservation.series_code == "US10Y").order_by(MacroObservation.id)
        assert s.execute(q).all() == [(D("4.5"), False), (D("4.6"), True)]


class FakeResults:
    def __init__(self, docs):
        self.docs, self.fetched = docs, 0

    def result_filings(self, symbol):
        if symbol != "INFY":
            return []
        pub = datetime(2025, 1, 16, 12, tzinfo=IST)
        f = lambda key, url, end=date(2024, 12, 31), p=pub: Filing("legacy", key, end, "standalone", False, p, url)
        return [f("1", "good"), f("2", "bad"), f("3", None), f("4", "good", p=datetime(2022, 1, 1, tzinfo=IST))]

    def document(self, url):
        self.fetched += 1
        return self.docs[url]


def test_contradictory_results_are_marked(db, stocks):
    cr = 10**7

    def filing(s, n, revenue=1000, ytd=3000, net=100, owners=90, minority="10", capital=50, year=date(2024, 4, 1)):
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE"))
        f = FinancialFiling(instrument_id=i, feed="legacy", source_key=str(n), period_end=date(2024, 12, 31),
                            basis="consolidated", published_at=now_utc(), status="parsed", template="company",
                            raw_facts={"OneD": {"ProfitOrLossAttributableToNonControllingInterests":
                                                minority if minority == "n/a" else str(int(minority) * cr),
                                                "PaidUpValueOfEquityShareCapital": str(capital * cr)}})
        s.add(f)
        s.flush()
        for metric, kind, start, value in (("revenue", "quarter", date(2024, 10, 1), revenue), ("revenue", "ytd", year, ytd),
                                           ("net_profit", "quarter", date(2024, 10, 1), net),
                                           ("net_profit_owners", "quarter", date(2024, 10, 1), owners)):
            s.add(FinancialFact(filing_id=f.id, metric=metric, period_type=kind, period_start=start,
                                period_end=f.period_end, value=value * cr, unit="INR", source_tag="x"))
        return f.id

    with db() as s:
        for n in range(4):
            filing(s, n)
        filing(s, "sign", owners=110)                                   # a minority loss without its minus sign
        filing(s, "merger", revenue=9000, ytd=20000)                    # real jump: capital is unchanged
        filing(s, "year", ytd=1000, year=date(2024, 10, 1))             # the year began with this quarter
        filing(s, "text", minority="n/a", owners=1)                     # unreadable text must not stop the check
        want = {(filing(s, "a", net=190), "profit_split"), (filing(s, "b", ytd=1000), "year_to_date"),
                (filing(s, "c", revenue=10, ytd=30, capital=1), "scale")}
    for _ in range(2):
        with db() as s:
            assert run_checks(s)["results_contradict"] == 1  # one line per stock
            assert {tuple(r) for r in s.execute(select(ResultFlag.filing_id, ResultFlag.kind))} == want


def test_results_job_is_repeatable(db, stocks, xbrl):
    from app.jobs import Context
    nse = FakeResults({"good": xbrl("INFY_old"), "bad": b"<html>oops"})
    results.run(Context(), nse)
    with db() as s:
        rows = dict(s.execute(select(FinancialFiling.source_key, FinancialFiling.status)).all())
        assert rows == {"1": "parsed", "2": "failed", "3": "no_xbrl"}  # the 2022 filing is out of range
        n = s.scalar(select(func.count()).select_from(FinancialFact))
    nse.fetched = 0
    results.run(Context(), nse)
    assert nse.fetched == 1  # only the failed file is tried again
    with db() as s:
        assert s.scalar(select(func.count()).select_from(FinancialFact)) == n > 10


# ---------- filings ----------
def announce(seq, symbol="INFY", desc="Acquisition"):
    return {"symbol": symbol, "seq_id": seq, "desc": desc, "attchmntText": "Bought X", "an_dt": "28-Dec-2026 10:00:00",
            "attchmntFile": "https://nsearchives.nseindia.com/a.pdf"}


def test_filings_are_stored_once_for_our_stocks(db, stocks):
    with db() as s:
        ids = {i.symbol: i.id for i in members(s)}
        rows = [announce("1"), announce("2", desc="Trading Window"), announce("3", symbol="NOTOURS")]
        assert filings.store(s, rows, ids) == 2
        assert filings.store(s, rows, ids) == 0


# ---------- research ----------
def research(**over):
    item = {"symbol": "INFY", "seq_id": "1", "category": "Acquisition", "published_at": "2026-12-24T10:00:00+05:30",
            "source_url": "https://nsearchives.nseindia.com/a.pdf", "reported_facts": ["Bought X"],
            "interpretation": "Small", "impact": "neutral", "materiality": "low", "confidence": 0.8, "needs_review": False}
    base = {"schema_version": 1, "run_date": "2026-01-05", "macro_summary": "Calm.", "filings": [item],
            "macro_proposals": [{"series_code": "INDIA_CPI_YOY", "observation_date": "2025-12-01", "value": 1.5,
                                 "source_url": "https://www.mospi.gov.in/x", "quote": "1.5 per cent"}]}
    return base | over, item


def drop(name, content):
    folder = settings().exchange_dir / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    p.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
    os.utime(p, (time.time() - 60,) * 2)
    return p


def test_inbox_accepts_good_and_rejects_bad(db, stocks):
    with db() as s:
        filings.store(s, [announce("1")], {i.symbol: i.id for i in members(s)})
    good, item = research()
    drop("a.json", good)
    drop("b.json", b"{not json")
    drop("c.json", research(surprise=1)[0])
    assert research_import.poll_inbox() == [("a.json", "imported"), ("b.json", "rejected"), ("c.json", "rejected")]
    root = settings().exchange_dir
    assert not list((root / "inbox").iterdir()) and len(list((root / "rejected").glob("*.reason.txt"))) == 2
    drop("again.json", good)
    assert research_import.poll_inbox() == [("again.json", "duplicate")]
    with db() as s:
        assert s.scalar(select(func.count()).select_from(ResearchAssessment)) == 2
        filing = s.scalar(select(ResearchAssessment).where(ResearchAssessment.kind == "filing"))
        assert filing.announcement_id and not filing.needs_review and filing.review_status == "auto"
        # No confidence was given, so the value waits for the owner.
        assert not s.scalar(select(MacroObservation.id).where(MacroObservation.series_code == "INDIA_CPI_YOY"))


def test_bad_items_are_dropped_with_reasons(db, stocks):
    _, item = research()
    no_link = {k: v for k, v in item.items() if k != "source_url"}
    script = item | {"source_url": "javascript:alert(1)"}
    data, _ = research(filings=[item | {"seq_id": None}, no_link, script, item | {"symbol": "ZZZ"}],
                       macro_proposals=[{"series_code": "US10Y", "observation_date": "2026-01-01", "value": 9,
                                         "source_url": "https://x.y/", "quote": "9"}])
    with db() as s:
        assert research_import.import_content(s, "x", json.dumps(data).encode()) == ("imported", 1)
        run = s.scalars(select(ResearchRun)).one()
        assert [d["item"] for d in run.rejected_items] == ["filings[1]", "filings[2]", "filings ZZZ", "macro_proposals US10Y"]
        assert not s.scalars(select(ResearchAssessment)).one().announcement_id  # not a filing we collected


def test_summary_and_watch_list_are_shown(db, stocks, client):
    theme = {"theme": "Costlier oil", "why_it_matters": "India imports most of its oil", "what_to_watch": "Brent",
             "outlook": "headwind", "symbols": ["INFY", "ZZZ"]}
    data, _ = research(executive_summary="A calm day.", watch=[theme, theme | {"outlook": "buy"}])
    with db() as s:
        assert research_import.import_content(s, "x", json.dumps(data).encode())[0] == "imported"
    run = client.get("/api/v1/research").json()["run"]
    assert run["executive_summary"] == "A calm day."
    assert [w["symbols"] for w in run["watch"]] == [["INFY"]]  # unknown symbol removed, bad outlook dropped
    assert run["rejected_items"][0]["item"] == "watch[1]"


def test_file_still_being_written_is_left_alone(db):
    p = drop("a.json", b"{")
    os.utime(p)
    assert research_import.poll_inbox() == [] and p.exists()


def test_research_is_linked_whichever_arrives_first(db, stocks):
    _, item = research()
    # Same document, no seq_id, and served from NSE's other domain.
    item = item | {"seq_id": None, "source_url": "https://nsearchives.nseindia.in/a.pdf"}
    urgent = item | {"materiality": "high"}
    other = item | {"source_url": "https://nsearchives.nseindia.in/b.pdf"}
    with db() as s:
        research_import.import_content(s, "x", json.dumps(research(filings=[item, urgent, other], macro_proposals=[])[0]).encode())
        q = select(ResearchAssessment).order_by(ResearchAssessment.id)
        assert not any(a.announcement_id for a in s.scalars(q))
        filings.store(s, [announce("1")], {i.symbol: i.id for i in members(s)})
        assert research_import.link_filings(s) == 2 and research_import.link_filings(s) == 0
        assert [bool(a.announcement_id) for a in s.scalars(q)] == [True, True, False]


def test_value_we_already_hold_is_not_proposed_again(db, stocks):
    held = {"series_code": "RBI_REPO", "observation_date": "2026-12-04", "value": 6.0, "source_url": "https://x.y/", "quote": "6"}
    with db() as s:
        data, _ = research(run_date="2026-12-28", filings=[], macro_proposals=[held, held | {"value": 6.25}])
        assert research_import.import_content(s, "x", json.dumps(data).encode()) == ("imported", 1)


def test_owner_is_asked_only_below_40_percent(db, stocks):
    _, item = research()
    # Serious, flagged by Claude and unmatched, but confident: no approval needed.
    serious = {"materiality": "high", "needs_review": True}
    cpi = {"series_code": "INDIA_CPI_YOY", "source_url": "https://x.y/", "quote": "q"}
    data, _ = research(
        filings=[item | serious | {"confidence": c} for c in (0.39, 0.4, 0.95)],
        macro_proposals=[cpi | {"observation_date": "2025-10-01", "value": 1.1, "confidence": 0.39},
                         cpi | {"observation_date": "2025-11-01", "value": 1.2, "confidence": 0.4},
                         cpi | {"observation_date": "2025-12-01", "value": 1.3},
                         cpi | {"observation_date": "2030-01-01", "value": 9, "confidence": 1}])
    with db() as s:
        assert research_import.import_content(s, "x", json.dumps(data).encode()) == ("imported", 6)
        rows = s.scalars(select(ResearchAssessment).order_by(ResearchAssessment.kind, ResearchAssessment.id)).all()
        assert [(a.kind, a.review_status) for a in rows] == [
            ("filing", "pending"), ("filing", "auto"), ("filing", "auto"),
            ("proposal", "pending"), ("proposal", "auto"), ("proposal", "pending")]
        assert all(a.needs_review == (a.review_status == "pending") for a in rows)
        saved = s.execute(select(MacroObservation.observation_date, MacroObservation.value).where(
            MacroObservation.series_code == "INDIA_CPI_YOY")).all()
        assert saved == [(date(2025, 11, 1), D("1.2"))]
        assert "dated after" in s.scalars(select(ResearchRun)).one().rejected_items[0]["reason"]


# ---------- API ----------
def test_proposal_needs_approval(client, db, stocks):
    with db() as s:
        research_import.import_content(s, "x", json.dumps(research()[0]).encode())
    items = client.get("/api/v1/research").json()["items"]
    pid = next(i["id"] for i in items if i["kind"] == "proposal")
    url = f"/api/v1/research/items/{pid}/review"
    assert client.post(url, json={"decision": "approved"}).status_code == 403  # header missing
    assert client.post(url, json={"decision": "approved"}, headers=HEADERS).status_code == 200
    assert client.post(url, json={"decision": "rejected"}, headers=HEADERS).status_code == 409
    cpi = next(m for m in client.get("/api/v1/macro").json() if m["code"] == "INDIA_CPI_YOY")
    assert float(cpi["value"]) == 1.5


def test_kite_login_flow(client, db, monkeypatch):
    monkeypatch.setattr(kite_source, "exchange_token", lambda t: "secret-token")
    r = client.get("/api/v1/kite/login")
    assert r.status_code == 302 and r.headers["location"].startswith("https://kite.zerodha.com/")
    with db() as s:
        state = s.get(KiteSession, 1).pending_state
    ask = lambda st: client.get("/api/v1/kite/callback", params={"request_token": "r", "state": st, "status": "success"})
    assert ask("wrong").headers["location"].endswith("kite=failed")
    assert ask(state).headers["location"].endswith("kite=connected")
    assert ask(state).headers["location"].endswith("kite=failed")  # single use
    with db() as s:
        row = s.get(KiteSession, 1)
        assert "secret-token" not in row.token_encrypted
        assert set(s.scalars(select(Job.name).where(Job.name != "buys_live"))) == {"holdings", "prices", "quotes", "derivatives"}
    body = client.get("/api/v1/status").text
    assert '"connected":true' in body and "secret-token" not in body


def test_read_endpoints(client, stocks):
    for path in ("health", "pulse", "companies", "buys", "status", "coverage", "macro", "research", "instruments/INFY", "instruments/INFY/bars", "instruments/INFY/derivatives"):
        assert client.get(f"/api/v1/{path}").status_code == 200, path
    assert client.get("/api/v1/instruments/NOPE").status_code == 404
    assert client.get("/api/v1/status", headers={"Host": "evil.example"}).status_code == 400
    assert client.post("/api/v1/jobs/nope", headers=HEADERS).status_code == 404
    assert client.post("/api/v1/universe/upload", content=b"x", headers=HEADERS).status_code == 422


def test_models_match_migrations(db):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.core.db import engine
    from app.models import Base
    with engine().connect() as c:
        assert compare_metadata(MigrationContext.configure(c), Base.metadata) == []


# ---------- the wider list ----------
WIDER = [("RELIANCE", "INE002A01018", "Oil"), ("ABB", "INE117A01022", "Capital Goods"), ("ZEEL", "INE256A01028", "Media")]


def widen(s, rows=WIDER, content=b"w1"):
    return apply_constituents(s, [Constituent(sym, isin, f"{sym} Ltd.", industry) for sym, isin, industry in rows], "wide", content, "NIFTY 500")


def test_the_wider_list_leaves_the_nifty_100_alone(db, stocks):
    from app.jobs.universe import wider
    with db() as s:
        assert widen(s)["members"] == 3
    with db() as s:
        assert [i.symbol for i in members(s)] == ["HDFCBANK", "INFY", "RELIANCE"] and [i.symbol for i in wider(s)] == ["ABB", "ZEEL"]
        assert dict(s.execute(select(Instrument.symbol, Instrument.in_500).where(Instrument.kind == "stock")).all()) == {"RELIANCE": True, "INFY": False, "HDFCBANK": False, "ABB": True, "ZEEL": True}
        assert widen(s, WIDER[:2], b"w2")["removed"] == ["ZEEL"]
        # ABB joins the Nifty 100 and INFY leaves it.
        apply_constituents(s, [stocks[0], stocks[2], Constituent("ABB", "INE117A01022", "ABB Ltd.", "Capital Goods")], "test", b"v2")
    with db() as s:
        assert [i.symbol for i in members(s)] == ["ABB", "HDFCBANK", "RELIANCE"] and wider(s) == []


class FakeCompany:
    def __init__(self, broken=()):
        self.broken, self.seen = broken, []

    def actions(self, symbol, start, end):
        self.seen.append(symbol)
        if symbol in self.broken:
            raise SourceError("down")
        return [], "u", b"[]"

    def result_filings(self, symbol):
        return [Filing("legacy", symbol, date(2024, 12, 31), "standalone", False, datetime(2025, 1, 16, 12, tzinfo=IST), symbol)]

    def shareholdings(self, symbol):
        return []

    def document(self, url):
        raise SourceError("unreadable")


def test_the_wider_companies_are_read_in_turns(db, stocks, monkeypatch):
    from app.jobs import companies
    with db() as s:
        widen(s)
        enqueue(s, "companies")
    fake = FakeCompany()
    monkeypatch.setattr(companies, "NseClient", lambda: fake)
    monkeypatch.setattr(companies, "TURN", -1)
    with db() as s:
        enqueue(s, "notices")
    worker.execute(*worker.claim("nse"), threading.Event())
    with db() as s:
        job = s.scalar(select(Job).where(Job.name == "companies"))
        assert (job.status, job.attempts, job.params["after"], job.params["failed"]) == ("queued", 0, "ABB", 1) and fake.seen == ["ABB"]
    assert worker.claim("nse")[0].name == "notices"  # whatever waited comes first
    worker.execute(*worker.claim("nse"), threading.Event())
    with db() as s:
        assert s.scalar(select(Job.status).where(Job.name == "companies")) == "succeeded" and fake.seen == ["ABB", "ZEEL"]
        assert s.scalars(select(FinancialFiling.status)).all() == ["failed"] * 2


def test_one_broken_company_does_not_stop_the_rest(db, stocks):
    from app.jobs import companies
    with db() as s:
        widen(s)
    ctx, fake = Context(), FakeCompany(broken=("ABB",))
    companies.run(ctx, client=fake)
    assert ctx.details["skipped"] == ["ABB"] and fake.seen == ["ABB", "ZEEL"]
