import hashlib
import json
import os
import time
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.jobs import Context, research_import, research_sync
from app.models import ResearchRun, SourceArtifact
from app.sources import SourceBlocked, SourceError
from app.sources.github import RepoClient


def sha(c):
    return hashlib.sha1(c).hexdigest()


class FakeGitHub:
    def __init__(self):
        self.files, self.downloads, self.fail, self.exists, self.auth = {}, 0, None, True, None

    def __call__(self, req):
        assert req.method == "GET"  # the app never writes to the repo
        self.auth = req.headers.get("authorization")
        if self.fail:
            return httpx.Response(self.fail)
        path = req.url.path.removeprefix("/repos/me/research")
        if path == "":
            return httpx.Response(200 if self.exists else 404, json={})
        if path.startswith("/git/blobs/"):
            self.downloads += 1
            return httpx.Response(200, content=next(c for c in self.files.values() if sha(c) == path[11:]))
        inside = [{"type": "file", "name": p.split("/")[-1], "sha": sha(c), "size": len(c)}
                  for p, c in self.files.items() if "/contents/" + p.rsplit("/", 1)[0] == path]
        return httpx.Response(200, json=inside) if inside else httpx.Response(404)


@pytest.fixture
def hub():
    return FakeGitHub()


def sync(hub):
    ctx = Context()
    research_sync.run(ctx, RepoClient(httpx.MockTransport(hub)))
    return ctx.details["received"]


def day_file(day, summary="Calm."):
    return json.dumps({"schema_version": 1, "run_date": day, "macro_summary": summary}).encode()


def test_several_days_are_collected_after_the_pc_was_off(db, stocks, hub):
    hub.files = {"inbox/2026-01-07.json": day_file("2026-01-07"), "inbox/2026-01-05.json": day_file("2026-01-05"),
                 "inbox/2026-01-06.json": day_file("2026-01-06"), "inbox/notes.txt": b"x", "inbox/evil.json": b"{}"}
    names = [f"2026-01-0{n}.json" for n in (5, 6, 7)]
    assert sync(hub) == names
    assert sync(hub) == [] and hub.downloads == 3
    inbox = settings().exchange_dir / "inbox"
    assert sorted(p.name for p in inbox.iterdir()) == names
    for p in inbox.iterdir():
        os.utime(p, (time.time() - 60,) * 2)
    assert research_import.poll_inbox() == [(n, "imported") for n in names]
    # A corrected file for a day is a new version.
    hub.files["inbox/2026-01-07.json"] = day_file("2026-01-07", "Not calm.")
    assert sync(hub) == [names[2]]
    with db() as s:
        assert s.scalar(select(func.count()).select_from(ResearchRun)) == 3
        assert s.scalar(select(func.count()).select_from(SourceArtifact).where(SourceArtifact.source == "claude")) == 4


def test_empty_repo_is_fine_but_a_missing_one_is_reported(db, hub):
    assert sync(hub) == []
    hub.exists = False
    with pytest.raises(SourceBlocked, match="not found"):
        sync(hub)


def test_token_is_optional(db, hub, monkeypatch):
    sync(hub)
    assert hub.auth == "Bearer gh-token"
    monkeypatch.setattr(settings(), "github_token", "")
    sync(hub)
    assert hub.auth is None


@pytest.mark.parametrize("code,kind", [(401, SourceBlocked), (403, SourceBlocked), (500, SourceError)])
def test_errors_do_not_leak_the_token(db, hub, code, kind):
    hub.fail = code
    with pytest.raises(kind) as e:
        sync(hub)
    assert "gh-token" not in str(e.value) and (code != 500 or not isinstance(e.value, SourceBlocked))


def test_failed_copy_is_tried_again(db, hub, monkeypatch):
    hub.files["inbox/2026-01-05.json"] = b"{}"
    original = Path.replace

    def broken(self, target):
        if "inbox" in str(target):
            raise OSError("disk")
        return original(self, target)
    monkeypatch.setattr(Path, "replace", broken)
    with pytest.raises(OSError):
        sync(hub)
    monkeypatch.setattr(Path, "replace", original)
    assert sync(hub) == ["2026-01-05.json"]


def test_without_a_repo_it_explains(db, monkeypatch):
    monkeypatch.setattr(settings(), "research_repo", "")
    research_sync.poll()  # quiet
    with pytest.raises(RuntimeError, match="RESEARCH_REPO"):
        research_sync.run(Context())
