from io import BytesIO
from math import ceil, floor
from typing import Iterator

import pdfplumber
from pdfminer.pdfexceptions import PDFException
from pdfplumber.utils.exceptions import PdfminerException
from PIL import Image

from ..models.fragment import FragmentKind
from .fragments import Fragment, ParseError, chunks
from .images import encode_png, recognize

Bounds = tuple[float, float, float, float]


def graphic_regions(page, table_boxes: list[Bounds]) -> Iterator[tuple[FragmentKind, Bounds]]:
    left, top, right, bottom = page.bbox
    seen = set()
    for graphic in page.images:
        box = (
            max(left, graphic["x0"]), max(top, graphic["top"]),
            min(right, graphic["x1"]), min(bottom, graphic["bottom"]),
        )
        if box not in seen and box[2] - box[0] >= 12 and box[3] - box[1] >= 12:
            seen.add(box)
            yield FragmentKind.other_image, box

    vectors = [
        edge for edge in page.edges
        if (edge["width"] >= 8 or edge["height"] >= 8)
        and left <= edge["x0"] <= edge["x1"] <= right
        and top <= edge["top"] <= edge["bottom"] <= bottom
        and edge["width"] < page.width * 0.97 and edge["height"] < page.height * 0.97
        and not any(
            x0 - 2 <= edge["x0"] <= edge["x1"] <= x1 + 2
            and y0 - 2 <= edge["top"] <= edge["bottom"] <= y1 + 2
            for x0, y0, x1, y1 in table_boxes
        )
    ]
    if vectors:
        box = (
            min(edge["x0"] for edge in vectors), min(edge["top"] for edge in vectors),
            max(edge["x1"] for edge in vectors), max(edge["bottom"] for edge in vectors),
        )
        if box[2] - box[0] >= 24 and box[3] - box[1] >= 24 and box not in seen:
            margin = min(10, max(box[2] - box[0], box[3] - box[1]) * 0.06)
            yield FragmentKind.drawing, (
                max(left, box[0] - margin), max(top, box[1] - margin),
                min(right, box[2] + margin), min(bottom, box[3] + margin),
            )


def crop(page, image: Image.Image, box: Bounds) -> tuple[bytes, list[float]]:
    x0, y0, x1, y1 = box
    left, top = page.bbox[:2]
    region = [
        (x0 - left) / page.width, (y0 - top) / page.height,
        (x1 - x0) / page.width, (y1 - y0) / page.height,
    ]
    return encode_png(image.crop((
        floor(region[0] * image.width), floor(region[1] * image.height),
        ceil((region[0] + region[2]) * image.width), ceil((region[1] + region[3]) * image.height),
    ))), region


def pdf_fragments(data: bytes) -> Iterator[Fragment]:
    try:
        with pdfplumber.open(BytesIO(data)) as pdf:
            for page in pdf.pages:
                text = (page.extract_text(layout=False) or "").strip()
                tables = page.find_tables() if text else []
                regions = list(graphic_regions(page, [table.bbox for table in tables]))
                if regions or not text:
                    width = max(1, round(2200 * page.width / max(page.width, page.height)))
                    with page.to_image(width=width, antialias=True, force_mediabox=True).original as bitmap:
                        if not text:
                            scan = encode_png(bitmap)
                            text = recognize(scan)
                            if not regions:
                                yield Fragment(
                                    FragmentKind.other_image, image=scan, page=page.page_number,
                                    region=[0, 0, 1, 1],
                                )
                        for kind, box in regions:
                            image, region = crop(page, bitmap, box)
                            yield Fragment(kind, image=image, page=page.page_number, region=region)
                if tables:
                    text = page.filter(
                        lambda obj: obj["object_type"] != "char" or not any(
                            table.bbox[0] <= (obj["x0"] + obj["x1"]) / 2 <= table.bbox[2]
                            and table.bbox[1] <= (obj["top"] + obj["bottom"]) / 2 <= table.bbox[3]
                            for table in tables
                        )
                    ).extract_text() or ""
                for part, _, _, overlap in chunks(text):
                    yield Fragment(FragmentKind.text, text=part, page=page.page_number, overlap=overlap)
                for table in tables:
                    content = "\n".join("\t".join(cell or "" for cell in row) for row in table.extract())
                    for part, _, _, _ in chunks(content, sentence_context=False):
                        yield Fragment(FragmentKind.table, text=part, page=page.page_number)
                page.close()
    except (PDFException, PdfminerException, ZeroDivisionError, ValueError) as error:
        raise ParseError("PDF не удалось прочитать.") from error
