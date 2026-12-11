"""Operations for saving repository scans to storage."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session, contains_eager

from ..ingestion.chunker import Chunk, ChunkScan
from .models import ChunkRecord, FileRecord, RepositoryRecord


def save_scan(
    session: Session,
    repository_url: str,
    revision: str | None,
    scan: ChunkScan,
) -> RepositoryRecord:
    """Save a complete chunk scan as repository, file, and chunk records."""
    if scan.skipped:
        raise ValueError("Cannot save a scan with skipped files")

    repository = RepositoryRecord(url=repository_url, revision=revision)
    chunks_by_path: dict[str, list] = defaultdict(list)
    for chunk in scan.chunks:
        chunks_by_path[chunk.path].append(chunk)

    for path, chunks in chunks_by_path.items():
        source_file = FileRecord(path=path)
        repository.files.append(source_file)
        for chunk in chunks:
            source_file.chunks.append(
                ChunkRecord(
                    chunk_id=chunk.id,
                    kind=chunk.kind,
                    name=chunk.name,
                    qualified_name=chunk.qualified_name,
                    start_line=chunk.start_line,
                    end_line=chunk.end_line,
                    text=chunk.text,
                    part=chunk.part,
                    parts=chunk.parts,
                )
            )

    # Treat replacement as one transaction: a failed insert restores the old
    # index when the transaction rolls back.
    with session.begin():
        previous = session.scalar(
            select(RepositoryRecord).where(RepositoryRecord.url == repository_url)
        )
        if previous is not None:
            session.delete(previous)
            # Issue the delete before inserting the row with the same unique URL.
            # Both statements remain inside this transaction and roll back together.
            session.flush()
        session.add(repository)

    return repository


def load_chunks(session: Session, repository_url: str) -> list[Chunk]:
    """Load one repository's saved chunks as ingestion Chunk objects."""
    statement = (
        select(ChunkRecord)
        .join(ChunkRecord.file)
        .join(FileRecord.repository)
        .where(RepositoryRecord.url == repository_url)
        .order_by(FileRecord.path, ChunkRecord.start_line, ChunkRecord.id)
        .options(contains_eager(ChunkRecord.file))
    )
    records = session.scalars(statement).all()
    return [
        Chunk(
            id=record.chunk_id,
            path=record.file.path,
            kind=record.kind,
            name=record.name,
            qualified_name=record.qualified_name,
            start_line=record.start_line,
            end_line=record.end_line,
            text=record.text,
            part=record.part,
            parts=record.parts,
        )
        for record in records
    ]
