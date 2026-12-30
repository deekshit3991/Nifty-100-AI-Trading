"""Deep research: what a run is told, that it is started once, and that only sound reports are kept."""
import copy
import json
from datetime import datetime, time, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from app import deep_research as D
from app.core.config import settings
from app.core.timeutil import IST, now_ist, now_utc
from app.deep_check import problems
from app.jobs import Context, research_sync
from app.models import BuyOrder, DeepReport, FinancialFiling, Instrument, LivePrice, MarketBar
from app.sources.github import RepoClient

from test_research_sync import FakeGitHub

REAL = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (Path(__file__).parent / "fixtures" / "deep").glob("*.json")}
OLD = REAL["2026-12-30-MUTHOOTFIN-mf-20261230-01.json"]
HEADERS = {"X-App": "nifty100"}


def report(symbol="INFY", request_id="infy-20261230-abc123", day=None, **changes) -> tuple[str, dict]:
    x = copy.deepcopy(OLD) | {"prompt_version": "3", "symbol": symbol, "request_id": request_id, "run_date": day or now_ist().date().isoformat()} | changes
    x["payments_to_promoter"] = [p | {"note": "Bonds were repaid."} for p in x["payments_to_promoter"]]
    return f"{x['run_date']}-{x['symbol']}-{x['request_id']}.json", x


class Claude:
    """The cloud service: keeps what it was sent and answers as told."""
    def __init__(self, status=200, body=None, fail=None):
        self.asked, self.status, self.fail = [], status, fail
        self.body = body if body is not None else {"claude_code_session_url": "https://claude.ai/code/session_1"}

    def __call__(self, req):
        self.asked.append(req)
        if self.fail:
            raise self.fail
        return httpx.Response(self.status, json=self.body)


