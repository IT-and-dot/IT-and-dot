from sqlalchemy.orm import Session

from ..models.comparison import Comparison
from ..models.processing_job import JobStatus, ProcessingJob
from ..repositories import comparisons as repository
from .comparison_rules import RULESET_VERSION
from .documents import require_project


class InvalidComparison(ValueError):
    pass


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
        if any(status != JobStatus.succeeded for _, status in documents):
            raise InvalidComparison("Дождитесь завершения обработки выбранных документов.")
        comparison = Comparison(project_id=project_id, ruleset_version=RULESET_VERSION)
        job = repository.add_run(session, comparison, document_ids)
    return comparison, job
