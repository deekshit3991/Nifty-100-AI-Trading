"""The Database page: tables, their meaning, figures about them, and read-only queries.

Queries run as a database user of their own that can only read, and cannot see the Kite login."""
import base64
import hashlib
import hmac
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache

import psycopg
from psycopg import errors, sql
from sqlalchemy import text

from .core.config import settings
from .core.db import engine, session_scope
from .dictionary import COMMON, GROUPS, HIDDEN, QUERIES, TABLES

LIMIT, SECONDS, LONGEST = 1000, 20, 20_000
COUNTED = 100_000  # rows are counted below this, and estimated above
LARGE, SAMPLE = 1_000_000, 200_000  # medians and different values of a larger table come from about this many rows
NUMBERS = ("numeric", "bigint", "integer", "smallint", "double precision", "real")
DAYS = ("date", "timestamp with time zone")


@lru_cache
def reader() -> str:
    """Make sure the read-only user exists and may read every table except the hidden ones. Returns its connection address."""
    password = base64.urlsafe_b64encode(hmac.new(settings().app_encryption_key.encode(), b"database page", hashlib.sha256).digest()).decode().rstrip("=")
    url = engine().url
    name = f"{url.database}_reader"  # users belong to the whole server, so each database, a test one too, has its own
    with psycopg.connect(url.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True) as c:
        role, base = sql.Identifier(name), sql.Identifier(url.database)
        try:
            c.execute(sql.SQL("create role {} login").format(role))
        except (errors.DuplicateObject, errors.UniqueViolation):
            pass
        c.execute(sql.SQL("alter role {} with login nosuperuser nocreatedb nocreaterole noinherit connection limit 5 password {}").format(role, sql.Literal(password)))
        for setting, value in (("default_transaction_read_only", "on"), ("statement_timeout", f"{SECONDS}s"), ("idle_in_transaction_session_timeout", "30s"), ("timezone", "Asia/Kolkata")):
            c.execute(sql.SQL("alter role {} set {} = {}").format(role, sql.Identifier(setting), sql.Literal(value)))
        c.execute(sql.SQL("revoke all on all tables in schema public from {}").format(role))
        c.execute(sql.SQL("grant connect on database {} to {}").format(base, role))
        c.execute(sql.SQL("grant usage on schema public to {}").format(role))
        for table in TABLES:
            c.execute(sql.SQL("grant select on {} to {}").format(sql.Identifier("public", table), role))
    return url.set(drivername="postgresql", username=name, password=password).render_as_string(hide_password=False)


def shown(v):
    """Numbers stay exact as text where JSON would round them."""
    if isinstance(v, Decimal):
        return float(v) if v.is_finite() and abs(v) < 1e15 else str(v)
    if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2 ** 53:
        return str(v)
    if isinstance(v, float) and v != v or v in (float("inf"), float("-inf")):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, (bytes, memoryview, timedelta)):
        return str(v)
    return v if isinstance(v, (str, int, float, bool, list, dict, type(None))) else str(v)


class QueryError(Exception):
    pass


def query(statement: str) -> dict:
    """Run one statement and return at most LIMIT rows."""
    statement = statement.strip().rstrip(";").strip()
    if not statement:
        raise QueryError("Write a query first")
    if len(statement) > LONGEST:
        raise QueryError(f"The query is longer than {LONGEST:,} characters")
    began, rows, more = time.monotonic(), [], False
    try:
        with psycopg.connect(reader(), autocommit=True, connect_timeout=5) as c, c.cursor() as cur:
            # Row by row, so a query on millions of rows stops at the limit. This way of sending also allows one statement only.
            for row in cur.stream(statement):
                if len(rows) == LIMIT:
                    more = True
                    break
                rows.append([shown(v) for v in row])
            columns = [d.name for d in cur.description or ()]
            if not columns:  # with no rows, the names have to be asked for
                c.pgconn.prepare(b"names", statement.encode())
                d = c.pgconn.describe_prepared(b"names")
                columns = [d.fname(i).decode() for i in range(d.nfields)]
    except errors.QueryCanceled:
        raise QueryError(f"Stopped after {SECONDS} seconds. Narrow it down, for example with a date or one company")
    except (errors.InsufficientPrivilege, errors.ReadOnlySqlTransaction):
        raise QueryError("This page can only read, and the Kite login table is closed to it")
    except psycopg.Error as e:
        said = e.diag.message_primary or str(e).splitlines()[0]
        at = f" (near character {e.diag.statement_position})" if e.diag.statement_position else ""
        raise QueryError(said + at + (f". {e.diag.message_hint}" if e.diag.message_hint else ""))
    return {"columns": columns, "rows": rows, "more": more, "limit": LIMIT, "seconds": round(time.monotonic() - began, 2)}