@pytest.fixture
def client(db, stocks, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    monkeypatch.setattr(settings(), "deep_research_task", "trig_1")
    monkeypatch.setattr(settings(), "deep_research_token", "secret-token")
    with db() as s:
        i, today = s.scalar(select(Instrument).where(Instrument.symbol == "INFY")), now_ist().date()
        for n in range(1, 400):
            d = today - timedelta(days=n)
            s.add(MarketBar(instrument_id=i.id, interval="day", ts=datetime.combine(d, time(), IST), session_date=d, open=100, high=120, low=90, close=100 if n < 50 else 80, volume=10, source="kite"))
    return TestClient(app)


@pytest.fixture
def start(client, monkeypatch):
    """Press the button with a given answer from Claude."""
    real = D.fire

    def go(claude, symbol="INFY"):
        monkeypatch.setattr(D, "fire", lambda message, transport=None: real(message, httpx.MockTransport(claude)))
        return client.post(f"/api/v1/instruments/{symbol}/research", headers=HEADERS)
    return go


def label(client, symbol="INFY"):
    return next((x for x in client.get("/api/v1/research/deep").json() if x["symbol"] == symbol), None)


def request_id(db):
    with db() as s:
        return s.scalar(select(DeepReport.request_id).order_by(DeepReport.id.desc()).limit(1))


def deliver(db, *files):
    """Collect these files as the worker does."""
    hub = FakeGitHub()
    hub.files = {f"deep/{name}": x if isinstance(x, bytes) else json.dumps(x).encode() for name, x in files}
    return D.collect(RepoClient(httpx.MockTransport(hub)))


# ---------- the check ----------
def test_real_reports_of_earlier_versions_are_read():
    assert len(REAL) == 2
    for name, x in REAL.items():
        assert D.read(copy.deepcopy(x), name) == [], name


def test_a_sound_report_passes():
    name, x = report()
    assert problems(x, name) == []


@pytest.mark.parametrize("spoil,why", [
    (lambda x: x.pop("verdict"), "verdict: missing"), (lambda x: x.update(verdict="buy"), "must be one of"), (lambda x: x.update(extra=1), "not allowed"), (lambda x: x.update(headline="x" * 121), "does not fit"),
    (lambda x: x["sources"][1].update(url="javascript:alert(1)"), "needs a web link"), (lambda x: x["reasons_for"][0].update(sources=["nope"]), "unknown source"), (lambda x: x["payments_to_promoter"][2].update(note=None), "must say why"),
    (lambda x: x["scenarios"].pop(0), "today's price"), (lambda x: x["scenarios"].pop(4), "10% rise"), (lambda x: x["scenarios"].pop(5), "10% fall"), (lambda x: x["scenarios"][0].update(value_per_share=float("nan")), "does not fit"),
    (lambda x: x["estimate"].update(back_check_error_pct=30), "back check"), (lambda x: x["conditions"].__delitem__(slice(2, 5)), "needs 3 to 5"), (lambda x: x.update(request_id="other-1"), "file name"),
])
def test_faults_are_named(spoil, why):
    name, x = report()
    spoil(x)
    assert any(why in b for b in problems(x, name)), problems(x, name)


# ---------- starting ----------
def test_one_press_starts_one_run(client, start, db):
    claude = Claude()
    assert start(claude).status_code == 202
    [req] = claude.asked
    assert req.method == "POST" and str(req.url).endswith("/trig_1/fire") and req.headers["authorization"] == "Bearer secret-token"
    sent = json.loads(json.loads(req.content)["text"])
    assert sent["symbol"] == "INFY" and sent["request_id"] == request_id(db) and sent["price"] == 100 and sent["price_history"]["change_pct"] == {"3_months": 25.0, "1_year": 25.0}
    assert "scores" not in sent and sent["results_inr_crore"]["quarters"] == []  # nothing is made up
    x = label(client)
    assert x["running"] and x["run_url"] == "https://claude.ai/code/session_1" and x["report"] is None
    again = start(claude)
    assert again.status_code == 409 and "already" in again.json()["detail"] and len(claude.asked) == 1
    assert start(claude, "RELIANCE").status_code == 202  # another company is no problem, also without prices


def test_nothing_about_the_owner_is_sent(client, start, db):
    with db() as s:
        i = s.scalar(select(Instrument).where(Instrument.symbol == "INFY"))
        sent = D.facts(s, i, "infy-1")
    assert set(sent) <= {"symbol", "request_id", "company", "industry", "price", "price_date", "price_history", "scores", "promoter_holding_pct", "promoter_shares_pledged_pct", "results_inr_crore", "dividends_and_actions"}
    assert not {c.name for c in BuyOrder.__table__.columns} & {"symbol", "price", "scores"}


@pytest.mark.parametrize("claude,words", [
    (Claude(401), "did not accept the token"), (Claude(404), "does not know this task"), (Claude(429), "Too many runs"), (Claude(400), "HTTP 400"), (Claude(fail=httpx.ConnectError("x")), "could not be reached")])
def test_a_refusal_is_shown_and_can_be_tried_again(client, start, claude, words):
    r = start(claude)
    assert r.status_code == 409 and words in r.json()["detail"] and "secret-token" not in r.text and len(claude.asked) == 1
    x = label(client)
    assert not x["running"] and words in x["failed"]
    assert start(Claude()).status_code == 202


@pytest.mark.parametrize("claude", [Claude(502), Claude(fail=httpx.ReadTimeout("x"))])
def test_without_a_clear_answer_it_waits_instead_of_starting_twice(client, start, claude):
    assert start(claude).status_code == 202 and len(claude.asked) == 1
    x = label(client)
    assert x["running"] and x["run_url"] is None and start(claude).status_code == 409


def test_a_strange_link_is_not_kept(client, start):
    start(Claude(body={"claude_code_session_url": "https://evil.example/x"}))
    assert label(client)["run_url"] is None


def test_only_companies_and_only_when_set_up(client, start, monkeypatch):
    assert start(Claude(), "NIFTY 50").status_code == 409 and start(Claude(), "NOPE").status_code == 409
    assert client.post("/api/v1/instruments/INFY/research").status_code == 403  # another website cannot press the button
    monkeypatch.setattr(settings(), "deep_research_token", "")
    claude = Claude()
    r = start(claude)
    assert r.status_code == 409 and "DEEP_RESEARCH_TOKEN" in r.json()["detail"] and not claude.asked
    assert client.get("/api/v1/instruments/INFY/research").json() == {"ready": False, "report": None, "earlier": []}


# ---------- collecting ----------
def test_the_report_comes_back(client, start, db):
    start(Claude())
    name, x = report(request_id=request_id(db))
    assert deliver(db, (name, x)) == [name] and deliver(db, (name, x)) == []  # read once
    got = label(client)
    assert not got["running"] and got["failed"] is None and got["report"]["verdict"] == "clear_with_conditions" and got["report"]["at_gain"] == "exit" and not got["report"]["outdated"]
    page = client.get("/api/v1/instruments/INFY/research").json()
    assert page["ready"] and page["report"]["report"]["headline"] == x["headline"] and page["earlier"] == []
    assert page["report"]["now"]["price"] == 100 and page["report"]["since"] == pytest.approx(100 * (100 / 2490.4 - 1))
    assert client.get(f"/api/v1/research/deep/{got['report']['id']}").json()["symbol"] == "INFY" and client.get("/api/v1/research/deep/999").status_code == 404
    assert start(Claude()).status_code == 202 and label(client)["report"]["verdict"]  # the old report stays while a new one is written


def test_a_request_number_that_was_not_copied_exactly_still_finds_its_run(client, start, db):
    start(Claude())
    sent = request_id(db)
    assert "infy" not in sent
    deliver(db, report(request_id="infosys-" + sent))
    page, got = client.get("/api/v1/instruments/INFY/research").json(), label(client)
    assert not got["running"] and got["failed"] is None and page["report"]["run_url"] == "https://claude.ai/code/session_1" and page["earlier"] == []
    with db() as s:
        assert [x.request_id for x in s.scalars(select(DeepReport))] == [sent]
    assert start(Claude()).status_code == 202


def test_reports_started_elsewhere_are_kept_too(client, db):
    name, x = report(day="2026-01-05")
    newer = report(request_id="infy-20260110-abc123", day="2026-01-10", verdict="avoid")
    assert len(deliver(db, (name, x), newer)) == 2
    page = client.get("/api/v1/instruments/INFY/research").json()
    assert page["report"]["report"]["verdict"] == "avoid" and [e["run_date"] for e in page["earlier"]] == ["2026-01-05"]


def test_a_faulty_report_is_refused_and_a_corrected_one_replaces_it(client, start, db):
    start(Claude())
    name, x = report(request_id=request_id(db))
    deliver(db, (name, x | {"verdict": "buy now"}))
    got = label(client)
    assert not got["running"] and "did not pass the checks" in got["failed"] and got["report"] is None
    deliver(db, (name, x))
    assert label(client)["failed"] is None and label(client)["report"]


def test_a_report_on_another_company_does_not_answer_the_request(client, start, db):
    start(Claude())
    deliver(db, report("RELIANCE", request_id(db)))
    assert "another company" in label(client)["failed"] and label(client, "RELIANCE") is None


@pytest.mark.parametrize("name,content", [
    ("notes.json", b"{}"), ("2026-01-05-INFY-infy-20260105-x.json", b"not json"), ("2026-01-05-INFY-infy-20260105-x.json", b"[1]"), ("2026-01-05-INFY-infy-20260105-x.json", b"\xff\xfe"),
    ("2026-01-05-INFY-infy-20260105-x.json", b'{"prompt_version":"1","payments_to_promoter":5}'), report("NOPE", "nope-20260105-x"), report(day=(now_ist().date() + timedelta(days=3)).isoformat())])
def test_junk_leaves_nothing_behind(client, db, name, content):
    deliver(db, (name, content))
    with db() as s:
        assert not s.scalars(select(DeepReport)).all()


def test_no_report_after_90_minutes(client, start, db, monkeypatch):
    start(Claude())
    hub = FakeGitHub()
    monkeypatch.setattr(D, "RepoClient", lambda: RepoClient(httpx.MockTransport(hub)))
    D.poll()
    assert label(client)["running"]
    with db() as s:
        s.scalar(select(DeepReport)).asked_at = now_utc() - timedelta(minutes=91)
    D.poll()
    assert label(client)["failed"] == D.NO_REPORT
    name, x = report(request_id=request_id(db))
    hub.files = {f"deep/{name}": json.dumps(x).encode()}
    D.poll()  # nothing is waited for any more
    assert label(client)["report"] is None
    ctx = Context()
    research_sync.run(ctx, RepoClient(httpx.MockTransport(hub)))  # the regular check still finds it
    assert ctx.details["received"] == [name] and label(client)["report"] and label(client)["failed"] is None


def test_new_results_make_it_out_of_date(client, db):
    deliver(db, report())
    with db() as s:
        i, now = s.scalar(select(Instrument.id).where(Instrument.symbol == "INFY")), now_utc()
        add = lambda key, end, when, **k: s.add(FinancialFiling(instrument_id=i, feed="t", source_key=key, period_end=end, basis="standalone", published_at=when, status="listed", **k))
        add("a", datetime(2026, 9, 30).date(), now - timedelta(days=60))
        add("b", datetime(2026, 9, 30).date(), now + timedelta(days=1), is_revision=True)
        add("c", datetime(2026, 6, 30).date(), now + timedelta(days=1))  # an older quarter that came in late
        s.flush()
        assert not D.labels(s)[0]["report"]["outdated"]
        add("d", datetime(2026, 12, 31).date(), now + timedelta(days=30))
        s.flush()
        assert D.labels(s)[0]["report"]["outdated"]


def test_the_newest_price_is_used(client, db):
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "INFY"))
        s.add(LivePrice(instrument_id=i, price=111, quoted_at=now_utc(), fetched_at=now_utc()))
        s.flush()
        assert D.latest_price(s, i) == {"price": 111, "on_date": now_ist().date()}
        assert D.facts(s, s.get(Instrument, i), "x")["price"] == 111
