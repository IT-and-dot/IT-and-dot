from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Text,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class DocumentFileFormat(StrEnum):
    pdf = "pdf"
    docx = "docx"
    txt = "txt"
    md = "md"


class DocumentKind(StrEnum):
    normative_act = "normative_act"
    standard = "standard"
    internal_regulation = "internal_regulation"
    technical_specification = "technical_specification"
    directive = "directive"
    test_program = "test_program"
    instruction = "instruction"
    report = "report"
    other = "other"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_project_uploaded", "project_id", "uploaded_at", "id"),
        CheckConstraint(
            "effective_until > effective_from", name="documents_effective_period"
        ),
        CheckConstraint("supersedes_id <> id", name="documents_no_self_replacement"),
        CheckConstraint(
            "source_url IS NULL OR retrieved_at IS NOT NULL", name="documents_source_date"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("projects.id"))
    original_filename: Mapped[str] = mapped_column(Text)
    file_format: Mapped[DocumentFileFormat] = mapped_column(
        Enum(DocumentFileFormat, name="document_file_format")
    )
    s3_object_key: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str | None] = mapped_column(Text)
    document_number: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[DocumentKind | None] = mapped_column(
        Enum(DocumentKind, name="document_kind")
    )
    revision_date: Mapped[date | None] = mapped_column(Date)
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_until: Mapped[date | None] = mapped_column(Date)
    supersedes_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("documents.id")
    )
    source_url: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_for_testing: Mapped[bool] = mapped_column(server_default=false())
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
