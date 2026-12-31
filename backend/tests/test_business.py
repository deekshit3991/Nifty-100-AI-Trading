"""What a company does: the figures from its filings, asking Claude for the text, and collecting it."""
import copy
import json
from datetime import date, datetime, time, timedelta

import httpx
import pytest
from sqlalchemy import select, text

from app import business as B
from app import buys
from app import deep_research as D
from app.core.config import settings
from app.core.timeutil import IST, now_ist, now_utc
from app.deep_check import business_problems
from app.models import BusinessText, BuyDay, BuyIdea, FinancialFact, FinancialFiling, Holding, Instrument, StockView
from app.sources.github import RepoClient

from test_deep_research import HEADERS, Claude, client  # noqa: F401
from test_research_sync import FakeGitHub

DAY = date(2026, 12, 30)
at = lambda h, m=0, d=DAY: datetime.combine(d, time(h, m), IST)
SAMPLE = {
    "schema_version": 1, "prompt_version": "b1", "request_id": "biz-20261230-abc123", "symbol": "INFY", "company": "Infosys Ltd.", "run_date": "2026-12-30",
    "line": "Builds and runs software for large companies abroad.", "short": "Software services", "since": 1981,
    "facts": [{"value": "3.2 lakh", "label": "people", "sources": ["s1"]}, {"value": "57%", "label": "of sales from America", "sources": ["s1"]}],
    "steps": [{"icon": "people", "title": "Hires engineers", "text": "Mostly in India"}, {"icon": "screen", "title": "Builds software", "text": "For banks and shops"}, {"icon": "rupee", "title": "Bills in dollars", "text": "By the hour or by the project"}],
    "parts": {"title": "What brings in ₹100 of sales", "list": [{"name": "Banks", "pct": 28}, {"name": "Others", "pct": 72}], "sources": ["s1"]},
    "moats": [{"name": "Long contracts", "strength": 2, "text": "Clients rarely switch"}, {"name": "Scale", "strength": 2, "text": "Can staff large projects"}, {"name": "Price", "strength": 1, "text": "Others offer the same"}], "weak": "Clients can cut spending quickly.",
    "rivals": {"title": "Sales, ₹ lakh crore", "unit": None, "list": [{"name": "TCS", "symbol": "TCS", "value": 2.6, "note": None, "me": False}, {"name": "Infosys", "symbol": "INFY", "value": 1.6, "note": None, "me": True}], "sources": ["s1", "s2"]},
    "flags": [{"tone": "good", "title": "No debt", "text": "More cash than loans", "sources": ["s2"]}, {"tone": "good", "title": "Steady payer", "text": "Pays out most of its cash", "sources": ["s1"]}, {"tone": "watch", "title": "Slow growth", "text": "Sales up 4%", "sources": ["s1"]}],
    "story": [{"year": 1981, "text": "Founded in Pune"}, {"year": 1993, "text": "Listed"}, {"year": 2026, "text": "Record sales"}], "not_checked": [],
    "sources": [{"id": "s1", "title": "Annual report", "url": "https://example.com/a", "date": "2026-06-01", "opened": True, "kind": "company"}, {"id": "s2", "title": "Figures in the app", "url": None, "date": None, "opened": True, "kind": "app"}],
}


def written(symbol="INFY", request="biz-20261230-abc123", day=None, **changes) -> tuple[str, dict]:
    x = copy.deepcopy(SAMPLE) | {"symbol": symbol, "request_id": request, "run_date": day or now_ist().date().isoformat()} | changes
    return f"{x['run_date']}-{x['symbol']}-{x['request_id']}.json", x


def deliver(*files):
    hub = FakeGitHub()
    hub.files = {f"business/{name}": json.dumps(x).encode() for name, x in files}
    return B.collect(RepoClient(httpx.MockTransport(hub)))


@pytest.fixture
def ask(client, monkeypatch):  # noqa: F811
    real = D.fire

    def go(claude, symbol="INFY"):
        monkeypatch.setattr(D, "fire", lambda message, transport=None: real(message, httpx.MockTransport(claude)))
        return client.post(f"/api/v1/instruments/{symbol}/business", headers=HEADERS)
    return go


def label(client, symbol="INFY"):  # noqa: F811
    return next((x for x in client.get("/api/v1/business").json() if x["symbol"] == symbol), None)


