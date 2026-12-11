from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from ask_repo.indexing import index_repository
from ask_repo.storage.models import Base
from ask_repo.storage.repository import load_chunks, save_scan
from ask_repo.ingestion.chunker import Chunk, ChunkScan


def test_index_repository_scans_and_saves_python_chunks(tmp_path):
    source = tmp_path / "src" / "auth.py"
    source.parent.mkdir()
    source.write_text(
        "def verify_token(token):\n    return token is not None\n",
        encoding="utf-8",
    )
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        scan = index_repository(
            session,
            "https://example.com/project",
            tmp_path,
            revision="rev-1",
        )

        loaded = load_chunks(session, "https://example.com/project")
        assert scan.skipped == []
        assert len(scan.chunks) == 1
        assert loaded[0].path == "src/auth.py"
        assert loaded[0].qualified_name == "verify_token"

    engine.dispose()


def test_index_repository_does_not_replace_index_when_scan_skips_file(tmp_path):
    source = tmp_path / "src" / "broken.py"
    source.parent.mkdir()
    source.write_text("def broken(:\n    pass\n", encoding="utf-8")
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    old_scan = ChunkScan(chunks=[
        Chunk(
            id="existing",
            path="old.py",
            kind="function",
            name="existing",
            qualified_name="existing",
            start_line=1,
            end_line=1,
            text="def existing(): pass",
        ),
    ])

    with Session(engine) as session:
        save_scan(session, "https://example.com/project", "old-rev", old_scan)

        scan = index_repository(
            session,
            "https://example.com/project",
            tmp_path,
            revision="partial-rev",
        )

        loaded = load_chunks(session, "https://example.com/project")
        assert len(scan.skipped) == 1
        assert loaded[0].id == "existing"

    engine.dispose()
