from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.document import Document
from ..models.processing_job import JobStatus, ProcessingJob


def list_documents(
    session: Session, project_id: int
) -> list[tuple[Document, JobStatus | None, str | None]]:
    statement = (
        select(Document, ProcessingJob.status, ProcessingJob.last_error)
        .outerjoin(ProcessingJob, ProcessingJob.document_id == Document.id)
        .where(Document.project_id == project_id)
        .order_by(Document.uploaded_at.desc(), Document.id.desc())
    )
    return [(document, status, error) for document, status, error in session.execute(statement)]


def get_document(session: Session, project_id: int, document_id: int) -> Document | None:
    return session.scalar(
        select(Document).where(Document.project_id == project_id, Document.id == document_id)
    )


def add_document_with_job(session: Session, document: Document) -> ProcessingJob:
    session.add(document)
    session.flush()
    job = ProcessingJob(document_id=document.id)
    session.add(job)
    session.flush()
    return job
