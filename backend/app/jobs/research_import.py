"""Check Claude's daily file and store it. It never touches prices or results.

An item waits for the owner only when Claude's confidence is low. A confident repo or CPI value is saved
as macro data straight away.
"""
import hashlib
import json
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy import select, update

from ..core.config import settings
from ..core.db import session_scope
from ..core.timeutil import now_ist
from ..models import Announcement, Instrument, MacroObservation, MacroSeries, ResearchAssessment, ResearchRun
from .macro import record

MAX_BYTES = 5_000_000
SETTLE_SECONDS = 5
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sourced(Strict):
    source_url: Annotated[str, Field(description="Link to the original source. Items without one are rejected.")]

    @field_validator("source_url")
    @classmethod
    def web_link(cls, v: str) -> str:
        if not v.startswith(("https://", "http://")) or any(c.isspace() for c in v) or len(v) > 2000:
            raise ValueError("source_url must be a web link")
        return v


class MacroItem(Sourced):
    topic: Text
    observation: Text
    value: Decimal | None = None
    unit: str | None = None
    observation_date: date
    interpretation: Text


class FilingItem(Sourced):
    symbol: Text
    seq_id: str | None = Field(None, description="NSE seq_id of the announcement, when known")
    category: Text
    published_at: datetime
    reported_facts: list[Text] = Field(min_length=1, max_length=20)
    interpretation: Text
    impact: Literal["positive", "negative", "neutral", "unclear"]
    materiality: Literal["high", "medium", "low"]
    confidence: float = Field(ge=0, le=1)
    needs_review: bool


class Proposal(Sourced):
    series_code: Text
    observation_date: date
    value: Decimal
    quote: Text = Field(description="Exact words from the source that state the value")
    confidence: float | None = Field(None, ge=0, le=1, description="How sure you are of the value. Without it, the owner is asked.")


class WatchItem(Strict):
    theme: Text = Field(description="The idea in a few words, not an event")
    why_it_matters: Text
    what_to_watch: Text = Field(description="The signs that would show it getting better or worse")
    outlook: Literal["tailwind", "headwind", "mixed", "unclear"]
    symbols: list[Text] = Field([], max_length=20, description="Companies most exposed, from universe.csv")


class ResearchFile(Strict):
    schema_version: Literal[1]
    run_date: date
    model: str | None = None
    prompt_version: str | None = None
    executive_summary: Text | None = Field(None, description="The day in three to five plain sentences")
    watch: list[WatchItem] = Field([], description="Themes to look out for, most important first")
    macro_summary: Text
    macro: list[MacroItem] = []
    filings: list[FilingItem] = []
    macro_proposals: list[Proposal] = []
    gaps: list[Text] = []


ITEM_TYPES = {"watch": WatchItem, "macro": MacroItem, "filings": FilingItem, "macro_proposals": Proposal}


class Rejected(Exception):
    pass


def _reason(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, x['loc'])) or 'file'}: {x['msg']}" for x in e.errors()[:5])


def check(content: bytes) -> tuple[ResearchFile, list[dict]]:
    """A broken file is rejected whole. A bad item is dropped with its reason and the rest is kept."""
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except ValueError:
        raise Rejected("The file is not valid JSON")
    if not isinstance(data, dict):
        raise Rejected("The file must contain one JSON object")
    good, dropped = {}, []
    for key, model in ITEM_TYPES.items():
        items = data.pop(key, [])
        if not isinstance(items, list):
            raise Rejected(f"{key} must be a list")
        good[key] = []
        for i, item in enumerate(items):
            try:
                good[key].append(model.model_validate(item))
            except ValidationError as e:
                dropped.append({"item": f"{key}[{i}]", "reason": _reason(e)})
    try:
        parsed = ResearchFile.model_validate(data)
    except ValidationError as e:
        raise Rejected(_reason(e))
    return parsed.model_copy(update=good), dropped


def needs_owner(confidence: float | None) -> bool:
    return confidence is None or confidence < settings().review_below_confidence


def review_state(confidence: float | None) -> dict:
    ask = needs_owner(confidence)
    return {"needs_review": ask, "review_status": "pending" if ask else "auto"}


