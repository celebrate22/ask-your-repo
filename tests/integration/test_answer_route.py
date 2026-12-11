from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from ask_repo.api.app import create_app
from ask_repo.ingestion.chunker import Chunk, ChunkScan
from ask_repo.storage.db import create_session_factory
from ask_repo.storage.models import Base
from ask_repo.storage.repository import save_scan


def test_answer_route_uses_model_and_reports_rejected_citations():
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
        save_scan(session, "https://example.com/project", "rev-1", scan)

    seen_prompts = []

    def fake_model(prompt):
        seen_prompts.append(prompt)
        return "Validation is in verify_token [src/auth.py:10-12]. [src/missing.py:1-2]"

    with TestClient(create_app(session_factory, text_model=fake_model)) as client:
        response = client.post(
            "/answer",
            json={
                "repository_url": "https://example.com/project",
                "question": "Where do we verify the token?",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert "[src/auth.py:10-12]" in body["answer"]
    assert "[src/missing.py:1-2]" not in body["answer"]
    assert body["rejected_citations"] == ["[src/missing.py:1-2]"]
    assert body["evidence"][0]["path"] == "src/auth.py"
    assert "Question: Where do we verify the token?" in seen_prompts[0]
    engine.dispose()


def test_answer_route_reports_unconfigured_model():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with TestClient(create_app(session_factory)) as client:
        response = client.post(
            "/answer",
            json={
                "repository_url": "https://example.com/project",
                "question": "question",
            },
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "Text model is not configured"
    engine.dispose()
