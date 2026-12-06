from collections import defaultdict
import csv
from dataclasses import dataclass
from io import BytesIO, StringIO
import os
import subprocess

from PIL import Image, UnidentifiedImageError


def encode_png(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def embedded_png(data: bytes) -> bytes | None:
    try:
        with Image.open(BytesIO(data), formats=["PNG", "JPEG", "GIF", "TIFF", "BMP", "WEBP"]) as image:
            if image.width * image.height > 32_000_000:
                return None
            image.thumbnail((2200, 2200))
            return encode_png(image.convert("RGB"))
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        return None


def run_ocr(image: bytes, *options: str) -> str:
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", os.getenv("OCR_LANGUAGES", "rus+eng"), *options],
        input=image, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=30, check=True,
    )
    return result.stdout.decode("utf-8").strip()


def recognize_labels(image: bytes) -> str:
    try:
        return run_ocr(image, "--psm", "11")
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        # The visual fragment is still useful if its labels cannot be read.
        return ""


@dataclass(frozen=True)
class OCRLine:
    text: str
    left: int
    top: int
    right: int
    bottom: int
    block: tuple[str, str]

    def is_prose(self, width: int) -> bool:
        return (len(self.text.split()) >= 4
                and sum(character.isalpha() for character in self.text) >= 20
                and self.right - self.left >= width * 0.22)


def recognize_lines(image: bytes) -> list[OCRLine]:
    rows = csv.DictReader(StringIO(run_ocr(image, "tsv")), delimiter="\t", quoting=csv.QUOTE_NONE)
    groups = defaultdict(list)
    for row in rows:
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        key = (row["block_num"], row["par_num"], row["line_num"])
        x, y, w, h = (int(row[name]) for name in ("left", "top", "width", "height"))
        groups[key].append((text, x, y, x + w, y + h))

    lines = []
    for key, words in groups.items():
        lines.append(OCRLine(
            " ".join(word[0] for word in words),
            min(word[1] for word in words), min(word[2] for word in words),
            max(word[3] for word in words), max(word[4] for word in words),
            key[:2],
        ))
    return lines