def link_filings(s) -> int:
    """Tie assessments to announcements we collected ourselves, by document file name.

    Claude's file can arrive before the filings job has run, so this is called after both.
    NSE serves the same file from more than one domain, which is why the whole link is not compared.
    """
    waiting = s.scalars(select(ResearchAssessment).where(
        ResearchAssessment.kind == "filing", ResearchAssessment.announcement_id.is_(None))).all()
    n = 0
    for a in waiting:
        doc = a.source_url.split("?")[0].rsplit("/", 1)[-1].lower()
        found = [x.id for x in s.scalars(select(Announcement).where(
            Announcement.instrument_id == a.instrument_id, Announcement.attachment_url.is_not(None)))
            if doc and x.attachment_url.rsplit("/", 1)[-1].lower() == doc]
        if found:
            a.announcement_id = found[0]
            n += 1
    return n


def import_content(s, name: str, content: bytes) -> tuple[str, int]:
    digest = hashlib.sha256(content).hexdigest()
    if s.scalar(select(ResearchRun.id).where(ResearchRun.content_hash == digest)):
        return "duplicate", 0
    f, dropped = check(content)
    if f.run_date > now_ist().date():
        raise Rejected("run_date is in the future")
    ids = dict(s.execute(select(Instrument.symbol, Instrument.id).where(Instrument.kind == "stock")).all())
    manual = set(s.scalars(select(MacroSeries.code).where(MacroSeries.source == "manual")))
    rows = [ResearchAssessment(kind="macro", source_url=m.source_url, payload=m.model_dump(mode="json")) for m in f.macro]
    for i, x in enumerate(f.filings):
        if x.symbol not in ids:
            dropped.append({"item": f"filings {x.symbol}", "reason": "symbol is not in the universe"})
            continue
        known = s.scalar(select(Announcement).where(
            Announcement.seq_id == x.seq_id, Announcement.instrument_id == ids[x.symbol])) if x.seq_id else None
        rows.append(ResearchAssessment(
            kind="filing", instrument_id=ids[x.symbol], announcement_id=known.id if known else None,
            source_url=x.source_url, payload=x.model_dump(mode="json"), **review_state(x.confidence)))
    for p in f.macro_proposals:
        if p.series_code not in manual:
            dropped.append({"item": f"macro_proposals {p.series_code}", "reason": "series does not take proposals"})
            continue
        if s.scalar(select(MacroObservation.id).where(
                MacroObservation.series_code == p.series_code, MacroObservation.is_latest,
                MacroObservation.observation_date == p.observation_date, MacroObservation.value == p.value)):
            continue  # already stored
        if p.observation_date > f.run_date:
            dropped.append({"item": f"macro_proposals {p.series_code}", "reason": "the value is dated after the run"})
            continue
        rows.append(ResearchAssessment(kind="proposal", source_url=p.source_url, payload=p.model_dump(mode="json"),
                                       **review_state(p.confidence)))
        if not needs_owner(p.confidence):
            record(s, p.series_code, [(p.observation_date, p.value)], p.source_url)
    watch = [w.model_dump(mode="json") | {"symbols": [x for x in w.symbols if x in ids]} for w in f.watch]
    s.execute(update(ResearchRun).where(ResearchRun.run_date == f.run_date).values(superseded=True))
    run = ResearchRun(run_date=f.run_date, content_hash=digest, file_name=name, model=f.model,
                      prompt_version=f.prompt_version, macro_summary=f.macro_summary,
                      executive_summary=f.executive_summary, watch=watch, gaps=f.gaps,
                      rejected_items=dropped)
    s.add(run)
    s.flush()
    for r in rows:
        r.run_id = run.id
    s.add_all(rows)
    s.flush()
    link_filings(s)
    return "imported", len(rows)


def _move(path: Path, folder: str, note: str | None = None):
    target = settings().exchange_dir / folder / f"{path.stem}.{now_ist():%Y%m%dT%H%M%S%f}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    path.replace(target)
    if note:
        target.with_suffix(".reason.txt").write_text(note, encoding="utf-8")


def poll_inbox() -> list[tuple[str, str]]:
    out = []
    for path in sorted((settings().exchange_dir / "inbox").glob("*.json")):
        info = path.stat()
        if path.is_symlink() or time.time() - info.st_mtime < SETTLE_SECONDS:
            continue  # still being written
        try:
            if info.st_size > MAX_BYTES:
                raise Rejected("The file is larger than 5 MB")
            with session_scope() as s:
                status, _ = import_content(s, path.name, path.read_bytes())
            _move(path, "processed")
        except Rejected as e:
            status = "rejected"
            _move(path, "rejected", str(e))
        out.append((path.name, status))
    return out


if __name__ == "__main__":
    print(json.dumps(ResearchFile.model_json_schema(), indent=2))
