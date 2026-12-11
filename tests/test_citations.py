from ask_repo.citations import validate_citations


def test_validate_citations_keeps_a_supported_subrange():
    answer = "Token check is here [src/auth.py:10-11]."
    chunks = [{"path": "src/auth.py", "start_line": 10, "end_line": 12}]

    cleaned, rejected = validate_citations(answer, chunks)

    assert cleaned == answer
    assert rejected == []


def test_validate_citations_removes_unknown_file_and_out_of_range_citations():
    answer = "See [src/fake.py:1-2] and [src/auth.py:10-20]."
    chunks = [{"path": "src/auth.py", "start_line": 10, "end_line": 12}]

    cleaned, rejected = validate_citations(answer, chunks)

    assert cleaned == "See  and ."
    assert rejected == ["[src/fake.py:1-2]", "[src/auth.py:10-20]"]


def test_validate_citations_removes_reversed_line_ranges():
    answer = "Bad range [src/auth.py:12-10]."
    chunks = [{"path": "src/auth.py", "start_line": 10, "end_line": 12}]

    cleaned, rejected = validate_citations(answer, chunks)

    assert cleaned == "Bad range ."
    assert rejected == ["[src/auth.py:12-10]"]
