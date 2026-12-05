import codecs
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

from ..models.document import DocumentFileFormat

MAX_FILE_SIZE = 25 * 1024 * 1024
CONTENT_TYPES = {
    DocumentFileFormat.pdf: "application/pdf",
    DocumentFileFormat.docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    DocumentFileFormat.txt: "text/plain",
    DocumentFileFormat.md: "text/markdown",
}
NON_TEXT = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f]")


class InvalidDocument(ValueError):
    def __init__(self, message: str, *, status_code: int = 415):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class DocumentFile:
    filename: str
    format: DocumentFileFormat
    size: int


def inspect_file(filename: str | None, stream: BinaryIO) -> DocumentFile:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not name.strip() or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise InvalidDocument("У файла недопустимое имя.", status_code=422)
    extension = PurePosixPath(name).suffix.lower().removeprefix(".")
    try:
        file_format = DocumentFileFormat(extension)
    except ValueError:
        raise InvalidDocument("Поддерживаются только файлы PDF, DOCX, TXT и MD.") from None

    size = stream.seek(0, 2)
    stream.seek(0)
    if size > MAX_FILE_SIZE:
        raise InvalidDocument("Файл больше 25 МиБ.", status_code=413)
    if size == 0:
        raise InvalidDocument("Файл пуст.", status_code=422)

    try:
        if not VALIDATORS[file_format](stream):
            raise InvalidDocument(f"Содержимое файла не соответствует формату {file_format.upper()}.")
    finally:
        stream.seek(0)
    return DocumentFile(name, file_format, size)


def is_pdf(stream: BinaryIO) -> bool:
    return re.search(rb"%PDF-[12]\.[0-9]", stream.read(1024)) is not None


def is_docx(stream: BinaryIO) -> bool:
    if stream.read(4) != b"PK\x03\x04":
        return False
    try:
        with ZipFile(stream) as archive:
            parts = (archive.getinfo(name) for name in ("[Content_Types].xml", "word/document.xml"))
            return all(part.file_size > 0 and not part.flag_bits & 1 for part in parts)
    except (BadZipFile, KeyError):
        return False


def is_text(stream: BinaryIO) -> bool:
    prefix = stream.read(4)
    if prefix.startswith((codecs.BOM_UTF32_BE, codecs.BOM_UTF32_LE)):
        encodings = ("utf-32",)
    elif prefix.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)):
        encodings = ("utf-16",)
    else:
        encodings = ("utf-8-sig", "cp1251")
    for encoding in encodings:
        stream.seek(0)
        reader = codecs.getreader(encoding)(stream)
        try:
            has_text = False
            while chunk := reader.read(65536):
                if NON_TEXT.search(chunk):
                    break
                has_text = has_text or bool(chunk.strip())
            else:
                return has_text
        except UnicodeDecodeError:
            continue
    return False


VALIDATORS = {
    DocumentFileFormat.pdf: is_pdf,
    DocumentFileFormat.docx: is_docx,
    DocumentFileFormat.txt: is_text,
    DocumentFileFormat.md: is_text,
}
