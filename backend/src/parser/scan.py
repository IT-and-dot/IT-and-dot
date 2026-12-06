from collections.abc import Iterator
from io import BytesIO
from itertools import groupby

import cv2 as cv
import numpy as np
from PIL import Image

from .images import OCRLine

PixelBox = tuple[int, int, int, int]


def scan_text(lines: list[OCRLine]) -> str:
    return "\n\n".join(
        "\n".join(line.text for line in block) for _, block in groupby(lines, key=lambda line: line.block)
    )


def scan_graphics(bitmap: Image.Image, lines: list[OCRLine]) -> Iterator[PixelBox]:
    width, height = bitmap.size
    prose = [line for line in lines if line.is_prose(width)]
    if not prose:
        # A standalone figure or photo can have a few labels or a short caption.
        yield 0, 0, width, height
        return

    # Text masks and gaps are used only to locate figures. Export the original pixels.
    gray = np.asarray(bitmap.convert("L"))
    ink = cv.threshold(gray, 195, 255, cv.THRESH_BINARY_INV)[1]
    for line in lines:
        margin = max(3, (line.bottom - line.top) // 6)
        ink[max(0, line.top - margin):line.bottom + margin,
            max(0, line.left - margin):line.right + margin] = 0

    # Administrative marks commonly sit outside the main content on prose pages.
    cursor = round(height * 0.12)
    bottom = round(height * 0.88)
    stops = sorted((line.top, line.bottom) for line in prose)
    stops.append((bottom, bottom))
    for top, end in stops:
        band_end = min(top, bottom)
        if band_end - cursor >= height * 0.10:
            candidate = visual_region(ink, cursor, band_end)
            if candidate is not None:
                yield candidate
        cursor = max(cursor, end)


def visual_region(ink: np.ndarray, top: int, bottom: int) -> PixelBox | None:
    height, width = ink.shape
    band = ink[top:bottom]
    # Group neighboring lines/shapes while ignoring dust and single separator rules.
    kernel = cv.getStructuringElement(cv.MORPH_RECT, (max(3, width // 42), max(3, height // 62)))
    connected = cv.dilate(band, kernel)
    contours = cv.findContours(connected, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]
    boxes = []
    for contour in contours:
        x, y, w, h = cv.boundingRect(contour)
        if w >= width * 0.18 and h >= height * 0.07 and cv.countNonZero(band[y:y + h, x:x + w]) >= w * h * 0.015:
            boxes.append((x, y, x + w, y + h))
    if not boxes:
        return None
    margin = max(3, width // 36)
    return (
        max(0, min(box[0] for box in boxes) - margin),
        max(top, top + min(box[1] for box in boxes) - margin),
        min(width, max(box[2] for box in boxes) + margin),
        min(bottom, top + max(box[3] for box in boxes) + margin),
    )


def is_administrative_mark(image: bytes, labels: str, width: float, height: float) -> bool:
    if height > 0.18:
        return False

    text = labels.casefold()
    if width >= 0.65 and (
        ("руководител" in text and "агентств" in text)
        or ("director" in text and "agency" in text)
    ):
        return True

    if width > 0.4 or len(text.split()) > 6:
        return False

    with Image.open(BytesIO(image)) as picture:
        pixels = np.asarray(picture.convert("RGB"), dtype=np.int16)
    ink = pixels.min(axis=2) < 140
    ink_count = np.count_nonzero(ink)
    if not ink_count or ink_count / ink.size > 0.12:
        return False

    # A small area drawn almost entirely in blue or red ink can be a handwritten
    # mark or a stamp. Check only sparse, short regions, independent of page position.
    red, green, blue = np.moveaxis(pixels, 2, 0)
    blue_ink = (blue - red > 30) & (blue - green > 8)
    red_ink = (red - blue > 30) & (red - green > 8)
    return max(np.count_nonzero(ink & blue_ink), np.count_nonzero(ink & red_ink)) / ink_count > 0.65
