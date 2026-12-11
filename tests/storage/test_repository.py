import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from ask_repo.ingestion.chunker import Chunk, ChunkScan
from ask_repo.storage.models import Base, ChunkRecord, FileRecord, RepositoryRecord
from ask_repo.storage.repository import load_chunks, save_scan


def test_save_scan_persists_chunks_grouped_by_file():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    scan = ChunkScan(chunks=[
        Chunk(
            id="chunk-one", path="src/example.py", kind="function",
            name="first", qualified_name="first", start_line=1,
            end_line=2, text="def first():\n    pass",
        ),
        Chunk(
            id="chunk-two", path="src/example.py", kind="function",
            name="second", qualified_name="second", start_line=4,
            end_line=5, text="def second():\n    pass",
        ),
    ])

    with Session(engine) as session:
        saved_repository = save_scan(
            session, "https://example.com/project", "abc123", scan
        )
        saved_file = session.scalar(select(FileRecord))
        saved_chunks = session.scalars(select(ChunkRecord).order_by(ChunkRecord.chunk_id)).all()

        assert saved_repository.revision == "abc123"
        assert saved_file.path == "src/example.py"
        assert len(saved_file.chunks) == 2
        assert [chunk.chunk_id for chunk in saved_chunks] == ["chunk-one", "chunk-two"]
        assert saved_chunks[0].start_line == 1
        assert saved_chunks[1].end_line == 5
        assert saved_chunks[0].text == "def first():\n    pass"

    engine.dispose()


def test_save_scan_rejects_skipped_files_before_saving():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        with pytest.raises(ValueError, match="skipped files"):
            save_scan(
                session,
                "https://example.com/project",
                None,
                ChunkScan(skipped=[{"file": "broken.py"}]),
            )
        assert session.scalar(select(ChunkRecord)) is None

    engine.dispose()


def test_save_scan_replaces_the_existing_repository_index():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    first_scan = ChunkScan(chunks=[
        Chunk(
            id="old-chunk", path="old.py", kind="function", name="old",
            qualified_name="old", start_line=1, end_line=1, text="old()",
        ),
    ])
    second_scan = ChunkScan(chunks=[
        Chunk(
            id="new-chunk", path="new.py", kind="function", name="new",
            qualified_name="new", start_line=2, end_line=2, text="new()",
        ),
    ])

    with Session(engine) as session:
        save_scan(session, "https://example.com/project", "old-revision", first_scan)
        save_scan(session, "https://example.com/project", "new-revision", second_scan)

        assert session.scalar(select(func.count()).select_from(RepositoryRecord)) == 1
        repository = session.scalar(select(RepositoryRecord))
        assert repository.revision == "new-revision"
        assert [file.path for file in repository.files] == ["new.py"]
        assert [chunk.chunk_id for chunk in repository.files[0].chunks] == ["new-chunk"]

    engine.dispose()


def test_rejected_partial_scan_leaves_existing_index_untouched():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    complete_scan = ChunkScan(chunks=[
        Chunk(
            id="good-chunk", path="good.py", kind="function", name="good",
            qualified_name="good", start_line=1, end_line=1, text="good()",
        ),
    ])

    with Session(engine) as session:
        save_scan(session, "https://example.com/project", "known-good", complete_scan)
        with pytest.raises(ValueError, match="skipped files"):
            save_scan(
                session,
                "https://example.com/project",
                "partial",
                ChunkScan(skipped=[{"file": "broken.py"}]),
            )

        repository = session.scalar(select(RepositoryRecord))
        assert repository.revision == "known-good"
        assert repository.files[0].chunks[0].chunk_id == "good-chunk"

    engine.dispose()


def test_load_chunks_round_trips_records_for_one_repository():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    scan = ChunkScan(chunks=[
        Chunk(
            id="chunk-b", path="src/b.py", kind="class", name="B",
            qualified_name="B", start_line=5, end_line=8,
            text="class B:\n    pass", part=2, parts=3,
        ),
        Chunk(
            id="chunk-a", path="src/a.py", kind="function", name="a",
            qualified_name="a", start_line=2, end_line=3,
            text="def a():\n    pass",
        ),
    ])

    with Session(engine) as session:
        save_scan(session, "https://example.com/project", "rev-1", scan)
        loaded = load_chunks(session, "https://example.com/project")
        absent = load_chunks(session, "https://example.com/absent")

        assert [(chunk.path, chunk.id) for chunk in loaded] == [
            ("src/a.py", "chunk-a"),
            ("src/b.py", "chunk-b"),
        ]
        restored = loaded[1]
        assert (restored.kind, restored.name, restored.qualified_name) == (
            "class", "B", "B"
        )
        assert (restored.start_line, restored.end_line) == (5, 8)
        assert restored.text == "class B:\n    pass"
        assert (restored.part, restored.parts) == (2, 3)
        assert absent == []

    engine.dispose()
