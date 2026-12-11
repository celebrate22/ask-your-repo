from ask_repo.ingestion.chunker import Chunk
from ask_repo.retrieval.search import keyword_search


def test_keyword_search_matches_chunk_path_metadata():
    chunk = Chunk(
        id="auth-function",
        path="src/security/authentication.py",
        kind="function",
        name="verify",
        qualified_name="verify",
        start_line=1,
        end_line=2,
        text="def verify():\n    return True",
    )

    results = keyword_search([chunk], "authentication")

    assert len(results) == 1
    assert results[0]["path"] == "src/security/authentication.py"
