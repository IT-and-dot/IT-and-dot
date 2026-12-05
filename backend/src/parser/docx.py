from io import BytesIO
import posixpath
from typing import Iterator
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from ..models.fragment import FragmentKind
from .fragments import Fragment, ParseError, chunks, section_label
from .images import embedded_png

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def paragraph_text(element: ET.Element) -> str:
    return "".join(
        node.text or "" if node.tag == W + "t" else "\t" if node.tag == W + "tab" else "\n"
        for node in element.iter()
        if node.tag in {W + "t", W + "tab", W + "br"}
    )


def table_text(element: ET.Element) -> str:
    return "\n".join(
        "\t".join(paragraph_text(cell) for cell in row.findall(W + "tc"))
        for row in element.findall(W + "tr")
    )


def docx_fragments(data: bytes) -> Iterator[Fragment]:
    try:
        with ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 128 * 1024 * 1024:
                raise ParseError("Объём распакованного DOCX превышает 128 МиБ.")
            if "word/_rels/document.xml.rels" in archive.namelist():
                links = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
            else:
                links = ()
            images = {
                link.attrib["Id"]: posixpath.normpath(
                    posixpath.join("word", link.attrib["Target"])
                ).lstrip("/")
                for link in links
                if link.get("Type", "").endswith("/image") and link.get("TargetMode") != "External"
            }
            body = ET.fromstring(archive.read("word/document.xml")).find(W + "body")
            if body is None:
                raise ParseError("В DOCX отсутствует основной текстовый раздел.")
            section = None
            for element in body:
                if element.tag == W + "tbl":
                    text = table_text(element)
                    kind = FragmentKind.table
                else:
                    text = paragraph_text(element)
                    kind = FragmentKind.text
                    section = section_label(text) or section
                for part, _, _, overlap in chunks(text, sentence_context=kind == FragmentKind.text):
                    yield Fragment(kind, text=part, section=section, overlap=overlap)
                for image_node in element.iter(A + "blip"):
                    target = images.get(image_node.get(R + "embed"))
                    if target and target in archive.namelist():
                        image = embedded_png(archive.read(target))
                        if image:
                            yield Fragment(FragmentKind.other_image, image=image, section=section)
    except (BadZipFile, ET.ParseError, KeyError, RuntimeError) as error:
        raise ParseError("DOCX не удалось прочитать.") from error
