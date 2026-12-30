"""Keep an untouched, compressed copy of every source response, named by its hash."""
import gzip
import hashlib
import os

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..models import SourceArtifact


def save_artifact(s, source: str, url: str, content: bytes, run_id: int | None = None) -> str:
    digest = hashlib.sha256(content).hexdigest()
    rel = f"{source}/{digest[:2]}/{digest}.gz"
    path = settings().raw_dir / rel
    if not path.exists() or not path.stat().st_size:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        with open(tmp, "wb") as f:  # on disk before the database says it is there, so a power cut cannot leave an empty file
            f.write(gzip.compress(content, mtime=0))
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    s.execute(insert(SourceArtifact).values(source=source, url=url, content_hash=digest, path=rel,
                                            size=len(content), run_id=run_id).on_conflict_do_nothing())
    return digest


def read_artifact(s, url: str) -> bytes | None:
    """The newest saved copy of a source response."""
    rel = s.scalar(select(SourceArtifact.path).where(SourceArtifact.url == url).order_by(SourceArtifact.id.desc()).limit(1))
    path = settings().raw_dir / rel if rel else None
    return gzip.decompress(path.read_bytes()) if path and path.exists() else None