def schema(s) -> dict:
    """Every table with its columns, keys and meaning, read from the database itself."""
    columns = s.execute(text("""select table_name, column_name, data_type, is_nullable = 'YES' nullable, column_default, character_maximum_length length, numeric_precision p, numeric_scale scale
        from information_schema.columns where table_schema = 'public' order by table_name, ordinal_position""")).all()
    keys, unique, links = {}, {}, {}
    for t, kind, cols, other, others in s.execute(text("""select c.conrelid::regclass::text, c.contype::text,
            (select array_agg(a.attname::text order by k.n) from unnest(c.conkey) with ordinality k(num, n) join pg_attribute a on a.attrelid = c.conrelid and a.attnum = k.num),
            c.confrelid::regclass::text, (select array_agg(a.attname::text order by k.n) from unnest(c.confkey) with ordinality k(num, n) join pg_attribute a on a.attrelid = c.confrelid and a.attnum = k.num)
            from pg_constraint c where c.connamespace = 'public'::regnamespace and c.contype in ('p', 'u', 'f')""")):
        if kind == "p":
            keys[t] = cols
        elif kind == "u":
            unique.setdefault(t, []).append(cols)
        else:
            links.setdefault(t, {})[cols[0]] = {"table": other, "column": others[0]}
    counts = dict(s.execute(text("select relname, reltuples::bigint from pg_class where relkind = 'r' and relnamespace = 'public'::regnamespace")).all())
    small = [t for t, n in counts.items() if n < COUNTED and t in TABLES and t not in HIDDEN]  # the estimate is -1 for a table that was never analysed
    counts |= dict(zip(small, s.execute(text("select " + ", ".join(f'(select count(*) from "{t}")' for t in small))).one())) if small else {}
    out = {}
    for name, column, kind, nullable, default, length, p, scale in columns:
        if name in HIDDEN or name not in TABLES:
            continue
        group, about, words = TABLES[name]
        t = out.setdefault(name, {"name": name, "group": group, "about": about, "rows": counts.get(name, 0), "exact": name in small, "unique": unique.get(name, []), "columns": []})
        kind = {"character varying": f"text, up to {length}", "timestamp with time zone": "date and time", "bigint": "whole number", "integer": "whole number", "smallint": "whole number", "boolean": "yes or no", "jsonb": "structured (JSON)",
                "numeric": f"number, {scale} decimals" if scale else "number"}.get(kind, kind)
        t["columns"].append({"name": column, "type": kind, "nullable": nullable, "key": column in keys.get(name, []), "link": links.get(name, {}).get(column), "default": bool(default),
                             "about": words.get(column) or COMMON.get(column, "")})
    return {"groups": GROUPS, "tables": sorted(out.values(), key=lambda t: (GROUPS.index(t["group"]), list(TABLES).index(t["name"]))),
            "queries": [{"name": n, "about": a, "sql": q} for n, a, q in QUERIES], "limit": LIMIT, "seconds": SECONDS}


_kept: dict[str, tuple[float, dict]] = {}


def statistics(name: str) -> dict:
    """Rows, gaps, range, mean and median of every column. An answer is kept for ten minutes."""
    if name in _kept and time.monotonic() - _kept[name][0] < 600:
        return _kept[name][1]
    with session_scope() as s:
        s.execute(text("set local statement_timeout = '60s'"))
        s.execute(text("set transaction read only"))
        columns = s.execute(text("select column_name, data_type from information_schema.columns where table_schema = 'public' and table_name = :t order by ordinal_position"), {"t": name}).all()
        quote = lambda x: '"' + x.replace('"', '""') + '"'
        size = s.scalar(text("select reltuples::bigint from pg_class where oid = to_regclass(:t)"), {"t": f"public.{quote(name)}"}) or 0
        plan = []
        for column, kind in columns:
            c, asks = quote(column), {"filled": f"count({quote(column)})"}
            if kind in NUMBERS:
                asks |= {"low": f"min({c})", "high": f"max({c})"}
                if column != "id" and not column.endswith("_id"):
                    asks |= {"mean": f"avg({c})", "median": f"percentile_cont(0.5) within group (order by {c}::float8)"}
            elif kind in DAYS:
                asks |= {"low": f"min({c})", "high": f"max({c})"}
            elif kind == "boolean":
                asks |= {"mean": f"avg({c}::int)"}
            elif kind in ("character varying", "text") and column not in ("note", "message", "summary", "url", "source_url"):
                asks |= {"different": f"count(distinct {c})"}
            plan.append((column, kind, asks))
        slow = [(c, k, sql) for c, _, asks in plan for k, sql in asks.items() if size > LARGE and k in ("median", "different")]  # these sort every row
        quick = [(c, k, sql) for c, _, asks in plan for k, sql in asks.items() if (c, k, sql) not in slow]
        read = lambda asks, rest="": [shown(v) for v in s.execute(text(f"select {', '.join(['count(*)', *(sql for _, _, sql in asks)])} from {quote(name)}{rest}")).one()]
        total, *got = read(quick)
        found = {(c, k): v for (c, k, _), v in zip(quick, got)}
        if slow:
            found |= {(c, k): v for (c, k, _), v in zip(slow, read(slow, f" tablesample system ({100 * SAMPLE / size:.4f})")[1:])}
    out = []
    for column, kind, asks in plan:
        x = {k: found[column, k] for k in asks}
        out.append({"name": column, "kind": "number" if kind in NUMBERS else "day" if kind == "date" else "time" if kind in DAYS else "yes or no" if kind == "boolean" else "text" if "char" in kind or kind == "text" else "structured",
                    "empty_pct": 100 * (1 - x.pop("filled") / total) if total else None, **x})
    # The day that says most about what the table covers
    order = ("session_date", "signal_date", "deal_date", "period_end", "ex_date", "observation_date", "published_at", "run_date", "started_at", "created_at", "retrieved_at", "first_seen_at")
    covers = next((c for want in order for c in out if c["name"] == want and c.get("low")), None)
    done = {"table": name, "rows": total, "sampled": bool(slow), "columns": out, "covers": covers and {"column": covers["name"], "from": covers["low"], "to": covers["high"]}}
    _kept[name] = time.monotonic(), done
    return done
