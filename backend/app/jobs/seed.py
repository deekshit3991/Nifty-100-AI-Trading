import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..models import DataSource, Instrument, MacroObservation, MacroSeries

FILE = Path(__file__).resolve().parents[2] / "seed" / "reference.json"


def load_seed(s):
    """Safe to run on every start. Existing observations are left alone."""
    data = json.loads(FILE.read_text(encoding="utf-8"))
    for row in data["sources"]:
        s.execute(insert(DataSource).values(**row).on_conflict_do_update(index_elements=["code"], set_=row))
    for name in data["indices"]:
        s.execute(insert(Instrument).values(kind="index", symbol=name, name=name).on_conflict_do_nothing())
    for symbol, name in data["global_indices"].items():
        s.execute(insert(Instrument).values(kind="global", symbol=symbol, name=name).on_conflict_do_nothing())
    for row in data["macro_series"]:
        row.setdefault("source_url", f"https://fred.stlouisfed.org/series/{row['provider_id']}")
        s.execute(insert(MacroSeries).values(**row).on_conflict_do_update(index_elements=["code"], set_=row))
    for v in data["macro_values"]:
        d = date.fromisoformat(v["date"])
        exists = s.scalar(select(MacroObservation.id).where(
            MacroObservation.series_code == v["series"], MacroObservation.observation_date == d).limit(1))
        if not exists:
            s.add(MacroObservation(series_code=v["series"], observation_date=d, value=Decimal(v["value"]),
                                   release_date=d, source_url=v["source_url"]))
