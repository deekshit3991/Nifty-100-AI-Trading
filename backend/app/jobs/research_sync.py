"""Collect the Claude cloud tasks' files from GitHub: the daily ones into the local inbox, deep research straight into the database. Nothing is sent to GitHub."""
import logging
import re
import threading

from sqlalchemy import select

from .. import deep_research
from ..core.config import settings
from ..core.db import session_scope
from ..models import SourceArtifact
from ..sources import SourceError
from ..sources.github import RepoClient
from .artifacts import save_artifact
from .research_import import MAX_BYTES

log = logging.getLogger("research_sync")
NAME = re.compile(r"\d{4}-\d{2}-\d{2}[\w-]*\.json")
_one_at_a_time = threading.Lock()


def pull(repo: RepoClient, run_id: int | None = None) -> list[str]:
    """Copy files not seen before, oldest first. The usual inbox checks then pick them up."""
    inbox, got = settings().exchange_dir / "inbox", []
    with _one_at_a_time:
        for f in sorted(repo.listing("inbox"), key=lambda f: f["name"]):
            if not NAME.fullmatch(f["name"]):
                continue
            url = repo.blob_url(f["sha"])
            with session_scope() as s:
                if s.scalar(select(SourceArtifact.id).where(SourceArtifact.url == url).limit(1)):
                    continue
                if f["size"] > MAX_BYTES:
                    log.warning("%s is larger than 5 MB; skipped", f["name"])
                    continue
                content = repo.blob(f["sha"])
                # Recorded only if the copy below also works, so a failure is tried again.
                save_artifact(s, "claude", url, content, run_id)
                inbox.mkdir(parents=True, exist_ok=True)
                tmp = inbox / (f["name"] + ".tmp")
                tmp.write_bytes(content)
                tmp.replace(inbox / f["name"])
            got.append(f["name"])
    return got


def poll():
    """Quiet check between jobs. The research_sync job is what reports problems on the System page."""
    if not settings().research_repo:
        return
    try:
        repo = RepoClient()
        for name in pull(repo) + deep_research.collect(repo):
            log.info("received %s", name)
    except SourceError as e:
        log.warning("%s", e)


def run(ctx, repo: RepoClient | None = None):
    repo = repo or RepoClient()
    got = pull(repo, ctx.run_id) + deep_research.collect(repo, ctx.run_id)
    ctx.details["received"] = got
    ctx.step(f"{len(got)} new files" if got else "No new files", len(got))
