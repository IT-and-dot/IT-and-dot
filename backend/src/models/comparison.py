from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, DateTime, Enum, ForeignKey, Identity,
    Index, Text, false, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class FindingKind(StrEnum):
    numeric_value = "numeric_value"
    measurement_units = "measurement_units"
    date_or_duration = "date_or_duration"
    terminology = "terminology"
    revision_reference = "revision_reference"
    requirement_logic = "requirement_logic"
    drawing = "drawing"
    photograph = "photograph"


class FindingOutcome(StrEnum):
    conflict = "conflict"
    compatible = "compatible"
    revision_changed = "revision_changed"
    insufficient_data = "insufficient_data"


class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"


class ReviewDecision(StrEnum):
    accepted = "accepted"
    rejected = "rejected"
    edited = "edited"


class Comparison(Base):
    __tablename__ = "comparisons"
    __table_args__ = (Index("ix_comparisons_project_created", "project_id", "created_at", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("projects.id"))
    analysis_date: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    ruleset_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ComparisonDocument(Base):
    __tablename__ = "comparison_documents"

    comparison_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("comparisons.id"), primary_key=True,
    )
    document_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("documents.id"), primary_key=True, index=True,
    )


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        Index("ix_findings_comparison_kind_severity", "comparison_id", "kind", "severity"),
        CheckConstraint(
            "outcome <> 'conflict' OR (severity IS NOT NULL AND "
            "(proposed_change IS NOT NULL OR requires_expert))",
            name="findings_conflict_resolution",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    comparison_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("comparisons.id"))
    kind: Mapped[FindingKind] = mapped_column(Enum(FindingKind, name="finding_kind"))
    outcome: Mapped[FindingOutcome] = mapped_column(Enum(FindingOutcome, name="finding_outcome"))
    severity: Mapped[Severity | None] = mapped_column(Enum(Severity, name="severity_level"))
    rule_code: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    proposed_change: Mapped[str | None] = mapped_column(Text)
    requires_expert: Mapped[bool] = mapped_column(server_default=false())
    cause_hypothesis: Mapped[str | None] = mapped_column(Text)


class FindingEvidence(Base):
    __tablename__ = "finding_evidence"
    __table_args__ = (
        CheckConstraint("position > 0", name="evidence_position"),
        CheckConstraint(
            "(claim_id IS NOT NULL) <> (direct_fragment_id IS NOT NULL)",
            name="evidence_exactly_one_source",
        ),
    )

    finding_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("findings.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("claims.id"), index=True)
    direct_fragment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("document_fragments.id"), index=True,
    )
    highlight_regions: Mapped[list[list[float]] | None] = mapped_column(JSONB(none_as_null=True))


class FindingReview(Base):
    __tablename__ = "finding_reviews"
    __table_args__ = (
        Index("ix_finding_reviews_finding_created", "finding_id", "created_at"),
        CheckConstraint(
            "(decision = 'edited') = (edited_proposal IS NOT NULL)",
            name="reviews_edited_proposal",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    finding_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("findings.id"))
    decision: Mapped[ReviewDecision] = mapped_column(Enum(ReviewDecision, name="review_decision"))
    edited_proposal: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
