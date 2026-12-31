from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric,
                        SmallInteger, String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TS = DateTime(timezone=True)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: TS, dict: JSONB, list: JSONB, Decimal: Numeric}


def pk():
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


def created():
    return mapped_column(TS, server_default=func.now())


# ---------- operations ----------
class DataSource(Base):
    __tablename__ = "data_source"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    terms_note: Mapped[str] = mapped_column(Text)
    storage_status: Mapped[str] = mapped_column(String(30))


class Job(Base):
    __tablename__ = "job"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(50))
    lane: Mapped[str] = mapped_column(String(20))
    params: Mapped[dict] = mapped_column(server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(String(20), server_default="queued")
    trigger: Mapped[str] = mapped_column(String(20), server_default="manual")
    run_after: Mapped[datetime] = created()
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        Index("ix_job_claim", "lane", "status", "run_after"),
        # One waiting or running copy of a job at a time.
        Index("uq_job_active", "name", unique=True, postgresql_where=text("status in ('queued','running')")),
    )


class IngestionRun(Base):
    __tablename__ = "ingestion_run"
    id: Mapped[int] = pk()
    job_id: Mapped[int | None] = mapped_column(ForeignKey("job.id"), index=True)
    name: Mapped[str] = mapped_column(String(50), index=True)
    started_at: Mapped[datetime] = created()
    heartbeat_at: Mapped[datetime] = created()
    finished_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(20), server_default="running")
    rows_written: Mapped[int] = mapped_column(server_default="0")
    progress: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict | None]
    error: Mapped[str | None] = mapped_column(Text)


class SourceArtifact(Base):
    __tablename__ = "source_artifact"
    id: Mapped[int] = pk()
    source: Mapped[str] = mapped_column(ForeignKey("data_source.code"))
    url: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(Text)
    size: Mapped[int]
    retrieved_at: Mapped[datetime] = created()
    run_id: Mapped[int | None] = mapped_column(ForeignKey("ingestion_run.id"))
    __table_args__ = (UniqueConstraint("url", "content_hash"),)


class DataQualityIssue(Base):
    __tablename__ = "data_quality_issue"
    id: Mapped[int] = pk()
    check_name: Mapped[str] = mapped_column(String(50), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instrument.id"))
    on_date: Mapped[date | None]
    message: Mapped[str] = mapped_column(Text)
    found_at: Mapped[datetime] = created()


class KiteSession(Base):
    __tablename__ = "kite_session"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_encrypted: Mapped[str | None] = mapped_column(Text)
    login_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    pending_state: Mapped[str | None] = mapped_column(String(64))
    pending_until: Mapped[datetime | None]


# ---------- reference ----------
class Instrument(Base):
    __tablename__ = "instrument"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # stock | index | global | fund
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    isin: Mapped[str | None] = mapped_column(String(12), unique=True)
    name: Mapped[str] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")  # in the Nifty 100
    in_500: Mapped[bool] = mapped_column(Boolean, server_default="false")  # in the Nifty 500
    __table_args__ = (UniqueConstraint("kind", "symbol"),)


class InstrumentMapping(Base):
    __tablename__ = "instrument_mapping"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"))
    provider: Mapped[str] = mapped_column(String(20))
    provider_symbol: Mapped[str] = mapped_column(String(60))
    provider_token: Mapped[str] = mapped_column(String(30))
    valid_from: Mapped[date]
    valid_to: Mapped[date | None]
    __table_args__ = (Index("uq_mapping_current", "instrument_id", "provider", unique=True,
                            postgresql_where=text("valid_to is null")),)


class UniverseSnapshot(Base):
    __tablename__ = "universe_snapshot"
    id: Mapped[int] = pk()
    index_name: Mapped[str] = mapped_column(String(40))
    snapshot_date: Mapped[date]
    content_hash: Mapped[str] = mapped_column(String(64))
    source_url: Mapped[str] = mapped_column(Text)
    added: Mapped[list | None]
    removed: Mapped[list | None]
    bias_note: Mapped[str] = mapped_column(Text)
    last_checked_at: Mapped[datetime] = created()
    created_at: Mapped[datetime] = created()


class UniverseMember(Base):
    __tablename__ = "universe_member"
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("universe_snapshot.id"), primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)


