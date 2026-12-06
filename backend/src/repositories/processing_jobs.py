from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.comparison import Comparison
from ..models.document import Document
from ..models.processing_job import MODEL_WAIT_MESSAGE, JobStatus, ProcessingJob
from ..models.project import Project


@dataclass(frozen=True)
class Attempt:
    job_id: int
    number: int
    is_comparison: bool = False


def take_next(session: Session, max_attempts: int) -> Attempt | None:
    active_document_project = (
        select(Document.id).join(Project, Project.id == Document.project_id)
        .where(Document.id == ProcessingJob.document_id, Project.archived_at.is_(None)).exists()
    )
    active_comparison_project = (
        select(Comparison.id).join(Project, Project.id == Comparison.project_id)
        .where(Comparison.id == ProcessingJob.comparison_id, Project.archived_at.is_(None)).exists()
    )
    job = session.scalar(
        select(ProcessingJob)
        .where(
            ProcessingJob.status == JobStatus.queued,
            ProcessingJob.available_at <= func.now(),
            active_document_project | active_comparison_project,
            (ProcessingJob.attempt_count < max_attempts)
            | (ProcessingJob.last_error == MODEL_WAIT_MESSAGE),
        )
        .order_by(ProcessingJob.available_at, ProcessingJob.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if job is None:
        return None
    job.attempt_count += 1
    job.status = JobStatus.running
    return Attempt(job.id, job.attempt_count, is_comparison=job.comparison_id is not None)


def running_attempt(session: Session, attempt: Attempt, *, lock: bool = False) -> ProcessingJob | None:
    query = select(ProcessingJob).where(
        ProcessingJob.id == attempt.job_id,
        ProcessingJob.status == JobStatus.running,
        ProcessingJob.attempt_count == attempt.number,
    )
    return session.scalar(query.with_for_update() if lock else query)


def fail_or_retry(job: ProcessingJob, message: str, max_attempts: int, *, retry_after: int = 0) -> None:
    now = datetime.now(timezone.utc)
    job.last_error = message
    if job.attempt_count < max_attempts:
        job.status = JobStatus.queued
        job.available_at = now + timedelta(seconds=max(5 * job.attempt_count, retry_after))
    else:
        job.status = JobStatus.failed
        job.finished_at = now


def postpone_for_model(job: ProcessingJob, delay: int) -> None:
    job.status = JobStatus.queued
    job.last_error = MODEL_WAIT_MESSAGE
    job.available_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
    job.finished_at = None


def recover(session: Session, max_attempts: int) -> None:
    jobs = session.scalars(
        select(ProcessingJob).where(
            (ProcessingJob.status == JobStatus.running)
            | (
                (ProcessingJob.status == JobStatus.queued)
                & (ProcessingJob.attempt_count >= max_attempts)
                & ProcessingJob.last_error.is_distinct_from(MODEL_WAIT_MESSAGE)
            ),
        ).with_for_update()
    )
    for job in jobs:
        if job.last_error == MODEL_WAIT_MESSAGE:
            postpone_for_model(job, 0)
        else:
            fail_or_retry(job, "Предыдущая попытка обработки прервалась.", max_attempts)
