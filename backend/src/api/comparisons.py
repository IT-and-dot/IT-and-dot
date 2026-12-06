from collections import defaultdict
from datetime import date, datetime
import logging
from typing import Annotated

from botocore.exceptions import BotoCoreError
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator
from starlette.background import BackgroundTask

from ..models.comparison import Comparison, FindingKind, FindingOutcome, FindingReview, ReviewDecision, Severity
from ..models.document import Document
from ..models.processing_job import MODEL_WAIT_MESSAGE, JobStatus, ProcessingJob
from ..repositories import comparisons as repository
from ..services import comparisons as service
from ..services.comparison_reports import MEDIA_TYPES, ReportFormat, build_report
from ..services.numeric_constraints import stored_interval
from ..services.documents import ProjectNotFound, require_project
from ..services.value_labels import DURATION_LABELS, UNITS, normalize
from ..storage.s3 import StorageError, storage
from .documents import DatabaseSession, Identifier, stream_object

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}/comparisons", tags=["comparisons"])
DocumentId = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,18}$")]
ReviewText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000, pattern=r"^[^\x00]+$")]


class CreateComparison(BaseModel):
    document_ids: list[DocumentId] = Field(min_length=2)


class ComparedDocument(BaseModel):
    id: str
    name: str


class ComparisonSummary(BaseModel):
    id: str
    created_at: datetime
    analysis_date: date
    ruleset_version: str
    status: JobStatus
    error: str | None
    waiting_for_model: bool = False
    documents: list[ComparedDocument]


class EvidenceResponse(BaseModel):
    position: int
    document: ComparedDocument
    quote: str
    source_text: str
    section_label: str | None
    page_number: int | None
    line_start: int | None
    line_end: int | None
    attribute: str
    value_label: str | None


class ImageEvidenceResponse(BaseModel):
    position: int
    document: ComparedDocument
    image_url: str
    highlight_regions: list[tuple[float, float, float, float]]
    section_label: str | None
    page_number: int | None
    line_start: None = None
    line_end: None = None


class CreateReview(BaseModel):
    decision: ReviewDecision
    edited_proposal: ReviewText | None = None
    comment: ReviewText | None = None
    previous_review_id: DocumentId | None = None

    @model_validator(mode="after")
    def check_edited_proposal(self) -> "CreateReview":
        if (self.decision == ReviewDecision.edited) != (self.edited_proposal is not None):
            raise ValueError("Укажите свою формулировку только при согласовании с правкой.")
        return self


class ReviewResponse(BaseModel):
    id: str
    decision: ReviewDecision
    edited_proposal: str | None
    comment: str | None
    created_at: datetime

    @classmethod
    def from_review(cls, review: FindingReview) -> "ReviewResponse":
        return cls(
            id=str(review.id), decision=review.decision, edited_proposal=review.edited_proposal,
            comment=review.comment, created_at=review.created_at,
        )


class FindingResponse(BaseModel):
    id: str
    kind: FindingKind
    outcome: FindingOutcome
    severity: Severity | None
    rule_code: str
    explanation: str
    proposed_change: str | None
    requires_expert: bool
    cause_hypothesis: str | None
    evidence: list[EvidenceResponse | ImageEvidenceResponse]
    reviews: list[ReviewResponse]


class DocumentAnalysis(BaseModel):
    document_id: str
    text_fragments: int
    extracted_claims: int
    images: int


class ComparisonDetail(ComparisonSummary):
    findings: list[FindingResponse]
    document_analysis: list[DocumentAnalysis]


def document_response(document: Document) -> ComparedDocument:
    return ComparedDocument(id=str(document.id), name=document.title or document.original_filename)


def value_label(value: object, unit: str | None) -> str | None:
    interval = stored_interval(value)
    if interval is not None:
        label = interval.label()
    elif isinstance(value, (int, float, str)) and not isinstance(value, bool):
        label = str(value).strip()
    else:
        return None
    if not label or len(label) > 48:
        return None
    normalized_unit = normalize(unit)
    display_unit = DURATION_LABELS.get(UNITS.get(normalized_unit, ""), (unit or "").strip())
    return " ".join(part for part in (label, display_unit) if part)