class TradingSession(Base):
    """Past sessions come from actual Nifty 50 bars, so special sessions are included."""
    __tablename__ = "trading_session"
    session_date: Mapped[date] = mapped_column(primary_key=True)
    bars_15m: Mapped[int | None]


class TradingHoliday(Base):
    __tablename__ = "trading_holiday"
    holiday_date: Mapped[date] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(Text)


# ---------- prices ----------
class MarketBar(Base):
    __tablename__ = "market_bar"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    interval: Mapped[str] = mapped_column(String(10), primary_key=True)  # day | 15minute
    ts: Mapped[datetime] = mapped_column(TS, primary_key=True)
    session_date: Mapped[date]
    open: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    high: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    low: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    close: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    volume: Mapped[int] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(20))  # kite | kite_provisional (official close not out yet)
    run_id: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (Index("ix_bar_session", "interval", "session_date"),)


class PriceSeries(Base):
    """How far each series is loaded. Updated in the same transaction as its bars."""
    __tablename__ = "price_series"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    interval: Mapped[str] = mapped_column(String(10), primary_key=True)
    loaded_from: Mapped[date]
    loaded_to: Mapped[date]
    updated_at: Mapped[datetime] = created()


class PriceRevision(Base):
    __tablename__ = "price_revision"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"))
    kind: Mapped[str] = mapped_column(String(20))  # rebased | corrected
    ratio: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    details: Mapped[dict | None]
    detected_at: Mapped[datetime] = created()


class PriceFlag(Base):
    """Bars that need care. Rebuilt by every quality check; the bars themselves are never changed."""
    __tablename__ = "price_flag"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    interval: Mapped[str] = mapped_column(String(10), primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)  # demerger | bad_bar
    session_date: Mapped[date]
    note: Mapped[str] = mapped_column(Text)


class QuoteSnapshot(Base):
    __tablename__ = "quote_snapshot"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    captured_at: Mapped[datetime] = mapped_column(TS, primary_key=True)
    quoted_at: Mapped[datetime]
    last_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    average_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    volume: Mapped[int | None] = mapped_column(BigInteger)
    best_bid: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    best_ask: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    spread_bps: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    buy_quantity: Mapped[int | None] = mapped_column(BigInteger)
    sell_quantity: Mapped[int | None] = mapped_column(BigInteger)
    lower_circuit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    upper_circuit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    depth: Mapped[dict | None]
    run_id: Mapped[int | None] = mapped_column(BigInteger)


# ---------- futures and options ----------
class FutureBar(Base):
    """Daily futures history by position: 1 is the contract nearest expiry on that day. Open interest is as Kite
    supplies it, so days before a split or bonus are in old shares; app/derivatives.py converts them."""
    __tablename__ = "future_bar"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    session_date: Mapped[date] = mapped_column(primary_key=True)
    close: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    volume: Mapped[int] = mapped_column(BigInteger)
    oi: Mapped[int] = mapped_column(BigInteger)
    run_id: Mapped[int | None] = mapped_column(BigInteger)


class OptionSummary(Base):
    """End of day, one row per expiry. Totals cover every strike."""
    __tablename__ = "option_summary"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    session_date: Mapped[date] = mapped_column(primary_key=True)
    expiry: Mapped[date] = mapped_column(primary_key=True)
    captured_at: Mapped[datetime]
    spot: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    future_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    call_oi: Mapped[int] = mapped_column(BigInteger)
    put_oi: Mapped[int] = mapped_column(BigInteger)
    call_volume: Mapped[int] = mapped_column(BigInteger)
    put_volume: Mapped[int] = mapped_column(BigInteger)
    implied_volatility: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))  # at the futures price; 0.2 is 20% a year
    top_call_strike: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))  # the strike with the most open interest
    top_put_strike: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    run_id: Mapped[int | None] = mapped_column(BigInteger)


