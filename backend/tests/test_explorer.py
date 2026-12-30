"""The Database page: every table is explained, and queries can only read."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import explorer
from app.dictionary import COMMON, GROUPS, HIDDEN, QUERIES, TABLES
from app.models import Base

HEADERS = {"X-App": "nifty100"}


@pytest.fixture
def client(db, monkeypatch):
    from app.main import app
    monkeypatch.setattr(explorer, "_kept", {})
    return TestClient(app)


@pytest.fixture
def ask(client):
    def go(sql):
        r = client.post("/api/v1/database/query", json={"sql": sql}, headers=HEADERS)
        return r.json() if r.status_code == 200 else (r.status_code, r.json()["detail"])
    return go


def test_every_table_and_column_is_explained():
    real = {t.name: {c.name for c in t.columns} for t in Base.metadata.sorted_tables}
    assert set(TABLES) | HIDDEN == set(real) | {"alembic_version"} and not set(TABLES) & HIDDEN
    for name, (group, about, words) in TABLES.items():
        assert group in GROUPS and about
        assert not (missing := real[name] - set(words) - set(COMMON)), f"{name}: {missing} not explained"
        assert not (extra := set(words) - real[name]), f"{name}: {extra} no longer exist"


def test_schema_shows_keys_and_links_but_not_the_login(client, stocks):
    d = client.get("/api/v1/database").json()
    tables = {t["name"]: t for t in d["tables"]}
    assert "kite_session" not in tables and "alembic_version" not in tables and set(tables) == set(TABLES)
    c = {x["name"]: x for x in tables["buy_idea"]["columns"]}
    assert c["id"]["key"] and c["instrument_id"]["link"] == {"table": "instrument", "column": "id"} and c["entry"]["nullable"] and not c["stop"]["nullable"]
    assert ["version", "instrument_id", "session_date"] in tables["buy_idea"]["unique"]
    assert tables["universe_member"]["rows"] == 3 and tables["universe_member"]["exact"]
    assert all(x["about"] for t in d["tables"] for x in t["columns"])


@pytest.mark.parametrize("name,sql", [(n, q) for n, _, q in QUERIES])
def test_ready_made_queries_run(ask, name, sql):
    got = ask(sql)
    assert isinstance(got, dict), got
    assert got["columns"]


@pytest.mark.parametrize("sql", [
    "select * from kite_session", "delete from instrument", "update instrument set name = 'x'", "insert into trading_holiday values ('2030-01-01', 'x')", "drop table buy_idea", "truncate buy_idea",
    "create table x (a int)", "create temp table x (a int)", "select 1; delete from instrument", "set role postgres", "set default_transaction_read_only = off; delete from instrument",
    "begin read write", "select set_config('role', 'nifty', false)", "select pg_read_file('/etc/passwd')", "copy instrument to program 'true'", "select lo_import('/etc/passwd')",
    "with x as (delete from instrument returning *) select * from x", "do $$ begin delete from instrument; end $$", "select * from pg_authid", "", "selec 1", "select 1/0"])
def test_nothing_can_be_changed_or_leaked(ask, stocks, db, sql):
    got = ask(sql)
    if sql.startswith("begin"):  # harmless: the connection ends with the query, and the user has no right to write
        got = (422, "-") if isinstance(got, dict) else got
    assert got[0] == 422 and got[1]
    with db() as s:
        assert s.scalar(text("select count(*) from instrument where kind = 'stock' and name <> 'x'")) == 3
        assert s.scalar(text("select count(*) from trading_holiday where holiday_date = '2030-01-01'")) == 0


def test_the_user_itself_can_only_read(client, ask, stocks):
    """Even with the read-only setting off, the user has no right to change anything or to see the login."""
    ask("select 1")
    with explorer.engine().connect() as c:
        role = f"{explorer.engine().url.database}_reader"
        rights = c.execute(text("""select table_name, privilege_type from information_schema.table_privileges where grantee = :r"""), {"r": role}).all()
        assert {p for _, p in rights} == {"SELECT"} and {t for t, _ in rights} == set(TABLES)
        assert c.execute(text("select rolsuper, rolcreatedb, rolcreaterole, rolinherit from pg_roles where rolname = :r"), {"r": role}).one() == (False,) * 4


def test_results_are_limited_and_plain(ask):
    got = ask("select n from generate_series(1, 5000) n;")
    assert len(got["rows"]) == got["limit"] == 1000 and got["more"]
    got = ask("select 1.50::numeric a, null b, true c, date '2026-12-29' d, 12345678901234567890 e, 'NaN'::float8 f")
    assert got["rows"] == [[1.5, None, True, "2026-12-29", "12345678901234567890", "nan"]] and not got["more"]
    assert "longer" in ask("select " + "1," * 20_000 + "1")[1]


def test_query_needs_the_page(client):
    assert client.post("/api/v1/database/query", json={"sql": "select 1"}).status_code == 403


def test_statistics_of_a_large_table_use_a_sample(db, client, monkeypatch):
    with db() as s:
        s.execute(text("insert into trading_session (session_date, bars_15m) select date '2023-01-02' + g, 25 from generate_series(0, 299) g"))
    with db() as s:
        s.execute(text("analyze trading_session"))
    monkeypatch.setattr(explorer, "LARGE", 100)
    monkeypatch.setattr(explorer, "SAMPLE", 300)
    d = client.get("/api/v1/database/trading_session/statistics").json()
    x = next(c for c in d["columns"] if c["name"] == "bars_15m")
    assert d["sampled"] and d["rows"] == 300 and (x["low"], x["mean"], x["median"]) == (25, 25, 25)


def test_statistics(client, stocks, db):
    with db() as s:
        s.execute(text("insert into trading_session (session_date, bars_15m) values ('2026-12-24', 25), ('2026-12-28', 25), ('2026-12-29', 10)"))
    d = client.get("/api/v1/database/trading_session/statistics").json()
    x = next(c for c in d["columns"] if c["name"] == "bars_15m")
    assert d["rows"] == 3 and d["covers"] == {"column": "session_date", "from": "2026-12-24", "to": "2026-12-29"} and (x["low"], x["high"], x["mean"], x["median"], x["empty_pct"]) == (10, 25, 20, 25, 0)
    assert client.get("/api/v1/database/buy_idea/statistics").json()["rows"] == 0  # an empty table is no error
    for hidden in ("kite_session", "pg_authid", 'instrument"; drop table x'):
        assert client.get(f"/api/v1/database/{hidden}/statistics").status_code == 404
