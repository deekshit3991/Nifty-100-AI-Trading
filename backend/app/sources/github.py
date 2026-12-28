"""Read-only access to the GitHub repo where the Claude cloud task leaves its daily file."""
import httpx

from ..core.config import settings
from . import SourceBlocked, SourceError
from .http import USER_AGENT

API = "https://api.github.com"


class RepoClient:
    def __init__(self, transport=None):
        s = settings()
        if not s.research_repo:
            raise RuntimeError("Add RESEARCH_REPO to .env, then run: docker compose up -d")
        self.root = f"{API}/repos/{s.research_repo}"
        headers = {"User-Agent": USER_AGENT, "X-GitHub-Api-Version": "2022-11-28"}
        if s.github_token:  # needed only for a private repo
            headers["Authorization"] = f"Bearer {s.github_token}"
        self.http = httpx.Client(timeout=30, transport=transport, headers=headers)

    def _get(self, path: str, accept: str = "application/vnd.github+json") -> httpx.Response | None:
        try:
            r = self.http.get(self.root + path, headers={"Accept": accept})
        except httpx.HTTPError as e:
            raise SourceError(f"GitHub: {type(e).__name__}")
        if r.is_success:
            return r
        if r.status_code == 404:
            return None
        if r.status_code == 401:
            raise SourceBlocked("GitHub did not accept the token; it may have expired")
        if r.status_code == 429 or r.headers.get("x-ratelimit-remaining") == "0":
            raise SourceError("GitHub: request limit reached")
        if r.status_code == 403:
            raise SourceBlocked("the GitHub token cannot read this repo")
        raise SourceError(f"GitHub: HTTP {r.status_code}")

    def listing(self, folder: str) -> list[dict]:
        r = self._get(f"/contents/{folder}")
        if r:
            return [f for f in r.json() if f["type"] == "file"]
        # A missing folder is normal before the first run. A missing repo is not.
        if not self._get(""):
            raise SourceBlocked("the research repo was not found; if it is private, GITHUB_TOKEN needs read access to it")
        return []

    def blob_url(self, sha: str) -> str:
        return f"{self.root}/git/blobs/{sha}"

    def blob(self, sha: str) -> bytes:
        r = self._get(f"/git/blobs/{sha}", "application/vnd.github.raw+json")
        if not r:
            raise SourceError("GitHub: the file is no longer there")
        return r.content
