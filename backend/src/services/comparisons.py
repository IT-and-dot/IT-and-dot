from sqlalchemy.orm import Session

from ..llm.comparison import MODEL_RULESET_VERSION
from ..models.comparison import Comparison, FindingOutcome, FindingReview, ReviewDecision
from ..models.processing_job import JobStatus, ProcessingJob
from ..repositories import comparisons as repository
from .documents import require_project


class InvalidComparison(ValueError):
    pass


class FindingNotFound(LookupError):
    pass


def review_finding(
    session: Session, project_id: int, comparison_id: int, finding_id: int,
    decision: ReviewDecision, edited_proposal: str | None, comment: str | None,
    previous_review_id: int | None,
) -> FindingReview:
    with session.begin():
        target = repository.finding_for_review(session, project_id, comparison_id, finding_id)
        if target is None:
            raise FindingNotFound()
        finding, status = target
        has_proposal = bool(finding.proposed_change and finding.proposed_change.strip())
        if status != JobStatus.succeeded or not (
            finding.outcome == FindingOutcome.conflict or finding.requires_expert or has_proposal
        ):
            raise InvalidComparison("По этой находке нельзя записать решение.")
        if decision == ReviewDecision.accepted and not has_proposal:
            raise InvalidComparison("У этой находки нет предложения. Укажите свою формулировку.")
        if repository.latest_review_id(session, finding_id) != previous_review_id:
            raise InvalidComparison("Решение уже обновилось. Проверьте последнее решение и повторите сохранение.")
        review = FindingReview(
            finding_id=finding_id, decision=decision, edited_proposal=edited_proposal, comment=comment,
        )
        session.add(review)
        session.flush()
    return review


def create_comparison(
    session: Session, project_id: int, document_ids: list[int],
) -> tuple[Comparison, ProcessingJob]:
    with session.begin():
        require_project(session, project_id)
        if len(set(document_ids)) != len(document_ids):
            raise InvalidComparison("Каждый документ можно выбрать только один раз.")
        documents = repository.selected_documents(session, project_id, document_ids)
        if len(documents) != len(document_ids):
            raise InvalidComparison("Выберите документы из текущего проекта.")
        if any(row.status != JobStatus.succeeded for row in documents):
            raise InvalidComparison("Дождитесь завершения обработки выбранных документов.")
        if any(row.has_text and not row.model_ref for row in documents):
            raise InvalidComparison("Загрузите заново выбранные документы, подготовленные без языковой модели.")
        comparison = Comparison(project_id=project_id, ruleset_version=MODEL_RULESET_VERSION)
        job = repository.add_run(session, comparison, document_ids)
    return comparison, job
