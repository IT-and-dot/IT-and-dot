from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


MODEL_WAIT_MESSAGE = "Модель временно недоступна или ограничила число запросов."


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index("ix_processing_jobs_queue", "status", "available_at", "id"),
        CheckConstraint(
            "(document_id IS NOT NULL) <> (comparison_id IS NOT NULL)",
            name="jobs_exactly_one_target",
        ),
        CheckConstraint("attempt_count >= 0", name="jobs_attempt_count"),
        CheckConstraint(
            "(status IN ('succeeded', 'failed')) = (finished_at IS NOT NULL)",
            name="jobs_finished_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("documents.id"), unique=True
    )
    comparison_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("comparisons.id", name="fk_processing_jobs_comparison_id"), unique=True,
    )
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status"), server_default=JobStatus.queued.value
    )
    attempt_count: Mapped[int] = mapped_column(server_default="0")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    model_ref: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PreparationCheckpoint(Base):
    __tablename__ = "preparation_checkpoints"

    job_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("processing_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str]
    claims: Mapped[list[dict]] = mapped_column(JSONB)
    # Null means complete, zero means retry the full fragment. Short parts are one-based.
    next_part: Mapped[int | None]