class OptionStrike(Base):
    """End of day, only strikes near the price: within 15% for stocks and 10% for indices."""
    __tablename__ = "option_strike"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    session_date: Mapped[date] = mapped_column(primary_key=True)
    expiry: Mapped[date] = mapped_column(primary_key=True)
    strike: Mapped[Decimal] = mapped_column(Numeric(14, 4), primary_key=True)
    call_oi: Mapped[int | None] = mapped_column(BigInteger)
    call_volume: Mapped[int | None] = mapped_column(BigInteger)
    call_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    call_iv: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    put_oi: Mapped[int | None] = mapped_column(BigInteger)
    put_volume: Mapped[int | None] = mapped_column(BigInteger)
    put_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    put_iv: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))


# ---------- events ----------
class CorporateAction(Base):
    __tablename__ = "corporate_action"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), index=True)
    ex_date: Mapped[date]
    record_date: Mapped[date | None]
    subject: Mapped[str] = mapped_column(Text)
    action_types: Mapped[list]
    price_factor: Mapped[Decimal | None] = mapped_column(Numeric(18, 10))
    cash_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    published_at: Mapped[datetime | None]
    first_seen_at: Mapped[datetime] = created()
    source_url: Mapped[str] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("instrument_id", "ex_date", "subject"),)


class Announcement(Base):
    __tablename__ = "announcement"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), index=True)
    seq_id: Mapped[str] = mapped_column(String(30), unique=True)
    category: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    attachment_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(TS, index=True)
    first_seen_at: Mapped[datetime] = created()


# ---------- results ----------
class FinancialFiling(Base):
    __tablename__ = "financial_filing"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), index=True)
    feed: Mapped[str] = mapped_column(String(20))  # legacy | insurance | integrated
    source_key: Mapped[str] = mapped_column(Text)
    period_end: Mapped[date]
    basis: Mapped[str] = mapped_column(String(15))  # standalone | consolidated
    is_revision: Mapped[bool] = mapped_column(Boolean, server_default="false")
    published_at: Mapped[datetime]
    xbrl_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), server_default="listed")  # listed|parsed|no_xbrl|failed
    error: Mapped[str | None] = mapped_column(Text)
    template: Mapped[str | None] = mapped_column(String(15))
    raw_facts: Mapped[dict | None]
    first_seen_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("feed", "source_key"),)


