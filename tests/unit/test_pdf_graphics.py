from io import BytesIO
from pathlib import Path
from shutil import which
import unittest

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from src.models.fragment import FragmentKind
from src.parser.pdf import pdf_fragments

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def raster_drawing(label):
    image = Image.new("RGB", (850, 530), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((125, 115, 680, 440), outline="black", width=5)
    draw.ellipse((220, 179, 335, 299), outline="black", width=5)
    draw.ellipse((470, 179, 585, 299), outline="black", width=5)
    draw.text((280, 350), label, font=ImageFont.truetype(FONT, 48), fill="black")
    return image


@unittest.skipUnless(which("tesseract") and Path(FONT).is_file(), "Requires Tesseract and DejaVu Sans")
class PDFGraphicsTest(unittest.TestCase):
    def test_raster_label_is_read_even_with_native_page_text(self):
        for label in ("WIDTH 120", "WIDTH 130"):
            with self.subTest(label=label):
                output = BytesIO()
                page = Canvas(output, pagesize=(600, 800))
                page.drawString(40, 740, "Document heading with a native text layer")
                page.drawImage(ImageReader(raster_drawing(label)), 55, 250, width=490, height=306)
                page.save()

                fragments = list(pdf_fragments(output.getvalue()))
                image = next(f for f in fragments if f.image)
                ocr = next(f for f in fragments if f.text and label in f.text)
                self.assertEqual(ocr.kind, FragmentKind.text)
                self.assertEqual(ocr.page, image.page)
                self.assertEqual(ocr.region, image.region)

    def test_prose_scan_with_shift_or_stamp_stays_out_of_visual_comparison(self):
        for stamp, shift in ((False, 0), (True, 0), (False, 34)):
            with self.subTest(stamp=stamp, shift=shift):
                image = Image.new("RGB", (1000, 1414), "white")
                draw = ImageDraw.Draw(image)
                font = ImageFont.truetype(FONT, 31)
                for number, line in enumerate((
                    "The register lists every published document.",
                    "Keep a copy of every entry for the next review.",
                    "Check the page number against the original.",
                    "Enter the document number in the register.",
                    "Check the entry date before closing the form.",
                )):
                    draw.text((90 + (shift if number == 2 else 0), 300 + number * 105),
                              line, font=font, fill="black")
                if stamp:
                    draw.ellipse((720, 1130, 865, 1275), outline="blue", width=8)
                output = BytesIO()
                image.save(output, format="PDF")
                fragments = list(pdf_fragments(output.getvalue()))
                self.assertTrue(any(f.text and "page number" in f.text for f in fragments))
                self.assertFalse(any(f.image for f in fragments))

    def test_narrow_agency_signoff_is_excluded(self):
        image = Image.new("RGB", (850, 130), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(FONT, 27)
        draw.text((20, 20), "Deputy Director", font=font, fill="black")
        draw.text((20, 62), "Transport Agency", font=font, fill="black")
        draw.line(((440, 88), (520, 20), (485, 100), (600, 42)), fill="blue", width=4)
        output = BytesIO()
        page = Canvas(output, pagesize=(600, 800))
        page.drawString(40, 740, "Document heading with a native text layer")
        page.drawImage(ImageReader(image), 35, 205, width=525, height=81)
        page.save()

        fragments = list(pdf_fragments(output.getvalue()))
        self.assertTrue(any(f.text for f in fragments))
        self.assertFalse(any(f.image for f in fragments))

    def test_scanned_page_keeps_drawing_separate_from_paragraphs(self):
        image = Image.new("RGB", (1000, 1414), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(FONT, 28)
        draw.text((78, 260), "The procedure is recorded in the document register.", font=font, fill="black")
        draw.text((78, 315), "Retain the original for reference during review.", font=font, fill="black")
        image.paste(raster_drawing("WIDTH 120"), (70, 430))
        draw.text((78, 1040), "Check the page number against the original.", font=font, fill="black")
        output = BytesIO()
        image.save(output, format="PDF")
        fragments = list(pdf_fragments(output.getvalue()))
        drawings = [f for f in fragments if f.image]
        self.assertEqual(len(drawings), 1)
        self.assertLess(drawings[0].region[3], 0.6)
        self.assertTrue(any(f.text and "WIDTH 120" in f.text for f in fragments))

    def test_standalone_scanned_drawing_is_kept(self):
        output = BytesIO()
        raster_drawing("WIDTH 120").save(output, format="PDF")
        fragments = list(pdf_fragments(output.getvalue()))
        self.assertTrue(any(f.image for f in fragments))
        self.assertTrue(any(f.text and "WIDTH 120" in f.text for f in fragments))


if __name__ == "__main__":
    unittest.main()
