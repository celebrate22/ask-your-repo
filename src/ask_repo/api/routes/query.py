"""HTTP route for retrieving repository evidence for a question."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from ask_repo.generation import TextModel, answer_question
from ask_repo.indexing import index_repository
from ask_repo.query import prepare_query


class QueryRequest(BaseModel):
    """Data sent by a client asking a question about an indexed repository."""

    repository_url: str
    question: str
    top_k: int = Field(default=5, ge=1, le=20)


class IndexRequest(BaseModel):
    """Data needed to index a repository under the configured root folder."""

    repository_url: str
    path: str
    revision: str | None = None


def get_session(request: Request):
    """Open one database session for the lifetime of an HTTP request."""
    session_factory: sessionmaker[Session] | None = getattr(
        request.app.state, "session_factory", None
    )
    if session_factory is None:
        raise HTTPException(status_code=503, detail="Database is not configured")

    with session_factory() as session:
        yield session


router = APIRouter()


@router.post("/index")
def index_repository_route(
    body: IndexRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict:
    """Index a repository folder contained by the configured allowed root."""
    allowed_root = getattr(request.app.state, "allowed_repository_root", None)
    if allowed_root is None:
        raise HTTPException(status_code=503, detail="Repository root is not configured")

    root = Path(allowed_root).resolve()
    repository_path = (root / body.path).resolve()
    if not repository_path.is_relative_to(root):
        raise HTTPException(status_code=400, detail="Path must be inside the allowed repository root")
    if not repository_path.is_dir():
        raise HTTPException(status_code=404, detail="Repository directory not found")

    scan = index_repository(
        session,
        body.repository_url,
        repository_path,
        revision=body.revision,
    )
    return {
        "indexed": not scan.skipped,
        "chunk_count": len(scan.chunks),
        "skipped": scan.skipped,
    }


@router.post("/query")
def query_repository(
    body: QueryRequest,
    session: Session = Depends(get_session),
) -> dict:
    """Return a prompt and retrieved code evidence for a repository question."""
    try:
        prompt, evidence = prepare_query(
            session,
            body.repository_url,
            body.question,
            top_k=body.top_k,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {"prompt": prompt, "evidence": evidence}


@router.post("/answer")
def answer_repository_question(
    body: QueryRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict:
    """Return a model answer with evidence and rejected citations."""
    model: TextModel | None = getattr(request.app.state, "text_model", None)
    if model is None:
        raise HTTPException(status_code=503, detail="Text model is not configured")

    try:
        answer, evidence, rejected_citations = answer_question(
            session,
            body.repository_url,
            body.question,
            model=model,
            top_k=body.top_k,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "answer": answer,
        "evidence": evidence,
        "rejected_citations": rejected_citations,
    }
