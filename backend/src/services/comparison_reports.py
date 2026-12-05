import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from typing import TYPE_CHECKING, Literal
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Pt, RGBColor
from PIL import Image, ImageDraw
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as PdfImage, Paragraph, SimpleDocTemplate

if TYPE_CHECKING:
    from ..api.comparisons import ComparisonDetail, EvidenceResponse, ImageEvidenceResponse

ReportFormat = Literal["pdf", "docx", "txt"]
MEDIA_TYPES: dict[ReportFormat, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}

OUTCOMES = {
    "conflict": "Расхождение",
    "compatible": "Совпадение",
    "revision_changed": "Изменение редакции",
    "insufficient_data": "Недостаточно данных",
}
KINDS = {
    "numeric_value": "Числовое значение",
    "measurement_units": "Единицы измерения",
    "date_or_duration": "Даты и сроки",
    "terminology": "Терминология",
    "revision_reference": "Ссылки на редакции",
    "requirement_logic": "Логика требований",
    "drawing": "Чертёж",
    "photograph": "Фотография",
}
DECISIONS = {
    "accepted": "Принято",
    "rejected": "Отклонено",
    "edited": "Согласовано с правкой",
}
TITLE = "Отчёт по сравнению документов"
INK = "#13334D"
MARGIN = 54
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
ParagraphKind = Literal["Title", "Heading 1", "Heading 2", "Normal", "Quote"]


@dataclass(frozen=True)
class ReportText:
    text: str
    kind: ParagraphKind = "Normal"


@dataclass
class ReportImage:
    content: BytesIO
    width: float
    height: float
    description: str


def source_label(source: "EvidenceResponse | ImageEvidenceResponse") -> str:
    parts = [f"Источник {source.position}. {source.document.name}"]
    if source.section_label:
        parts.append(f"раздел {source.section_label}")
    if source.page_number is not None:
        parts.append(f"стр. {source.page_number}")
    if source.line_start is not None:
        lines = str(source.line_start)
        if source.line_end is not None and source.line_end != source.line_start:
            lines += f"–{source.line_end}"
        parts.append(f"строки {lines}")
    return ", ".join(parts)