# ---------- the check ----------
def test_a_sound_text_passes():
    name, x = written()
    assert business_problems(x, name) == []


@pytest.mark.parametrize("spoil, why", [
    (lambda x: x.pop("weak"), "weak: missing"), (lambda x: x.update(extra=1), "not allowed"), (lambda x: x.update(line="x" * 111), "does not fit"), (lambda x: x["steps"][0].update(icon="rocket"), "must be one of"),
    (lambda x: x["parts"]["list"][0].update(pct=10), "add up to 100"), (lambda x: x["parts"].update(sources=[]), "needs a source"), (lambda x: x["moats"][0].update(strength=4), "must be one of"),
    (lambda x: x["rivals"]["list"][0].update(me=True), "exactly one"), (lambda x: x["rivals"]["list"][0].update(value=None), "every one a value"), (lambda x: x["flags"][2].update(tone="good"), "at least one to watch"),
    (lambda x: x["story"].reverse(), "in order"), (lambda x: x.update(since=2099), "in order"), (lambda x: x["facts"][0].update(sources=["zz"]), "unknown source"), (lambda x: x["sources"][0].update(opened=False), "no opened source"),
    (lambda x: x["sources"][0].update(url="javascript:alert(1)"), "web link"), (lambda x: x.update(request_id="other-123456"), "file name")])
def test_faults_are_named(spoil, why):
    name, x = written()
    spoil(x)
    assert any(why in b for b in business_problems(x, name)), business_problems(x, name)


def test_a_company_without_a_split_or_shares_can_leave_them_out():
    name, x = written()
    x["parts"].update(list=[], sources=[])
    for r in x["rivals"]["list"]:
        r["value"] = None
    assert business_problems(x, name) == []


# ---------- the figures ----------
def test_where_each_hundred_goes():
    x = B.hundred("company", DAY, {"total_income": 200, "profit_before_tax": 50, "net_profit": 40, "finance_cost": 10, "employee_cost": 30, "depreciation": 6})
    assert x["profit"] == 20 and x["parts"] == [["Materials and running costs", 52], ["Interest on loans and leases", 5], ["Staff", 15], ["Wear and tear of buildings and equipment", 3], ["Tax", 5]]
    assert B.hundred("company", DAY, {"total_income": 0, "profit_before_tax": 1, "net_profit": 1}) is None and B.hundred("company", DAY, {"total_income": 10}) is None
    bank = B.hundred("bank", DAY, {"total_income": 100, "profit_before_tax": 20, "net_profit": 15, "interest_expended": 50, "provisions": 5})
    assert ["Set aside for bad loans", 5] in bank["parts"] and round(sum(v for _, v in bank["parts"]) + bank["profit"], 1) == 100


# ---------- asking ----------
def test_one_press_starts_one_run(client, ask, db):  # noqa: F811
    claude = Claude()
    r = ask(claude)
    assert r.status_code == 202 and r.json()["request_id"].startswith("biz-")
    [req] = claude.asked
    sent = json.loads(json.loads(req.content)["text"])
    assert set(sent) == {"job", "request_id", "companies"} and sent["job"] == "business" and sent["request_id"] == r.json()["request_id"]
    assert [set(c) for c in sent["companies"]] == [{"symbol", "company", "industry", "figures_inr_crore"}] and sent["companies"][0]["symbol"] == "INFY"  # nothing about the owner
    x = label(client)
    assert x["running"] and x["text"] is None and x["run_url"] == "https://claude.ai/code/session_1"
    again = ask(claude)
    assert again.status_code == 409 and "already" in again.json()["detail"] and len(claude.asked) == 1 and ask(claude, "RELIANCE").status_code == 202
    assert ask(claude, "NIFTY 50").status_code == 409 and client.post("/api/v1/instruments/INFY/business").status_code == 403


