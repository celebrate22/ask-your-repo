"""Connect repository retrieval and prompting to a text-generation callable."""

from collections.abc import Callable

from sqlalchemy.orm import Session

from .citations import validate_citations
from .query import prepare_query

TextModel = Callable[[str], str]


def answer_question(
    session: Session,
    repository_url: str,
    question: str,
    model: TextModel,
    top_k: int = 5,
) -> tuple[str, list[dict], list[str]]:
    """Generate an answer from retrieved repository evidence.

    ``model`` accepts the prepared prompt and returns answer text. A real
    provider and a test fake can both be supplied through this interface.
    """
    prompt, results = prepare_query(
        session, repository_url, question, top_k=top_k
    )
    answer = model(prompt)
    answer, rejected_citations = validate_citations(answer, results)
    return answer, results, rejected_citations
