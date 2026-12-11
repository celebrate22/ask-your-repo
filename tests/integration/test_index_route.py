from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from ask_repo.api.app import create_app
from ask_repo.storage.db import create_session_factory
from ask_repo.storage.models import Base
from ask_repo.storage.repository import load_chunks


def test_index_route_scans_a_folder_under_the_allowed_root(tmp_path):
    repo_root = tmp_path / "project"
    repo_root.mkdir()
    (repo_root / "auth.py").write_text(
        "def verify_token(token):\n    return token is not None\n",
        encoding="utf-8",
    )
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with TestClient(create_app(session_factory, tmp_path)) as client:
        response = client.post(
            "/index",
            json={
                "repository_url": "https://example.com/project",
                "path": "project",
                "revision": "rev-1",
            },
        )

    assert response.status_code == 200
    assert response.json() == {"indexed": True, "chunk_count": 1, "skipped": []}
    with session_factory() as session:
        chunks = load_chunks(session, "https://example.com/project")
        assert chunks[0].qualified_name == "verify_token"
    engine.dispose()


def test_index_route_rejects_paths_outside_the_allowed_root(tmp_path):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with TestClient(create_app(session_factory, tmp_path)) as client:
        response = client.post(
            "/index",
            json={
                "repository_url": "https://example.com/project",
                "path": "../outside",
            },
        )

    assert response.status_code == 400
    assert response.json()["detail"] == "Path must be inside the allowed repository root"
    engine.dispose()
