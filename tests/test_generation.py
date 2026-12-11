from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from ask_repo.generation import answer_question
from ask_repo.ingestion.chunker import Chunk, ChunkScan
from ask_repo.storage.models import Base
from ask_repo.storage.repository import save_scan


def test_answer_question_passes_prepared_prompt_to_model_and_returns_evidence():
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
    seen_prompts = []

    def fake_model(prompt):
        seen_prompts.append(prompt)
        return "Token check is here [src/auth.py:10-12]."

    with Session(engine) as session:
        save_scan(session, "https://example.com/project", "revision-1", scan)

        answer, evidence, rejected = answer_question(
            session,
            "https://example.com/project",
            "Where do we verify the token?",
            model=fake_model,
        )

        assert answer == "Token check is here [src/auth.py:10-12]."
        assert len(seen_prompts) == 1
        assert "Question: Where do we verify the token?" in seen_prompts[0]
        assert "File: src/auth.py" in seen_prompts[0]
        assert len(evidence) == 1
        assert evidence[0]["path"] == "src/auth.py"
        assert rejected == []

    engine.dispose()