def test_the_reported_figures_are_sent_along(client, ask, db):  # noqa: F811
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "INFY"))
        for year in (2025, 2026):
            f = FinancialFiling(instrument_id=i, feed="t", source_key=str(year), period_end=date(year, 3, 31), basis="consolidated", published_at=datetime(year, 4, 20, 18, 0, tzinfo=IST), status="parsed", template="company",
                                raw_facts={"OneD": {"RevenueFromOperations": "4e11", "ProfitLossForPeriod": "7e10"}, "FourD": {}, "OneI": {}})
            s.add(f)
            s.flush()
            for metric, value in {"revenue": 1.6e12, "total_income": 1.65e12, "profit_before_tax": 3.6e11, "net_profit": 2.7e11, "employee_cost": 8.8e11, "depreciation": 5e10}.items():
                s.add(FinancialFact(filing_id=f.id, metric=metric, period_type="ytd", period_start=date(year - 1, 4, 1), period_end=date(year, 3, 31), value=value * year / 2026, unit="INR", source_tag="t"))
    claude = Claude()
    assert ask(claude).status_code == 202
    got = json.loads(json.loads(claude.asked[0].content)["text"])["companies"][0]["figures_inr_crore"]
    assert got["years"][-1] == {"label": "2026", "sales": 160000, "profit": 27000} and len(got["years"]) == 2 and got["hundred"]["year"] == "2026-03-31" and got["quarters"][0]["quarter_end"] == "2026-03-31"


