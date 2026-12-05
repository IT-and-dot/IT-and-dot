from datetime import datetime, timezone
import logging
import sys

from ..db import session_factory
from ..llm.hypotheses import HypothesisGenerator, Source
from ..models.comparison import Comparison, Finding, FindingEvidence, FindingOutcome, Severity
from ..models.fragment import DocumentFragment
from ..models.processing_job import JobStatus
from ..repositories.comparisons import comparison_claims, comparison_images
from ..repositories.processing_jobs import Attempt, running_attempt
from ..services.comparison_rules import (
    CONSTRAINT_RULESET_VERSION, RULESET_VERSION, VISUAL_RULESET_VERSION, compare_claims,
)
from ..services.visual_comparison import visual_pairs

logger = logging.getLogger(__name__)


def compare(attempt: Attempt) -> None:
    with session_factory().begin() as session:
        job = running_attempt(session, attempt, lock=True)
        if job is None:
            return
        comparison = session.get(Comparison, job.comparison_id)
        supported_rulesets = (RULESET_VERSION, VISUAL_RULESET_VERSION, CONSTRAINT_RULESET_VERSION)
        if comparison is None or comparison.ruleset_version not in supported_rulesets:
            raise ValueError("Comparison or its ruleset is unavailable")

        claims = comparison_claims(session, comparison)
        claim_by_id = {claim.id: claim for claim, _ in claims}
        hypotheses = HypothesisGenerator()
        contexts: dict[int, str] = {}

        def source(claim_id: int) -> Source:
            claim = claim_by_id[claim_id]
            if claim.fragment_id not in contexts:
                fragment = session.get(DocumentFragment, claim.fragment_id)
                contexts[claim.fragment_id] = (fragment.source_text or "") if fragment else ""
            return Source(claim.quote, contexts[claim.fragment_id] or claim.quote)

        extended = comparison.ruleset_version == CONSTRAINT_RULESET_VERSION
        for result in compare_claims(claims, comparison.analysis_date, extended=extended):
            hypothesis = None
            if result.outcome == FindingOutcome.conflict and hypotheses.available:
                hypothesis = hypotheses.generate(result.explanation, (source(result.left_id), source(result.right_id)))
            finding = Finding(
                comparison_id=comparison.id,
                kind=result.kind,
                outcome=result.outcome,
                severity=Severity.medium if result.outcome == FindingOutcome.conflict else None,
                rule_code=result.code,
                explanation=result.explanation,
                cause_hypothesis=hypothesis,
                requires_expert=result.outcome in (FindingOutcome.conflict, FindingOutcome.insufficient_data),
            )
            session.add(finding)
            session.flush()
            session.add_all((
                FindingEvidence(finding_id=finding.id, position=1, claim_id=result.left_id),
                FindingEvidence(finding_id=finding.id, position=2, claim_id=result.right_id),
            ))
        if comparison.ruleset_version != RULESET_VERSION:
            for pair in visual_pairs(comparison_images(session, comparison)):
                outcome = pair.match.outcome
                finding = Finding(
                    comparison_id=comparison.id, kind=pair.left.image.kind, outcome=outcome,
                    severity=Severity.medium if outcome == FindingOutcome.conflict else None,
                    rule_code=pair.match.code, explanation=pair.match.explanation,
                    requires_expert=outcome != FindingOutcome.compatible,
                )
                session.add(finding)
                session.flush()
                session.add_all((
                    FindingEvidence(
                        finding_id=finding.id, position=1, direct_fragment_id=pair.left.fragment_id,
                        highlight_regions=[list(region) for region in pair.match.left_regions] or None,
                    ),
                    FindingEvidence(
                        finding_id=finding.id, position=2, direct_fragment_id=pair.right.fragment_id,
                        highlight_regions=[list(region) for region in pair.match.right_regions] or None,
                    ),
                ))
        job.status = JobStatus.succeeded
        job.model_ref = hypotheses.model_used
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