class ResultFlag(Base):
    """Results that contradict themselves. Rebuilt by every quality check; the figures stay as filed."""
    __tablename__ = "result_flag"
    filing_id: Mapped[int] = mapped_column(ForeignKey("financial_filing.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)  # profit_split | year_to_date | scale
    period_type: Mapped[str] = mapped_column(String(10), primary_key=True)  # quarter | ytd | all
    note: Mapped[str] = mapped_column(Text)


class FinancialFact(Base):
    __tablename__ = "financial_fact"
    id: Mapped[int] = pk()
    filing_id: Mapped[int] = mapped_column(ForeignKey("financial_filing.id", ondelete="CASCADE"))
    metric: Mapped[str] = mapped_column(String(40))
    period_type: Mapped[str] = mapped_column(String(10))  # quarter | ytd | instant
    period_start: Mapped[date | None]
    period_end: Mapped[date]
    value: Mapped[Decimal] = mapped_column(Numeric(24, 4))
    unit: Mapped[str] = mapped_column(String(15))
    source_tag: Mapped[str] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("filing_id", "metric", "period_type"),)


# ---------- macro ----------
class MacroSeries(Base):
    __tablename__ = "macro_series"
    code: Mapped[str] = mapped_column(String(30), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(30))
    frequency: Mapped[str] = mapped_column(String(15))
    source: Mapped[str] = mapped_column(ForeignKey("data_source.code"))
    provider_id: Mapped[str | None] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(Text)
    stale_after_days: Mapped[int]


class MacroObservation(Base):
    """A changed value adds a row, so earlier values stay visible."""
    __tablename__ = "macro_observation"
    id: Mapped[int] = pk()
    series_code: Mapped[str] = mapped_column(ForeignKey("macro_series.code"))
    observation_date: Mapped[date]
    value: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    release_date: Mapped[date | None]
    source_url: Mapped[str] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = created()
    is_latest: Mapped[bool] = mapped_column(Boolean, server_default="true")
    __table_args__ = (Index("uq_macro_latest", "series_code", "observation_date", unique=True,
                            postgresql_where=text("is_latest")),)


# ---------- market regime ----------
class RegimeScore(Base):
    """One row per session and method version. The published columns keep what was first shown, before any correction."""
    __tablename__ = "regime_score"
    session_date: Mapped[date] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(10), primary_key=True)
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    regime: Mapped[str] = mapped_column(String(10))  # GREEN | AMBER | RED | UNKNOWN
    components: Mapped[dict]
    computed_at: Mapped[datetime]
    published_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    published_regime: Mapped[str | None] = mapped_column(String(10))
    published_at: Mapped[datetime | None]
    run_id: Mapped[int | None] = mapped_column(BigInteger)


# ---------- stock screen ----------
class Shareholding(Base):
    """Who owns the company, from the quarterly shareholding files. Percentages run from 0 to 100."""
    __tablename__ = "shareholding"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), index=True)
    source_url: Mapped[str] = mapped_column(Text, unique=True)
    period_end: Mapped[date]
    published_at: Mapped[datetime]
    is_revision: Mapped[bool] = mapped_column(Boolean, server_default="false")
    promoter_pct: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    pledged_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))  # of the promoters' own shares
    foreign_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    domestic_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    mutual_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))  # mutual funds, part of domestic_pct
    status: Mapped[str] = mapped_column(String(10), server_default="listed")  # listed | parsed | failed
    error: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = created()


class ExchangeNotice(Base):
    """A coming results date, or a surveillance listing. It is in force if the latest check still saw it."""
    __tablename__ = "exchange_notice"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(15), primary_key=True)  # results | surveillance
    on_date: Mapped[date] = mapped_column(primary_key=True)
    note: Mapped[str] = mapped_column(Text, primary_key=True)
    first_seen_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]


class StockScore(Base):
    """One row per session, stock and method version. `detail` is kept from the day scores go live."""
    __tablename__ = "stock_score"
    session_date: Mapped[date] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    version: Mapped[str] = mapped_column(String(10), primary_key=True)
    quality: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    valuation: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    parts: Mapped[dict]
    detail: Mapped[dict | None]
    computed_at: Mapped[datetime]
    published_quality: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    published_valuation: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    published_at: Mapped[datetime | None]
    run_id: Mapped[int | None] = mapped_column(BigInteger)


class LargeDeal(Base):
    """Bulk deals (one client trading over 0.5% of a company's shares in a day) and block deals, as NSE lists them."""
    __tablename__ = "large_deal"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"))
    kind: Mapped[str] = mapped_column(String(5))  # bulk | block
    deal_date: Mapped[date]
    client: Mapped[str] = mapped_column(Text)
    side: Mapped[str] = mapped_column(String(4))  # BUY | SELL
    quantity: Mapped[int] = mapped_column(BigInteger)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    copy: Mapped[int] = mapped_column(SmallInteger)  # counts identical lines of one day
    institution: Mapped[bool] = mapped_column(Boolean)  # judged from the client's name
    first_seen_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("instrument_id", "kind", "deal_date", "client", "side", "quantity", "price", "copy"),)


