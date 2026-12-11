"""Validate answer citations against the code chunks given to the model."""

import re
from collections.abc import Mapping, Sequence

from .ingestion.chunker import Chunk

ChunkInput = Mapping[str, object] | Chunk
_CITATION = re.compile(r"\[([^\]\r\n]+):(\d+)-(\d+)\]")


def _value(chunk: ChunkInput, field: str) -> object:
    if isinstance(chunk, Chunk):
        return getattr(chunk, field)
    return chunk[field]


def validate_citations(
    answer: str,
    retrieved_chunks: Sequence[ChunkInput],
) -> tuple[str, list[str]]:
    """Remove citations outside retrieved source ranges and report them.

    A citation is accepted when its path matches a retrieved chunk and its
    inclusive line range is contained within that chunk's range. The function
    checks citation locations, not whether the cited code supports the claim.
    """
    locations = [
        (
            str(_value(chunk, "path")),
            int(_value(chunk, "start_line")),
            int(_value(chunk, "end_line")),
        )
        for chunk in retrieved_chunks
    ]
    rejected = []

    def replace_if_invalid(match: re.Match[str]) -> str:
        path, start_text, end_text = match.groups()
        start, end = int(start_text), int(end_text)
        is_supported = start <= end and any(
            path == source_path and source_start <= start and end <= source_end
            for source_path, source_start, source_end in locations
        )
        if is_supported:
            return match.group(0)
        rejected.append(match.group(0))
        return ""

    cleaned_answer = _CITATION.sub(replace_if_invalid, answer)
    return cleaned_answer, rejected
