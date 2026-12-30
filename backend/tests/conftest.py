import gzip
import os
from pathlib import Path

import psycopg
import pytest

WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
# Workers inherit the variable after it was changed below, so always go back to the main database.
ADMIN_URL = os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/nifty"
TEST_DB = f"nifty_test_{WORKER}"
os.environ.update(DATABASE_URL=ADMIN_URL.rsplit("/", 1)[0] + "/" + TEST_DB,
                  APP_ENCRYPTION_KEY="A" * 43 + "=", KITE_API_KEY="key", KITE_API_SECRET="secret",
                  HISTORY_START="2023-01-01", RESEARCH_REPO="me/research", GITHUB_TOKEN="gh-token", ALLOWED_HOSTS="testserver",
                  DEEP_RESEARCH_TASK="", DEEP_RESEARCH_TOKEN="")  # a test must never start a real run

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def xbrl():
    return lambda name: gzip.decompress((FIXTURES / f"{name}.xml.gz").read_bytes())


@pytest.fixture(scope="session")
def _database():
    admin = ADMIN_URL.replace("+psycopg", "")
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f"drop database if exists {TEST_DB} with (force)")
        c.execute(f"create database {TEST_DB}")
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    yield
    from app.core.db import engine
    engine().dispose()
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f"drop database {TEST_DB} with (force)")
        c.execute(f"drop role if exists {TEST_DB}_reader")


@pytest.fixture
def db(_database, tmp_path, monkeypatch):
    """Empty tables, reference data loaded, and files under a temporary folder."""
    from sqlalchemy import text
    from app.core.config import settings
    from app.core.db import session_scope
    from app.jobs.seed import load_seed
    from app.models import Base
    monkeypatch.setattr(settings(), "raw_dir", tmp_path / "raw")
    monkeypatch.setattr(settings(), "exchange_dir", tmp_path / "exchange")
    monkeypatch.setattr(settings(), "kite_min_interval", 0.0)
    with session_scope() as s:
        s.execute(text("truncate " + ",".join(Base.metadata.tables) + " restart identity cascade"))
        load_seed(s)
    return session_scope


@pytest.fixture
def stocks(db):
    """A three-stock universe."""
    from app.jobs.universe import apply_constituents
    from app.sources.nse import Constituent
    items = [Constituent("RELIANCE", "INE002A01018", "Reliance Industries Ltd.", "Oil"),
             Constituent("INFY", "INE009A01021", "Infosys Ltd.", "IT"),
             Constituent("HDFCBANK", "INE040A01034", "HDFC Bank Ltd.", "Banks")]
    with db() as s:
        apply_constituents(s, items, "test", b"v1")
    return items
