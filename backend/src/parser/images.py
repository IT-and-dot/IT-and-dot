from io import BytesIO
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


def recognize(image: bytes) -> str:
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", os.getenv("OCR_LANGUAGES", "rus+eng")],
        input=image, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=30, check=True,
    )
    return result.stdout.decode("utf-8").strip()