def render_evidence_image(content: bytes, source: "ImageEvidenceResponse") -> ReportImage:
    with Image.open(BytesIO(content)) as original:
        image = original.convert("RGB")
    width, height = image.size
    draw = ImageDraw.Draw(image)
    for x, y, w, h in source.highlight_regions:
        draw.rectangle((x * width, y * height, (x + w) * width, (y + h) * height),
                       outline="#BC2437", width=max(2, max(width, height) // 180))
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    buffer.seek(0)
    scale = min(1, (A4[0] - 2 * MARGIN - 12) / width, 310 / height)
    return ReportImage(buffer, width * scale, height * scale, source_label(source))


def report_blocks(
    detail: "ComparisonDetail", image_content: Callable[[str, int], bytes] | None,
) -> Iterator[ReportText | ReportImage]:
    yield ReportText(TITLE, "Title")
    yield ReportText(f"Сравнение № {detail.id}. Дата анализа {detail.analysis_date:%d.%m.%Y}.")
    yield ReportText(f"Версия анализа {detail.ruleset_version}.")
    yield ReportText("Документы", "Heading 1")
    analysis = {row.document_id: row for row in detail.document_analysis}
    for number, document in enumerate(detail.documents, start=1):
        yield ReportText(f"{number}. {document.name}")
        row = analysis.get(document.id)
        if row is not None:
            yield ReportText(
                f"Текстовых фрагментов — {row.text_fragments}, извлечённых требований — "
                f"{row.extracted_claims}, изображений — {row.images}."
            )
    if any(row.text_fragments for row in detail.document_analysis) and not any(
        hasattr(source, "quote") for finding in detail.findings for source in finding.evidence
    ):
        yield ReportText("Недостаточно данных для сравнения текста. Сопоставимых требований нет.")
    yield ReportText("Выводы относятся только к сопоставленным требованиям и изображениям.")

    yield ReportText("Находки", "Heading 1")
    if not detail.findings:
        yield ReportText("Недостаточно данных для вывода. Сопоставимых требований и изображений не найдено.")
    for number, finding in enumerate(detail.findings, start=1):
        attribute = next((source.attribute.strip() for source in finding.evidence
                          if hasattr(source, "attribute") and source.attribute.strip()), "")
        title = attribute[:1].upper() + attribute[1:] if attribute else KINDS[finding.kind]
        yield ReportText(f"{number}. {title}", "Heading 2")
        yield ReportText(f"{OUTCOMES[finding.outcome]}. {finding.explanation}")
        yield ReportText("Вывод языковой модели." if finding.rule_code == "llm_comparison"
                         else f"Правило {finding.rule_code}.")
        for source in finding.evidence:
            label = source_label(source)
            if hasattr(source, "quote"):
                if source.value_label:
                    label += f". Значение {source.value_label}"
                yield ReportText(label, "Heading 2")
                yield ReportText(source.quote, "Quote")
            else:
                yield ReportText(label, "Heading 2")
                if image_content is None:
                    yield ReportText(f"Изображение. Областей с отличиями: {len(source.highlight_regions)}.")
                else:
                    yield render_evidence_image(image_content(finding.id, source.position), source)
        if finding.cause_hypothesis:
            yield ReportText("Возможная причина", "Heading 2")
            yield ReportText(finding.cause_hypothesis)
        if finding.proposed_change:
            yield ReportText("Предложение по унификации", "Heading 2")
            yield ReportText(finding.proposed_change)
        if finding.reviews:
            yield ReportText("Решения эксперта", "Heading 2")
        elif finding.requires_expert or finding.outcome == "conflict" or finding.proposed_change:
            yield ReportText("Ожидает решения эксперта.")
        for review in finding.reviews:
            yield ReportText(f"{DECISIONS[review.decision]}. {review.created_at:%d.%m.%Y %H:%M %z}.")
            wording = review.edited_proposal
            if review.decision == "accepted":
                wording = finding.proposed_change
            if wording:
                yield ReportText(wording, "Quote")
            if review.comment:
                yield ReportText(f"Комментарий. {review.comment}")


def render_docx(blocks: Iterator[ReportText | ReportImage]) -> bytes:
    document = Document()
    document.core_properties.title = TITLE
    document.core_properties.author = "Сборщик правок"
    section = document.sections[0]
    section.page_width, section.page_height = map(Pt, A4)
    section.left_margin = section.right_margin = Pt(MARGIN)
    section.top_margin = section.bottom_margin = Pt(MARGIN)
    for name in ("Normal", "Title", "Heading 1", "Heading 2", "Quote"):
        style = document.styles[name]
        style.font.name = "Arial"
        style.font.color.rgb = RGBColor.from_string(INK[1:])
    document.styles["Normal"].font.size = Pt(11)
    for block in blocks:
        if isinstance(block, ReportImage):
            image = document.add_picture(block.content, width=Pt(block.width), height=Pt(block.height))
            image._inline.docPr.set("descr", INVALID_XML.sub("", block.description))
        else:
            document.add_paragraph(INVALID_XML.sub("", block.text), style=block.kind)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


@lru_cache(maxsize=1)
def pdf_styles() -> dict[str, ParagraphStyle]:
    fonts = "/usr/share/fonts/truetype/dejavu"
    pdfmetrics.registerFont(TTFont("Report regular", f"{fonts}/DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("Report bold", f"{fonts}/DejaVuSans-Bold.ttf"))
    body = ParagraphStyle("Body", fontName="Report regular", fontSize=10.5, leading=15,
                          textColor=HexColor(INK), spaceAfter=6)
    heading = ParagraphStyle("Heading", parent=body, fontName="Report bold", keepWithNext=True, spaceBefore=9)
    return {
        "Normal": body,
        "Title": ParagraphStyle("Title", parent=heading, fontSize=21, leading=26),
        "Heading 1": ParagraphStyle("Section", parent=heading, fontSize=15, leading=20),
        "Heading 2": heading,
        "Quote": ParagraphStyle("Quote", parent=body, leftIndent=12),
    }


def render_pdf(blocks: Iterator[ReportText | ReportImage]) -> bytes:
    styles = pdf_styles()
    story = []
    for block in blocks:
        if isinstance(block, ReportImage):
            story.append(PdfImage(block.content, width=block.width, height=block.height, hAlign="LEFT"))
        else:
            text = escape(INVALID_XML.sub("", block.text)).replace("\n", "<br/>")
            story.append(Paragraph(text, styles[block.kind]))
    output = BytesIO()
    report = SimpleDocTemplate(output, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                               topMargin=MARGIN, bottomMargin=MARGIN, title=TITLE, author="Сборщик правок")
    report.build(story)
    return output.getvalue()


def build_report(
    detail: "ComparisonDetail", report_format: ReportFormat,
    image_content: Callable[[str, int], bytes],
) -> bytes:
    if report_format == "txt":
        paragraphs = (INVALID_XML.sub("", block.text) for block in report_blocks(detail, None)
                      if isinstance(block, ReportText))
        return ("\n\n".join(paragraphs) + "\n").encode("utf-8")
    blocks = report_blocks(detail, image_content)
    return render_pdf(blocks) if report_format == "pdf" else render_docx(blocks)
