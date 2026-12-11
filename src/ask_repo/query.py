"""Prepare repository questions for an answer-generation step."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .prompting import build_prompt
from .retrieval.search import keyword_search
from .storage.models import RepositoryRecord
from .storage.repository import load_chunks


def prepare_query(
    session: Session,
    repository_url: str,
    question: str,
    top_k: int = 5,
) -> tuple[str, list[dict]]:
    """Load, retrieve, and format evidence for a repository question."""
    repository_id = session.scalar(
        select(RepositoryRecord.id).where(RepositoryRecord.url == repository_url)
    )
    if repository_id is None:
        raise ValueError(f"Repository not indexed: {repository_url}")

    chunks = load_chunks(session, repository_url)
    results = keyword_search(chunks, question, top_k=top_k)
    prompt = build_prompt(question, results)
    return prompt, results
