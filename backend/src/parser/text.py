import codecs
from typing import Iterator

from ..models.fragment import FragmentKind
from .fragments import Fragment, chunks, section_label


def decode_text(data: bytes) -> str:
    if data.startswith((codecs.BOM_UTF32_BE, codecs.BOM_UTF32_LE)):
        return data.decode("utf-32")
    if data.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251")


def txt_fragments(data: bytes) -> Iterator[Fragment]:
    lines = decode_text(data).splitlines(keepends=True)
    section = None
    start = 0
    for index, line in enumerate(lines):
        label = section_label(line)
        if label or not line.strip():
            yield from text_range(lines, start, index, section)
            start = index if label else index + 1
            if label:
                section = label
    yield from text_range(lines, start, len(lines), section)


def text_range(lines: list[str], start: int, end: int, section: str | None) -> Iterator[Fragment]:
    text = "".join(lines[start:end]).replace("\r\n", "\n").replace("\r", "\n")
    for part, first, last, overlap in chunks(text):
        yield Fragment(
            FragmentKind.text, text=part, line_start=start + first, line_end=start + last,
            section=section, overlap=overlap,
        )