def test_nothing_is_kept_when_the_request_cannot_be_made(client, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(B, "figures", lambda s, i: {"day": DAY})  # cannot be sent
    with pytest.raises(TypeError):
        B.ask(["INFY"], transport=httpx.MockTransport(Claude()))
    assert label(client) is None


def test_a_refusal_is_shown_and_can_be_tried_again(client, ask):  # noqa: F811
    r = ask(Claude(429))
    assert r.status_code == 409 and "Too many runs" in r.json()["detail"] and "Too many runs" in label(client)["failed"] and not label(client)["running"]
    assert ask(Claude()).status_code == 202 and label(client)["running"]


def test_only_when_it_is_set_up(client, ask, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings(), "deep_research_token", "")
    claude = Claude()
    assert "DEEP_RESEARCH_TOKEN" in ask(claude).json()["detail"] and not claude.asked and client.get("/api/v1/instruments/INFY/business").json()["ready"] is False


# ---------- by itself ----------
@pytest.fixture
def wishes(client, db):  # noqa: F811
    """RELIANCE on the newest list, HDFCBANK waited for, INFY held."""
    with db() as s:
        i = {x.symbol: x.id for x in s.scalars(select(Instrument).where(Instrument.kind == "stock"))}
        for d, symbol in (DAY - timedelta(days=1), "INFY"), (DAY, "RELIANCE"):
            s.add(BuyDay(session_date=d, version=buys.VERSION, live=True, decided_at=at(15, 1), companies=1, background={}, near=[]))
            s.add(BuyIdea(version=buys.VERSION, instrument_id=i[symbol], session_date=d, live=True, given_at=at(15, 1), price=100, stop=90, target=110, quality=80, valuation=60, base=62, research=0, conviction=62, index_ok=False, reasons={}, facts={}))
        s.add(StockView(instrument_id=i["HDFCBANK"], kind="wait", level=90, reasons=[], note="", made_at=at(15, 5)))
        s.add(Holding(isin="INE009A01021", symbol="INFY", exchange="NSE", instrument_id=i["INFY"], quantity=1, average_price=1, last_price=1, previous_close=1, read_at=now_utc()))
    return i


def fill(claude, now=at(15, 31)):
    return B.fill(now, httpx.MockTransport(claude))


def asked(claude):
    return [[c["symbol"] for c in json.loads(json.loads(r.content)["text"])["companies"]] for r in claude.asked]


def test_it_asks_for_the_companies_you_look_at(db, wishes, monkeypatch):
    claude = Claude()
    assert fill(claude, at(15, 30)) is None and fill(claude, at(16, 0, date(2027, 1, 2))) is None and not claude.asked  # only after the close of a trading day
    monkeypatch.setattr(B, "A_RUN", 2)
    first = fill(claude)
    assert first and sorted(asked(claude)[0]) == ["HDFCBANK", "RELIANCE"] and fill(claude) is None  # the list and the prices waited for come first, and one run at a time
    with db() as s:
        assert all(s.scalars(select(BusinessText.by_itself)))
        s.execute(text("update business_text set status = 'done', written_on = :d, body = '{}'"), {"d": DAY})
    assert fill(claude) and asked(claude)[1] == ["INFY"]
    with db() as s:
        s.execute(text("update business_text set status = 'done', written_on = :d, body = '{}'"), {"d": DAY})
    assert fill(claude) is None and len(claude.asked) == 2  # each company once


def test_it_stops_at_the_limit_of_the_day(db, wishes, monkeypatch):
    monkeypatch.setattr(B, "A_DAY", 1)
    monkeypatch.setattr(B, "now_ist", lambda: at(15, 31))
    claude = Claude()
    fill(claude)
    with db() as s:
        s.execute(text("update business_text set status = 'done', written_on = :d, body = '{}'"), {"d": DAY})
    assert asked(claude) == [["RELIANCE"]] and fill(claude, at(18)) is None and fill(claude, at(16, 0, DAY + timedelta(days=1)))


def test_a_failed_run_is_not_repeated_the_same_day(db, wishes, monkeypatch):
    monkeypatch.setattr(B, "now_ist", lambda: at(15, 31))
    claude = Claude(429)
    assert fill(claude) is None and fill(claude, at(18)) is None and len(claude.asked) == 1
    assert fill(Claude(), at(15, 31, DAY + timedelta(days=1)))


def test_no_run_without_the_task(wishes, monkeypatch):
    monkeypatch.setattr(settings(), "deep_research_task", "")
    claude = Claude()
    assert fill(claude) is None and not claude.asked


# ---------- collecting ----------
def test_the_text_comes_back(client, ask):  # noqa: F811
    request = ask(Claude()).json()["request_id"]
    name, x = written(request="Infosys-" + request)  # a request number that was not copied exactly
    assert deliver((name, x)) == [name] and deliver((name, x)) == []
    got = label(client)
    assert not got["running"] and got["failed"] is None and got["text"]["line"] == x["line"] and got["text"]["short"] == "Software services"
    page = client.get("/api/v1/instruments/INFY/business").json()
    assert page["ready"] and page["text"]["moats"][0]["name"] == "Long contracts" and [r["symbol"] for r in page["text"]["rivals"]["list"]] == [None, "INFY"] and page["written_on"] == x["run_date"] and page["run_url"] == "https://claude.ai/code/session_1"
    assert ask(Claude()).status_code == 202 and label(client)["running"] and label(client)["text"]  # the old text stays while a new one is written


def test_a_run_about_several_companies(client, db):  # noqa: F811
    B.ask(["INFY", "RELIANCE"], True, httpx.MockTransport(Claude()))
    with db() as s:
        request = s.scalar(select(BusinessText.request_id).limit(1))
    deliver(written("INFY", request))
    assert not label(client)["running"] and label(client, "RELIANCE")["running"]
    deliver(written("INFY", request), written("RELIANCE", request))
    assert label(client, "RELIANCE")["text"]


def test_a_faulty_text_is_refused_and_a_corrected_one_replaces_it(client, ask):  # noqa: F811
    name, x = written(request=ask(Claude()).json()["request_id"])
    deliver((name, x | {"weak": ""}))
    assert "did not pass the checks" in label(client)["failed"] and label(client)["text"] is None
    deliver((name, x))
    assert label(client)["failed"] is None and label(client)["text"]


def test_odd_files_do_no_harm(client, db):  # noqa: F811
    future = written(day=(now_ist().date() + timedelta(days=2)).isoformat())
    assert len(deliver(future, written("NOPE"), ("2026-12-30-INFY-biz-20261230-abc124.json", []))) == 3 and client.get("/api/v1/business").json() == []
    assert len(deliver(written(request="own-20261230-aaa111"))) == 1 and label(client)["text"]  # a text started elsewhere is kept too


def test_no_answer_is_said_after_a_while(client, ask, db, monkeypatch):  # noqa: F811
    ask(Claude())
    monkeypatch.setattr(B, "RepoClient", lambda: RepoClient(httpx.MockTransport(FakeGitHub())))
    B.poll()
    assert label(client)["running"]
    with db() as s:
        s.execute(text("update business_text set asked_at = :t"), {"t": now_utc() - timedelta(minutes=91)})
    B.poll()
    assert "90 minutes" in label(client)["failed"]


def test_the_page_without_a_text(client):  # noqa: F811
    page = client.get("/api/v1/instruments/INFY/business").json()
    assert page["text"] is None and page["figures"]["years"] == [] and page["figures"]["hundred"] is None and client.get("/api/v1/instruments/NIFTY 50/business").status_code == 404
