import hashlib

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import now_ist, now_utc
from ..models import Holding, Instrument, TradingHoliday, UniverseMember, UniverseSnapshot
from ..sources.nse import Constituent, NseClient
from .artifacts import save_artifact

WIDE = "NIFTY 500"
BIAS = ("Today's Nifty 100 applied to earlier dates. Companies that left the index are missing, "
        "so results based on this list are survivorship-biased.")


def _instrument_for(s, c: Constituent, wide: bool = False) -> Instrument:
    # A rename keeps the ISIN; a face-value split keeps the symbol but changes the ISIN.
    row = (s.scalar(select(Instrument).where(Instrument.isin == c.isin))
           or s.scalar(select(Instrument).where(Instrument.kind == "stock", Instrument.symbol == c.symbol)))
    if row is None:
        row = Instrument(kind="stock", symbol=c.symbol, isin=c.isin, name=c.name, is_active=not wide)
        s.add(row)
    row.symbol, row.isin, row.name, row.industry = c.symbol, c.isin, c.name, c.industry
    if wide:
        row.in_500 = True
    else:
        row.is_active = True
    s.flush()
    return row


def apply_constituents(s, items: list[Constituent], url: str, content: bytes, index: str = "NIFTY 100") -> dict:
    """`index` NIFTY 500 marks the wider list and leaves the Nifty 100 as it is."""
    wide, digest = index == WIDE, hashlib.sha256(content).hexdigest()
    latest = s.scalar(select(UniverseSnapshot).where(UniverseSnapshot.index_name == index).order_by(UniverseSnapshot.id.desc()).limit(1))
    if latest and latest.content_hash == digest:
        latest.last_checked_at = now_utc()
        return {"changed": False, "members": len(items)}
    before = set(s.scalars(select(UniverseMember.instrument_id).where(
        UniverseMember.snapshot_id == latest.id))) if latest else set()
    rows = [_instrument_for(s, c, wide) for c in items]
    after = {r.id for r in rows}
    names = dict(s.execute(select(Instrument.id, Instrument.symbol).where(Instrument.id.in_(before | after))).all())
    added = sorted(names[i] for i in after - before) if latest else []
    removed = sorted(names[i] for i in before - after)
    snap = UniverseSnapshot(index_name=index, snapshot_date=now_ist().date(), content_hash=digest,
                            source_url=url, added=added, removed=removed, bias_note=BIAS.replace("Nifty 100", "Nifty 500") if wide else BIAS)
    s.add(snap)
    s.flush()
    s.add_all(UniverseMember(snapshot_id=snap.id, instrument_id=i) for i in after)
    s.execute(update(Instrument).where(Instrument.kind == "stock", Instrument.id.not_in(after)).values(**{"in_500" if wide else "is_active": False}))
    return {"changed": True, "members": len(after), "added": added, "removed": removed}


def members(s) -> list[Instrument]:
    """The companies of the Nifty 100."""
    latest = select(UniverseSnapshot.id).where(UniverseSnapshot.index_name == "NIFTY 100").order_by(UniverseSnapshot.id.desc()).limit(1).scalar_subquery()
    return list(s.scalars(select(Instrument).join(UniverseMember).where(
        UniverseMember.snapshot_id == latest).order_by(Instrument.symbol)))


FOLLOWED = or_(Instrument.is_active, Instrument.in_500, Instrument.id.in_(select(Holding.instrument_id)))


def wider(s) -> list[Instrument]:
    """The other companies the app follows: the rest of the Nifty 500, and any share you hold outside it."""
    return list(s.scalars(select(Instrument).where(Instrument.kind == "stock", FOLLOWED, ~Instrument.is_active).order_by(Instrument.symbol)))


def funds(s) -> list[Instrument]:
    """The funds you hold and asked to follow. They have prices only."""
    return list(s.scalars(select(Instrument).where(Instrument.kind == "fund", Instrument.id.in_(select(Holding.instrument_id))).order_by(Instrument.symbol)))


def run(ctx, client: NseClient | None = None):
    nse = client or NseClient()
    items, url, raw = nse.constituents()
    with session_scope() as s:
        save_artifact(s, "nse", url, raw, ctx.run_id)
        ctx.details.update(apply_constituents(s, items, url, raw))
    ctx.step("Constituents checked", len(items))
    items, url, raw = nse.wide()
    with session_scope() as s:
        save_artifact(s, "nse", url, raw, ctx.run_id)
        ctx.details["nifty_500"] = apply_constituents(s, items, url, raw, WIDE)
    ctx.step("Nifty 500 list checked", len(items))
    with session_scope() as s:
        for day, text in nse.holidays():
            s.execute(insert(TradingHoliday).values(holiday_date=day, description=text).on_conflict_do_nothing())
