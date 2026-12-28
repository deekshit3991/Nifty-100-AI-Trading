"""Job registry. A lane runs one job at a time, so each site sees one request stream."""
import threading
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import IngestionRun, Job


class Stopped(Exception):
    """The worker is shutting down; the job goes back in the queue."""


@dataclass
class Context:
    run_id: int | None = None
    stop: threading.Event = field(default_factory=threading.Event)
    rows: int = 0
    details: dict = field(default_factory=dict)

    def step(self, text: str, rows: int = 0):
        """Record progress, and stop here if the worker is shutting down."""
        self.rows += rows
        if self.run_id:
            with session_scope() as s:
                s.execute(update(IngestionRun).where(IngestionRun.id == self.run_id).values(
                    progress=text[:300], rows_written=self.rows, heartbeat_at=now_utc()))
        if self.stop.is_set():
            raise Stopped()


# name -> (lane, "module:function")
JOBS = {
    "universe": ("nse", "universe:run"),
    "filings": ("nse", "filings:run"),
    "corporate_actions": ("nse", "corporate_actions:run"),
    "results": ("nse", "results:run"),
    "notices": ("nse", "notices:run"),
    "shareholding": ("nse", "shareholding:run"),
    "prices": ("kite", "prices:run"),
    "quotes": ("kite", "quotes:run"),
    "derivatives": ("kite", "derivatives:run"),
    "macro": ("general", "macro:run"),
    "research_sync": ("general", "research_sync:run"),
    "quality": ("general", "quality_job:run"),
    "regime": ("general", "regime:run"),
    "screen": ("general", "screen:run"),
    "strategy": ("general", "strategy:run"),
    "study": ("general", "study:run"),
    "paper": ("general", "paper:run"),
}
LANES = ("nse", "kite", "general")


def enqueue(s, name: str, trigger: str = "manual", params: dict | None = None,
            run_after: datetime | None = None) -> int | None:
    """Add a job. Returns None if the same job is already waiting or running."""
    values = {"name": name, "lane": JOBS[name][0], "trigger": trigger, "params": params or {}}
    if run_after:
        values["run_after"] = run_after
    return s.scalar(insert(Job).values(**values).on_conflict_do_nothing().returning(Job.id))


def last_success(s, name: str) -> datetime | None:
    return s.scalar(select(IngestionRun.started_at).where(
        IngestionRun.name == name, IngestionRun.status == "succeeded").order_by(IngestionRun.id.desc()).limit(1))