def summary(
    comparison: Comparison, job: ProcessingJob, documents: list[ComparedDocument],
) -> ComparisonSummary:
    return ComparisonSummary(
        id=str(comparison.id),
        created_at=comparison.created_at,
        analysis_date=comparison.analysis_date,
        ruleset_version=comparison.ruleset_version,
        status=job.status,
        error=job.last_error if job.status == JobStatus.failed else None,
        waiting_for_model=job.status == JobStatus.queued and job.last_error == MODEL_WAIT_MESSAGE,
        documents=documents,
    )


@router.post("", status_code=201)
def create_comparison(
    project_id: Identifier, payload: CreateComparison, session: DatabaseSession,
) -> ComparisonSummary:
    document_ids = [int(value) for value in payload.document_ids]
    if any(value > 2**63 - 1 for value in document_ids):
        raise HTTPException(422, "Недопустимый ID документа.")
    try:
        comparison, job = service.create_comparison(session, project_id, document_ids)
    except ProjectNotFound:
        raise HTTPException(404, "Проект не найден.") from None
    except service.InvalidComparison as error:
        raise HTTPException(409, str(error)) from None
    documents = [document_response(document) for _, document in repository.run_documents(
        session, project_id, [comparison.id],
    )]
    return summary(comparison, job, documents)


@router.get("")
def list_comparisons(project_id: Identifier, session: DatabaseSession) -> list[ComparisonSummary]:
    try:
        require_project(session, project_id)
    except ProjectNotFound:
        raise HTTPException(404, "Проект не найден.") from None
    runs = repository.list_runs(session, project_id)
    documents: dict[int, list[ComparedDocument]] = defaultdict(list)
    if runs:
        for comparison_id, document in repository.run_documents(
            session, project_id, [comparison.id for comparison, _ in runs],
        ):
            documents[comparison_id].append(document_response(document))
    return [summary(comparison, job, documents[comparison.id]) for comparison, job in runs]


@router.get("/{comparison_id}")
def get_comparison(
    project_id: Identifier, comparison_id: Identifier, session: DatabaseSession,
) -> ComparisonDetail:
    return comparison_detail(project_id, comparison_id, session)


def comparison_detail(
    project_id: int, comparison_id: int, session: DatabaseSession,
    image_keys: dict[tuple[str, int], str] | None = None,
) -> ComparisonDetail:
    run = repository.get_run(session, project_id, comparison_id)
    if run is None:
        raise HTTPException(404, "Сравнение не найдено в этом проекте.")
    comparison, job = run
    documents = [document_response(document) for _, document in repository.run_documents(
        session, project_id, [comparison_id],
    )]
    findings: list[FindingResponse] = []
    document_analysis: list[DocumentAnalysis] = []
    if job.status == JobStatus.succeeded:
        counts = repository.document_analysis_counts(session, comparison)
        for document in documents:
            text, claims, images = counts[int(document.id)]
            document_analysis.append(DocumentAnalysis(
                document_id=document.id, text_fragments=text, extracted_claims=claims, images=images,
            ))
        reviews: dict[int, list[ReviewResponse]] = defaultdict(list)
        for review in repository.run_reviews(session, comparison_id):
            reviews[review.finding_id].append(ReviewResponse.from_review(review))
        evidence: dict[int, list[EvidenceResponse | ImageEvidenceResponse]] = defaultdict(list)
        for link, claim, fragment, document in repository.text_evidence(session, comparison):
            source_text = fragment.source_text or claim.quote
            line_start, line_end = fragment.line_start, fragment.line_end
            offset = source_text.find(claim.quote)
            if line_start is not None and offset >= 0:
                line_start += source_text.count("\n", 0, offset)
                line_end = line_start + claim.quote.count("\n")
            evidence[link.finding_id].append(EvidenceResponse(
                position=link.position,
                document=document_response(document),
                quote=claim.quote,
                source_text=source_text,
                section_label=fragment.section_label,
                page_number=fragment.page_number,
                line_start=line_start,
                line_end=line_end,
                attribute=claim.attribute,
                value_label=value_label(claim.value, claim.unit),
            ))
        for link, fragment, document in repository.image_evidence(session, comparison):
            if image_keys is not None and fragment.image_s3_key is not None:
                image_keys[str(link.finding_id), link.position] = fragment.image_s3_key
            image_url = (
                f"/api/projects/{project_id}/comparisons/{comparison_id}/findings/"
                f"{link.finding_id}/evidence/{link.position}/image"
            )
            evidence[link.finding_id].append(ImageEvidenceResponse(
                position=link.position, document=document_response(document), image_url=image_url,
                highlight_regions=link.highlight_regions or [], section_label=fragment.section_label,
                page_number=fragment.page_number,
            ))
        findings = [
            FindingResponse(
                id=str(finding.id),
                kind=finding.kind,
                outcome=finding.outcome,
                severity=finding.severity,
                rule_code=finding.rule_code,
                explanation=finding.explanation,
                proposed_change=finding.proposed_change,
                requires_expert=finding.requires_expert,
                cause_hypothesis=finding.cause_hypothesis,
                evidence=sorted(evidence[finding.id], key=lambda item: item.position),
                reviews=reviews[finding.id],
            )
            for finding in repository.run_findings(session, comparison_id)
        ]

    return ComparisonDetail(
        **summary(comparison, job, documents).model_dump(),
        findings=findings,
        document_analysis=document_analysis,
    )


