from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ..models.claim import Claim
from ..models.comparison import Comparison, ComparisonDocument, Finding, FindingEvidence
from ..models.document import Document
from ..models.fragment import DocumentFragment
from ..models.processing_job import ProcessingJob


def run_query(project_id: int):
    return (
        select(Comparison, ProcessingJob)
        .join(ProcessingJob, ProcessingJob.comparison_id == Comparison.id)
        .where(Comparison.project_id == project_id)
    )


def list_runs(session: Session, project_id: int):
    return session.execute(
        run_query(project_id).order_by(Comparison.created_at.desc(), Comparison.id.desc())
    ).all()


def get_run(session: Session, project_id: int, comparison_id: int):
    return session.execute(run_query(project_id).where(Comparison.id == comparison_id)).one_or_none()


def selected_documents(session: Session, project_id: int, document_ids: list[int]):
    return session.execute(
        select(Document.id, ProcessingJob.status)
        .outerjoin(ProcessingJob, ProcessingJob.document_id == Document.id)
        .where(Document.project_id == project_id, Document.id.in_(document_ids))
    ).all()


def add_run(session: Session, comparison: Comparison, document_ids: list[int]) -> ProcessingJob:
    session.add(comparison)
    session.flush()
    session.add_all(
        ComparisonDocument(comparison_id=comparison.id, document_id=document_id)
        for document_id in document_ids
    )
    job = ProcessingJob(comparison_id=comparison.id)
    session.add(job)
    session.flush()
    return job


def run_documents(session: Session, project_id: int, comparison_ids: list[int]):
    return session.execute(
        select(ComparisonDocument.comparison_id, Document)
        .join(Document, Document.id == ComparisonDocument.document_id)
        .where(ComparisonDocument.comparison_id.in_(comparison_ids), Document.project_id == project_id)
        .order_by(Document.id)
    ).all()


def comparison_claims(session: Session, comparison: Comparison):
    return session.execute(
        select(Claim, Document)
        .join(DocumentFragment, DocumentFragment.id == Claim.fragment_id)
        .join(Document, Document.id == DocumentFragment.document_id)
        .join(ComparisonDocument, and_(
            ComparisonDocument.document_id == Document.id,
            ComparisonDocument.comparison_id == comparison.id,
        ))
        .where(Document.project_id == comparison.project_id)
        .order_by(Document.id, DocumentFragment.ordinal, Claim.id)
    ).all()


def run_findings(session: Session, comparison_id: int):
    return session.scalars(
        select(Finding).where(Finding.comparison_id == comparison_id).order_by(Finding.id)
    ).all()


def text_evidence(session: Session, comparison: Comparison):
    return session.execute(
        select(FindingEvidence, Claim, DocumentFragment, Document)
        .join(Finding, Finding.id == FindingEvidence.finding_id)
        .join(Claim, Claim.id == FindingEvidence.claim_id)
        .join(DocumentFragment, DocumentFragment.id == Claim.fragment_id)
        .join(Document, Document.id == DocumentFragment.document_id)
        .join(ComparisonDocument, and_(
            ComparisonDocument.document_id == Document.id,
            ComparisonDocument.comparison_id == comparison.id,
        ))
        .where(Finding.comparison_id == comparison.id, Document.project_id == comparison.project_id)
        .order_by(FindingEvidence.finding_id, FindingEvidence.position)
    ).all()
