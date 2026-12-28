from datetime import date
from decimal import Decimal

from sqlalchemy import select, update

from ..core.config import settings
from ..core.db import session_scope
from ..models import MacroObservation, MacroSeries
from ..sources import SourceError
from ..sources.fred import FredClient
from .artifacts import save_artifact


def record(s, code: str, values: list[tuple[date, Decimal]], source_url: str, release_date: date | None = None) -> int:
    """Add new or changed values. A changed value keeps the earlier one as history."""
    known = dict(s.execute(select(MacroObservation.observation_date, MacroObservation.value).where(
        MacroObservation.series_code == code, MacroObservation.is_latest)).all())
    n = 0
    for day, value in values:
        if known.get(day) == value:
            continue
        if day in known:
            s.execute(update(MacroObservation).where(
                MacroObservation.series_code == code, MacroObservation.observation_date == day,
                MacroObservation.is_latest).values(is_latest=False))
        s.add(MacroObservation(series_code=code, observation_date=day, value=value, source_url=source_url,
                               release_date=release_date))
        n += 1
    s.flush()
    return n


def run(ctx, client: FredClient | None = None):
    fred = client or FredClient()
    with session_scope() as s:
        series = s.execute(select(MacroSeries.code, MacroSeries.provider_id).where(MacroSeries.source == "fred")).all()
    failed = {}
    for code, provider_id in series:
        try:
            values, url, raw = fred.observations(provider_id, settings().history_start)
        except SourceError as e:
            failed[code] = str(e)
            continue
        with session_scope() as s:
            save_artifact(s, "fred", url, raw, ctx.run_id)
            n = record(s, code, values, url)
        ctx.step(f"{code}: {n} new values", n)
    ctx.details["failed"] = failed
    if len(failed) == len(series):
        raise SourceError("No FRED series could be loaded")
