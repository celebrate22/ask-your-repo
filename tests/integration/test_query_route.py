from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from ask_repo.api.app import create_app
from ask_repo.ingestion.chunker import Chunk, ChunkScan
from ask_repo.storage.db import create_session_factory
from ask_repo.storage.models import Base
from ask_repo.storage.repository import save_scan


def test_query_route_returns_prompt_and_retrieved_evidence():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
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
    with session_factory() as session:
        save_scan(session, "https://example.com/project", "revision-1", scan)

    with TestClient(create_app(session_factory)) as client:
        response = client.post(
            "/query",
            json={
                "repository_url": "https://example.com/project",
                "question": "Where do we verify the token?",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert "Question: Where do we verify the token?" in body["prompt"]
    assert body["evidence"][0]["path"] == "src/auth.py"
    engine.dispose()


def test_query_route_returns_404_for_a_repository_that_is_not_indexed():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with TestClient(create_app(session_factory)) as client:
        response = client.post(
            "/query",
            json={
                "repository_url": "https://example.com/missing",
                "question": "Where is the token checked?",
            },
        )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "Repository not indexed: https://example.com/missing"
    )
    engine.dispose()


def test_query_route_validates_top_k():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with TestClient(create_app(session_factory)) as client:
        response = client.post(
            "/query",
            json={
                "repository_url": "https://example.com/project",
                "question": "question",
                "top_k": 0,
            },
        )

    assert response.status_code == 422
    engine.dispose()