# ---------- buy list ----------
class WideScore(Base):
    """The scores of screen.py with the Nifty 500 as peers. Only the buy list uses them."""
    __tablename__ = "wide_score"
    session_date: Mapped[date] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    version: Mapped[str] = mapped_column(String(10), primary_key=True)
    quality: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    valuation: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    parts: Mapped[dict]
    detail: Mapped[dict | None]
    computed_at: Mapped[datetime]
    run_id: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (Index("ix_wide_score_stock", "instrument_id", "session_date"),)


class BuyDay(Base):
    """One day's list. A day given at 15:00 is never worked out again."""
    __tablename__ = "buy_day"
    session_date: Mapped[date] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(10), primary_key=True)
    live: Mapped[bool] = mapped_column(Boolean)
    decided_at: Mapped[datetime]
    companies: Mapped[int]
    background: Mapped[dict]  # market score and research of the day
    near: Mapped[list]  # good and cheap, but not at support yet
    run_id: Mapped[int | None] = mapped_column(BigInteger)


class BuyIdea(Base):
    """One company recommended on one day, the argument for it, and what a stop and target of 10% would have made of it."""
    __tablename__ = "buy_idea"
    id: Mapped[int] = pk()
    version: Mapped[str] = mapped_column(String(10))
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), index=True)
    sector_id: Mapped[int | None] = mapped_column(ForeignKey("instrument.id"))
    session_date: Mapped[date]
    live: Mapped[bool] = mapped_column(Boolean)
    given_at: Mapped[datetime]
    price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    stop: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    target: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    quality: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    valuation: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    base: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    research: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    conviction: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    index_ok: Mapped[bool] = mapped_column(Boolean)
    reasons: Mapped[dict]
    facts: Mapped[dict]
    counted: Mapped[bool | None] = mapped_column(Boolean)
    entry: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    skipped_at: Mapped[datetime | None]
    exit_date: Mapped[date | None]
    exit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    exit_kind: Mapped[str | None] = mapped_column(String(10))
    sessions: Mapped[int | None] = mapped_column(SmallInteger)
    result_pct: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    updated_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("version", "instrument_id", "session_date"), Index("ix_buy_idea_day", "session_date"))


class BuyOrder(Base):
    """A purchase the owner approved, with pretend money. The owner alone decides when it is sold. Nothing is sent to a broker."""
    __tablename__ = "buy_order"
    id: Mapped[int] = pk()
    idea_id: Mapped[int] = mapped_column(ForeignKey("buy_idea.id"))
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"))
    quantity: Mapped[int]
    status: Mapped[str] = mapped_column(String(10))  # waiting (for a price) | held | selling (waiting for a price) | sold | cancelled
    approved_at: Mapped[datetime]
    bought_at: Mapped[datetime | None]
    entry: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    stop: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    target: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    sell_asked_at: Mapped[datetime | None]
    sold_at: Mapped[datetime | None]
    exit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    costs: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    dividends: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    profit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    result_pct: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    last_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    last_date: Mapped[date | None]
    touched: Mapped[str | None] = mapped_column(String(10))  # stop or target, whichever came first
    touched_on: Mapped[date | None]
    touched_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = created()
    __table_args__ = (Index("uq_buy_order_open", "instrument_id", unique=True, postgresql_where=text("status in ('waiting','held','selling')")),)


class LivePrice(Base):
    """The latest price of a company, renewed once a minute while the market is open. No history."""
    __tablename__ = "live_price"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), primary_key=True)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    low: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    high: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    previous_close: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    quoted_at: Mapped[datetime]
    fetched_at: Mapped[datetime]


# ---------- your own view ----------
class StockView(Base):
    """Why you did not buy a company: a lower price you wait for, or that you are not interested. One open view per company; earlier ones are kept."""
    __tablename__ = "stock_view"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"))
    kind: Mapped[str] = mapped_column(String(10))  # wait | no
    level: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))  # in the shares of the day it was made
    reasons: Mapped[list]
    note: Mapped[str] = mapped_column(Text)
    made_at: Mapped[datetime]
    price_then: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    reached_at: Mapped[datetime | None]
    reached_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    ended_at: Mapped[datetime | None]
    ended_how: Mapped[str | None] = mapped_column(String(10))  # changed | removed | bought
    __table_args__ = (Index("ix_stock_view_stock", "instrument_id", "made_at"), Index("uq_stock_view_open", "instrument_id", unique=True, postgresql_where=text("ended_at is null")))


