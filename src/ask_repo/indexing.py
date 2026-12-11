"""Coordinate scanning a repository and saving its chunks."""

from os import PathLike

from sqlalchemy.orm import Session

from .ingestion.chunker import ChunkScan, chunk_repo
from .storage.repository import save_scan


def index_repository(
    session: Session,
    repository_url: str,
    root: str | PathLike[str],
    revision: str | None = None,
) -> ChunkScan:
    """Scan a repository and save it only when every file was processed.

    Returns the scan either way, so callers can inspect skipped-file details.
    A partial scan is not saved and cannot replace an existing complete index.
    """
    scan = chunk_repo(root)
    if not scan.skipped:
        save_scan(session, repository_url, revision, scan)
    return scan
