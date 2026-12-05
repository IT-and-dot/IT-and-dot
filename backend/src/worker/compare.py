from datetime import datetime, timezone
import logging
import sys

from ..db import session_factory
from ..models.comparison import Comparison, Finding, FindingEvidence, FindingOutcome, Severity
from ..models.processing_job import JobStatus
from ..repositories.comparisons import comparison_claims
from ..repositories.processing_jobs import Attempt, running_attempt
from ..services.comparison_rules import RULESET_VERSION, compare_claims

logger = logging.getLogger(__name__)


def compare(attempt: Attempt) -> None:
    with session_factory().begin() as session:
        job = running_attempt(session, attempt, lock=True)
        if job is None:
            return
        comparison = session.get(Comparison, job.comparison_id)
        if comparison is None or comparison.ruleset_version != RULESET_VERSION:
            raise ValueError("Comparison or its ruleset is unavailable")

        for result in compare_claims(comparison_claims(session, comparison), comparison.analysis_date):
            finding = Finding(
                comparison_id=comparison.id,
                kind=result.kind,
                outcome=result.outcome,
                severity=Severity.medium if result.outcome == FindingOutcome.conflict else None,
                rule_code=result.code,
                explanation=result.explanation,
                requires_expert=result.outcome in (FindingOutcome.conflict, FindingOutcome.insufficient_data),
            )
            session.add(finding)
            session.flush()
            session.add_all((
                FindingEvidence(finding_id=finding.id, position=1, claim_id=result.left_id),
                FindingEvidence(finding_id=finding.id, position=2, claim_id=result.right_id),
            ))
        job.status = JobStatus.succeeded
        job.finished_at = datetime.now(timezone.utc)
        job.last_error = None


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    attempt = Attempt(int(sys.argv[1]), int(sys.argv[2]), is_comparison=True)
    try:
        compare(attempt)
    except Exception as error:
        logger.error("Comparison failed for job %s (%s)", attempt.job_id, type(error).__name__)
        return 1
    logger.info("Finished comparison for job %s", attempt.job_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