@router.get("/{comparison_id}/report/{report_format}", response_model=None)
def export_report(
    project_id: Identifier, comparison_id: Identifier, report_format: ReportFormat, session: DatabaseSession,
) -> Response:
    image_keys: dict[tuple[str, int], str] = {}
    detail = comparison_detail(project_id, comparison_id, session, image_keys)
    if detail.status != JobStatus.succeeded:
        raise HTTPException(409, "Отчёт доступен после завершения сравнения.")

    def image_content(finding_id: str, position: int) -> bytes:
        key = image_keys.get((finding_id, position))
        if key is None:
            raise StorageError("Image evidence key is missing")
        stored = storage().get(key)
        try:
            return stored.body.read()
        finally:
            stored.body.close()

    try:
        content = build_report(detail, report_format, image_content)
    except (StorageError, BotoCoreError, OSError):
        logger.exception("Could not export comparison %s as %s", comparison_id, report_format)
        raise HTTPException(503, "Не удалось сформировать отчёт. Попробуйте ещё раз.") from None
    return Response(content, media_type=MEDIA_TYPES[report_format], headers={
        "Content-Disposition": f'attachment; filename="comparison-{comparison_id}.{report_format}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/{comparison_id}/findings/{finding_id}/evidence/{position}/image",
            response_class=StreamingResponse)
def get_evidence_image(
    project_id: Identifier, comparison_id: Identifier, finding_id: Identifier,
    position: Identifier, session: DatabaseSession,
) -> StreamingResponse:
    run = repository.get_run(session, project_id, comparison_id)
    if run is None or run[1].status != JobStatus.succeeded or position > 2**31 - 1:
        raise HTTPException(404, "Изображение не найдено.")
    key = repository.evidence_image_key(session, run[0], finding_id, position)
    if key is None:
        raise HTTPException(404, "Изображение не найдено.")
    try:
        stored = storage().get(key)
    except StorageError:
        logger.exception("Could not load image evidence for finding %s", finding_id)
        raise HTTPException(503, "Не удалось получить изображение из хранилища.") from None
    return StreamingResponse(
        stream_object(stored), media_type="image/png",
        headers={
            "Content-Length": str(stored.size), "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
        background=BackgroundTask(stored.body.close),
    )


@router.post("/{comparison_id}/findings/{finding_id}/reviews", status_code=201)
def create_review(
    project_id: Identifier, comparison_id: Identifier, finding_id: Identifier,
    payload: CreateReview, session: DatabaseSession,
) -> ReviewResponse:
    previous_id = int(payload.previous_review_id) if payload.previous_review_id is not None else None
    try:
        review = service.review_finding(
            session, project_id, comparison_id, finding_id, payload.decision,
            payload.edited_proposal, payload.comment, previous_id,
        )
    except service.FindingNotFound:
        raise HTTPException(404, "Находка не найдена в этом сравнении.") from None
    except service.InvalidComparison as error:
        raise HTTPException(409, str(error)) from None
    return ReviewResponse.from_review(review)
