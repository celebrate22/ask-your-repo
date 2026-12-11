"""Create the FastAPI application for Ask Your Repo."""

from os import PathLike

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from ask_repo.api.routes.health import router as health_router
from ask_repo.api.routes.query import router as query_router
from ask_repo.config import Settings
from ask_repo.generation import TextModel
from ask_repo.storage.db import create_db_engine, create_session_factory
from ask_repo.storage.models import Base


def create_app(
    session_factory: sessionmaker[Session] | None = None,
    allowed_repository_root: str | PathLike[str] | None = None,
    text_model: TextModel | None = None,
) -> FastAPI:
    """Build the application and register its HTTP routes."""
    app = FastAPI(title="Ask Your Repo")
    app.state.session_factory = session_factory
    app.state.allowed_repository_root = allowed_repository_root
    app.state.text_model = text_model
    app.include_router(health_router)
    app.include_router(query_router)
    return app


def create_app_from_env() -> FastAPI:
    """Build a runnable API from DATABASE_URL and ALLOWED_REPOSITORY_ROOT."""
    settings = Settings.from_env()
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(engine)
    app = create_app(
        session_factory=create_session_factory(engine),
        allowed_repository_root=settings.allowed_repository_root,
    )
    app.state.engine = engine
    return app


app = create_app()
