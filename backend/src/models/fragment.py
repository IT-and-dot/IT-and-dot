from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, Enum, ForeignKey, Identity, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class FragmentKind(StrEnum):
    text = "text"
    table = "table"
    drawing = "drawing"
    photograph = "photograph"
    other_image = "other_image"


class DocumentFragment(Base):
    __tablename__ = "document_fragments"
    __table_args__ = (
        UniqueConstraint("document_id", "ordinal"),
        CheckConstraint("ordinal > 0", name="fragments_ordinal"),
        CheckConstraint("page_number > 0", name="fragments_page_number"),
        CheckConstraint("line_start > 0", name="fragments_line_start"),
        CheckConstraint(
            "source_text IS NOT NULL OR image_s3_key IS NOT NULL",
            name="fragments_have_content",
        ),
        CheckConstraint(
            "line_end IS NULL OR (line_start IS NOT NULL AND line_end >= line_start)",
            name="fragments_line_range",
        ),
        CheckConstraint(
            "page_region IS NULL OR page_number IS NOT NULL",
            name="fragments_region_has_page",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("documents.id"))
    ordinal: Mapped[int]
    kind: Mapped[FragmentKind] = mapped_column(Enum(FragmentKind, name="fragment_kind"))
    section_label: Mapped[str | None] = mapped_column(Text)
    page_number: Mapped[int | None]
    line_start: Mapped[int | None]
    line_end: Mapped[int | None]
    source_text: Mapped[str | None] = mapped_column(Text)
    image_s3_key: Mapped[str | None] = mapped_column(Text)
    page_region: Mapped[list[float] | None] = mapped_column(JSONB(none_as_null=True))
