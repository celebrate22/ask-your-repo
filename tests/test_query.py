import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from ask_repo.ingestion.chunker import Chunk, ChunkScan
from ask_repo.query import prepare_query
from ask_repo.storage.models import Base, RepositoryRecord
from ask_repo.storage.repository import save_scan


def test_prepare_query_retrieves_chunks_and_builds_prompt():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    scan = ChunkScan(chunks=[
        Chunk(
            id="verify-token",
            path="src/auth.py",
            kind="function",
            name="verify_token",
            qualified_name="verify_token",
            start_line=10,
            end_line=12,
            text="def verify_token(token):\n    return token is not None",
        ),
    ])

    with Session(engine) as session:
        save_scan(session, "https://example.com/project", "revision-1", scan)

        prompt, results = prepare_query(
            session,
            "https://example.com/project",
            "Where do we verify the token?",
        )

        assert len(results) == 1
        assert results[0]["path"] == "src/auth.py"
        assert "Question: Where do we verify the token?" in prompt
        assert "File: src/auth.py" in prompt
        assert "Lines: 10-12" in prompt

    engine.dispose()


def test_prepare_query_rejects_a_repository_that_is_not_indexed():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        with pytest.raises(ValueError, match="Repository not indexed"):
            prepare_query(session, "https://example.com/missing", "question")

    engine.dispose()


def test_prepare_query_handles_an_indexed_repository_with_no_chunks():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        session.add(RepositoryRecord(url="https://example.com/empty"))
        session.commit()

        prompt, results = prepare_query(
            session, "https://example.com/empty", "question"
        )

        assert results == []
        assert "(No evidence was retrieved.)" in prompt

    engine.dispose()
