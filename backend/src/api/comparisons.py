from collections import defaultdict
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from ..models.comparison import Comparison, FindingKind, FindingOutcome, Severity
from ..models.document import Document
from ..models.processing_job import JobStatus, ProcessingJob
from ..repositories import comparisons as repository
from ..services import comparisons as service
from ..services.documents import ProjectNotFound, require_project
from .documents import DatabaseSession, Identifier

router = APIRouter(prefix="/projects/{project_id}/comparisons", tags=["comparisons"])
DocumentId = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,18}$")]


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
    evidence: list[EvidenceResponse]


class ComparisonDetail(ComparisonSummary):
    findings: list[FindingResponse]


def document_response(document: Document) -> ComparedDocument:
    return ComparedDocument(id=str(document.id), name=document.title or document.original_filename)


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
    run = repository.get_run(session, project_id, comparison_id)
    if run is None:
        raise HTTPException(404, "Сравнение не найдено в этом проекте.")
    comparison, job = run
    documents = [document_response(document) for _, document in repository.run_documents(
        session, project_id, [comparison_id],
    )]
    findings: list[FindingResponse] = []
    if job.status == JobStatus.succeeded:
        evidence: dict[int, list[EvidenceResponse]] = defaultdict(list)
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
                evidence=evidence[finding.id],
            )
            for finding in repository.run_findings(session, comparison_id)
        ]

    return ComparisonDetail(**summary(comparison, job, documents).model_dump(), findings=findings)
