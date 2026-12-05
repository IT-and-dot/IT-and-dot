from sqlalchemy import and_, distinct, func, select
from sqlalchemy.orm import Session

from ..models.claim import Claim
from ..models.comparison import Comparison, ComparisonDocument, Finding, FindingEvidence, FindingReview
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
    has_text = select(DocumentFragment.id).where(
        DocumentFragment.document_id == Document.id, DocumentFragment.source_text.is_not(None),
    ).exists()
    return session.execute(
        select(Document.id, ProcessingJob.status, ProcessingJob.model_ref, has_text.label("has_text"))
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


def document_analysis_counts(session: Session, comparison: Comparison) -> dict[int, tuple[int, int, int]]:
    rows = session.execute(
        select(
            Document.id,
            func.count(distinct(DocumentFragment.id)).filter(DocumentFragment.source_text.is_not(None)),
            func.count(Claim.id),
            func.count(distinct(DocumentFragment.id)).filter(DocumentFragment.image_s3_key.is_not(None)),
        )
        .join(ComparisonDocument, ComparisonDocument.document_id == Document.id)
        .outerjoin(DocumentFragment, DocumentFragment.document_id == Document.id)
        .outerjoin(Claim, Claim.fragment_id == DocumentFragment.id)
        .where(ComparisonDocument.comparison_id == comparison.id, Document.project_id == comparison.project_id)
        .group_by(Document.id)
    )
    return {document_id: (text, claims, images) for document_id, text, claims, images in rows}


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


def comparison_images(session: Session, comparison: Comparison):
    return session.scalars(
        select(DocumentFragment)
        .join(Document, Document.id == DocumentFragment.document_id)
        .join(ComparisonDocument, and_(
            ComparisonDocument.document_id == Document.id,
            ComparisonDocument.comparison_id == comparison.id,
        ))
        .where(Document.project_id == comparison.project_id, DocumentFragment.image_s3_key.is_not(None))
        .order_by(Document.id, DocumentFragment.ordinal)
    ).all()


def run_findings(session: Session, comparison_id: int):
    return session.scalars(
        select(Finding).where(Finding.comparison_id == comparison_id).order_by(Finding.id)
    ).all()


def run_reviews(session: Session, comparison_id: int):
    return session.scalars(
        select(FindingReview)
        .join(Finding, Finding.id == FindingReview.finding_id)
        .where(Finding.comparison_id == comparison_id)
        .order_by(FindingReview.id)
    ).all()


def finding_for_review(session: Session, project_id: int, comparison_id: int, finding_id: int):
    return session.execute(
        select(Finding, ProcessingJob.status)
        .join(Comparison, Comparison.id == Finding.comparison_id)
        .join(ProcessingJob, ProcessingJob.comparison_id == Comparison.id)
        .where(
            Comparison.project_id == project_id,
            Comparison.id == comparison_id,
            Finding.id == finding_id,
        )
        .with_for_update(of=Finding)
    ).one_or_none()


def latest_review_id(session: Session, finding_id: int) -> int | None:
    return session.scalar(
        select(FindingReview.id)
        .where(FindingReview.finding_id == finding_id)
        .order_by(FindingReview.id.desc())
        .limit(1)
    )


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


def image_evidence_query(comparison: Comparison):
    return (
        select(FindingEvidence, DocumentFragment, Document)
        .join(Finding, Finding.id == FindingEvidence.finding_id)
        .join(DocumentFragment, DocumentFragment.id == FindingEvidence.direct_fragment_id)
        .join(Document, Document.id == DocumentFragment.document_id)
        .join(ComparisonDocument, and_(
            ComparisonDocument.document_id == Document.id,
            ComparisonDocument.comparison_id == comparison.id,
        ))
        .where(
            Finding.comparison_id == comparison.id,
            Document.project_id == comparison.project_id,
            DocumentFragment.image_s3_key.is_not(None),
        )
    )


def image_evidence(session: Session, comparison: Comparison):
    return session.execute(image_evidence_query(comparison).order_by(
        FindingEvidence.finding_id, FindingEvidence.position,
    )).all()


def evidence_image_key(
    session: Session, comparison: Comparison, finding_id: int, position: int,
) -> str | None:
    row = session.execute(image_evidence_query(comparison).where(
        FindingEvidence.finding_id == finding_id, FindingEvidence.position == position,
    )).one_or_none()
    return row[1].image_s3_key if row else None
