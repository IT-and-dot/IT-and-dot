import re
from dataclasses import dataclass
from typing import Iterator

from ..models.fragment import FragmentKind

CHUNK_SIZE = 3200
SECTION = re.compile(r"^\s*((?:п\.?\s*|§\s*)?(?:\d+(?:\.\d+)+[.)]?|\d+[.)]))\s+\S", re.I)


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


class ParseError(ValueError):
    pass


def section_label(line: str) -> str | None:
    match = SECTION.match(line)
    return match.group(1).rstrip(".)") if match else None


def chunks(text: str) -> Iterator[tuple[str, int, int]]:
    """Return exact substrings and their one-based ranges within the text."""
    cursor = 0
    line_number = 1
    while cursor < len(text):
        end = min(cursor + CHUNK_SIZE, len(text))
        if end < len(text):
            recent = cursor + CHUNK_SIZE // 2
            boundary = max(text.rfind("\n", recent, end), text.rfind(" ", recent, end))
            if boundary >= recent:
                end = boundary + 1
        part = text[cursor:end]
        trimmed = part.strip()
        if trimmed:
            start_line = line_number + part[:len(part) - len(part.lstrip())].count("\n")
            yield trimmed, start_line, start_line + trimmed.count("\n")
        cursor = end
        line_number += part.count("\n")
