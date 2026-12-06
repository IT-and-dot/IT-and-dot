from bisect import bisect_right
import re
from dataclasses import dataclass
from typing import Iterator

from ..models.fragment import FragmentKind

CHUNK_SIZE = 3200
FALLBACK_OVERLAP = 320
SECTION = re.compile(r"^\s*((?:п\.?\s*|§\s*)?(?:\d+(?:\.\d+)+[.)]?|\d+[.)]))\s+\S", re.I)
SENTENCE_END = re.compile(r"""[.!?…]+[»”"')\]]*(?=\s+["«“(]*(?:[А-ЯЁA-Z0-9]|$)|$)""")
ABBREVIATION = re.compile(r"(?:\b(?:п|рис|табл|стр|см|г|ул|им|д|т|е|к)|\b[А-ЯЁA-Z])\.$", re.I)
FIRST_WORD = re.compile(r"\S")


@dataclass(frozen=True)
class Fragment:
    kind: FragmentKind
    text: str | None = None
    image: bytes | None = None
    section: str | None = None
    page: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    region: list[float] | None = None
    overlap: int = 0


class ParseError(ValueError):
    pass


def section_label(line: str) -> str | None:
    match = SECTION.match(line)
    return match.group(1).rstrip(".)") if match else None


def chunks(
    text: str, *, sentence_context: bool = True, max_chars: int = CHUNK_SIZE,
    fallback_overlap: int = FALLBACK_OVERLAP,
) -> Iterator[tuple[str, int, int, int]]:
    """Return exact substrings, one-based line ranges, and shared prefix lengths."""
    ends = [0]
    if sentence_context:
        for match in SENTENCE_END.finditer(text):
            if match.group() == "." and ABBREVIATION.search(text[max(0, match.end() - 12):match.end()]):
                continue
            ends.append(match.end())
    if ends[-1] != len(text):
        ends.append(len(text))

    cursor = 0
    line_number = 1
    previous_end = 0
    while cursor < len(text):
        limit = min(cursor + max_chars, len(text))
        boundary_index = bisect_right(ends, limit) - 1
        sentence_end = ends[boundary_index]
        next_cursor = end = limit
        if limit < len(text) and sentence_end > previous_end:
            next_cursor = end = sentence_end
            last_sentence_start = ends[boundary_index - 1]
            first_word = FIRST_WORD.search(text, last_sentence_start, end)
            if first_word and first_word.start() > cursor and ends[boundary_index + 1] - first_word.start() <= max_chars:
                next_cursor = first_word.start()
        elif limit < len(text):
            recent = cursor + max_chars // 2
            boundary = max(text.rfind("\n", recent, end), text.rfind(" ", recent, end))
            if boundary >= recent:
                end = boundary + 1
            next_cursor = end
            if sentence_context:
                overlap_start = max(cursor + 1, end - fallback_overlap)
                word_boundary = re.search(r"\s+\S", text[overlap_start:end])
                if word_boundary:
                    next_cursor = overlap_start + word_boundary.end() - 1
        part = text[cursor:end]
        trimmed = part.strip()
        if trimmed:
            leading = len(part) - len(part.lstrip())
            start_line = line_number + part[:leading].count("\n")
            overlap = min(len(trimmed), max(0, previous_end - cursor - leading))
            yield trimmed, start_line, start_line + trimmed.count("\n"), overlap
        previous_end = end
        line_number += text.count("\n", cursor, next_cursor)
        cursor = next_cursor