# ---------- your own shares ----------
class Holding(Base):
    """The company shares in your Kite account, and the funds the app follows, as last read. Each read replaces them all."""
    __tablename__ = "holding"
    isin: Mapped[str] = mapped_column(String(12), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40))  # as Kite shows it
    exchange: Mapped[str] = mapped_column(String(10))  # whose price Kite shows; the app always uses NSE's
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instrument.id"))  # empty for a share that is not on NSE
    quantity: Mapped[int]
    average_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    last_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    previous_close: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    read_at: Mapped[datetime]


# ---------- deep research ----------
class DeepReport(Base):
    """One deep research on one company: asked for on its page, written by a Claude cloud task. The verdict is a label and steers nothing."""
    __tablename__ = "deep_report"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"))
    request_id: Mapped[str] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(String(10))  # starting | running | done | failed
    asked_at: Mapped[datetime]
    sent: Mapped[dict | None]  # what the run was told
    run_url: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    run_date: Mapped[date | None]
    verdict: Mapped[str | None] = mapped_column(String(25))
    headline: Mapped[str | None] = mapped_column(Text)
    report: Mapped[dict | None]
    __table_args__ = (Index("ix_deep_report_stock", "instrument_id", "asked_at"),
                      Index("uq_deep_report_active", "instrument_id", unique=True, postgresql_where=text("status in ('starting','running')")))


class BusinessText(Base):
    """What a company does, how it earns, what protects it and who it competes with, written by a Claude cloud task. The figures beside it come from the filings."""
    __tablename__ = "business_text"
    id: Mapped[int] = pk()
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"))
    request_id: Mapped[str] = mapped_column(String(40))  # one run can write about several companies
    status: Mapped[str] = mapped_column(String(10))  # starting | running | done | failed
    by_itself: Mapped[bool] = mapped_column(Boolean)  # started by the app, not by a button
    asked_at: Mapped[datetime]
    run_url: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    written_on: Mapped[date | None]
    body: Mapped[dict | None]
    __table_args__ = (UniqueConstraint("request_id", "instrument_id"), Index("ix_business_text_stock", "instrument_id", "asked_at"),
                      Index("uq_business_text_active", "instrument_id", unique=True, postgresql_where=text("status in ('starting','running')")))


# ---------- Claude research (staging only) ----------
class ResearchRun(Base):
    __tablename__ = "research_run"
    id: Mapped[int] = pk()
    run_date: Mapped[date] = mapped_column(index=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    file_name: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    macro_summary: Mapped[str | None] = mapped_column(Text)
    executive_summary: Mapped[str | None] = mapped_column(Text)
    watch: Mapped[list | None]
    gaps: Mapped[list | None]
    rejected_items: Mapped[list | None]
    superseded: Mapped[bool] = mapped_column(Boolean, server_default="false")
    imported_at: Mapped[datetime] = created()


class ResearchAssessment(Base):
    __tablename__ = "research_assessment"
    id: Mapped[int] = pk()
    run_id: Mapped[int] = mapped_column(ForeignKey("research_run.id"), index=True)
    kind: Mapped[str] = mapped_column(String(15))  # filing | macro | proposal
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instrument.id"))
    announcement_id: Mapped[int | None] = mapped_column(ForeignKey("announcement.id"))
    source_url: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict]
    needs_review: Mapped[bool] = mapped_column(Boolean, server_default="false")
    review_status: Mapped[str] = mapped_column(String(15), server_default="pending")
    reviewed_at: Mapped[datetime | None]
