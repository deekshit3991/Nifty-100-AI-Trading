"""Keep an untouched, compressed copy of every source response, named by its hash."""
import gzip
import hashlib
import os

from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..models import SourceArtifact


def save_artifact(s, source: str, url: str, content: bytes, run_id: int | None = None) -> str:
    digest = hashlib.sha256(content).hexdigest()
    rel = f"{source}/{digest[:2]}/{digest}.gz"
    path = settings().raw_dir / rel
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(gzip.compress(content, mtime=0))
        tmp.replace(path)
    s.execute(insert(SourceArtifact).values(source=source, url=url, content_hash=digest, path=rel,
                                            size=len(content), run_id=run_id).on_conflict_do_nothing())
    return digest
